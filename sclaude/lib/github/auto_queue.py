#!/usr/bin/env python3
#
# Auto mode's queue: which open issues sclaude takes one after another, and in
# what order (auto_run.sh).
#
# The order is made in two layers. The formal links are law: an issue "blocked
# by" another comes after it, and an issue with open sub-issues is an epic,
# whose children are the work, so it is not taken itself. Everything those
# links leave free is ordered by a short Claude session that reads the issues
# (the text, the mentions, what builds on what) and says why; its answer is
# checked against the law and mended where it breaks it. Without an answer the
# order is a plain one: one's own issues first, then the oldest first.
#
#   auto_queue.py candidates <owner/repo> [<issue in progress>...]
#       the open issues auto mode may take, as JSON: {"issues": [...],
#       "left_out": [{"number", "why"}]}
#   auto_queue.py groups <candidates.json>
#       whose the candidates are, one line a group: "<key>\t<label>\t<count>"
#       — `me` (assigned to me), `none` (nobody), then `@<login>` by count
#   auto_queue.py take <candidates.json> <key>...
#       the candidates of those groups alone, as `candidates` prints them,
#       the others left out and what they block with them
#   auto_queue.py prompt <candidates.json>
#       the text the ordering session is given
#   auto_queue.py order <candidates.json> [<answer file>]
#       the queue, as JSON {"queue": [{"number", "title", "why"}],
#       "skipped": [{"number", "why"}]}: the answer's order mended, or the
#       plain order when there is no answer to read
#   auto_queue.py show <queue.json>
#       the queue as the person reads it, one line an issue
#   auto_queue.py next <record> <candidates.json>
#       the first issue of the record's queue that may start now:
#       "<number>\t<title>"; nothing when none may
#   auto_queue.py pending <record>
#       the queue's issues the run has neither finished nor given up on,
#       one number a line
#   auto_queue.py left <record>
#       what a stopped run left, for the menu: "<ended>\t<line>\t<slug>";
#       empty when nothing
#   auto_queue.py rec <record> get <key>
#   auto_queue.py rec <record> set <key> <value>   (value as JSON, or a word)
#   auto_queue.py rec <record> push <key> <value>  (appended to a list)
#   auto_queue.py rec <record> pull <key> <value>  (taken out of a list)
#   auto_queue.py rec <record> new <pid> <start> <queue.json>
#   auto_queue.py rec <record> cas <key> <expect> <value>  (set only while still <expect>, "" for none)
#   auto_queue.py rec <record> toggle <key> <value>  (none becomes <value>, any value none)
#   Every write but new exits 1 when the record is gone (the run ended).
#   auto_queue.py owns <record> <pid> <start> [current]
#       exit 0 when the record is the run of that process (and, with
#       `current`, a feature is at work in it)
#
# The record, `.git/sclaude/auto.json` (AUTO_RECORD in auto_run.sh), is the
# run's: the process that drives it (pid and its start time), the queue, the
# feature at work, the features finished and waiting for the clean-up at the
# end, the stop the person asked for, and how the run last ended (`ended`:
# asked, blocked, other), which the menu reads to offer it back.
#
# Silent on gh's trouble, as the other readers of the issues are: no issues
# is an empty queue, and auto mode says so.
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
from blockers import gh_json, open_blockers  # noqa: E402
from issue_chain import nodes  # noqa: E402
from issue_list import login  # noqa: E402
import state_file  # noqa: E402

LIMIT = 100
# How much of a description the ordering session reads: the head says what an
# issue is; a long one's tail is detail the order does not turn on.
BODY = 1500


def clipped(body):
    """The head of a description, saying so when there was more of it."""
    if len(body) <= BODY:
        return body
    return "%s\n[cut here: %d more characters]" % (body[:BODY], len(body) - BODY)


def fetch(repo):
    return gh_json(["issue", "list", "-R", repo, "--state", "open", "--limit", str(LIMIT),
                    "--json", "number,title,body,labels,assignees,blockedBy,subIssues,parent"])


def candidates(issues, busy, me=""):
    """The issues auto mode may take, and the ones it leaves out with why.
    <busy> are the issues features already in progress work on."""
    busy = {int(n) for n in busy}
    open_numbers = {it["number"] for it in issues}
    out, left = [], []
    for it in issues:
        number = it["number"]
        children = [c for c in nodes(it, "subIssues")
                    if (c.get("state") or "OPEN").upper() == "OPEN"]
        blockers = sorted({n for n, _ in open_blockers(it)})
        if number in busy:
            left.append({"number": number, "why": "a feature in progress works on it"})
            continue
        if children:
            left.append({"number": number,
                         "why": "an epic: its %d open sub-issue(s) are the work" % len(children)})
            continue
        parent = (it.get("parent") or {}).get("number")
        out.append({
            "number": number,
            "title": " ".join((it.get("title") or "").split()),
            "labels": [l.get("name", "") for l in it.get("labels") or []],
            "mine": any(a.get("login") == me for a in it.get("assignees") or []) if me else False,
            # The others: me is `mine` (groups, take).
            "assignees": sorted(a.get("login") for a in it.get("assignees") or []
                                if a.get("login") and a.get("login") != me),
            "blockers": blockers,
            "parent": parent if parent in open_numbers else None,
            "body": clipped(it.get("body") or ""),
        })
    return {"issues": blocked_out(out, left), "left_out": left}


def blocked_out(out, left):
    """<out> without the issues blocked by one it does not hold, each added
    to <left> with why. A blocker nobody here will take — in progress
    elsewhere, closed to auto mode as an epic, of an assignee not taken, or
    beyond the list — keeps the issue out: auto mode would wait on it for
    ever. The links are law: what builds on a left-out issue goes too."""
    out = list(out)
    taken = {c["number"] for c in out}
    changed = True
    while changed:
        changed = False
        for c in list(out):
            outside = [b for b in c["blockers"] if b not in taken]
            if outside:
                out.remove(c)
                taken.discard(c["number"])
                left.append({"number": c["number"],
                             "why": "blocked by %s, which auto mode does not take"
                                    % " ".join("#%d" % b for b in outside)})
                changed = True
    return out


def keys_of(c):
    """The assignee groups an issue is in (groups, take)."""
    keys = {"@" + a for a in c.get("assignees") or []}
    if c.get("mine"):
        keys.add("me")
    return keys or {"none"}


def groups(cands):
    """Whose the candidates are: [(key, label, count)], me first, then
    nobody's, then each other assignee by count. An issue of several
    assignees counts in each of their groups."""
    count = {}
    for c in cands.get("issues") or []:
        for k in keys_of(c):
            count[k] = count.get(k, 0) + 1
    out = []
    if "me" in count:
        out.append(("me", "assigned to me", count.pop("me")))
    if "none" in count:
        out.append(("none", "assigned to nobody", count.pop("none")))
    for k, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
        out.append((k, "assigned to " + k, n))
    return out


def take(cands, keys):
    """The candidates of the groups <keys> alone; the rest left out, and
    what they block with them."""
    keys = set(keys)
    left = list(cands.get("left_out") or [])
    out = []
    for c in cands.get("issues") or []:
        if keys_of(c) & keys:
            out.append(c)
        else:
            whose = keys_of(c)
            left.append({"number": c["number"],
                         "why": "%s, not among the assignees taken" % (
                             "assigned to nobody" if whose == {"none"}
                             else "assigned to " + ", ".join(sorted("you" if k == "me" else k for k in whose)))})
    return {"issues": blocked_out(out, left), "left_out": left}


def plain(issues):
    """One's own first, then the oldest first."""
    return sorted(issues, key=lambda c: (0 if c.get("mine") else 1, c["number"]))


def mend(ordered, issues):
    """<ordered> (numbers, in the order wanted) laid out again so that every
    issue comes after its blockers: at each place the first wanted one whose
    blockers are all placed. Numbers not among <issues> are dropped, and the
    issues <ordered> leaves out follow in the plain order."""
    by = {c["number"]: c for c in issues}
    want = [n for n in dict.fromkeys(ordered) if n in by]
    want += [c["number"] for c in plain(issues) if c["number"] not in want]
    placed, out = set(), []
    while want:
        for n in want:
            if all(b in placed for b in by[n]["blockers"]):
                break
        else:
            # A cycle of blockers: none can go first, so none goes.
            break
        want.remove(n)
        placed.add(n)
        out.append(n)
    return out, want


def answer_of(text):
    """The JSON object an answer carries — the last one that reads, so that a
    preamble with braces in it does not hide it."""
    text = text or ""
    found = None
    for match in re.finditer(r"\{", text):
        try:
            value, _end = json.JSONDecoder().raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get("order"), list):
            found = value
    return found


def order(cands, answer_text=None):
    issues = cands.get("issues") or []
    by = {c["number"]: c for c in issues}
    answer = answer_of(answer_text) if answer_text else None
    why, skipped = {}, []
    if answer:
        wanted = []
        for entry in answer.get("order") or []:
            n = entry.get("number") if isinstance(entry, dict) else entry
            if isinstance(n, int) and n in by:
                wanted.append(n)
                if isinstance(entry, dict) and entry.get("why"):
                    why[n] = " ".join(str(entry["why"]).split())
        for entry in answer.get("skip") or []:
            n = entry.get("number") if isinstance(entry, dict) else entry
            if isinstance(n, int) and n in by and n not in wanted:
                skipped.append({"number": n, "why": " ".join(str(
                    (entry.get("why") if isinstance(entry, dict) else "") or "left out by the analysis").split())})
        skip_set = {s["number"] for s in skipped}
        # What builds on a skipped issue cannot start either.
        changed = True
        while changed:
            changed = False
            for c in issues:
                if c["number"] not in skip_set and any(b in skip_set for b in c["blockers"]):
                    skip_set.add(c["number"])
                    skipped.append({"number": c["number"], "why": "blocked by %s, left out" % " ".join(
                        "#%d" % b for b in c["blockers"] if b in skip_set)})
                    changed = True
        keep = [c for c in issues if c["number"] not in skip_set]
        numbers, stuck = mend([n for n in wanted if n not in skip_set], keep)
    else:
        numbers, stuck = mend([c["number"] for c in plain(issues)], issues)
    for n in stuck:
        skipped.append({"number": n, "why": "its blockers block each other"})
    queue = []
    for n in numbers:
        reason = why.get(n) or ("not placed by the analysis" if answer else "")
        queue.append({"number": n, "title": by[n]["title"], "why": reason})
    return {"queue": queue, "skipped": skipped}


def prompt(cands):
    issues = cands.get("issues") or []
    lines = []
    for c in issues:
        tags = []
        if c.get("mine"):
            tags.append("assigned to me")
        if c.get("blockers"):
            tags.append("blocked by " + " ".join("#%d" % b for b in c["blockers"]))
        if c.get("parent"):
            tags.append("sub-issue of #%d" % c["parent"])
        if c.get("labels"):
            tags.append("labels: " + ", ".join(c["labels"]))
        lines.append("### #%d %s%s\n\n%s\n" % (
            c["number"], c["title"], ("  (" + "; ".join(tags) + ")") if tags else "",
            (c.get("body") or "").strip() or "(no description)"))
    return """You order a repository's open issues for sclaude's auto mode, unattended: nobody will answer a question. Change no file; answer with one JSON object and nothing else.

sclaude will take the issues one after another, each through its whole cycle — plan, code, review, merge, production — before the next one starts from the new main. So an issue that builds on another must come after it.

Rules:
- "blocked by" is law: such an issue comes after its blockers. Keep it.
- Beyond the links, read the issues: an issue whose description relies on another's result (a model, a screen, an API it adds), names it, or continues it, comes after it. Sub-issues of one parent go in the order their parent implies.
- Then what unblocks the most comes first, then what is assigned to me, then the older issue.
- Put in `skip` an issue that is not work to build: a question or discussion, a note, a duplicate of another listed here, or one too vague to plan without its author. Say why in a few words. Skip nothing else.
- Every issue below is in `order` or in `skip`, once.

Answer exactly in this shape, `why` one short sentence each, in English:

{"order": [{"number": 12, "why": "the data model the others rest on"}, ...], "skip": [{"number": 7, "why": "a question, not work"}]}

The issues:

""" + "\n".join(lines)


def show(queue):
    """The queue as the person reads it. Given the record, what the run
    finished, or left unfinished, is marked as such."""
    done = set(queue.get("finished_issues") or [])
    failed = set(queue.get("failed_issues") or [])
    out = []
    for i, q in enumerate(queue.get("queue") or [], 1):
        mark = " ✓ done" if q["number"] in done else " ✗ not finished by auto mode" if q["number"] in failed else ""
        out.append("  %2d. #%-5s %s%s%s" % (i, q["number"], q["title"], mark,
                                            ("  — " + q["why"]) if q.get("why") else ""))
    for s in queue.get("skipped") or []:
        out.append("   ·  #%-5s left out: %s" % (s["number"], s["why"]))
    return "\n".join(out)


def pending(rec):
    """The queue's entries the run has neither finished nor given up on."""
    gone = set(rec.get("finished_issues") or []) | set(rec.get("failed_issues") or [])
    return [q for q in rec.get("queue") or [] if q.get("number") not in gone]


def left(rec):
    """What a run left for the next one, for the menu: "<how it ended>\t<line>
    \t<slug of the feature at work>", the line naming the feature at work,
    the issues still queued and the features waiting for their clean-up.
    Empty when nothing is left. The slug, the one field that may be empty,
    comes last: the shell's read folds two tabs into one."""
    current = rec.get("current") or {}
    at_work = current.get("issue") and "#%s" % current["issue"] or current.get("slug")
    queued = [q for q in pending(rec) if q.get("number") != current.get("issue")]
    parts = []
    if at_work:
        parts.append("%s at work" % at_work)
    if queued:
        parts.append("%d more queued" % len(queued))
    if rec.get("finished"):
        parts.append("%d to clean up" % len(rec["finished"]))
    if not parts:
        return ""
    return "\t".join([rec.get("ended") or "other", ", ".join(parts), current.get("slug") or ""])


# --- the record -----------------------------------------------------------------

def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, rec):
    state_file.write(path, rec)


def value_of(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def next_issue(rec, cands):
    """The first issue of the queue that may start now: still a candidate
    (open, not in progress), and every blocker closed. The record's own
    finished and failed issues are not taken again."""
    by = {c["number"]: c for c in cands.get("issues") or []}
    for q in pending(rec):
        n = q.get("number")
        if n not in by:
            continue
        if by[n]["blockers"]:
            continue
        return n, by[n]["title"]
    return None


def main(argv):
    if len(argv) >= 2 and argv[0] == "candidates":
        issues = fetch(argv[1])
        if not isinstance(issues, list):
            return 1
        busy = [a for a in argv[2:] if a.isdigit()]
        print(json.dumps(candidates(issues, busy, login()), ensure_ascii=False))
        return 0
    if len(argv) == 2 and argv[0] == "groups":
        for key, label, n in groups(load(argv[1])):
            print("%s\t%s\t%d" % (key, label, n))
        return 0
    if len(argv) >= 3 and argv[0] == "take":
        print(json.dumps(take(load(argv[1]), argv[2:]), ensure_ascii=False))
        return 0
    if len(argv) == 2 and argv[0] == "prompt":
        print(prompt(load(argv[1])))
        return 0
    if len(argv) in (2, 3) and argv[0] == "order":
        text = None
        if len(argv) == 3:
            try:
                with open(argv[2], encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                text = None
        print(json.dumps(order(load(argv[1]), text), ensure_ascii=False))
        return 0
    if len(argv) == 2 and argv[0] == "pending":
        for q in pending(load(argv[1])):
            print(q.get("number"))
        return 0
    if len(argv) == 2 and argv[0] == "left":
        print(left(load(argv[1])))
        return 0
    if len(argv) == 2 and argv[0] == "show":
        print(show(load(argv[1])))
        return 0
    if len(argv) == 3 and argv[0] == "next":
        found = next_issue(load(argv[1]), load(argv[2]))
        if found:
            print("%d\t%s" % found)
        return 0
    if len(argv) in (4, 5) and argv[0] == "owns":
        rec = load(argv[1])
        mine = str(rec.get("pid")) == argv[2] and str(rec.get("start")) == argv[3]
        if len(argv) == 5 and argv[4] == "current":
            mine = mine and bool(rec.get("current"))
        return 0 if mine else 1
    if len(argv) >= 4 and argv[0] == "rec":
        path, op, key = argv[1], argv[2], argv[3]
        # Two writers — the run, and a stop asked from another terminal or
        # [a]: each read, change and write is one under the record's lock.
        if op != "get":
            # A record gone — the run ended meanwhile — is not made again by
            # a write meant for it; asked before the lock too, which would
            # leave its file behind.
            if op != "new" and not os.path.exists(path):
                return 1
            state_file.lock(path)
            if op != "new" and not os.path.exists(path):
                return 1
        rec = load(path)
        if op == "get":
            value = rec.get(key)
            if value is None:
                return 1
            print(json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)
            return 0
        if op == "set" and len(argv) == 5:
            rec[key] = value_of(argv[4])
            save(path, rec)
            return 0
        if op == "cas" and len(argv) == 6:
            # Set only while the value is still <expect> ("" for none): a
            # read and a write another writer cannot come between.
            if str(rec.get(key) if rec.get(key) is not None else "") != argv[4]:
                return 1
            rec[key] = value_of(argv[5])
            save(path, rec)
            return 0
        if op == "toggle" and len(argv) == 5:
            # None becomes <value>; anything else becomes None.
            rec[key] = value_of(argv[4]) if rec.get(key) is None else None
            save(path, rec)
            return 0
        if op == "push" and len(argv) == 5:
            items = rec.get(key) if isinstance(rec.get(key), list) else []
            item = value_of(argv[4])
            if item not in items:
                items.append(item)
            rec[key] = items
            save(path, rec)
            return 0
        if op == "pull" and len(argv) == 5:
            item = value_of(argv[4])
            rec[key] = [i for i in (rec.get(key) or []) if i != item]
            save(path, rec)
            return 0
        if op == "new" and len(argv) == 6:
            queue = load(argv[5])
            save(path, {"pid": int(key), "start": argv[4], "queue": queue.get("queue") or [],
                        "skipped": queue.get("skipped") or [], "current": None,
                        "finished": [], "finished_issues": [], "failed_issues": [], "stop": None})
            return 0
    sys.stderr.write(__doc__ if __doc__ else "usage: see the header of auto_queue.py\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
