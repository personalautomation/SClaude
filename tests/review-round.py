#!/usr/bin/env python3
#
# The review step, one round per session.
#
# On one pull request five review rounds ran in one conversation, and every file
# each fix read stayed in its context. Now a session fixes through subagents,
# and once the automatic review closes everything it fixed and posts new
# findings, it writes a marker and stops; the orchestrator ends it, records it
# in the issue, and opens a fresh one that sees only the threads still open.
#
# Guarded here:
#
#   * session_watch_start ends the claude process of that session — found by
#     `--session-id` or `--resume` and its id — once a marker appears and the
#     turn that wrote it has ended, and leaves every other process alone;
#   * it waits while the turn is still running, and calls the closing off when
#     a person types anything but /exit after the marker;
#   * session_watch_stop ends the watcher when the session exits by itself;
#   * session_end.py hands back the session's last message, the one printed
#     once the orchestrator has closed it;
#   * session_runs records why a session was ended, and the issue shows it;
#   * the snapshot a fresh session gets lists open review threads in full, with
#     their replies, across pages; of the resolved ones it counts them all and
#     lists in one line those on a file that still has an open thread, so a new
#     finding that would undo an earlier fix can be seen as one;
#   * the prompt names the same marker file the orchestrator watches;
#   * a closed round stays in the same session while its context is under
#     REVIEW_CONTEXT_MAX_TOKENS, and under REVIEW_CONTEXT_MAX_PCT of its
#     auto-compact window, and its prompt cache is likely alive (its last
#     request younger than REVIEW_CACHE_TTL less REVIEW_CACHE_MARGIN), and
#     goes to a fresh one otherwise — on the round marker's path and on the
#     local review's (review_reopen) alike: the tokens come from the
#     transcript, the share from what the status line left, and every review
#     session's end is logged with both.
#
# Run it with: python3 tests/review-round.py
import importlib.util
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, failures, finish  # noqa: E402
import benchlib  # noqa: E402 — shell functions found by name

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")

stand_ins = []


def functions(names):
    """The named shell functions, found by name in the whole library."""
    return benchlib.functions(names, missing=lambda name: failures.append(("function-present-" + name, True, False)))



RUN = "".join(open(os.path.join(LIB, m), encoding="utf-8").read()
          for m in ("cycle/run.sh", "cycle/session_watch.sh", "review/review_round.sh", "review/review_gate.sh",
                    "improve/friction.sh"))
WATCH = 'source "%s/core/state.sh"\nsource "%s/core/pane.sh"\nsource "%s/core/procinfo.sh"\nLIB="%s"\n' \
    % (LIB, LIB, LIB, LIB) + functions(
    ["done_marker", "wait_note", "session_watch_start", "session_watch_kill", "session_watch_stop", "stop_file"])
END = os.path.join(LIB, "cycle", "session_end.py")

tmp = tempfile.mkdtemp()
# wait_note writes here, run by tests/run or alone.
os.environ["SCLAUDE_WAITS_LOG"] = os.path.join(tmp, "waits.jsonl")
try:
    wt = os.path.join(tmp, "wt")
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    # A fresh id for each run: the watcher ends a session by
    # `pkill -f "--resume <id>"`, and with one id for every run, a second copy
    # of this test running at the same time (another session's suite) killed
    # this one's stand-ins, and checks that expect them alive failed at random.
    session = str(uuid.uuid4())

    def fake(args):
        """A long-running process whose arguments look like claude's; all of
        them are ended with the test, whatever stops it."""
        proc = subprocess.Popen(["bash", "-c", 'exec -a "claude %s" sleep 60' % args])
        stand_ins.append(proc)
        return proc

    def run_watcher(script, stdout=None):
        """Start a watcher script in a session of its own, so that it goes as a
        group with its watcher's loop, which nothing else ends: by
        end_watcher, on a timeout, an interrupt or any error alike."""
        return subprocess.Popen(["bash", "-c", script], stdout=stdout, text=True,
                                start_new_session=True)

    def end_watcher(proc, clean):
        """Wait for the script, when the case ran clean, then end its group
        whatever happened: a loop session_watch_stop missed would outlive
        the script and end the stand-ins of the cases after it."""
        out = None
        try:
            if clean:
                out = proc.communicate(timeout=30)[0]
                # session_watch_stop ended the watcher with the script: its
                # group empties (a loop's last `sleep` may take a moment).
                # Checked before the kill below, which would hide a stop that
                # missed it.
                deadline = time.time() + 2
                while True:
                    try:
                        os.killpg(proc.pid, 0)
                    except ProcessLookupError:
                        break
                    if time.time() > deadline:
                        failures.append(("watcher-stopped-with-its-script", True, False))
                        break
                    time.sleep(0.05)
        except subprocess.TimeoutExpired:
            pass
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if proc.returncode is None:
                proc.communicate()
        return out

    def gone(proc):
        """Whether a stand-in has been ended (poll reaps it)."""
        return proc.poll() is not None

    home = os.path.join(tmp, "home")
    tdir = os.path.join(home, ".claude", "projects", re.sub(r"[^a-zA-Z0-9]", "-", wt))
    os.makedirs(tdir)
    transcript = os.path.join(tdir, session + ".jsonl")

    def stamp(offset=1.0):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() + offset)) + ".000Z"

    def say(*entries):
        with open(transcript, "a") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")

    def turn_end(text="Done.\n\nNothing open."):
        return {"type": "assistant", "timestamp": stamp(),
                "message": {"stop_reason": "end_turn",
                            "content": [{"type": "text", "text": text}]}}

    def typed(text):
        return {"type": "user", "timestamp": stamp(), "origin": {"kind": "human"},
                "message": {"content": text}}

    def command(name):
        return {"type": "system", "subtype": "local_command", "timestamp": stamp(),
                "content": "<command-name>%s</command-name>" % name}

    feature = os.path.join(wt, ".sclaude/local/feature")
    done_file = os.path.join(feature, "session-done")

    def watched(marker, after, until=None, args=None, before=None):
        """Start the watcher, write the marker, add `after()` to the transcript,
        and wait for `until` — a session ended, a marker removed — up to 15s.

        Each step waits for the one before rather than for a fixed time: the
        marker is written here once the watcher has started (it removes old
        ones as it starts), and the transcript is built and written after it
        (an entry older than the marker, or than the watcher's start, is not
        read). Fixed windows were too short under the load of the whole suite,
        and the checks failed at random. Without `until`, a short window: the
        case has no signal to wait for.

        marker: a path, or None; args: session_watch_start's, the feature's
        by default; before: run once the watcher has started and before the
        marker is written — for a state the watcher must find with the marker
        (it clears such states as it starts, so earlier is too early)."""
        open(transcript, "w").close()
        started, stop = os.path.join(tmp, "watching"), os.path.join(tmp, "stop-watching")
        for f in (started, stop):
            if os.path.exists(f):
                os.remove(f)
        script = WATCH + """
export HOME="%s"
SESSION_POLL=0.2 SESSION_GRACE=0
session_watch_start %s
: > "%s"
for _ in $(seq 300); do [[ -e "%s" ]] && break; sleep 0.1; done
session_watch_stop
""" % (home, args or '"%s" "%s"' % (wt, session), started, stop)
        proc = run_watcher(script)
        clean = False
        try:
            deadline = time.time() + 15
            while not os.path.exists(started):
                if time.time() > deadline:
                    # A failure like any other, so the report still comes out.
                    failures.append(("watcher-started", True, False))
                    return
                time.sleep(0.05)
            if before:
                before()
            if marker:
                with open(marker, "w") as fh:
                    fh.write("x\n")
            say(*after())
            if until:
                deadline = time.time() + 15
                while not until() and time.time() < deadline:
                    time.sleep(0.1)
            else:
                time.sleep(1.5)
            clean = True
        finally:
            open(stop, "w").close()
            end_watcher(proc, clean)

    # --- a marker and an ended turn end that session's process, and only it ---
    for marker in ("session-done",):
        target = fake("--session-id %s --model opus" % session)
        resumed_other = fake("--resume 99999999-0000-0000-0000-000000000000")
        mentions = fake("--name x-%s" % session)  # the id, but not as a session flag
        watched(os.path.join(feature, marker), lambda: [turn_end()], until=lambda: gone(target))
        check("%s-ends-the-session" % marker, gone(target), True)
        # The others were signalled, if at all, by the same pkill: a moment
        # for them to go before they are taken for left alone.
        time.sleep(0.5)
        check("%s-other-session-left-alone" % marker, resumed_other.poll(), None)
        check("%s-id-without-flag-left-alone" % marker, mentions.poll(), None)
        for p in (target, resumed_other, mentions):
            p.kill()

    # --- the person's word from sclaude's tab (session_keys in pane.sh) -------
    # The word is a file named by the session in the temporary directory,
    # which this run's fresh uuid keeps apart from any other.
    ctl = os.path.join(tempfile.gettempdir(), "sclaude-ctl-" + session)
    watched_mark = os.path.join(tempfile.gettempdir(), "sclaude-watch-" + session)

    def word(text):
        def write():
            # Once the watcher has started: it takes an old word away.
            with open(ctl, "w") as fh:
                fh.write(text + "\n")
            return []
        return write

    # [n]: no marker and a turn still running, closed at once, marked done.
    target = fake("--resume %s" % session)
    watched(None, word("next"), until=lambda: gone(target))
    check("n-closes-it", gone(target), True)
    check("n-writes-the-marker", os.path.exists(done_file), True)
    check("watched-mark-removed-on-stop", os.path.exists(watched_mark), False)
    target.kill()
    for f in (done_file, ctl):
        if os.path.exists(f):
            os.remove(f)

    # [N] is written and closed as [n]; the retrospective is closed with no
    # marker, as its /exit would.
    for said, kind, marked in (("next-later", "", True), ("next", "retro", False)):
        target = fake("--resume %s" % session)
        args = '"%s" "%s"' % (wt, session) if not kind else \
            '"" "%s" "%s" "%s" retro "nothing"' % (session, done_file, wt)
        watched(None, word(said), until=lambda: gone(target), args=args)
        check("%s-%s-closes-it" % (said, kind or "step"), gone(target), True)
        check("%s-%s-marker" % (said, kind or "step"), os.path.exists(done_file), marked)
        target.kill()
        for f in (done_file, ctl):
            if os.path.exists(f):
                os.remove(f)

    # session_watch_stop: [R] stops sclaude after any session but a step's;
    # [N] leaves this sclaude's stop mark for the stop before the next step.
    def stopped(said, kind):
        script = WATCH + """
export HOME="%s"
say_here() { echo "$*"; }
info() { echo "$*"; }
SESSION_POLL=30
session_watch_start "%s" "%s" "" "" %s
echo %s > "$(session_ctl_file "%s")"
session_watch_stop
echo "went-on stop=[$([[ -e "$(stop_file)" ]] && echo 1)]"
rm -f "$(stop_file)"
""" % (home, wt, session, kind, said, session)
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                             timeout=60).stdout
        if os.path.exists(ctl):
            os.remove(ctl)
        return out

    out = stopped("later", '""')
    check("R-stops-a-fix-session", ("went-on" in out, "Closed at your word ([R])" in out), (False, True))
    check("R-leaves-a-step-to-session-ended", "went-on stop=[]" in stopped("later", "code"), True)
    check("N-exported", "went-on stop=[1]" in stopped("next-later", '""'), True)

    # [k]: a marker and an ended turn, and the session stays. A state of its
    # own, beside the word.
    keep = os.path.join(tempfile.gettempdir(), "sclaude-keep-" + session)

    def kept():
        open(keep, "w").close()
        return []

    target = fake("--resume %s" % session)
    # Kept before the marker: written after it, a watcher polling fast under
    # load took the marker alone for the end and closed the session.
    watched(done_file, lambda: [turn_end()], before=kept)
    check("k-keeps-it-open", target.poll(), None)
    check("k-keeps-the-marker", os.path.exists(done_file), True)
    check("k-off-with-the-watcher", os.path.exists(keep), False)
    target.kill()
    for f in (done_file, ctl, keep):
        if os.path.exists(f):
            os.remove(f)

    # [r] on a session whose work is done and that [k] keeps: the watcher
    # ends this process and leaves the word for claude_launch, takes the
    # marker off as a resume does, the reopened conversation is not closed on
    # the old "ended", and [k] stands. And without [k]: the same — nothing
    # closes it, the grace notwithstanding.
    # Stamped now, not a second ahead as stamp() does: the reopening below
    # comes two seconds later, and the approval has to be before it.
    def plan_approved():
        return [{"type": "assistant", "timestamp": stamp(0),
                 "message": {"stop_reason": "tool_use",
                             "content": [{"type": "tool_use", "name": "ExitPlanMode", "id": "p1", "input": {}}]}},
                {"type": "user", "timestamp": stamp(0),
                 "message": {"content": [{"type": "tool_result", "tool_use_id": "p1",
                                          "content": "User has approved your plan."}]}},
                dict(turn_end("The plan is approved."), timestamp=stamp(0))]

    # Held by [k] until the press; [k] taken off with it or left on.
    for name, marker, kind_args, before, keep_on in (
            ("marker-kept", done_file, None, lambda: [turn_end()], True),
            ("marker", done_file, None, lambda: [turn_end()], False),
            ("plan", None, '"%s" "%s" "" "" plan' % (wt, session), plan_approved, False)):
        target = fake("--resume %s" % session)
        reopened = []

        def restart_after_ended():
            for e in before():
                say(e)
            time.sleep(2.0)          # several polls: the watcher holds "ended"
            # The word first: a poll between the two would find neither, and
            # close it on the old end.
            with open(ctl, "w") as fh:
                fh.write("restart\n")
            if not keep_on:
                os.remove(keep)
            deadline = time.time() + 15
            while not gone(target) and time.time() < deadline:
                time.sleep(0.1)
            reopened.append(fake("--resume %s" % session))
            time.sleep(1.5)          # several polls more, past a grace of 0
            return []

        # Kept before the marker, for the same reason as [k] above.
        watched(marker, restart_after_ended, args=kind_args, before=kept)
        check("r-%s-ends-the-old-process" % name, gone(target), True)
        check("r-%s-reopened-not-closed" % name,
              bool(reopened) and reopened[0].poll() is None, True)
        check("r-%s-takes-the-marker-off" % name, os.path.exists(done_file), False)
        with open(ctl) as fh:
            check("r-%s-word-for-claude-launch" % name, fh.read().strip(), "restarting")
        for p in [target] + reopened:
            p.kill()
        for f in (done_file, ctl, keep):
            if os.path.exists(f):
                os.remove(f)

    # --- the turn that wrote the marker is still running: nothing yet ---------
    target = fake("--resume %s" % session)
    watched(done_file, lambda: [{"type": "assistant", "timestamp": stamp(),
                                 "message": {"stop_reason": "tool_use", "content": []}}])
    check("running-turn-not-closed", target.poll(), None)
    target.kill()

    # --- a person typed after the marker: called off, marker gone -------------
    target = fake("--resume %s" % session)
    # The watcher removes the marker once it reads a person in the transcript:
    # waited for, so the checks below are of a watcher that has read it.
    marker_gone = lambda: not os.path.exists(done_file)
    watched(done_file, lambda: [turn_end(), typed("wait, one more thing")], until=marker_gone)
    check("typed-calls-it-off", target.poll(), None)
    check("typed-removes-the-marker", marker_gone(), True)
    target.kill()

    target = fake("--resume %s" % session)
    watched(done_file, lambda: [turn_end(), command("/cost")], until=marker_gone)
    check("command-calls-it-off", target.poll(), None)
    target.kill()

    # --- /exit is what the watcher does anyway: it does not call it off -------
    target = fake("--resume %s" % session)
    watched(done_file, lambda: [turn_end(), command("/exit")], until=lambda: gone(target))
    check("exit-does-not-call-it-off", gone(target), True)
    target.kill()

    # --- nor /isleep: the person is going away, queued while the turn ended ---
    target = fake("--resume %s" % session)
    watched(done_file, lambda: [turn_end(), typed("<command-message>isleep</command-message>\n"
                                                  "<command-name>/isleep</command-name>")])
    # Its turn is under way: not closed under it.
    check("isleep-turn-not-closed", target.poll(), None)
    check("isleep-keeps-the-marker", os.path.exists(done_file), True)
    target.kill()
    target = fake("--resume %s" % session)
    watched(done_file, lambda: [turn_end(), typed("<command-name>/isleep</command-name>"),
                                turn_end("Night mode on.")],
            until=lambda: gone(target))
    check("isleep-closes-at-its-turn-end", gone(target), True)
    target.kill()

    # --- /isleep off, report or with a task: the person is at it ---------------
    for args in ("off", "report", "fix the login too"):
        target = fake("--resume %s" % session)
        watched(done_file, lambda: [turn_end(), typed("<command-name>/isleep</command-name>\n"
                                                      "<command-args>%s</command-args>" % args)],
                until=marker_gone)
        check("isleep-%s-calls-it-off" % args.split()[0], (target.poll(), marker_gone()), (None, True))
        target.kill()

    # --- what is printed after the close: the report, not the night's reply ----
    # The report is the turn that ended after the marker was written.
    def at(entry, offset):
        entry = dict(entry)
        entry["timestamp"] = stamp(offset)
        return entry

    def lastof(since, *entries):
        open(transcript, "w").close()
        say(*entries)
        # Whole seconds, as session_closed reads the marker's time.
        argv = [sys.executable, END, "last", transcript] + ([str(int(time.time() + since))] if since is not None else [])
        return subprocess.run(argv, capture_output=True, text=True).stdout.strip()

    night = typed("<command-name>/isleep</command-name>\n<command-args>here 8h</command-args>")
    # Seconds away from the marker: a busy machine, or a wall clock that steps,
    # puts a moment between the stamps and the marker read below.
    report_then_night = (at(turn_end("Earlier."), -30), at(typed("go on"), -25),
                         at(turn_end("The report."), -15),
                         at(night, -14), at(turn_end("Night mode on."), -10))
    check("isleep-last-is-the-report", lastof(-20, *report_then_night), "The report.")
    check("last-without-since-is-the-last", lastof(None, *report_then_night), "Night mode on.")
    # The night's turn worked on and wrote the marker again: its report.
    check("isleep-marker-again-last-is-its-report", lastof(-12, *report_then_night), "Night mode on.")
    # Nothing ended after the marker ([n] from the tab): the last message.
    check("no-turn-after-marker-last-is-the-last", lastof(-5, *report_then_night), "Night mode on.")
    # A turn a background check's notification started after the report is
    # the report when it ends last; a /isleep after it still is not.
    notice = {"type": "user", "message": {"content": "<task-notification/>"}}
    check("notice-turn-last-is-it",
          lastof(-20, at(turn_end("Checks running."), -19), at(notice, -15),
                 at(turn_end("All green."), -12)), "All green.")
    check("notice-turn-then-isleep-last-is-it",
          lastof(-20, at(turn_end("Checks running."), -19), at(notice, -15),
                 at(turn_end("All green."), -12), at(night, -10), at(turn_end("Night mode on."), -5)),
          "All green.")

    # --- no marker: the watcher is stopped and kills nothing ------------------
    target = fake("--resume %s" % session)
    script = WATCH + """
export HOME="%s"
SESSION_POLL=0.2 SESSION_GRACE=0
session_watch_start "%s" "%s"
sleep 0.6
session_watch_stop
echo "watcher=[$SESSION_WATCHER]"
""" % (home, wt, session)
    proc = run_watcher(script, stdout=subprocess.PIPE)
    out = end_watcher(proc, True) or ""
    check("no-marker-no-kill", target.poll(), None)
    check("watcher-cleared", "watcher=[]" in out, True)
    # Writing the marker after the watcher is stopped changes nothing.
    with open(os.path.join(wt, ".sclaude/local/feature", "session-done"), "w") as fh:
        fh.write("late\n")
    say(turn_end())
    time.sleep(0.5)
    check("stopped-watcher-stays-stopped", target.poll(), None)
    target.kill()
    os.remove(os.path.join(wt, ".sclaude/local/feature", "session-done"))

    # --- step 1: the plan's approval is its marker ----------------------------
    for approval, closes in (("User has approved your plan.", True),
                             ("User rejected the plan.", False)):
        target = fake("--session-id %s" % session)
        watched(None, lambda: [{"type": "assistant", "timestamp": stamp(),
                        "message": {"stop_reason": "tool_use",
                                    "content": [{"type": "tool_use", "name": "ExitPlanMode", "id": "p1", "input": {}}]}},
                       {"type": "user", "timestamp": stamp(),
                        "message": {"content": [{"type": "tool_result", "tool_use_id": "p1", "content": approval}]}},
                       turn_end("The plan is approved.")],
                until=(lambda: gone(target)) if closes else None,
                args='"%s" "%s" "" "" plan' % (wt, session))
        check("plan-%s" % ("approved-closes" if closes else "rejected-stays"),
              gone(target), closes)
        check("plan-%s-marks-it" % ("approved" if closes else "rejected"),
              os.path.exists(done_file), closes)
        target.kill()
        if os.path.exists(done_file):
            os.remove(done_file)
    # The grace's end is noted for deciding later what it is for (wait_note).
    waits = os.environ["SCLAUDE_WAITS_LOG"]
    noted = open(waits).read() if os.path.exists(waits) else ""
    check("grace-close-noted", '"wait":"session-grace","ended":"closed"' in noted, True)

    # --- an approval from before this launch does not count -------------------
    target = fake("--resume %s" % session)
    watched(None, lambda: [
        {"type": "assistant", "timestamp": stamp(-60),
         "message": {"stop_reason": "tool_use",
                     "content": [{"type": "tool_use", "name": "ExitPlanMode", "id": "p1", "input": {}}]}},
        {"type": "user", "timestamp": stamp(-59),
         "message": {"content": [{"type": "tool_result", "tool_use_id": "p1", "content": "User has approved your plan."}]}},
        dict(turn_end("Approved earlier."), timestamp=stamp(-58))],
        args='"%s" "%s" "" "" plan' % (wt, session))
    check("stale-approval-ignored", target.poll(), None)
    target.kill()

    # --- the conversation went on under a new id ------------------------------
    #
    # Claude Code may carry a running conversation on in a new transcript,
    # ending the old one on a `continued-in` entry; the process keeps the id
    # it was launched with. A review session did, wrote its marker and its
    # report into the new transcript, and the watcher, reading the old one,
    # left it open.
    nxt = str(uuid.uuid4())
    moved = os.path.join(tdir, nxt + ".jsonl")

    def carried_on(*entries):
        """The old transcript ends on its continuation; `entries` go into the
        new one."""
        with open(moved, "w") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")
        return [{"type": "continued-in", "sessionId": session, "continuedInSessionId": nxt}]

    target = fake("--session-id %s --model opus" % session)
    watched(done_file, lambda: carried_on(turn_end()), until=lambda: gone(target))
    check("continued-session-closed", gone(target), True)
    target.kill()

    # Opened again by claude_launch on the id it went on under, while sclaude
    # watches by the one it launched with.
    target = fake("--resume %s" % nxt)
    watched(done_file, lambda: carried_on(turn_end()), until=lambda: gone(target))
    check("continued-session-resumed-by-new-id-closed", gone(target), True)
    target.kill()

    target = fake("--resume %s" % nxt)
    watched(done_file, lambda: carried_on(turn_end(), typed("one more thing")),
            until=lambda: not os.path.exists(done_file))
    check("continued-session-typed-calls-it-off", target.poll(), None)
    target.kill()
    os.remove(moved)

    # chain: the transcripts in order, the live one last; a missing one or a
    # loop ends it.
    def chained(path):
        return subprocess.run([sys.executable, END, "chain", path], capture_output=True,
                              text=True).stdout.split()
    a, b, c = (os.path.join(tdir, "chain-%s.jsonl" % n) for n in "abc")
    for path, to in ((a, "chain-b"), (b, "chain-a")):
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "continued-in", "continuedInSessionId": to}) + "\n")
    check("chain-loop-stops", chained(a), [a, b])
    with open(b, "w") as fh:
        fh.write(json.dumps({"type": "continued-in", "continuedInSessionId": "chain-c"}) + "\n")
    check("chain-missing-stops", chained(a), [a, b])
    open(c, "w").close()
    check("chain-follows", chained(a), [a, b, c])
    with open(c, "w") as fh:
        fh.write(json.dumps({"type": "continued-in", "continuedInSessionId": "../x"}) + "\n")
    check("chain-odd-id-ignored", chained(a), [a, b, c])
    script = 'source "%s/core/state.sh"; HOME="%s"; session_latest "%s" chain-a; session_transcript "%s" none' % (
        LIB, home, wt, wt)
    check("session-latest", subprocess.run(["bash", "-c", script], capture_output=True,
                                           text=True).stdout.split(),
          ["chain-c", os.path.join(tdir, "none.jsonl")])
    # session_holder: the conversation is open under the id it went on under,
    # which is the one `claude agents` reports.
    fake_bin = os.path.join(tmp, "fake-bin")
    os.makedirs(fake_bin, exist_ok=True)
    with open(os.path.join(fake_bin, "claude"), "w") as fh:
        fh.write('#!/bin/sh\necho \'[{"sessionId": "chain-c", "pid": 42}]\'\n')
    os.chmod(os.path.join(fake_bin, "claude"), 0o755)
    holder = 'source "%s/core/state.sh"\nLIB="%s"\n%s\nHOME="%s"; PATH="%s:$PATH"\n' % (
        LIB, LIB, functions(["session_holder"]), home, fake_bin)
    for sid, want in (("chain-a", "pid 42"), ("chain-c", "pid 42"), ("other", "")):
        check("holder-%s" % sid, subprocess.run(
            ["bash", "-c", holder + 'session_holder %s "%s"' % (sid, wt)],
            capture_output=True, text=True).stdout.strip(), want)
    for path in (a, b, c):
        os.remove(path)

    # --- unpushed: commits on no remote, and only for an open pull request ----
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git = lambda *a: subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True)
    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "a")
    git("update-ref", "refs/remotes/origin/b", "HEAD")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "b")
    spec = importlib.util.spec_from_file_location("pr_context_u", os.path.join(LIB, "review", "pr_context.py"))
    pcu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pcu)
    check("unpushed-counted", pcu.unpushed(repo, {"state": "OPEN"}), 1)
    check("unpushed-closed-pr-not-asked", pcu.unpushed(repo, {"state": "MERGED"}), 0)
    git("update-ref", "refs/remotes/origin/b", "HEAD")
    check("unpushed-none", pcu.unpushed(repo, {"state": "OPEN"}), 0)

    # --- the epilogue: no worktree, a marker and a cwd of its own -------------
    target = fake("--session-id %s" % session)
    own = os.path.join(tmp, "epilogue.done")
    watched(own, lambda: [turn_end()], until=lambda: gone(target),
            args='"" "%s" "%s" "%s"' % (session, own, wt))
    check("epilogue-marker-ends-the-session", gone(target), True)
    target.kill()
    os.remove(own)
    GH = "".join(open(os.path.join(LIB, _m)).read()
        for _m in ("github/github.sh", "github/issue_sync.sh", "github/board.sh", "github/outcome.sh"))
    # In the feature's tree while there is one, as every step (the map reads
    # its transcript there); the main checkout once the tree is gone.
    check("epilogue-watched", 'session_watch_start "" "$session" "$done_file" "$cwd"' in GH, True)
    check("epilogue-reports", 'session_closed "$done_file" "$cwd" "$session"' in GH, True)
    check("epilogue-in-the-tree", '[[ -n "$wt" && -d "$wt" ]] && cwd="$wt"' in GH, True)

    # --- the last message is the text after the last thing handed in ----------
    open(transcript, "w").close()
    say(typed("go"),
        {"type": "assistant", "timestamp": stamp(),
         "message": {"content": [{"type": "text", "text": "Pushing now."},
                                 {"type": "tool_use", "name": "Bash"}]}},
        {"type": "user", "timestamp": stamp(), "message": {"content": [{"type": "tool_result"}]}},
        {"type": "assistant", "timestamp": stamp(), "isSidechain": True,
         "message": {"content": [{"type": "text", "text": "a subagent"}]}},
        turn_end("Done: all closed.\n\nOpen: nothing."))
    last = subprocess.run([sys.executable, END, "last", transcript],
                          capture_output=True, text=True).stdout
    check("last-message", last, "Done: all closed.\n\nOpen: nothing.\n")

    # --- the advice to type /exit is cut, the rest of the report kept ---------
    open(transcript, "w").close()
    say(turn_end("Done.\n\n- all closed;\n- close Claude with `/exit`;\n- sclaude goes on.\n\n"
                 "Ready. Now type /exit. Then the preview."))
    last = subprocess.run([sys.executable, END, "last", transcript],
                          capture_output=True, text=True).stdout
    check("exit-advice-cut", last,
          "Done.\n\n- all closed;\n- sclaude goes on.\n\nReady. Then the preview.\n")
    # The close is said before the message, whose exit advice is cut:
    # nothing after it tells the person what sclaude already did.
    check("nothing-said-after-the-report",
          "No /exit needed" in RUN[RUN.index("session_report() {"):], False)
    report = RUN[RUN.index("session_report() {"):]
    report = report[:report.index("\n}\n")]
    check("report-stays-in-the-terminal", "say " in report, False)
    # The topic reads which session ended, and how: "finished" when sclaude
    # closed it on its report, "ended" when a person left it — the work may
    # not be done. The terminal gets the same line, said to be sclaude's close.
    closer = ('source "%s/core/steps.sh"\nfor _m in ship/regression ship/regression_gate ship/regression_fix; do source "%s/$_m.sh"; done\n'
              'ask_feed() { printf "FEED %%s\\n" "$(phase_plain "$2")"; }\nask_note() { :; }\n'
              'session_report() { echo "REPORT${3:+ since $3}"; }\nsay_here() { echo "$*"; }\nBOLD=; OFF=\n' % (LIB, LIB)
              + functions(["session_closed"]))

    def closed(marked, *args):
        marker = os.path.join(tmp, "closed.done")
        with open(marker, "w") as fh:
            fh.write("done" if marked else "")
        # The marker's time goes to the report: the turn that ended after it.
        os.utime(marker, (1700000000, 1700000000))
        p = subprocess.run(["bash", "-c", closer + '\nsession_closed "$@"; echo "rc=$?"',
                            "_", marker, wt, session] + list(args),
                           capture_output=True, text=True, timeout=30)
        return [l for l in p.stdout.splitlines() if l.strip()]

    # A step's session, not the step: the step goes on after it.
    check("closed-by-sclaude", closed(True, "", "", "step", "code", "2"),
          ["FEED 💻 Step 2/7 development: session 2 finished",
           "💻 Step 2/7 development: session 2 finished — sclaude closed it.", "REPORT since 1700000000", "rc=0"])
    check("left-by-a-person", closed(False, "", "", "step", "code", "1"),
          ["FEED 💻 Step 2/7 development: session 1 ended", "rc=1"])
    # A fix session's tally goes with it however it ended; the note only
    # when sclaude closed it.
    check("tally-when-left", closed(False, "nothing to act on", "2 commits · findings: 0 new",
                                    "step", "review", "1"),
          ["FEED 🛠 Step 4/7 review: fix session 1 ended · 2 commits · findings: 0 new", "rc=1"])
    check("tally-when-closed", closed(True, "", "2 commits", "step", "review", "1")[0],
          "FEED 🛠 Step 4/7 review: fix session 1 finished · 2 commits")
    check("closed-with-its-note", closed(True, "nothing to act on", "", "retro")[:2],
          ["FEED 🔁 Step 7/7 finished: retrospective · nothing to act on",
           "🔁 Step 7/7 finished: retrospective · nothing to act on — sclaude closed it."])
    # Every kind of session tells the topic it started, by the same line.
    for path, kind in (("cycle/run.sh", "started step"), ("cycle/run.sh", "resumed step"),
                       ("cycle/run.sh", "done step"), ("improve/friction.sh", "started friction"),
                       ("ship/regression_fix.sh", "started fix"), ("github/outcome.sh", "started epilogue"),
                       ("improve/retro.sh", "started retro"), ("improve/deferred.sh", "started deferred")):
        with open(os.path.join(LIB, path)) as fh:
            src = fh.read()
        # The friction review's and the epilogue's verb is chosen: a return
        # to it says "resumed".
        check("start-told " + kind, 'ask_feed say "$(phase_line %s' % kind in src
              or kind == "started friction" and 'echo resumed || echo started)" friction' in src
              or kind == "started retro" and 'echo resumed || echo started)" retro' in src
              or kind == "started epilogue" and 'ask_feed say "$(phase_line "$verb" epilogue)' in src
              and "&& verb=resumed" in src, True)
    # And every close goes through session_closed, with no headline of its own.
    for path in ("cycle/run.sh", "improve/friction.sh", "cycle/session_watch.sh", "review/review_round.sh", "review/review_gate.sh",
                 "ship/regression.sh", "ship/regression_gate.sh", "ship/regression_fix.sh", "github/github.sh", "github/issue_sync.sh", "github/board.sh", "github/outcome.sh", "improve/retro.sh", "improve/deferred.sh"):
        with open(os.path.join(LIB, path)) as fh:
            calls = re.findall(r'session_closed "[^\n]*(?:\\\n[^\n]*)?', fh.read())
        check("closes-by-phase " + path,
              [c for c in calls if "sclaude closed it" in c or "done —" in c], [])

    # --- the ended session is recorded with its reason ------------------------
    state = os.path.join(wt, ".sclaude/local/feature", "state.json")
    with open(state, "w") as fh:
        json.dump({"steps": {"review": {}}}, fh)
    body = 'source "%s/core/state.sh"\n' % LIB
    body += 'session_runs "%s" steps.review open S1\n' % state
    body += 'session_runs "%s" steps.review end S1 "fixes confirmed"\n' % state
    body += 'session_runs "%s" steps.review open S2\n' % state
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("two-rows", [r["session"] for r in runs], ["S1", "S2"])
    check("reason-recorded", runs[0].get("outcome"), "fixes confirmed")
    check("second-row-open", runs[1].get("finished"), None)
    # Through step_run, as run_step records it: it used to drop the reason.
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_run "%s" review open S3\n' % wt
    body += 'step_run "%s" review end S3 "fixes confirmed"\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("step-run-passes-the-reason", runs[-1].get("outcome"), "fixes confirmed")
    gh_src = "".join(open(os.path.join(LIB, _m)).read()
        for _m in ("github/github.sh", "github/issue_sync.sh", "github/board.sh", "github/outcome.sh"))
    check("issue-shows-the-reason",
          'run_status = run.get("outcome") or ("done" if run.get("done") else "interrupted")' in gh_src,
          True)
    # A session that closed on its marker is not "interrupted" in the issue.
    check("marker-close-records-finished",
          'step_run "$wt" "$step" end "$session" "${SESSION_AUTO_CLOSED:+finished}"' in RUN,
          True)
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_run "%s" review open S4\n' % wt
    body += 'step_run "%s" review end S4 ""\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("exit-without-marker-has-no-reason", runs[-1].get("outcome"), None)
    # Closed on its marker, resumed, then left by the person: interrupted again.
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_run "%s" review open S5\n' % wt
    body += 'step_run "%s" review end S5 finished\n' % wt
    body += 'step_run "%s" review open S5\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("resumed-is-going-again", runs[-1].get("outcome"), None)
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_run "%s" review end S5 ""\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("resumed-then-left-loses-finished", runs[-1].get("outcome"), None)
    # Closed, rewound, resumed: the run is going again. Not without a rewind.
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_run "%s" review open S6\n' % wt
    body += 'step_run "%s" review end S6 finished\n' % wt
    body += 'step_run "%s" review close\n' % wt
    body += 'state_set "%s" steps.review.done true\n' % state
    body += 'step_run "%s" review open S6\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("resumed-unrewound-stays-done", runs[-1].get("done"), True)
    body = 'source "%s/core/state.sh"\nsource "%s/core/steps.sh"\n' % (LIB, LIB)
    body += 'step_rewind_to "%s" review review\n' % wt
    body += 'step_run "%s" review open S6\n' % wt
    subprocess.run(["bash", "-c", body], timeout=30)
    with open(state) as fh:
        runs = json.load(fh)["steps"]["review"]["runs"]
    check("resumed-after-rewind-is-going", runs[-1].get("done"), None)
    sys.path.insert(0, LIB)
    import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
    import issue_context
    lines = "\n".join(issue_context.request_lines(5, []))
    check("new-request-names-its-marker", issue_context.REQUEST in lines, True)

    # --- a review session ends on its done marker; the gate takes the round ----
    check("review-session-goes-to-the-review",
          'cycle_edge "$wt" review review_run "$SESSION_BY" "$SESSION_HOW"' in RUN, True)
    check("gate-keeps-a-light-session",
          'run_step "$wt" "$slug" review "$(review_carry_on "$tokens" "$fresh")" kept' in RUN, True)
    check("no-round-marker-left", "round_marker" in RUN or "review-round" in RUN, False)
    check("fresh-review-is-round-one", '&& run_rounds "$wt" "$session" 1' in RUN, True)
    # A round carried on in the same session resumes it through run_step, and
    # the issue row must show the comments that round added.
    resume = RUN[RUN.index('claude_launch --resume "$session"') - 1000:RUN.index('claude_launch --resume "$session"')]
    check("resume-writes-the-issue",
          resume.index('run_comments "$wt" "$session" "$pr"') < resume.index('issue_sync "$wt"'), True)
    check("every-step-launch-watched",
          RUN.count('    session_watch_start "$wt" "$session" "" "" "$step"\n'), 2)
    check("both-launches-unwatched", RUN.count("    session_watch_stop\n"), 2)

    # --- a failed closing check goes back to the same session, twice at most --
    ret = RUN[RUN.index("auto_return() {"):]
    ret = ret[:ret.index("\n}\n")]
    check("auto-return-only-after-auto-close", '[[ -n "${SESSION_AUTO_CLOSED:-}" ]] || return 1' in ret, True)
    check("auto-return-limited", '[[ "$used" -ge "$AUTO_RETURNS" ]]' in ret and "AUTO_RETURNS=2" in RUN, True)
    check("auto-return-resumes", 'run_step "$wt" "$slug" "$step" "$why"' in ret, True)
    check("auto-return-unspent-when-nothing-opened",
          'if [[ -z "$RUN_STEP_LAUNCHED" ]]; then\n    state_set "$state" "steps.$step.auto_returns" "$used"' in ret, True)
    check("no-global-opening", "SESSION_OPENING" in RUN, False)
    after = RUN[RUN.index("after_step() {"):]
    after = after[:after.index("\n}\n")]
    # plan unread, pr missing, pr unpushed, and review's refused push of a fix.
    check("plan-returns", after.count('auto_return "$wt" "$slug" "$step"'), 4)
    check("pr-checks-the-push", 'pr_context.py" --unpushed "$wt" "$number"' in after, True)
    check("code-no-goes-back",
          'run_step "$wt" "$slug" "$step" "**$wrong_lead** $wrong"' in after
          and 'wrong_lead="The person checked the work and it does not work yet:"' in after, True)
    check("code-enter-leaves-for-later",
          'if [[ -z "$wrong" ]]; then\n          info "The step stays current.' in after, True)
    check("returns-reset-on-close", 'state_set "$state" "steps.$step.auto_returns" null' in after, True)
    check("resume-hears-the-opening", '[[ -n "$told" ]] && opening=' in RUN, True)
    check("fresh-hears-the-opening", '[[ -n "$told" ]] && prompt=' in RUN, True)
    # A resumed review counts what its interrupted run committed: the base is
    # kept with the review, not taken from HEAD again.
    check("friction-base-kept", '[[ -n "$session" ]] && project_before="$(state_get "$state" '
          '"friction.$key.project_base"' in RUN, True)
    check("friction-base-must-be-an-ancestor",
          'merge-base --is-ancestor "$project_before" HEAD' in RUN, True)
    check("friction-watched", RUN.count('session_watch_start "" "$session" "$done_file" "$where"'), 2)

    # --- the prompt names the marker the orchestrator watches -----------------
    with open(os.path.join(ROOT, "sclaude", "prompts", "review.md")) as fh:
        prompt = fh.read()
    check("prompt-names-the-marker", "echo done > .sclaude/local/feature/session-done" in prompt, True)
    check("prompt-uses-subagents", "Fix through subagents where it pays" in prompt, True)
    # A resumed round is told the same as the prompt: "through subagents" alone
    # there sent every small fix to one.
    check("carry-on-says-the-same", "through subagents where it pays" in re.search(
        r"^review_carry_on\(\) \{.*?^\}", open(os.path.join(
            ROOT, "sclaude", "lib", "review", "review_round.sh")).read(), re.S | re.M).group(0), True)
    # A round in a few dozen lines already read is fixed by the session itself:
    # the context limit bounds the conversation anyway.
    check("prompt-small-round-fixes-itself",
          "a few dozen lines in all" in prompt
          and "once yours is past its limit" in prompt
          and "not a deviation to report" in prompt
          and "ends with this round" not in prompt, True)
    # The session waits for the checks, never for the review: the gate does.
    check("prompt-does-not-wait-for-the-review",
          "not the review, which sclaude waits for" in prompt and "sclaude's to wait for, not yours" in prompt, True)
    check("checks-take-up-nothing", "run_took_up" in RUN, False)

    # --- the context a session holds: its own requests, not a subagent's ------
    def used(tokens, cached=0, side=False):
        e = {"type": "assistant", "timestamp": stamp(),
             "message": {"stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": tokens, "cache_read_input_tokens": cached,
                                   "cache_creation_input_tokens": 0, "output_tokens": 50}}}
        if side:
            e["isSidechain"] = True
        return e

    open(transcript, "w").close()
    say(used(10, 50000), used(5, 70000), used(900000, side=True), used(0))
    held = subprocess.run([sys.executable, END, "context", transcript],
                          capture_output=True, text=True).stdout
    check("context-now-and-start", held, "70005 50010\n")
    open(transcript, "w").close()
    check("context-none-when-empty",
          subprocess.run([sys.executable, END, "context", transcript],
                         capture_output=True, text=True).stdout, "")

    # --- a plan put up beside another call -----------------------------------
    # Approved, the person typed, and the plan went up again in the same turn
    # as an edit, whose result is written first; the approval comes later. The
    # answer is the one to the plan's own call: taken by order, the edit's
    # result stood for it, and the second approval never closed the session.
    def tool(*calls):
        return {"type": "assistant", "timestamp": stamp(0),
                "message": {"stop_reason": "tool_use", "content": [
                    {"type": "tool_use", "name": name, "id": cid, "input": {}}
                    for name, cid in calls]}}

    def result(cid, text):
        return {"type": "user", "timestamp": stamp(0),
                "message": {"content": [{"type": "tool_result", "tool_use_id": cid,
                                         "content": text}]}}

    open(transcript, "w").close()
    say(tool(("ExitPlanMode", "p1")), result("p1", "User has approved your plan."),
        {"type": "user", "timestamp": stamp(0), "origin": {"kind": "human"},
         "message": {"content": "one more thing"}},
        tool(("Edit", "e1"), ("ExitPlanMode", "p2")), result("e1", "The file has been updated."),
        result("p2", "User has approved your plan."),
        dict(turn_end("The plan is approved."), timestamp=stamp(0)))
    check("plan-beside-a-call-closes",
          subprocess.run([sys.executable, END, "watch-plan", transcript, str(int(time.time()) - 60)],
                         capture_output=True, text=True).stdout, "ended\n")

    # --- the status line leaves the share where sclaude reads it --------------
    sid = "statusline-test-%d" % os.getpid()
    shared = "/tmp/claude-statusline-context-%s" % sid
    subprocess.run([sys.executable, os.path.join(ROOT, "statusline.py")],
                   input=json.dumps({"session_id": sid, "context_window":
                                     {"used_percentage": 12.6, "context_window_size": 1000000},
                                     "cost": {"total_cost_usd": 3.25}}),
                   capture_output=True, text=True, timeout=30)
    # Its cache of the branch, at a fixed path in /tmp that TMPDIR does not move.
    try:
        os.remove("/tmp/claude-statusline-branch-%s" % sid)
    except OSError:
        pass
    try:
        with open(shared) as fh:
            check("statusline-leaves-the-share", json.load(fh),
                  {"used_percentage": 12.6, "context_window_size": 1000000, "cost_usd": 3.25})
    except OSError:
        check("statusline-leaves-the-share", "missing", "written")

    # --- review_context joins the two, review_context_log writes the line ------
    repo = os.path.join(tmp, "repo")
    subprocess.run(["git", "init", "-q", repo], check=True)
    ctx_wt = os.path.join(repo, "wt")
    os.makedirs(os.path.join(ctx_wt, ".sclaude/local/feature"))
    with open(os.path.join(ctx_wt, ".sclaude/local/feature/state.json"), "w") as fh:
        json.dump({"steps": {"review": {"runs": [{"session": sid, "comments": 7}]}}}, fh)
    ctx_dir = os.path.join(home, ".claude", "projects", re.sub(r"[^a-zA-Z0-9]", "-", ctx_wt))
    os.makedirs(ctx_dir)
    with open(os.path.join(ctx_dir, sid + ".jsonl"), "w") as fh:
        fh.write(json.dumps(used(10, 50000)) + "\n" + json.dumps(used(3, 120000)) + "\n")
    script = 'source "%s/core/state.sh"\nsource "%s/core/scratch.sh"\nLIB="%s"\n' % (LIB, LIB, LIB)
    script += functions(["review_context", "review_context_log", "review_carry_on", "reversals_file"])
    script += '\nexport HOME="%s"\nheld="$(review_context "%s" "%s")"\necho "$held"\n' % (home, ctx_wt, sid)
    script += 'review_context_log "%s" feat "%s" "carried on" "$held" 2\n' % (ctx_wt, sid)
    script += 'review_carry_on 120003 1; echo; echo "OLD: $(review_carry_on 120003)"\n'
    reversals = os.path.join(ctx_wt, ".sclaude/local/feature/review-reversals")
    with open(reversals, "w") as fh:
        fh.write("https://x/pull/1#discussion_r1\tundoes abc\nhttps://x/pull/1#discussion_r2\tundoes def\n")
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30).stdout
    with open(reversals) as fh:
        kept = fh.read().splitlines()
    # Counted once and kept: the map colours the threads by these lines.
    check("reversals-kept-and-marked", [x.split("\t")[0][-2:] for x in kept[:2]] + [kept[2][:10]],
          ["r1", "r2", "# counted "])
    check("context-joined", out.split("\n")[0], "120003 50010 13 1000000")
    check("carry-on-names-the-size", "Your context holds 120k tokens — light enough" in out, True)
    # A round carried on never reaches "before your first edit": what it
    # lacks is the resolved threads of a file new to it, and the message
    # sends it there — not through the whole checklist again.
    sys.path.insert(0, os.path.join(LIB, "review"))
    import pr_context
    check("carry-on-sends-to-the-checklist",
          ("you have already" in out, "`%s`" % pr_context.pr_file("resolved.md") in out,
           "wrote it again for this round" in out.split("OLD:")[0],
           "as of this session's start" in out.split("OLD:")[1], "\\`" in out),
          (True, True, True, True, False))
    try:
        with open(os.path.join(repo, ".sclaude/local/review-context.log")) as fh:
            row = fh.read().rstrip("\n").split("\t")
        check("log-row", row[1:], ["feat", sid, "carried on", "120003", "50010", "13", "1000000", "2", "7", "2"])
    except OSError:
        check("log-row", "missing", "written")
    os.remove(shared)
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30).stdout
    check("context-without-statusline", out.split("\n")[0], "120003 50010 - -")
    with open(os.path.join(repo, ".sclaude/local/review-context.log")) as fh:
        check("reversals-counted-once", fh.read().splitlines()[-1].split("\t")[-1], "0")
    with open(reversals) as fh:
        check("no-mark-for-nothing", len(fh.read().splitlines()), 3)

    # --- the round goes on in the same session under the threshold -------------
    rot = RUN[RUN.index("review_reopen() {"):]
    rot = rot[:rot.index("\n}\n")]
    check("threshold-decides", 'if why="$(review_keep "$wt" "$session" "$held")"; then' in rot, True)
    check("carry-on-resumes-with-a-word", 'run_step "$wt" "$slug" review "$(review_carry_on "$tokens" "$fresh")" kept' in rot, True)
    # resolved.md is written again before the carried-on round it is named to.
    refresh = 'pr_context.py" --resolved "$wt" "$pr" "$repo"'
    check("carry-on-refreshes-resolved",
          refresh in rot and rot.find(refresh) < rot.find('"$(review_carry_on "$tokens" "$fresh")" kept'), True)
    carry = rot[rot.index('review_keep "$wt" "$session" "$held")"; then'):rot.index("      fi\n")]
    check("carry-on-keeps-the-session", "steps.review.session null" in carry, False)
    # One row a session end (session_ended): a round ends with its session.
    check("exit-logged", RUN.count('review_context_log "$wt" "$slug" "$session"'), 1)
    with open(os.path.join(LIB, "core", "steps.sh")) as fh:
        steps_sh = fh.read()
    check("threshold-default", 'REVIEW_CONTEXT_MAX_TOKENS="${REVIEW_CONTEXT_MAX_TOKENS:-250000}"' in steps_sh
          and 'REVIEW_CONTEXT_MAX_PCT="${REVIEW_CONTEXT_MAX_PCT:-65}"' in steps_sh, True)
    check("cache-default", 'REVIEW_CACHE_TTL="${REVIEW_CACHE_TTL:-3600}"' in steps_sh
          and 'REVIEW_CACHE_MARGIN="${REVIEW_CACHE_MARGIN:-300}"' in steps_sh, True)

    # --- the last request, and whether the session is kept by it -------------
    def asked(at, tokens=1000, side=False):
        e = used(tokens, side=side)
        e["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".000Z"
        return e
    now = int(time.time())
    open(transcript, "w").close()
    say(asked(now - 3000), asked(now - 600), asked(now - 10, side=True), asked(now - 5, tokens=0))
    check("requested-last-own-request",
          subprocess.run([sys.executable, END, "requested", transcript],
                         capture_output=True, text=True).stdout, "%d\n" % (now - 600))
    open(transcript, "w").close()
    check("requested-none-when-empty",
          subprocess.run([sys.executable, END, "requested", transcript],
                         capture_output=True, text=True).stdout, "")
    keep_sh = ('source "%s/core/state.sh"\nLIB="%s"\nREVIEW_CONTEXT_MAX_TOKENS=250000\nREVIEW_CONTEXT_MAX_PCT=65\n'
               'REVIEW_CACHE_TTL=3600\nREVIEW_CACHE_MARGIN=300\nexport HOME="%s"\n' % (LIB, LIB, home))
    keep_sh += functions(["review_keep"])

    def keep(held, ago):
        with open(os.path.join(ctx_dir, sid + ".jsonl"), "w") as fh:
            if ago is not None:
                fh.write(json.dumps(asked(int(time.time()) - ago)) + "\n")
        out = subprocess.run(["bash", "-c", keep_sh + '\nreview_keep "%s" "%s" "%s"; echo "RC=$?"' % (ctx_wt, sid, held)],
                             capture_output=True, text=True, timeout=30).stdout
        return out
    out = keep("120003 50010 13 1000000", 600)
    check("keep-light-and-cached", "RC=0" in out and "likely alive" in out, True)
    # The tokens decide, whatever the share is of: of 1M, or of the 400k a
    # 1M model is compacted at by default.
    out = keep("249999 50010 62 1000000", 60)
    check("keep-just-under-the-tokens", "RC=0" in out, True)
    out = keep("250000 50010 25 1000000", 60)
    check("fresh-when-heavy", "RC=1" in out and "250k tokens (250k or more)" in out, True)
    # A smaller auto-compact window: the share is met before the tokens.
    out = keep("130000 50010 65 200000", 60)
    check("fresh-when-the-window-is-small", "RC=1" in out and "65% of the window it is compacted at (65% or more)" in out, True)
    out = keep("- - 13 1000000", 60)
    check("fresh-when-size-unknown", "RC=1" in out and "size of its context is unknown" in out, True)
    out = keep("120003 50010 13 1000000", 3400)
    check("fresh-when-cache-cold", "RC=1" in out and "56 min ago" in out and "kept for 55 min" in out, True)
    out = keep("120003 50010 13 1000000", 3200)
    check("keep-just-under-the-margin", "RC=0" in out, True)
    out = keep("120003 50010 - -", 60)
    check("fresh-when-share-unknown", "RC=1" in out and "unknown" in out, True)
    out = keep("120003 50010 13 1000000", None)
    check("fresh-when-time-unknown", "RC=1" in out and "could not be read" in out, True)
    check("prompt-four-returns", "Four such returns at most" in prompt, True)
    check("prompt-leaves-the-choice", "to this conversation while its context is light, to a fresh session otherwise" in prompt, True)
    check("prompt-names-the-reversals-file",
          ">> .sclaude/local/feature/review-reversals" in prompt
          and 'echo "$1/.sclaude/local/feature/review-reversals"' in RUN, True)

    # --- review-stats reads the log back --------------------------------------
    spec = importlib.util.spec_from_file_location("review_stats", os.path.join(LIB, "review", "review_stats.py"))
    rs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rs)
    log = os.path.join(tmp, "review-context.log")
    with open(log, "w") as fh:
        for line in (
            # One session: two rounds carried on, then done in its third.
            ["t", "f", "A", "carried on", "80000", "50000", "8", "1000000", "1", "4", "0"],
            ["t", "f", "A", "carried on", "110000", "50000", "11", "1000000", "2", "6", "1"],
            ["t", "f", "A", "done", "140000", "50000", "14", "1000000", "2", "7", "1"],
            # Another, one round, closed by a person.
            ["t", "g", "B", "exit", "70000", "60000", "7", "1000000", "0", "2", "0"],
            ["broken line"],
        ):
            fh.write("\t".join(line) + "\n")
    data = rs.rows(log)
    check("stats-rows", len(data), 4)
    check("stats-segment", [rs.segment(r) for r in data], [1, 2, 3, 1])
    text = rs.report(data)
    check("stats-sessions", "2 review sessions, 4 rows" in text, True)
    check("stats-door", "holds 55k before" in text, True)
    check("stats-reversals-first", "first round of a session: 0 over 2" in text, True)
    check("stats-reversals-later", "later rounds: 2 over 2 stretches (1.00 each)" in text, True)
    check("stats-share", "The last 4 ended at 9% of the auto-compact window (median), 14% at most" in text, True)
    # Rows older than the latest say nothing of the share: it was of another window.
    old = dict(data[0], pct=90)
    check("stats-share-latest-only", "The last %d ended at 8%% of the auto-compact window (median), 8%% at most" % rs.LATEST
          in rs.report([old] * 30 + [data[0]] * rs.LATEST), True)
    check("stats-size", "carried on     ended at 95k median, 110k at most" in text, True)
    check("stats-empty", rs.report([]), "No review sessions logged yet.")
    check("stats-command", "review-stats)  cmd_review_stats ;;" in "".join(open(os.path.join(ROOT, _p)).read() for _p in ("bin/sclaude", "sclaude/lib/commands/start.sh", "sclaude/lib/commands/menu.sh", "sclaude/lib/commands/step_commands.sh", "sclaude/lib/commands/done.sh", "sclaude/lib/commands/feature_commands.sh")), True)

    # --- a fresh session sees open threads only --------------------------------
    spec = importlib.util.spec_from_file_location("pr_context", os.path.join(LIB, "review", "pr_context.py"))
    pc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pc)
    REVIEW_JOB = "Review — delta, whole PR once all fixed (Opus)"

    def thread(resolved, path, body, replies=()):
        return {"isResolved": resolved, "isOutdated": False, "path": path, "line": 7,
                "originalLine": 7,
                "comments": {"nodes": [{"author": {"login": "claude"}, "body": body}]
                             + [{"author": {"login": "ilia"}, "body": r} for r in replies]}}

    pages = [
        {"pageInfo": {"hasNextPage": True, "endCursor": "c1"},
         "nodes": [thread(True, "a.ts", "old, fixed"), thread(False, "b.ts", "still open", ["why?"])]},
        {"pageInfo": {"hasNextPage": False, "endCursor": None},
         "nodes": [thread(True, "c.ts", "old too"), thread(False, "d.ts", "second page"),
                   thread(True, "b.ts", "**Filter in the guard.** It runs on.\nlong body",
                          ["Resolved automatically: fixed in abc. Moved to the guard."])]},
    ]
    calls = []

    def fake_gh(args, cwd=None):
        if args[:2] == ["pr", "view"]:
            return {"statusCheckRollup": [], "comments": [], "title": "t", "url": "u"}
        if args[:2] == ["api", "graphql"]:
            calls.append(args)
            page = pages[1] if any(a == "after=c1" for a in args) else pages[0]
            return {"data": {"repository": {"pullRequest": {"reviewThreads": page}}}}
        return None

    pc.gh_json = fake_gh
    out = pc.render(tmp, "143", "o/r")
    check("both-pages-read", len(calls), 2)
    check("open-thread-shown", "still open" in out and "second page" in out, True)
    check("resolved-elsewhere-left-out", "old, fixed" in out or "old too" in out, False)
    check("resolved-counted", "3 review threads already resolved" in out, True)
    check("resolved-nearby-listed",
          "- `b.ts:7` **Filter in the guard.** → fixed in abc. Moved to the guard." in out,
          True)
    check("resolved-nearby-headline-only", "long body" in out or "runs on" in out, False)
    check("reply-kept", "> **reply — ilia:** why?" in out, True)

    # --- a closed session's leftovers, split by whose they are -----------------
    real_open_threads = pc.open_threads
    pc.open_threads = lambda cwd, pr, repo: ([{"created": "2026-10-02T10:00:00Z"},
                                              {"created": "2026-10-02T12:00:00Z"},
                                              {"created": ""}], [])
    check("open-since-split", pc.open_since(tmp, "143", "o/r", "2026-10-02T12:00:00+01:00"), (2, 1))
    pc.open_threads = real_open_threads

    # --- where the review stands, counted for the topic ------------------------
    def thread(resolved, created, last=None, last_body="Resolved automatically: fixed in abc.",
               outdated=False, url=""):
        comments = [{"createdAt": created, "url": url, "body": "**x**", "author": {"__typename": "Bot"}}]
        if last:
            comments.append({"createdAt": last, "body": last_body, "author": {"__typename": "User"}})
        return {"isResolved": resolved, "isOutdated": outdated, "comments": {"nodes": comments}}

    S = "2026-10-02T12:00:00Z"
    real_threads, real_view = pc.review_threads, pc.pr_view
    pc.review_threads = lambda cwd, pr, repo: [
        thread(True, "2026-10-02T10:00:00Z", last="2026-10-02T13:00:00Z"),        # fixed in it
        thread(True, "2026-10-02T10:00:00Z", last="2026-10-02T13:00:00Z",
               last_body="Left as it is: by design"),                             # declined in it
        thread(True, "2026-10-01T10:00:00Z", last="2026-10-01T11:00:00Z"),        # settled before
        thread(False, "2026-10-02T10:00:00Z", outdated=True),                     # not fixed yet
        thread(False, "2026-10-02T14:00:00Z"),                                    # new
        thread(False, "2026-10-02T09:00:00Z", url="https://x/pull/1#discussion_r9"),  # kept
    ]
    pc.pr_view = lambda cwd, pr, fields: {"statusCheckRollup": [
        {"name": "tests", "conclusion": "FAILURE", "status": "COMPLETED"}]}
    os.makedirs(os.path.dirname(os.path.join(tmp, pc.YOURS_FILE)), exist_ok=True)
    with open(os.path.join(tmp, pc.YOURS_FILE), "w") as fh:
        fh.write("https://x/pull/1#discussion_r9\tkeep it\n")
    check("brief-since", pc.brief(tmp, "143", "o/r", S),
          "findings: 1 fixed, 1 declined, 1 not fixed yet, 1 new, 1 on lines since changed"
          " · 1 left to you · red: tests")
    # The person resolving a thread they kept is not the session fixing it.
    saved = pc.review_threads
    pc.review_threads = lambda cwd, pr, repo: [
        thread(True, "2026-10-02T09:00:00Z", last="2026-10-02T13:00:00Z",
               url="https://x/pull/1#discussion_r9")]
    check("brief-theirs-resolved-not-fixed", pc.brief(tmp, "143", "o/r", S),
          "findings: 0 fixed, 0 not fixed yet, 0 new · red: tests")
    pc.review_threads = saved
    # What a fix session is handed: its work alone, nothing settled or the person's.
    check("brief-handed", pc.brief(tmp, "143", "o/r", S, handed=True),
          "findings: 1 not fixed yet, 1 new · red: tests")
    # A fix session's own account at its end: in the round, what was closed,
    # what it leaves of what it had, what the review posted meanwhile.
    pc._MODES[tmp] = "local"
    check("brief-done-local", pc.brief(tmp, "143", "o/r", S, done=True),
          "findings: 1 fixed, 1 declined, 1 for the review to check, 1 new · 1 left to you · red: tests")
    pc._MODES[tmp] = "github"
    # The review in Actions has read the session's last push: what it left is open.
    real_read = pc.review_read_head
    pc.review_read_head = lambda cwd, view: True
    check("brief-done-github", pc.brief(tmp, "143", "o/r", S, done=True),
          "findings: 1 fixed, 1 declined, 1 still open, 1 new · 1 left to you · red: tests")
    # Nothing confirmed yet in Actions: the review has not read the last push.
    # Not yet: its fixes are for the review to check, a fixed one or not.
    pc.review_read_head = lambda cwd, view: False
    check("brief-done-github-unread", pc.brief(tmp, "143", "o/r", S, done=True),
          "findings: 1 fixed, 1 declined, 1 for the review to check, 1 new · 1 left to you · red: tests")
    pc.review_read_head = real_read
    # The minor ones are said beside the count they are part of: a part of
    # its own, "4 open minor" after "7 for the review to check", read as four
    # more when the session had fixed all seven.
    minor_body = pc.minor_mark("nit") + "\n\n**x**"

    def minor(created):
        t = thread(False, created)
        t["comments"]["nodes"][0]["body"] = minor_body
        return t
    saved = pc.review_threads
    pc.review_threads = lambda cwd, pr, repo: [
        minor("2026-10-02T10:00:00Z"), thread(False, "2026-10-02T10:00:00Z"),  # older: 2, 1 minor
        minor("2026-10-02T14:00:00Z")]                                         # new: 1, minor
    pc._MODES[tmp] = "local"
    check("brief-minor-beside-its-count", pc.brief(tmp, "143", "o/r", S, done=True),
          "findings: 2 for the review to check (1 minor), 1 new (1 minor) · red: tests")
    pc._MODES[tmp] = "github"
    check("brief-minor-open", pc.brief(tmp, "143", "o/r"), "findings: 3 open (2 minor) · red: tests")
    pc.review_threads = saved
    check("read-head-needs-the-review",
          (pc.review_read_head(tmp, None),
           pc.review_read_head(tmp, {"headRefOid": "x", "statusCheckRollup": []})), (False, False))
    pc._MODES.pop(tmp)
    check("brief-fresh", pc.brief(tmp, "143", "o/r"),
          "findings: 2 open, 1 on lines since changed · 1 left to you · red: tests")
    pc.review_threads = lambda cwd, pr, repo: None
    check("brief-unreadable", pc.brief(tmp, "143", "o/r", S), "")
    pc.review_threads, pc.pr_view = real_threads, real_view
    os.unlink(os.path.join(tmp, pc.YOURS_FILE))
    gate = RUN[RUN.index("review_close_gate() {"):]
    gate = gate[:gate.index("\n}\n")]
    # A round goes on across a person's leave and return; it begins anew only
    # after it ended — closed by sclaude on its report, or by the review.
    rstate = os.path.join(wt, ".sclaude/local/feature", "state.json")
    with open(rstate, "w") as fh:
        json.dump({"steps": {"review": {}}}, fh)
    rounds_sh = ('source "%s/core/state.sh"\n' % LIB) + functions(["review_round_begins", "review_round_ends"])

    def round_since(script):
        subprocess.run(["bash", "-c", rounds_sh + "\n" + script], timeout=30)
        with open(rstate) as fh:
            return json.load(fh)["steps"]["review"].get("round_since")
    first = round_since('review_round_begins "%s"' % wt)
    time.sleep(1.1)
    check("round-kept-across-a-return", round_since('review_round_begins "%s"' % wt), first)
    check("round-begins-after-its-end",
          round_since('review_round_ends "%s"; sleep 1; review_round_begins "%s"' % (wt, wt)) != first, True)
    # The pass's headings are not info: an unindented info line goes to the
    # feature's topic (ask_feed), which hears of the pass by its phase line.
    with open(os.path.join(LIB, "review", "local_review.sh")) as fh:
        LR = fh.read()
    check("pass-headings-stay-off-the-topic",
          LR.count("printf '%s\\n' \"${BOLD}── ") == 2 and 'info "${BOLD}── ' not in LR, True)
    # A pass run on the way into step 4 is reported before its session opens,
    # one that found nothing too: the table says it came back empty.
    entry = RUN[RUN.index("run_step() {"):]
    entry = entry[:entry.index("\n}\n")]
    # REVIEW_KEPT_SAID is for one call: taken before the first way out.
    check("kept-said-taken-before-any-return",
          entry.index('REVIEW_KEPT_SAID=""') < entry.index("&& return"), True)
    # The banner and the address under it go unsaid for a kept round, and
    # for a step already announced in this run (a fresh session for the next
    # findings, the polish round); a step gone back to says them again.
    guard = '\n  if [[ -z "$quiet_banner" ]]; then\n'
    blocks = []
    at = entry.find(guard)
    while at >= 0:
        end = entry.index("\n  fi\n", at)
        blocks.append(entry[at:end])
        at = entry.find(guard, end)
    said = ('echo "${BOLD}${BLUE}── $slug · $(phase_title step "$step") ──${OFF}"',
            'echo "   ${BOLD}Sign in as any user: $users${OFF}"',
            'echo "   ${BOLD}Open it at $(dev_address "$wt")${OFF}"',
            'info "   Where it stands: $map"',
            'info "   $model / $effort / $mode · $wt"')
    check("header-unsaid-for-a-kept-round-only",
          ([any(line in b for b in blocks) for line in said], "STEP_HEADER_SAID" in entry),
          ([True] * len(said), False))
    check("banner-once-a-step-in-a-run",
          'local quiet_banner="$kept_said"' in entry
          and '[[ "${STEP_ANNOUNCED:-}" == "$slug $step" ]] && quiet_banner=1' in entry, True)
    with open(os.path.join(LIB, "core", "steps.sh")) as fh:
        steps_sh = fh.read()
    rewind = steps_sh[steps_sh.index("step_rewind_to() {"):]
    check("banner-again-after-a-rewind", 'STEP_ANNOUNCED=""' in rewind[:rewind.index("\n}\n")], True)
    # The way in is step 4's gate (review_close_gate ... entry), whose pass
    # reports what it found unless that head was reported where it ran.
    check("entry-pass-reported",
          'REVIEW_KNOWN_COUNT="$known" review_close_gate "$wt" "$slug" "${pr:-}"' in entry
          and '"$([[ "$here" == session || "$here" == later ]] && echo quiet || echo entry)"' in entry
          and '[[ -n "$entry" ]] && local_review_done "$wt" && fresh_pass=0' in RUN
          and '[[ "$fresh_pass" -eq 1 ]] && REVIEW_REPORT_QUIET=1 review_report "$wt" "$slug"' in RUN
          and '[[ "$fresh_pass" -eq 1 ]] && REVIEW_REPORT_QUIET=1 review_report_unshown "$wt" "$slug"' in RUN, True)
    check("not-done-says-where-it-stands",
          'warn "  $standing"' in gate and 'ask_feed say "Step 4 is not done — ${standing:-${word#open: }.}"' in gate and '--brief "$wt" "$pr" "$repo"' in gate
          and '"$(review_last_look "$wt")"' in gate, True)
    check("resumed-review-says-what-it-is-handed",
          '${brief:+ · $brief}' in RUN
          and 'brief="$(review_brief "$wt" "$step" resumed)"' in RUN, True)
    check("gate-asks-only-at-the-go-on-ceiling",
          'if [[ "$go_on" -eq 2 ]]; then\n    ask "${BOLD}Back to a review session for it?' in gate
          and gate.count("Back to a review session for it?") == 1, True)
    reopen = RUN[RUN.index("review_reopen() {"):]
    reopen = reopen[:reopen.index("\n}\n")]
    check("new-round-gets-a-fresh-session",
          'state_set "$state" steps.review.session null' in reopen, True)
    # The local review's new round: the same session while review_keep says
    # so, a fresh one otherwise; threads it left open always go back to it.
    def reopen_run(split, kept):
        rwt = os.path.join(tmp, "reopen-wt")
        fake = os.path.join(tmp, "reopen-lib")
        os.makedirs(os.path.join(rwt, ".sclaude", "local", "feature"), exist_ok=True)
        os.makedirs(os.path.join(fake, "review"), exist_ok=True)
        rst = os.path.join(rwt, ".sclaude", "local", "feature", "state.json")
        with open(rst, "w") as fh:
            json.dump({"steps": {"review": {"session": "S1", "rounds": 1}}}, fh)
        with open(os.path.join(fake, "review/pr_context.py"), "w") as fh:
            fh.write("print(%r)\n" % split)
        body = 'source "%s/core/state.sh"\n' % LIB
        body += functions(["review_reopen", "review_carry_on"])
        body += ('LIB="%s"; SELF=sclaude; REVIEW_WAIT_MAX=5\n'
                 'review_session_since() { echo 0; }\nreview_stuck_say() { :; }\ninfo() { echo "$*"; }\n'
                 'review_context() { echo "1 1 12 1000000"; }\n'
                 'review_keep() { echo "WHY"; return %d; }\n'
                 'run_rounds() { echo "RUN_ROUNDS $2 $3"; }\n'
                 'run_step() { echo "RUN_STEP $3 [${4:0:40}] $5"; }\n'
                 'review_reopen "%s" feat 7 o/r ""\n') % (fake, 0 if kept else 1, rwt)
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=30).stdout
        with open(rst) as fh:
            review = json.load(fh)["steps"]["review"]
        return out, review.get("session"), review.get("rounds")
    # Kept, the round is handed to run_step to count once the session is
    # really resumed — not counted here, and not left in the state, where a
    # start that stops short would count it on some later resume.
    out, left, rounds = reopen_run("0 3", True)
    check("reopen-new-round-kept", (left, rounds, "RUN_STEP review [**The review read your last push" in out,
                                    out.rstrip().endswith("] kept"), "RUN_ROUNDS" in out), ("S1", 1, True, True, False))
    resumed = RUN[RUN.index('review_brief "$wt" "$step" resumed'):]
    resumed = resumed[:resumed.index("claude_launch --resume")]
    check("kept-round-counted-on-resume",
          '[[ "$step" == "review" && "$kept" == "kept" ]]' in resumed
          and 'state_set "$state" steps.review.rounds "$kept_rounds"' in resumed
          and '[[ "$review_mode" == "local" ]] || run_rounds "$wt" "$session" "$((kept_rounds + 1))"' in resumed, True)
    check("kept-left-in-no-state", "steps.review.kept" in RUN, False)
    out, left, rounds = reopen_run("0 3", False)
    # The count is cleared by run_step's fresh branch, not here.
    check("reopen-new-round-fresh", (left, rounds, "RUN_STEP review []" in out, "fresh session" in out),
          (None, 1, True, True))
    out, left, rounds = reopen_run("2 3", False)
    check("reopen-own-work-resumed", (left, rounds, "RUN_STEP review []" in out), ("S1", 1, True))
    REG = "".join(open(os.path.join(LIB, _m)).read()
        for _m in ("ship/regression.sh", "ship/regression_gate.sh", "ship/regression_fix.sh"))
    fix = REG[REG.index("regression_fix() {"):]
    fix = fix[:fix.index("\n}\n")]
    check("fix-session-watched", 'session_watch_start "$wt" "$session"' in fix, True)
    check("same-part-resumes-the-fixer",
          '"regression.$stage.fix_for" 2>/dev/null || true)" == "$failed"' in fix
          and 'claude_launch --resume "$session"' in fix, True)
    check("green-forgets-the-fixer", 'state_set "$state" "regression.$stage.fix_session" null' in REG, True)

    # --- the person's word that the search for findings is over -------------
    # review_close_gate with what it reads stubbed: pr_context.py answers a
    # fixed word (and a fixed split for --open-since), local_review a fixed
    # count and says it ran, and `ask` answers from a list (no once it runs
    # out) and says what it was asked.
    def enough_gate(said, word, count, mode="local", split="0 0", answers=(), done=False, go_on=False,
                    auto=False, exited=False, entry=False, skippable=True, open_count=3, known="",
                    stubs="", unread=None, extra=None, top=None):
        wt = os.path.join(tmp, "enough-wt")
        fake = os.path.join(tmp, "enough-lib")
        os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"), exist_ok=True)
        os.makedirs(os.path.join(fake, "review"), exist_ok=True)
        state = os.path.join(wt, ".sclaude", "local", "feature", "state.json")
        with open(state, "w") as fh:
            review = dict({"enough": said} if said else {}, **({"go_on": True} if go_on else {}))
            if go_on is not True and go_on:
                review["go_on_rounds"] = go_on
            review.update(extra or {})
            json.dump(dict({"steps": {"review": review}} if review else {}, **(top or {})), fh)
        with open(os.path.join(fake, "review/pr_context.py"), "w") as fh:
            # A list of words: one each look, the last kept (a run that
            # finishes while the gate waits).
            words = list(word) if isinstance(word, (list, tuple)) else [word]
            fh.write("import os, sys\nif '--open-since' in sys.argv:\n    print(%r)\n    sys.exit()\n"
                     "words = %r\nn = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'looks')\n"
                     "k = int(open(n).read()) if os.path.exists(n) else 0\n"
                     "open(n, 'w').write(str(k + 1))\nprint(words[min(k, len(words) - 1)])\n" % (split, words))
        looks = os.path.join(fake, "review", "looks")
        if os.path.exists(looks):
            os.remove(looks)
        # A head to follow up (review_github_followup reads HEAD).
        if not os.path.isdir(os.path.join(wt, ".git")):
            for cmd in (["git", "init", "-q"], ["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                                                "commit", "-q", "--allow-empty", "-m", "head"]):
                subprocess.run(cmd, cwd=wt, capture_output=True)
        # What the GitHub run on the head did not open (local_review.py's
        # github-unread), for the pass that follows it up; none by default.
        fake_journal = os.path.join(fake, "review/local_review.py")
        if unread is None:
            if os.path.exists(fake_journal):
                os.remove(fake_journal)
        else:
            with open(fake_journal, "w") as fh:
                fh.write("import sys\ncmd = sys.argv[1]\n"
                         "if cmd == 'github-unread':\n    print(%r)\n    sys.exit(0)\n"
                         "sys.exit(0 if cmd == 'github-sync' else 1)\n" % unread)
        body = 'source "%s/core/state.sh"\nsource "%s/review/local_review.sh"\n' % (LIB, LIB)
        body += functions(["review_close_gate", "review_close_unfinished", "review_close_pass", "review_back_edge", "review_leave_run", "review_enough_close", "review_session_since",
                                "review_stuck_say", "review_report_unshown", "review_close_report",
                                "review_github_followup"])
        body += ('LIB="%s"; SELF=sclaude; BOLD=""; DIM=""; OFF=""; MERGE_POLL=1; REVIEW_WAIT_MAX=5; REVIEW_GO_ON_PAUSE=0\n'
                 'gh_repo() { echo o/r; }\nproject_review_mode() { echo %s; }\n'
                 'local_review() { echo "REVIEWED${LOCAL_REVIEW_FOLLOW:+ FOLLOW=$LOCAL_REVIEW_FOLLOW FILES=$LOCAL_REVIEW_FILES}" >&2; [[ %s == failed ]] && return 1; echo %s; }\n'
                 'local_review_count() { echo COUNTED >&2; echo %s; }\nlocal_review_done() { %s; }\n'
                 'review_report() { echo "REPORT unless=${REVIEW_REPORT_UNLESS:-}"; }\nreview_fallback_switch() { echo QUOTA; return 1; }\n'
                 'ANSWERS=(%s); is_yes() { [[ "$1" == y ]]; }\n'
                 'ask() { echo "ASKED: $1"; printf -v "$2" %%s "${ANSWERS[0]:-n}"; ANSWERS=("${ANSWERS[@]:1}"); }\n'
                 'say() { echo "$*"; }\ninfo() { echo "$*"; }\nwarn() { echo "$*"; }\n'
                 'ask_forget() { echo FORGOT; }\nwarn_here() { echo "HERE: $*"; }\n'
                 'run_step() { echo "RUN_STEP $3"; }\nreview_reopen() { echo REOPEN; }\n'
                 'SESSION_AUTO_CLOSED=%s; SESSION_EXITED=%s\n'
                 'review_skippable() { %s; }\ncycle_edge() { echo "EDGE $2 $3 $5 $6"; }\n%s\n'
                 'REVIEW_KNOWN_COUNT=%s review_close_gate %s x 143 %s; echo "RC=$?; WORD=$REVIEW_ENTRY_WORD"\n') % (
                     fake, mode, count, count, open_count, "true" if done else "false",
                     " ".join(answers), "1" if auto else "", "1" if exited else "",
                     "true" if skippable else "false", stubs, "'%s'" % known, wt,
                     (entry if isinstance(entry, str) else "entry") if entry else "")
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=60,
                             env=dict(os.environ, PATH=os.environ["PATH"]), stdin=subprocess.DEVNULL)
        with open(state) as fh:
            left = json.load(fh)
        return out.stdout + out.stderr, left

    # Nothing left open: one polish round before the step closes — owed in
    # the feature's state (steps.review.polish `due`, which the prompt reads
    # and the way in does not skip), sent back to a fresh session the way any
    # open work is, taken by the gate after it; once a feature, only with
    # `simplify` on, on a head the review read, on a pull request still open,
    # at the last block, and never once the search was ended.
    def polish_gate(word="ok", simplify="on", extra=None, said="", mode="github", more="", exited=False, top=None, auto=False, go_on=False, answers=()):
        stubs = ('project_simplify_mode() { echo %s; }\n'
                 'gh() { echo "GH $*" >&2; }\nask_feed() { echo "FEED $*"; }\n'
                 'run_step() { echo "RUN_STEP $3 POLISH=$(state_get "$1/.sclaude/local/feature/state.json" steps.review.polish)"; }\n'
                 '%s\n%s') % (simplify, functions(["review_polish_due", "review_polish_owe", "review_polish_taken",
                                                    "review_polish_is_due", "blocks_before_last"]), more)
        return enough_gate(said, word, 0, mode=mode, extra=extra, stubs=stubs, exited=exited, top=top, auto=auto, go_on=go_on, answers=answers)
    out, left = polish_gate()
    check("polish-opened", "RC=1" in out and "RUN_STEP review POLISH=due" in out
          and "a polish round is owed" in out and "FEED say Nothing is left open" in out, True)
    check("polish-edge", "EDGE review_close review back unasked note=a polish round is owed" in out, True)
    check("polish-asks-github-nothing-more", "GH " in out, False)
    check("polish-said-calmly", ("\n  Nothing is left open on PR #143: a polish round" in out,
                                 "Step 4 is not done" in out), (True, False))
    # A session sclaude closed itself: the fresh session review_polish_owe
    # left, not review_reopen, which reads GitHub again and may say "stuck".
    out, left = polish_gate(auto=True)
    check("polish-after-auto-close-runs", ("RUN_STEP review POLISH=due" in out, "REOPEN" in out), (True, False))
    # Declined at [g]'s ceiling: closed, and the round not counted taken.
    out, left = polish_gate(go_on=30, answers=("n", "y"))
    check("polish-declined-not-taken", ("RC=0" in out, left["steps"]["review"].get("polish"), left.get("polished")),
          (True, None, None))
    # The person left the last session with [g] off: held like any open work,
    # owed for the next `sclaude <name>`, whose way in opens it.
    out, left = polish_gate(exited=True)
    check("polish-held-when-you-left", ("RUN_STEP" not in out, "RC=1" in out, "held: a polish round" in out,
                                        left["steps"]["review"].get("polish")), (True, True, True, "due"))
    check("polish-fresh-session", left["steps"]["review"].get("session", "unset"), None)
    out, left = polish_gate(extra={"polish": "due"})
    check("polish-taken-by-the-gate-after-it", ("RUN_STEP" not in out, "RC=0" in out,
                                                left["steps"]["review"].get("polish"), left.get("polished")),
          (True, True, None, True))
    out, left = polish_gate(top={"polished": True})
    check("polish-once-then-closes", "RC=0" in out and "RUN_STEP" not in out, True)
    out, left = polish_gate(simplify="off")
    check("polish-off-closes", "RC=0" in out and "RUN_STEP" not in out, True)
    out, left = polish_gate(said="pass")
    check("polish-not-after-search-ended", "RUN_STEP" not in out and "polish" not in out, True)
    out, left = polish_gate(word="yours: 1")
    check("polish-not-for-yours", "polish round" not in out, True)
    out, left = polish_gate(word="open: 2 review thread(s) open")
    check("polish-not-while-open", "polish round" not in out, True)
    out, left = polish_gate(mode="off")
    check("polish-not-unreviewed", "polish round" not in out, True)
    out, left = polish_gate(word="unreviewed")
    check("polish-not-on-a-skipped-head", ("polish round" not in out, "RC=0" in out), (True, True))

    # A head the review in Actions skipped, nothing else open (close_state's
    # `unreviewed`): never closed as reviewed. A skip by sclaude's own label,
    # left from a review that was not GitHub's (`review_label`), is nobody's
    # decision — the label comes off, and the head is read here under
    # `github-local`, or the step stops under `github`. Any other skip closes
    # the step saying the head was not reviewed.
    def skip_gate(word, mode="github", setting="github", label=None, entry=False, mark=False):
        stubs = ('project_review_setting() { echo %s; }\n'
                 'gh() { echo "GH $*" >&2; }\nnotify_feature() { echo "NOTIFY $*"; }\nask_feed() { :; }\n%s')
        stubs %= (setting, functions(["review_skip_words"]))
        # The label's skip is said so (`unreviewed: label`); the workflow's own is not.
        if not mark:
            word = [w.replace("unreviewed", "unreviewed: label") for w in word] \
                if isinstance(word, list) else word.replace("unreviewed", "unreviewed: label")
        return enough_gate("", word, 0, mode=mode, stubs=stubs, entry=entry,
                           top={"review_label": label} if label else None)
    out, left = skip_gate("unreviewed")
    check("skip-person-label-closes-unreviewed", ("RC=0" in out, "PR #143 was NOT reviewed at" in out,
                                                  "skipped it" in out, "REVIEWED" in out, "label is off" in out),
          (True, True, True, False, False))
    out, left = skip_gate("unreviewed", mode="off")
    check("skip-review-off-closes-saying-so", ("RC=0" in out, "turns the review off" in out), (True, True))
    out, left = skip_gate(["unreviewed", "ok"], setting="github-local", label="on")
    check("skip-leftover-github-local-reads-here", ("the no-review label is off" in out,
                                                    "REVIEWED" in out, "RC=0" in out, "NOT reviewed" in out,
                                                    left.get("review_label")),
          (True, True, True, False, "lifted"))
    out, left = skip_gate("unreviewed", label="on")
    check("skip-leftover-github-stops", ("the no-review label is off" in out, "step 4 stops here" in out,
                                         "REVIEWED" in out, "RC=1" in out, left.get("review_label")),
          (True, True, False, True, "lifted"))
    out, left = skip_gate("unreviewed", label="lifted", entry=True)
    check("skip-leftover-entry-stopped", ("the no-review label is off" in out, "WORD=stopped" in out), (False, True))
    # The workflow's own not-reviewed, with sclaude's label once on: no label
    # skipped it, so it is a decision.
    out, left = skip_gate("unreviewed", label="lifted", mark=True)
    check("skip-workflow-mark-not-blamed-on-the-label", ("RC=0" in out, "NOT reviewed" in out,
                                                         "step 4 stops" in out), (True, True, False))
    # The pass a leftover label sends the head to did not complete, and the
    # person goes on unreviewed: closed on their word, not read again.
    out, left = enough_gate("", "unreviewed: label", "failed", mode="github", answers=("y",),
                            stubs=('project_review_setting() { echo github-local; }\n'
                                   'gh() { :; }\nask_feed() { :; }\nnotify_feature() { :; }\n'
                                   'local_review_file() { echo /nonexistent$2; }\n'
                                   'review_go_on() { return 1; }\n%s')
                            % functions(["review_skip_words"]),
                            top={"review_label": "on"})
    check("skip-leftover-failed-pass-yes-closes", (out.count("REVIEWED"), "RC=0" in out,
                                                   out.count("ASKED: Go on with this head unreviewed"),
                                                   "skipped it" in out), (1, True, 1, False))
    # Taken off, and put back on since: the person's, a decision.
    def relabelled(word, label):
        stubs = ('project_review_setting() { echo github; }\n'
                 'gh() { [[ "$1 $2" == "pr view" ]] && echo no-review; }\nask_feed() { :; }\n%s')
        return enough_gate("", word, 0, mode="github", stubs=stubs % functions(["review_skip_words"]),
                           top={"review_label": label})
    out, left = relabelled("unreviewed: label", "lifted")
    check("skip-label-put-back-is-theirs", ("RC=0" in out, "NOT reviewed" in out, left.get("review_label")),
          (True, True, None))
    for st in ("merged", "closed"):
        out, left = polish_gate(word="gone: " + st)
        check("polish-not-on-a-pr-%s" % st, ("polish round" not in out, "RC=0" in out,
                                              "PR #143 is %s: step 4 closes" % st in out), (True, True, True))
    out, left = polish_gate(word="unknown")
    check("polish-a-failed-look-keeps-it", "RUN_STEP review POLISH=due" in out, True)
    out, left = polish_gate(word="unknown", top={"polished": True})
    check("unknown-closes-saying-so", ("RC=0" in out, "GitHub did not answer about PR #143" in out), (True, True))
    out, left = polish_gate(more='blocks_active() { return 0; }\nblocks_now() { echo; }\nblocks_total() { echo 3; }')
    check("polish-blocks-unread-quiet", "operand expected" in out, False)
    blocks = 'blocks_active() { return 0; }\nblocks_now() { echo %s; }\nblocks_total() { echo 3; }'
    out, left = polish_gate(more=blocks % 2)
    check("polish-not-before-the-last-block", "polish round" not in out and "RC=0" in out, True)
    out, left = polish_gate(more=blocks % 3)
    check("polish-at-the-last-block", "RUN_STEP review POLISH=due" in out, True)
    # The way in does not skip the owed round: nothing open is its point.
    skip = os.path.join(tmp, "skip-wt")
    os.makedirs(os.path.join(skip, ".sclaude", "local", "feature"), exist_ok=True)
    def skippable_with(polish):
        with open(os.path.join(skip, ".sclaude", "local", "feature", "state.json"), "w") as fh:
            json.dump({"steps": {"review": {"polish": polish}}}, fh)
        return subprocess.run(["bash", "-c", 'source "%s/core/state.sh"\n%s\nwatch_verdict() { :; }\nwatch_notes() { :; }\n'
                               'review_skippable "%s" x && echo SKIPPABLE || echo OWN'
                               % (LIB, functions(["review_skippable", "review_polish_is_due"]), skip)],
                              capture_output=True, text=True, timeout=30).stdout.strip()
    check("polish-due-not-skippable", (skippable_with("due"), skippable_with(None)), ("OWN", "SKIPPABLE"))
    # A rewind forgets a round owed, as the round's other fields; one taken
    # is the feature's, and stays.
    with open(os.path.join(skip, ".sclaude", "local", "feature", "state.json"), "w") as fh:
        json.dump({"step": "review", "polished": True, "steps": {"review": {"polish": "due"}}}, fh)
    subprocess.run(["bash", "-c", 'source "%s/core/state.sh"\n%s\nstep_rewind_to "%s" code review'
                    % (LIB, functions(["step_rewind_to"]), skip)],
                   capture_output=True, text=True, timeout=30)
    with open(os.path.join(skip, ".sclaude", "local", "feature", "state.json")) as fh:
        left = json.load(fh)
    check("polish-rewind", (left["steps"]["review"].get("polish"), left.get("polished")), (None, True))

    # The same gate opens step 4 (entry): it closes the step with no session
    # when nothing is open, else hands run_step the session to open — asking
    # nothing and opening none itself.
    out, left = enough_gate("", "clean", 0, entry=True)
    check("entry-clean-closes", "REVIEWED" in out and "RC=0" in out and "RUN_STEP" not in out, True)
    out, left = enough_gate("", "clean", 2, entry=True)
    check("entry-findings-to-session", "RC=1" in out and "EDGE review_close review" in out
          and "RUN_STEP" not in out and "ASKED" not in out, True)
    out, left = enough_gate("", "dirty", 0, entry=True)
    check("entry-dirty-to-session", "RC=1" in out and "EDGE review_close review" in out, True)
    out, left = enough_gate("", "clean", 0, mode="github", entry=True)
    check("entry-github-clean-closes", "REVIEWED" not in out and "RC=0" in out, True)
    # A GitHub run whose delta left files unopened: one pass here reads them,
    # as that run's, and what it finds is the session's; nothing found, the
    # gate asks the pull request again and closes. Once a head.
    out, left = enough_gate("", "clean", 0, mode="github", unread="abc 12 1\nb.py")
    check("followup-runs", "REVIEWED FOLLOW=abc 12 1 FILES=b.py" in out, True)
    check("followup-edge", "EDGE review_close review_run files the review in Actions did not open" in out, True)
    check("followup-nothing-closes", "RC=0" in out and "EDGE review_run review_close nothing found" in out, True)
    check("followup-once", out.count("REVIEWED"), 1)
    out, left = enough_gate("", "clean", 2, mode="github", unread="abc 12 1\nb.py")
    check("followup-found-to-session", "RC=1" in out and "leaves 2 finding(s) open" in out, True)
    out, left = enough_gate("", "clean", 0, mode="github", unread="abc 12 1")
    check("followup-nothing-unread", "REVIEWED" not in out and "RC=0" in out, True)
    out, left = enough_gate("now", "clean", 0, mode="github", unread="abc 12 1\nb.py")
    check("followup-not-after-search-ended", "FOLLOW=" not in out, True)
    out, left = enough_gate("", "dirty", 0, mode="github", entry=True, skippable=False)
    check("entry-own-session-not-skipped", "RC=1" in out and "the step's own session" in out, True)
    check("entry-own-session-no-quota-wait", "QUOTA" not in out, True)
    # The search ended: no pass, and what it left open is open — the pull
    # request's word does not count the review's own threads.
    # run_step counts them once and hands the count over: the gate reads
    # none itself, and a count it could not read opens the session.
    out, left = enough_gate("now", "unreviewed", 0, entry=True, known="0")
    check("entry-search-ended-no-pass", "REVIEWED" not in out and "ASKED" not in out and "RC=0" in out
          and "COUNTED" not in out, True)
    out, left = enough_gate("now", "unreviewed", 0, entry=True, known="3")
    check("entry-search-ended-open-to-session", "REVIEWED" not in out and "RC=1" in out
          and "leaves 3 finding(s) open" in out and "COUNTED" not in out, True)
    out, left = enough_gate("now", "unreviewed", 0, entry=True, known="?")
    check("entry-search-ended-uncounted-to-session", "RC=1" in out and "could not be counted" in out, True)
    # On the way in the pass runs before any wait for checks still running.
    out, left = enough_gate("", "pending", 2, entry=True)
    check("entry-pass-before-pending-wait", "REVIEWED" in out and "RC=1" in out
          and "leaves 2 finding(s) open" in out, True)
    # A later entry writes no ways: the one it came by is written already.
    # At the session already — a fresh session for the next round, its id
    # cleared, included — or past step 4: no way written.
    for sk in (True, False):
        out, left = enough_gate("", "clean", 2, entry="quiet", skippable=sk)
        check("entry-at-session-writes-no-edges-%s" % sk, "RC=1" in out and "EDGE" not in out, True)
    # Where the feature stands by its history: before step 4, left in the
    # gate (its ways go on from there), or at the session (none written).
    def place_of(ways):
        pw = os.path.join(tmp, "place-wt")
        os.makedirs(os.path.join(pw, ".sclaude", "local", "feature"), exist_ok=True)
        with open(os.path.join(pw, ".sclaude", "local", "feature", "history.jsonl"), "w") as fh:
            for w in ways:
                fh.write(json.dumps({"at": "2026-01-01T00:00:00+00:00", "what": "edge", "op": w}) + "\n")
        body = 'source "%s/core/state.sh"\n%s\nreview_entry_place "%s"\n' % (
            LIB, functions(["review_entry_place"]), pw)
        return subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=30).stdout.strip()
    check("entry-place-out", [place_of([]), place_of(["pr_check review_run"]),
                              place_of(["pr_check review_close"]),
                              place_of(["pr_check review_run", "f_log f_empty"])], ["out"] * 4)
    check("entry-place-left-in-gate", [place_of(["pr_check review_run", "review_run review_close"]),
                                       place_of(["review_close review_run"]),
                                       place_of(["review_close review", "review review_run"])], ["gate"] * 3)
    check("entry-place-session", [place_of(["review_run review_close", "review_close review"]),
                                  place_of(["review_close preview", "preview review"])], ["session"] * 2)
    # Sent back past step 4 by a way no code writes into the session.
    check("entry-place-later", [place_of(["review_run review_close", "review_close preview"]),
                                place_of(["review_run review_close", "review_close preview", "preview in_qa",
                                          "hold_ways rollback"])], ["later"] * 2)
    # The review in Actions handed back before it finished, nothing else open
    # (UNFINISHED_TITLE): no session. It runs again once by itself on a head;
    # when that does not finish either, going on unreviewed is the person's
    # word, and a "no" runs it again. The fake answers "unfinished" for ever.
    mark = os.path.join(tmp, "enough-wt", ".sclaude", "local", "feature", "review-unfinished.head")
    rerun = 'review_unfinished_rerun() { echo RERUN; return 0; }'
    for entry in (True, False):
        if os.path.exists(mark):
            os.remove(mark)
        out, left = enough_gate("", "unfinished", 0, mode="github", entry=entry, answers=("y",), stubs=rerun)
        tag = "entry" if entry else "close"
        check("unfinished-reruns-once-%s" % tag, out.count("RERUN"), 1)
        check("unfinished-then-asks-%s" % tag, "ASKED: Go on with this head unreviewed?" in out
              and "this head is unreviewed" in out, True)
        check("unfinished-yes-closes-%s" % tag, "RC=0" in out and "RUN_STEP" not in out, True)
        check("unfinished-no-session-%s" % tag, "EDGE review_close review " not in out, True)
        check("unfinished-rerun-edge-%s" % tag, "EDGE review_close review_run the review did not finish" in out, True)
    os.remove(mark)
    out, left = enough_gate("", "unfinished", 0, mode="github", entry=True, answers=("y",), stubs=rerun)
    check("unfinished-entry-word-set", "WORD=unfinished" in out, True)
    # Gone on with unreviewed on the way in: the close that follows does not
    # ask again on that head.
    out, left = enough_gate("", "unfinished", 0, mode="github", stubs=rerun)
    check("unfinished-go-on-not-asked-twice", "ASKED" not in out and "RERUN" not in out and "RC=0" in out, True)
    # Taken once: a later close on the same head asks again.
    with open(mark) as fh:
        check("unfinished-go-on-taken-once", fh.read().strip().endswith("go-on"), False)
    out, left = enough_gate("", "unfinished", 0, mode="github", answers=("y",), stubs=rerun)
    check("unfinished-later-close-asks", "ASKED: Go on with this head unreviewed?" in out, True)
    # A yes on the way out leaves no go-on behind.
    with open(mark) as fh:
        check("unfinished-close-yes-no-go-on", fh.read().strip().endswith("go-on"), False)
    # Already run again on this head: asked at once, and "n" runs it again —
    # here once, the second rerun failing to start, which leaves it open.
    once = os.path.join(tmp, "unfinished-once")
    out, left = enough_gate("", "unfinished", 0, mode="github", answers=("n", "n"), stubs=(
        'review_unfinished_rerun() { echo RERUN; [[ -f %s ]] && return 1; : > %s; }' % (once, once)))
    check("unfinished-no-reruns", out.count("RERUN") == 2 and out.count("ASKED") == 2, True)
    check("unfinished-rerun-unstarted-left-open", "RC=1" in out and "could not be started again" in out, True)
    # Left open on the way in: the step stops rather than open a session that
    # would find nothing to fix, and a quiet entry writes no way back.
    for quiet in (False, True):
        if os.path.exists(once):
            os.remove(once)
        out, left = enough_gate("", "unfinished", 0, mode="github", entry="quiet" if quiet else True,
                                answers=("n", "n"), stubs=(
            'review_unfinished_rerun() { echo RERUN; [[ -f %s ]] && return 1; : > %s; }' % (once, once)))
        tag = "quiet" if quiet else "entry"
        check("unfinished-left-open-stops-%s" % tag, "RC=1" in out and "WORD=stopped" in out, True)
        check("unfinished-left-open-edges-%s" % tag, ("EDGE review_close review " in out), not quiet)
    # Nothing to run again (no review run named): asked straight away.
    os.remove(mark)
    out, left = enough_gate("", "unfinished", 0, mode="github", answers=("y",),
                            stubs='review_unfinished_rerun() { return 1; }')
    check("unfinished-no-run-asks", "ASKED: Go on with this head unreviewed?" in out and "RC=0" in out, True)
    out, left = enough_gate("", "clean", "failed", entry=True)
    check("entry-failed-pass-to-session", "RC=1" in out and "ASKED" not in out, True)
    # Locally, once the search ended, the session's fixes are checked only on
    # the person's word: asked first, reviewed on a yes, and what is still
    # open then goes to a session again.
    for said in ("now", "pass"):
        out, left = enough_gate(said, "open: 3 review thread(s) open", 2, answers=("1",))
        check("asked-before-check-%s" % said, "Check the fixes" in out and "ASKED: Choose 1-3" in out, True)
        check("checked-on-yes-%s" % said, "REVIEWED" in out, True)
        check("open-goes-to-session-%s" % said, "RUN_STEP review" in out and "RC=1" in out, True)
    # No check, no close: left open, nothing reviewed — one question, not two.
    out, left = enough_gate("now", "open: 3 review thread(s) open", 2, answers=("3",))
    check("one-question", out.count("ASKED"), 1)
    check("no-check-no-review", "REVIEWED" not in out and "RC=1" in out, True)
    # No check, but close: step 4 closes with the threads as they are.
    out, left = enough_gate("now", "open: 3 review thread(s) open", 2, answers=("2",))
    check("no-check-closes", "REVIEWED" not in out and "RC=0" in out, True)
    check("no-check-left-open", left["steps"]["review"].get("left_open"), 3)
    # A head reviewed already is not asked about.
    out, left = enough_gate("now", "ok", 0, done=True)
    check("done-not-asked", "Check the fixes" not in out and "RC=0" in out, True)
    # Without the word: reviewed at once, as before.
    out, left = enough_gate("", "open: 3 review thread(s) open", 2)
    check("unsaid-reviewed", "REVIEWED" in out and "Check the fixes" not in out, True)
    out, left = enough_gate("pass", "ok", 0, answers=("1",))
    check("nothing-open-closes", "RC=0" in out, True)
    # A pass that did not run: "no" reviews it again rather than leaving.
    out, left = enough_gate("", "open: 3 review thread(s) open", "failed", answers=("n", "y"))
    check("failed-no-reviews-again", out.count("REVIEWED"), 2)
    check("failed-asked-twice", out.count("ASKED: Go on with this head unreviewed"), 2)
    # Going on by itself ([g]): nothing asked after the review — the fixes
    # checked, what is open sent back to a session, a failed pass run again
    # ten times before the question.
    out, left = enough_gate("now", "open: 3 review thread(s) open", 2, go_on=True)
    check("go-on-checks-unasked", "REVIEWED" in out and "Choose 1-3" not in out, True)
    check("go-on-back-to-session", "RUN_STEP review" in out and "ASKED" not in out and "RC=1" in out, True)
    check("go-on-round-counted", left["steps"]["review"].get("go_on_rounds"), 1)
    # At its ceiling the box comes off and the person is asked again.
    out, left = enough_gate("now", "open: 3 review thread(s) open", 2, go_on=30)
    check("go-on-ceiling-asks", "ASKED: Back to a review session" in out and "RUN_STEP" not in out, True)
    # Off for this step 4 only: the box is left as the person set it.
    check("go-on-ceiling-this-step", (left["steps"]["review"].get("go_on"),
                                      left["steps"]["review"].get("go_on_ceiling")), (True, True))
    # Back to a session unasked, [g] or not: the person ends the rounds with
    # the review's keys ([s], [n], [r]), not with an answer here. A session
    # sclaude closed is reopened the way review_reopen picks.
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, go_on=True, auto=True)
    check("auto-closed-go-on-unasked", "REOPEN" in out and "ASKED" not in out, True)
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, auto=True)
    check("auto-closed-unasked-without-go-on",
          "REOPEN" in out and "ASKED" not in out and "RUN_STEP" not in out and "RC=1" in out, True)
    # The wait ran past its maximum, and the look after the last poll found
    # the review finished with threads open: they go to a session, not
    # dropped as "nothing to fix until it has finished".
    out, left = enough_gate("", ["pending", "open: 3 review thread(s) open"], 2, auto=True,
                            stubs='REVIEW_WAIT_MAX=1\npoll_pause() { SECONDS=$((SECONDS + 2)); }\nreview_reopen() { echo "REOPEN ran_out=$5."; }')
    check("auto-closed-finished-after-the-wait", "REOPEN ran_out=." in out, True)
    out, left = enough_gate("", "pending", 2, auto=True,
                            stubs='REVIEW_WAIT_MAX=1\npoll_pause() { SECONDS=$((SECONDS + 2)); }\nreview_reopen() { echo "REOPEN ran_out=$5."; }')
    check("auto-closed-wait-ran-out", "REOPEN ran_out=1." in out, True)
    out, left = enough_gate("", "open: 3 review thread(s) open", 2)
    check("unasked-without-go-on",
          "RUN_STEP review" in out and "ASKED" not in out, True)
    # Left by the person (/exit) with [g] off: held there, nothing asked.
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, exited=True)
    check("exit-holds-the-rounds",
          "RUN_STEP" not in out and "ASKED" not in out and "Come back with" in out and "RC=1" in out, True)
    # With [g] ticked the person is away: the rounds go on.
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, exited=True, go_on=True)
    check("exit-with-go-on-goes-on", "RUN_STEP review" in out and "RC=1" in out, True)
    # Only at [g]'s ceiling a no holds the rounds.
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, answers=("n", "n"), go_on=30, auto=True)
    check("ceiling-no-holds", "REOPEN" not in out and "RUN_STEP" not in out and "RC=1" in out, True)
    out, left = enough_gate("", "open: 3 review thread(s) open", "failed", answers=("y",), go_on=True)
    check("go-on-retries", out.count("REVIEWED"), 11)
    check("go-on-asks-after-retries", out.count("ASKED: Go on with this head unreviewed"), 1)
    # The question carries why the pass failed and nothing printed before
    # it: the context is dropped, the reason (left by local_review in a
    # file, its subshell's) said here alone, then the question.
    why_stub = ('local_review() { echo REVIEWED >&2; [[ -f %s/done ]] && { echo 0; return 0; }; : > %s/done; '
                'echo "⚠️ pass 1 refused twice: no count" > "$(local_review_file "$1" -why)"; return 1; }'
                % (tmp, tmp))
    for f in ("done",):
        if os.path.exists(os.path.join(tmp, f)):
            os.remove(os.path.join(tmp, f))
    out, left = enough_gate("", "open: 3 review thread(s) open", "failed", answers=("n",), stubs=why_stub)
    forgot, here, asked = (out.find("FORGOT"), out.find("HERE:   ⚠️ pass 1 refused twice"),
                           out.find("ASKED: Go on with this head unreviewed"))
    check("failed-question-carries-why", 0 <= forgot < here < asked, True)
    # Claude's usage limit: no question, no counted retry — the gate waits
    # for the reset (review_limit_wait) and reviews again by itself.
    os.remove(os.path.join(tmp, "done"))
    limit_stub = ('local_review() { echo REVIEWED >&2; [[ -f %s/done ]] && { echo 0; return 0; }; : > %s/done; '
                  'echo 0 > "$(local_review_file "$1" -limit)"; return 1; }\n'
                  'review_limit_wait() { echo "WAIT $2 $3"; }' % (tmp, tmp))
    out, left = enough_gate("", "open: 3 review thread(s) open", "failed", stubs=limit_stub)
    check("limit-waits-not-asks", ("ASKED" in out, "WAIT 0 x" in out, out.count("REVIEWED")),
          (False, True, 2))
    os.remove(os.path.join(tmp, "done"))

    # In Actions: only threads posted after the session began are left open.
    out, left = enough_gate("pass", "open: 2 review thread(s) open", 0, mode="github", split="0 2")
    check("github-new-left", "RC=0" in out and "ASKED" not in out, True)
    check("github-new-left-count", left["steps"]["review"].get("left_open"), 2)
    out, left = enough_gate("pass", "open: 3 review thread(s) open", 0, mode="github", split="1 2")
    check("github-unsettled-to-session", "ASKED" not in out and "RUN_STEP review" in out and "RC=1" in out, True)
    out, left = enough_gate("", "open: 3 review thread(s) open", 2, mode="github", split="1 2")
    check("open-findings-left-to-the-table", "Step 4 is not done" not in out, True)
    # No report on this head showed them: printed now (REVIEW_REPORTED).
    check("unshown-findings-get-the-report", "REPORT" in out, True)
    # Closing with nothing open after a report was shown on this head: the
    # table ends on the last run, not on its row of waits, and the same table
    # is not printed again (UNLESS carries what was shown). A gate that
    # closes at once with nothing shown, or one shown on another head (another
    # feature or pull request), prints nothing.
    head = lambda: subprocess.run(["git", "rev-parse", "HEAD"], cwd=os.path.join(tmp, "enough-wt"),
                                  capture_output=True, text=True).stdout.strip()
    enough_gate("", "ok", 0, mode="github")
    mine = os.path.join(tmp, "enough-wt") + "#143"
    out, left = enough_gate("", "ok", 0, mode="github", stubs='state_get() { echo 143; }; '
                            'REVIEW_REPORTED="%s open: rounds:3/4"; REVIEW_REPORTED_FOR="%s"' % (head(), mine))
    check("close-ends-on-the-table", "REPORT unless=open: rounds:3/4" in out and "RC=0" in out, True)
    # Shown on an earlier head of this pull request (the last report on this
    # one could not read the threads): printed, with nothing to compare.
    out, left = enough_gate("", "ok", 0, mode="github", stubs='state_get() { echo 143; }; '
                            'REVIEW_REPORTED="0000000 open: rounds:3/4"; REVIEW_REPORTED_FOR="%s"' % mine)
    check("close-earlier-head-ends-on-the-table", "REPORT unless=" in out and "unless=open" not in out, True)
    out, left = enough_gate("", "ok", 0, mode="github", stubs='state_get() { echo 143; }; '
                            'REVIEW_REPORTED="%s open: rounds:3/4"; REVIEW_REPORTED_FOR="/other#143"' % head())
    check("close-other-feature-quiet", "REPORT" not in out and "RC=0" in out, True)
    # What the cases above stub is what review_report records, and only for a
    # report that showed something (the shown file is empty otherwise).
    check("reported-for-recorded-with-the-report",
          '[[ -s "$shown" ]] && REVIEW_REPORTED="$(git -C "$wt" rev-parse HEAD 2>/dev/null) $(cat "$shown")" \\\n'
          '    && REVIEW_REPORTED_FOR="$wt#$pr"' in RUN
          and '"${REVIEW_REPORTED_FOR:-}" == "$1#$pr"' in RUN, True)
    # Nothing shown before, but the gate waited for the run: printed too.
    out, left = enough_gate("", ["pending", "ok"], 0, mode="github")
    check("close-after-wait-ends-on-the-table", "REPORT" in out and "RC=0" in out, True)
    # The search ended and the waited-for run left new threads: the step
    # closes on them, after the table.
    out, left = enough_gate("pass", ["pending", "open: 2 review thread(s) open"], 0, mode="github", split="0 2")
    check("enough-close-ends-on-the-table",
          "REPORT" in out and out.index("REPORT") < out.index("you ended the search") and "RC=0" in out, True)
    out, left = enough_gate("", "ok", 0, mode="github")
    check("close-unshown-quiet", "REPORT" not in out and "RC=0" in out, True)
    # bin/sclaude runs under set -u: unset before any report in the process.
    unshown = RUN[RUN.index("review_report_unshown() {"):]
    unshown = unshown[:unshown.index("\n}\n")]
    check("reported-read-with-a-default", 'local reported="${REVIEW_REPORTED:-}"' in unshown
          and "${REVIEW_REPORTED%%" not in unshown, True)
    # The table after a pass goes to the terminal only: the pass's own line
    # in the topic says what is open.
    gate_pass = RUN[RUN.index("review_close_pass() {"):]
    gate_pass = gate_pass[:gate_pass.index("\n}\n")]
    many = gate_pass[gate_pass.index('elif [[ "$count" -gt 0 ]]'):]
    check("open-pass-table-not-to-the-topic",
          'REVIEW_REPORT_QUIET=1 review_report "$wt" "$slug"' in many[:1500], True)
    # A pass that leaves nothing open ends on the table, but not on one the
    # pass into step 4 printed on this head just now.
    zero = gate_pass[gate_pass.index('elif [[ "$count" -eq 0 ]]; then'):]
    zero = zero[:zero.index('elif [[ "$count" -gt 0 ]]')]
    check("nothing-open-table-unless-shown", "review_report_unshown" in zero and "review_report " not in zero, True)
    check("nothing-open-table-not-to-the-topic", 'REVIEW_REPORT_QUIET=1 review_report_unshown' in zero, True)
    # A session's end leaves the round's table to the pass on its push, and
    # owes it when the gate ends without one.
    ended = open(os.path.join(LIB, "cycle", "run.sh")).read()
    ended = ended[ended.index("session_ended() {"):]
    ended = ended[:ended.index("\n}\n")]
    check("session-end-leaves-the-table-to-the-pass",
          ('[[ "$said_key" != later && "$(project_review_mode "$wt")" == local ]] && ! local_review_done "$wt"'
           in ended, "REVIEW_REPORT_OWED=1" in ended), (True, True))
    close = RUN[RUN.index("review_close_report() {"):]
    close = close[:close.index("\n}\n")]
    check("owed-table-printed-at-the-close", '-n "${REVIEW_REPORT_OWED:-}"' in close, True)
    check("owed-table-printed-when-held-by-other-than-findings",
          '[[ "$gate_reported" -eq 0 && -n "${REVIEW_REPORT_OWED:-}" ]] && review_report_unshown' in gate, True)
    report = RUN[RUN.index("\nreview_report() {"):]
    report = report[:report.index("\n}\n")]
    check("a-shown-report-pays-what-was-owed",
          ('REVIEW_REPORTED_FOR="$wt#$pr" && REVIEW_REPORT_OWED=""' in report,
           'REVIEW_REPORT_OWED=""' in report.split("SCLAUDE_REPORT_BRIEF")[0]), (True, False))
    # Every way out of step 4's gate in after_step, failed or passed, is
    # followed by the owed table.
    gate_calls = re.findall(r'! review_close_gate "\$wt" "\$slug" "\$\{pr:-\}"; then\n(.*)\n(.*)\n(.*)\n(.*)\n',
                            open(os.path.join(LIB, "cycle", "run.sh")).read())
    check("the-gate-pays-what-it-left-owed-on-every-way-out",
          [(a.strip(), b.strip(), c.strip(), d.strip()) for a, b, c, d in gate_calls],
          [('review_owed_table "$wt" "$slug"', "return 0", "fi", 'review_owed_table "$wt" "$slug"')] * 2)
    out, left = enough_gate("now", "open: red: build", 0, mode="github")
    check("github-red-to-session", "ASKED" not in out and "RUN_STEP review" in out, True)
    check("github-red-word-kept", left["steps"]["review"].get("enough"), "now")
    check("red-check-said", "Step 4 is not done — red: build." in out, True)
    # The question at [g]'s ceiling carries, on the phone, why step 4 is open.
    check("ceiling-question-has-its-context",
          'ask_note "Step 4 is not done — ${word#open: }."' in gate, True)

    # --- [g] holds the friction review; before the retro every owed one runs --
    def held(go_on, call, fails=False, log=True, extra=None):
        wt = tempfile.mkdtemp()
        feat = os.path.join(wt, ".sclaude", "local", "feature")
        os.makedirs(feat)
        st = os.path.join(feat, "state.json")
        data = {"step": "review", "steps": {"review": {"go_on": True} if go_on else {}}}
        data.update(extra or {})
        with open(st, "w") as fh:
            json.dump(data, fh)
        if log:
            with open(os.path.join(feat, "friction.log"), "w") as fh:
                fh.write("2026-10-31T01:00:00 code hook a refusal\n  its reason\n"
                     "2026-10-31T01:05:00 code hook another\n")
        body = 'source "%s/core/state.sh"\nsource "%s/review/local_review.sh"\n' % (LIB, LIB)
        body += functions(["friction_hold", "friction_before_retro", "friction_owed_clear"])
        body += ('info() { echo "$*"; }\nwarn() { echo "$*"; }\nask_feed() { echo "FEED $2"; }\n'
                 # As the real one: the review closed, and the log read and
                 # moved unless it resumes an open review (its own batch).
                 'run_friction() { echo "FRICTION $3"; [[ %d -eq 1 ]] && return 1\n'
                 '  local st="$1/.sclaude/local/feature/state.json"\n'
                 '  if [[ -z "$(state_get "$st" "friction.$3.session" || true)" ]]; then\n'
                 '    rm -f "$1/.sclaude/local/feature/friction.log"; state_set "$st" steps.review.friction_held null\n'
                 '  fi\n'
                 '  state_set "$1/.sclaude/local/feature/state.json" "friction.$3.done" true; }\n'
                 '%s; echo "RC=$?"\n') % (1 if fails else 0, call.replace("WT", wt))
        # A terminal of its own: the review before the retro needs one.
        # Read while it runs and before the terminal's last end closes:
        # macOS drops what was never read once it does, Linux keeps it.
        master, slave = pty.openpty()
        proc = subprocess.Popen(["bash", "-c", body], stdin=slave, stdout=slave, stderr=slave)
        seen = b""
        deadline = time.time() + 30
        while time.time() < deadline:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            seen += chunk
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        os.close(slave)
        os.close(master)
        with open(st) as fh:
            return seen.decode(errors="replace"), json.load(fh)["steps"]["review"]
    out, left = held(True, "friction_hold WT review-3 review")
    check("friction-held", "RC=0" in out and left.get("friction_held") == "review-3", True)
    check("friction-held-told", "FEED Friction review held for you" in out and "2 entries kept" in out, True)
    out, left = held(False, "friction_hold WT review-3 review")
    check("friction-not-held-unticked", "RC=1" in out and "friction_held" not in left, True)
    out, left = held(True, "friction_hold WT code-1 code", extra={"step": "code"})
    check("friction-not-held-other-step", "RC=1" in out, True)
    # Any friction review while the feature is at step 4: a sync's too.
    out, left = held(True, "friction_hold WT sync-1 sync")
    check("friction-held-sync-in-step-4", "RC=0" in out and left.get("friction_held") == "sync-1", True)
    # Asked for by hand, never held.
    out, left = held(True, "FRICTION_NO_HOLD=1 friction_hold WT review-3 review")
    check("friction-not-held-by-hand", "RC=1" in out, True)
    out, left = held(True, "friction_hold WT review-3 review; friction_before_retro WT feat")
    check("friction-read-before-retro", "FRICTION review-3" in out and left.get("friction_held") is None, True)
    # [g] still ticked does not hold the review run there, and stays the
    # person's: untouched.
    check("friction-check-keeps-go-on", left.get("go_on"), True)

    # A review that reads the log settles every key [g] held, and an unread-N.
    wt = tempfile.mkdtemp()
    st = os.path.join(wt, "state.json")
    with open(st, "w") as fh:
        json.dump({"friction_owed": "unread-1", "friction_owed_told": "unread-1",
                   "steps": {"review": {"friction_held": "review-3"}},
                   "friction": {"review-2": {"held": True}, "review-3": {"held": True}}}, fh)
    subprocess.run(["bash", "-c", 'source "%s/core/state.sh"\n%s\nfriction_log_read "%s" review-4'
                    % (LIB, functions(["friction_log_read"]), st)], timeout=30)
    with open(st) as fh:
        got = json.load(fh)
    check("friction-read-settles-held", (got["steps"]["review"].get("friction_held"),
                                         got["friction"]["review-2"].get("read_in"),
                                         got["friction"]["review-3"].get("held"),
                                         got.get("friction_owed")), (None, "review-4", None, None))
    def owed_after(owed, key, held=None):
        with open(st, "w") as fh:
            json.dump({"friction_owed": owed, "steps": {"review": {"friction_held": held} if held else {}},
                       "friction": {held: {"held": True}} if held else {}}, fh)
        subprocess.run(["bash", "-c", 'source "%s/core/state.sh"\n%s\nfriction_log_read "%s" %s'
                        % (LIB, functions(["friction_log_read"]), st, key)], timeout=30)
        with open(st) as fh:
            return json.load(fh).get("friction_owed")
    # The key running now stays owed until its own end; a held one read
    # under another key does not.
    check("friction-owed-running-kept", owed_after("unread-1", "unread-1"), "unread-1")
    check("friction-owed-held-settled", owed_after("review-3", "sync-2", held="review-3"), None)

    # --- [g]'s three states: the person's word, else the project's sleep_mode --
    def go_on(said, mode, call):
        wt = tempfile.mkdtemp()
        os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"))
        st = os.path.join(wt, ".sclaude", "local", "feature", "state.json")
        with open(st, "w") as fh:
            json.dump({"steps": {"review": {} if said is None else {"go_on": said}}}, fh)
        body = ('source "%s/core/state.sh"\nsource "%s/review/local_review.sh"\nINSTRUMENTS=/nonexistent\n'
                'project_sleep_mode() { echo %s; }\n%s\n') % (LIB, LIB, mode, call.replace("WT", wt))
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=30).stdout
        with open(st) as fh:
            return out.strip(), json.load(fh)["steps"]["review"].get("go_on")
    on = 'review_go_on WT && echo ON || echo OFF'
    check("go-on-setting-on", go_on(None, "on", on)[0], "ON")
    check("go-on-setting-off", go_on(None, "off", on)[0], "OFF")
    check("go-on-auto-no-night", go_on(None, "auto", on)[0], "OFF")
    check("go-on-person-off-beats-setting", go_on(False, "on", on)[0], "OFF")
    check("go-on-person-on-beats-setting", go_on(True, "off", on)[0], "ON")
    check("go-on-box-says-why", go_on(None, "on", "review_go_box WT")[0], "auto ☑ (sleep_mode)")
    check("go-on-box-auto-off", go_on(None, "off", "review_go_box WT")[0], "auto ☐")
    check("go-on-box-on", go_on(True, "off", "review_go_box WT")[0], "☑")
    # g goes round auto → on → off → auto, by the state kept, whatever the
    # setting makes of auto.
    check("go-on-toggle-auto-to-on", go_on(None, "on", "review_go_on_toggle WT")[1], True)
    check("go-on-toggle-on-to-off", go_on(True, "on", "review_go_on_toggle WT")[1], False)
    check("go-on-toggle-off-to-auto", go_on(False, "on", "review_go_on_toggle WT")[1], None)
    # At the ceiling: off and drawn so, whatever the box; a press ticks it.
    capped = 'state_set WT/.sclaude/local/feature/state.json steps.review.go_on_ceiling true; '
    check("go-on-ceiling-off", go_on(True, "on", capped + on)[0], "OFF")
    check("go-on-ceiling-drawn", go_on(None, "on", capped + "review_go_box WT")[0], "☐ (30 rounds)")
    check("go-on-ceiling-press-ticks", go_on(None, "on", capped + "review_go_on_toggle WT; " + on)[0], "ON")
    out, left = held(True, "friction_hold WT review-3 review >/dev/null; friction_before_retro WT feat",
                     fails=True)
    check("friction-unread-holds-retro", "RC=1" in out and left.get("friction_held") == "review-3", True)
    # Without [g] too: a log no review read, and a review left open.
    out, left = held(False, "friction_before_retro WT feat")
    check("friction-unread-log-read", "FRICTION unread-1" in out and "RC=0" in out, True)
    out, left = held(False, "friction_before_retro WT feat", log=False,
                     extra={"friction": {"code-2": {"session": "s", "done": False}}})
    check("friction-open-resumed", "FRICTION code-2" in out, True)
    out, left = held(False, "friction_before_retro WT feat", log=False)
    check("friction-nothing-owed", "FRICTION" not in out and "RC=0" in out, True)
    # A review left open reads only its own batch: the held log is read after it.
    out, left = held(False, "friction_before_retro WT feat",
                     extra={"friction": {"code-2": {"session": "s", "done": False}},
                            "steps": {"review": {"friction_held": "review-5"}}})
    check("friction-open-then-held", ("FRICTION code-2" in out, "FRICTION review-5" in out, "RC=0" in out),
          (True, True, True))
    # A held key whose log a later review read owes nothing: no review for it.
    out, left = held(False, "friction_before_retro WT feat", log=False,
                     extra={"steps": {"review": {"friction_held": "review-5"}}})
    check("friction-held-already-read", "FRICTION" not in out and left.get("friction_held") is None, True)

    # --- rounds fed by their own fixes are said, once, and not asked --------
    def stuck_say(review, pr=7):
        wt = tempfile.mkdtemp()
        os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
        st = os.path.join(wt, ".sclaude/local/feature/state.json")
        review = dict({"stuck_pr": 7}, **review)
        with open(st, "w") as fh:
            json.dump({"pr": pr, "steps": {"review": review}}, fh)
        body = 'source "%s/core/state.sh"\nsource "%s/review/local_review.sh"\n' % (LIB, LIB)
        body += functions(["review_stuck_say"])
        body += ('\nLIB="%s"\nwarn() { echo "WARN $*"; }\nask_feed() { echo "FEED $2"; }\nask_note() { :; }\n'
                 'ask() { echo "ASKED"; }\n'
                 'review_stuck_say "%s"; review_stuck_say "%s"\n') % (LIB, wt, wt)
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=30,
                             stdin=subprocess.DEVNULL).stdout
        shutil.rmtree(wt, ignore_errors=True)
        return out

    out = stuck_say({"stuck": "The fixes are feeding the review."})
    check("stuck-said-once", out.count("The review's report"), 1)
    check("stuck-not-asked", "ASKED" in out, False)
    check("stuck-names-the-keys", "[s]" in out and "⏭" in out, True)
    # Said to the topic alone: the terminal has the red verdict and [s].
    check("stuck-not-in-the-terminal", "WARN" in out, False)
    check("not-stuck-not-said", stuck_say({"stuck": ""}).strip(), "")
    check("ended-search-not-said", stuck_say({"stuck": "The fixes are feeding the review.", "enough": "now"}).strip(), "")
    # Once per pull request: a feature reopened after its merge goes on under
    # a new one, and the merged one's verdict and its warning are not its.
    check("said-again-for-a-new-pr", stuck_say({"stuck": "The fixes are feeding the review.", "stuck_pr": 9,
                                                "stuck_said": 7}, pr=9).count("The review's report"), 1)
    check("old-pr-verdict-not-said", stuck_say({"stuck": "The fixes are feeding the review."}, pr=9).strip(), "")
    # A state from before the keying: a verdict with no number is the current
    # pull request's, and a `true` was said for it.
    check("unkeyed-verdict-said", stuck_say({"stuck": "The fixes are feeding the review.", "stuck_pr": None})
          .count("The review's report"), 1)
    check("unkeyed-said-not-again", stuck_say({"stuck": "The fixes are feeding the review.", "stuck_pr": None,
                                               "stuck_said": True}).strip(), "")

    # --- step 4 closes only once the review is done with the head -------------
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()

    UNPUSHED = pc.unpushed

    def close(view, threads_open=0, cwd=ROOT):
        def gh(args, cwd=None):
            if args[:2] == ["pr", "view"]:
                return view
            if args[:2] == ["api", "graphql"]:
                nodes = [thread(False, "x.ts", "open")] * threads_open
                return {"data": {"repository": {"pullRequest": {"reviewThreads": {
                    "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}}
            return None
        pc.gh_json = gh
        # Against this repository the answer would depend on whether its own
        # commits are pushed yet; the unpushed cases use a tree of their own.
        pc.unpushed = UNPUSHED if cwd != ROOT else (lambda where, view: 0)
        return pc.close_state(cwd, "143", "o/r")

    green = [{"name": "checks", "status": "COMPLETED", "conclusion": "SUCCESS"},
             {"name": pc.FINDINGS_CHECK, "status": "COMPLETED", "conclusion": "SUCCESS"}]
    base = {"headRefOid": head, "state": "OPEN", "createdAt": "2020-01-01T00:00:00Z"}
    check("close-ok", close(dict(base, statusCheckRollup=green)), "ok")
    check("close-pending",
          close(dict(base, statusCheckRollup=green + [{"name": REVIEW_JOB, "workflowName": "Claude Code Review", "status": "IN_PROGRESS"}])),
          "pending")
    red = [green[0], {"name": pc.FINDINGS_CHECK, "status": "COMPLETED", "conclusion": "FAILURE"}]
    check("close-open", close(dict(base, statusCheckRollup=red), threads_open=6),
          "open: red: %s; 6 review thread(s) open" % pc.FINDINGS_CHECK)
    check("close-threads-alone", close(dict(base, statusCheckRollup=green), threads_open=1),
          "open: 1 review thread(s) open")
    # Commits here on no remote hold the step; a pull request whose head is
    # merely different — moved ahead by GitHub's "Update branch" — does not.
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "c")
    check("close-unpushed", close(dict(base, statusCheckRollup=green), cwd=repo),
          "open: 1 commit(s) here are not pushed, so the pull request does not carry them")
    git("update-ref", "refs/remotes/origin/b", "HEAD")
    check("close-head-ahead-is-fine",
          close(dict(base, headRefOid="0" * 40, statusCheckRollup=green), cwd=repo), "ok")
    # Pushed, and GitHub still names the commit before as the head, with its
    # green checks: wait, not close. A friction push after the last round was
    # closed on in under a minute, and its review's threads were left behind.
    older = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo,
                           capture_output=True, text=True).stdout.strip()
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "friction")
    git("update-ref", "refs/remotes/origin/b", "HEAD")
    check("close-stale-head-waits",
          close(dict(base, headRefOid=older, statusCheckRollup=green), cwd=repo), "pending")
    RECENT = pc.recent
    pc.recent = lambda created, cwd: False
    check("close-stale-head-for-long-is-said",
          close(dict(base, headRefOid=older, statusCheckRollup=green), cwd=repo),
          "open: PR #143 still names %s as its head, behind this branch" % older[:8])
    pc.recent = RECENT
    # Neither holds the step, but each says why, not "ok".
    check("close-merged", close(dict(base, state="MERGED", statusCheckRollup=red), 3), "gone: merged")
    check("close-closed", close(dict(base, state="CLOSED", statusCheckRollup=red), 3), "gone: closed")
    check("close-unreadable", close(None), "unknown")

    a = RUN[RUN.index("\nafter_step() {"):]
    a = a[a.index("    review)"):]
    check("gate-before-regression",
          a.index("review_close_gate") < a.index("regression_gate"), True)
    # Once the regression's fixing session committed, nobody pushed, and
    # the pull request merged without the fix. After the gate, the fix is pushed
    # and the review is asked again.
    rg = a.index('regression_gate "$wt"')
    pf = a.index('regression_push_fix "$wt"')
    check("regression-fix-pushed-after-gate",
          rg < pf < a.index('review_close_gate "$wt"', pf), True)
    # And on the way into step 4's next session, before the local review,
    # which reads only what the pull request carries.
    r = RUN[RUN.index("\nrun_step() {"):]
    check("regression-fix-pushed-before-local-review",
          r.index('regression_push_fix "$wt"') < r.index('local_review "$wt" "$pr"'), True)
    push = functions(["regression_push_fix"])
    origin = os.path.join(tmp, "push-origin.git")
    clone = os.path.join(tmp, "push-clone")
    fakelib = os.path.join(tmp, "push-lib")
    os.makedirs(os.path.join(fakelib, "review"))
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "clone", "-q", origin, clone], check=True,
                   stderr=subprocess.DEVNULL)
    subprocess.run(git + ["-C", clone, "switch", "-q", "-c", "feat/x"], check=True)
    subprocess.run(git + ["-C", clone, "commit", "-q", "--allow-empty", "-m", "fix"],
                   check=True)

    def push_fix(ahead, pr="160", said=None):
        with open(os.path.join(fakelib, "review/pr_context.py"), "w") as fh:
            fh.write("print(%d)\n" % ahead)
        script = ('LIB="%s"; info() { echo "INFO $*"; }; warn() { echo "WARN $*"; }; deferred_reset_pending() { return 1; }\n%s\n'
                  'regression_push_fix "%s" "%s"; echo "rc=$?"'
                  % (fakelib, push, clone, pr))
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        if said is not None:
            said.extend(out.stdout.splitlines() + out.stderr.splitlines())
        return out.stdout.strip().splitlines()[-1]

    check("push-fix-nothing-ahead", push_fix(0), "rc=1")
    check("push-fix-no-pr", push_fix(1, pr="null"), "rc=1")
    check("push-fix-pushes", push_fix(1), "rc=0")
    # The project's pre-push hook speaks on every push; its words are kept
    # off the screen when the push goes through, and its tail said when not.
    hook = os.path.join(clone, ".git", "hooks", "pre-push")
    with open(hook, "w") as fh:
        fh.write("#!/bin/sh\nfor i in 1 2 3; do echo HOOK-PASS-$i; done\n[ -e \"$(dirname \"$0\")/refuse\" ] && { echo HOOK-REFUSED; exit 1; }\nexit 0\n")
    os.chmod(hook, 0o755)
    subprocess.run(git + ["-C", clone, "commit", "-q", "--allow-empty", "-m", "fix again"], check=True)
    said = []
    check("push-fix-hook-quiet", (push_fix(1, said=said),
                                  any("HOOK" in l for l in said)), ("rc=0", False))
    open(os.path.join(clone, ".git", "hooks", "refuse"), "w").close()
    subprocess.run(git + ["-C", clone, "commit", "-q", "--allow-empty", "-m", "fix once more"], check=True)
    script = ('LIB="%s"; info() { :; }; warn() { echo "WARN $*"; }; deferred_reset_pending() { return 1; }\n%s\n'
              'regression_push_fix "%s" "160"; echo "rc=$?"' % (fakelib, push, clone))
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout
    check("push-fix-hook-refusal-said", ("rc=2" in out, "HOOK-REFUSED" in out), (True, True))
    os.remove(os.path.join(clone, ".git", "hooks", "refuse"))
    os.remove(hook)
    subprocess.run(["git", "-C", clone, "push", "-q", "origin", "feat/x"], check=True)
    # sclaude's own bookkeeping is pushed as what it is, not as a fix.
    subprocess.run(git + ["-C", clone, "commit", "-q", "--allow-empty", "-m", "chore(sclaude): put off one"],
                   check=True)
    said = []
    check("push-fix-bookkeeping-pushed", push_fix(1, said=said), "rc=0")
    check("push-fix-bookkeeping-named-so",
          [l for l in said if "commit(s)" in l], ["INFO   sclaude's own bookkeeping is 1 commit(s) PR #160 does not carry — pushing feat/x."])
    check("push-fix-reached-origin",
          subprocess.run(["git", "-C", origin, "rev-parse", "-q", "--verify",
                          "refs/heads/feat/x"], capture_output=True).returncode, 0)
    shutil.rmtree(origin)
    check("push-fix-failed", push_fix(1), "rc=2")

    se = RUN[RUN.index("\nsession_ended() {"):]
    se = se[:se.index("\n}\n")]
    check("session-ended-reads-pr-and-issue",
          'pr="$(state_get "$state" pr' in se and 'issue="$(state_get "$state" issue' in se, True)
finally:
    for p in stand_ins:
        p.kill()
    shutil.rmtree(tmp, ignore_errors=True)

# Kept for its next round, the session's tab line says why, once: no line of
# its own before it saying "the same session" again; in place, that line
# stays, there being no tab line.
PANE = open(os.path.join(LIB, "core", "pane.sh"), encoding="utf-8").read()
check("kept-reason-on-the-tab-line",
      ('PANE_RESUME_WHY="context $((tokens / 1000))k' in RUN, "pane_available 2>/dev/null \\\n" in RUN,
       'which+=": $PANE_RESUME_WHY"' in PANE, 'PANE_RESUME_WHY=""' in PANE),
      (True, True, True, True))
# What follows the review is said once, by remind_prod, with the issue.
CYCLE = open(os.path.join(LIB, "cycle", "run.sh"), encoding="utf-8").read()
DEPLOY = open(os.path.join(LIB, "ship", "deploy.sh"), encoding="utf-8").read()
# "Step done" goes to the topic only when the step closes: not for a part
# built, nor for a review block read before the last; the review's after
# blocks_next, which tells the seams' close, so that it comes last.
_after = CYCLE[CYCLE.index("\nafter_step() {"):]
_after = _after[:_after.index("\n}\n")]
_done = 'ask_feed say "$(phase_line done step "$step")"'
_first = _after.index(_done)
check("step-done-not-for-a-part-or-a-block",
      ('[[ "$step" != review ]] && ! { [[ "$step" == code ]] && parts_building "$state"; }' in _after[_first - 300:_first],
       _after.index('blocks_next "$wt" "$slug"') < _after.index('[[ "$step" == review ]] && ' + _done)),
      (True, True))
check("next-said-once", ("Next: the preview" in CYCLE, "$next${issue:+ on issue #$issue}" in DEPLOY), (False, True))
# Past a green preview of this head, the plan starts at QA, not at the
# preview the run is about to say it skips.
check("next-past-green-preview", 'next="QA" green=' in DEPLOY and "deploy_unchanged" in DEPLOY[DEPLOY.find('local next='):DEPLOY.find('green=" (')], True)

# The polish round starts where step 2's last session ended, after its own
# /simplify over the whole change (review_polish_mark): nothing since, no
# round; commits since, only those; no mark, a rebase that dropped the head,
# or main merged in since, the whole change as before.
polish_dirs = []


def polish_world():
    wt = tempfile.mkdtemp()
    polish_dirs.append(wt)
    os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"))
    with open(os.path.join(wt, ".sclaude", "local", "feature", "state.json"), "w") as fh:
        json.dump({"steps": {"code": {}, "review": {}}}, fh)
    def git(*args):
        return subprocess.run(["git", "-C", wt, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q", "-b", "main")
    with open(os.path.join(wt, "a.txt"), "w") as fh:
        fh.write("a\n")
    git("add", "a.txt")
    git("commit", "-qm", "base")
    return wt, git


def polish_sh(wt, script, simplify="on", building=False):
    body = ('source "%s/core/state.sh"\nproject_simplify_mode() { echo %s; }\n'
            'parts_building() { %s; }\nREVIEW_UNREVIEWED=""\nproject_review_mode() { echo local; }\n'
            'review_enough() { :; }\nblocks_before_last() { return 1; }\n%s\nwt="%s"\n%s\n') % (
        LIB, simplify, "return 0" if building else "return 1",
        functions(["review_polish_due", "review_polish_base", "review_polish_mark"]),
        wt, script)
    return subprocess.run(["bash", "-c", body], capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL).stdout.strip()


def commit(git, wt, name):
    with open(os.path.join(wt, name), "w") as fh:
        fh.write(name + "\n")
    git("add", name)
    git("commit", "-qm", name)


_wt, _git = polish_world()
check("polish-no-mark-whole", polish_sh(_wt, 'review_polish_due "$wt" && echo "due:$REVIEW_POLISH_BASE."'),
      "due:.")
polish_sh(_wt, 'review_polish_mark "$wt" own')
_head = _git("rev-parse", "HEAD")
check("polish-mark-records-head", polish_sh(_wt, 'state_get "$wt/.sclaude/local/feature/state.json" steps.code.head'), _head)
check("polish-nothing-since-step-2", polish_sh(_wt, 'review_polish_due "$wt" && echo due || echo none'), "none")
commit(_git, _wt, "fix.txt")
check("polish-since-step-2", polish_sh(_wt, 'review_polish_due "$wt" && echo "due:$REVIEW_POLISH_BASE"'),
      "due:%s" % _head)
# main merged into the branch since: its changes are not the branch's.
_git("checkout", "-qb", "other", _head)
commit(_git, _wt, "main.txt")
_git("checkout", "-q", "main")
_git("merge", "-q", "--no-edit", "--no-ff", "other")
check("polish-merge-since-whole", polish_sh(_wt, 'review_polish_due "$wt" && echo "due:$REVIEW_POLISH_BASE."'),
      "due:.")
# A head rebased away is no base either.
_wt, _git = polish_world()
polish_sh(_wt, 'state_set "$wt/.sclaude/local/feature/state.json" steps.code.head %s' % ("f" * 40))
check("polish-head-gone-whole", polish_sh(_wt, 'review_polish_base "$wt" || echo none'), "none")
# A part's session simplifies its part alone, and with simplify off there is
# no /simplify at all: no mark either way.
for _name, _own, _kw in (("part", "own", {"building": True}), ("simplify-off", "own", {"simplify": "off"}),
                         ("not-its-own-marker", "", {})):
    _wt, _git = polish_world()
    polish_sh(_wt, 'review_polish_mark "$wt" own')
    polish_sh(_wt, 'review_polish_mark "$wt" %s' % _own, **_kw)
    check("polish-no-mark-%s" % _name, polish_sh(_wt, 'review_polish_base "$wt" || echo none'), "none")
# The gate's words follow the base review_polish_due found.
check("polish-gate-words-follow-the-base",
      ('local polish=0 polish_scope="over the whole change"' in RUN,
       '[[ -n "$REVIEW_POLISH_BASE" ]] && polish_scope="over what changed since step 2\'s /simplify"' in RUN),
      (True, True))
check("polish-marked-at-step-2-end",
      'review_polish_mark "$wt" "$([[ -n "$SESSION_AUTO_CLOSED" && -z "$said_key" ]] && echo own)"' in RUN, True)

for _d in polish_dirs:
    shutil.rmtree(_d, ignore_errors=True)

finish()
