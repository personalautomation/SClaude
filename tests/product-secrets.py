#!/usr/bin/env python3
# The product's secrets file (`secrets` in its config): secrets_export in
# project.sh exports its variables into the subshell that calls it and nowhere
# else, product_secrets.py parses it without running it, and the hosting
# commands of the ship modules call it. Also the Vercel link's team as the
# deploy's --scope (vercel_project_flag).

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib")
failures = []


def check(name, got, want):
    if got != want:
        failures.append(name)
        print("FAIL %s: got %r, want %r" % (name, got, want))


def run(repo, body):
    script = 'REPO="$1"; source "$2/core/project.sh"; source "$2/ship/vercel.sh"\n' + body
    return subprocess.run(["bash", "-c", script, "x", repo, LIB],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)


with tempfile.TemporaryDirectory() as repo:
    for d in (".sclaude", ".vercel", ".secrets"):
        os.makedirs(os.path.join(repo, d))
    with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
        fh.write('{"secrets": ".secrets/env"}')
    with open(os.path.join(repo, ".secrets", "env"), "w") as fh:
        fh.write('export A_TOK="x=y z"\nB=plain # note\n# a comment\nnot a pair\n'
                 "C='$(touch ran)'\n")
    with open(os.path.join(repo, ".vercel", "project.json"), "w") as fh:
        fh.write('{"projectName": "p1", "orgId": "team_1"}')

    r = run(repo, '( secrets_export; printf "%s|%s|%s\\n" "$A_TOK" "$B" "$C" ); '
                  'printf "out:%s\\n" "${A_TOK:-}"')
    lines = r.stdout.splitlines()
    check("exported", lines[:1], ["x=y z|plain|$(touch ran)"])
    check("not-outside", lines[1:2], ["out:"])
    check("never-run", os.path.exists(os.path.join(repo, "ran")), False)
    check("bad-line-named", "line 4" in r.stderr and "not a pair" not in r.stderr, True)

    r = run(repo, 'printf "%s\\n" "$(vercel_project_flag)"')
    check("scope", r.stdout.strip(), "--project p1 --scope team_1")

    os.remove(os.path.join(repo, ".secrets", "env"))
    r = run(repo, "( secrets_export; echo went-on )")
    check("missing-goes-on", r.stdout.strip(), "went-on")
    check("missing-said", "logins are used" in r.stderr, True)

    with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
        fh.write("{}")
    r = run(repo, "( secrets_export; echo quiet )")
    check("no-key-quiet", (r.stdout.strip(), r.stderr), ("quiet", ""))

# Every hosting command calls it in its own subshell.
def read(rel):
    with open(os.path.join(LIB, rel)) as fh:
        return fh.read()

VERCEL, ROLLBACK = read("ship/vercel.sh"), read("ship/rollback.sh")
check("run-block", "    secrets_export\n    for cmd in" in VERCEL, True)
check("apply-preview", "secrets_export\n       cd \"$wt\" && eval \"$cmd\"" in VERCEL, True)
check("rollback-sites", ROLLBACK.count("secrets_export"), 4)

if failures:
    print("%d check(s) failed" % len(failures))
    sys.exit(1)
print("All checks passed.")
