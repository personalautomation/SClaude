#!/usr/bin/env python3
#
# What the person runs by hand once production is deployed.
#
# Some features leave a step no merge carries out: data to fill in, a
# setting to switch, a job to start once the code is live. A session that
# leaves one writes it under the plan's `## After the deploy` section, one
# list item each (prompts/plan.md, code.md, review.md), and sclaude says the
# section as the production pass ends (remind_prod in deploy.sh). Said anywhere
# else — a session's last report, a review thread — it was read once and
# forgotten by the time the deploy came.
#
#   after_deploy.py list <plan>   the section's lines as written, nothing without it
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path

# The section's heading, at any of the top three levels, as the prompts write
# it; `tests/after-deploy.py` checks they agree.
SECTION = re.compile(r"^(?P<level>#{1,3})\s+After the deploy\s*:?\s*$", re.IGNORECASE)
HEADING = re.compile(r"^(?P<level>#{1,6})\s")
FENCE = re.compile(r"^\s*(```|~~~)")
# A note to the plan's readers, not a step: `<!-- added in review -->`.
COMMENT = re.compile(r"^\s*<!--.*-->\s*$")


def lines(text):
    """The section's lines as written, blank lines and a line that is only an
    HTML comment left out: a command in a fenced block under an item, or a lead-in line before
    one, is what the person has to run, and a list of the items alone said
    their labels without it. A fence before the section is skipped whole: a
    plan quoting an example of the section is not one."""
    out = []
    level = None
    fenced = False
    for line in (text or "").splitlines():
        if FENCE.match(line):
            fenced = not fenced
            # Kept inside the section: where a command starts and ends.
            if level is not None:
                out.append(line.rstrip())
            continue
        if level is None:
            found = None if fenced else SECTION.match(line)
            if found:
                level = len(found.group("level"))
            continue
        heading = None if fenced else HEADING.match(line)
        if heading and len(heading.group("level")) <= level:
            break
        if line.strip() and not (COMMENT.match(line) and not fenced):
            out.append(line.rstrip())
    return out


def main(args):
    if len(args) == 2 and args[0] == "list":
        try:
            with open(args[1], encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            return 0
        for line in lines(text):
            print(line)
        return 0
    print("usage: after_deploy.py list <plan>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
