#!/usr/bin/env python3
"""sclaude's releases, made by a maintainer's session after a push to main
(CLAUDE.md, "Releases", says when and why no workflow makes them).

    release.py pending   what a release would hold now: the next tag and the
                         subjects since the last tag, or nothing
    release.py publish   make it: tag origin's main with that version and the
                         notes, with the maintainer's own `gh`
    release.py next      the next tag alone, or nothing
    release.py notes     the title, a blank line, then the notes

No release when no commit since the last tag changed sclaude (only the site,
the docs, the tests or CI), or HEAD is tagged already. A `feat` commit among
them makes a minor version (v1.2 after v1.1), anything else a patch (v1.2.1).
The notes are the commits' messages without their trailers: one commit gives
its body, several give a section each. The site turns each release into a
page (`--releases` in site/build.py).
"""

import re
import subprocess
import sys

# A push that touches only these paths changes nothing a user of sclaude runs.
NOT_SCLAUDE = ("docs/", "site/", "wiki/", "tests/", ".github/")
TAG = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?$")
SUBJECT = re.compile(r"^(\w+)(?:\([^)]*\))?!?: (.*)$")
# A trailer's key has a hyphen (Co-Authored-By, Claude-Session, Signed-off-by)
# or is one git knows without: "Note: restart the bot" in a body is prose.
TRAILER = re.compile(r"^([A-Z][\w]*-[\w-]+|Fixes|Closes|Refs|Helped-by): \S")


def git(*args, strip=True):
    out = subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout
    return out.strip() if strip else out


def last_tag():
    tags = [t for t in git("tag", "-l", "v*", "--sort=-v:refname").splitlines() if TAG.match(t)]
    return tags[0] if tags else None


def sclaude_changed(paths):
    return any(not p.startswith(NOT_SCLAUDE) and not ("/" not in p and p.endswith(".md"))
               for p in paths)


def bump(tag, minor):
    major, mnr, patch = (int(x or 0) for x in TAG.match(tag).groups())
    return f"v{major}.{mnr + 1}" if minor else f"v{major}.{mnr}.{patch + 1}"


def commits(since):
    """(subject, body) of every commit after `since` that changed sclaude,
    newest first: a feature of the site alone makes no minor version."""
    out = git("log", "--format=%x1e%H%x1f%s%x1f%b", f"{since}..HEAD" if since else "HEAD", strip=False)
    found = []
    for c in out.split("\x1e"):
        if not c.strip():
            continue
        sha, subject, body = c.split("\x1f", 2)
        # --no-renames: a file moved out of sclaude counts by its old path too
        if sclaude_changed(git("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "--root", sha).splitlines()):
            found.append((subject, body))
    return found


def is_feat(subject):
    m = SUBJECT.match(subject)
    return bool(m) and m.group(1) == "feat"


def plan():
    """(the last tag, the next one or "", the commits since the last tag)."""
    tag = last_tag()
    if tag and git("rev-list", "-n1", tag) == git("rev-parse", "HEAD"):
        return tag, "", []
    found = commits(tag)
    if not found:
        return tag, "", []
    return tag, bump(tag, any(is_feat(s) for s, _ in found)) if tag else "v1.0", found


def title_of(subject):
    m = SUBJECT.match(subject)
    text = m.group(2) if m else subject
    return text[:1].upper() + text[1:]


def unwrap(body):
    """A commit body's paragraphs and lists, each on one line: GitHub's
    release page keeps a commit's line breaks."""
    # Trailer lines go wherever they stand: a squash merge stacks each
    # commit's message, trailers and all, in the middle of the body.
    lines = [ln for ln in body.strip().splitlines() if not TRAILER.match(ln)]
    blocks = re.split(r"\n\s*\n", "\n".join(lines).strip())
    out = []
    for block in blocks:
        items = []
        for ln in block.splitlines():
            if re.match(r"\s*[-*] ", ln) or not items:
                items.append(ln.strip())
            else:
                items[-1] += " " + ln.strip()
        out.append("\n".join(items))
    return "\n\n".join(b for b in out if b)


def notes_of(found):
    """(title, notes) of a release holding `found`."""
    lead = next((c for c in found if is_feat(c[0])), found[0])
    if len(found) == 1:
        return title_of(lead[0]), unwrap(lead[1]) or title_of(lead[0])
    ordered = sorted(found, key=lambda c: not is_feat(c[0]))  # the features first
    return title_of(lead[0]), "\n\n".join(f"## {title_of(s)}\n\n{unwrap(b)}".rstrip() for s, b in ordered)


def cmd_pending():
    last, tag, found = plan()
    if not tag:
        return ""
    return "\n".join([f"{tag} would hold, since {last or 'the start'}:"] + [f"  {s}" for s, _ in found]) + "\n"


def cmd_publish():
    """Tag main's head as pushed: what is on GitHub is what is released."""
    if subprocess.run(["git", "fetch", "-q", "--tags", "origin", "main"]).returncode:
        sys.exit("release.py publish: could not fetch origin's main and tags (git's words above)")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "FETCH_HEAD"):
        sys.exit("release.py publish: HEAD is not origin's main; push first, or check main out")
    tagged = [t for t in git("tag", "--points-at", head).splitlines() if TAG.match(t)]
    if tagged:
        sys.exit(f"release.py publish: main's head carries the tag {tagged[0]} already")
    _, tag, found = plan()
    if not tag:
        sys.exit("release.py publish: nothing of sclaude changed since the last tag")
    title, body = notes_of(found)
    # gh picks a repository by its own rules, and a checkout may have more than
    # one GitHub remote: the release goes where the check above looked.
    url = git("config", "--get", "remote.origin.url")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not m:
        sys.exit("release.py publish: origin is not a GitHub repository")
    subprocess.run(["gh", "release", "create", tag, "--repo", m.group(1), "--target", head,
                    "--title", title, "--notes-file", "-"], input=body + "\n", text=True, check=True)
    print(f"released {tag}: {title}")


def main(argv):
    if argv == ["next"]:
        print(plan()[1])
    elif argv == ["pending"]:
        sys.stdout.write(cmd_pending())
    elif argv == ["publish"]:
        cmd_publish()
    elif argv == ["notes"]:
        found = plan()[2]
        if found:
            title, body = notes_of(found)
            print(f"{title}\n\n{body}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
