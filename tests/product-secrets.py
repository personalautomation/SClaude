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
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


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
check("rollback-sites", ROLLBACK.count("secrets_export"), 5)

# What the person sends a session: one of the product's keys, or a key's own
# shape, stops the prompt (sclaude/hooks/prompt-secrets.py), named but never shown.
import json  # noqa: E402

HOOK = os.path.join(ROOT, "sclaude", "hooks", "prompt-secrets.py")


def prompt(cwd, text):
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({"prompt": text, "cwd": cwd}),
                       capture_output=True, text=True)
    return json.loads(r.stdout) if r.stdout.strip() else None


with tempfile.TemporaryDirectory() as repo:
    subprocess.run(["git", "init", "-q", repo], check=True)
    for d in (".sclaude", ".secrets"):
        os.makedirs(os.path.join(repo, d))
    with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
        fh.write('{"secrets": ".secrets/env"}')
    with open(os.path.join(repo, ".secrets", "env"), "w") as fh:
        fh.write("VERCEL_TOKEN=Zq81kLm2Pw0aXc\nNODE_ENV=production\nSHORT=ab\n"
                 "SITE_URL=http://localhost:3000\nSTRIPE_SECRET=Qp4Lm9Zx2Wv7\n"
                 "NEXTAUTH_URL=http://localhost:3000/a\nSTRIPE_PUBLISHABLE_KEY=pk_test_abcdef\n"
                 "DB_PASSWORD=hunter77x\nREDIS_KEY_PREFIX=myapp:cache:v2\nPUBLIC_API_SECRET=Zp0Zp0Zp0Zp0\nSUPABASE_DATABASE_URL=postgres://u:pw9@h/db\nAPP_PASS=devkey1\n")
    tree = os.path.join(repo, "tree")
    subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "x"], check=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
    subprocess.run(["git", "-C", repo, "worktree", "add", "-q", tree], check=True)

    got = prompt(tree, "the deploy failed:\n  token Zq81kLm2Pw0aXc rejected")
    check("prompt-file-value", got and got["decision"], "block")
    check("prompt-names-var", "VERCEL_TOKEN" in got["reason"] and "Zq81kLm2Pw0aXc" not in got["reason"], True)
    check("prompt-setting-passes", prompt(tree, "run it with NODE_ENV production, ab"), None)
    check("prompt-setting-in-file-passes", prompt(tree, "open http://localhost:3000 please"), None)
    check("prompt-url-named-auth-passes", prompt(tree, "http://localhost:3000/a/login fails"), None)
    # Only the keys sclaude knows stop a message; another variable of the
    # file, secret-named or not, is not guessed at.
    check("prompt-other-variable-passes", prompt(tree, "the webhook said Qp4Lm9Zx2Wv7 is wrong"), None)
    got = prompt(tree, "mysql -uroot -pZq81kLm2Pw0aXc db")
    check("prompt-key-after-a-flag", got and "VERCEL_TOKEN" in got["reason"], True)
    sys.path.insert(0, os.path.join(ROOT, "sclaude", "lib", "core"))
    from product_secrets import digest  # noqa: E402

    def launched(text, own):
        r = subprocess.run([sys.executable, HOOK], input=json.dumps({"prompt": text, "cwd": tree}),
                           capture_output=True, text=True,
                           env=dict(os.environ, SCLAUDE_PROMPT_SHA256=own))
        return json.loads(r.stdout) if r.stdout.strip() else None

    own = "step 1: the issue pastes a log"
    # claude_launch hashes the argument's bytes; claude hands the hook the
    # text, its line ends maybe changed: the two must agree.
    # Every session claude_launch opens gets the stop: put into its settings,
    # or in settings of its own ahead of the prompt, which stays last.
    from product_secrets import with_key_stop  # noqa: E402
    got = with_key_stop("/h/p.py", ["-n", "x", "--settings", '{"hooks": {"PreToolUse": []}}', "go"])
    check("key-stop-merged", [got[-1], len(got), "/h/p.py" in json.loads(got[3])["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]],
          ["go", 5, True])
    got = with_key_stop("/h/p.py", ["-n", "x", "go"])
    check("key-stop-own-settings", [got[0], got[-1], "UserPromptSubmit" in got[1]], ["--settings", "go", True])
    got = with_key_stop("/h/prompt-secrets.py", with_key_stop("/a b/prompt-secrets.py",
                    with_key_stop("/h/prompt-secrets.py", ["--settings", "{}", "go"])))
    check("key-stop-once-any-path", len(json.loads(got[1])["hooks"]["UserPromptSubmit"]), 1)
    bad = ["--settings", "[1]", "go"]
    check("key-stop-unreadable-settings-none", with_key_stop("/h/prompt-secrets.py", bad), None)
    check("key-stop-wrong-shape-none",
          with_key_stop("/h/prompt-secrets.py", ["--settings", '{"hooks": {"UserPromptSubmit": {}}}', "go"]), None)
    got = with_key_stop("/h/prompt-secrets.py", ["--settings", json.dumps(
        {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 /x/my-prompt-secrets.py"}]}]}}), "go"])
    check("key-stop-other-hook-kept", len(json.loads(got[1])["hooks"]["UserPromptSubmit"]), 2)
    check("key-stop-equals-form-none", with_key_stop("/h/prompt-secrets.py", ["--settings={}", "go"]), None)
    got = with_key_stop("/h/prompt-secrets.py", ["--settings", json.dumps(
        {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "prompt", "prompt": "x"}]}]}}), "go"])
    check("key-stop-beside-prompt-hook", len(json.loads(got[1])["hooks"]["UserPromptSubmit"]), 2)
    shell_side = subprocess.run([sys.executable, os.path.join(ROOT, "sclaude", "lib", "core", "product_secrets.py"),
                                 "digest"], input=(own + "\r\n").encode(), capture_output=True).stdout.decode().strip()
    check("prompt-digest-sides-agree", shell_side, digest(own + "\n"))
    check("prompt-own-launch-passes", launched(own + "\n", digest(own.encode())), None)
    shaped = own + " with ghp_" + "a1B2" * 9
    got = launched(shaped, digest(shaped.encode())) or {}
    check("prompt-own-launch-warns-of-shapes", "decision" not in got and "GitHub" in got.get("systemMessage", ""), True)
    with_key = own + " and the token Zq81kLm2Pw0aXc"
    got = launched(with_key, digest(with_key.encode()))
    check("prompt-own-launch-warns-of-keys", (got or {}).get("decision") is None
          and "VERCEL_TOKEN" in (got or {}).get("systemMessage", ""), True)
    got = prompt(tree, "sk-ant-api03-" + "x" * 40)
    check("prompt-anthropic-once", got and got["reason"].count("API key"), 1)
    check("prompt-plain-passes", prompt(tree, "why does the list load slowly?"), None)
    got = prompt(tree, "here: ghp_" + "a1B2" * 9)
    check("prompt-shape", got and "a GitHub token" in got["reason"], True)
    got = prompt(tree, "-----BEGIN OPENSSH PRIVATE KEY-----\nabc")
    check("prompt-private-key", got and "a private key" in got["reason"], True)
    os.remove(os.path.join(repo, ".secrets", "env"))
    check("prompt-unreadable-file-passes", prompt(tree, "token Zq81kLm2Pw0aXc"), None)
    check("prompt-broken-payload-passes",
          subprocess.run([sys.executable, HOOK], input="not json", capture_output=True,
                         text=True).stdout, "")

finish()
