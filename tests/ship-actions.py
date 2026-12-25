#!/usr/bin/env python3
#
# ship_actions.py, the GitHub Actions way out of the secrets seam, run
# against a fake `gh` (SCLAUDE_VAULT_GH): the dispatch it sends, the run it
# finds by its run-name after a poll or two, a run held for a reviewer, the
# operation step's log, the result artifact's line as the last line of
# stdout, and the exit codes — done, refused, unknown, failed, never found,
# never dispatched, never ended. Then `check`, what doctor says of a setup.
#
# Run it with: python3 tests/ship-actions.py
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
READER = os.path.join(ROOT, "sclaude", "lib", "github", "ship_actions.py")
SHA = "a" * 40
URL = "https://github.com/acme/app/actions/runs/42"

# The fake gh: answers from a scenario file, logs each call, and keeps the
# request word of the dispatch so the run list can show the run by its name.
FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
sc = json.load(open(os.environ["FAKE_SCENARIO"]))
st_path = os.environ["FAKE_STATE"]
st = json.load(open(st_path)) if os.path.exists(st_path) else {"lists": 0, "views": 0}
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps(a) + "\n")
def done(out="", code=0):
    json.dump(st, open(st_path, "w"))
    sys.stdout.write(out)
    sys.exit(code)
if a[:1] == ["api"]:
    done(*sc.get("api", {}).get(" ".join(a[1:]), ["", 1]))
if a[:2] == ["workflow", "run"]:
    if sc.get("dispatch_fails"):
        sys.stderr.write("HTTP 422: Workflow does not have workflow_dispatch trigger\n")
        done("", 1)
    f = dict(a[i + 1].split("=", 1) for i in range(len(a)) if a[i] == "-f")
    st["title"] = "sclaude %s %s" % (f["operation"], f["request"])
    done()
if a[:2] == ["run", "list"]:
    st["lists"] += 1
    runs = [{"databaseId": 7, "displayTitle": "sclaude deploy-prod 0000", "status": "completed", "url": "x"}]
    if sc.get("appear_after") is not None and st["lists"] > sc["appear_after"]:
        runs.insert(0, {"databaseId": 42, "displayTitle": st["title"], "status": "queued", "url": sc["url"]})
    done(json.dumps(runs))
if a[:2] == ["run", "view"] and "--log" in a:
    done(sc.get("log", ""))
if a[:2] == ["run", "view"]:
    seq = sc["statuses"]
    s = seq[min(st["views"], len(seq) - 1)]
    st["views"] += 1
    done(json.dumps({"status": s[0], "conclusion": s[1], "url": sc["url"]}))
if a[:2] == ["run", "download"]:
    if sc.get("artifact") is None:
        sys.stderr.write("no artifact matches any of the names or patterns provided\n")
        done("", 1)
    d = a[a.index("--dir") + 1]
    open(os.path.join(d, "sclaude-result.txt"), "w").write(sc["artifact"])
    done()
done("", 1)
'''

tmp = tempfile.mkdtemp()
GH = os.path.join(tmp, "gh")
with open(GH, "w") as fh:
    fh.write(FAKE_GH)
os.chmod(GH, 0o755)
SCENARIO, STATE, LOG = (os.path.join(tmp, n) for n in ("scenario.json", "state.json", "gh.log"))
DEFAULT = {"repos/acme/app --jq .default_branch": ["main\n", 0]}


# The waits are long because nothing should reach them: a loaded machine can
# take seconds to start the fake gh. A scenario about running out of time
# passes its own short one.
def play(scenario, *args, timeout="60", find_wait="60"):
    with open(SCENARIO, "w") as fh:
        json.dump(dict({"api": DEFAULT, "url": URL, "appear_after": 2,
                        "statuses": [["queued", ""], ["in_progress", ""], ["completed", "success"]]},
                       **scenario), fh)
    for path in (STATE, LOG):
        if os.path.exists(path):
            os.remove(path)
    env = dict(os.environ, SCLAUDE_VAULT_GH=GH, FAKE_SCENARIO=SCENARIO, FAKE_STATE=STATE, FAKE_LOG=LOG)
    p = subprocess.run([sys.executable, READER, "--poll", "0", "--find-wait", find_wait, "--timeout", timeout] + list(args),
                       env=env, capture_output=True, text=True, timeout=180)
    calls = [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []
    lines = p.stdout.strip().splitlines()
    last = lines[-1] if lines else ""
    result = json.loads(last[len("sclaude-result: "):]) if last.startswith("sclaude-result: ") else None
    return p.returncode, p.stdout, result, calls


def result_line(**fields):
    return "some earlier line\nsclaude-result: " + json.dumps(dict({"protocol": 1}, **fields)) + "\n"


LOG_TEXT = ("preview\tCheck the request\t2026-12-10T10:00:00.0000000Z checking\n"
            "preview\tRun the operation\t\ufeff2026-12-10T10:00:00.5000000Z ##[group]Run set -euo pipefail\n"
            "preview\tRun the operation\t2026-12-10T10:00:00.5000000Z shell: /usr/bin/bash -e {0}\n"
            "preview\tRun the operation\t2026-12-10T10:00:00.5000000Z ##[endgroup]\n"
            "preview\tRun the operation\t2026-12-10T10:00:01.0000000Z Uploading the tree\n"
            "preview\tRun the operation\t2026-12-10T10:00:09.0000000Z Ready: https://app-x.example\n"
            "preview\tKeep the result\t2026-12-10T10:00:10.0000000Z done\n")

# Done: a preview deploy, `--sha` among the arguments as the protocol writes it.
code, out, result, calls = play({"log": LOG_TEXT,
                                 "artifact": result_line(operation="deploy-preview", ok=True, exit=0,
                                                         url="https://app-x.example")},
                                "acme/app", "deploy-preview", "--", "--sha", SHA)
check("done-exit", code, 0)
check("done-result", (result or {}).get("url"), "https://app-x.example")
check("done-result-names-run", (result or {}).get("run"), URL)
dispatch = [c for c in calls if c[:2] == ["workflow", "run"]]
check("done-dispatched-once", len(dispatch), 1)
d = dispatch[0] if dispatch else []
check("done-dispatch-head", d[:7], ["workflow", "run", "sclaude-ship.yml", "--repo", "acme/app", "--ref", "main"])
fields = dict(d[i + 1].split("=", 1) for i in range(len(d)) if d[i] == "-f")
check("done-dispatch-fields", sorted(fields), ["argument", "operation", "request", "sha"])
check("done-dispatch-operation", fields.get("operation"), "deploy-preview")
check("done-dispatch-sha-taken-out", (fields.get("sha"), fields.get("argument")), (SHA, "[]"))
check_true("done-request-is-a-nonce", len(fields.get("request", "")) >= 16, fields.get("request"))
check("done-polled-the-list", len([c for c in calls if c[:2] == ["run", "list"]]), 3)
check_true("done-list-by-workflow", all("sclaude-ship.yml" in c for c in calls if c[:2] == ["run", "list"]))
check("done-downloaded", [c for c in calls if c[:2] == ["run", "download"]][0][2:],
      ["42", "--repo", "acme/app", "--name", "sclaude-result", "--dir"] + [c for c in calls if c[:2] == ["run", "download"]][0][-1:])
check("done-says-waiting-once", out.count("waiting for its run"), 1)
check_true("done-prints-step-log", "Uploading the tree\nReady: https://app-x.example\n" in out, out)
check_true("done-leaves-other-steps", "checking" not in out and "done\n" not in out, out)
check_true("done-leaves-the-step-script-out", "##[group]" not in out and "{0}" not in out, out)
check_true("done-no-reviewer", "reviewer" not in out, out)

# A run held for a reviewer: said once, with its link.
code, out, result, _ = play({"statuses": [["waiting", ""], ["waiting", ""], ["in_progress", ""], ["completed", "success"]],
                             "artifact": result_line(operation="deploy-prod", ok=True, exit=0)},
                            "acme/app", "deploy-prod", "--sha", SHA)
check("reviewer-exit", code, 0)
check("reviewer-said-once", out.count("waits for a reviewer's approval: " + URL), 1)
check("reviewer-last-line-ok", (result or {}).get("ok"), True)

# Refused by the workflow: exit 3, the reason in the line.
code, out, result, _ = play({"statuses": [["completed", "failure"]],
                             "artifact": result_line(operation="deploy-prod", ok=False, exit=3,
                                                     refused="%s is not the head of main" % SHA)},
                            "acme/app", "deploy-prod", "--sha", SHA)
check("refused-exit", code, 3)
check_true("refused-reason", "not the head of main" in (result or {}).get("refused", ""), result)

# An operation this workflow does not know: exit 4.
code, out, result, _ = play({"statuses": [["completed", "failure"]],
                             "artifact": result_line(operation="hand-over", ok=False, exit=4, refused="unknown")},
                            "acme/app", "hand-over", "--", "KEY")
check("unknown-exit", code, 4)

# The tool failed: its own exit code.
code, out, result, _ = play({"statuses": [["completed", "failure"]],
                             "artifact": result_line(operation="db-push", ok=False, exit=2)},
                            "acme/app", "db-push", "--", "--scope", "preview", "--sha", SHA)
check("tool-failed-exit", code, 2)
check("tool-failed-line", (result or {}).get("exit"), 2)

# A run that ended without its artifact: a failure, said, with a line still last.
code, out, result, _ = play({"statuses": [["completed", "cancelled"]], "artifact": None},
                            "acme/app", "deploy-prod", "--sha", SHA)
check("no-artifact-exit", code, 1)
check_true("no-artifact-said", "ended (cancelled) without a readable sclaude-result artifact" in out, out)
check("no-artifact-line", ((result or {}).get("ok"), (result or {}).get("url")), (False, URL))

# Never found: dispatched, but no run of that name within the wait.
code, out, result, calls = play({"appear_after": None}, "acme/app", "vercel-read", "--", "env", "ls",
                                find_wait="0.3")
check("never-found-exit", code, 1)
check_true("never-found-said", "no run named 'sclaude vercel-read " in out, out)
check("never-found-line", (result or {}).get("exit"), 1)
check_true("never-found-looked", [c for c in calls if c[:2] == ["run", "list"]])

# Never dispatched: gh refused, the reason said.
code, out, result, calls = play({"dispatch_fails": True}, "acme/app", "vercel-read")
check("no-dispatch-exit", code, 1)
check_true("no-dispatch-said", "could not dispatch sclaude-ship.yml on acme/app (main): HTTP 422" in out, out)
check("no-dispatch-no-list", [c for c in calls if c[:2] == ["run", "list"]], [])

# No default branch to dispatch from.
code, out, result, calls = play({"api": {}}, "acme/app", "vercel-read")
check("no-branch-exit", code, 1)
check_true("no-branch-said", "could not read the default branch of acme/app" in out, out)

# A run that does not end within the timeout is cancelled — left queued for
# a reviewer it would act later — and we fail, saying whether it went.
code, out, result, calls = play({"statuses": [["in_progress", ""]]}, "acme/app", "deploy-prod", "--sha", SHA, timeout="0.3")
check("timeout-exit", code, 1)
check_true("timeout-said", "did not end within" in out and URL in out, out)
check("timeout-cancelled", [c[:3] for c in calls if c[:2] == ["run", "cancel"]], [["run", "cancel", "42"]])
check_true("timeout-cancel-refused-said", "may still act once approved" in out, out)

# Usage.
p = subprocess.run([sys.executable, READER, "acme/app"], capture_output=True, text=True)
check("usage-exit", p.returncode, 2)


# check(): what doctor says.
def doctor(api):
    with open(SCENARIO, "w") as fh:
        json.dump({"api": api}, fh)
    env = dict(os.environ, SCLAUDE_VAULT_GH=GH, FAKE_SCENARIO=SCENARIO, FAKE_STATE=STATE, FAKE_LOG=LOG)
    p = subprocess.run([sys.executable, READER, "check", "acme/app"], env=env, capture_output=True, text=True)
    return p.returncode, [x.split("\t") for x in p.stdout.strip().splitlines()]


VARS = 'repos/acme/app/environments/%s/variables?per_page=30 --jq .variables[] | "\\(.name)=\\(.value)"'
good = dict(DEFAULT, **{
    "repos/acme/app/contents/.github/workflows/sclaude-ship.yml?ref=main --jq .sha": ["abc\n", 0],
    "repos/acme/app --jq .permissions.admin": ["false\n", 0]})
for env in ("preview", "production"):
    good["repos/acme/app/environments/%s" % env] = [json.dumps({"deployment_branch_policy": {
        "protected_branches": False, "custom_branch_policies": True}}), 0]
    good["repos/acme/app/environments/%s/deployment-branch-policies" % env] = [json.dumps({
        "branch_policies": [{"name": "main", "type": "branch"}]}), 0]
    good["repos/acme/app/environments/%s/secrets?per_page=30 --jq .secrets[].name" % env] = [
        "VERCEL_TOKEN\nSUPABASE_ACCESS_TOKEN\nSUPABASE_DB_PASSWORD\n", 0]
    good[VARS % env] = ["VERCEL_ORG_ID=team_1\nVERCEL_PROJECT_ID=prj_1\nSUPABASE_PROJECT_REF=ref%s\n" % env, 0]
code, rows = doctor(good)
check("check-exit", code, 0)
check("check-all-ok", sorted({r[0] for r in rows}), ["ok"])
check("check-rows", len(rows), 4)

bad = dict(good, **{
    "repos/acme/app/contents/.github/workflows/sclaude-ship.yml?ref=main --jq .sha": ["", 1],
    "repos/acme/app/environments/preview": [json.dumps({"deployment_branch_policy": None}), 0],
    "repos/acme/app/environments/production/secrets?per_page=30 --jq .secrets[].name": ["VERCEL_TOKEN\n", 0],
    "repos/acme/app --jq .permissions.admin": ["true\n", 0]})
code, rows = doctor(bad)
said = "\n".join("\t".join(r) for r in rows)
check_true("check-no-workflow", "bad\t.github/workflows/sclaude-ship.yml is not on main" in said, said)
check_true("check-any-branch", "bad\tthe environment preview gives its keys to any branch" in said, said)
check_true("check-missing-secrets", "warn\tthe environment production has no SUPABASE_ACCESS_TOKEN, SUPABASE_DB_PASSWORD" in said, said)
check_true("check-admin-token", "bad\tthis machine's gh token can administer acme/app" in said, said)
check_true("check-says-what-to-do", all(len(r) == 3 and r[2] for r in rows if r[0] != "ok"), said)

# Two hosting projects: a rollback would list and follow the wrong one.
code, rows = doctor(dict(good, **{VARS % "production": ["VERCEL_PROJECT_ID=prj_2\n", 0]}))
said = "\n".join("\t".join(r) for r in rows)
check_true("check-two-projects", "warn\tpreview and production name different VERCEL_PROJECT_IDs" in said, said)

del bad["repos/acme/app/environments/preview"]
code, rows = doctor(bad)
check_true("check-no-environment", ["bad", "the environment preview does not exist",
                                    "create it in Settings → Environments → preview"] in rows, rows)

finish()
