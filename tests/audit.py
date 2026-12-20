#!/usr/bin/env python3
#
# A test bench for the product's audit trail (sclaude/lib/core/audit.py) and
# its writers: history_add and session_runs in state.sh, the hooks' refusals
# (_friction.note) and a session's launch and end (audit_session in pane.sh).
#
# What is guarded: every line chains onto the one before; a line changed,
# removed or slipped in is found, and where; the trail lives in the
# feature's own tree, and a tree with no feature gets none; and a writer that
# cannot write never fails the work.
#
# Run it with: python3 tests/audit.py
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "sclaude", "lib")
sys.path.insert(0, os.path.join(LIB, "core"))
import audit  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "lib"))
from tally import check, check_true, finish  # noqa: E402

ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(*args):
    subprocess.run(["git"] + list(args), check=True, env=ENV, capture_output=True)


def lines(tree):
    with open(audit.path_of(tree), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write(tree, rows):
    with open(audit.path_of(tree), "w", encoding="utf-8") as fh:
        fh.writelines(audit.canonical(r) + "\n" for r in rows)


def main():
    root = tempfile.mkdtemp()
    try:
        home = os.path.join(root, "product")
        os.makedirs(home)
        git("-C", home, "init", "-qb", "main")
        git("-C", home, "commit", "-q", "--allow-empty", "-m", "start")
        tree = os.path.join(root, "feature-tree")
        git("-C", home, "worktree", "add", "-q", "-b", "feat/1-a", tree)
        feature = os.path.join(tree, ".sclaude", "local", "feature")
        os.makedirs(feature)
        state = os.path.join(feature, "state.json")
        with open(state, "w") as fh:
            json.dump({"feature": "1-a"}, fh)

        chain_checks(home, tree)
        writer_checks(tree, state)
        tamper_checks(tree)
        published_checks(tree, state)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    finish()


def chain_checks(home, tree):
    check("an empty trail is whole", audit.verify(tree), (0, "", None))
    check_true("a worktree's entry is written", audit.add(tree, {"kind": "history", "what": "plan", "op": "open"}))
    check_true("a second one", audit.add(tree, {"kind": "history", "what": "plan", "op": "finish"}))
    rows = lines(tree)
    check("the trail is in the feature's tree",
          [r["op"] for r in rows], ["open", "finish"])
    check("the main checkout, holding no feature, gets none",
          (audit.add(home, {"kind": "x"}), os.path.exists(audit.path_of(home))), (False, False))
    check("the first line follows nothing, the second the first",
          (rows[0]["prev"], rows[1]["prev"]), ("", rows[0]["hash"]))
    check("each hash is the line's own", [r["hash"] == audit.digest(r) for r in rows], [True, True])
    count, head, broken = audit.verify(tree)
    check("verify: whole, with the last line's hash as its head", (count, head, broken), (2, rows[1]["hash"], None))


def writer_checks(tree, state):
    before = len(lines(tree))
    script = """
set -u
LIB=%(lib)s
source "$LIB/core/state.sh"
history_add "$1" qa in by=person
history_add "$1" edge "plan code" by=go
session_runs "$1" steps.code open s-1
""" % {"lib": LIB}
    run = subprocess.run(["bash", "-c", script, "bash", state], capture_output=True, text=True)
    check("history_add and session_runs run", run.returncode, 0)
    new = lines(tree)[before:]
    check("history rows reach the trail; a way on a map does not",
          [(r["kind"], r["what"], r["op"]) for r in new],
          [("history", "qa", "in"), ("history", "steps.code", "open")])
    check("a row keeps its own fields", new[0].get("by"), "person")
    with open(os.path.join(os.path.dirname(state), "history.jsonl")) as fh:
        check("the feature's own history is as before: three lines", len(fh.readlines()), 3)

    # A hook's refusal, as Claude Code calls it, with the tree as its project.
    before = len(lines(tree))
    hooks = os.path.join(LIB, "..", "hooks")
    probe = ("import sys; sys.path.insert(0, %r); import _friction; "
             "_friction.heard({'hook_event_name': 'PreToolUse'}); "
             "_friction.note('code', 'rule', 'git push --force', 'refused here')" % hooks)
    subprocess.run([sys.executable, "-c", probe], check=True,
                   env=dict(ENV, CLAUDE_PROJECT_DIR=os.path.realpath(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(state)))))))
    new = lines(tree)[before:]
    check("a hook's refusal is on the trail",
          [(r["kind"], r["step"], r["subject"]) for r in new],
          [("refused", "code", "git push --force")])

    # Who answered: at the terminal, the person the tree's git names; from the
    # phone, the Telegram user the bot wrote beside the reply (ask_by in io.sh).
    git("-C", tree, "config", "user.name", "Ana Tester")
    git("-C", tree, "config", "user.email", "ana@example.com")
    channel = os.path.join(os.path.dirname(tree), "channel")
    os.makedirs(os.path.join(channel, "ask", "1-a"))
    with open(os.path.join(channel, "ask", "1-a", "answer.json"), "w") as fh:
        json.dump({"reply": "y", "id": "q", "by": "Ana (@ana) telegram:42"}, fh)
    script = """
LIB=%(lib)s
source "$LIB/core/io.sh"
cd "$1"
ask_by tty; ASK_DIR="$2" ASK_SLUG=1-a ask_by channel; ASK_DIR="$2" ASK_SLUG=2-b ask_by channel
""" % {"lib": LIB}
    run = subprocess.run(["bash", "-c", script, "bash", tree, channel], capture_output=True, text=True)
    check("who answered, at the terminal and from the phone",
          run.stdout.splitlines(),
          ["Ana Tester <ana@example.com>", "Ana (@ana) telegram:42", "phone"])

    # A session's launch and end: the launch's hash and the transcript's.
    before = len(lines(tree))
    fake = os.path.join(os.path.dirname(tree), "home")
    transcripts = os.path.join(fake, ".claude", "projects")
    os.makedirs(transcripts)
    script = """
set -u
LIB=%(lib)s
source "$LIB/core/state.sh"
source "$LIB/core/pane.sh"
cd "$1"
mkdir -p "$(transcript_dir "$PWD")"
printf '{"type":"assistant","version":"9.9.9"}\\n' > "$(transcript_dir "$PWD")/s-2.jsonl"
SCLAUDE_STEP_KIND=code audit_session "$PWD" start s-2 --session-id s-2 --model opus "the prompt"
audit_session "$PWD" end s-2 0
SCLAUDE_STEP_KIND=code audit_session "$PWD" start s-3 --model opus --model sonnet "$(head -c 140000 /dev/zero | tr '\\0' x)"
""" % {"lib": LIB}
    run = subprocess.run(["bash", "-c", script, "bash", tree], capture_output=True, text=True,
                         env=dict(ENV, HOME=fake))
    check("audit_session runs", (run.returncode, run.stderr), (0, ""))
    new = lines(tree)[before:]
    import hashlib
    launch = hashlib.sha256(b"--session-id\0s-2\0--model\0opus\0the prompt\0").hexdigest()
    check("a session's start: its step, model and the launch's hash",
          [(r["op"], r.get("step"), r.get("model"), r.get("launch_sha256")) for r in new[:1]],
          [("start", "code", "opus", launch)])
    check("and whose work it is", new[0].get("for"), "Ana Tester <ana@example.com>")
    said = b'{"type":"assistant","version":"9.9.9"}\n'
    check("its end: the transcript's hash and size and the Claude Code version it names",
          [(r["op"], r.get("transcript_sha256"), r.get("transcript_bytes"), r.get("claude"))
           for r in new[1:2]],
          [("end", hashlib.sha256(said).hexdigest(), str(len(said)), "9.9.9")])
    big = b"--model\0opus\0--model\0sonnet\0" + b"x" * 140000 + b"\0"
    check("a prompt past the 128 KiB one argument may hold is still recorded, "
          "with the model claude obeys (the last)",
          [(r.get("session"), r.get("model"), r.get("launch_sha256")) for r in new[2:]],
          [("s-3", "sonnet", hashlib.sha256(big).hexdigest())])

    out = subprocess.run([sys.executable, os.path.join(LIB, "core", "audit.py"), "report", tree],
                         capture_output=True, text=True)
    check("the report says the chain holds and lists the feature",
          (out.returncode, "intact" in out.stdout, "refused by rule: git push --force" in out.stdout,
           "session start s-2" in out.stdout), (0, True, True, True))


def tamper_checks(tree):
    rows = lines(tree)
    whole = list(rows)

    changed = [dict(r) for r in whole]
    changed[1]["op"] = "something else"
    write(tree, changed)
    check("a line changed is found", audit.verify(tree)[2], (2, "its content was changed"))

    write(tree, whole[:1] + whole[2:])
    check("a line removed is found", audit.verify(tree)[2], (2, "does not follow the line before"))

    forged = dict(whole[1], op="slipped in", prev=whole[1]["hash"])
    forged["hash"] = audit.digest(forged)
    write(tree, whole[:2] + [forged] + whole[2:])
    check("a line slipped in, its own hash right, is found by the next",
          audit.verify(tree)[2], (4, "does not follow the line before"))

    write(tree, whole)
    with open(audit.path_of(tree), "a") as fh:
        fh.write("{torn\n")
    check("a torn line is found", audit.verify(tree)[2], (len(whole) + 1, "not JSON"))
    out = subprocess.run([sys.executable, os.path.join(LIB, "core", "audit.py"), "verify", tree],
                         capture_output=True, text=True)
    check("verify exits 1 on a broken chain", out.returncode, 1)

    # Lines cut from the end leave a chain that holds; the head the issue
    # published is what is missing then.
    def report(rows, *how):
        write(tree, rows)
        done = subprocess.run([sys.executable, os.path.join(LIB, "core", "audit.py"), "report",
                               tree] + list(how), capture_output=True, text=True)
        return done.returncode, done.stdout
    code, said = report(whole, "--published", whole[1]["hash"])
    check("a published head in the trail: whole, and which line it is",
          (code, "is line 2 of %d" % len(whole) in said), (0, True))
    code, said = report(whole[:1], "--published", whole[1]["hash"])
    check("lines cut from the end: the published head is not in the trail",
          (code, "is not in this trail" in said), (1, True))
    code, said = report(whole, "--unpublished", "the feature has no issue")
    check("no published head: said, and the chain alone checked",
          (code, "not compared with the issue: the feature has no issue" in said), (0, True))

    # A torn last line, no newline after it: the next entry is a line of its own.
    write(tree, whole)
    with open(audit.path_of(tree), "a") as fh:
        fh.write("{torn")
    audit.add(tree, {"kind": "history", "what": "after", "op": "torn"})
    with open(audit.path_of(tree)) as fh:
        tail = fh.read().splitlines()[-2:]
    check("after a torn line the entry starts a line, from nothing",
          (tail[0], json.loads(tail[1])["prev"]), ("{torn", ""))
    # A last line that is JSON but no entry reads as torn too.
    write(tree, whole)
    with open(audit.path_of(tree), "a") as fh:
        fh.write("[]\n")
    check_true("after a line that is no entry the next is written",
               audit.add(tree, {"kind": "history", "what": "after", "op": "list"}))


def published_checks(tree, state):
    """The head the summary publishes (audit.summary through issue_sync.sh),
    kept when the trail no longer holds it, and read back by
    issue_audit_head for `sclaude audit`."""
    with open(os.path.join(LIB, "github", "issue_sync.sh"), encoding="utf-8") as fh:
        check_true("the head's shape is written and read in audit.py alone",
                   "<code>" not in "".join(l for l in fh if "head" in l))
    head = "ab" * 32
    script = """
set -u
source %(lib)s/core/state.sh
source %(lib)s/github/issue_sync.sh
gh_repo() { echo o/r; }
gh() { printf '%%s\\n' '<!-- sclaude:1-a -->' 'x' '%(line)s'; }
issue_audit_head "$1" 1-a; echo "rc=$?"
gh() { echo '<!-- sclaude:1-a -->'; }
issue_audit_head "$1" 1-a; echo "rc=$?"
""" % {"lib": LIB, "line": audit.summary(tree, "1-a", head)}

    def heads():
        return subprocess.run(["bash", "-c", script, "bash", tree], capture_output=True,
                              text=True).stdout.splitlines()
    check("no issue: said, nothing to compare", heads()[:2], ["the feature has no issue", "rc=1"])
    with open(state, "w") as fh:
        json.dump({"feature": "1-a", "issue": 7, "steps": {}}, fh)
    check("the head the summary published, and none yet",
          heads(), [head, "rc=0", "issue #7 names no head yet", "rc=1"])

    # A sync, its summary found on the issue as `before`: what it writes.
    written = os.path.join(os.path.dirname(state), "written")
    sync = """
set -uo pipefail
BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; BLUE=""; OFF=""
source "%(lib)s/core/ui.sh"; source "%(lib)s/core/state.sh"; source "%(lib)s/core/steps.sh"
source "%(lib)s/github/github.sh"; source "%(lib)s/github/issue_sync.sh"
info() { :; }; warn() { :; }
gh_repo() { echo o/r; }
gh() {
  case "$*" in
    *"--paginate --jq"*) printf '123\n%%s\n' "$BEFORE" ;;
    *"-X PATCH"*) printf '%%s' "${@: -1}" > "%(written)s" ;;
  esac
}
issue_sync "$1"
""" % {"lib": LIB, "written": written}

    def synced(before):
        if os.path.exists(written):
            os.remove(written)
        subprocess.run(["bash", "-c", sync, "bash", tree], capture_output=True, text=True,
                       timeout=60, env=dict(ENV, BEFORE="<!-- sclaude:1-a -->\n" + before))
        with open(written, encoding="utf-8") as fh:
            body = fh.read()
        return audit.published_head(body), "Audit trail broken" in body

    os.remove(audit.path_of(tree))
    for op in ("one", "two", "three"):
        audit.add(tree, {"kind": "history", "what": "plan", "op": op})
    rows = lines(tree)
    check("a sync with nothing published publishes the head",
          synced(""), (rows[2]["hash"], False))
    before = audit.summary(tree, "1-a")
    check("a sync after more lines publishes the new head",
          synced(audit.summary(tree, "1-a", rows[1]["hash"])), (rows[2]["hash"], False))
    write(tree, rows[:2])
    check("lines cut, then a sync: broken, and the head published before kept",
          synced(before), (rows[2]["hash"], True))
    write(tree, [])
    check("the trail emptied, then a sync: the same", synced(before), (rows[2]["hash"], True))
    os.remove(audit.path_of(tree))
    check("the trail deleted, then a sync: the same", synced(before), (rows[2]["hash"], True))
    changed = [dict(r) for r in rows]
    changed[0]["op"] = "edited"
    write(tree, changed)
    check("a line changed, then a sync: broken, the head kept",
          synced(before), (rows[2]["hash"], True))
    check("a broken summary stays broken at the next sync, the head kept",
          synced(audit.summary(tree, "1-a", rows[2]["hash"])), (rows[2]["hash"], True))

    # `sclaude audit` after the cut: the kept head is read back and not found.
    write(tree, rows[:2])
    audit_run = """
set -u
source %(lib)s/core/state.sh
source %(lib)s/github/issue_sync.sh
gh_repo() { echo o/r; }
gh() { printf '%%s\\n' "$BROKEN"; }
python3 %(lib)s/core/audit.py report "$1" --published "$(issue_audit_head "$1" 1-a)"
""" % {"lib": LIB}
    broken = audit.summary(tree, "1-a", rows[2]["hash"])
    done = subprocess.run(["bash", "-c", audit_run, "bash", tree], capture_output=True, text=True,
                          env=dict(ENV, BROKEN="<!-- sclaude:1-a -->\n" + broken))
    check("then `sclaude audit` finds the kept head missing and exits 1",
          (done.returncode, "is not in this trail" in done.stdout), (1, True))

    # Only the summary's own line counts: a head or the broken words quoted
    # elsewhere in the comment are not it; an indented line still is.
    quoted = "a remark: head <code>%s</code>\n> <sub>Audit trail broken: x</sub>" % ("0" * 64)
    check("words quoted elsewhere in the comment are not the published head",
          audit.published_head(quoted), None)
    check("the summary's line, indented, is still read",
          audit.published_head("  <sub>Audit trail: 1 entries, head <code>%s</code></sub>" % ("a" * 64)), "a" * 64)

    # Broken before any head was published: the summary names no head, and
    # reads back as broken, so cutting back to a whole prefix stays broken.
    whole = lines(tree)
    changed = [dict(r) for r in whole]
    changed[1]["op"] = "something else"
    write(tree, changed)
    headless = audit.summary(tree, "1-a")
    check("a trail broken before any head was published reads back as broken",
          audit.published_head(headless), audit.BROKEN)
    write(tree, whole[:1])
    check("and a cut back to a whole prefix stays broken at the next sync",
          "Audit trail broken" in audit.summary(tree, "1-a", audit.BROKEN), True)
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        check("and `sclaude audit` exits 1 on it", audit.report(tree, audit.BROKEN), 1)
    write(tree, whole)

main()
