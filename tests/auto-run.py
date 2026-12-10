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
#     runs it;
#   * a stopped run is offered back by the main menu: `left` says what it
#     left, auto_stopped answers only for a dead run with something left,
#     and the menu's row carries it on while the rows below it keep their
#     meaning — the cursor on it unless the person stopped the run or it
#     waits on blockers (its callers tell auto_end which); `end auto mode`
#     and `sclaude auto end` take a stopped run's feature at work to its end,
#     then each finished one's retrospective and its removal, asked, and
#     forget the run, refused a live one, which the menu offers a stop row
#     for instead; a stop leaves the finished ones for that end.
#
# Run it with: python3 tests/auto-run.py
import json
import re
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

# --- a stopped run, offered back -------------------------------------------------

rec = {"queue": [{"number": 6, "title": "a"}, {"number": 5, "title": "b"}, {"number": 12, "title": "c"}],
       "current": {"slug": "five", "issue": 5}, "finished": ["six"], "finished_issues": [6],
       "failed_issues": []}
check("left: at work, queued, to clean up; the slug; how it ended", auto_queue.left(rec),
      "other\t#5 at work, 1 more queued, 1 to clean up\tfive")
check("left: the end written", auto_queue.left(dict(rec, ended="asked")).split("\t")[0], "asked")
check("left: nothing", auto_queue.left({"queue": [{"number": 6}], "finished_issues": [6]}), "")

stopped = r'''
SELF=sclaude
aq rec "$(auto_record)" new 1 1 "%s"
aq rec "$(auto_record)" set current '{"slug": "five", "issue": 5}'
''' % qfile
out, err, _ = run_bash(stopped + 'auto_stopped || echo NONE\n')
check("auto_stopped: a dead run's leftovers", out.startswith("other\t#5 at work"), True)
out, err, _ = run_bash(stopped.replace("new 1 1", 'new "$!" "$(proc_start $!)"')
                       .replace("aq rec", "sleep 30 & aq rec", 1)
                       + 'auto_stopped || echo NONE; kill $!\n')
check("auto_stopped: not while the run lives", out.splitlines()[-1:], ["NONE"])

with open(os.path.join(LIB, "commands", "menu.sh")) as fh:
    menu_sh = fh.read()
MENU = r'''
source "%s/commands/menu.sh"
require_repo() { :; }; review_branches() { :; }; prod_drift_report() { :; }
offer_epilogues() { :; }; features_blockers() { :; }; step_label() { echo "$1"; }
state_get() { echo 5; }
list_features() { printf 'five\t/w5\treview\nsix\t/w6\tdone\n'; }
pick_list() { echo "START=${PICK_LIST_START:-0}" >&2; shift; printf '%%s\n' "$@" >&2;
              PICK_LIST_START=0; echo "$PICK"; return 0; }
auto_carry_on() { echo CARRY; }; auto_forget() { echo FORGET; }; auto_stop_cmd() { echo "STOP $1"; }; start_feature() { echo NEW; }; cmd_config() { echo CONFIG; exit 0; }
cmd_resume() { echo "RESUME $1"; }
cmd_menu
''' % LIB
out, err, _ = run_bash(stopped + "PICK=3\n" + MENU)
check("menu: the auto row is chosen, the run carried on", out.splitlines()[-1:], ["CARRY"])
check("menu: the cursor starts on the auto row", "START=3" in err, True)
check("menu: the row says what is left", "auto mode\tcarry on where it stopped: #5 at work" in err, True)
check("menu: its feature at work is marked", "five\treview · auto mode's" in err, True)
out, err, _ = run_bash(stopped + "PICK=7\n" + MENU)
check("menu: config keeps its meaning below the auto row", out.splitlines()[-1:], ["CONFIG"])
out, err, _ = run_bash(stopped + "PICK=4\n" + MENU)
check("menu: end auto mode under it", (out.splitlines()[-1:], "end auto mode\t" in err), (["FORGET"], True))
out, err, _ = run_bash('rm -f "$(auto_record)"\nPICK=3\n'
                       + MENU.replace("cmd_menu\n", "auto_elsewhere() { return 0; }\ncmd_menu\n"))
check("menu: a live run elsewhere, a stop row under new feature",
      (out.splitlines()[-1:], "stop auto mode\t" in err, "START=0" in err), (["STOP feature"], True, True))
out, err, _ = run_bash('rm -f "$(auto_record)"\nPICK=5\n' + MENU)
check("menu: no run, no row, config where it was", (out.splitlines()[-1:], "auto mode" in err),
      (["CONFIG"], False))

out, err, _ = run_bash(stopped + 'aq rec "$(auto_record)" set ended asked\nPICK=7\n' + MENU)
check("menu: after a stop the person asked for, the row without the cursor",
      ("START=0" in err, "auto mode\t" in err), (True, True))
# The person's stops and the blockers clear the feature at work first.
out, err, _ = run_bash(stopped + 'aq rec "$(auto_record)" set current null\n'
                       'aq rec "$(auto_record)" set ended blocked\nPICK=7\n' + MENU)
check("menu: no feature at work, waiting on blockers: the row without the cursor",
      ("START=0" in err, "carry on where it stopped: 3 more queued" in err), (True, True))
out, err, _ = run_bash(stopped + r'''
auto_end "stopped: what is left of the queue waits on its blockers" blocked >/dev/null
aq rec "$(auto_record)" get ended
auto_end "stopped: 'five' (#5) did not reach its end" >/dev/null
aq rec "$(auto_record)" get ended
''')
check("auto_end: how it ended", out.splitlines(), ["blocked", "other"])
out, err, _ = run_bash(stopped + r'''
aq rec "$(auto_record)" push finished six
cmd_done() { echo "DONE $1"; }
feature_worktree() { echo w; }
auto_end "stopped as you asked" asked
''')
check("auto_end: a stop leaves the finished ones for the run's end",
      ("DONE six" in out, "waiting for their clean-up at the run's end (or sclaude done <name>): six" in out),
      (False, True))
out, err, _ = run_bash(stopped + r'''
aq rec "$(auto_record)" set current null
aq rec "$(auto_record)" push finished six
aq rec "$(auto_record)" push finished seven
feature_worktree() { [[ "$1" == six ]] && echo w; }
auto_end "stopped as you asked" asked
aq rec "$(auto_record)" get finished
''')
check("auto_end: a stop with issues queued names only the trees still there; the record keeps both",
      ("clean-up at the run's end (or sclaude done <name>): six\n" in out, out.splitlines()[-1]),
      (True, '["six", "seven"]'))
# A stop asked during the last queued feature: the queue is through, so this
# is the run's real end, whatever the words of why it stopped.
out, err, _ = run_bash(stopped + r'''
for n in 6 1 2; do aq rec "$(auto_record)" push finished_issues "$n"; done
aq rec "$(auto_record)" set current null
aq rec "$(auto_record)" push finished six
aq rec "$(auto_record)" set stop feature
feature_worktree() { [[ ! -e "done-$1" ]] && echo w; }
cmd_done() { echo "DONE $1"; touch "done-$1"; }
auto_loop
[[ -e "$(auto_record)" ]] && echo KEPT || echo GONE
''')
check("auto_end: a stop on the last queued feature leads to the clean-up, then the record goes",
      ("Auto mode stopped as you asked." in out, "DONE six" in out, out.splitlines()[-1]),
      (True, True, "GONE"))
with open(os.path.join(LIB, "commands", "auto_run.sh")) as fh:
    auto_sh = fh.read()
# Each call by its whole line: a message may quote inside a $( ).
calls = [(line, (re.search(r'" (asked|blocked|other)\b', line) or [None, None])[1])
         for line in auto_sh.splitlines() if re.match(r'\s*(\{ )?auto_end "|.*\|\| \{ auto_end "', line)]
check("auto_end: every stop the person asked for, and the blockers, say so",
      [line for line, kind in calls
       if ("as you asked" in line) != (kind == "asked") or ("blockers" in line) != (kind == "blocked")],
      [])
check("auto_end: its calls found", len(calls) > 5, True)

FORGET = r'''
SELF=sclaude
aq rec "$(auto_record)" push finished six
ask() { printf -v "$2" n; }
step_label() { echo "$1"; }
state_get() { echo review; }
feature_worktree() { [[ "$1" == five && ! -e gone ]] && echo w5; }
cmd_resume() { echo "RESUME $1"; [[ -n "${FINISH:-}" ]] && aq rec "$(auto_record)" push finished five; }
auto_forget; echo "rc=$?"
[[ -e "$(auto_record)" ]] && echo KEPT || echo GONE
'''
def lines(out):
    return [l for l in out.splitlines() if l.startswith(("RESUME", "rc=", "GONE", "KEPT", "Auto mode"))
            or "clean-up: " in l]
out, err, _ = run_bash(stopped + "FINISH=1\n" + FORGET)
check("auto end: the feature at work finished first, then the clean-up, then the record forgotten",
      lines(out),
      ["Auto mode: 'five' goes on to its end first, then the clean-up.",
       "Auto mode: carrying on with 'five'.", "RESUME five",
       "Auto mode stopped as you asked.",
       "  Finished, each one's retrospective now, then its clean-up: six five",
       "Auto mode ended: its queue is forgotten, and sclaude auto makes a new one.", "rc=0", "GONE"])
out, err, _ = run_bash(stopped + FORGET)
def rec_get(key):
    return subprocess.run(["python3", os.path.join(LIB, "github", "auto_queue.py"), "rec",
                           os.path.join(tmp, "auto.json"), "get", key],
                          capture_output=True, text=True).stdout.strip()
check("auto end: a feature that did not reach its end keeps the record, comes back with auto end",
      (lines(out)[-2:], "then sclaude auto end" in out, rec_get("ending"), rec_get("ended")),
      (["rc=0", "KEPT"], True, "True", "asked"))
out, err, _ = run_bash(stopped + r'''
aq rec "$(auto_record)" set ending true
auto_loop() { :; }
auto_carry_on
auto_ending && echo ENDING || echo WHOLE
''')
check("a plain carry-on takes the whole run on again", out.splitlines()[-1:], ["WHOLE"])
out, err, _ = run_bash(stopped + "touch gone\n" + FORGET)
check("auto end: its feature already gone, the clean-up offered at once",
      [l for l in lines(out) if not l.startswith("Auto mode is ending")],
      ["  Finished, each one's retrospective now, then its clean-up: six",
       "Auto mode ended: its queue is forgotten, and sclaude auto makes a new one.", "rc=0", "GONE"])
# Being ended, the run ends after its feature whatever the stop word says —
# [a] toggles that word — and `sclaude auto stop none` takes the end back.
out, err, _ = run_bash(stopped + r'''
ask() { printf -v "$2" n; }
auto_candidates() { echo CANDIDATES; return 1; }
aq rec "$(auto_record)" set ending true
aq rec "$(auto_record)" set current null
auto_loop
[[ -e "$(auto_record)" ]] && echo KEPT || echo GONE
''')
check("ending: the loop ends the run with the stop word cleared",
      ("CANDIDATES" in out, out.splitlines()[-2:]),
      (False, ["Auto mode ended: its queue is forgotten, and sclaude auto makes a new one.", "GONE"]))
out, err, _ = run_bash(stopped + r'''
aq rec "$(auto_record)" set ending true
auto_ending && echo ENDING
auto_here() { return 0; }
auto_tell() { :; }
auto_stop_cmd none >/dev/null
auto_ending || echo TAKEN-BACK
''')
check("ending: stop none takes it back", out.splitlines(), ["ENDING", "TAKEN-BACK"])
out, err, rc = run_bash(stopped.replace("new 1 1", 'new "$!" "$(proc_start $!)"')
                        .replace("aq rec", "sleep 30 & aq rec", 1)
                        + FORGET.replace("auto_forget;", 'trap "kill $!" EXIT; auto_forget;'))
check("auto end: refused while the run lives", (rc, "stop it first" in err), (1, True))


# --- the picker -------------------------------------------------------------------

with open(os.path.join(LIB, "core", "picker.sh")) as fh:
    picker = fh.read()
with open(os.path.join(LIB, "commands", "start.sh")) as fh:
    start = fh.read()
check("picker: answers auto, and start_feature runs it",
      'echo "auto"' in picker and "auto)   cmd_auto ;;" in start, True)

# --- whose issues ------------------------------------------------------------------
# Several assignees: the run is asked whose it takes — mine and nobody's first —
# and the others are left out, with what they block (the links stay law).
mixed = auto_queue.candidates([
    dict(issue(20, "mine"), assignees=[{"login": "me"}, {"login": "bob"}]),
    issue(21, "nobody's"), dict(issue(22, "bob's"), assignees=[{"login": "bob"}]),
    issue(23, "waits on bob's", blockers=[22]), dict(issue(24, "ann's"), assignees=[{"login": "ann"}]),
], busy=[], me="me")
check("groups: me, nobody, then the others by count",
      auto_queue.groups(mixed),
      [("me", "assigned to me", 1), ("none", "assigned to nobody", 2),
       ("@bob", "assigned to @bob", 2), ("@ann", "assigned to @ann", 1)])
got = auto_queue.take(mixed, ["me", "none"])
check("take: the groups chosen, a blocker left out takes its dependants",
      ([c["number"] for c in got["issues"]], sorted((l["number"], l["why"]) for l in got["left_out"])),
      ([20, 21], [(22, "assigned to @bob, not among the assignees taken"),
                  (23, "blocked by #22, which auto mode does not take"),
                  (24, "assigned to @ann, not among the assignees taken")]))
check("take: an issue of several assignees is in each one's group",
      [c["number"] for c in auto_queue.take(mixed, ["@bob"])["issues"]], [20, 22])
check("groups: one group, nothing to ask",
      auto_queue.groups(auto_queue.candidates([issue(30), issue(31)], busy=[])),
      [("none", "assigned to nobody", 2)])
with open(os.path.join(tmp, "mixed.json"), "w") as fh:
    json.dump(mixed, fh)
out, err, _ = run_bash(r'''
replies=("" "1 9" "1,2")
ask() { printf -v "$2" '%s' "${replies[0]}"; replies=("${replies[@]:1}"); }
auto_assignees "MIXED"; echo "rc=$? take=$AUTO_TAKE"
'''.replace("MIXED", os.path.join(tmp, "mixed.json")))
check("auto_assignees: numbered groups, asked again until every number is one, several taken",
      ([l.strip() for l in out.splitlines() if l.strip()[:2].strip(".").isdigit() or l.startswith("rc=")],
       err.count("Numbers from 1 to 4.")),
      (["1. assigned to me — 1 issue(s)", "2. assigned to nobody — 2 issue(s)",
        "3. assigned to @bob — 2 issue(s)", "4. assigned to @ann — 1 issue(s)", "rc=0 take=me none"], 2))

bobs = auto_queue.candidates([dict(issue(40, "bob's"), assignees=[{"login": "bob"}])], busy=[], me="me")
with open(os.path.join(tmp, "bobs.json"), "w") as fh:
    json.dump(bobs, fh)
out, err, _ = run_bash(r'''
ask() { printf -v "$2" 1; }
auto_assignees "BOBS"; echo "take=$AUTO_TAKE"
'''.replace("BOBS", os.path.join(tmp, "bobs.json")))
check("auto_assignees: one other assignee alone is asked too", out.splitlines()[-1:], ["take=@bob"])
check("take: the person named as you beside the others",
      auto_queue.take(mixed, ["@ann"])["left_out"][0]["why"],
      "assigned to @bob, you, not among the assignees taken")
out, err, _ = run_bash(r'''
gh_repo() { :; }; auto_busy_issues() { :; }
aq() { if [[ $1 == candidates ]]; then cat "MIXED"; else python3 "$LIB/github/auto_queue.py" "$@"; fi; }
aq rec "$(auto_record)" new 1 1 "QUEUE"
aq rec "$(auto_record)" set assignees '["@ann"]'
auto_candidates "$PWD/c1" && python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["issues"]))' "$PWD/c1"
auto_candidates "$PWD/c2" fresh && python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["issues"]))' "$PWD/c2"
'''.replace("MIXED", os.path.join(tmp, "mixed.json")).replace("QUEUE", qfile))
check("auto_candidates: the record's assignees later in a run, none on a fresh start",
      out.splitlines()[-2:], ["1", "5"])

if failures:
    for name, want, got in failures:
        print("FAIL %s\n  want: %r\n  got:  %r" % (name, want, got))
    sys.exit(1)
print("ok: auto mode")
