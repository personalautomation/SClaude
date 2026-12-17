#!/usr/bin/env python3
#
# /isleep's night: the record in night.json and the hooks that read it.
#
# Every session on the machine runs these hooks, so the cheap ways to be wrong
# are a hook that acts with no night on — refusing a question, or keeping a
# session from ending, by day — and a night that a prompt not typed by the
# person ends: sclaude's launch prompt, a headless run, a /loop wakeup, a
# subagent's report or a task's notification delivered as a prompt. The
# other way is a night that does not reach a session: a compacted one, a new
# one, or one already running when it began.
#
# Run it with: python3 tests/isleep.py
import datetime as dt
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
NIGHT = os.path.join(ROOT, "skills", "isleep", "night.py")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check_true, finish  # noqa: E402


# Stand-ins for claude processes: the hook reads their command line.
# Each in a group of its own, killed whole at the end: killing the bash alone
# would leave its sleep holding the bench's stdout for five minutes.
def stand_in(*argv):
    return subprocess.Popen(list(argv), start_new_session=True)


person = stand_in("sleep", "300")
headless = stand_in("bash", "-c", "sleep 300; :", "-p")
LAUNCH = "Step 2: write the code"
launched = stand_in("bash", "-c", "sleep 300; :", "claude", LAUNCH)


def env_for(state, pid=None, env=None):
    # Neither sclaude's nor Claude Code's session of whoever runs the bench:
    # a case that wants one names it.
    e = {k: v for k, v in os.environ.items()
         if k not in ("SCLAUDE_SESSION", "CLAUDE_CODE_SESSION_ID")}
    # Never the real sleep: a file stands for it, and a watcher a case starts
    # waits an hour of quiet unless the case says less.
    e.update({"ISLEEP_STATE": state, "CLAUDE_PID": str(pid or person.pid),
              "ISLEEP_SUSPEND": 'echo slept >> "$ISLEEP_STATE/slept"',
              "ISLEEP_SLEEP_TICK": "0.2", "ISLEEP_SLEEP_QUIET": "3600",
              "ISLEEP_SCOPE": str(os.getpid()), **(env or {})})
    return e


def run(state, *args, data=None, pid=None, env=None):
    e = env_for(state, pid, env)
    p = subprocess.run([sys.executable, NIGHT, *args], env=e, text=True,
                       input=json.dumps(data) if data is not None else "",
                       capture_output=True)
    check_true(f"{args} exits 0: {p.stderr}", p.returncode == 0)
    return json.loads(p.stdout) if p.stdout.strip() else None


def hook(state, kind, sid, pid=None, env=None, **data):
    return run(state, "hook", kind, data={"session_id": sid, **data}, pid=pid, env=env)


SCLAUDE = {"SCLAUDE_SESSION": "feat-x"}


def context(out):
    return (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")


def on(state):
    return run(state, "status") is not None


try:
    with tempfile.TemporaryDirectory() as state:
        # By day every hook is silent, and a prompt starts nothing.
        for kind in ("start", "tool", "ask", "stop"):
            check_true(f"day: {kind} silent", hook(state, kind, "a") is None)
        check_true("day: a prompt is silent", hook(state, "prompt", "a", prompt="hi") is None)
        check_true("day: no night", not on(state))

        # /isleep starts it, for every session by default.
        check_true("/isleep itself injects nothing",
                   hook(state, "prompt", "a", prompt="/isleep 8h finish the review") is None)
        night = run(state, "status")
        check_true("night recorded for all", night and night["all"] and night["sessions"] == ["a"])
        active = lambda: subprocess.run([sys.executable, NIGHT, "active"],
                                        env=dict(os.environ, ISLEEP_STATE=state)).returncode
        check_true("active: 0 while the night is on", active() == 0)
        check_true("log is the evening's file", night and night["log"].startswith(state))

        check_true("own session: AskUserQuestion refused",
                   (hook(state, "ask", "a") or {}).get("hookSpecificOutput", {})
                   .get("permissionDecision") == "deny")
        check_true("compaction brings the night back",
                   "Night mode" in context(hook(state, "start", "a", source="compact")))
        check_true("stop nudged once", (hook(state, "stop", "a") or {}).get("decision") == "block")
        check_true("the nudged turn may end",
                   hook(state, "stop", "a", stop_hook_active=True) is None)

        # A session that was already running is told once, at a tool call.
        check_true("running session told at its next tool",
                   "Night mode" in context(hook(state, "tool", "b")))
        check_true("...once", hook(state, "tool", "b") is None)
        check_true("the session that ran /isleep is not told again", hook(state, "tool", "a") is None)
        check_true("a new session is told", "Night mode" in context(hook(state, "start", "c")))
        check_true("other session: ask refused too", hook(state, "ask", "b") is not None)

        # Prompts that are not the person keep the night.
        hook(state, "prompt", "d", pid=headless.pid, prompt="review this diff")
        check_true("headless claude -p does not end it", on(state))
        check_true("a headless run is not nudged at its stop: its answer is its output",
                   hook(state, "stop", "d", pid=headless.pid) is None)
        hook(state, "prompt", "e", pid=launched.pid, env=SCLAUDE, prompt=LAUNCH)
        check_true("the prompt sclaude launched a session with does not end it", on(state))
        hook(state, "prompt", "c", prompt="<<autonomous-loop-dynamic>>")
        check_true("a loop wakeup does not end it", on(state))
        hook(state, "prompt", "c", prompt='Another Claude session sent a message:\n'
             '<agent-message from="a1">\n[Subagent hand-back] FINDINGS: 2\n</agent-message>')
        check_true("a subagent's report does not end it", on(state))
        hook(state, "prompt", "c", prompt="<task-notification>\n<task-id>x</task-id>")
        check_true("a background task's notification does not end it", on(state))
        check_true("/isleep report keeps it",
                   hook(state, "prompt", "a", prompt="/isleep report") is None and on(state))

        # The bound on nudges.
        spent = 0
        while hook(state, "stop", "c") is not None and spent < 100:
            spent += 1
        check_true(f"stop nudges bounded ({spent})", 0 < spent < 100)

        # A session whose process is gone is not left waiting to be told.
        gone = subprocess.Popen(["sleep", "300"])
        hook(state, "tool", "w", pid=gone.pid)
        gone.kill()
        gone.wait()

        # The person typing in a launched session, past its launch prompt, ends it.
        out = hook(state, "prompt", "e", pid=launched.pid, env=SCLAUDE,
                   prompt="why did you pick that?")
        check_true("the person in a sclaude session ends it", not on(state))
        check_true("...and is given the morning summary", "morning summary" in context(out))
        check_true("...and told to carry on, not stop", "carry on" in context(out))
        check_true("off: ask allowed again", hook(state, "ask", "a") is None)
        over = json.load(open(os.path.join(state, "over.json")))
        check_true("a session whose process is gone is not kept to be told", "w" not in over["tell"])

        # Sessions the night was announced to are told it is over, once, and
        # the one the person wrote in is not (it was given the summary).
        out = hook(state, "tool", "b")
        check_true("a told session learns the night is over", "is over" in context(out))
        check_true("...once", hook(state, "tool", "b") is None)
        check_true("...at a resume too", "is over" in context(hook(state, "start", "c")))
        check_true("the session written in is not told again", hook(state, "tool", "e") is None)
        check_true("a session never told is not told", hook(state, "tool", "q") is None)

        # A session closed during the night is told at its resume, by day.
        check_true("a closed session is told at its resume",
                   "is over" in context(hook(state, "start", "w", source="resume")))
        check_true("...once", hook(state, "start", "w", source="resume") is None)

        # The person giving claude a prompt on its command line is the person.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "prompt", "n", pid=launched.pid, prompt=LAUNCH)
        check_true("a prompt the person launched claude with ends it", not on(state))

        # Any input in any session — one that never took part too.
        hook(state, "prompt", "a", prompt="/isleep")
        out = hook(state, "prompt", "z", prompt="good morning")
        check_true("input in another session ends it", not on(state))
        check_true("...with the night's log named", night["log"] in context(out))

        # A new night drops what was left to tell of the old one.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "tool", "y")
        hook(state, "prompt", "a", prompt="morning")
        hook(state, "prompt", "a", prompt="/isleep")
        check_true("a new night is not announced as over",
                   "is over" not in context(hook(state, "tool", "y")))
        run(state, "off")
        hook(state, "tool", "y")

        # /isleep off ends it with the summary asked for.
        hook(state, "prompt", "a", prompt="/isleep")
        out = hook(state, "prompt", "a", prompt="/isleep off")
        check_true("/isleep off ends it", not on(state) and "morning summary" in context(out))

        # `here` keeps the night to the session that asked.
        hook(state, "prompt", "a", prompt="/isleep here")
        check_true("here: other session untouched", hook(state, "ask", "b") is None)
        check_true("here: own session refused", hook(state, "ask", "a") is not None)
        check_true("here: not active for sclaude's [g]", active() == 1)
        hook(state, "prompt", "b", prompt="/isleep")
        check_true("a plain /isleep widens it to all", hook(state, "ask", "c") is not None)
        hook(state, "prompt", "b", prompt="/isleep here")
        check_true("here does not narrow a night all were told of",
                   hook(state, "ask", "c") is not None)
        run(state, "off")
        check_true("night.py off", not on(state))
        # Ended from outside any session, the summary waits for the next prompt.
        hook(state, "prompt", "a", prompt="/isleep")
        run(state, "off")
        out = hook(state, "prompt", "q", prompt="back")
        check_true("off outside a session: the next prompt gets the summary",
                   "morning summary" in context(out) and "outside any session" in context(out))
        hook(state, "prompt", "a", prompt="/isleep")
        run(state, "off", "--away", "Ended by the caller.",
            env={"CLAUDE_CODE_SESSION_ID": "inherited"})
        out = hook(state, "prompt", "q", prompt="back")
        check_true("off --away: the caller's why, whatever session id it inherited",
                   "morning summary" in context(out) and "Ended by the caller." in context(out))
        check_true("sclaude's offer ends the night with --away",
                   'off --away' in open(os.path.join(ROOT, "sclaude", "lib", "review", "review_gate.sh")).read())
        hook(state, "prompt", "a", prompt="/isleep")
        run(state, "off", env={"CLAUDE_CODE_SESSION_ID": "a"})
        check_true("off from a session leaves nothing due",
                   not os.path.exists(os.path.join(state, "due.json")))
        check_true("active: 1 by day", active() == 1)
        fresh = os.path.join(state, "never-used")
        rc = subprocess.run([sys.executable, NIGHT, "active"],
                            env=dict(os.environ, ISLEEP_STATE=fresh)).returncode
        check_true("active where /isleep never ran: 1, and makes nothing",
                   rc == 1 and not os.path.exists(fresh))

        # A night past its hours is over by itself.
        hook(state, "prompt", "a", prompt="/isleep")
        path = os.path.join(state, "night.json")
        night = json.load(open(path))
        night["until"] = "2000-01-01T00:00+00:00"
        json.dump(night, open(path, "w"))
        check_true("expired: ask allowed", hook(state, "ask", "a") is None)
        check_true("expired: night.json gone, so the day guard holds again",
                   not os.path.exists(path))
        check_true("expired: its sessions are told it is over",
                   "is over" in context(hook(state, "tool", "a")))
        out = hook(state, "prompt", "z", prompt="morning")
        check_true("expired: the first prompt after it gets the summary",
                   "morning summary" in context(out) and "ran out" in context(out))
        check_true("expired: the session written in is not told 'no summary'",
                   hook(state, "tool", "z") is None)
        check_true("...once", hook(state, "prompt", "z", prompt="and?") is None)
        hook(state, "prompt", "a", prompt="/isleep")
        night = json.load(open(path))
        night["until"] = "2000-01-01T00:00+00:00"
        json.dump(night, open(path, "w"))
        check_true("expired, then /isleep off: the summary still",
                   "morning summary" in context(hook(state, "prompt", "a", prompt="/isleep off")))
        check_true("...and that session is not told 'no summary'", hook(state, "tool", "a") is None)

        # A run-out night found by a new /isleep leaves nothing of itself.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "tool", "k")
        night = json.load(open(path))
        night["until"] = "2000-01-01T00:00+00:00"
        json.dump(night, open(path, "w"))
        hook(state, "prompt", "a", prompt="/isleep")
        check_true("a new night over a run-out one: no old summary waits",
                   not os.path.exists(os.path.join(state, "due.json")))
        check_true("...and no old 'over' is told", "is over" not in context(hook(state, "tool", "k")))
        run(state, "off")

        # A session owed the word that the person writes in first gets it then.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "tool", "B")
        hook(state, "prompt", "a", prompt="morning")
        check_true("an owed session written in is told with the prompt",
                   "is over" in context(hook(state, "prompt", "B", prompt="hi")))
        check_true("...once", hook(state, "tool", "B") is None)

        # An "over" list past its hours is dropped at the first hook that
        # looks, so the day guard holds again.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "tool", "S")
        hook(state, "prompt", "a", prompt="morning")
        over_path = os.path.join(state, "over.json")
        over = json.load(open(over_path))
        over["until"] = "2000-01-01T00:00+00:00"
        json.dump(over, open(over_path, "w"))
        check_true("a stale over list tells nobody", hook(state, "tool", "Q") is None)
        check_true("...and is gone", not os.path.exists(over_path))

        # A conversation resumed under a new id is told by its transcript.
        tr = os.path.join(state, "t.jsonl")
        open(tr, "w").write('{"x": "Night mode (/isleep) is on until 07:00: ..."}\n')
        check_true("a resume whose transcript holds a night's reminder is told",
                   "is over" in context(hook(state, "start", "K2", source="resume",
                                             transcript_path=tr)))
        open(tr, "a").write('{"x": "Night mode (/isleep) is over: ..."}\n')
        check_true("...not when the transcript already says it ended",
                   hook(state, "start", "K3", source="resume", transcript_path=tr) is None)

        # `/isleep here` over a run-out night keeps the old night's "over" list.
        hook(state, "prompt", "a", prompt="/isleep")
        hook(state, "tool", "H")
        night = json.load(open(path))
        night["until"] = "2000-01-01T00:00+00:00"
        json.dump(night, open(path, "w"))
        hook(state, "prompt", "a", prompt="/isleep here")
        check_true("a session left out of a here night is still told the old one ended",
                   "is over" in context(hook(state, "tool", "H")))
        hook(state, "prompt", "a", prompt="morning")

        # A run-out night's summary is not lost to a new /isleep on another
        # date: the new night's summary covers its log too.
        due = os.path.join(state, "due.json")
        json.dump({"log": os.path.join(state, "1999-12-31.md")}, open(due, "w"))
        hook(state, "prompt", "a", prompt="/isleep")
        out = hook(state, "prompt", "a", prompt="morning")
        check_true("a new night's summary covers the run-out one before it",
                   "1999-12-31.md and " in context(out))

        # The summary of a run-out night waits however long the person sleeps.
        hook(state, "prompt", "a", prompt="/isleep")
        night = json.load(open(path))
        night["until"] = "2000-01-01T00:00+00:00"
        json.dump(night, open(path, "w"))
        hook(state, "ask", "a")
        due = os.path.join(state, "due.json")
        json.dump({**json.load(open(due)), "until": "2000-01-01T00:00+00:00"}, open(due, "w"))
        check_true("a summary due days later is still given",
                   "morning summary" in context(hook(state, "prompt", "z", prompt="hi")))

        # install adds each hook once and keeps what was there.
        settings = os.path.join(state, "settings.json")
        other = {"type": "command", "command": "echo mine"}
        json.dump({"hooks": {"Stop": [{"hooks": [other]}]}, "model": "x"},
                  open(settings, "w"))
        run(state, "install", settings)
        run(state, "install", settings)
        got = json.load(open(settings))
        check_true("install keeps other keys", got.get("model") == "x")
        check_true("install keeps other hooks", got["hooks"]["Stop"][0]["hooks"] == [other])
        mine = {}
        for event in ("UserPromptSubmit", "SessionStart", "PostToolUse", "PreToolUse", "Stop",
                      "StopFailure"):
            found = [g for g in got["hooks"][event]
                     if "isleep/night.py" in g["hooks"][0]["command"]]
            check_true(f"install: {event} once", len(found) == 1)
            mine[event] = found[0] if found else {}
        check_true("install: ask only on AskUserQuestion",
                   mine["PreToolUse"].get("matcher") == "AskUserQuestion")
        limit_hook = (mine["StopFailure"].get("hooks") or [{}])[0]
        check_true("install: the limit hook on rate_limit, waking the session",
                   mine["StopFailure"].get("matcher") == "rate_limit"
                   and limit_hook.get("asyncRewake") is True
                   and limit_hook.get("timeout", 0) > 5 * 3600)

        # A hook the person put in the same group as ours stays.
        mine["Stop"]["hooks"].append(other)
        json.dump(got, open(settings, "w"))
        run(state, "install", settings)
        got = json.load(open(settings))
        stop = [h for g in got["hooks"]["Stop"] for h in g["hooks"]]
        check_true("install keeps a hook sharing our group", stop.count(other) == 2)
        check_true("...and ours once", sum("isleep/night.py" in h["command"] for h in stop) == 1)

        # A settings file that does not read is left alone, with a word.
        open(settings, "w").write("{ broken,")
        p = subprocess.run([sys.executable, NIGHT, "install", settings],
                           capture_output=True, text=True)
        check_true("install: bad JSON fails with a word",
                   p.returncode != 0 and "not valid JSON" in p.stderr)
        check_true("install: bad JSON untouched", open(settings).read() == "{ broken,")

        # By day the guarded hooks stop at the file test, before python.
        for event in ("PostToolUse", "PreToolUse", "Stop", "StopFailure"):
            cmd = mine[event]["hooks"][0]["command"].replace(
                "python3", "echo RAN")
            day = os.path.join(state, "day")
            p = subprocess.run(["bash", "-c", cmd], env=dict(os.environ, ISLEEP_STATE=day),
                               capture_output=True, text=True)
            check_true(f"{event}: by day nothing runs", p.returncode == 0 and "RAN" not in p.stdout)
            os.makedirs(day, exist_ok=True)
            open(os.path.join(day, "over.json"), "w").close()
            p = subprocess.run(["bash", "-c", cmd], env=dict(os.environ, ISLEEP_STATE=day),
                               capture_output=True, text=True)
            check_true(f"{event}: runs while sessions wait to be told", "RAN" in p.stdout)
            os.remove(os.path.join(day, "over.json"))
        for event in ("UserPromptSubmit", "SessionStart"):
            cmd = mine[event]["hooks"][0]["command"]
            check_true(f"{event} runs by day", "|| exit 0" not in cmd)
    # A usage limit stops a session mid-night: the limit hook waits for the
    # reset its message names and wakes the session (exit 2), unless the night
    # is over by then. A limit at midnight once stood every session of the
    # night until morning.
    with tempfile.TemporaryDirectory() as state:
        spec = importlib.util.spec_from_file_location("night", NIGHT)
        night_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(night_mod)
        t = dt.datetime(2026, 12, 9, 0, 37, tzinfo=ZoneInfo("Europe/Lisbon"))
        at = night_mod.reset_at
        check_true("reset: a time today",
                   at("You've hit your 5-hour limit · resets 2:10am (Europe/Lisbon)", t)
                   == t.replace(hour=2, minute=10))
        check_true("reset: a time hours past is tomorrow",
                   at("resets 1am (Europe/Lisbon)", t.replace(hour=8))
                   == t.replace(day=10, hour=1, minute=0))
        check_true("reset: a date", at("resets Dec 12, 3pm (Europe/Lisbon)", t)
                   == t.replace(day=12, hour=15, minute=0))
        check_true("reset: an epoch", at("Claude AI usage limit reached|1765247400", t)
                   == dt.datetime.fromtimestamp(1765247400).astimezone())
        check_true("reset: none named", at("API Error: Rate limit reached", t) is None)
        check_true("reset: a time just past is now, not tomorrow",
                   at("resets 12:30am (Europe/Lisbon)", t) == t.replace(minute=30))
        check_true("reset: 'at' and a 24-hour time", at("resets at 14:00 (Europe/Lisbon)", t)
                   == t.replace(hour=14, minute=0))

        # The morning summary names every session's section of the log: one
        # session's summary once left out a repository the log had.
        log = os.path.join(state, "x.md")
        open(log, "w").write("# alpha — started 23:50\n\n## 00:10 alpha: q\n"
                             "# beta (worktree ~/b) — started 23:53\n")
        said = night_mod.morning(log, "Back.")
        check_true("morning names each section", "alpha;" in said and "beta (worktree ~/b)" in said)

        def limit(sid, text, pid=None, wait=True):
            e = env_for(state, pid, {"ISLEEP_LIMIT_MARGIN": "1", "ISLEEP_LIMIT_TICK": "0.2"})
            p = subprocess.Popen([sys.executable, NIGHT, "hook", "limit"], env=e, text=True,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
            p.stdin.write(json.dumps({"session_id": sid, "error": "rate_limit",
                                      "last_assistant_message": text}))
            p.stdin.close()
            if not wait:
                return p
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
                return None, "still waiting"
            return p.returncode, p.stderr.read()

        gone = "Claude AI usage limit reached|1000000000"
        later = f"Claude AI usage limit reached|{int(time.time()) + 3600}"
        check_true("limit by day: no wake", limit("a", gone)[0] == 0)
        hook(state, "prompt", "a", prompt="/isleep here")
        code, said = limit("a", gone)
        check_true("limit at night: wakes the session once it reset",
                   code == 2 and "usage limit" in said and "Carry on" in said)
        check_true("limit: a session outside a `here` night is not woken", limit("b", gone)[0] == 0)
        check_true("limit: a headless run is not woken", limit("a", gone, pid=headless.pid)[0] == 0)
        after_night = int(time.time()) + int((night_mod.HOURS + 0.5) * 3600)
        check_true("limit: a reset after the night's end wakes nobody",
                   limit("a", f"Claude AI usage limit reached|{after_night}")[0] == 0)
        first = limit("a", later, wait=False)
        mark = os.path.join(state, "limit", "a")
        deadline = time.time() + 20
        while not os.path.exists(mark) and time.time() < deadline:
            time.sleep(0.1)
        check_true("limit: the first waiter waits", os.path.exists(mark) and first.poll() is None)
        check_true("limit: one waiter per session", limit("a", gone)[0] == 0)
        run(state, "off")
        try:
            first.wait(timeout=10)
        except subprocess.TimeoutExpired:
            first.kill()
        check_true("limit: the night ended meanwhile, no wake", first.returncode == 0)
        check_true("limit: the waiter leaves no mark",
                   not os.listdir(os.path.join(state, "limit")))

    # The machine's sleep: once everything under the bench waits, and only then.
    with tempfile.TemporaryDirectory() as tmp:
        state = os.path.join(tmp, "st")
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir)
        # Stand-ins named as night.py looks for them: a claude, which may run a
        # command the way Claude Code does, and a sclaude.
        with open(os.path.join(bin_dir, "claude"), "w") as f:
            f.write('if [ "$1" = cmd ]; then bash -c "sleep 300; :" __CLAUDE_CC_COMMAND_TEXT; '
                    'else sleep 300; fi\n')
        with open(os.path.join(bin_dir, "sclaude"), "w") as f:
            f.write('if [ "$1" = read ]; then read -r x; else sleep 300; fi\n')
        made = []

        def spawn(name, *args, env=None):
            # stdin a pipe kept open: a `read` waits on it as on a terminal.
            p = subprocess.Popen(["bash", os.path.join(bin_dir, name), *args],
                                 env=dict(os.environ, **(env or {})), start_new_session=True,
                                 stdin=subprocess.PIPE)
            made.append(p)
            time.sleep(0.3)
            return p

        def why(**env):
            p = subprocess.run([sys.executable, NIGHT, "sleep-check"], text=True,
                               capture_output=True, env=env_for(state, env={"ISLEEP_YOUNG": "0", **env}))
            return p.stdout.strip()

        def gone(p):
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()

        MAY = "everything waits"
        try:
            hook(state, "prompt", "a", prompt="/isleep")
            check_true("sleep is on by default", run(state, "status").get("sleep") is True)
            check_true("the reminder says the machine sleeps",
                       "put to sleep" in context(hook(state, "start", "z")))
            check_true("nothing open: no sleep", "no session" in why())

            c = spawn("claude")
            check_true("a session idle at its prompt: may sleep", MAY in why())
            hook(state, "tool", "a", pid=c.pid)
            check_true("a session in its turn: no sleep", "in its turn" in why())
            hook(state, "stop", "a", pid=c.pid)  # nudged: the turn goes on
            check_true("a nudged session is still in its turn", "in its turn" in why())
            hook(state, "stop", "a", pid=c.pid, stop_hook_active=True)
            check_true("its turn ended: may sleep", MAY in why())

            busy = spawn("claude", "cmd")
            check_true("a command running under a session: no sleep", "runs a command" in why())
            gone(busy)
            head = spawn("claude", "-p")
            check_true("a headless claude: no sleep", "headless" in why())
            gone(head)

            os.makedirs(os.path.join(state, "limit"), exist_ok=True)
            with open(os.path.join(state, "limit", "a"), "w") as f:
                f.write(str(c.pid))
            check_true("a usage limit waited out: no sleep", "usage limit" in why())
            os.remove(os.path.join(state, "limit", "a"))

            ask_dir = os.path.join(tmp, "channel")
            os.makedirs(os.path.join(ask_dir, "ask", "feat"))
            s1 = spawn("sclaude", env={"ASK_DIR": ask_dir})
            check_true("sclaude at work: no sleep", "sclaude is at work" in why())
            check_true("sclaude just started is a short call",
                       "short" in why(ISLEEP_YOUNG="3600"))
            with open(os.path.join(ask_dir, "ask", "feat", "ask.json"), "w") as f:
                json.dump({"pid": s1.pid}, f)
            check_true("sclaude asking the person: may sleep", MAY in why())
            gone(c)
            check_true("only sclaude, asking: may sleep", MAY in why())
            os.remove(os.path.join(ask_dir, "ask", "feat", "ask.json"))
            check_true("only sclaude, not asking: no sleep", "sclaude is at work" in why())
            c = spawn("claude", env={"SCLAUDE_RUN": f"{s1.pid}.123"})
            check_true("sclaude waiting on its session: may sleep", MAY in why())
            gone(s1)
            gone(c)
            s2 = spawn("sclaude", "read")
            check_true("only sclaude, asking at its terminal alone: may sleep", MAY in why())
            gone(s2)
            c = spawn("claude")

            # The watcher: started by a Stop that ends a turn, it sleeps the
            # machine once all has waited long enough, and ends.
            quick = {"ISLEEP_SLEEP_QUIET": "0.5", "ISLEEP_YOUNG": "0"}
            watch_pid = os.path.join(state, "watch.pid")
            check_true("a turn that ended started the watcher", os.path.exists(watch_pid))
            subprocess.run(["bash", "-c", "c=$(cat ./watch.pid) && kill \"$c\"; i=0; "
                            "while [ -e ./watch.pid ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i+1)); done"],
                           cwd=state)
            check_true("one watcher a machine: it cleans up after itself", not os.path.exists(watch_pid))
            hook(state, "stop", "b", pid=c.pid, stop_hook_active=True, env=quick)
            slept = os.path.join(state, "slept")
            deadline = time.time() + 15
            while not os.path.exists(slept) and time.time() < deadline:
                time.sleep(0.2)
            check_true("the watcher put the machine to sleep", os.path.exists(slept))
            deadline = time.time() + 5
            while os.path.exists(os.path.join(state, "watch.pid")) and time.time() < deadline:
                time.sleep(0.2)
            check_true("...and ended after the wake", not os.path.exists(os.path.join(state, "watch.pid")))
            log = open(run(state, "status")["log"]).read()
            check_true("the log says when it slept", "put to sleep" in log and "returned" in log)
            check_true("once per quiet stretch", open(slept).read().count("slept") == 1)

            hook(state, "prompt", "a", prompt="/isleep awake")
            check_true("/isleep awake: no sleep", run(state, "status").get("sleep") is False)
            hook(state, "stop", "b", pid=c.pid, stop_hook_active=True, env=quick)
            time.sleep(0.5)
            check_true("/isleep awake: no watcher", not os.path.exists(os.path.join(state, "watch.pid")))
            check_true("/isleep awake: the reminder says nothing of sleep",
                       "put to sleep" not in context(hook(state, "start", "y")))
            run(state, "off")
        finally:
            for p in made:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    pass

    # sclaude's [g] follows the night under sleep_mode: the real review_go_on,
    # project_sleep_mode and night.py active, end to end.
    with tempfile.TemporaryDirectory() as tmp:
        state, wt, repo = (os.path.join(tmp, d) for d in ("st", "wt", "repo"))
        os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
        os.makedirs(os.path.join(repo, ".sclaude"))
        feature = os.path.join(wt, ".sclaude/local/feature/state.json")
        lib = os.path.join(ROOT, "sclaude", "lib")
        script = (f'INSTRUMENTS="{ROOT}"; LIB="{lib}"; REPO="{repo}"; '
                  f'source "$LIB/core/state.sh"; source "$LIB/core/project.sh"; '
                  f'source "$LIB/review/local_review.sh"; review_go_on "{wt}"')

        def go_on(mode, box=None):
            json.dump({} if mode is None else {"sleep_mode": mode},
                      open(os.path.join(repo, ".sclaude/config.json"), "w"))
            json.dump({"step": "review", "steps": {"review": {"go_on": box}}}, open(feature, "w"))
            return subprocess.run(["bash", "-c", script], env=dict(os.environ, ISLEEP_STATE=state),
                                  capture_output=True).returncode == 0

        check_true("[g] by day under auto: off", not go_on(None))
        check_true("[g] by day under on: on", go_on("on"))
        hook(state, "prompt", "a", prompt="/isleep")
        check_true("[g] at night under auto: on", go_on("auto"))
        check_true("[g] at night under off: off", not go_on("off"))
        check_true("[g] taken off by hand stays off at night", not go_on("auto", box=False))
        run(state, "off")
        check_true("[g] ticked by hand stays on by day", go_on("auto", box=True))

finally:
    for proc in (person, headless, launched):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass

finish()
