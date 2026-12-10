#!/usr/bin/env python3
# The key broker (sclaude/lib/core/key_broker.py) and the product's keys
# (product_secrets.py): which key a call gets by the session's step and the
# command, what is refused and what is noted; the step read from the session's
# claude, which sclaude names it to (SCLAUDE_STEP_KIND, claude_launch in
# pane.sh); a session's own vercel or supabase noted by the step's hook, not
# refused; and the list's reads being reads the hook lets through.

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib")
HOOKS = os.path.join(ROOT, "sclaude", "hooks")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401
import key_broker  # noqa: E402
import product_secrets  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


def key(name, rights, broker=True, service="vercel"):
    return {"name": name, "service": service, "rights": rights, "scope": None, "var": name,
            "as": "VERCEL_TOKEN", "value": name, "sessions": True, "broker": broker}


RO, RW = key("ro", "read"), key("rw", "write")


def decided(args, step, keys, write=False, service="vercel"):
    k, how, refusal, more = key_broker.decide(service, args, write, step, keys)
    return (k["name"] if k else None, how, bool(refusal), more)


# --- the table ---------------------------------------------------------------
check("listed-read-step-write-key", decided(["ls"], "plan", [RW]), ("rw", "listed", False, "rw"))
check("listed-weakest", decided(["env", "ls"], "plan", [RW, RO]), ("ro", "listed", False, None))
check("listed-write-step", decided(["ls"], "code", [RW]), ("rw", "listed", False, None))
check("vercel-deploy-refused", decided(["--prod"], "code", [RW], write=True)[2], True)
check("vercel-logs-listed", decided(["logs", "x"], "plan", [RW]), ("rw", "listed", False, "rw"))
check("unknown-step-reads-listed", decided(["ls"], key_broker.UNKNOWN, [RW]), ("rw", "listed", False, "rw"))
check("unknown-step-no-write", decided(["storage", "cp"], key_broker.UNKNOWN, [key("s", "write", service="supabase")],
                                       write=True, service="supabase")[2], True)
check("supabase-local-reset-no-key", decided(["db", "reset"], "code", [key("s", "write", service="supabase")],
                                             service="supabase"), (None, "local", False, None))
check("supabase-linked-eq-reset-ships", decided(["migration", "up", "--linked=true"], "plan",
                                                [key("s", "write", service="supabase")], service="supabase")[2], True)
check("supabase-linked-reset-ships", decided(["db", "reset", "--linked"], "code",
                                             [key("s", "write", service="supabase")], service="supabase")[2], True)
check("vercel-project-inspect-listed", decided(["project", "inspect", "app"], "plan", [RO]),
      ("ro", "listed", False, None))
check("vercel-project-inspect-unnamed-refused", decided(["project", "inspect"], "plan", [RO])[2], True)
check("vercel-project-inspect-yes-unnamed-refused", decided(["projects", "inspect", "--yes"], "plan", [RO])[2], True)
check("vercel-change-ships", decided(["env", "add", "X"], "code", [RW], write=True)[2], True)
check("supabase-repair-ships", decided(["migration", "repair"], "code", [SB_RW := key("srw0", "write", service="supabase")],
                                       write=True, service="supabase")[2], True)
check("own-flag-refused", decided(["ls", "--token", "x"], "code", [RW])[2], True)
check("own-flag-eq-refused", decided(["ls", "--scope=t"], "review", [RW])[2], True)
SB_RO = key("sro", "read", service="supabase")
SB_RW = key("srw", "write", service="supabase")
check("off-list-read-key", decided(["storage", "ls"], "plan", [SB_RW, SB_RO], service="supabase"),
      ("sro", "handed", False, None))
check("off-list-read-no-read-key-read-step",
      decided(["storage", "ls"], "plan", [SB_RW], service="supabase")[2], True)
check("off-list-read-no-read-key-write-step",
      decided(["storage", "ls"], "code", [SB_RW], service="supabase"), ("srw", "handed", False, "srw"))
check("off-list-write-read-step",
      decided(["storage", "cp", "a", "b"], "plan", [SB_RW], write=True, service="supabase")[2], True)
check("off-list-write-write-step",
      decided(["storage", "cp", "a", "b"], "review", [SB_RO, SB_RW], write=True, service="supabase"),
      ("srw", "handed", False, None))
check("supabase-push-refused", decided(["db", "push"], "code", [SB_RW], service="supabase")[2], True)
check("unknown-step-reads", decided(["storage", "ls"], "mystery", [SB_RW], service="supabase")[2], True)
check("person-anything", decided(["--prod"], None, [RO, RW], write=True), ("rw", "person", False, None))
SIMPLE = key("plain", "write", broker=False, service="supabase")
check("simple-mode", decided(["storage", "ls"], "plan", [SIMPLE], service="supabase"),
      ("plain", "simple", False, None))
check("simple-still-no-ship", decided(["db", "push"], "plan", [SIMPLE], service="supabase")[2], True)

# The list's reads are reads the step's hook lets through, less logs.
tree = ast.parse(open(os.path.join(HOOKS, "forbidden-commands.py")).read())
hook_reads = next(ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "VERCEL_READS")
check("listed-is-hook-reads", key_broker.LISTED["vercel"], hook_reads)

# --- the product's keys --------------------------------------------------------
work = tempfile.mkdtemp(prefix="sclaude-key-broker-")
try:
    repo = os.path.join(work, "repo")
    os.makedirs(os.path.join(repo, ".sclaude"))
    os.makedirs(os.path.join(repo, ".secrets"))
    with open(os.path.join(repo, ".secrets", "env"), "w") as fh:
        fh.write("VERCEL_TOKEN=all\nVERCEL_RO=ro\nSB_DEV=dev\nSB_PROD=prod\nOTHER=x\n")

    def config(spec):
        with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
            json.dump({"secrets": spec, "environments": {"live": {"protected": True}}}, fh)

    config(".secrets/env")
    _f, _v, keys = product_secrets.load(repo)
    check("string-form-keys", sorted(k["name"] for k in keys), ["VERCEL_TOKEN"])
    check("string-form-orchestrator", product_secrets.orchestrator_env(repo)["OTHER"], "x")

    config({"file": ".secrets/env", "keys": {
        "v-ro": {"service": "vercel", "rights": "read", "var": "VERCEL_RO"},
        "v-rw": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"},
        "s-dev": {"service": "supabase", "rights": "write", "scope": "dev", "var": "SB_DEV"},
        "s-live": {"service": "supabase", "rights": "write", "scope": "live", "var": "SB_PROD",
                   "broker": False}}})
    _f, _v, keys = product_secrets.load(repo)
    by = {k["name"]: k for k in keys}
    check("protected-scope-closed", (by["s-dev"]["sessions"], by["s-live"]["sessions"]), (True, False))
    check("broker-flag", (by["v-rw"]["broker"], by["s-live"]["broker"]), (True, False))
    env = product_secrets.orchestrator_env(repo)
    check("orchestrator-strongest", env["VERCEL_TOKEN"], "all")
    check("orchestrator-other", (env.get("OTHER"), "VERCEL_RO" in env), ("x", False))

    check("mask", product_secrets.masked(repo, "token all and ro, prod=prod"),
          "token all and ro, prod=prod")  # values shorter than 6 stay
    with open(os.path.join(repo, ".secrets", "env"), "a") as fh:
        fh.write("LONG_TOKEN=abcdef123456==\n")
    check("mask-long", product_secrets.masked(repo, "x abcdef123456== y"), "x *** y")
    with open(os.path.join(repo, ".secrets", "env"), "a") as fh:
        fh.write("STRIPE_SK=sk_live_123456\nNODE_ENV=production\n")
    check("mask-any-name-plain-settings", product_secrets.masked(repo, "sk_live_123456 for production"),
          "*** for production")
    r = subprocess.run(["bash", "-c", 'REPO="$1"; source "$2/core/project.sh"; ( secrets_export; printf "%s" "$LONG_TOKEN" )',
                        "x", repo, LIB], capture_output=True, text=True)
    check("trailing-equals-kept", r.stdout, "abcdef123456==")

    # --- a call from a session: its claude names the step ---------------------
    # A fake claude (a process called claude, holding SCLAUDE_STEP_KIND) runs
    # the broker; a fake vercel prints the key it was given.
    bin_dir = os.path.join(work, "bin")
    os.makedirs(bin_dir)
    with open(os.path.join(bin_dir, "vercel"), "w") as fh:
        fh.write('#!/bin/sh\necho "token=$VERCEL_TOKEN args=$*"\n')
    os.chmod(os.path.join(bin_dir, "vercel"), 0o755)
    claude = os.path.join(bin_dir, "claude")
    shutil.copy(shutil.which("bash"), claude)
    tree_dir = os.path.join(work, "tree")
    os.makedirs(os.path.join(tree_dir, ".sclaude", "local", "feature"))
    os.makedirs(os.path.join(repo, ".vercel"))
    with open(os.path.join(repo, ".vercel", "project.json"), "w") as fh:
        fh.write('{"projectName": "p", "orgId": "team_x"}')

    def session(step, *args):
        env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"], REPO=repo,
                   CLAUDE_PROJECT_DIR=tree_dir, SCLAUDE_STEP_KIND=step, VERCEL_TOKEN="leaked")
        inner = "%s %s %s" % (sys.executable, os.path.join(LIB, "core", "key_broker.py"),
                              " ".join(args))
        # The session's shell overrides the step: the broker reads claude's.
        return subprocess.run([claude, "-c", "SCLAUDE_STEP_KIND=review %s; true" % inner],
                              cwd=tree_dir, env=env, capture_output=True, text=True, timeout=30)

    r = session("plan", "vercel", "ls")
    check("session-listed", r.stdout.strip(), "token=ro args=ls --scope team_x")
    # Keys for Vercel alone: a Supabase call is not refused for want of one.
    config({"file": ".secrets/env", "keys": {
        "v-ro": {"service": "vercel", "rights": "read", "var": "VERCEL_RO"},
        "v-rw": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"}}})
    r = session("plan", "supabase", "projects", "list")
    check("other-service-unkeyed-runs", "refused" in r.stderr, False)
    r = session("plan", "vercel", "--prod")
    check("session-ship-refused", ("refused" in r.stderr, r.stdout), (True, ""))
    feature = os.path.join(tree_dir, ".sclaude", "local", "feature")
    log = open(os.path.join(feature, "friction.log")).read()
    check("refusal-in-friction", "key-broker" in log and "vercel --prod" in log, True)
    rows = [json.loads(line) for line in open(os.path.join(feature, "history.jsonl"))]
    check("refusal-in-history", [(r["what"], r["op"], r["step"]) for r in rows],
          [("key.vercel", "refused", "plan")])
    # In a feature built in parts the row names its part, as history_add's do.
    with open(os.path.join(feature, "state.json"), "w") as fh:
        json.dump({"parts": {"total": 2, "current": 2, "2": {"branch": "f-2"}}}, fh)
    session("plan", "vercel", "--prod")
    last = json.loads(open(os.path.join(feature, "history.jsonl")).readlines()[-1])
    check("history-row-part", (last.get("part"), last.get("part_branch")), ("2", "f-2"))

    # --- the step's hook notes a call past the broker, and lets it run --------
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)

    def hook(command):
        payload = {"tool_name": "Bash", "tool_input": {"command": command},
                   "hook_event_name": "PreToolUse", "cwd": tree_dir}
        return subprocess.run([sys.executable, os.path.join(HOOKS, "forbidden-commands.py"),
                               "--step", "review", "--root", repo],
                              input=json.dumps(payload), text=True, capture_output=True,
                              timeout=20, env=dict(os.environ, CLAUDE_PROJECT_DIR=tree_dir))

    before = open(os.path.join(feature, "friction.log")).read()
    r = hook("vercel ls")
    after = open(os.path.join(feature, "friction.log")).read()
    check("bypass-allowed", '"deny"' in r.stdout, False)
    check("bypass-noted", "past the key broker" in after[len(before):], True)
    config({"file": ".secrets/env", "keys": {
        "v-rw": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"},
        "s-dev": {"service": "supabase", "rights": "write", "scope": "dev", "var": "SB_DEV"}}})
    hook("supabase migration list")
    check("linked-default-noted", open(os.path.join(feature, "friction.log")).read().count("past the key broker"), 2)
    after = open(os.path.join(feature, "friction.log")).read()
    hook("sclaude vercel ls")
    hook("supabase migration up --local")
    check("broker-and-local-not-noted", open(os.path.join(feature, "friction.log")).read(), after)
finally:
    shutil.rmtree(work, ignore_errors=True)

finish()
