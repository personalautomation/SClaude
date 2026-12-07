#!/usr/bin/env python3
#
# Auto mode (sclaude/lib/commands/auto_run.sh, sclaude/lib/github/auto_queue.py).
#
# Guarded here:
#
#   * the queue keeps the formal links as law whatever the ordering session
#     answers: an issue comes after its blockers, an epic is not taken, an
#     issue blocked by one nobody here takes is left out, a skipped issue
#     takes what builds on it along, and without an answer the order is the
#     plain one — one's own first, then the oldest;
#   * the record: `next` takes the first issue that may start now, `owns`
#     says whether a process is the run, and its list operations;
#   * `plan-open` (session_end.py), which the watcher reads to take step 1's
#     plan as approved, answers for a call left open and not for one answered;
#   * the gates answer themselves only in the process the record names, with
#     a feature at work, and not while it cleans up: the ship, QA and the
#     merge, the review's go-on, and the cycle's end going to the record
#     instead of the clean-up;
#   * the stop after a step is taken once, by stop_asked;
#   * the prompts' <if:auto-run> blocks are there, and render_prompt turns
#     the Accept question off under it;
#   * the picker offers auto mode when there are issues, and start_feature
#     runs it.
#
# Run it with: python3 tests/auto-run.py
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import auto_queue  # noqa: E402
import session_end  # noqa: E402

failures = []


def check(name, got, want):
    if got != want:
        failures.append((name, want, got))


def issue(number, title="t", blockers=(), children=0, parent=None, mine=False, state="OPEN"):
    return {
        "number": number, "title": title, "body": "body of %d" % number, "labels": [],
        "assignees": [{"login": "me"}] if mine else [],
        "blockedBy": {"nodes": [{"number": b, "state": "OPEN"} for b in blockers]},
        "subIssues": {"nodes": [{"number": 900 + i, "state": "OPEN"} for i in range(children)]},
        "parent": {"number": parent} if parent else None,
        "state": state,
    }


# --- candidates ------------------------------------------------------------------

issues = [
    issue(1, "model"), issue(2, "screen", blockers=[1]), issue(3, "epic", children=2),
    issue(4, "busy"), issue(5, "waits on busy", blockers=[4]), issue(6, "mine", mine=True),
    issue(7, "waits on an epic", blockers=[3]), issue(8, "chained", blockers=[5]),
]
cands = auto_queue.candidates(issues, busy=["4"], me="me")
taken = [c["number"] for c in cands["issues"]]
check("candidates: the free and the ones blocked inside", taken, [1, 2, 6])
left = {l["number"]: l["why"] for l in cands["left_out"]}
check("candidates: in progress left out", "in progress" in left.get(4, ""), True)
check("candidates: an epic left out", left.get(3, "").startswith("an epic"), True)
check("candidates: blocked by one in progress left out", "#4" in left.get(5, ""), True)
check("candidates: blocked by an epic left out", "#3" in left.get(7, ""), True)
check("candidates: a chain on a left-out one left out", "#5" in left.get(8, ""), True)
check("candidates: mine marked", [c["mine"] for c in cands["issues"] if c["number"] == 6], [True])

# --- order -----------------------------------------------------------------------

plain = auto_queue.order(cands)
check("order without an answer: mine first, then the oldest, blockers kept",
      [q["number"] for q in plain["queue"]], [6, 1, 2])

answer = 'Thinking {not json} here.\n{"order": [{"number": 2, "why": "screen"}, ' \
         '{"number": 1, "why": "model"}, {"number": 99, "why": "unknown"}], ' \
         '"skip": [{"number": 6, "why": "a question"}]}'
got = auto_queue.order(cands, answer)
check("order: a blocker goes first whatever the answer says",
      [q["number"] for q in got["queue"]], [1, 2])
check("order: the reasons kept", [q["why"] for q in got["queue"]], ["model", "screen"])
check("order: skipped with why", got["skipped"], [{"number": 6, "why": "a question"}])

got = auto_queue.order(cands, '{"order": [{"number": 6}], "skip": [{"number": 1, "why": "dup"}]}')
check("order: a skip takes what builds on it", [q["number"] for q in got["queue"]], [6])
check("order: the dependant's why names the skipped",
      [s["number"] for s in got["skipped"]], [1, 2])

got = auto_queue.order(cands, '{"order": [{"number": 2}]}')
check("order: the ones the answer left out follow, in the plain order",
      [q["number"] for q in got["queue"]], [6, 1, 2])

loop = auto_queue.candidates([issue(10, blockers=[11]), issue(11, blockers=[10])], busy=[])
got = auto_queue.order(loop)
check("order: a cycle of blockers is left out", [s["number"] for s in got["skipped"]], [10, 11])
check("order: nothing queued from a cycle", got["queue"], [])

check("answer_of: no order is no answer", auto_queue.answer_of('{"x": 1}'), None)

text = auto_queue.prompt(cands)
check("prompt: names the blockers", "blocked by #1" in text, True)
check("prompt: asks for the shape order() reads", '"order": [' in text and '"skip": [' in text, True)

# --- the record --------------------------------------------------------------------

tmp = tempfile.mkdtemp()
rec = os.path.join(tmp, "auto.json")
qfile = os.path.join(tmp, "queue.json")
cfile = os.path.join(tmp, "cands.json")
with open(qfile, "w") as fh:
    json.dump(plain, fh)
with open(cfile, "w") as fh:
    json.dump(cands, fh)


def aq(*args):
    out = subprocess.run([sys.executable, os.path.join(LIB, "github", "auto_queue.py")] + list(args),
                         capture_output=True, text=True, timeout=30)
    return out.returncode, out.stdout.strip()


aq("rec", rec, "new", "4242", "77", qfile)
check("rec new: the queue", [q["number"] for q in auto_queue.load(rec)["queue"]], [6, 1, 2])
check("owns: the run's process", aq("owns", rec, "4242", "77")[0], 0)
check("owns: another start time is not", aq("owns", rec, "4242", "78")[0], 1)
check("owns current: none at work", aq("owns", rec, "4242", "77", "current")[0], 1)
aq("rec", rec, "set", "current", '{"slug": "6-mine", "issue": 6}')
check("owns current: one at work", aq("owns", rec, "4242", "77", "current")[0], 0)
check("next: the first that may start", aq("next", rec, cfile), (0, "6\tmine"))
aq("rec", rec, "push", "finished_issues", "6")
aq("rec", rec, "push", "finished_issues", "6")
check("push: once", auto_queue.load(rec)["finished_issues"], [6])
check("cas: set while the value is still the one expected",
      [aq("rec", rec, "cas", "stop", "", "feature")[0], aq("rec", rec, "cas", "stop", "", "step")[0],
       aq("rec", rec, "cas", "stop", "feature", "null")[0], auto_queue.load(rec)["stop"]],
      [0, 1, 0, None])
check("toggle: none to the value, any value to none",
      [aq("rec", rec, "toggle", "stop", "feature")[0], auto_queue.load(rec)["stop"],
       aq("rec", rec, "set", "stop", "step")[0], aq("rec", rec, "toggle", "stop", "feature")[0],
       auto_queue.load(rec)["stop"]],
      [0, "feature", 0, 0, None])
check("a write to a record gone does not make it again",
      [aq("rec", rec + ".gone", "set", "stop", "feature")[0], os.path.exists(rec + ".gone")], [1, False])
check("next: a finished one is not taken again", aq("next", rec, cfile), (0, "1\tmodel"))
blocked = json.loads(json.dumps(cands))
blocked["issues"] = [c for c in blocked["issues"] if c["number"] != 1]
blocked["issues"][0]["blockers"] = [1]  # #2 still waits on #1, open
with open(cfile, "w") as fh:
    json.dump(blocked, fh)
check("next: one still blocked waits, and a gone one is passed", aq("next", rec, cfile), (0, ""))
aq("rec", rec, "push", "finished", "6-mine")
aq("rec", rec, "pull", "finished", "6-mine")
check("pull", auto_queue.load(rec)["finished"], [])
aq("rec", rec, "set", "stop", "feature")
check("set a word", aq("rec", rec, "get", "stop"), (0, "feature"))
aq("rec", rec, "set", "stop", "null")
check("set null", aq("rec", rec, "get", "stop")[0], 1)

# --- plan-open -------------------------------------------------------------------


def entry(kind, content, ts):
    return {"type": kind, "timestamp": ts, "message": {"content": content}}


transcript = os.path.join(tmp, "plan.jsonl")
lines = [
    entry("assistant", [{"type": "tool_use", "name": "ExitPlanMode", "id": "a", "input": {"plan": "p1"}}],
          "2026-12-01T10:00:00Z"),
    entry("user", [{"type": "tool_result", "tool_use_id": "a", "content": "The user doesn't want to proceed"}],
          "2026-12-01T10:01:00Z"),
]
with open(transcript, "w") as fh:
    fh.write("\n".join(json.dumps(l) for l in lines) + "\n")
check("plan-open: an answered call is not open", session_end.plan_open(transcript, 0), False)
lines.append(entry("assistant", [{"type": "tool_use", "name": "ExitPlanMode", "id": "b",
                                  "input": {"plan": "p2"}}], "2026-12-01T10:05:00Z"))
with open(transcript, "w") as fh:
    fh.write("\n".join(json.dumps(l) for l in lines) + "\n")
check("plan-open: the last call waits", session_end.plan_open(transcript, 0), True)
check("plan-open: put up before the watcher began is not this launch's",
      session_end.plan_open(transcript, 1_900_000_000), False)

# --- the gates, in the shell ---------------------------------------------------------


def run_bash(script):
    body = "set -uo pipefail\n"
    body += 'BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; BLUE=""; OFF=""\n'
    for name in ("core/io", "core/ui", "core/procinfo", "core/state", "core/project",
                 "commands/auto_run", "cycle/session_watch"):
        body += 'source "%s/%s.sh"\n' % (LIB, name)
    body += ('die()  { echo "$*" >&2; exit 1; }\n'
             'warn() { echo "$*" >&2; }\n'
             'info() { echo "$*"; }\n'
             'say()  { echo "$*"; }\n'
             'ask_feed() { :; }\n'
             'LIB="%s"\n' % LIB)
    body += script
    out = subprocess.run(["bash", "-c", body], cwd=tmp, capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, ASK_DIR=tmp, REPO=tmp))
    return out.stdout.strip(), out.stderr, out.returncode


proj = os.path.join(tmp, "proj")
os.makedirs(os.path.join(proj, ".sclaude"))
with open(os.path.join(proj, ".sclaude", "config.json"), "w") as fh:
    json.dump({"ship": "ask", "qa": "github", "merge": "github"}, fh)
gates = r'''
REPO="%s"
aq rec "$(auto_record)" new "$1" "$2" "%s"
modes() { echo "$(project_ship_mode "$REPO") $(project_flow_mode qa "$REPO") $(project_flow_mode merge "$REPO")"; }
''' % (proj, qfile)
out, err, _ = run_bash(gates.replace('"$1" "$2"', '1 1') + 'modes\n')
check("gates: another process's record answers nothing", out, "ask github github")
out, err, _ = run_bash(gates.replace('"$1" "$2"', '"$$" "$(proc_start $$)"') + r'''
modes
aq rec "$(auto_record)" set current '{"slug": "x", "issue": 1}'
modes
AUTO_CLEANING=1 modes
''')
check("gates: this process, no feature at work, then one, then cleaning", out.splitlines(),
      ["ask github github", "auto auto auto", "ask github github"])
with open(os.path.join(proj, ".sclaude", "config.json"), "w") as fh:
    json.dump({"ship": "off"}, fh)
out, err, _ = run_bash(gates.replace('"$1" "$2"', '"$$" "$(proc_start $$)"') + r'''
aq rec "$(auto_record)" set current '{"slug": "x", "issue": 1}'
project_ship_mode "$REPO"
''')
check("gates: a project that never ships stays so", out, "off")

out, err, _ = run_bash(gates.replace('"$1" "$2"', '"$$" "$(proc_start $$)"') + r'''
cmd_done() { echo "cleaned $1"; }
cmd_dev() { :; }
cycle_end_done s1 "$REPO"
aq rec "$(auto_record)" set current '{"slug": "s2", "issue": 1}'
cycle_end_done s2 "$REPO" >/dev/null
aq rec "$(auto_record)" get finished
''')
check("cycle_end_done: the clean-up outside auto mode, the record inside",
      out.splitlines(), ["cleaned s1", '["s2"]'])

out, err, _ = run_bash(gates.replace('"$1" "$2"', '"$$" "$(proc_start $$)"') + r'''
say_here() { echo "$*"; }
SELF=sclaude
stop_asked "the step" f && echo first
aq rec "$(auto_record)" set stop step
stop_asked "the step" f >/dev/null && echo stopped
stop_asked "the step" f || echo once
aq rec "$(auto_record)" get stop
''')
check("stop after a step: taken once, and remembered as taken",
      out.splitlines(), ["stopped", "once", "stepped"])

out, err, _ = run_bash(r'''
ask() { return 1; }
SELF=sclaude
auto_confirm "%s" "%s" >/dev/null 2>&1 && echo started || echo cancelled
calls=0
ask() { calls=$((calls + 1)); if [[ $calls -eq 1 ]]; then printf -v "$2" '%%s' "421"; else printf -v "$2" '%%s' ""; fi; }
auto_confirm "%s" "%s" >/dev/null 2>&1 && echo "started after $calls"
''' % (cfile, qfile, cfile, qfile))
check("confirm: no answer is not an Enter; a typo is asked again", out.splitlines(),
      ["cancelled", "started after 2"])
check("show: the run's done and unfinished marked",
      auto_queue.show({"queue": [{"number": 1, "title": "a", "why": ""}, {"number": 2, "title": "b", "why": ""}],
                       "finished_issues": [1], "failed_issues": [2]}).splitlines(),
      ["   1. #1     a ✓ done", "   2. #2     b ✗ not finished by auto mode"])

# --- the prompts --------------------------------------------------------------------

for name in ("plan", "code"):
    with open(os.path.join(ROOT, "sclaude", "prompts", name + ".md")) as fh:
        text = fh.read()
    check("prompt %s: <if:auto-run> block" % name,
          text.count("<if:auto-run>") >= 1 and text.count("<if:auto-run>") == text.count("</if:auto-run>"),
          True)
with open(os.path.join(ROOT, "sclaude", "prompts", "code.md")) as fh:
    text = fh.read()
part = text[text.index("<if:part-alone>"):text.index("</if:part-alone>")]
check("code.md: a part's question to the person is left out in auto mode",
      "<if:not-auto-run>If something needs my answer" in part, True)
with open(os.path.join(LIB, "cycle", "prompt.sh")) as fh:
    text = fh.read()
check("prompt.sh: sets the key and turns the Accept question off",
      "SCLAUDE_V_AUTO_RUN=1" in text and 'SCLAUDE_V_ASKS_ACCEPT=""' in text.split("SCLAUDE_V_AUTO_RUN=1", 1)[1][:80],
      True)
with open(os.path.join(LIB, "cycle", "session_end.py")) as fh:
    text = fh.read()
with open(os.path.join(LIB, "cycle", "session_watch.sh")) as fh:
    watch = fh.read()
check("the watcher asks plan-open, and writes the word session_ended reads",
      "plan-open" in watch and "echo next-auto" in watch and '"plan-open"' in text, True)
with open(os.path.join(LIB, "cycle", "run.sh")) as fh:
    run = fh.read()
check("session_ended names auto mode's word", "next-auto)" in run, True)

# --- the picker -------------------------------------------------------------------

with open(os.path.join(LIB, "core", "picker.sh")) as fh:
    picker = fh.read()
with open(os.path.join(LIB, "commands", "start.sh")) as fh:
    start = fh.read()
check("picker: answers auto, and start_feature runs it",
      'echo "auto"' in picker and "auto)   cmd_auto ;;" in start, True)

if failures:
    for name, want, got in failures:
        print("FAIL %s\n  want: %r\n  got:  %r" % (name, want, got))
    sys.exit(1)
print("ok: auto mode")
