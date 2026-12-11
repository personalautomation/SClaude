#!/usr/bin/env python3
#
# The GitHub Actions way out of the secrets seam: an operation of sclaude's
# table run by the product's `sclaude-ship.yml` (sclaude/templates), with the
# keys of a GitHub environment that never reach this machine.
#
#   ship_actions.py <owner/repo> <operation> [--sha <commit>] [--timeout <s>] [-- arguments]
#       dispatches the workflow from the default branch, waits for its run,
#       prints the operation step's log and, as the last line of stdout, the
#       run's `sclaude-result:` line; exits 0, 3 refused, 4 unknown, or else
#       a failure (said in a sentence above the line)
#   ship_actions.py check <owner/repo>
#       what `sclaude doctor` says about the setup: "<level>\t<text>\t<what to do>"
#       per line, level ok, warn or bad
#
# The workflow's text is the trusted side: it runs only from the default
# branch, whose environments alone hold the keys, so nothing sent from here
# can do more than the merged workflow allows. What this side owes is to find
# its own run among others (the `request` nonce in its run-name) and to say
# the result truthfully.
#
# `SCLAUDE_VAULT_GH` names the gh to run, for the benches; this is the user's
# side, where the switch decides nothing that matters.
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path

# **Coupled** with sclaude/templates/sclaude-ship.yml; tests/ship-contract.py
# fails when one is missing on either side.
WORKFLOW = "sclaude-ship.yml"
INPUTS = ("operation", "sha", "argument", "request")
RUN_NAME = "sclaude {operation} {request}"
ENVIRONMENTS = ("preview", "production")
SECRETS = ("VERCEL_TOKEN", "SUPABASE_ACCESS_TOKEN", "SUPABASE_DB_PASSWORD")
VARIABLES = ("VERCEL_ORG_ID", "VERCEL_PROJECT_ID", "SUPABASE_PROJECT_REF")
ARTIFACT = "sclaude-result"
STEP = "Run the operation"
ACTIONS_FLAGS = ("--actions", "--tree", "--sha", "--protected-head", "--result-file")
RESULT_PREFIX = "sclaude-result: "
PROTOCOL = 1

REFUSED, UNKNOWN, FAILED = 3, 4, 1
FIND_WAIT = 180      # seconds for a dispatched run to show up in the list
TIMEOUT = 3600       # seconds for a run to end, a reviewer's wait included
REVIEW_AFTER = 20    # seconds of "waiting" before it is a reviewer's and not GitHub's own


def gh_command(gh=None):
    return shlex.split(gh or os.environ.get("SCLAUDE_VAULT_GH") or "gh")


def call(gh, *args):
    """(exit code, stdout, stderr) of one gh call; never raises."""
    try:
        p = subprocess.run(gh + list(args), capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)


def last_words(err):
    lines = [x for x in (err or "").strip().splitlines() if x.strip()]
    return lines[-1] if lines else "no message"


def default_branch(gh, repo):
    code, outp, _ = call(gh, "api", "repos/%s" % repo, "--jq", ".default_branch")
    return outp.strip() if code == 0 else ""


def split_sha(arguments, sha):
    """The protocol writes `--sha <commit>` among the arguments; the workflow
    takes it as an input of its own."""
    args = list(arguments)
    end = args.index("--") if "--" in args else len(args)
    if "--sha" in args[:end] and args.index("--sha") + 1 < end:
        i = args.index("--sha")
        sha = sha or args[i + 1]
        del args[i:i + 2]
    return args, sha or ""


def log_lines(text):
    """The operation step's lines of `gh run view --log`: job, step, then a
    timestamp and the line, tab-separated. GitHub opens the step with its
    script and environment between ##[group] and ##[endgroup]: left out, so
    what the operation printed (a read's JSON) is all there is."""
    grouped = False
    for line in text.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[1] == STEP:
            line = parts[2].lstrip("\ufeff")  # a step's log file opens with a BOM
            stamp, _, rest = line.partition(" ")
            rest = rest if stamp[:2] == "20" and stamp.endswith("Z") else line
            if rest.startswith("##[group]"):
                grouped = True
            elif grouped:
                grouped = not rest.startswith("##[endgroup]")
            else:
                yield rest


def read_result(folder):
    """The last `sclaude-result:` line in the downloaded artifact, parsed."""
    for root, _, files in os.walk(folder):
        for name in files:
            with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                lines = [x.strip() for x in fh if x.strip()]
            found = [x for x in lines if x.startswith(RESULT_PREFIX)]
            text = found[-1][len(RESULT_PREFIX):] if found else (lines[-1] if lines else "")
            try:
                parsed = json.loads(text)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


def run(repo, operation, arguments, sha=None, out=sys.stdout, gh=None,
        timeout=TIMEOUT, poll=5, find_wait=FIND_WAIT):
    """Runs one operation through the product's workflow; returns the exit
    code, having written the result line last to `out`."""
    gh = gh_command(gh)
    url = ""

    def say(text):
        out.write(text + "\n")
        out.flush()

    def failed(why):
        say("sclaude: " + why)
        result = {"protocol": PROTOCOL, "operation": operation, "ok": False, "exit": FAILED}
        if url:
            result["url"] = url
        say(RESULT_PREFIX + json.dumps(result))
        return FAILED

    arguments, sha = split_sha(arguments, sha)
    branch = default_branch(gh, repo)
    if not branch:
        return failed("could not read the default branch of %s with gh" % repo)
    request = secrets.token_hex(8)
    name = RUN_NAME.format(operation=operation, request=request)
    fields = {"operation": operation, "sha": sha, "argument": json.dumps(arguments), "request": request}
    dispatch = ["workflow", "run", WORKFLOW, "--repo", repo, "--ref", branch]
    for key in INPUTS:
        dispatch += ["-f", "%s=%s" % (key, fields[key])]
    code, _, err = call(gh, *dispatch)
    if code != 0:
        return failed("could not dispatch %s on %s (%s): %s" % (WORKFLOW, repo, branch, last_words(err)))
    say("sclaude: %s sent to GitHub Actions in %s; waiting for its run (it takes half a minute to start)"
        % (operation, repo))

    run_id, start = None, time.time()
    while run_id is None:
        code, outp, _ = call(gh, "run", "list", "--repo", repo, "--workflow", WORKFLOW,
                             "--event", "workflow_dispatch", "--limit", "30",
                             "--json", "databaseId,displayTitle,status,conclusion,url")
        try:
            runs = json.loads(outp) if code == 0 else []
        except ValueError:
            runs = []
        mine = [r for r in runs if isinstance(r, dict) and r.get("displayTitle") == name]
        if mine:
            run_id, url = mine[0].get("databaseId"), mine[0].get("url") or ""
            break
        if time.time() - start >= find_wait:
            return failed("dispatched, but no run named %r appeared in %s within %d s; see the repository's Actions tab"
                          % (name, repo, find_wait))
        time.sleep(poll)

    said_waiting, since, start, status, conclusion = False, None, time.time(), "", ""
    while True:
        code, outp, _ = call(gh, "run", "view", str(run_id), "--repo", repo,
                             "--json", "status,conclusion,url")
        try:
            view = json.loads(outp) if code == 0 else {}
        except ValueError:
            view = {}
        status, conclusion = view.get("status", ""), view.get("conclusion", "")
        url = view.get("url") or url
        if status == "completed":
            break
        # A production environment with required reviewers holds the run
        # until a person says yes in GitHub's app. A run through any
        # environment is "waiting" for some seconds by itself (eight, in a
        # real run), so it is said once the wait has lasted.
        since = (since or time.time()) if status == "waiting" else None
        if since and time.time() - since >= min(REVIEW_AFTER, 4 * poll) and not said_waiting:
            say("sclaude: the run waits for a reviewer's approval: %s" % url)
            said_waiting = True
        if time.time() - start >= timeout:
            # Left queued, a run waiting for a reviewer would still act once
            # approved, after sclaude reported it failed.
            gone = call(gh, "run", "cancel", str(run_id), "--repo", repo)[0] == 0
            return failed("the run did not end within %d s %s: %s" % (
                timeout, "and was cancelled, so it cannot act later" if gone
                else "and could not be cancelled: it may still act once approved", url))
        time.sleep(poll)

    code, outp, _ = call(gh, "run", "view", str(run_id), "--repo", repo, "--log")
    for line in log_lines(outp if code == 0 else ""):
        say(line)

    folder = tempfile.mkdtemp(prefix="sclaude-ship-")
    try:
        code, _, err = call(gh, "run", "download", str(run_id), "--repo", repo,
                            "--name", ARTIFACT, "--dir", folder)
        result = read_result(folder) if code == 0 else None
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if result is None:
        return failed("the run ended (%s) without a readable %s artifact: %s"
                      % (conclusion or status or "unknown", ARTIFACT, url))
    result.setdefault("operation", operation)
    if url and "run" not in result:
        result["run"] = url
    exit_code = result.get("exit")
    if not isinstance(exit_code, int):
        exit_code = 0 if result.get("ok") else FAILED
    say(RESULT_PREFIX + json.dumps(result))
    return exit_code


def check(repo, gh=None):
    """Findings about the product's Actions setup: (level, text, what to do)
    each, level `ok`, `warn` or `bad` as doctor prints them."""
    gh = gh_command(gh)
    found = []
    branch = default_branch(gh, repo)
    if not branch:
        return [("bad", "could not read %s with gh" % repo, "gh auth status; check the repository's name")]
    path = ".github/workflows/" + WORKFLOW
    code, _, _ = call(gh, "api", "repos/%s/contents/%s?ref=%s" % (repo, path, branch), "--jq", ".sha")
    found.append(("ok", "%s is on %s" % (path, branch), "") if code == 0 else
                 ("bad", "%s is not on %s" % (path, branch),
                  "copy sclaude/templates/%s there and merge it" % WORKFLOW))
    projects = {}
    for env in ENVIRONMENTS:
        code, outp, _ = call(gh, "api", "repos/%s/environments/%s" % (repo, env))
        try:
            policy = json.loads(outp).get("deployment_branch_policy", "absent") if code == 0 else "absent"
        except (ValueError, AttributeError):
            policy = "absent"
        settings = "Settings → Environments → %s" % env
        if policy == "absent":
            found.append(("bad", "the environment %s does not exist" % env, "create it in " + settings))
            continue
        if not policy:
            found.append(("bad", "the environment %s gives its keys to any branch" % env,
                          "%s: Deployment branches → Selected branches, only %s" % (settings, branch)))
            continue
        names = None
        if policy.get("custom_branch_policies"):
            code, outp, _ = call(gh, "api", "repos/%s/environments/%s/deployment-branch-policies" % (repo, env))
            try:
                names = sorted(p.get("name") for p in json.loads(outp).get("branch_policies", []))
            except (ValueError, AttributeError, TypeError):
                names = None
        if names == [branch]:
            found.append(("ok", "the environment %s is restricted to %s" % (env, branch), ""))
        elif policy.get("protected_branches"):
            found.append(("warn", "the environment %s is restricted to protected branches, not to %s alone" % (env, branch),
                          "%s: Selected branches, only %s" % (settings, branch)))
        else:
            found.append(("bad", "the environment %s allows %s" % (env, ", ".join(names or ["branches it could not list"])),
                          "%s: Selected branches, only %s" % (settings, branch)))
        for kind, wanted in (("secrets", SECRETS), ("variables", VARIABLES)):
            # A variable's value is not secret: its name=value, for the one
            # hosting project below.
            code, outp, _ = call(gh, "api", "repos/%s/environments/%s/%s?per_page=30" % (repo, env, kind), "--jq",
                                 '.variables[] | "\\(.name)=\\(.value)"' if kind == "variables" else ".secrets[].name")
            if code != 0:
                continue  # a token without the right to list them is the safe kind
            names = [x.partition("=")[0] for x in outp.split()]
            projects.update({env: x.partition("=")[2] for x in outp.split() if x.startswith("VERCEL_PROJECT_ID=")})
            missing = [w for w in wanted if w not in names]
            if missing:
                found.append(("warn", "the environment %s has no %s" % (env, ", ".join(missing)),
                              "add the ones the product uses in " + settings))
    # The production list and a rollback's status are read through preview,
    # unscoped: a read scoped to production would wait for its reviewer on
    # every poll (docs/setup.md, the ship workflow's step 4).
    if len(set(projects.values())) > 1:
        found.append(("warn", "preview and production name different VERCEL_PROJECT_IDs: a rollback lists and "
                      "follows production through preview, so they must be one Vercel project",
                      "set the same VERCEL_PROJECT_ID on both environments"))
    code, outp, _ = call(gh, "api", "repos/%s" % repo, "--jq", ".permissions.admin")
    if outp.strip() == "true":
        found.append(("bad", "this machine's gh token can administer %s, and so lift an environment's branch rule" % repo,
                      "use a fine-grained token with Actions, Contents and Pull requests, without Administration"))
    elif code == 0:
        found.append(("ok", "this machine's gh token cannot administer %s" % repo, ""))
    return found


def main(argv):
    if len(argv) == 2 and argv[0] == "check":
        for level, text, todo in check(argv[1]):
            print("%s\t%s\t%s" % (level, text, todo))
        return 0
    args, rest = argv, []
    if "--" in argv:
        args, rest = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    opts = {"--sha": None, "--timeout": TIMEOUT, "--poll": 5, "--find-wait": FIND_WAIT}
    plain = []
    i = 0
    while i < len(args):
        if args[i] in opts and i + 1 < len(args):
            opts[args[i]] = args[i + 1]
            i += 2
        else:
            plain.append(args[i])
            i += 1
    if len(plain) != 2:
        sys.stderr.write("usage: ship_actions.py <owner/repo> <operation> [--sha <commit>] [--timeout <s>] [-- arguments]\n"
                         "       ship_actions.py check <owner/repo>\n")
        return 2
    try:
        timing = [float(opts[k]) for k in ("--timeout", "--poll", "--find-wait")]
    except ValueError:
        sys.stderr.write("ship_actions.py: --timeout, --poll and --find-wait take seconds\n")
        return 2
    return run(plain[0], plain[1], rest, opts["--sha"], timeout=timing[0], poll=timing[1], find_wait=timing[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
