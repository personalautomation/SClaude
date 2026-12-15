#!/usr/bin/env python3
#
# How the steps ask the person things (sclaude/prompts/_questions.md, included
# by every step's prompt, and plan.md's line on design options).
#
#   * design sketches go in each option's `preview`;
#   * where the client shows no previews and the tool refuses `preview`, the
#     sketches go in the message text and the question is asked with label and
#     description alone, and previews are not offered again in that session;
#   * every step that includes the note renders it.
#
# Run it with: python3 tests/questions-prompt.py
import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PROMPTS = os.path.join(ROOT, "sclaude", "prompts")
RENDER = os.path.join(ROOT, "sclaude", "lib", "cycle", "render_prompt.py")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check_true, finish  # noqa: E402

FALLBACK = "the tool then refuses `preview`"


def render(step):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("SCLAUDE_V_", "SCLAUDE_B_"))}
    env.update(SCLAUDE_V_FEATURE="demo-feature", SCLAUDE_V_BASE="main",
               SCLAUDE_V_NOT_IN_PARTS="1", SCLAUDE_V_ISSUE="41")
    out = subprocess.run([sys.executable, RENDER, os.path.join(PROMPTS, step + ".md"), PROMPTS],
                         env=env, capture_output=True, text=True)
    check_true("%s.md renders" % step, out.returncode == 0)
    return out.stdout


for step in ("plan", "code", "pr", "review", "sync"):
    text = render(step)
    check_true("%s.md puts sketches in previews" % step, "ASCII sketch in its `preview`" in text)
    check_true("%s.md says what to do when previews are refused" % step, FALLBACK in text)
    check_true("%s.md stops offering previews once refused" % step,
               "don't offer previews again for the rest of the session" in text)

plan = render("plan")
check_true("plan.md's design line points at the fallback",
           "every sketch does where the tool refuses `preview`" in plan)

finish()
