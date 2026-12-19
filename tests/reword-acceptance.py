#!/usr/bin/env python3
#
# reword_acceptance in acceptance.sh: as the review closes, a criterion the plan words
# otherwise than the issue is shown and offered to the issue. A yes writes it
# (acceptance.py --reword), a no is remembered for that same difference, and a
# new difference asks again. With acceptanceReword: write it is written
# without a question, and step 4 runs it as each of its sessions ends.
#
# acceptance.py is stood in for by a script that answers from files, so that
# no issue is read or written; the question is answered from a file too.
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "sclaude", "lib")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, failures, finish  # noqa: E402


def function(source, name):
    m = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), source, re.S | re.M)
    if not m:
        failures.append(("function-present-" + name, True, False))
        return ""
    return m.group(0)


with open(os.path.join(LIB, "cycle", "acceptance.sh")) as fh:
    SOURCE = fh.read()
BODY = function(SOURCE, "reword_shared") + function(SOURCE, "reword_here") + function(SOURCE, "reword_acceptance") + function(SOURCE, "reword_write")
EXTEND = function(SOURCE, "acceptance_differs") + function(SOURCE, "extend_acceptance")
with open(os.path.join(LIB, "core", "ui.sh")) as fh:
    UI = fh.read()
IS_YES = function(UI, "is_yes") + function(UI, "is_no")

# Answers --reworded with the difference in `differs`, and records --reword.
FAKE = r'''#!/usr/bin/env python3
import os, sys
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the fake lib, above cycle/
mode = sys.argv[1]
if mode == "--reworded":
    with open(os.path.join(here, "differs")) as fh:
        sys.stdout.write(fh.read())
elif mode == "--extend":
    with open(os.path.join(here, "extended")) as fh:
        sys.stdout.write(fh.read())
elif mode == "--reword":
    with open(os.path.join(here, "written"), "a") as fh:
        fh.write(sys.argv[2] + "\n")
    sys.stdout.write("reworded\n")
'''

tmp = tempfile.mkdtemp(prefix="sclaude-reword-")
try:
    lib = os.path.join(tmp, "lib")
    os.makedirs(os.path.join(lib, "cycle"))
    with open(os.path.join(lib, "cycle", "acceptance.py"), "w") as fh:
        fh.write(FAKE)
    wt = os.path.join(tmp, "wt")
    feature = os.path.join(wt, ".sclaude", "local", "feature")
    os.makedirs(feature)
    with open(os.path.join(feature, "state.json"), "w") as fh:
        fh.write('{"issue": 7}\n')
    with open(os.path.join(feature, "plan.md"), "w") as fh:
        fh.write("## Acceptance criteria\n\n- AC1. From three letters.\n")

    def run(differs, answer, mode="ask"):
        with open(os.path.join(lib, "differs"), "w") as fh:
            fh.write(differs)
        script = ('source "%s/core/state.sh"\nLIB="%s"\nBOLD=""; OFF=""\n'
                  'info() { printf "INFO %%s\\n" "$*"; }\nwarn() { printf "WARN %%s\\n" "$*"; }\n'
                  'ask_forget() { echo FORGOT; }\n'
                  'ask() { echo ASKED; printf -v "$2" "%%s" "%s"; }\n'
                  'project_reword_mode() { echo %s; }\n%s\n%s\n'
                  'reword_acceptance "%s"\n') % (os.path.abspath(LIB), lib, answer, mode,
                                                  IS_YES, BODY, wt)
        return subprocess.run(["bash", "-c", script], capture_output=True,
                              text=True).stdout

    def written():
        path = os.path.join(lib, "written")
        if not os.path.exists(path):
            return 0
        with open(path) as fh:
            return len(fh.read().splitlines())

    one = "differs\nAC1\tFrom two letters.\tFrom three letters.\n"
    out = run("unchanged\n", "y")
    check("nothing differs: no question", "ASKED" in out, False)

    out = run(one, "n")
    check("a difference is asked about", "ASKED" in out, True)
    check("both wordings are shown",
          "From two letters." in out and "From three letters." in out, True)
    check("a no writes nothing", written(), 0)

    out = run(one, "y")
    check("the same difference after a no is not asked again", "ASKED" in out, False)

    # The question's context is the difference alone: what was printed before
    # it is forgotten first, so the phone gets the wording, not the step.
    long_have = "When the text is too long for a link it is cut from the end, and the link stays last."
    long_want = "When the text is too long for a link it is cut from the end, line by line, and the link stays last."
    out = run("differs\nAC5\t%s\t%s\n" % (long_have, long_want), "n")
    lines = out.splitlines()
    check("what came before is forgotten before the difference is shown",
          lines.index("FORGOT") < next(i for i, l in enumerate(lines) if "otherwise than issue" in l), True)
    check("a long shared start is said once",
          [l.strip() for l in lines if "AC5, in both:" in l],
          ["AC5, in both: When the text is too long for a link it is cut from the end,…"])
    check("then only where they part",
          [l.strip() for l in lines if "AC5 in the" in l],
          ["AC5 in the issue: …and the link stays last.",
           "AC5 in the plan:  …line by line, and the link stays last."])
    # The phone hears the header, which names the criteria; their wording is
    # for the terminal alone (reword_here), not through info or warn.
    check("the header names the criteria by number",
          [l for l in lines if "otherwise than issue" in l], ["WARN   The plan words AC5 otherwise than issue #7:"])
    check("the wording is not said to the topic",
          [l for l in lines if l.startswith(("INFO", "WARN")) and "AC5" in l and " in the " in l], [])
    check("a short shared start is not split",
          "in both" in run("differs\nAC6\tFrom two.\tFrom three.\n", "n"), False)

    three = "differs\nAC3\tA.\tB.\n"
    out = run(three, "")
    check("no answer is asked", "ASKED" in out, True)
    check("no answer writes nothing", written(), 0)
    out = run(three, "n")
    check("no answer is not kept as a no: asked again", "ASKED" in out, True)

    out = run("body\nAC4\tOld.\tNew.\n", "y")
    check("criteria in the description: shown, not asked", "ASKED" in out, False)
    check("...and told where to edit them", "edit them there" in out, True)
    check("...and nothing written", written(), 0)

    two = one + "AC2\tOld.\tNew.\n"
    out = run(two, "y")
    check("a new difference asks again", "ASKED" in out, True)
    check("a yes writes the issue", written(), 1)
    check("and says so", "now reads as the plan" in out, True)

    # acceptanceReword: write — no question, one line naming the criteria.
    out = run("differs\nAC8\tOld.\tNew.\n", "n", "write")
    check("write: not asked", "ASKED" in out, False)
    check("write: the issue is written", written(), 2)
    check("write: one line says which",
          [l for l in out.splitlines() if l.strip()],
          ["INFO   Issue #7 now reads as the plan: AC8 — those boxes empty again."])
    body = "body\nAC9\tOld.\tNew.\n"
    out = run(body, "y", "write")
    check("write: criteria in the description are still left to the person",
          ("edit them there" in out, written()), (True, 2))
    check("write: ...said again at the next close, the last word before QA",
          "edit them there" in run(body, "y", "write"), True)
    # A no given under ask does not hold the plan back under write.
    ten = "differs\nAC10\tOld.\tNew.\n"
    run(ten, "n")
    out = run(ten, "n", "write")
    check("write: an earlier no is written over", (written(), "now reads as the plan" in out), (3, True))

    # Under write, step 4 brings the issue up to the plan as each session
    # ends on its done marker, not only after the close's regression; never
    # for a session the person stopped or left for later, nor on a merged
    # pull request; ask keeps its question for the close.
    AFTER = function(SOURCE, "reword_after_session")

    def after(mode, auto, key, pr_state, branch="feat/x", differs=one):
        with open(os.path.join(lib, "differs"), "w") as fh:
            fh.write(differs)
        script = ('LIB="%s"\n'
                  'state_get() { [[ "$2" == branch ]] && echo %s || echo 7; }\n'
                  'project_reword_mode() { echo %s; }\n'
                  # The state's branch is the one asked about: any other
                  # (a detached HEAD's empty name) reads as not merged.
                  'branch_pr_state() { [[ "$1" == feat/x ]] && echo %s || echo OPEN; }\n'
                  'reword_write() { echo "WRITTEN $4"; }\nwarn() { echo "WARN $*"; }\n'
                  'SESSION_AUTO_CLOSED=%s\n%s\n'
                  'reword_after_session "%s" "%s"\n') % (lib, branch, mode, pr_state, auto, AFTER, wt, key)
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.strip()

    check("after a session: write, done marker, open PR — written", after("write", "1", "", "OPEN"), "WRITTEN AC1")
    check("after a session: ask — left to the close", after("ask", "1", "", "OPEN"), "")
    check("after a session: stopped by the person — not written", after("write", "", "", "OPEN"), "")
    check("after a session: left for later — not written", after("write", "1", "later", "OPEN"), "")
    check("after a session: merged — not written", after("write", "1", "", "MERGED"), "")
    check("after a session: no branch in the state — not written", after("write", "1", "", "OPEN", '""'), "")
    check("after a session: criteria in the description — nothing said, the close says it",
          after("write", "1", "", "OPEN", differs=body), "")
    check("after a session: nothing differs — nothing", after("write", "1", "", "OPEN", differs="unchanged\n"), "")
    with open(os.path.join(LIB, "cycle", "run.sh")) as fh:
        RUN = fh.read()
    at = RUN.index('  plan_report "$wt" "$step"\n')
    check("each step 4 session's end runs it",
          'if [[ "$step" == "review" ]]; then\n    reword_after_session "$wt" "$said_key" || true\n'
          in RUN[at:at + 300], True)

    # extend_acceptance lists what it wrote under "updated", and a criterion
    # the plan words otherwise apart from it: listed among the additions, it
    # read as if the issue had taken the new wording.
    def extend(out_text):
        with open(os.path.join(lib, "extended"), "w") as fh:
            fh.write(out_text)
        script = ('source "%s/core/state.sh"\nLIB="%s"\n'
                  'info() { printf "I %%s\\n" "$*"; }\nwarn() { printf "W %%s\\n" "$*"; }\n'
                  '%s\nextend_acceptance "%s"\n') % (os.path.abspath(LIB), lib, EXTEND, wt)
        return subprocess.run(["bash", "-c", script], capture_output=True,
                              text=True).stdout

    out = extend("extended\nAC3 added\nAC2 reads differently\n")
    lines = out.splitlines()
    updated = next(i for i, l in enumerate(lines) if "updated from the plan" in l)
    differ = next((i for i, l in enumerate(lines) if "differ from issue" in l), None)
    check("extend: the addition is listed as updated",
          lines[updated + 1].strip(), "I     AC3 added".strip())
    check("extend: a reworded criterion gets its own warning", differ is not None, True)
    check("extend: ...below the additions, not among them",
          differ is not None and lines.index("I     AC2 reads differently") > differ, True)
    out = extend("extended\nAC3 added\n")
    check("extend: nothing reworded, no warning", "differ from issue" in out, False)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish()
