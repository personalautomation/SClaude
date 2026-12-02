#!/usr/bin/env python3
"""A friction log that holds only proposals, as rows for the deferred file.

The friction review always puts a proposal off — a rule for the project's
CLAUDE.md, or a change to sclaude itself (class SCLAUDE_CLASS): they are
decided together once a month, by how often each comes back (_friction-body.md).
So a log with nothing else in it has nothing to decide, and on one feature
three friction reviews in a row were opus sessions whose whole work was one
line appended to friction-deferred.tsv. run_friction now asks this first, and
writes the rows itself when the answer is yes.

    friction_proposals.py <log> <project> <feature> <step>
    friction_proposals.py --brief <log>

Prints one row per proposal, in the deferred file's six tab-separated fields,
and exits 0 when every entry in the log is a proposal. Exits 1 and prints
nothing when any entry is something else, or the log cannot be read: that log
goes to a session as before.

An entry is the proposal line the step prompts describe,

    <date> proposal: <the rule>
    <date> proposal (<class>): <the rule>

followed by indented lines saying what it would have prevented. The class is
the deferred file's: a proposal that names none gets DEFAULT_CLASS, and the
monthly review groups by what the rule says when the classes do not.

With --brief, the same log as the terminal shows it: one line per proposal,
`<class>: <the rule>`, shortened to BRIEF_MAX — its context and the rest of
it are in the deferred file, which the monthly review reads whole.
"""
import re
import sys

DEFAULT_CLASS = "claude-md-proposal"
# A proposal about sclaude itself, not a rule for the product's CLAUDE.md
# (deferred.sh): no CLAUDE.md is written from it, and its rows are unrelated
# changes, not one rule seen again (friction_classify.py).
SCLAUDE_CLASS = "sclaude-default"
BRIEF_MAX = 200
PROPOSAL = re.compile(
    r"(\d{4}-\d{2}-\d{2})\S*\s+proposal\s*(?:\(([a-z0-9][a-z0-9-]*)\))?\s*:\s*(.+)")


def one_line(text):
    return " ".join(text.split())


def shortened(text, most=BRIEF_MAX):
    """`text` on one line, cut at a word under `most` characters, with "…"."""
    text = one_line(text)
    if len(text) <= most:
        return text
    cut = text[:most - 1].rsplit(" ", 1)[0] or text[:most - 1]
    return cut.rstrip(" ,;:.") + "…"


def entries_of(lines):
    """[date, class, rule, context lines] per entry, or None when the log is
    not proposals alone."""
    entries = []
    for line in lines:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        found = PROPOSAL.fullmatch(line.strip()) if not line[:1].isspace() else None
        if found:
            entries.append([found.group(1), found.group(2) or DEFAULT_CLASS,
                            found.group(3), []])
        elif line[:1].isspace() and entries:
            entries[-1][3].append(line.strip())
        else:
            return None
    return entries or None


def rows(lines, project, feature, step):
    """The rows, or None when the log is not proposals alone."""
    entries = entries_of(lines)
    if entries is None:
        return None
    out = []
    for date, klass, rule, context in entries:
        text = "Proposal: " + one_line(rule)
        if context:
            text += " (" + one_line(" ".join(context)) + ")"
        out.append("\t".join([date, project, feature, step, klass, text]))
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--brief":
        try:
            with open(sys.argv[2], encoding="utf-8") as fh:
                entries = entries_of(fh.readlines())
        except OSError:
            return 1
        if entries is None:
            return 1
        sys.stdout.write("".join("%s: %s\n" % (klass, shortened(rule))
                                 for _, klass, rule, _ in entries))
        return 0
    if len(sys.argv) != 5:
        return 1
    try:
        with open(sys.argv[1], encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return 1
    got = rows(lines, *sys.argv[2:5])
    if got is None:
        return 1
    sys.stdout.write("\n".join(got) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
