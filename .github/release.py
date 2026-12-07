#!/usr/bin/env python3
"""The release a push to main makes, for .github/workflows/release.yml.

    release.py next                    the next tag, or nothing: no release when
                                       no commit since the last tag changed
                                       sclaude (only the site, the docs, the
                                       tests or CI), or HEAD is tagged already
    release.py notes                   the release's title, a blank line, then its
                                       notes, from the commits since the last tag

A `feat` commit among them makes a minor version (v1.2 after v1.1), anything
else a patch (v1.2.1). The commits since the last tag decide, not the push
alone: a run cancelled in the queue, a failed one or a force push leaves
nothing unreleased for the next to miss. The notes are the commits' messages without their
trailers: one commit gives its body, several give a section each. The site
turns each release into a page (`--releases` in site/build.py).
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


def cmd_next():
    tag = last_tag()
    if tag and git("rev-list", "-n1", tag) == git("rev-parse", "HEAD"):
        return ""
    found = commits(tag)
    if not found:
        return ""
    if not tag:
        return "v1.0"
    return bump(tag, any(is_feat(s) for s, _ in found))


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


def cmd_notes():
    found = commits(last_tag())
    if not found:
        return ""
    lead = next((c for c in found if is_feat(c[0])), found[0])
    if len(found) == 1:
        return f"{title_of(lead[0])}\n\n{unwrap(lead[1]) or title_of(lead[0])}\n"
    ordered = sorted(found, key=lambda c: not is_feat(c[0]))  # the features first
    return (f"{title_of(lead[0])}\n\n"
            + "\n\n".join(f"## {title_of(s)}\n\n{unwrap(b)}".rstrip() for s, b in ordered) + "\n")


def main(argv):
    if argv == ["next"]:
        print(cmd_next())
    elif argv == ["notes"]:
        sys.stdout.write(cmd_notes())
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
