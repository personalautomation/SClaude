#!/usr/bin/env python3
"""Proposed CLAUDE.md rules, matched against what is already put off and
what CLAUDE.md already says, before sclaude puts them off itself.

A friction log of proposals alone is put off without a session
(friction_defer_proposals in friction.sh), and each step's session names its
proposal's class itself. On one feature four sessions proposed the same rule
under four classes, one of them a rule the project's CLAUDE.md already
stated: the monthly review, which decides by how often a class comes back,
would have read one rule seen four times as four rules seen once. A friction
review session merges its entry into a class that is there; this path had
nobody to do that.

So one call of a small model reads the proposals, the classes already put
off (one example each) and CLAUDE.md, and says of each proposal:

    same     the rule of an existing class in other words: it takes that class
    covered  a rule CLAUDE.md already states: it is put off under one class,
             COVERED, with the line quoted, for the monthly review to read
             as a rule sessions do not follow, or a match that was wrong
    new      neither: it keeps its own class

The answer is checked, not trusted: a "same" must name a class that is there,
and a "covered" must quote CLAUDE.md word for word and share words with the
proposal (SHARED_MIN); either one that does not counts as "new". No row is dropped: a quote can match a sentence that only
looks like the rule, and a row left out would be one the monthly review never
counts. Anything going wrong — no claude, a timeout, an answer that is not the
JSON asked for — leaves every row as it came.

Each row that is put off is also counted: how many entries of its class the
deferred files hold since the last monthly review, in the folders' trees
and on origin/main, this one included, and in which features. The count is worked out from the rows, not kept in a field:
each feature has a file of its own so that two branches never edit the same
lines, and a counter two branches raise would conflict at every merge.

    friction_classify.py --notes <file> [--own <this feature's file>]
                         [--claude-md <path>] <deferred folder>...

Rows on stdin, six tab-separated fields (friction_proposals.py); the rows to
put off on stdout; one line per proposal for the person in --notes.
SCLAUDE_CLASSIFY_MODEL picks the model (haiku).
"""
import collections
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
from friction_proposals import DEFAULT_CLASS, SCLAUDE_CLASS  # noqa: E402

MODEL = os.environ.get("SCLAUDE_CLASSIFY_MODEL", "haiku")
# The call stands between a fix session and the review of its fixes: a minute
# at most, and then the rows go as they came.
TIMEOUT = 60
COVERED = "claude-md-already-stated"
# The classes that are no one rule: what CLAUDE.md states already, a
# proposal naming no class, and a change to sclaude itself. Nothing is merged
# into them as "the same rule", and no count is said over them: their rows
# are unrelated, and a count would read as one rule coming back.
NO_RULE = (COVERED, DEFAULT_CLASS, SCLAUDE_CLASS)
CLAUDE_MD_MAX = 60000
QUOTE_MIN = 20
# A "covered" quote shares at least this many words with its proposal
# (shared_words). A quote copied word for word passed the check whatever
# it said: a proposal to sweep a retired page's mentions went off as
# already stated by a line about describing tables. A rule stated in other
# words still names the same things. STOP is English: in another language
# two of its filler words can still make a wrong quote pass. That takes
# the model's mistake first and a coincidence after it; the check is there
# for the plain miss, and a count of a CLAUDE.md's common words did not
# tell filler from a rule's nouns (decided 2026-11-21, at the user's word).
SHARED_MIN = 2
STOP = set("""
about above after again against also always another anything because been
before being both cannot does doing down during each every from further have
having here into itself just like more most must never none nothing once only
other over same should since some still such than that their them then there
these they this those through under until very were what when where which
while whose will with within without would your
""".split())


def squash(text):
    return " ".join(text.split())


def words(text):
    """The words of <text> that say something, each cut to its first five
    letters, so that "describe" and "description" are one. Any script: a
    product's CLAUDE.md need not be in English."""
    return {w[:5] for w in re.findall(r"[^\W\d_]\w+", text.lower())
            if len(w) >= 4 and w not in STOP}


def rule_of(text):
    """The rule alone of a row's text, "Proposal: <rule> (<context>)" as
    friction_proposals.rows writes it: the lead word is every row's, and
    the context tells where the rule came from, not what it says."""
    if text.startswith("Proposal: "):
        text = text[len("Proposal: "):]
    if text.endswith(")"):
        depth = 0
        for i in range(len(text) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(text[i], 0)
            if depth == 0:
                text = text[:i] if i else text
                break
    return text


def shared_words(quote, proposal):
    return words(quote) & words(rule_of(proposal))


def read_rows(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return [l.rstrip("\n") for l in fh if l.strip() and not l.startswith("#")]
    except OSError:
        return []


def last_reviewed(folder):
    try:
        stamp = open(os.path.join(folder, "last-reviewed"), encoding="utf-8").read().strip()
    except OSError:
        return ""
    return stamp if re.match(r"\d{4}-\d{2}-\d{2}$", stamp) else ""


def tail(path):
    """A deferred file by its rules folder: `team/deferred/x.tsv`."""
    return "/".join(os.path.normpath(os.path.abspath(path)).split(os.sep)[-3:])


def git(folder, *args):
    try:
        done = subprocess.run(["git", "-C", folder] + list(args), capture_output=True,
                              text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def upstream(folder):
    """The folder as origin/main has it: its files' rows by path, and its
    last-reviewed stamp. Rows put off after a review go to main from a tree
    of their own (deferred_to_main) and leave the branch, and the checkout the
    folder is in is not pulled for them: read from its tree alone, a rule put
    off twice in one feature counted as the first time both times. The folder
    need not exist here — a product's first rows leave none behind. No fetch:
    the push updated this repository's origin/main, and a fetch could eat the
    call's minute. Nothing on any failure."""
    base = os.path.realpath(folder)
    while base != os.path.dirname(base) and not os.path.isdir(base):
        base = os.path.dirname(base)
    top = git(base, "rev-parse", "--show-toplevel")
    if not top:
        return {}, ""
    rel = os.path.relpath(os.path.realpath(folder), top.strip())
    if rel.startswith(".."):
        return {}, ""
    rel = rel.replace(os.sep, "/")
    names = git(top.strip(), "ls-tree", "--name-only", "origin/main", "--", rel + "/") or ""
    files, stamp = {}, ""
    for name in names.splitlines():
        text = git(top.strip(), "show", "origin/main:" + name)
        if text is None:
            continue
        if name.endswith(".tsv"):
            files[os.path.join(folder, os.path.basename(name))] = [
                l for l in text.splitlines() if l.strip() and not l.startswith("#")]
        elif os.path.basename(name) == "last-reviewed" and re.match(r"\d{4}-\d{2}-\d{2}$", text.strip()):
            stamp = text.strip()
    return files, stamp


def folder_rows(folder, own, own_rows, own_only=False):
    """A folder's rows since its last review, from its tree and from
    origin/main, the feature's own file merged into its copy here (with
    own_only, that file alone); and whether the folder had one. The later
    of the tree's and main's last-reviewed bounds the rows main holds, the
    tree's the rest. A row the unpulled tree holds and main does not is
    either not on main yet or one the review on main took out; it is
    counted, since a count one too high costs nothing and one too low hides
    a rule that came back."""
    upstream_files, upstream_stamp = upstream(folder)
    tree_since = last_reviewed(folder)
    main_since = max(tree_since, upstream_stamp)
    files = {p: read_rows(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.tsv"))}
    seen = False
    out = []
    for path in sorted(set(files) | set(upstream_files)):
        tree = files.get(path, [])
        # The same file is the same rules folder's: <folder>/deferred/<feature>.tsv.
        # Another person's file of the same feature is theirs, and counts.
        mine = collections.Counter()
        if own and not seen and tail(path) == tail(own):
            seen = True
            mine = collections.Counter(own_rows)
        elif own_only:
            continue
        on_main = collections.Counter(upstream_files.get(path, []))
        for r, n in (collections.Counter(tree) | mine | on_main).items():
            out.extend([(main_since, r)] * on_main[r] + [(tree_since, r)] * (n - on_main[r]))
    return out, seen


def deferred_rows(folders, own):
    """Every row the deferred files hold since each folder's last review. Each
    folder is read from its tree and from origin/main (upstream), and an
    identical row counted as often as the fullest copy has it: rows sent to
    main leave the branch, and rows not sent yet are on the branch alone.
    When no folder given has a copy of the feature's own file, its own folder
    is read the same way — that file alone if the folder was given, all of it
    if not: a product's first rows leave no folder in the checkout."""
    out = []
    own_rows = read_rows(own) if own else []
    seen_own = False
    for folder in folders:
        rows, seen = folder_rows(folder, "" if seen_own else own, own_rows)
        seen_own = seen_own or seen
        out.extend(rows)
    if own and not seen_own:
        given = {tail(os.path.join(f, "x")).rsplit("/", 1)[0] for f in folders}
        rows, seen = folder_rows(os.path.dirname(own), own, own_rows,
                                 own_only=tail(own).rsplit("/", 1)[0] in given)
        out.extend(rows)
        if not seen:
            out.extend((last_reviewed(os.path.dirname(own)), r) for r in own_rows)
    rows = []
    for since, r in out:
        f = r.split("\t")
        if len(f) < 6:
            continue
        if since and f[0][:10] < since:
            continue
        rows.append(f)
    return rows


def prompt(proposals, classes, claude_md):
    listing = "\n".join("- %s: %s" % (k, squash(v)[:300]) for k, v in sorted(classes.items()))
    asked = "\n".join("%d. [%s] %s" % (i, p[4], squash(p[5])[:600])
                      for i, p in enumerate(proposals, start=1))
    return (
        "You sort proposed rules for a project's CLAUDE.md. Answer with JSON only, "
        "no prose and no code fence.\n\n"
        "For each numbered proposal decide one verdict:\n"
        '- "same": it is the rule of one of the existing classes below, or of an earlier '
        'proposal in this list, in other words. Give that class in "class", spelled exactly '
        'as listed (an earlier proposal\'s class is the one in its brackets).\n'
        '- "covered": the CLAUDE.md below already states this rule. Give in "quote" the '
        "sentence of CLAUDE.md that states it, copied exactly, at least a few words long.\n"
        '- "new": neither. When unsure, choose "new".\n\n'
        'Answer: [{"n": 1, "verdict": "same|covered|new", "class": "...", "quote": "..."}, ...]\n\n'
        "Existing classes, each with one entry:\n%s\n\n"
        "CLAUDE.md:\n<<<\n%s\n>>>\n\n"
        "Proposals:\n%s\n" % (listing or "(none)", claude_md_shown(claude_md), asked))


def claude_md_shown(text):
    """CLAUDE.md for the prompt, saying so when its tail is left out: a rule
    there is not "stated already" as far as the model can tell."""
    if len(text) <= CLAUDE_MD_MAX:
        return text or "(empty)"
    return "%s\n[cut here: %d more characters of CLAUDE.md not shown]" % (
        text[:CLAUDE_MD_MAX], len(text) - CLAUDE_MD_MAX)


def ask_model(text):
    """The model's answer as a list, or None."""
    with tempfile.TemporaryDirectory() as cwd:
        try:
            done = subprocess.run(
                ["claude", "-p", text, "--model", MODEL, "--tools", "",
                 "--no-session-persistence", "--output-format", "text"],
                cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT,
                stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
    if done.returncode != 0:
        return None
    body = done.stdout.strip()
    found = re.search(r"\[.*\]", body, re.S)
    if not found:
        return None
    try:
        answer = json.loads(found.group(0))
    except ValueError:
        return None
    return answer if isinstance(answer, list) else None


def ordinal(n):
    if 10 <= n % 100 <= 20:
        return "%dth" % n
    return "%d%s" % (n, {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def main():
    args = sys.argv[1:]
    notes_path = own = claude_md_path = ""
    folders = []
    while args:
        a = args.pop(0)
        if a == "--notes" and args:
            notes_path = args.pop(0)
        elif a == "--own" and args:
            own = args.pop(0)
        elif a == "--claude-md" and args:
            claude_md_path = args.pop(0)
        else:
            folders.append(a)
    proposals = [l.rstrip("\n").split("\t") for l in sys.stdin if l.strip()]
    proposals = [p for p in proposals if len(p) >= 6]
    if not proposals:
        return 1
    existing = deferred_rows(folders, own)
    classes = {}
    for f in existing:
        # Rules only: the deferred files hold other classes too — sclaude's
        # own defaults, restrictions put off — and a rule merged into one of
        # those would be counted as something it is not.
        if f[4].startswith("claude-md-") and f[4] not in (COVERED, DEFAULT_CLASS):
            classes[f[4]] = f[5]
    try:
        claude_md = open(claude_md_path, encoding="utf-8").read() if claude_md_path else ""
    except OSError:
        claude_md = ""

    verdicts = {}
    if classes or claude_md or len(proposals) > 1:
        answer = ask_model(prompt(proposals, classes, claude_md)) or []
        flat = squash(claude_md)
        for item in answer:
            if not isinstance(item, dict) or not isinstance(item.get("n"), int):
                continue
            v = item.get("verdict")
            # An existing class, or one an earlier proposal of this batch has.
            earlier = {p[4] for p in proposals[:max(0, item["n"] - 1)]}
            # Not the classes that are no rule (NO_RULE): the one rules
            # CLAUDE.md states go under (its quote is the check, and "same"
            # would skip it), and the catch-alls.
            if v == "same" and item.get("class") not in NO_RULE \
                    and (item.get("class") in classes or item.get("class") in earlier):
                verdicts[item["n"]] = ("same", item["class"])
            elif v == "covered" and isinstance(item.get("quote"), str):
                quote = squash(item["quote"])
                n = item["n"]
                said = proposals[n - 1][5] if 1 <= n <= len(proposals) else ""
                if len(quote) >= QUOTE_MIN and quote in flat \
                        and len(shared_words(quote, said)) >= SHARED_MIN:
                    verdicts[item["n"]] = ("covered", quote)

    kept, notes = [], []
    counted = collections.Counter(f[4] for f in existing)
    features = collections.defaultdict(set)
    for f in existing:
        features[f[4]].add(f[2])
    # What became of each class this batch brought: a later proposal that is
    # the same rule as an earlier one goes where that one went.
    went = {}
    for i, p in enumerate(proposals, start=1):
        # A change to sclaude is no rule for CLAUDE.md: neither stated there
        # nor the same as a rule, it goes as it came.
        if p[4] == SCLAUDE_CLASS:
            kept.append(p)
            continue
        verdict = verdicts.get(i)
        if verdict and verdict[0] == "same" and verdict[1] not in classes:
            verdict = went.get(verdict[1], verdict)
        # One with no verdict of its own goes where an earlier one of its
        # class went: the class it came with is the same rule's. Not the
        # class a proposal naming none gets: it holds unrelated rules.
        if not verdict and p[4] in went and p[4] not in NO_RULE:
            verdict = went[p[4]]
        if verdict and verdict[0] == "covered":
            notes.append("already in CLAUDE.md, put off as %s: %s — \"%s\"" % (
                COVERED, p[4], verdict[1][:160]))
            went.setdefault(p[4], verdict)
            # Its own class kept in the text: one class for every such rule
            # would count unrelated rules together.
            p = p[:4] + [COVERED, "Already in CLAUDE.md (\"%s\"), proposed as %s: %s" % (
                verdict[1][:200], p[4], p[5])]
            counted[p[4]] += 1
            features[p[4]].add(p[2])
            kept.append(p)
            continue
        went.setdefault(p[4], verdict if verdict and verdict[0] == "same" else ("same", p[4]))
        if verdict and verdict[0] == "same" and verdict[1] != p[4]:
            notes.append("the same rule as %s (was %s)" % (verdict[1], p[4]))
            p = p[:4] + [verdict[1]] + p[5:]
        counted[p[4]] += 1
        features[p[4]].add(p[2])
        kept.append(p)
    for p in kept:
        # Not for the classes that are no rule (NO_RULE).
        if p[4] in NO_RULE:
            continue
        n = counted[p[4]]
        line = "%s: %s time since the last monthly review" % (p[4], ordinal(n))
        if len(features[p[4]]) > 1:
            line += ", in %d features" % len(features[p[4]])
        if line not in notes:
            notes.append(line)
    sys.stdout.write("".join("\t".join(p) + "\n" for p in kept))
    if notes_path:
        try:
            with open(notes_path, "w", encoding="utf-8") as fh:
                fh.write("".join(n + "\n" for n in notes))
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
