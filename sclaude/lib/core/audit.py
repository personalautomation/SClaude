#!/usr/bin/env python3
#
# The audit trail: one line of JSON per thing a feature did that an auditor
# may later ask about, each line carrying the hash of the line before it. A
# line changed, removed or slipped in afterwards breaks the chain from there
# on, and `verify` names the first line that no longer holds. Lines cut from
# the end leave a shorter chain that still holds: those are caught against
# the head published on the issue (below), which `report` looks for in the
# trail.
#
# Kept per feature, in its tree's `.sclaude/local/feature/audit.jsonl` (kept
# out of git, scratch.sh), beside its history; it goes with the tree. What
# outlives the tree is the head published on the issue (below).
#
# What goes in:
#   history   every line of the feature's history (history_add, session_runs
#             in state.sh): steps begun and ended, gates passed, deploys,
#             regressions, the person's answers (`ask answered`: the
#             question, the reply and `by`, who gave it, ask_by in io.sh),
#             commands
#   refused   every refusal of sclaude's hooks and of Claude Code's own
#             classifier (_friction.note in sclaude/hooks)
#   session   each Claude Code session that does the feature's work in its
#             tree: the sha256 of its launch at its start, of its transcript
#             at its end, and who it was opened for (`session_start`,
#             `session_end`; which sessions, and why these hashes, at
#             audit_session in pane.sh)
#
# So a decision is on record with who took it, not only who committed after
# it: the person's answers to sclaude by name, and what was decided inside a
# session in the transcript of a session that names whose work it is.
#
# The chain shows that the file was not edited; it cannot stop someone from
# writing a new file from scratch. What anchors it is the head — the last
# line's hash — published where it is kept by others: the issue's summary
# (issue_sync.sh, through `summary` below) names it on every sync, and GitHub
# keeps every version of that comment. A published head that is no line of
# the trail means lines were cut from its end, or the trail rewritten: the
# sync then says the trail is broken and keeps that last good head in the
# summary rather than publishing the new one, and so does a chain that no
# longer holds. `head <code>…</code>` is written and read here alone
# (`summary`, `published_head`).
#
# A line's hash is the sha256 of the line as canonical JSON (keys sorted, no
# spaces, UTF-8) without its own `hash` and with `prev`, the line before's
# hash ("" for the first). Writers take a lock on the file; a failure to write
# never stops the work it records.
#
#   audit.py add <tree> <json>        append one entry to a feature's trail
#   audit.py session-start <tree> <session> <step>
#                                     the launch's arguments on stdin, each
#                                     ended by a NUL (as argv they could pass
#                                     the 128 KiB one argument may hold)
#   audit.py session-end <tree> <session> <status> <transcript>
#                                     a session's start and end (audit_session)
#   audit.py verify <tree>            check the chain; exit 1 when broken
#   audit.py report <tree> [--published <hash> | --unpublished <why>]
#                                     `sclaude audit <name>`: the verdict, the
#                                     head the issue published looked for in
#                                     the trail (or why there is none), the entries
#   audit.py head                     the head a summary on stdin published;
#                                     exit 1 when it names none
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: F401,E402 — every folder of sclaude/lib on the path
from feature_files import DIR as FEATURE_DIR  # noqa: E402

FILE = "audit.jsonl"


def path_of(tree):
    return os.path.join(tree, FEATURE_DIR, FILE)


def tree_of(path):
    """The tree of a file kept in its feature's directory (state.json,
    the friction log…)."""
    return os.path.abspath(os.path.join(os.path.dirname(path),
                                        *[".."] * len(FEATURE_DIR.split("/"))))


def canonical(entry):
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def last_hash(fh):
    """The hash of the file's last line, read from its end."""
    fh.seek(0, os.SEEK_END)
    size = fh.tell()
    chunk = min(size, 65536)
    while True:
        fh.seek(size - chunk)
        tail = fh.read(chunk)
        lines = tail.splitlines()
        if len(lines) > 1 or chunk == size:
            break
        chunk = min(size, chunk * 4)
    for line in reversed(lines):
        if line.strip():
            try:
                row = json.loads(line.decode("utf-8"))
            except ValueError:
                row = None
            # A torn line, or one that is no entry, is the chain's break:
            # verify says where, and the next line goes on from nothing it
            # can check.
            return (row.get("hash") or "") if isinstance(row, dict) else ""
    return ""


def add(tree, entry):
    """Chains `entry` onto the trail of the feature in <tree>. True when
    written; nothing is written in a tree that holds no feature."""
    path = path_of(tree)
    if not os.path.isdir(os.path.dirname(path)):
        return False
    try:
        with open(path, "a+b") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            row = dict(entry)
            row.setdefault("at", datetime.now().astimezone().isoformat(timespec="seconds"))
            row["prev"] = last_hash(fh)
            row["hash"] = digest(row)
            fh.seek(0, os.SEEK_END)
            # A torn last line keeps its own: the new entry starts a line.
            if fh.tell():
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    fh.write(b"\n")
            fh.write((canonical(row) + "\n").encode("utf-8"))
        return True
    except (OSError, ValueError, TypeError):
        return False


NOT_JSON = object()


def load(tree):
    """[(line number, the line's JSON or NOT_JSON)] for every line that is
    not blank, read once under add's lock, shared: a line being written is
    never read torn."""
    found = []
    try:
        with open(path_of(tree), encoding="utf-8", errors="replace") as fh:
            fcntl.flock(fh, fcntl.LOCK_SH)
            for number, line in enumerate(fh, 1):
                if line.strip():
                    try:
                        found.append((number, json.loads(line)))
                    except ValueError:
                        found.append((number, NOT_JSON))
    except OSError:
        pass
    return found


def rows(lines):
    """(line number, entry) for every line that is an entry."""
    return [(n, row) for n, row in lines if isinstance(row, dict)]


def verify(tree):
    """(lines, head, broken): `broken` is None for a whole chain, else
    (line number, why)."""
    return chain(load(tree))


def chain(lines):
    """`verify` of what `load` read."""
    prev, count = "", 0
    for number, row in lines:
        count += 1
        if row is NOT_JSON:
            return count, prev, (number, "not JSON")
        if not isinstance(row, dict):
            return count, prev, (number, "not an entry")
        if row.get("prev") != prev:
            return count, prev, (number, "does not follow the line before")
        if row.get("hash") != digest(row):
            return count, prev, (number, "its content was changed")
        prev = row["hash"]
    return count, prev, None


HIDDEN = {"at", "kind", "prev", "hash", "what", "op", "run", "session"}


def line_of(row):
    """One entry as a person reads it."""
    kind = row.get("kind") or "?"
    if kind == "history":
        head = "%s %s" % (row.get("what") or "", row.get("op") or "")
    elif kind == "refused":
        head = "%s refused by %s: %s — %s" % (row.get("step"), row.get("source"),
                                               row.get("subject"), row.get("reason"))
        return "%s  %s" % ((row.get("at") or "")[:19], head)
    elif kind == "session":
        head = "session %s %s" % (row.get("op") or "", row.get("session") or "")
    else:
        head = kind
    rest = " ".join("%s=%s" % (k, (v[:12] if k.endswith("sha256") and v else v))
                    for k, v in sorted(row.items()) if k not in HIDDEN and v)
    return "%s  %s%s" % ((row.get("at") or "")[:19], head, "  " + rest if rest else "")


HEAD = re.compile(r"head <code>([0-9a-f]{64})</code>")
# What a summary that said the trail is broken without a head to keep (it
# broke before any was published) reads back as: broken stays broken.
BROKEN = "broken"


def published_head(text):
    """The head an issue's summary names (`summary`), BROKEN for a broken
    one that names none, or None."""
    # The summary's own line alone: words quoted elsewhere in the comment
    # are not it.
    broken = False
    for line in (text or "").splitlines():
        line = line.lstrip()
        if not line.startswith("<sub>Audit trail"):
            continue
        found = HEAD.search(line)
        if found:
            return found.group(1)
        broken = broken or line.startswith("<sub>Audit trail broken:")
    return BROKEN if broken else None


def summary(tree, slug, published=None):
    """The summary's line about the trail, or None while it is empty and
    nothing was published. `published` is the head the summary showed
    before: while it is still a line of a whole chain the new head replaces
    it; otherwise the trail is said to be broken and that last good head
    stays, so a sync after a cut or an edit never publishes the shorter or
    rewritten trail as good."""
    lines = load(tree)
    count, head, broken = chain(lines)
    if broken:
        why = "the chain breaks at line %d (%s)" % broken
    elif published == BROKEN:
        why = "it was found broken at an earlier sync"
    elif published and published not in {row.get("hash") for _, row in rows(lines)}:
        why = ("the head published before is no longer a line of it: lines were "
               "cut from its end, or it was rewritten")
    elif count:
        return ("<sub>Audit trail: %d entries, head <code>%s</code> — "
                "<code>sclaude audit %s</code> checks it.</sub>" % (count, head, slug))
    else:
        return None
    kept = (" Its last good head <code>%s</code> stays published." % published
            if published and published != BROKEN else "")
    return ("<sub>Audit trail broken: %s.%s <code>sclaude audit %s</code> shows "
            "where.</sub>" % (why, kept, slug))


def report(tree, published=None, unpublished=None):
    """`sclaude audit <name>`: whether the chain holds, whether the head
    published on the issue is a line of it, and its entries. `unpublished`
    says why there is no published head to look for."""
    lines = load(tree)
    count, head, broken = chain(lines)
    print("Audit trail: %s" % path_of(tree))
    found = rows(lines)
    last = lines[-1][0] if lines else 0
    if not count and not published:
        print("  empty: nothing was recorded yet")
        return 0
    if broken:
        print("  BROKEN at line %d: %s. Everything from there on cannot be trusted."
              % broken)
    else:
        print("  intact: %d entries, head %s" % (count, head))
    cut = False
    if published == BROKEN:
        cut = True
        print("  BROKEN: the issue says this trail was found broken at an earlier sync.")
    elif published:
        # Lines numbered as verify numbers them: the file's own.
        at = next((n for n, row in found if row.get("hash") == published), 0)
        if at:
            print("  the head published on the issue is line %d of %d"
                  % (at, last))
        else:
            cut = True
            print("  BROKEN: the head published on the issue (%s) is not in this trail: "
                  "lines were cut from its end, or it was rewritten." % published)
    else:
        print("  not compared with the issue: %s; the chain alone is checked"
              % (unpublished or "no head was published"))
    for _, row in found:
        print("  " + line_of(row))
    return 1 if broken or cut else 0


def transcript(path):
    """(sha256, size in bytes, Claude Code version) of a transcript, in one
    read, or None. Each of its entries carries `version`; the last one says
    what the session ended on."""
    h, size, version = hashlib.sha256(), 0, None
    try:
        with open(path, "rb") as fh:
            for line in fh:
                h.update(line)
                size += len(line)
                if b'"version"' in line:
                    try:
                        version = json.loads(line).get("version") or version
                    except (ValueError, AttributeError):
                        pass
    except OSError:
        return None
    return h.hexdigest(), size, version


def person(tree):
    """Who works in the tree, as its git names them: the person at whose
    terminal a session opens, and who answers it there."""
    def get(key):
        try:
            return subprocess.run(["git", "-C", tree, "config", key], capture_output=True,
                                  text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    name, email = get("user.name"), get("user.email")
    return (name or os.environ.get("USER") or "?") + (" <%s>" % email if email else "")


def session_start(tree, session, step, launch):
    """A session's start: the sha256 of its whole launch — its arguments,
    each ended by a NUL, as bytes — the model it names (the last
    `--model`, which claude obeys) and whose work it is (`for`), the person
    the tree's git names. A decision taken in its dialogs is in its
    transcript, hashed at its end: an answer typed there is that person's;
    a headless session's, or one auto mode or a night decided, is the
    session's own, and the history says which."""
    words = launch.split(b"\0")
    model = ""
    for a, b in zip(words, words[1:]):
        if a == b"--model":
            model = b.decode("utf-8", "replace")
    return add(tree, {"kind": "session", "op": "start", "session": session, "step": step,
                      "model": model, "for": person(tree),
                      "launch_sha256": hashlib.sha256(launch).hexdigest()})


def session_end(tree, session, status, file):
    """A session's end: its status and its transcript's hash, size and
    Claude Code version."""
    seen = transcript(file) if file else None
    sha, size, version = seen or ("", "", "")
    return add(tree, {"kind": "session", "op": "end", "session": session, "status": status,
                      "claude": version or "", "transcript": os.path.basename(file or ""),
                      "transcript_sha256": sha, "transcript_bytes": str(size)})


def main(argv):
    if len(argv) < 2:
        print("usage: audit.py add|session-start|session-end|verify|report|head …",
              file=sys.stderr)
        return 2
    cmd, rest = argv[1], argv[2:]
    if cmd == "add" and len(rest) == 2:
        try:
            entry = json.loads(rest[1])
        except ValueError:
            return 1
        return 0 if isinstance(entry, dict) and add(rest[0], entry) else 1
    if cmd == "session-start" and len(rest) == 3:
        return 0 if session_start(*rest, sys.stdin.buffer.read()) else 1
    if cmd == "session-end" and len(rest) == 4:
        return 0 if session_end(*rest) else 1
    if cmd == "verify" and len(rest) == 1:
        count, head, broken = verify(rest[0])
        if broken:
            print("broken at line %d of %s: %s" % (broken[0], path_of(rest[0]), broken[1]))
            return 1
        print("intact: %d entries, head %s" % (count, head or "—"))
        return 0
    if cmd == "report" and len(rest) == 1:
        return report(rest[0])
    if cmd == "report" and len(rest) == 3 and rest[1] in ("--published", "--unpublished"):
        return report(rest[0], *((rest[2], None) if rest[1] == "--published" else (None, rest[2])))
    if cmd == "head" and not rest:
        head = published_head(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if not head:
            return 1
        print(head)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
