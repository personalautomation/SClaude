#!/usr/bin/env python3
"""The release a push to main makes (.github/release.py), on a repository of
its own: no release while the commits since the last tag touch only the
site, docs or tests; a minor version for a feature, a patch otherwise; none
for a tagged head; a file moved out of sclaude counts; the notes are the
commits without their trailer block (a body line that looks like a trailer
stays), the features first; and the workflow calls the script the way it
answers."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, ".github", "release.py")
failures = []


def fail(msg):
    failures.append(msg)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def commit(cwd, path, message):
    full = os.path.join(cwd, path)
    os.makedirs(os.path.dirname(full) or cwd, exist_ok=True)
    with open(full, "a") as f:
        f.write("x\n")
    git(cwd, "add", path)
    git(cwd, "commit", "-q", "-m", message)
    return git(cwd, "rev-parse", "HEAD")


def release(cwd, *args):
    return subprocess.run([sys.executable, SCRIPT, *args], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


with tempfile.TemporaryDirectory() as tmp:
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "config", "user.email", "t@example.com")
    git(tmp, "config", "user.name", "T")
    commit(tmp, "bin/tool", "feat: the first version")
    git(tmp, "tag", "v1.1")

    commit(tmp, "docs/index.html", "feat(site): a page")
    commit(tmp, "README.md", "docs: the front page")
    if release(tmp, "next").strip():
        fail("release.py next: a push of the site and docs alone made a release")

    commit(tmp, "sclaude/lib/x.sh", "fix(review): a thing\n\nWhy it was wrong,\nwrapped.\n\n"
                  "- a point\n  continued\n- another\n\nCo-Authored-By: A <a@b>\nClaude-Session: https://x")
    if release(tmp, "next").strip() != "v1.1.1":
        fail("release.py next: a fix makes a patch, whatever feat the site had (v1.1.1)")
    commit(tmp, "bin/z", "feat(cycle): a feature")
    if release(tmp, "next").strip() != "v1.2":
        fail("release.py next: a feat of sclaude must make the next minor version (v1.2)")
    git(tmp, "tag", "v1.2")
    if release(tmp, "next").strip():
        fail("release.py next: a head already tagged must make no release")

    commit(tmp, "keepawake/y.py", "fix(bot): a fix\n\nBecause.\n\nCo-Authored-By: A <a@b>")
    if release(tmp, "next").strip() != "v1.2.1":
        fail("release.py next: a push without a feat must make a patch (v1.2.1)")
    notes = release(tmp, "notes")
    if not notes.startswith("A fix\n\nBecause.") or "Co-Authored-By" in notes:
        fail("release.py notes: one commit gives its subject as the title and its body, trailers off:\n" + notes)

    git(tmp, "tag", "v1.2.1")
    os.makedirs(os.path.join(tmp, "tests"), exist_ok=True)
    git(tmp, "mv", "bin/tool", "tests/tool")
    git(tmp, "commit", "-q", "-m", "refactor: the tool moves to the tests\n\nAlso: kept as a fixture.\n\nCo-Authored-By: A <a@b>")
    if release(tmp, "next").strip() != "v1.2.2":
        fail("release.py next: a file moved out of sclaude must count as a change of sclaude")
    if "Also: kept as a fixture." not in release(tmp, "notes"):
        fail("release.py notes: a body line that looks like a trailer was dropped")
    git(tmp, "tag", "v1.2.2")
    commit(tmp, "bin/tool", "fix: squashed\n\nFirst commit.\n\nCo-Authored-By: A <a@b>\nClaude-Session: https://x/1\n\nSecond commit.\n\nNote: restart the bot.")
    notes = release(tmp, "notes")
    if "Claude-Session" in notes or "Co-Authored-By" in notes or "Note: restart the bot." not in notes:
        fail("release.py notes: trailers inside a squashed body must go, a closing `Note:` line must stay")
    git(tmp, "tag", "v1.2.3")
    commit(tmp, "bin/a", "fix: small\n\nSmall body.")
    commit(tmp, "bin/b", "feat(auto): auto mode\n\nA paragraph\nwrapped in two.\n\n- one\n  more\n- two")
    notes = release(tmp, "notes")
    title, _, body = notes.partition("\n\n")
    if title != "Auto mode":
        fail(f"release.py notes: the title is the feature's subject, not {title!r}")
    if body.index("## Auto mode") > body.index("## Small"):
        fail("release.py notes: the features come first")
    if "A paragraph wrapped in two." not in body or "- one more\n- two" not in body:
        fail("release.py notes: a paragraph and a list item are not unwrapped:\n" + body)

with open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8") as f:
    workflow = f.read()
for needed in ("release.py next)", "release.py notes", "site/build.py --releases"):
    if needed not in workflow:
        fail(f".github/workflows/release.yml: lacks {needed}")

for f in failures:
    print("FAIL:", f)
print("release: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
sys.exit(1 if failures else 0)
