#!/usr/bin/env python3
"""The release a maintainer's session makes (.github/release.py), on a
repository of its own: no release while the commits since the last tag touch only the
site, docs or tests; a minor version for a feature, a patch otherwise; none
for a tagged head; a file moved out of sclaude counts; the notes are the
commits without their trailer block (a body line that looks like a trailer
stays), the features first; `pending` says what it would hold, `publish`
tags origin's main through `gh` and refuses a head not pushed; and the
workflow holds no token that may create a tag."""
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

    # pending and publish, against an origin and a stand-in for gh that keeps its call
    pending = release(tmp, "pending")
    if not pending.startswith("v1.3 would hold, since v1.2.3:") or "  feat(auto): auto mode" not in pending:
        fail("release.py pending: the next tag and the subjects since the last tag:\n" + pending)
    origin = os.path.join(tmp, ".git", "origin.git")  # inside the bench's own directory
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    # origin named as GitHub, fetched from the bare repository: gh is told which repository
    git(tmp, "remote", "add", "origin", "git@github.com:x/y.git")
    git(tmp, "config", f"url.{origin}.insteadOf", "git@github.com:x/y.git")
    git(tmp, "push", "-q", "origin", "main", "--tags")
    fake = os.path.join(tmp, ".fakebin")
    os.makedirs(fake)
    log = os.path.join(tmp, ".gh-call")
    with open(os.path.join(fake, "gh"), "w") as f:
        f.write(f'#!/bin/sh\nprintf "%s\\n" "$@" > {log}\ncat >> {log}\n')
    os.chmod(os.path.join(fake, "gh"), 0o755)
    env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"])
    run = lambda: subprocess.run([sys.executable, SCRIPT, "publish"], cwd=tmp, env=env, capture_output=True, text=True)
    commit(tmp, "bin/c", "fix: not pushed yet")
    if run().returncode == 0 or os.path.exists(log):
        fail("release.py publish: a head that is not origin's main must be refused, before gh")
    git(tmp, "push", "-q", "origin", "main")
    r = run()
    call = open(log).read() if os.path.exists(log) else ""
    head = git(tmp, "rev-parse", "HEAD")
    if r.returncode or not call.startswith(f"release\ncreate\nv1.3\n--repo\nx/y\n--target\n{head}\n--title\nAuto mode\n") \
            or "## Auto mode" not in call:
        fail(f"release.py publish: gh release create v1.3 at origin's head with the title and notes:\n{r.stderr}{call}")

    git(tmp, "tag", "v1.3")
    git(tmp, "push", "-q", "origin", "v1.3")
    os.remove(log)
    r = run()
    if r.returncode == 0 or "the tag v1.3 already" not in r.stderr or os.path.exists(log):
        fail(f"release.py publish: a head tagged already must say its tag, before gh:\n{r.stderr}")

with open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8") as f:
    workflow = f.read()
for needed in ("site/build.py --releases", "types: [published]"):
    if needed not in workflow:
        fail(f".github/workflows/release.yml: lacks {needed}")
if "secrets." in workflow or "contents: write" in workflow:
    fail(".github/workflows/release.yml: a secret or a write to contents, which a tag needs no more")

for f in failures:
    print("FAIL:", f)
print("release: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
sys.exit(1 if failures else 0)
