#!/usr/bin/env python3
#
# What the person runs by hand after the deploy (sclaude/lib/ship/after_deploy.py).
#
# A step only the person can take once production is live — data to fill
# in, a setting to switch — was said in a session's report or a review
# thread and forgotten by the time the deploy came. The plan keeps it under
# `## After the deploy`, and sclaude says it when production is done.
# Guarded here:
#
#   * the plan, development and review prompts name the section the way
#     after_deploy.py reads it, and name `## Stays as it is` alike;
#   * the parser takes the section's items, a line indented under one with
#     it, and nothing from a fenced example or the section after it;
#   * remind_prod says them once production is live, after the issue is
#     closed and before the epilogue, and says nothing when there are none.
#
# Run it with: python3 tests/after-deploy.py
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, os.path.join(LIB, "ship"))
import after_deploy  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402 — shell functions found by name

from tally import check, finish  # noqa: E402


# --- the prompts name the section as it is read -------------------------------
for name in ("plan.md", "code.md", "review.md"):
    text = open(os.path.join(ROOT, "sclaude", "prompts", name), encoding="utf-8").read()
    named = "`## After the deploy`" in text
    check("prompt-names-the-section-" + name,
          (named, bool(after_deploy.SECTION.match("## After the deploy"))), (True, True))

# The plan's `## Stays as it is` — what the feature must leave untouched — is
# named by the plan's prompt, kept to by step 2's and step 4's and read against
# by the local review's (local_review_prompt): renamed on one side alone, the section is
# written and nobody keeps to it.
for name in ("plan.md", "code.md", "review.md"):
    text = open(os.path.join(ROOT, "sclaude", "prompts", name), encoding="utf-8").read()
    check("prompt-names-stays-" + name, "`## Stays as it is`" in text, True)
REVIEW_SH = open(os.path.join(LIB, "review", "local_review.sh"), encoding="utf-8").read()
check("review-names-stays", 'a section headed "Stays as it is"' in REVIEW_SH, True)

# --- the parser ---------------------------------------------------------------
PLAN = """# Plan

## Acceptance criteria
- [ ] AC1. Something.

```
## After the deploy
- not this one, an example
```

## After the deploy
<!-- added in review -->
Once production is live:
- Fill the sample data on production
  once the owner says so.
  ```sql
  update t set x = 1;
  # not a heading, a comment in the command
  ```
1. Switch the setting on

## Agreed during review
- not this one either
"""
check("lines-of-the-section", after_deploy.lines(PLAN),
      ["Once production is live:", "- Fill the sample data on production", "  once the owner says so.",
       "  ```sql", "  update t set x = 1;", "  # not a heading, a comment in the command", "  ```",
       "1. Switch the setting on"])
check("no-section-no-lines", after_deploy.lines("# Plan\n\n## Parts\n- a\n"), [])
check("a-deeper-heading-stays-inside",
      after_deploy.lines("## After the deploy\n### Data\n- one\n## Next\n- two\n"), ["### Data", "- one"])

# --- remind_prod says them ----------------------------------------------------
DEPLOY = open(os.path.join(LIB, "ship", "deploy.sh"), encoding="utf-8").read()
body = DEPLOY[DEPLOY.index("\nremind_prod() {"):]
body = body[:body.index("\n}\n")]
check("said-after-the-issue-and-before-the-epilogue",
      body.rfind("issue_close_done") < body.find('after_deploy_tell "$wt"') < body.rfind("run_status "),
      True)
check("said-with-whether-production-is-live",
      'after_deploy_tell "$wt" "$prod_live"' in body, True)

tmp = tempfile.mkdtemp()
try:
    os.makedirs(os.path.join(tmp, ".sclaude", "local", "feature"))
    plan = os.path.join(tmp, ".sclaude", "local", "feature", "plan.md")
    fn = benchlib.functions(["after_deploy_tell"])

    marks = os.path.join(tmp, "marks")

    def tell(live="1"):
        # The state kept in a file by field, as state_get and state_set keep it.
        script = ('LIB="%s"; M="%s"; warn() { echo "WARN $*"; }\n'
                  'state_get() { [[ -f "$M.$2" ]] && cat "$M.$2"; }\n'
                  'state_set() { printf %%s "$3" > "$M.$2"; }\n'
                  '%s\nafter_deploy_tell "%s" %s' % (LIB, marks, fn, tmp, live))
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split("\n")

    with open(plan, "w") as fh:
        fh.write(PLAN)
    told = [ln for ln in tell() if ln]
    check("told-loud-as-written", (told[0], told[1], told[5], len(told)),
          ("WARN Left for you after the deploy:", "WARN   Once production is live:",
           "WARN     update t set x = 1;", 9))
    check("told-once-for-the-same-section", [ln for ln in tell() if ln], [])
    check("not-told-again-as-not-live-once-told-live", [ln for ln in tell("0") if ln], [])
    with open(plan, "w") as fh:
        fh.write(PLAN.replace("1. Switch the setting on", "1. Switch the setting on\n- Start the job"))
    check("told-again-with-a-step-added", [ln for ln in tell("0") if ln][-1], "WARN   - Start the job")
    check("the-mark-is-the-field-the-schema-names",
          os.path.exists(marks + ".prod_pass.after_told"), True)
    os.remove(marks + ".prod_pass.after_told")
    check("told-for-a-later-ship-when-not-live", [ln for ln in tell("0") if ln][0],
          "WARN Left for you once production is deployed:")
    check("told-again-when-the-declined-ship-goes-live", [ln for ln in tell("1") if ln][0],
          "WARN Left for you after the deploy:")
    with open(plan, "w") as fh:
        fh.write("# Plan\n")
    check("nothing-said-without-items", [ln for ln in tell() if ln], [])
    os.remove(plan)
    check("nothing-said-without-a-plan", [ln for ln in tell() if ln], [])
finally:
    subprocess.run(["rm", "-rf", tmp])

finish()
