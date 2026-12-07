#!/usr/bin/env python3
#
# A test bench for keepawake's state.
#
# It covers where the cost of a mistake is high rather than what is easy to
# check. The main thing here is concurrency: two writers edit one file that
# PowerShell reads at the same time, and broken JSON here means not "it looks
# ugly" but a laptop that fell asleep mid-work or did not sleep all night. A bug
# like that shows up once a month and cannot be debugged after the fact, so it is
# checked here with a hammer: a thousand reads against two writing processes.
#
# Run it with: python3 tests/keepawake.py
import atexit
import calendar
import datetime
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error

# keepawake runs on Linux, WSL and macOS alike; what it asks about other
# processes goes through procinfo, which the counters' cases stand in for.
PROCINFO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "sclaude", "lib", "core", "procinfo.sh")

# A tab opened by a press on the phone exports SCLAUDE_FROM_PHONE to every
# session in it, and a test run there inherits it: questions then skip the
# terminal, and the cases about the terminal fail. The bench is not that tab.
os.environ.pop("SCLAUDE_FROM_PHONE", None)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# Everything this file puts in the temporary directory — a sandbox per block,
# fake homes, snapshots, and whatever its children make there through TMPDIR —
# goes under one root, removed at exit, a failed run's or an interrupted one's
# too. Each block made its own and few took it back: thousands piled up in /tmp.
_TMP_ROOT = tempfile.mkdtemp(prefix="keepawake-test-")
tempfile.tempdir = os.environ["TMPDIR"] = _TMP_ROOT
atexit.register(shutil.rmtree, _TMP_ROOT, True)

from keepawake import state
from keepawake import asks, botapi, card_view, handling, holding, i18n, menus, phone_access, project_config, repos, services, sessions, shell, sleep_warning, topics  # noqa: E402
from keepawake.state import (HARD_HOLDERS, HOLD_SECONDS, REFUSAL_HOLDS,
                             SOFT_HOLDERS, STALE_AFTER, VERSION, WARN_BEFORE,
                             blank, extend, needs_warning, read, refuses,
                             should_hold, touch)

# This bench checks the plain messages, the path kept while the bot moves
# over to widgets; the widgets' own path is tests/widgets.py.
from keepawake import widgets  # noqa: E402
widgets.enabled = lambda: False

failures = []


def check(name, got, want):
    if got != want:
        failures.append((name, want, got))


def check_true(name, got):
    if not got:
        failures.append((name, "true", got))


# The real state file must not be touched: it governs a live machine's sleep,
# and holds what the bot keeps — phone access asked for, the messages it
# tracks. Every check runs on a state of its own, those outside a sandbox
# block too: a part of this file ran on the real one, and a check that set
# phone_on_at to 0 there had the bot close phone access at its next start.
DEFAULT_STATE = tempfile.mkdtemp(prefix="keepawake-test-default-")
os.environ["KEEPAWAKE_STATE"] = os.path.join(DEFAULT_STATE, "state.json")
os.environ["KEEPAWAKE_LOCK"] = os.path.join(DEFAULT_STATE, ".lock")
# The ids of the messages in each topic, which the bot deletes with it.
os.environ["KEEPAWAKE_TOPICS"] = os.path.join(DEFAULT_STATE, "topics")


class sandbox(object):
    # A fresh state for a block of checks; the file's own default after it.
    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="keepawake-test-")
        self.path = os.path.join(self.dir, "state.json")
        os.environ["KEEPAWAKE_STATE"] = self.path
        os.environ["KEEPAWAKE_LOCK"] = os.path.join(self.dir, ".lock")
        return self

    def __exit__(self, *exc):
        os.environ["KEEPAWAKE_STATE"] = os.path.join(DEFAULT_STATE, "state.json")
        os.environ["KEEPAWAKE_LOCK"] = os.path.join(DEFAULT_STATE, ".lock")
        return False


NOW = 1757000000


# ---------------------------------------------------------------- fail-safe

# A table of inputs with one answer: do not hold. Every row is a real failure
# that will happen: there is no file (the first run), the JSON is broken (a write
# was interrupted), the version is foreign (a format upgrade), until is in the
# past (the deadline passed), updated is stale (WSL died and the file
# remained).
def fail_safe_cases():
    fresh = NOW - 10
    return [
        ("no file", None),
        ("an empty dict", {}),
        ("a foreign version", {"version": 2, "until_ts": NOW + 600, "updated_ts": fresh}),
        ("the deadline has passed", {"version": VERSION, "until_ts": NOW - 1, "updated_ts": fresh}),
        ("the deadline is exactly now", {"version": VERSION, "until_ts": NOW, "updated_ts": fresh}),
        ("a stale heartbeat", {"version": VERSION, "until_ts": NOW + 600,
                                 "updated_ts": NOW - STALE_AFTER}),
        ("until is not a number", {"version": VERSION, "until_ts": "later", "updated_ts": fresh}),
        ("updated is not a number", {"version": VERSION, "until_ts": NOW + 600,
                              "updated_ts": None}),
    ]


for name, data in fail_safe_cases():
    check("fail-safe: %s" % name, should_hold(data, NOW), False)

# Holders of two kinds. Hard ones (a live SSH session, a terminal in
# code-server, traffic in the tailnet) mean a person is at the machine: sleep
# does not come while they are there, and the deadline is not looked at at all
# with them. Soft ones (claude, the dev server) mean work is going on but there
# may be nobody around — they give an hour and a question when it runs out.
check("hard and soft do not overlap",
      set(HARD_HOLDERS) & set(SOFT_HOLDERS), set())

# code-server is counted twice and differently: a live tab in the browser is a
# person (hard), while the service itself lives for days on its own (soft).
check_true("a code-server session is hard", "code" in HARD_HOLDERS)
check_true("the code-server service is soft", "codesrv" in SOFT_HOLDERS)

# We determine a live session by the heartbeat file code-server touches once a
# minute while the page is open. Counting processes is unreliable: extension
# hosts see out a three-hour reconnection-grace-time after the tab is closed.
script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                           "bin", "keepawake")
body_ka = open(script_path).read()
check_true("a session is found by its heartbeat", "heartbeat" in body_ka)
check_true("the threshold is larger than the update period",
           "CODE_ALIVE_SECONDS=120" in body_ka)

# An sclaude step and an open VS Code are work too, but with nobody around.
check_true("an sclaude step is soft", "sclaude" in SOFT_HOLDERS)
check_true("VS Code is soft", "vscode" in SOFT_HOLDERS)

hard_base = {"version": VERSION, "updated_ts": NOW - 10}
check_true("a hard holder holds with an expired deadline",
           should_hold(dict(hard_base, hard_hold=True, until_ts=NOW - 999), NOW))
check_true("a hard holder holds with a zero deadline",
           should_hold(dict(hard_base, hard_hold=True, until_ts=0), NOW))
check("without a hard holder an expired deadline does not hold",
      should_hold(dict(hard_base, hard_hold=False, until_ts=NOW - 1), NOW), False)
# A stale heartbeat cancels a hard hold too: a silent WSL can confirm nothing,
# otherwise its last word would keep the laptop awake for ever.
check("a stale heartbeat cancels a hard hold",
      should_hold({"version": VERSION, "updated_ts": NOW - STALE_AFTER,
                   "hard_hold": True, "until_ts": NOW + 600}, NOW), False)

# With a hard holder an "extend?" question is pointless: there will be no
# sleep.
check("with a hard holder we do not warn",
      needs_warning({"version": VERSION, "updated_ts": NOW - 10, "hard_hold": True,
                     "until_ts": NOW + 60, "warned_for_ts": 0}, NOW), False)
check_true("without a hard holder we warn",
           needs_warning({"version": VERSION, "updated_ts": NOW - 10,
                          "hard_hold": False, "until_ts": NOW + WARN_BEFORE,
                          "warned_for_ts": 0}, NOW))

check("we hold with a live deadline and a fresh heartbeat",
      should_hold({"version": VERSION, "until_ts": NOW + 600,
                   "updated_ts": NOW - 10}, NOW), True)

# The heartbeat boundary: exactly at the threshold we do not hold, a second
# fresher and we do.
check("a heartbeat exactly at the threshold",
      should_hold({"version": VERSION, "until_ts": NOW + 600,
                   "updated_ts": NOW - STALE_AFTER}, NOW), False)
check("a heartbeat a second fresher than the threshold",
      should_hold({"version": VERSION, "until_ts": NOW + 600,
                   "updated_ts": NOW - STALE_AFTER + 1}, NOW), True)


# --------------------------------------------------------------- broken JSON

with sandbox() as box:
    with open(box.path, "w") as fh:
        fh.write('{"version": 1, "until_ts": 175700')  # the write was interrupted
    check("broken JSON reads as empty", read(box.path)["until_ts"], 0)
    check("broken JSON does not hold", should_hold(read(box.path), NOW), False)

    with open(box.path, "w") as fh:
        fh.write("[]")  # not a dict
    check("a non-dict reads as empty", read(box.path)["version"], VERSION)
    check("a non-dict does not hold", should_hold(read(box.path), NOW), False)


# ----------------------------------------------------------------- extending

data = blank()
data["until_ts"] = NOW + HOLD_SECONDS + 900   # longer than an hour: a manual extension
extend(data, NOW)
check("max(): a long deadline is not shortened",
      data["until_ts"], NOW + HOLD_SECONDS + 900)

data = blank()
data["until_ts"] = NOW + 100
extend(data, NOW)
check("max(): a short deadline is extended", data["until_ts"], NOW + HOLD_SECONDS)

data = blank()
extend(data, NOW)
check("extending from zero", data["until_ts"], NOW + HOLD_SECONDS)
check_true("extending writes the local label", bool(data["until_local"]))


# ------------------------------------------------------------------ refusal

data = blank()
data["decision"] = "sleep"
data["decision_ts"] = NOW
check_true("a fresh refusal applies", refuses(data, NOW))

# A refusal has to expire. The window used to be counted from until_ts, and
# "Let it sleep" resets until_ts to the current moment — the window's start moved
# into the past for good, and the refusal became indefinite: one press of a
# button and extending never worked again, even with a live session.
data["decision_ts"] = NOW - REFUSAL_HOLDS
check("a refusal at the boundary has expired", refuses(data, NOW), False)
data["decision_ts"] = NOW - REFUSAL_HOLDS - 3600
check("an old refusal does not apply", refuses(data, NOW), False)
data["decision_ts"] = NOW - REFUSAL_HOLDS + 5
check_true("a refusal before the boundary still holds", refuses(data, NOW))

# That very case: release zeroed the deadline while the session is alive. The
# refusal has to let go, otherwise the laptop stops being held for ever.
data = blank()
data["until_ts"] = NOW - REFUSAL_HOLDS
data["decision"] = "sleep"
data["decision_ts"] = NOW - REFUSAL_HOLDS
check("a refusal does not outlive its window even with a zeroed deadline",
      refuses(data, NOW), False)

data = blank()
data["decision"] = "extend"
data["decision_ts"] = NOW
check("extending does not count as a refusal", refuses(data, NOW), False)


# A decision lives for its own holding cycle and is erased with it. Without this
# the field stayed in the file for ever, and status explained today's hold by
# yesterday's press of a button: "decision: sleep" eleven hours after the laptop
# had slept by it and woken up again.
data = blank()
data["decision"] = "sleep"
data["decision_ts"] = NOW - 300
touch(data, NOW)
check("a fresh refusal survives a touch", data["decision"], "sleep")

data["decision"] = "sleep"
data["decision_ts"] = NOW - REFUSAL_HOLDS - 3600
touch(data, NOW)
check("a stale refusal is erased", data["decision"], "")
check("the decision's stamp is erased with it", data["decision_ts"], 0)

# An extension has a lifetime of its own: while the very time the human asked
# for is still running.
data = blank()
data["decision"] = "extend"
data["decision_ts"] = NOW - 60
data["until_ts"] = NOW + 1800
data.setdefault("holders", {})["manual"] = {"until_ts": NOW + 1800}
touch(data, NOW)
check("an extension lives while the manual deadline runs", data["decision"], "extend")

data["holders"]["manual"] = {"until_ts": NOW - 60}
touch(data, NOW)
check("the extension is erased once the manual deadline has passed", data["decision"], "")


# ------------------------------------------------------------------ warning

data = blank()
data["until_ts"] = NOW + WARN_BEFORE + 60
check("too early to warn", needs_warning(data, NOW), False)

data["until_ts"] = NOW + WARN_BEFORE
check_true("the warning threshold", needs_warning(data, NOW))

# Once sent, we do not send it a second time for the same deadline.
data["warned_for_ts"] = data["until_ts"]
check("we do not warn twice", needs_warning(data, NOW), False)

# Extended: a new deadline, a new warning, and the flag needs no resetting.
extend(data, NOW)
check("after extending it is too early to warn", needs_warning(data, NOW), False)
check_true("the flag fell behind the new deadline", data["warned_for_ts"] != data["until_ts"])
# We have reached the new deadline's threshold.
later = data["until_ts"] - WARN_BEFORE
check_true("after extending we warn again", needs_warning(data, later))

data = blank()
data["until_ts"] = NOW - 1
check("an expired deadline does not warn", needs_warning(data, NOW), False)


# ---------------------------------------------------------------- callback

# A press on yesterday's message must not extend the hold at an arbitrary moment
# the next day, so callback_data holds the until_ts the message was sent for.
def parse_callback(raw):
    action, _, ts = raw.partition(":")
    try:
        return action, int(ts)
    except ValueError:
        return action, None


def callback_fresh(data, raw):
    action, ts = parse_callback(raw)
    if ts is None:
        return False
    return ts == (data.get("until_ts") or 0)


data = blank()
data["until_ts"] = NOW + 600
check("a fresh callback is accepted", callback_fresh(data, "extend:%d" % (NOW + 600)), True)
check("a stale callback is rejected", callback_fresh(data, "extend:%d" % (NOW - 99)), False)
check("a callback with no stamp is rejected", callback_fresh(data, "extend"), False)
check("parsing the action", parse_callback("sleep:%d" % NOW)[0], "sleep")


# ------------------------------------------------------------- parsing sshd

# A live SSH session is always a descendant of sshd. who/w will not do here:
# utmp is filled in inconsistently under WSL, and tmux/screen give false
# negatives.
def ssh_sessions(entries):
    seen = set()
    for cmdline, ppid in entries:
        if not cmdline.startswith("sshd:"):
            continue
        if ppid == 1 and "@" not in cmdline:
            continue          # the master daemon
        if "[accepted]" in cmdline or "[net]" in cmdline:
            continue          # not a session yet
        if "@" not in cmdline:
            continue
        seen.add(cmdline.rsplit("@", 1)[1])
    return len(seen)


check("the master daemon does not count",
      ssh_sessions([("sshd: /usr/sbin/sshd -D [listener]", 1)]), 0)
check("accepted does not count",
      ssh_sessions([("sshd: [accepted]", 900)]), 0)
check("one session",
      ssh_sessions([("sshd: ilia@pts/2", 900)]), 1)
check("two sessions on different ptys",
      ssh_sessions([("sshd: ilia@pts/2", 900), ("sshd: ilia@pts/3", 900)]), 2)
check("duplicates on one pty collapse",
      ssh_sessions([("sshd: ilia@pts/2", 900), ("sshd: ilia@pts/2", 901)]), 1)
check("an unrelated process does not count",
      ssh_sessions([("bash", 900), ("sshd: ilia@pts/2", 900)]), 1)

# And the detector itself, on the lines OpenSSH writes: since 9.8 a session is
# a process of its own, sshd-session, which `pgrep -x sshd` did not find and
# whose line does not start with "sshd:" — Debian 13 and macOS among others.
# pgrep is faked with the processes, and their lines with them.
def bash_ssh(procs):
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "keepawake")
    fn = subprocess.run(["sed", "-n", "/^count_ssh() {/,/^}$/p", script],
                        capture_output=True, text=True).stdout
    root = tempfile.mkdtemp(prefix="keepawake-test-ssh-")
    names = {}
    for pid, (comm, line) in enumerate(procs, 100):
        names.setdefault(comm, []).append(pid)
        os.makedirs(os.path.join(root, str(pid)))
        with open(os.path.join(root, str(pid), "cmdline"), "w") as fh:
            fh.write(line.replace(" ", "\0"))
    pgrep = ("pgrep() { local p; for n in ${2//|/ }; do case $n in %s esac; done; }"
             % " ".join("%s) echo %s ;;" % (n, " ".join(map(str, pids)))
                        for n, pids in names.items()))
    cmdline = "proc_cmdline() { tr '\\0' ' ' < %s/$1/cmdline; }" % shlex.quote(root)
    body = "\n".join([fn, pgrep, cmdline, "count_ssh"])
    try:
        return subprocess.run(["bash", "-c", body], capture_output=True, text=True).stdout.strip()
    finally:
        shutil.rmtree(root, ignore_errors=True)


check("an OpenSSH 10 session is counted",
      bash_ssh([("sshd", "sshd: /usr/sbin/sshd [listener] 0 of 10-100 startups"),
                ("sshd-session", "sshd-session: ilia [priv]"),
                ("sshd-session", "sshd-session: ilia@pts/0")]), "1")
check("a session before OpenSSH 9.8 is counted still",
      bash_ssh([("sshd", "sshd: /usr/sbin/sshd -D [listener] 0 of 10-100 startups"),
                ("sshd", "sshd: ilia [priv]"), ("sshd", "sshd: ilia@pts/2")]), "1")


# --------------------------------------------------------- the bash counters

# We check the detector's functions as they are, pulling them out of the script:
# duplicating their logic in the test would mean checking a copy rather than what
# actually runs.
def bash_count(func, fake_procs="", snapshot=None, overrides=None):
    snapshot = snapshot or os.path.join(tempfile.gettempdir(),
                                        "keepawake-test-snapshot")
    # We pull not one function but everything it rests on: count_claude uses
    # ppid_of, LOG_DIR and the CPU constants, and without them it behaves
    # differently from the real script.
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "bin", "keepawake")
    parts = []
    for expr in ("/^LOG_DIR=/p", "/^DEV_PORT=/p",
                 "/^SOFT_SNAPSHOT=/p", "/^SOFT_SNAPSHOT_NEW=/p",
                 "/^CLAUDE_PROJECTS=/p", "/^CLAUDE_FRESH_MINUTES=/p",
                 "/^CLAUDE_REMEMBER_MINUTES=/p",
                 "/^VSCODE_HISTORY=/p", "/^DEV_LOG_REL=/p",
                 "/^have()/,/^}/p",
                 # The soft holders' sign of activity: the previous run's
                 # snapshot and a comparison against it. Without them the count_
                 # functions do not run at all.
                 "/^read_snapshot/,/^}/p", "/^remember/,/^}/p",
                 "/^grew/,/^}/p",
                 "/^transcript_size/,/^}/p", "/^sclaude_states/,/^}/p",
                 "/^%s/,/^}/p" % func):
        parts.append(subprocess.run(["sed", "-n", expr, script],
                                    capture_output=True, text=True).stdout)
    snippet = "source %s\n" % shlex.quote(PROCINFO) + "\n".join(p for p in parts if p.strip())
    # A snapshot of our own rather than one shared with the real detector:
    # otherwise the count depends on what the timer saw a minute ago, and the
    # test flickers along with it.
    #
    # run_once moves the snapshot rather than the count_ functions themselves:
    # they only accumulate into .new. We repeat that move here, otherwise a
    # second call in a row would compare itself against emptiness and count the
    # holder as new every time.
    body = "\n".join([
        snippet,
        'SOFT_SNAPSHOT=%s' % shlex.quote(snapshot),
        'SOFT_SNAPSHOT_NEW="$SOFT_SNAPSHOT.new"',
        ': > "$SOFT_SNAPSHOT_NEW"',
        "\n".join('%s=%s' % (k, shlex.quote(v))
                   for k, v in (overrides or {}).items()),
        fake_procs,
        func,
        'mv -f "$SOFT_SNAPSHOT_NEW" "$SOFT_SNAPSHOT"',
    ])
    out = subprocess.run(["bash", "-c", body], capture_output=True, text=True)
    return out.stdout.strip()


# Funnel's relays carry the menu app and the bot's own reachability checks;
# active as they are, they are not someone working at the machine.
_ts = json.dumps({"Peer": {
    "a": {"HostName": "funnel-ingress-node", "Active": True, "Tags": ["tag:ingress"]},
    "b": {"HostName": "phone", "Active": True},
    "c": {"HostName": "tablet", "Active": False}}})
check("tailnet traffic leaves funnel's relays out",
      bash_count("count_tailscale",
                 fake_procs="tailscale() { printf '%%s' %s; }" % shlex.quote(_ts)), "1")

# An open session waiting for input is not work. That is exactly why the laptop
# once did not sleep until morning: the claude process lived from the evening on,
# the detector extended the deadline every minute, and no warning came — the
# deadline moved forward faster than it approached the threshold.
#
# The sign of work is a growing conversation transcript rather than a live
# process or its CPU time. The transcript grows from the conversation: a session
# waiting for input appends nothing to it. The fuss of excluding ourselves and
# our ancestors fell away with it — the detector is started from under claude
# among other places, and by processes counting itself produced an endless
# hold.
ka_body = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "bin", "keepawake")).read()
check_true("claude's busyness is measured by the transcript",
           "CLAUDE_PROJECTS" in ka_body)
# The size specifically rather than the modification time: an open and forgotten
# session touches its transcript every half hour without appending anything. By
# mtime it looked like work and extended the deadline by an hour — the laptop
# would not sleep for days.
check_true("the sign of work is the transcript's size, not its mtime",
           "-printf '%s %p" in ka_body)
check_true("the previous run's snapshot is kept", "SOFT_SNAPSHOT" in ka_body)
check_true("old transcripts are cut off by freshness",
           "CLAUDE_FRESH_MINUTES" in ka_body)
# bfs, which stands here in place of GNU find, does not understand relative
# stamps like "-5 min" and silently finds nothing — the holder would always go
# dark. We check the selection itself rather than the absence of the word: it
# legitimately lives in the comment explaining why it will not do.
check_true("freshness is selected with -mmin",
           '-mmin "-$CLAUDE_FRESH_MINUTES"' in ka_body)


# We fake the transcripts on disk: count_claude looks only at them, and there is
# no need to start a real claude session for a test.
def with_transcripts(files, snapshot, projects=None):
    """files: {session name: how many seconds ago it was modified}."""
    projects = projects or tempfile.mkdtemp(prefix="keepawake-test-")
    proj = os.path.join(projects, "-home-test")
    os.makedirs(proj, exist_ok=True)
    now = time.time()
    for name, age in files.items():
        path = os.path.join(proj, "%s.jsonl" % name)
        with open(path, "w") as fh:
            fh.write("{}\n")
        os.utime(path, (now - age, now - age))
    return projects, bash_count("count_claude", snapshot=snapshot,
                                overrides={"CLAUDE_PROJECTS": projects})


snap_tr = os.path.join(tempfile.gettempdir(), "keepawake-test-transcripts")
if os.path.exists(snap_tr):
    os.unlink(snap_tr)

# A fresh transcript not yet in the snapshot is work: there is nothing to judge
# by, and the better way to be wrong is towards "do not sleep in the middle of
# the work".
projects, out = with_transcripts({"live": 1}, snap_tr)
check("a fresh transcript counts as work", int(out), 1)

# The same transcript, unchanged since the previous run, is silence.
_, out = with_transcripts({}, snap_tr, projects=projects)
check("the transcript is not growing — the session does not hold", int(out), 0)

# A touch without a write is not work. A forgotten session behaves exactly that
# way: it touches the file every half hour without appending a line.
os.utime(os.path.join(projects, "-home-test", "live.jsonl"), None)
_, out = with_transcripts({}, snap_tr, projects=projects)
check("a touch without a write does not hold", int(out), 0)

# An appended line, however, is work.
with open(os.path.join(projects, "-home-test", "live.jsonl"), "a") as fh:
    fh.write('{"x":1}\n')
_, out = with_transcripts({}, snap_tr, projects=projects)
check("the transcript grew — the session holds again", int(out), 1)

# A transcript that fell out of the freshness window and came back through a
# touch is not a new session. The snapshot has to remember its size until the
# file becomes really old.
#
# Without that memory you got a sawtooth: five minutes of silence and the key is
# gone from the snapshot; a touch without a write and the file is back in the
# window with no key, so "first appearance" counts as work. A forgotten session
# extended the deadline that way every half hour, even after touches had stopped
# counting as work in themselves.
snap_gap = os.path.join(tempfile.gettempdir(), "keepawake-test-gap")
if os.path.exists(snap_gap):
    os.unlink(snap_gap)
projects_gap, out = with_transcripts({"gap": 1}, snap_gap)
check("a fresh transcript counts as work (the window)", int(out), 1)

path_gap = os.path.join(projects_gap, "-home-test", "gap.jsonl")
old_time = time.time() - 10 * 60
os.utime(path_gap, (old_time, old_time))
_, out = with_transcripts({}, snap_gap, projects=projects_gap)
check("one that fell out of the window does not hold", int(out), 0)
check_true("the size of the one that fell out is kept in the snapshot",
           any(line.startswith("claude:gap ")
               for line in open(snap_gap).read().splitlines()))

os.utime(path_gap, None)          # a touch without a write — the file is fresh again
_, out = with_transcripts({}, snap_gap, projects=projects_gap)
check("one that came back into the window does not count as a new session", int(out), 0)


# A forgotten session: the transcript is there but the last entry is old. That is
# exactly what an sclaude step that was opened and left looks like.
snap_old = os.path.join(tempfile.gettempdir(), "keepawake-test-old")
if os.path.exists(snap_old):
    os.unlink(snap_old)
_, out = with_transcripts({"forgotten": 3600}, snap_old)
check("a forgotten session does not hold", int(out), 0)

# Two sessions at once are two holders: one leaving must not put out the
# other.
snap_two = os.path.join(tempfile.gettempdir(), "keepawake-test-two")
if os.path.exists(snap_two):
    os.unlink(snap_two)
_, out = with_transcripts({"one": 1, "two": 1}, snap_two)
check("two live sessions are counted separately", int(out), 2)



# The command's name in /proc/PID/stat sits in brackets and may contain spaces —
# field 4 is then not the ppid but a piece of the name. A live example from this
# machine: "npm exec chrome", where field 4 is "chrome)". Walking up the
# ancestors died on that, and with it the exclusion of our own session, meaning
# the hold would never end.
#
# We set a name with spaces through prctl(PR_SET_NAME): exec -a changes argv[0]
# while it is comm that reaches stat, so faking it through argv will not do
# here. The parent is procinfo's proc_parent now. Linux only: macOS has no
# stat file to misread, and its ps gives the ppid as a field of its own.
if os.path.isdir("/proc"):
    spaced = subprocess.Popen([sys.executable, "-c",
                               "import ctypes, time\n"
                               "ctypes.CDLL('libc.so.6').prctl(15, b'npm exec chrome', 0, 0, 0)\n"
                               "time.sleep(15)\n"])
    # Waited for rather than slept on: with the suite running in parallel the
    # child took longer than a fixed pause to rename itself, and every check
    # below read the interpreter's own name.
    deadline = time.time() + 10
    comm = ""
    while time.time() < deadline:
        try:
            comm = open("/proc/%d/comm" % spaced.pid).read().strip()
        except OSError:
            comm = ""
        if comm == "npm exec chrome":
            break
        time.sleep(0.1)
    try:
        check("comm really does contain spaces", comm, "npm exec chrome")

        got = subprocess.run(["bash", "-c", "source %s\nproc_parent %d"
                              % (shlex.quote(PROCINFO), spaced.pid)],
                             capture_output=True, text=True).stdout.strip()
        check("proc_parent returns the parent for a name with spaces", got, str(os.getpid()))

        bad = subprocess.run(
            ["bash", "-c", "awk '{print $4}' /proc/%d/stat" % spaced.pid],
            capture_output=True, text=True).stdout.strip()
        check_true("field 4 of stat is unreliable for such a name", not bad.isdigit())
    finally:
        spaced.terminate()
        spaced.wait(timeout=5)


# ------------------------------------------- status in systemd's environment

# The fourth case in a row of "works in the terminal, breaks under systemd": the
# service's PATH contains neither ~/.local/bin nor the Windows paths. status
# reported "PowerShell not running" even though the process was alive — because
# tasklist.exe could not be found. Checking for the Windows side with a command
# that is itself missing means always getting the same wrong answer.
script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                      "bin", "keepawake")
bare = subprocess.run(
    ["env", "-i", "HOME=" + os.path.expanduser("~"), "USER=" + os.environ.get("USER", "ilia"),
     "PATH=/usr/local/bin:/usr/bin:/bin", script, "status"],
    capture_output=True, text=True, timeout=60).stdout

# The HEALTH section is always in the output — that is what we check on. The
# Windows details unfold only on a failure, and looking for them would mean
# testing what broke rather than that status did not lie.
plain = re.sub(r"\x1b\[[0-9;]*m", "", bare)
sys_line = next((l for l in plain.splitlines() if "HEALTH" in l), "")
check_true("status prints the HEALTH section", bool(sys_line))
# An apostrophe inside a single-quoted printf once ran the heading of the
# human's commands into the lines below it: they vanished, and a stray "\s"
# was left in the status in Telegram.
for line in ("   The human's commands", "• manual extension", "• decision by button"):
    check_true("status prints %r" % line.strip(), line in plain)
win_line = next((l for l in plain.splitlines() if "Windows" in l and "•" in l), "")
if os.path.exists("/mnt/c/Windows/System32/tasklist.exe"):
    # Neither the traffic light nor the section's line must report the Windows
    # side dead when the cause is an unreachable tasklist.exe. We look at them
    # rather than the whole output: SSH says "not running" about itself too, and
    # confusing the two means catching someone else's failure instead of ours.
    check_true("under a bare PATH it does not report a false \"not running\"",
               "the Windows side is not holding" not in sys_line
               and "not running" not in win_line)
# The "could not ask" branch cannot be reproduced through PATH: the path to
# System32 is a constant in the script, and tasklist.exe is found even under
# env -i. So we substitute winexe itself — otherwise the "not knowing is not
# green" check would always be true and would guard nothing.
probe = r"""
eval "$(sed -n '/^cmd_status() {/,/^}$/p' %s)"
eval "$(sed -n '/^win_log() {/,/^}$/p' %s)"
eval "$(sed -n '/^human_left() {/,/^}$/p' %s)"
NOW=$(date +%%s)
state() { case "$1" in
  get) printf '%%s\n' $((NOW+3600)) $((NOW-40)) 1 "" False "09:00" 0 0 0 0 0 0 0 0 0;;
  const) echo 900;; hold) return 0;; esac; }
unit_state() { echo active; }
for f in ssh code_session tailscale claude sclaude dev vscode code_server; do
  eval "count_$f(){ echo 0; }"
done
winexe() { return 127; }
systemctl() { return 0; }
ss() { echo "LISTEN 0 128 100.0.0.1:22 0.0.0.0:*"; }
cmd_status
""" % (script, script, script)
unknown = subprocess.run(["bash", "-c", probe],
                         capture_output=True, text=True, timeout=60).stdout
check_true("an unreachable tasklist does not give a green light",
           "🟡" in unknown and "has not been checked" in unknown)
check_true("an unreachable tasklist is not passed off as a breakage",
           "🔴 HEALTH" not in unknown)

# Links inside holder names. The script marks them with control characters and
# the bot turns them into an <a href> — a divergence between these two places
# shows up nowhere else: in the terminal the markers unfold, in Telegram they
# stay as visible rubbish or end up as a 400 error.
raw = subprocess.run([script, "status", "--raw"],
                     capture_output=True, text=True, timeout=60).stdout
if "\x01" in raw:
    marked = [l for l in raw.splitlines() if "\x01" in l]
    check_true("the link marker is closed entirely",
               all("\x02" in l and "\x03" in l for l in marked))
    # Telegram rejects an <a href> on anything that does not look like a link,
    # rejecting the whole message with a 400 error — the address has to be a URL
    # with a scheme.
    addrs = re.findall("\x01([^\x02]*)\x02", raw)
    check_true("the addresses are URLs with a scheme",
               all(re.match(r"[a-z]+://", a) for a in addrs))
    # There must be no markers in the terminal: they unfold into brackets.
    plainrun = subprocess.run([script, "status"],
                              capture_output=True, text=True, timeout=60).stdout
    check_true("no markers are left in the terminal",
               not any(c in plainrun for c in "\x01\x02\x03"))
    check_true("in the terminal the address shows in brackets",
               all("(%s)" % a in plainrun for a in addrs))

# And status itself must not die with a non-zero code in such an environment.
rc = subprocess.run(
    ["env", "-i", "HOME=" + os.path.expanduser("~"), "USER=" + os.environ.get("USER", "ilia"),
     "PATH=/usr/local/bin:/usr/bin:/bin", script, "status"],
    capture_output=True, text=True, timeout=60).returncode
check("status does not die under a bare PATH", rc, 0)


# ---------------------------------------------------------- the Windows user

# Under the systemd timer PATH contains no Windows paths, and cmd.exe is not
# found there: the detector died on every run of the timer while working
# flawlessly from the terminal. Determining the name has to survive an empty
# PATH.
#
# Only where there is a Windows drive: on plain Linux there is no Windows user to
# find, and the state lives elsewhere (tests/keepawake-linux.py covers that).
saved_path = os.environ.get("PATH", "")
if os.path.isdir("/mnt/c/Windows"):
    try:
        os.environ["PATH"] = "/usr/bin:/bin"
        check_true("the Windows user's name is found without cmd.exe in PATH",
                   bool(state.win_user()))
        # The path the bot would use, computed only: the test's own state
        # stands in for it everywhere else.
        own_state = os.environ.pop("KEEPAWAKE_STATE", None)
        try:
            check_true("the state's path is assembled without cmd.exe",
                       state.state_path().startswith("/mnt/c/Users/"))
        finally:
            os.environ["KEEPAWAKE_STATE"] = own_state
    finally:
        os.environ["PATH"] = saved_path

# An explicit setting overrides the search — that is what the tests use and what
# can save you on a machine with several profiles.
os.environ["KEEPAWAKE_WIN_USER"] = "someone"
try:
    check("KEEPAWAKE_WIN_USER takes priority", state.win_user(), "someone")
finally:
    os.environ.pop("KEEPAWAKE_WIN_USER", None)


# --------------------------------------------------------------------- time

# Everything decisions are made by has to stay a whole epoch: a string here will
# one day slip into a comparison and break it silently.
with sandbox() as box:
    with state.locked() as data:
        extend(data, NOW)
        touch(data, NOW)
    saved = json.load(open(box.path))
    check_true("until_ts is an integer", isinstance(saved["until_ts"], int))
    check_true("updated_ts is an integer", isinstance(saved["updated_ts"], int))
    check_true("the local label is a string", isinstance(saved["until_local"], str))
    check("the local label does not leak into the logic",
          should_hold(saved, NOW), True)


# -------------------------------------------------------------- concurrency

# The main test. Two processes write the state in a loop while a reader reads a
# thousand times: not one piece of broken JSON and not one lost extension.
with sandbox() as box:
    with state.locked() as data:
        touch(data, NOW)

    writer = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "keepawake", "state.py")
    env = dict(os.environ)

    def hammer(seconds):
        for _ in range(12):
            subprocess.run([sys.executable, writer, "extend", str(seconds)],
                           env=env, capture_output=True)

    torn = []
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            try:
                with open(box.path, "r") as fh:
                    json.load(fh)
            except ValueError:
                torn.append(1)          # we read half the file
            except OSError:
                pass

    watcher = threading.Thread(target=reader)
    watcher.start()
    threads = [threading.Thread(target=hammer, args=(s,)) for s in (600, 1200)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stop.set()
    watcher.join()

    check("not a single torn read", len(torn), 0)
    final = read(box.path)
    check_true("the state stayed valid", final["version"] == VERSION)
    # Both writers extended from "now"; the longer of them had to survive,
    # because extend takes the max rather than the last thing written.
    check_true("the extension was not lost",
               final["until_ts"] >= int(time.time()) + 1100)

    leftovers = [n for n in os.listdir(box.dir) if ".tmp." in n]
    check("the temporary files are cleared away", leftovers, [])


# ---------------------------------------------------------------- CLI

with sandbox() as box:
    env = dict(os.environ)
    writer = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "keepawake", "state.py")

    def run(*args):
        return subprocess.run([sys.executable, writer] + list(args),
                              env=env, capture_output=True, text=True)

    run("holders", "claude=1", "ssh=0", "code=0")
    saved = read(box.path)
    check("holders recorded the counter", saved["holders"]["claude"]["count"], 1)
    check_true("holders extended the deadline", saved["until_ts"] > int(time.time()) + 3000)

    out = run("get", "holders.claude.count")
    check("get fetches a nested field", out.stdout.strip(), "1")

    check("hold returns 0 while holding", run("hold").returncode, 0)

    run("release")
    saved = read(box.path)
    check("release sets the decision", saved["decision"], "sleep")
    check_true("release drops the hold", saved["until_ts"] <= int(time.time()))
    check("hold returns 1 with no hold", run("hold").returncode, 1)

    # The refusal holds while the detector runs with live holders.
    run("holders", "claude=1")
    saved = read(box.path)
    check_true("a refusal stops the detector extending",
               saved["until_ts"] <= int(time.time()))

    # A manual extension lifts the refusal — the human changed their mind.
    run("extend", "3600")
    saved = read(box.path)
    check("a manual extension lifts the refusal", saved["decision"], "")
    check_true("the manual extension restored the deadline",
               saved["until_ts"] > int(time.time()) + 3000)


# ------------------------------------------------------------- the daemon

# We check the daemon whole but without the network: the bot is substituted,
# while parsing an update and deciding are pure functions of the parsed JSON,
# which is what makes them checkable.
class FakeBot(object):
    made = 0

    def __init__(self):
        self.sent = []
        self.edits = []
        self.answers = []
        self.anchors = []
        self.asks = []
        self.deletes = []
        self.unbuttoned = []
        self.threads = []
        self.topics = {}
        self.renames = []
        self.deleted_topics = []
        self.pins = []
        self.no_topics = False
        self.chat_id = 12345
        self.thread = 0
        self.last_error = ""
        # Set to make sends fail as the network does, not as a lost topic.
        self.offline = False

    def send(self, text, kb=None, quiet=False, thread=None):
        # quiet as the third element rather than a separate list: the checks
        # take sent[i][0] and [1], and an appended tail does not touch them.
        # The topic is kept apart for the same reason.
        thread = self.thread if thread is None else thread
        if self.offline:
            self.last_error = "timed out"
            return 0
        if thread and thread not in self.topics:
            self.last_error = "bad request: message thread not found"
            return 0
        self.last_error = ""
        self.sent.append((text, kb, quiet))
        self.threads.append(thread)
        return 777

    def send_widget(self, html, data, caption, keyboard=None, quiet=False, thread=None,
                    above=False):
        # Kept apart from sent: the checks on messages count those alone.
        if self.offline:
            self.last_error = "timed out"
            return 0
        self.widgets = getattr(self, "widgets", []) + [(caption, data, quiet)]
        return 779

    def widget_data(self, mid, data):
        self.widget_states = getattr(self, "widget_states", []) + [(mid, data)]
        return not self.offline

    def caption(self, mid, text, keyboard=None):
        self.edits.append((mid, text))
        return not self.offline

    def answer_widget(self, qid, data=None):
        self.answers.append((data, False))

    def create_topic(self, name):
        if self.no_topics:
            # Threaded Mode is off.
            self.last_error = "bad request: the chat is not a forum"
            return 0
        if self.offline:
            self.last_error = "timed out"
            return 0
        # Unique across every FakeBot: a topic made again must not take a
        # neighbour's id.
        FakeBot.made += 1
        thread = 900 + FakeBot.made
        self.topics[thread] = name
        return thread

    def pin(self, mid):
        self.pins.append(mid)

    def rename_topic(self, thread, name):
        self.renames.append((thread, name))
        self.topics[thread] = name

    def delete_topic(self, thread):
        if self.offline:
            return False
        self.deleted_topics.append(thread)
        self.topics.pop(thread, None)
        return True

    def edit(self, mid, text, kb=None):
        self.edits.append((mid, text))
        return not self.offline

    def unbutton(self, mid, kb=None):
        self.unbuttoned.append(mid)

    def delete(self, mid):
        # Whether Telegram let it go: a message older than 48 hours is not.
        if not mid:
            return False
        self.deletes.append(mid)
        return not getattr(self, "too_old", False)

    def answer(self, cid, text=None, alert=False):
        self.answers.append((text, alert))

    def ask(self, text, placeholder):
        self.asks.append((text, placeholder))
        return 778

    def anchor(self, text):
        self.anchors.append(text)

    def commands(self, online=None):
        self.listed = online

    def menu_button(self):
        pass

    def describe(self):
        pass


with sandbox() as box:
    os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
    os.environ["KEEPAWAKE_CHAT_ID"] = "12345"
    # Public DNS is never asked: a funnel's name counts as published unless
    # a check says otherwise. The real one is kept for the check of it.
    REAL_NAME_PUBLISHED = phone_access.name_published
    phone_access.name_published = lambda host: True
    # The probe answers at once here; the loop runs it in a thread.
    phone_access.PROBE_ASYNC = False
    # Nor is the machine's funnel ever looked at for the after-boot switch:
    # it would be turned off for real. The check that tests it says so.
    sleep_warning.BOOT_LOOKED[0] = True

    bot = FakeBot()
    handler = handling.Handler(bot)
    now = int(time.time())

    with state.locked() as st:
        extend(st, now, WARN_BEFORE)
        touch(st, now)
    until = read()["until_ts"]

    sleep_warning.check_warning(bot)
    check("the warning was sent once", len(bot.sent), 1)
    check("the deadline's stamp is recorded", read()["warned_for_ts"], until)
    check_true("the buttons carry the deadline",
               all(str(until) in b["callback_data"] for b in bot.sent[0][1][0]))

    sleep_warning.check_warning(bot)
    check("we do not warn twice", len(bot.sent), 1)

    # A press on yesterday's message must not extend the hold today.
    answers_before = len(bot.answers)
    handler.callback({"id": "c1", "data": "extend:1", "message": {"message_id": 5}})
    check("a stale callback gives an alert", bot.answers[-1],
          (i18n.t("sleep.stale"), True))
    # Telegram takes one answer per press: a silent one first would swallow it.
    check("as the press's only answer", len(bot.answers) - answers_before, 1)
    check("a stale callback did not touch the deadline", read()["until_ts"], until)

    # A review key on a message that no longer has them (review_keys.py): one
    # answer saying the review is over, and the buttons go.
    answers_before = len(bot.answers)
    handler.callback({"id": "rv", "data": "rv:pass", "message": {"message_id": 4242}})
    check("an old review key is answered once, as over",
          bot.answers[answers_before:], [(i18n.t("rv.gone"), False)])
    check("and loses its buttons", bot.unbuttoned[-1], 4242)

    answers_before = len(bot.answers)
    handler.callback({"id": "c2", "data": "extend:%d" % until,
                      "message": {"message_id": 6}})
    check("a fresh press is answered once too", len(bot.answers) - answers_before, 1)
    after = read()
    check_true("a fresh callback extended it", after["until_ts"] > until)
    check("the decision is recorded", after["decision"], "extend")

    current = read()["until_ts"]
    handler.callback({"id": "c3", "data": "sleep:%d" % current,
                      "message": {"message_id": 7}})
    after = read()
    check("the refusal is recorded", after["decision"], "sleep")
    check("after a refusal we do not hold", should_hold(after, int(time.time())), False)
    check_true("after a refusal the deadline is not in the future", after["until_ts"] <= int(time.time()) + 1)

    # A restart: the daemon kills itself, and only the next process can report
    # "I am back". The errand lives in the state because there is nowhere to
    # remember it in a dying process's memory.
    bot2 = FakeBot()
    with state.locked() as st:
        st["restart_notify"] = 42
        st["restart_from_pid"] = os.getpid() + 100000   # certainly somebody else's pid
    menus.report_restart(bot2)
    check("the restart was reported", len(bot2.edits), 1)
    check("reported into the same message", bot2.edits[0][0], 42)
    check("the errand is cleared", read()["restart_notify"], 0)

    # A repeat call stays quiet: otherwise every restart of the daemon (and it
    # has Restart=always) would send a message nobody asked for.
    menus.report_restart(bot2)
    check("with no errand it stays quiet", len(bot2.edits), 1)

    # The same process — the restart has not happened yet, it is too early to
    # report.
    with state.locked() as st:
        st["restart_notify"] = 43
        st["restart_from_pid"] = os.getpid()
    menus.report_restart(bot2)
    check("our own pid does not count as a restart", len(bot2.edits), 1)
    with state.locked() as st:
        st["restart_notify"] = 0
        st["restart_from_pid"] = 0

    check_true("uptime_of gives a number", isinstance(shell.uptime_of(1), int))

    # --- the keyboard below the input box ----------------------------------
    #
    # It is set once per language rather than at every start: it only arrives
    # together with a message, and the daemon restarts both by a button in the
    # menu and with the system. A repeat would mean a message in the chat on
    # every restart.
    bot3 = FakeBot()
    with state.locked() as st:
        st["anchor_lang"] = ""
    menus.ensure_anchor(bot3)
    check("the keyboard is set", len(bot3.anchors), 1)
    menus.ensure_anchor(bot3)
    check("we do not set it twice", len(bot3.anchors), 1)

    # A change of language has to replace it: the button's caption would stay in
    # the old one.
    was = i18n.current()
    i18n.set_lang("en" if was == "ru" else "ru")
    menus.ensure_anchor(bot3)
    check("after a change of language we set it again", len(bot3.anchors), 2)
    i18n.set_lang(was)

    # Pressing the button opens the menu — in the current language and in the
    # previous one: the person's keyboard may have stayed labelled the old
    # way.
    from keepawake.i18n import STRINGS
    for label in STRINGS["menu.button"]:
        check_true("the '%s' button is recognised" % label,
                   menus.is_menu_button(label))
    check("unrelated text is not a button",
          menus.is_menu_button("23:30"), False)

    # The button must not be swallowed by the time parsing: having pressed it in
    # the "until what time" dialogue, a person expects the menu rather than "I
    # did not understand the time".
    bot4 = FakeBot()
    h4 = handling.Handler(bot4)
    with state.locked() as st:
        st["awaiting"] = "awake_until"
    h4.message({"text": STRINGS["menu.button"][0]})
    check("the button in the dialogue opens the menu", len(bot4.sent), 1)
    check("the button clears the wait", read().get("awaiting"), "")

    # We raise the input box only when we are waiting for text. Usually a person
    # presses buttons here and the phone's keyboard is in the way; for the
    # question about a time it is the other way round.
    bot6 = FakeBot()
    h6 = handling.Handler(bot6)
    state.write(blank())
    h6.callback({"id": "a", "data": "menu_extend", "message": {"message_id": 1}})
    check("the menu does not raise the input box", len(bot6.asks), 0)
    h6.callback({"id": "a", "data": "awake_until", "message": {"message_id": 1}})
    check("the question about a time raises the box", len(bot6.asks), 1)
    check("the hint names the format", bot6.asks[0][1], i18n.t("awake.hint"))
    check("the question kept its 'back' button", len(bot6.edits), 2)

    # A missed format means asking again with the box ready rather than with an
    # ordinary message: otherwise the person opens the keyboard by hand once
    # more.
    h6.message({"text": "a quarter past seven"})
    check("an unparsed time asks again with the box", len(bot6.asks), 2)
    check("an unparsed time does not clear the wait",
          read().get("awaiting"), "awake_until")
    h6.message({"text": "23:30"})
    check("a parsed time does not raise the box", len(bot6.asks), 2)
    check("a parsed time clears the wait", read().get("awaiting"), "")

    # Every section reachable by buttons has a command, and each has to resolve
    # to an existing method: the list in setMyCommands is built from the same
    # table, and a typo in it would become a suggestion for a command that
    # answers "unknown command".
    from keepawake.i18n import STRINGS as CMDS
    for cname, (cmethod, ckey) in handling.COMMANDS.items():
        check_true("/%s leads to a method" % cname,
                   hasattr(handling.Handler, cmethod))
        check_true("/%s is described in i18n" % cname, ckey in CMDS)
    check("/start opens the same as /menu",
          handling.COMMANDS["start"], handling.COMMANDS["menu"])

    bot7 = FakeBot()
    h7 = handling.Handler(bot7)
    state.write(blank())
    for cname in ("menu", "status", "awake", "chrome", "code", "sclaude",
                  "settings"):
        before = len(bot7.sent)
        h7.message({"text": "/" + cname})
        check("/%s answers" % cname, len(bot7.sent), before + 1)

    # Arguments and the @bot_name must not get in the parsing's way: Telegram
    # appends the name itself when a command is chosen from the suggestions.
    before = len(bot7.sent)
    h7.message({"text": "/status@keepawake_bot"})
    check("a command with an @name is parsed", len(bot7.sent), before + 1)
    before = len(bot7.sent)
    h7.message({"text": "/status and something else"})
    check("a command with a tail is parsed", len(bot7.sent), before + 1)

    # /extend extends and /sleep releases — the same as the buttons.
    now7 = int(time.time())
    h7.message({"text": "/extend"})
    check_true("/extend extends", read()["until_ts"] >= now7 + HOLD_SECONDS - 5)
    h7.message({"text": "/sleep"})
    after7 = read()
    check("/sleep sets the refusal", after7["decision"], "sleep")
    check("/sleep drops the hard hold", after7["hard_hold"], False)
    check("after /sleep we do not hold", should_hold(after7, int(time.time())), False)

    # An unknown command still answers with the menu rather than staying
    # quiet.
    before = len(bot7.sent)
    h7.message({"text": "/nosuchcommand"})
    check("an unknown command answers", len(bot7.sent), before + 1)
    check("an unknown command gives the menu", bot7.sent[-1][1], menus.chat_menu()[1])

    # A command beats an open question about a time — otherwise there would be
    # no way out of a dialogue begun by mistake except the right answer.
    with state.locked() as st:
        st["awaiting"] = "awake_until"
    h7.message({"text": "/status"})
    check("a command clears the wait", read().get("awaiting"), "")

    # --- the sleep submenu -------------------------------------------------
    now = int(time.time())
    state.write(blank())
    h5 = handling.Handler(FakeBot())
    h5.callback({"id": "a", "data": "awake:14400", "message": {"message_id": 1}})
    check_true("extending by four hours", read()["until_ts"] >= now + 14400)
    h5.callback({"id": "a", "data": "awake:3600", "message": {"message_id": 1}})
    check_true("a shorter deadline does not shorten it", read()["until_ts"] >= now + 14400)
    h5.callback({"id": "a", "data": "awake_forever", "message": {"message_id": 1}})
    check_true("'for ever' holds longer than a day",
               read()["until_ts"] > now + 86400)
    check_true("'for ever' is still under STALE_AFTER",
               should_hold(read(), now + STALE_AFTER + 1) is False)
    h5.callback({"id": "a", "data": "awake_release", "message": {"message_id": 1}})
    after = read()
    check("releasing sets the refusal", after["decision"], "sleep")
    check("after releasing we do not hold", should_hold(after, int(time.time())), False)

    # Parsing a time: one that has passed today means tomorrow, otherwise a
    # request for "until 7:00" at night would mean a deadline in the past, that
    # is instant sleep.
    base = int(datetime.datetime(2026, 9, 6, 22, 0).timestamp())
    check_true("an evening time is today",
               holding.parse_hhmm("23:30", base) == int(
                   datetime.datetime(2026, 9, 6, 23, 30).timestamp()))
    check_true("a morning time is tomorrow",
               holding.parse_hhmm("7:00", base) == int(
                   datetime.datetime(2026, 9, 7, 7, 0).timestamp()))
    for bad in ("25:00", "12:99", "nonsense", ""):
        check("the rubbish %r is rejected" % bad, holding.parse_hhmm(bad, base), 0)

    # --- a manual extension: the mark and the return to usual behaviour ----
    #
    # From the outside a manual deadline is indistinguishable from the usual
    # hour — the same until_ts. The mark exists so that status can explain "why
    # until 23:00 if a single claude is alive", and it has to go out by itself
    # without leaving the system in a special mode.
    now = int(time.time())
    st = blank()
    extend(st, now, 3 * 3600, manual=True)
    touch(st, now)
    check_true("the manual deadline is marked", state.manual_until(st, now) > 0)
    check("the stamp equals the deadline", state.manual_until(st, now), st["until_ts"])

    # An automatic extension does not set the mark: otherwise every hour of
    # claude's work would look like the human's decision.
    auto = blank()
    extend(auto, now)
    touch(auto, now)
    check("the detector does not set the stamp", state.manual_until(auto, now), 0)

    # The return to normal. There are no holders: the deadline plays out and
    # goes out along with the mark, and the usual calculation applies from
    # then on.
    after = now + 3 * 3600
    # The detector is alive all this time and refreshes the heartbeat once a
    # minute — without that should_hold would reject the state by STALE_AFTER,
    # and what was checked would be a stale file rather than the mark.
    touch(st, after - 60)
    check_true("we hold until the end", should_hold(st, after - 60))
    touch(st, after + 1)
    check("after the end we do not hold", should_hold(st, after + 1), False)
    check("the stamp went out by itself", state.manual_until(st, after + 1), 0)

    # The warning comes half an hour before a manual deadline too — otherwise a
    # long extension would end unasked.
    warn_at = after - WARN_BEFORE + 60
    touch(st, warn_at)
    check_true("we warn about a manual deadline too", needs_warning(st, warn_at))

    # A holder that comes back gives exactly an hour again rather than the
    # remainder of the manual deadline.
    revived = dict(st)
    extend(revived, after + 3600)
    touch(revived, after + 3600)
    check("after a manual deadline, the usual hour",
          revived["until_ts"], after + 3600 + HOLD_SECONDS)
    check("and now without the stamp", state.manual_until(revived, after + 3600), 0)

    # Lights-out clears the mark immediately: otherwise status would talk about
    # an extension the human took away from themselves.
    dropped = blank()
    extend(dropped, now, 3 * 3600, manual=True)
    dropped["until_ts"] = now
    state.drop_manual(dropped)
    check("lights-out clears the stamp", state.manual_until(dropped, now), 0)

    # The mark cannot outlive the general deadline: "release the holds" lowers
    # until_ts, and talking about a manual extension after that will not do.
    orphan = blank()
    extend(orphan, now, 3 * 3600, manual=True)
    orphan["until_ts"] = now          # the deadline was lowered and the stamp was left
    check("the stamp does not outlive the deadline", state.manual_until(orphan, now), 0)

    # A stale file cancels a manual hold too: a silent WSL can confirm nothing,
    # however distant the deadline.
    stale = blank()
    extend(stale, now, 7 * 24 * 3600, manual=True)
    touch(stale, now + 3600)          # the detector is alive
    check_true("a week-long deadline holds", should_hold(stale, now + 3600))
    touch(stale, now)                 # and now it has fallen silent
    check("a stale file beats the deadline",
          should_hold(stale, now + STALE_AFTER + 60), False)

    # --- the language switch -----------------------------------------------
    #
    # The flag's point is that it survives the next update: language_code
    # arrives with every press, and without pinning the choice would live until
    # the very first button — that is, the switch would be useless.
    state.write(blank())
    i18n.set_lang("en")
    bot5 = FakeBot()
    h6 = handling.Handler(bot5)
    en = {"from": {"language_code": "en-GB"}}

    h6.callback(dict(id="l1", data="lang:ru", message={"message_id": 1}, **en))
    check("the choice is recorded", read()["lang"], "ru")
    check("the choice is pinned", read()["lang_pinned"], True)
    check("the language switched", i18n.current(), "ru")

    handling.remember_lang({"language_code": "en-GB"})
    check("the client does not override a pinned language", i18n.current(), "ru")
    check("the pin holds", read()["lang_pinned"], True)

    h6.callback(dict(id="l2", data="lang:auto", message={"message_id": 1}, **en))
    check("the pin is removed", read()["lang_pinned"], False)
    check("the language is taken from the press", i18n.current(), "en")
    handling.remember_lang({"language_code": "ru-RU"})
    check("without a pin the client leads again", i18n.current(), "ru")

    # The profile texts ("What can this bot do?") and the commands are picked
    # by Telegram from the language of the app. A pinned language goes into
    # both slots, or a Russian app kept showing Russian to a person who had
    # chosen English.
    class Profile(botapi.Bot):
        def __init__(self):
            self.token, self.calls = "1:x", []

        def call(self, method, **params):
            cmds = params.get("commands") or [{}]
            self.calls.append((method, params.get("language_code"),
                               params.get("description") or params.get("short_description")
                               or cmds[0].get("description")))

    def profile(pin):
        state.write(blank())
        if pin:
            i18n.set_lang(pin)
            with state.locked() as st:
                st["lang"], st["lang_pinned"] = pin, True
        p = Profile()
        p.commands()
        p.describe()
        return {(m, code): text for m, code, text in p.calls}

    desc, short = i18n.STRINGS["bot.description"], i18n.STRINGS["bot.short"]
    got = profile(None)
    check("unpinned: a Russian app reads Russian",
          got[("setMyDescription", "ru")], desc[0])
    check("unpinned: every other app reads English",
          got[("setMyDescription", None)], desc[1])
    check("unpinned: commands in both languages",
          (got[("setMyCommands", "ru")], got[("setMyCommands", None)]),
          i18n.STRINGS["cmd.menu"])
    got = profile("en")
    check("pinned en: a Russian app reads English",
          (got[("setMyDescription", "ru")], got[("setMyShortDescription", "ru")]),
          (desc[1], short[1]))
    check("pinned en: a Russian app lists the commands in English",
          got[("setMyCommands", "ru")], i18n.STRINGS["cmd.menu"][1])
    got = profile("ru")
    check("pinned ru: every other app reads Russian",
          got[("setMyDescription", None)], desc[0])
    # The switch itself sets them again, without waiting for a restart.
    state.write(blank())
    bot_d = FakeBot()
    bot_d.describe = lambda: bot_d.sent.append("described")
    bot_d.commands = lambda: bot_d.sent.append("commands")
    handling.Handler(bot_d).callback(
        dict(id="l3", data="lang:en", message={"message_id": 1}, **en))
    check("a language switch sets the profile again",
          {"described", "commands"} <= set(bot_d.sent), True)

    # The language screen marks the current choice with exactly one dot —
    # otherwise it is unclear what is chosen at all.
    for pin, lang, want in (("ru", "ru", 1), ("en", "en", 1), (None, None, 1)):
        state.write(blank())
        if pin:
            i18n.set_lang(pin)
            with state.locked() as st:
                st["lang"], st["lang_pinned"] = pin, True
        marks = sum(b["text"].startswith("● ")
                    for row in menus.lang_keyboard() for b in row)
        check("one selection mark (%s)" % (pin or "auto"), marks, want)
    i18n.set_lang(was)

    # --- there is a way out of every screen --------------------------------
    #
    # The Sclaude button once opened a screen where "back" led only to the
    # repositories, and from there to Settings, that is into a branch the person
    # never opened. There must be no dead ends in either language.
    from keepawake.i18n import STRINGS as S
    backs = set(S["menu.back"])
    for lang in ("ru", "en"):
        i18n.set_lang(lang)
        screens = {
            "keepawake": holding.awake_keyboard(),
            "chrome": services.chrome_keyboard(),
            "code-server": services.code_keyboard(),
            "settings": menus.services_keyboard(),
            "docs": menus.docs_keyboard(),
            "lang": menus.lang_keyboard(),
            "repos": menus.repos_keyboard(),
            "features": sessions.features_keyboard("instruments"),
            "features-empty": sessions.features_keyboard("no-such-repo"),
        }
        for name, kb in screens.items():
            texts = [b["text"] for row in kb for b in row]
            check_true("%s/%s: there is a way out" % (lang, name),
                       any(x in backs for x in texts))
    i18n.set_lang(was)

    # Choosing a repository. sclaude works only inside a repository, and a
    # person has several — from the home directory, where systemd starts the
    # daemon, it complained "not a git repository".
    with state.locked() as st:
        st["sclaude_repo"] = ""
    check("with no choice, empty", repos.repo_choice(), "")

    with state.locked() as st:
        st["sclaude_repo"] = "/net/takogo/repo"
    check("a non-existent choice is discarded", repos.repo_choice(), "")

    real = repos.known_repos()
    if real:
        with state.locked() as st:
            st["sclaude_repo"] = real[0]
        check("a choice of an existing repository holds",
              repos.repo_choice(), real[0])
        marks = [b["text"] for row in menus.repos_keyboard() for b in row]
        check("the chosen one is marked exactly once",
              sum(1 for m in marks if m.startswith("● ")), 1)
        check("there is no 'all at once' item any more",
              any("all at once" in m for m in marks), False)

    # Parsing the sclaude status table: the menu's second level is buttons onto
    # features, and it is built from these columns.
    sample = ("FEATURE                STEP           WORKTREE\n"
              "34-sample-site         2. code        /home/u/myapp-34\n"
              "password-change        4. review      /home/u/myapp-pw\n")
    saved_run = shell.run
    shell.run = lambda cmd, timeout=25: sample
    # The buttons are built for a repository by name, and the name is looked up
    # among the git repositories in HOME. Left to the real HOME this section
    # passed only on a machine that happened to have ~/myapp checked out.
    saved_known = repos.known_repos
    repos.known_repos = lambda: ["/nonexistent/myapp"]
    try:
        feats, raw = repos.features_of("/tmp/whatever")
        check("features parsed", len(feats), 2)
        check("the feature's name", feats[0][0], "34-sample-site")
        check("the feature's step in full", feats[0][1], "2. code")
        check("the worktree separately", feats[0][2], "/home/u/myapp-34")
        check("the table's header did not get into the features",
              any(f[0] == "FEATURE" for f in feats), False)
        # A tree being removed (stop_dev's mark) is no longer offered: its
        # card would lead into a directory git is deleting.
        closing_wt = tempfile.mkdtemp()
        os.makedirs(os.path.join(closing_wt, ".sclaude", "local", "feature"))
        open(os.path.join(closing_wt, ".sclaude", "local", "feature",
                          topics.CLOSING_MARK), "w").close()
        shell.run = lambda cmd, timeout=25: sample.replace("/home/u/myapp-pw", closing_wt)
        check("a feature being removed is left out",
              [f[0] for f in repos.features_of("/tmp/whatever")[0]], ["34-sample-site"])
        shutil.rmtree(closing_wt)
        shell.run = lambda cmd, timeout=25: sample

        labels = [b["text"] for row in sessions.features_keyboard("myapp")
                  for b in row]
        check_true("the button has the name and the step", "34-sample-site — 2. code" in labels)

        # The message above the buttons is one line. An sclaude status table
        # below it would repeat the buttons: a feature's name and step stand on
        # them, there is nothing on a phone to open a worktree path with, and the
        # branch breakdown is about branches without features, that is about
        # exactly what is not in this list.
        body = repos.repo_text("myapp")
        check_true("the message has the number of features", "2" in body)
        check_true("there is no table under the header", "FEATURE" not in body)
        check_true("the worktree is not shown", "/home/u" not in body)
        check_true("there is no branch breakdown", "Branches in progress" not in body)
        check_true("the message is one line", len(body.strip().splitlines()) == 1)
        check_true("there is no path on the button",
                   not any("/home/u" in l for l in labels))

        # Every feature button addresses its own feature — otherwise a press
        # would open somebody else's. A feature's row is one button now: it
        # takes the feature's card to the feature's topic, where the step and
        # the actions are.
        datas = [b["callback_data"] for row in sessions.features_keyboard("myapp")
                 for b in row if b["callback_data"].startswith("topic:")]
        check("a callback for every feature", len(datas), 2)
        check_true("the callback carries the repository and the feature",
                   datas and datas[0] == "topic:myapp:34-sample-site")
        check("no actions button in the list",
              [b for row in sessions.features_keyboard("myapp") for b in row
               if b["callback_data"].startswith("acts:")], [])
        # The project's config is one press from its features, as it is the
        # last row of sclaude's menu at the terminal.
        check_true("the config is offered with the features",
                   any(b["callback_data"] == "cfg:myapp"
                       for row in sessions.features_keyboard("myapp") for b in row))
        long_name = "r" * 60
        check("a config button too long for Telegram does nothing",
              project_config.cfg_data("cfgset", long_name, "review", "github"), "noop")
        with state.locked() as st:
            st["sclaude_repo"] = "/nonexistent/" + long_name
        saved_choice = repos.repo_choice
        repos.repo_choice = lambda: "/nonexistent/" + long_name
        check("a long remembered repository is left out of a screen's button",
              project_config.cfg_data("cfg", long_name, "review"), "cfg::review")
        check("but never out of a value set, which an old message would aim elsewhere",
              project_config.cfg_data("cfgset", long_name, "review", "github"), "noop")
        repos.repo_choice = saved_choice
        with state.locked() as st:
            st["sclaude_repo"] = ""
    finally:
        repos.known_repos = saved_known
        shell.run = saved_run

    # A repository with no features shows the main branch's state: the person
    # opened it to learn something, and an empty "no features" line does not
    # answer that.
    real_repo = repos.known_repos()
    if real_repo:
        rname = os.path.basename(real_repo[0])
        st_main = repos.main_branch_state(real_repo[0])
        check_true("the state is named",
                   any(m in st_main["extra"] for m in ("✅", "⚠️", "⬆️")))
        if not st_main["empty"]:
            check_true("the branch is determined", st_main["branch"] not in ("", "?"))
            check_true("the commit is determined", st_main["commit"] not in ("", "?"))

        # No text must show git's raw complaints: git's format and python's %
        # substitution have already fought once (%%s was eaten by the second
        # pass), and a fresh repository with no commits answers every question
        # with a fatal line. Neither is what one shows a person.
        for repo in repos.known_repos():
            body = repos.repo_text(os.path.basename(repo))
            check("no git complaints in the text of %s" % os.path.basename(repo),
                  "fatal:" in body, False)

    # A repository with no features: there are no feature buttons, but the way
    # out upwards remains.
    shell.run = lambda cmd, timeout=25: "No features in progress."
    try:
        feats, _ = repos.features_of("/tmp/whatever")
        check("no features, no rows", feats, [])
        rows = sessions.features_keyboard("myapp")
        # We count the exits rather than the rows: there are now two navigation
        # rows ("to the repositories" and "to the main menu"), and tying to their
        # number would break on any rearrangement. Only one thing matters — that
        # there is somewhere to go from here.
        labels = [b["text"] for row in rows for b in row]
        targets = [b["callback_data"] for row in rows for b in row]
        check("there are no feature buttons", [x for x in targets if x.startswith("topic:")], [])
        check_true("the way out to the repositories", "svc_repos" in targets)
        check_true("the way out to the main menu", "menu_back" in targets)
    finally:
        shell.run = saved_run

    # Routing the callbacks. A check for "has a colon" has already intercepted
    # repo: and feat: once — they appeared after the sleep buttons, and a press
    # on a repository answered "the message is out of date". Every button has to
    # land in its own branch, and that must break in the tests rather than on the
    # phone.
    with state.locked() as st:
        state.extend(st, int(time.time()))
        state.touch(st, int(time.time()))

    saved_run = shell.run
    shell.run = lambda cmd, timeout=25: "No features in progress."
    try:
        # Every button is run through the real handler. Checking the keyboards
        # and the texts separately is not enough: the docs section passed the
        # tests that way and died in the bot — a local variable shadowed an
        # imported function, and that is visible only when it is called.
        routed = ["menu_extend", "menu_status", "menu_chrome", "menu_services",
                  "menu_back", "menu_code", "svc_repos", "svc_sclaude",
                  "svc_docs", "repo:myapp", "feat:myapp:nothing",
                  "chrome_start", "code_start", "idle_keep", "noop",
                  "devopen:no-such-feature", "devstop:no-such-feature",
                  "devstart:no-such-feature", "devphone:no-such-feature", "gate_stop",
                  "chrome_stop", "phone_toggle", "cfg:myapp", "cfg:myapp:review",
                  "cfgset:myapp:review:bogus"]
        from keepawake import docs as _docs
        routed += ["doc:" + k for k in _docs.SECTIONS]
        for data in routed:
            probe = FakeBot()
            try:
                handling.Handler(probe).callback(
                    {"id": "x", "data": data, "message": {"message_id": 9}})
            except Exception as exc:
                failures.append(("the %s button dies" % data, "no errors", exc))
                continue
            said_stale = any("out of date" in (e[1] or "") for e in probe.edits)
            check("%s does not go into the sleep handler" % data, said_stale, False)
            if data != "noop":      # a row caption is silent on purpose
                check_true("%s answered something" % data,
                           bool(probe.edits or probe.sent))

        # The sleep buttons, on the other hand, have to go there. Each with the
        # deadline as it stands at its press: extend moves it to a second from
        # now, and a sleep pressed with the one before was rightly stale
        # whenever a second passed between the two.
        for action in ("extend", "sleep"):
            data = "%s:%d" % (action, read()["until_ts"])
            probe = FakeBot()
            handling.Handler(probe).callback(
                {"id": "x", "data": data, "message": {"message_id": 9}})
            check_true("%s is handled as a decision" % data.split(":")[0],
                       bool(probe.edits))
    finally:
        shell.run = saved_run

    with state.locked() as st:
        st["sclaude_repo"] = ""

    os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
    os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# --------------------------------------------------------------- the menu

os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
os.environ["KEEPAWAKE_CHAT_ID"] = "12345"

# The main menu's layout: sclaude and code-server live at the top level rather
# than hidden in the settings — they are what people reach for most often.
top = [b["callback_data"] for row in menus.menu_keyboard() for b in row]
check_true("code-server at the top level", "menu_code" in top)
check_true("sclaude at the top level", "svc_sclaude" in top)
check_true("chrome at the top level", "menu_chrome" in top)

# The chat's menu is the way to the Mini App. Without phone access the app
# cannot open, and the chat keeps the hold and the way to turn access on.
saved_origin = phone_access.gate_origin
try:
    phone_access.gate_origin = lambda *a: ""
    offline = [b.get("callback_data") for row in menus.chat_menu()[1] for b in row]
    check("access off: the chat keeps the hold and the switch", offline,
          ["menu_extend", "phone_toggle"])
    phone_access.gate_origin = lambda *a: "https://box.tail1.ts.net:8443"
    online = [b for row in menus.chat_menu()[1] for b in row]
    check("access on: one button, to the app", [b.get("web_app", {}).get("url") for b in online],
          ["https://box.tail1.ts.net:8443/__sclaude/menu"])
    saved_topic = topics.topic_channel
    topics.topic_channel = lambda thread: "shop/feat-a" if thread == 77 else ""
    try:
        check("in a feature's topic the app opens on that feature",
              menus.chat_menu(77)[1][0][0]["web_app"]["url"],
              "https://box.tail1.ts.net:8443/__sclaude/menu?f=shop%2Ffeat-a")
    finally:
        topics.topic_channel = saved_topic
    # /phone turns access on from the chat, and says so; with access on it
    # is the way to the app, as /menu.
    phone_access.gate_origin = lambda *a: ""
    saved_on = phone_access.phone_on
    phone_access.phone_on = lambda: (True, "")
    try:
        bot_p = FakeBot()
        handling.Handler(bot_p).cmd_phone()
        check("/phone turns access on and says it is waiting", bot_p.sent[-1][0],
              i18n.t("svc.phonewait"))
        check_true("and remembers the message to change", bool(state.read().get("phone_wait")))
        # A second /phone while the address is not yet published waits
        # with the first rather than starting over.
        phone_access.gate_origin = lambda c=None, ready=True, look=False: (
            "" if ready else "https://box.tail1.ts.net:8443")
        bot_p = FakeBot()
        handling.Handler(bot_p).cmd_phone()
        check("/phone while waiting says so", bot_p.sent[-1][0], i18n.t("svc.phonestill"))
        phone_access.gate_origin = lambda *a: ""
        phone_access.phone_on = lambda: (False, "funnel not allowed")
        bot_p = FakeBot()
        handling.Handler(bot_p).cmd_phone()
        check_true("/phone says why it could not", "funnel not allowed" in bot_p.sent[-1][0])
    finally:
        phone_access.phone_on = saved_on
    check_true("/phone is a command", "phone" in handling.COMMANDS)

    # The list of commands is what the chat's menu offers at the moment.
    class Listed(botapi.Bot):
        def call(self, method, http_timeout=15, **params):
            if method == "setMyCommands" and params.get("language_code") is None:
                self.listed = [c["command"] for c in params["commands"]]
    listed = Listed("t:k", 1)
    listed.commands(online=False)
    check("access off: only the hold, the status and the way to access",
          listed.listed, ["menu", "phone", "status", "awake", "extend", "sleep"])
    listed.commands(online=True)
    check("access on: the sections, and no /phone",
          ("chrome" in listed.listed, "phone" in listed.listed), (True, False))
finally:
    phone_access.gate_origin = saved_origin

# Each thing in one place: the status is on the Keepawake screen, the
# repository is chosen in Sclaude only.
check("no separate status button", "menu_status" in top, False)
inner = [b["callback_data"] for row in menus.services_keyboard() for b in row]
check("sclaude is not duplicated in the settings", "svc_sclaude" in inner, False)
check("the repository is not chosen in the settings", "svc_repos" in inner, False)

# code-server's password must not reach the message: it would settle in the
# chat's history and on Telegram's servers for ever.
cfg = os.path.expanduser("~/.config/code-server/config.yaml")
if os.path.exists(cfg):
    secret = ""
    for line in open(cfg):
        if line.startswith("password:"):
            secret = line.split(":", 1)[1].strip()
    if secret:
        check("the password does not reach the card", secret in services.code_text(), False)
    # The Chrome card is the browser and the proxy: each feature's addresses
    # are on its card, not repeated here.
    reg = tempfile.mkdtemp(prefix="keepawake-test-registry-")
    wt = tempfile.mkdtemp(prefix="keepawake-test-feature-")
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    with open(os.path.join(wt, ".sclaude/local/feature", "state.json"), "w") as fh:
        json.dump({"dev": {"label": "sample-one", "port": 1}}, fh)
    os.symlink(wt, os.path.join(reg, "sample-one"))
    saved_registry = services.DEV_REGISTRY
    services.DEV_REGISTRY = reg
    try:
        chrome_body = services.chrome_text()
        check("no feature is listed on the Chrome card", "sample-one" in chrome_body, False)
        check_true("the proxy's state is named", "sclaude-proxy" in chrome_body)
        saved_run = shell.run
        try:
            shell.run = lambda cmd, timeout=25: json.dumps({"Web": {
                "box.tail1.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}}) \
                if "serve status" in cmd else saved_run(cmd, timeout)
            check("a tailscale serve name in front of :3000 is the phone's origin",
                  phone_access.phone_origin(), "https://box.tail1.ts.net")
            shell.run = lambda cmd, timeout=25: "" if "serve status" in cmd else saved_run(cmd, timeout)
            check_true("without it, the node's own address",
                       phone_access.phone_origin().endswith(":%d" % services.DEV_PORT))
        finally:
            shell.run = saved_run

        # Phone access is stubbed, not read: on this machine the funnel may
        # well be on.
        saved_origin = phone_access.gate_origin
        phone_access.gate_origin = lambda *a: ""
        try:
            rows = services.chrome_keyboard()
            off_settings = menus.services_keyboard()
        finally:
            phone_access.gate_origin = saved_origin
        datas = [b.get("callback_data") for row in rows for b in row]
        check("the first block is the list of features: a caption, then where to open it",
              (rows[0][0]["callback_data"], rows[1][0]["callback_data"]),
              ("noop", "chrome_start"))
        # A feature's own buttons are on its card in its topic now.
        check("no feature's own buttons here",
              [d for d in datas if d and d.startswith(("devopen:", "devstart:", "devstop:"))], [])
        check("the last row goes back", rows[-1][0]["callback_data"], "menu_back")
        # The row caption is not a button: pressing it must do nothing.
        check_true("the row captions are marked noop", "noop" in datas)

        # Phone access off: no phone buttons at all, and Settings offers to
        # turn it on.
        check("access off: no Mini App", any("web_app" in b for row in rows for b in row), False)
        check_true("access off: Settings can turn it on",
                   [i18n.t("svc.phoneoff"), "phone_toggle"] in
                   [[b["text"], b["callback_data"]] for row in off_settings for b in row])

        saved_run = shell.run
        try:
            serve = {"TCP": {"8443": {"HTTPS": True}},
                     "Web": {"box.tail1.ts.net:8443": {"Handlers": {"/": {
                         "Proxy": "http://127.0.0.1:3001"}}}},
                     "AllowFunnel": {"box.tail1.ts.net:8443": True}}

            def funnel_on(cmd, timeout=25):
                if "serve status" in cmd:
                    return json.dumps(serve)
                return saved_run(cmd, timeout)
            shell.run = funnel_on
            check("the funnel in front of the gate gives the origin",
                  phone_access.gate_origin(), "https://box.tail1.ts.net:8443")
            rows = services.chrome_keyboard()
            apps = [b["web_app"]["url"] for row in rows for b in row if "web_app" in b]
            check("access on: the phone button is the Mini App of every feature", apps,
                  ["https://box.tail1.ts.net:8443/__sclaude/tg?f="])
            check("access on: the Mini App buttons look different",
                  [b.get("style") for row in rows for b in row if "web_app" in b],
                  ["success"])
            check("a refused colour is dropped, the rest kept",
                  menus.unstyled({"inline_keyboard": [[{"text": "x", "style": "success",
                                                          "callback_data": "y"}]]}),
                  {"inline_keyboard": [[{"text": "x", "callback_data": "y"}]]})
            check_true("access on: Settings can turn it off",
                       i18n.t("svc.phoneon") in [b["text"] for row in
                                                    menus.services_keyboard() for b in row])
            # Until the name is in public DNS a phone cannot find it: the app
            # is not offered, and the message about it waits.
            saved_pub = phone_access.name_published
            try:
                phone_access.name_published = lambda host: False
                phone_access.PUBLISHED.update(host="", ok=False)
                check("not yet published: no app", phone_access.gate_origin(), "")
                check("but the funnel counts for turning it off",
                      phone_access.gate_origin(None, False), "https://box.tail1.ts.net:8443")
                with state.locked() as st:
                    st["phone_wait"] = {"msg": 4321, "since": int(time.time())}
                sleep_warning.PHONE_SEEN[0] = False
                bot_w = FakeBot()
                sleep_warning.check_phone(bot_w)
                check("the waiting message stays while it waits", bot_w.edits, [])
                phone_access.name_published = lambda host: True
                phone_access.PUBLISHED.update(at=0)
                sleep_warning.check_phone(bot_w)
                check_true("published: the waiting message says it is on",
                           (4321, i18n.t("svc.phoneready")) in bot_w.edits)
                check("and is forgotten", state.read().get("phone_wait"), None)
                with state.locked() as st:
                    st["phone_wait"] = {"msg": 4322, "since": int(time.time()) - 3600}
                phone_access.name_published = lambda host: False
                phone_access.PUBLISHED.update(host="", ok=False)
                check("waited too long: the app is offered anyway", phone_access.gate_origin(),
                      "https://box.tail1.ts.net:8443")
                # Turned on from the terminal: no wait in the chat, and the
                # count runs from when access was turned on.
                with state.locked() as st:
                    st["phone_wait"] = None
                    st["phone_on_at"] = int(time.time()) - 86400
                phone_access.PUBLISHED.update(host="", ok=False)
                check("on from the terminal: an old turn-on does not count as waiting",
                      phone_access.gate_origin(None, True, True), "")
                phone_access.PUBLISHED.update(host="box.tail1.ts.net", ok=False, at=0,
                                         since=time.time() - 3600)
                check("on from the terminal, waited too long: offered too",
                      phone_access.gate_origin(None, True, True), "https://box.tail1.ts.net:8443")
                with state.locked() as st:
                    st["phone_wait"] = {"msg": 4322, "since": int(time.time()) - 3600}
                    st.pop("published", None)
                # A button or a menu never waits on the network: it takes the
                # loop's last answer.
                asked = []
                phone_access.name_published = lambda host: asked.append(host) or False
                phone_access.PUBLISHED.update(host="box.tail1.ts.net", ok=False, at=0)
                with state.locked() as st:
                    st["published"] = {"host": "box.tail1.ts.net", "ok": False}
                check("a menu asks no DNS while it waits", (phone_access.gate_origin(), asked), ("", []))
                phone_access.gate_origin(None, True, True)
                check("the loop does", asked, ["box.tail1.ts.net"])
                # And leaves its answer where another process — the gate
                # serving the menu page — reads it, over that one's own.
                with state.locked() as st:
                    st["published"] = {"host": "box.tail1.ts.net", "ok": True}
                check("another process takes the loop's answer", phone_access.gate_origin(),
                      "https://box.tail1.ts.net:8443")
                check("and asks nothing itself", asked, ["box.tail1.ts.net"])
            finally:
                with state.locked() as st:
                    st.pop("published", None)
                phone_access.name_published = saved_pub
                phone_access.PUBLISHED.update(host="", ok=False)
                sleep_warning.PHONE_SEEN[0] = None
                with state.locked() as st:
                    st["phone_wait"] = None
            # Phone access is off unless asked for since the machine started.
            saved_boot = sleep_warning.boot_time
            saved_which = shutil.which
            ran = []
            try:
                sleep_warning.boot_time = lambda: int(time.time()) - 60
                # tailscale installed here whatever the machine running this.
                shutil.which = lambda name: "/usr/bin/" + name
                # Recorded, never run: the funnel here is the test's, not the machine's.
                shell.run = lambda cmd, timeout=25: (
                    ran.append(cmd), json.dumps(serve) if "serve status" in cmd else "")[1]
                with state.locked() as st:
                    st["phone_on_at"] = int(time.time()) - 3600
                sleep_warning.BOOT_LOOKED[0] = False
                sleep_warning.phone_off_after_boot()
                check_true("on from before the boot: turned off", phone_access.FUNNEL_OFF in ran)
                del ran[:]
                with state.locked() as st:
                    st["phone_on_at"] = int(time.time())
                sleep_warning.BOOT_LOOKED[0] = False
                sleep_warning.phone_off_after_boot()
                check("asked for since the boot: left on", phone_access.FUNNEL_OFF in ran, False)
                # Tailscale not answering yet: nothing decided, asked again later.
                sleep_warning.BOOT_LOOKED[0] = False
                shell.run = lambda cmd, timeout=25: (ran.append(cmd), "")[1]
                with state.locked() as st:
                    st["phone_on_at"] = 0
                del ran[:]
                sleep_warning.phone_off_after_boot()
                check("tailscale silent: no decision yet",
                      (phone_access.FUNNEL_OFF in ran, sleep_warning.BOOT_LOOKED[0]), (False, False))
                shell.run = lambda cmd, timeout=25: (
                    ran.append(cmd), "failed to connect to local Tailscale daemon")[1]
                sleep_warning.phone_off_after_boot()
                check("tailscale's error is no answer either",
                      (phone_access.FUNNEL_OFF in ran, sleep_warning.BOOT_LOOKED[0]), (False, False))
                # A warning beside the answer is still the answer.
                shell.run = lambda cmd, timeout=25: (
                    ran.append(cmd), "Warning: client version differs\n" + json.dumps(serve)
                    if "serve status" in cmd else "")[1]
                sleep_warning.phone_off_after_boot()
                check("a warning beside tailscale's answer still decides",
                      (phone_access.FUNNEL_OFF in ran, sleep_warning.BOOT_LOOKED[0]), (True, True))
                # Silent for good, or not installed: given up, not asked every turn.
                shell.run = lambda cmd, timeout=25: (ran.append(cmd), "")[1]
                sleep_warning.BOOT_LOOKED[:] = [False, sleep_warning.BOOT_TRIES]
                del ran[:]
                sleep_warning.phone_off_after_boot()
                check("silent past the tries: given up", (ran, sleep_warning.BOOT_LOOKED[0]), ([], True))
                sleep_warning.BOOT_LOOKED[:] = [False, 0]
                shutil.which = lambda name: None
                sleep_warning.phone_off_after_boot()
                check("no tailscale: nothing to look at", (ran, sleep_warning.BOOT_LOOKED[0]), ([], True))
                shutil.which = lambda name: "/usr/bin/" + name
            finally:
                sleep_warning.BOOT_LOOKED[0] = True
                sleep_warning.boot_time = saved_boot
                shutil.which = saved_which
                sleep_warning.BOOT_LOOKED[:] = [True, 0]
                shell.run = funnel_on
            # The funnel on :8443 but pointing elsewhere is not the gate.
            serve["Web"]["box.tail1.ts.net:8443"]["Handlers"]["/"]["Proxy"] = "http://127.0.0.1:9999"
            check("a funnel to something else is not phone access", phone_access.gate_origin(), "")
            serve["Web"]["box.tail1.ts.net:8443"]["Handlers"]["/"]["Proxy"] = "http://127.0.0.1:3001"
            serve["AllowFunnel"] = {}
            check("served on the tailnet only is not phone access", phone_access.gate_origin(), "")

            # Every DNS-over-HTTPS service blocked by name: the system's
            # resolver finds the relays, a tailnet address (MagicDNS) aside,
            # and the gate must answer through them.
            import socket as _socket
            saved = (phone_access.doh, _socket.getaddrinfo, phone_access.funnel_answers)
            tcp = (_socket.SOCK_STREAM, _socket.IPPROTO_TCP, "")
            try:
                def blocked(name, rtype):
                    raise OSError("refused")
                phone_access.doh = blocked
                _socket.getaddrinfo = lambda host, port, **kw: [
                    (_socket.AF_INET6, *tcp, ("2a00:dd80:3e::b3a", 0, 0, 0)),
                    (_socket.AF_INET, *tcp, ("100.101.102.103", 0)),
                    (_socket.AF_INET, *tcp, ("176.58.90.145", 0)),
                    (_socket.AF_INET, *tcp, ("176.58.90.145", 0))]
                check("the system's resolver: public relays, IPv4 first, the tailnet's left out",
                      phone_access.system_addresses("box.tail1.ts.net"),
                      ["176.58.90.145", "2a00:dd80:3e::b3a"])
                probed = []
                phone_access.funnel_answers = lambda host, port, address: (
                    probed.append((port, address)), False)[1]
                check("DNS over HTTPS blocked: the relays are still probed, on the gate's port",
                      (REAL_NAME_PUBLISHED("box.tail1.ts.net"), sorted({p for p, _ in probed}),
                       "100.101.102.103" in [a for _, a in probed]),
                      (False, [phone_access.GATE_FUNNEL_PORT], False))
                phone_access.funnel_answers = lambda host, port, address: True
                check("and with the gate answering it is published",
                      REAL_NAME_PUBLISHED("box.tail1.ts.net"), True)
                # DNS over HTTPS reachable and saying "no such name": the
                # network's resolver is not asked, so it keeps no such answer
                # for a phone on the same Wi-Fi.
                asked = []
                phone_access.doh = lambda name, rtype: []
                _socket.getaddrinfo = lambda *a, **kw: asked.append(a) or []
                check("DNS over HTTPS answering empty: the system's resolver is left alone",
                      (REAL_NAME_PUBLISHED("box.tail1.ts.net"), asked), (False, []))
                def busy(name, rtype):
                    raise urllib.error.HTTPError("https://dns.google", 503, "busy", {}, None)
                phone_access.doh = busy
                check("nor when it answers with an HTTP error: it was reached",
                      (REAL_NAME_PUBLISHED("box.tail1.ts.net"), asked), (False, []))
                def no_name(*a, **kw):
                    raise _socket.gaierror("no such name")
                _socket.getaddrinfo = no_name
                check("no name anywhere: nothing to probe", phone_access.system_addresses("x.ts.net"), [])
            finally:
                phone_access.doh, _socket.getaddrinfo, phone_access.funnel_answers = saved
        finally:
            shell.run = saved_run
    finally:
        services.DEV_REGISTRY = saved_registry
        shutil.rmtree(reg, ignore_errors=True)
        shutil.rmtree(wt, ignore_errors=True)

    # nvm lies outside the service's PATH, and without it sclaude dev died with
    # "setsid: failed to execute npm". The version is read dynamically: a
    # hardcoded one would break quietly when Node was updated.
    nvm = shell.nvm_bin()
    if os.path.isdir(os.path.expanduser("~/.nvm/versions/node")):
        check_true("nvm's directory is found", bool(nvm) and os.path.isdir(nvm))
        # What the command said, when it is not npm's path: a failure that
        # came once under the suite's load and never alone.
        found = shell.run("command -v npm")
        check("npm is visible to the bot's commands",
              True if found.endswith("npm") else (found, shell.run, nvm), True)

    # port_open must not lie: a closed port is False, an open one True.
    check("a closed port is not open", phone_access.port_open(59999), False)

    # code-server opens the same repository as the one chosen for sclaude: two
    # different "current projects" would confuse somebody who switched one and
    # expects the second to have switched too.
    saved_choice = read().get("sclaude_repo") or ""
    repos_now = repos.known_repos()
    if repos_now:
        with state.locked() as st:
            st["sclaude_repo"] = repos_now[0]
        check("the folder follows the choice",
              services.code_folder(), os.path.basename(repos_now[0]))
        check_true("the folder reaches the card",
                   os.path.basename(repos_now[0]) in services.code_text())
    with state.locked() as st:
        st["sclaude_repo"] = ""
    check("with no choice the home directory opens", services.code_folder(), "~")
    with state.locked() as st:
        st["sclaude_repo"] = saved_choice

    # systemd inside WSL starts the Windows side rather than the Windows startup
    # folder: while the distribution is not running there is nobody to hold for,
    # and a process hanging there is not wanted. ExecStop is essential — without
    # it the process would outlive WSL stopping.
    winunit = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                "systemd", "keepawake-windows.service")).read()
    check_true("the Windows side starts with WSL", "[Install]" in winunit)
    check_true("and is shut down on stop", "ExecStop=" in winunit)
    win_lines = [l.strip() for l in winunit.split("\n") if not l.strip().startswith("#")]
    check("StartLimitIntervalSec is not in [Service]",
          any(l == "StartLimitIntervalSec=0" for l in win_lines[win_lines.index("[Service]"):])
          if "[Service]" in win_lines else False, False)

    # Finding the process on that side must not rely on nested quotes: doubled
    # '' are lost when passed through bash, and the WMI query becomes invalid —
    # the check silently failed to find a live process.
    winwrap = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                "bin", "keepawake-windows")).read()
    check("there is no WMI filter with nested quotes", "-Filter \"Name=''" in winwrap, False)
    check_true("the process is found by its command line", "KeepAwake.ps1" in winwrap)

    # code-server goes out by itself after an hour of idling, so it does not come
    # up at boot: autostart would bring back to life what had just gone out.
    unit = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                             "systemd", "code-server.service")).read()
    # We look for the directive at the start of a line rather than for a
    # substring: the words "[Install]" and "WantedBy" occur in the comments that
    # explain why they are not here — and a containment check caught its own
    # explanation.
    unit_lines = [l.strip() for l in unit.split("\n") if not l.strip().startswith("#")]
    check("code-server has no [Install] section", "[Install]" in unit_lines, False)
    check("code-server has no WantedBy",
          any(l.startswith("WantedBy=") for l in unit_lines), False)
    check_true("exiting on idle does not count as a failure",
               "Restart=on-failure" in unit)

    cfg_path = os.path.expanduser("~/.config/code-server/config.yaml")
    if os.path.exists(cfg_path):
        check_true("the idle timeout is set",
                   "idle-timeout-seconds" in open(cfg_path).read())

    # The forward to localhost has to wait until the server opens its port:
    # otherwise the first request after idling was cut off, and the link had to
    # be pressed twice.
    proxy = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                              "systemd", "code-server-local.service")).read()
    check_true("the forward brings the server up", "Requires=code-server.service" in proxy)
    # The forward must have no [Install]: with one the service starts at boot and
    # drags code-server along through Requires= — exactly what the absence of
    # [Install] on the server itself avoids. It is the socket that must be
    # enabled.
    proxy_lines = [l.strip() for l in proxy.split("\n") if not l.strip().startswith("#")]
    check("the forward has no [Install] section", "[Install]" in proxy_lines, False)
    sock = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                             "systemd", "code-server-local.socket")).read()
    check_true("the socket is enabled rather than the service", "WantedBy=sockets.target" in sock)

    # Waiting for the port to be ready and the address from the config live in
    # the wrapper: systemd cannot substitute a command's output into ExecStart,
    # and a hardcoded address would survive a change of the node's address
    # silently.
    wrapper = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                "bin", "code-server-proxy")).read()
    check_true("the forward waits for the port to be ready", "/dev/tcp/" in wrapper)
    check_true("the address is read from the config", "bind-addr" in wrapper)
    # We look at the code rather than the text: the address is mentioned in the
    # comments that explain why it is not here — and a substring check caught its
    # own explanation.
    def code_only(text):
        return "\n".join(l for l in text.split("\n") if not l.strip().startswith("#"))
    check("the address is not hardcoded in the wrapper", "100.72" in code_only(wrapper), False)
    check("the address is not hardcoded in the unit", "100.72" in code_only(proxy), False)

    # The start wrapper has to survive an empty or broken choice: a failed
    # service is worse than an empty editor.
    starter = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                           "bin", "code-server-start")
    check_true("the start wrapper is in place", os.access(starter, os.X_OK))
    body = open(starter).read()
    check_true("the wrapper falls back to $HOME", '"$HOME"' in body)

    check_true("the link points at the address from the config",
               services.code_url().startswith("http://"))
    # Telegram makes a link only of what looks like a domain or an IP.
    # "localhost" does not qualify: it stays text even inside an explicit
    # <a href>, which is additionally rejected with a 400 error.
    body = services.code_text()
    check("localhost is not used as a link", "localhost:8080" in body, False)
    # The laptop's own link: the forward on Linux, code-server's own address
    # on a Mac (whatever this machine's config says), an IP either way.
    check_true("the local address is given as an IP",
               services.code_local() in body
               and re.fullmatch(r"http://\d+\.\d+\.\d+\.\d+:\d+", services.code_local()))

os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# ------------------------------------------------------------------ access

# The bot drives somebody's machine, so the access checks have to be in the
# tests rather than only in someone's head.
os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
os.environ["KEEPAWAKE_CHAT_ID"] = "12345"

# A repository's name arrives in callback_data and reaches a shell command. Even
# with shlex.quote it is unwise to rely on escaping alone: the name has to come
# from the list of known repositories.
for evil in ("../../etc", "..", "no-such-repo", "myapp; rm -rf /", "", "/etc"):
    check("a forged repository name is rejected: %r" % evil,
          repos.repo_path(evil), "")

real_names = [os.path.basename(r) for r in repos.known_repos()]
if real_names:
    check_true("a real name passes", bool(repos.repo_path(real_names[0])))

# A command with a forged name must execute nothing.
saved_run = shell.run
executed = []
shell.run = lambda cmd, timeout=25: executed.append(cmd) or "No features in progress."
try:
    repos.features_of_name("../../etc")
    check("no command is launched for a foreign name", executed, [])
finally:
    shell.run = saved_run

# A foreign chat must not be handled at all — that is the only thing separating
# the machine from anyone who finds the bot by name.
check_true("the chat_id check is in the update parsing",
           'get("id") != bot.chat_id' in open(
               os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "keepawake", "telegramd.py")).read())

os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# ---------------------------------------------------------------- the docs

# The docs have to survive a reinstall six months from now, so they must not
# break silently: Telegram rejects a whole message on invalid markup or an
# exceeded limit, and the person would see emptiness instead of help.
from keepawake import docs as docs_mod

check_true("the sections are there", len(docs_mod.SECTIONS) >= 5)
_saved_os = os.environ.get("SCLAUDE_OS")
for system in ("linux", "macos"):
    os.environ["SCLAUDE_OS"] = system
    for key, lang in [(k, lg) for k in docs_mod.SECTIONS for lg in ("ru", "en")]:
        body_d = docs_mod.section(key, lang)
        key = "%s/%s" % (system, key)
        check_true("%s/%s is non-empty" % (key, lang), len(body_d) > 200)
        # Telegram's ceiling is 4096 bytes, so we count in those rather than
        # characters: Cyrillic takes two apiece.
        check_true("%s/%s fits within the limit" % (key, lang),
                   len(body_d.encode()) < 4000)
        # Paired tags: an unclosed <b> leads to the whole message being
        # rejected.
        for tag in ("b", "i", "code"):
            check("%s/%s the %s tags are paired" % (key, lang, tag),
                  body_d.count("<%s>" % tag), body_d.count("</%s>" % tag))
        # Telegram does not forgive bare < and > outside tags.
        stripped = re.sub(r"</?(b|i|code)>", "", body_d)
        check("%s/%s has no unescaped brackets" % (key, lang),
              "<" in stripped.replace("&lt;", "").replace("&gt;", ""), False)
        # A Mac's sections tell nothing of WSL's machinery; the WSL remarks
        # 'why' carries are replaced word for word, and a reworded remark
        # would slip through without this.
        if system == "macos":
            check("%s/%s says nothing of WSL's machinery" % (key, lang),
                  [w for w in ("WSL", "systemctl", "journalctl", "systemd", "Windows") if w in body_d], [])
if _saved_os is None:
    os.environ.pop("SCLAUDE_OS", None)
else:
    os.environ["SCLAUDE_OS"] = _saved_os
check_true("every Mac section is one of the sections", set(docs_mod.MAC_SECTIONS) <= set(docs_mod.SECTIONS))

check("an unknown section does not bring it down", docs_mod.section("nope", "ru"), "")

# Every menu button has to lead to an existing section, otherwise a press
# silently returns to the menu.
os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
os.environ["KEEPAWAKE_CHAT_ID"] = "12345"
doc_buttons = [b["callback_data"] for row in menus.docs_keyboard() for b in row
               if b["callback_data"].startswith("doc:")]
check("there are as many buttons as sections",
      len(doc_buttons), len(docs_mod.SECTIONS))
for cb in doc_buttons:
    check_true("the %s button leads to a section" % cb,
               bool(docs_mod.section(cb.split(":", 1)[1], "ru")))
os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# A code-server tab holds the machine without a TTY: the person reads code
# without typing anything. Its heartbeat is as much a sign of presence as a
# keystroke, otherwise an open tab looks like "an hour without input".
ka_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                           "bin", "keepawake")).read()
idle_fn = ka_src[ka_src.index("idle_seconds()"):]
idle_fn = idle_fn[:idle_fn.index("\n}")]
check_true("idling takes code-server's heartbeat into account",
           "CODE_HEARTBEAT" in idle_fn)


# ------------------------------------------- the reason for imminent sleep

# "It will sleep in 30 minutes" does not by itself say what has happened. There
# are three reasons, and the decision made by button depends on them.
os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
os.environ["KEEPAWAKE_CHAT_ID"] = "12345"

now_w = int(time.time())
reason_nobody = sleep_warning.sleep_reason({"holders": {}}, now_w)
reason_soft = sleep_warning.sleep_reason(
    {"holders": {"claude": {"count": 1}}}, now_w)
reason_refused = sleep_warning.sleep_reason(
    {"holders": {"ssh": {"count": 1}}, "decision": "sleep",
     "decision_ts": now_w, "until_ts": now_w}, now_w)

check_true("the 'nobody is left' reason is non-empty", len(reason_nobody) > 20)
check_true("the reason distinguishes soft holders", reason_soft != reason_nobody)
check_true("the reason distinguishes a refusal", reason_refused != reason_nobody)
check_true("with soft holders they are named themselves", "Claude" in reason_soft)

# The warning must carry the reason rather than only the time.
with sandbox():
    with state.locked() as st:
        extend(st, now_w, WARN_BEFORE)
        touch(st, now_w)
        st["holders"]["claude"] = {"count": 1, "seen_ts": now_w}
    probe = FakeBot()
    sleep_warning.check_warning(probe)
    check("the warning was sent", len(probe.sent), 1)
    body_w = probe.sent[0][0]
    check_true("the text has the reason", "Claude" in body_w)
    check_true("the text says what comes next", "Windows" in body_w or "15" in body_w)

os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# ----------------------------------------------- forgotten hard holders

# Hard holders can be left over from a forgotten session: SSH is open and the
# person has gone. We ask once an hour — but only when there really are no traces
# of work, otherwise the question would interrupt a long build.
os.environ["KEEPAWAKE_BOT_TOKEN"] = "test:token"
os.environ["KEEPAWAKE_CHAT_ID"] = "12345"

def idle_state(**kw):
    now_i = int(time.time())
    base = dict(hard_hold=True, busy=0, idle_seconds=5000, hard_since=now_i - 9000,
                idle_asked_ts=0, until_ts=now_i + 600, updated_ts=now_i)
    base.update(kw)
    with state.locked() as st:
        st.update(base)

with sandbox():
    cases = [
        ("idling with a hard holder — we ask", {}, 1),
        ("the machine is busy — we stay quiet", {"busy": 1}, 0),
        ("recent input — we stay quiet", {"idle_seconds": 300}, 0),
        ("no hard holders — we stay quiet", {"hard_hold": False}, 0),
        ("we asked just now — we stay quiet",
         {"idle_asked_ts": int(time.time())}, 0),
    ]
    for name, kw, want in cases:
        idle_state(**kw)
        probe = FakeBot()
        sleep_warning.check_idle_hold(probe)
        check(name, len(probe.sent), want)

    # 999999 is the placeholder for "no interactive sessions at all" rather than
    # "a very long idle". Because of that a "277 hours without input" once
    # arrived about a machine that had been working since the day before.
    idle_state(idle_seconds=services.IDLE_UNKNOWN)
    probe = FakeBot()
    sleep_warning.check_idle_hold(probe)
    check("with an unknown idle we stay quiet", len(probe.sent), 0)

    # hard_since=0 means "we are holding but do not know since when". "It has
    # not slept for 0 minutes" is the first thing read in the message, and lying
    # there will not do.
    idle_state(hard_since=0)
    probe = FakeBot()
    sleep_warning.check_idle_hold(probe)
    check("with no start of the hold we stay quiet", len(probe.sent), 0)

    # Three options, and each does its own thing.
    idle_state()
    probe = FakeBot()
    sleep_warning.check_idle_hold(probe)
    buttons = [b["callback_data"] for row in probe.sent[0][1] for b in row]
    check("three options", len(buttons), 3)
    check_true("there is a 'carry on'", "idle_keep" in buttons)
    check_true("there is a way into the menu", "menu_extend" in buttons)
    check_true("there is a 'sleep'", "idle_sleep" in buttons)

    # "Sleep" drops both the hard hold and the deadline — otherwise the button
    # would be useless with a live SSH session.
    idle_state()
    probe = FakeBot()
    handling.Handler(probe).callback(
        {"id": "x", "data": "idle_sleep", "message": {"message_id": 9}})
    after_sleep = read()
    check("sleep drops the hard hold", after_sleep["hard_hold"], False)
    check("sleep sets the refusal", after_sleep["decision"], "sleep")
    check("after sleeping we do not hold",
          should_hold(after_sleep, int(time.time())), False)

    # And the detector will not bring the hold back while the refusal lives:
    # they pressed "sleep" knowing about the live session.
    with state.locked() as st:
        refused_now = refuses(st, int(time.time()))
        st["hard_hold"] = True and not refused_now
    check("the detector does not resurrect the hold under a refusal",
          read()["hard_hold"], False)

    # "Carry on" changes nothing but postpones the next question by an hour.
    idle_state()
    probe = FakeBot()
    handling.Handler(probe).callback(
        {"id": "x", "data": "idle_keep", "message": {"message_id": 9}})
    kept = read()
    check("carrying on does not touch the hold", kept["hard_hold"], True)
    check_true("carrying on postpones the question", kept["idle_asked_ts"] > 0)
    probe2 = FakeBot()
    sleep_warning.check_idle_hold(probe2)
    check("right after 'carry on' we do not ask", len(probe2.sent), 0)

os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
os.environ.pop("KEEPAWAKE_CHAT_ID", None)


# -------------------------------------------------------------- language

# Telegram reports the client's language in from.language_code. Russian stays
# for those whose client is Russian; everyone else gets English.
from keepawake import i18n

# English by default: Russian is switched on by an explicit sign rather than by
# an absence of data.
for code, want in (("ru", "ru"), ("ru-RU", "ru"), ("RU", "ru"),
                   ("en", "en"), ("en-GB", "en"), ("de", "en"),
                   ("uk", "en"), (None, "en"), ("", "en")):
    check("language_code %r" % code, i18n.normalize(code), want)
check("the default language is English", i18n.DEFAULT, "en")

# Plural forms: Russian needs three of them, and 11 and 21 are the usual place
# for a mistake. The expected strings below are Russian on purpose — this is the
# bilingual half of the bot (see i18n.py), and the check exists for it.
i18n.set_lang("ru")
check("ru: 1 session", i18n.ssh_holders(1), "1 SSH-сессия")
check("ru: 2 sessions", i18n.ssh_holders(2), "2 SSH-сессии")
check("ru: 5 sessions", i18n.ssh_holders(5), "5 SSH-сессий")
check("ru: 11 sessions", i18n.ssh_holders(11), "11 SSH-сессий")
check("ru: 21 sessions", i18n.ssh_holders(21), "21 SSH-сессия")
i18n.set_lang("en")
check("1 session", i18n.ssh_holders(1), "1 SSH session")
check("2 sessions", i18n.ssh_holders(2), "2 SSH sessions")

# No string must be lost in translation: both halves of a pair are filled in,
# otherwise the bot shows emptiness instead of text.
empty = [k for k, pair in i18n.STRINGS.items() if not pair[0] or not pair[1]]
check("there are no empty translations", empty, [])
same_key = [k for k in i18n.STRINGS if i18n.t(k) == k]
check("every key resolves", same_key, [])

# An unknown key must not bring the bot down — it returns the key itself.
check("an unknown key is safe", i18n.t("no.such.key"), "no.such.key")

# Substitutions work in both languages.
for lang in ("ru", "en"):
    i18n.set_lang(lang)
    out = i18n.t("sleep.extended", at="12:34")
    check_true("substitution %s" % lang, "12:34" in out)

i18n.set_lang("ru")


# ------------------------------------- the activity of soft holders

# A soft holder has to prove work rather than existence: a VS Code left open and
# forgotten, a dev server listening in silence, an abandoned sclaude session —
# none of these is a reason to deny the laptop sleep. The countdown runs from the
# moment of the last activity, and each has its own sign — but everywhere it is a
# trace of work on disk rather than CPU time spent.
#
# None of this concerns hard holders: a live SSH session or an open tab means a
# person at the machine, and their mere presence is enough.
check_true("soft holders are checked against the previous run's snapshot",
           "SOFT_SNAPSHOT" in ka_body)
check_true("VS Code's activity is measured by its edit journal",
           "VSCODE_HISTORY" in ka_body)
# We look for the dev server's log by the process's working directory: sclaude
# puts it at <worktree>/.sclaude/local/feature/dev.log, and cwd leads there whoever started the
# server. The counter of written bytes stays as a fallback — for a server started
# by hand where there is no such log.
check_true("the dev server's activity is measured by its log", "DEV_LOG_REL" in ka_body)
check_true("the log is found by the process's working directory",
           'proc_cwd "$pid"' in ka_body)
check_true("without a log the counter of bytes put out is left",
           'proc_output_bytes "$pid"' in ka_body)
check_true("hard holders require no sign of activity",
           "grew" not in ka_body[ka_body.index("count_ssh()"):
                                 ka_body.index("CODE_HEARTBEAT=")])

# grew() is the shared predicate "the counter has grown since last time". The
# whole countdown rests on it, and its cases are worth checking separately.
def bash_grew(prev_line, key, now, threshold):
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "bin", "keepawake")
    parts = []
    for expr in ("/^LOG_DIR=/p", "/^SOFT_SNAPSHOT=/p", "/^SOFT_SNAPSHOT_NEW=/p",
                 "/^read_snapshot/,/^}/p", "/^remember/,/^}/p",
                 "/^grew/,/^}/p"):
        parts.append(subprocess.run(["sed", "-n", expr, script],
                                    capture_output=True, text=True).stdout)
    snap = os.path.join(tempfile.gettempdir(), "keepawake-test-grew")
    with open(snap, "w") as fh:
        fh.write(prev_line)
    body = "\n".join([
        "\n".join(p for p in parts if p.strip()),
        'SOFT_SNAPSHOT=%s' % shlex.quote(snap),
        'SOFT_SNAPSHOT_NEW="$SOFT_SNAPSHOT.new"',
        ': > "$SOFT_SNAPSHOT_NEW"',
        'declare -A prev=(); read_snapshot prev',
        'grew %s %d %d prev && echo yes || echo no' % (shlex.quote(key), now,
                                                       threshold),
    ])
    out = subprocess.run(["bash", "-c", body], capture_output=True, text=True)
    return out.stdout.strip()


check("the counter grew — active", bash_grew("dev:1 1000\n", "dev:1", 2000, 256), "yes")
check("the counter stands still — not active", bash_grew("dev:1 1000\n", "dev:1", 1000, 256), "no")
check("growth below the threshold — not active",
      bash_grew("dev:1 1000\n", "dev:1", 1100, 256), "no")
check("a first appearance — active", bash_grew("", "dev:1", 1000, 256), "yes")


# ------------------------------------- a holder without a person

# Soft holders divide in two, and the division is not a formality. claude,
# sclaude and VS Code prove work: the transcript, the step's state and the edit
# journal grow because somebody — a person or an agent — is doing something. The
# dev server and the code-server service prove only their own existence: the dev
# server's log grows from the requests of a forgotten open tab, and the service is
# alive simply because it was switched on.
#
# For such a holder the sign alone is not enough: it flares up every minute, the
# deadline moves an hour forward faster than it approaches the warning threshold,
# and the laptop does not sleep for days — exactly the case already worked
# through with claude's transcript. So it asks about a person as well.
def bash_fn(names, stubs, call):
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "bin", "keepawake")
    parts = []
    for name in names:
        parts.append(subprocess.run(
            ["sed", "-n", "/^%s() {/,/^}$/p" % name, script],
            capture_output=True, text=True).stdout)
    body = "\n".join(parts + [stubs, call])
    return subprocess.run(["bash", "-c", body],
                          capture_output=True, text=True, timeout=60).stdout.strip()


def bash_dev(active, around):
    wt = tempfile.mkdtemp(prefix="keepawake-test-dev-")
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    open(os.path.join(wt, ".sclaude/local/feature", "dev.log"), "w").write("GET / 200\n")
    stubs = "\n".join([
        'DEV_PORT=3000',
        'DEV_LOG_REL=".sclaude/local/feature/dev.log"',
        'ports_pids() { echo 3000 42; }',
        'proc_cwd() { printf %%s %s; }' % shlex.quote(wt),
        'read_snapshot() { :; }',
        'grew() { return %d; }' % (0 if active else 1),
        'someone_around() { return %d; }' % (0 if around else 1),
    ])
    return bash_fn(["count_dev", "dev_log_above"], stubs, "count_dev")


check("the log is growing and a person is around — we hold", bash_dev(True, True), "1")
check("the log is growing but nobody has been at the machine for an hour — we do not hold",
      bash_dev(True, False), "0")
check("the log was not touched — we do not hold even with a person", bash_dev(False, True), "0")


# One server per feature: any of them being worked with holds, whatever port it
# sits on — and a port outside sclaude's ranges is somebody else's (a database,
# say) and holds nothing.
def bash_devs(listeners, sub=""):
    root = tempfile.mkdtemp(prefix="keepawake-test-devs-")
    os.makedirs(os.path.join(root, ".sclaude/local/feature"))
    open(os.path.join(root, ".sclaude/local/feature", "dev.log"), "w").write("GET / 200\n")
    wt = os.path.join(root, sub) if sub else root
    os.makedirs(wt, exist_ok=True)
    lines = "\n".join("%d %d" % (port, pid) for port, pid in listeners)
    stubs = "\n".join([
        'DEV_PORT=3000', 'DEV_PORT_FIRST=3100', 'DEV_PORT_LAST=3199',
        'DEV_LOG_REL=".sclaude/local/feature/dev.log"',
        "ports_pids() { printf '%%s\\n' %s; }" % shlex.quote(lines),
        # Only pid 42 is a feature's server with a log; any other has none.
        'proc_cwd() { case "$1" in 42) printf %%s %s ;; *) printf %%s /nonexistent ;; esac; }'
        % shlex.quote(wt),
        'proc_cmdline() { echo node; }',
        'proc_output_bytes() { :; }',
        'read_snapshot() { :; }',
        'grew() { return 0; }',
        'someone_around() { return 0; }',
    ])
    return bash_fn(["count_dev", "dev_log_above"], stubs, "count_dev")


check("a feature's own server in the range holds", bash_devs([(3000, 7), (3142, 42)]), "1")
check("a listener outside the dev ports holds nothing", bash_devs([(5432, 42)]), "0")
# A monorepo's dev command runs the server from a package directory of the
# tree: the log is found above it, not missed.
check("a server working below its tree holds by the tree's log",
      bash_devs([(3142, 42)], sub="apps/web"), "1")


# The walk stops at a checkout of its own nested in the tree, and finds
# nothing below the tree's .sclaude/: a server there is not judged by the
# outer tree's log. A submodule is the tree's own and is passed. Real
# repositories, since git is what tells them apart.
def above_fixture():
    root = os.path.realpath(tempfile.mkdtemp(prefix="keepawake-test-above-"))

    def git(*args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "protocol.file.allow=always", "-c", "init.defaultBranch=main"]
                       + list(args), cwd=cwd, check=True, capture_output=True)
    lib = os.path.join(root, "lib")
    git("init", "-q", lib)
    git("commit", "-q", "--allow-empty", "-m", "lib", cwd=lib)
    sup = os.path.join(root, "sup")
    git("init", "-q", sup)
    git("submodule", "add", "-q", lib, "vendor/worktrees/lib", cwd=sup)
    git("commit", "-q", "-m", "sup", cwd=sup)
    t = os.path.join(root, "t")
    git("worktree", "add", "-q", t, cwd=sup)
    git("submodule", "update", "-q", "--init", cwd=t)
    git("worktree", "add", "-q", "-b", "nested", os.path.join(t, "nested"), cwd=sup)
    os.makedirs(os.path.join(root, "modules"), exist_ok=True)
    git("init", "-q", "--separate-git-dir", os.path.join(root, "modules", "sep.git"),
        os.path.join(t, "sep"))
    os.makedirs(os.path.join(t, ".sclaude/local/feature"))
    open(os.path.join(t, ".sclaude/local/feature", "dev.log"), "w").write("GET / 200\n")
    git("clone", "-q", lib, os.path.join(t, "clone"))
    for d in ("vendor/worktrees/lib/pkg", "nested/pkg", "sep/pkg", ".sclaude/local/instruments",
              "clone/pkg", "emptydir/.git", "emptydir/pkg", "junk/pkg"):
        os.makedirs(os.path.join(t, d), exist_ok=True)
    open(os.path.join(t, "junk", ".git"), "w").close()
    return t


ABOVE = above_fixture()


def dev_log_found(sub):
    stubs = 'DEV_LOG_REL=".sclaude/local/feature/dev.log"'
    got = bash_fn(["dev_log_above"], stubs,
                  "dev_log_above %s" % shlex.quote(os.path.join(ABOVE, sub)))
    return got == os.path.join(ABOVE, ".sclaude/local/feature/dev.log")


check("a nested worktree's server is not judged by the tree's log",
      dev_log_found("nested/pkg"), False)
check("a submodule's server in a linked worktree is judged by the tree's log",
      dev_log_found("vendor/worktrees/lib/pkg"), True)
check("a separate git dir's server is not judged by the tree's log",
      dev_log_found("sep/pkg"), False)
check("a server below the tree's .sclaude/ is judged by no log",
      dev_log_found(".sclaude/local/instruments"), False)
check("a cloned repository's server is not judged by the tree's log",
      dev_log_found("clone/pkg"), False)
check("an empty .git directory does not stop the walk", dev_log_found("emptydir/pkg"), True)
check("an empty .git file does not stop the walk", dev_log_found("junk/pkg"), True)


# A tree that itself sits below a .sclaude/ (a workshop) keeps its own log.
def nested_tree_log():
    root = tempfile.mkdtemp(prefix="keepawake-test-inner-")
    inner = os.path.join(root, ".sclaude", "local", "instruments")
    os.makedirs(os.path.join(inner, ".sclaude/local/feature"))
    open(os.path.join(inner, ".sclaude/local/feature", "dev.log"), "w").write("x\n")
    stubs = 'DEV_LOG_REL=".sclaude/local/feature/dev.log"'
    return bash_fn(["dev_log_above"], stubs, "dev_log_above %s" % shlex.quote(inner)) \
        == os.path.join(inner, ".sclaude/local/feature/dev.log")


check("a tree below a .sclaude/ keeps its own log", nested_tree_log(), True)
# Compared as numbers: as text, "31234" sorts below "3199" and passed.
check("a port that only looks like the range as text holds nothing",
      bash_devs([(31234, 42)]), "0")


def bash_codesrv(around):
    stubs = "\n".join([
        'service_up() { return 0; }',
        'someone_around() { return %d; }' % (0 if around else 1),
    ])
    return bash_fn(["count_code_server"], stubs, "count_code_server")


check("the code-server service with a person present is a holder", bash_codesrv(True), "1")
check("a running service does not hold by itself", bash_codesrv(False), "0")


# Terminals inside code-server, by kinship in one snapshot of the processes.
# The server is 500; its own children have no terminal — "?" from procps, "??"
# from a Mac's ps — and must not count, or code-server alone holds the machine
# hard for as long as it lives.
def bash_code(none, terminals):
    rows = ["1 0 0 %s" % none, "500 1 501 %s" % none,
            "600 500 501 %s" % none, "601 500 501 %s" % none,
            # A terminal outside code-server, and another user's under it.
            "800 1 501 ttys001", "900 601 0 ttys009"]
    for n, tty in enumerate(terminals):
        # A shell in a code-server terminal, and a command it runs on the same tty.
        rows += ["%d 601 501 %s" % (700 + 2 * n, tty), "%d %d 501 %s" % (701 + 2 * n, 700 + 2 * n, tty)]
    calls = tempfile.mktemp(prefix="keepawake-test-ps-")
    stubs = "\n".join([
        'pgrep() { echo 500; }',
        'id() { echo 501; }',
        "ps() { echo >> %s; printf '%%s\\n' %s; }" % (calls, shlex.quote("\n".join(rows))),
    ])
    got = bash_fn(["count_code"], stubs, "count_code")
    with open(calls) as fh:
        return got, len(fh.read().splitlines())


for none in ("?", "??"):
    check("code-server's own children are no terminal (%r)" % none, bash_code(none, []), ("0", 1))
    check("each code-server terminal counts once, by one ps (%r)" % none,
          bash_code(none, ["ttys003", "ttys004"]), ("2", 1))


# "Is there anyone here" means recent input or noticeable load. The first
# answers for a person, the second for a long build without a single keystroke:
# that is work too.
def bash_around(idle, loaded_ok):
    stubs = "\n".join([
        'IDLE_AFTER=3600',
        'idle_seconds() { printf %%s %d; }' % idle,
        'loaded() { return %d; }' % (0 if loaded_ok else 1),
    ])
    return bash_fn(["someone_around"], stubs,
                   'someone_around && echo yes || echo no')


check("recent input — somebody is there", bash_around(60, False), "yes")
check("an hour of silence and a quiet machine — nobody", bash_around(4000, False), "no")
check("an hour of silence but a build is running — not nobody", bash_around(4000, True), "yes")
# 999999 is the placeholder for "no interactive sessions at all". The daemon does
# not judge by it (there a tab or traffic is holding and there may be no
# terminal), but here it does: no sessions means no input by which a person could
# have made themselves known.
check("no sessions at all — nobody", bash_around(999999, False), "no")

# Busyness is written after the snapshot is swapped, so it is computed from the
# claude count already taken: a repeat count_claude would compare transcript
# sizes with themselves and would always answer "not busy".
check_true("busyness is taken from the claude count rather than from is_busy",
           "(( claude )) || loaded" in ka_body)

# ------------------------------------- the person at the terminal

# A question always goes to the chat, but a sound only when there is no person at
# the terminal. The cost of a mistake here is exactly what the whole thing was
# undertaken for: a needless sound in the middle of work at the laptop.
#
# The bench runs on real ptys rather than a faked os.stat: we check precisely the
# kernel property the sign rests on — which stamp is moved by what. With a mock
# the test would prove only that the mock is set up as intended.

import pty

# macOS moves no stamp of a tty on a read, and the bot asks the HID system how
# long the Mac's keyboard has been silent instead (asks.input_idle). The bench
# stands in for the keyboard there: ageing the terminal is silence at it, typing
# is a key pressed, and a prompt printed touches neither.
HID_IDLE = [0]
if sys.platform == "darwin":
    asks.input_idle = lambda: HID_IDLE[0]


class Pty(object):
    # A pty with a live bash at the far end: the process gets a real controlling
    # terminal, and we get both of its ends.
    def __enter__(self):
        self.master, slave = pty.openpty()
        self.name = os.ttyname(slave)
        self.proc = subprocess.Popen(
            ["bash", "-c", "read -r x; sleep 30"],
            stdin=slave, stdout=slave, stderr=slave,
            preexec_fn=os.setsid, close_fds=True)
        os.close(slave)
        time.sleep(0.3)
        return self

    def age(self, seconds):
        # Age both stamps. A fresh pty is created with the current time in both,
        # and without ageing "600 seconds ago" is indistinguishable from "just
        # created" — the first version of this test was fooled exactly that
        # way.
        old = time.time() - seconds
        os.utime(self.name, (old, old))
        HID_IDLE[0] = seconds

    def prints(self, text):
        # We print from the process's side, as ask() itself does: we write to
        # the slave end, having opened it afresh. Writing to the master is input
        # "from outside", that is a different event entirely, and it affects the
        # terminal's stamps differently.
        with open(self.name, "w") as fh:
            fh.write(text)
            fh.flush()
        time.sleep(0.3)

    def types(self, text):
        os.write(self.master, text.encode())
        HID_IDLE[0] = 0
        time.sleep(0.4)

    def __exit__(self, *exc):
        self.proc.kill()
        self.proc.wait()
        os.close(self.master)
        return False


with Pty() as term:
    check("the process's terminal is found", asks.tty_of_pid(term.proc.pid),
          term.name)

    term.age(600)
    check("a silent terminal — nobody at it",
          asks.at_terminal({"pid": term.proc.pid}), False)

    # The main check of the whole undertaking. ask() prints the prompt into the
    # terminal right after laying the question out — and if the sign looks at
    # mtime, that output declares the person present. Every question in a row
    # then goes out silent, those asked from the bot included, that is the sign
    # works inside out. The test fails on exactly that substitution.
    term.prints("Do you confirm that everything works as it should? [y/n] ")
    check("printing a prompt does not count as presence",
          asks.at_terminal({"pid": term.proc.pid}), False)

    term.types("y\n")
    check("what was typed counts as presence",
          asks.at_terminal({"pid": term.proc.pid}), True)

    term.age(600)
    check("what was typed long ago does not count",
          asks.at_terminal({"pid": term.proc.pid}), False)

# A launch from the bot goes through setsid and has no terminal at all. That is
# the main case that must not be muted: it can only be answered from a phone.
check("a process with no terminal", asks.tty_of_pid(os.getpid()) is None
      or asks.tty_of_pid(os.getpid()).startswith("/dev/pts"), True)
check("a dead pid", asks.tty_of_pid(999999), None)
check("there is no pid in the question", asks.at_terminal({}), False)
check("the pid is not a number", asks.at_terminal({"pid": "abc"}), False)


# --- and the same thing whole, through check_asks --------------------------

def asks_quiet(pid):
    # We put a question into a temporary repository's channel and look at what
    # sound the message went out with. Returns the sent message's quiet, or
    # None.
    root = tempfile.mkdtemp()
    repo = os.path.join(root, "repo")
    os.makedirs(os.path.join(repo, ".git", "sclaude"))
    with open(os.path.join(repo, ".git", "sclaude", "ask.json"), "w") as fh:
        json.dump({"prompt": "Ship it?", "form": "yn", "context": "",
                   "id": "deadbeef", "pid": pid}, fh)
    bot = FakeBot()
    path = os.path.join(root, "state.json")
    old_env = os.environ.get("KEEPAWAKE_STATE")
    os.environ["KEEPAWAKE_STATE"] = path
    old_repos = repos.known_repos
    repos.known_repos = lambda: [repo]
    try:
        asks.check_asks(bot)
    finally:
        repos.known_repos = old_repos
        if old_env is None:
            os.environ.pop("KEEPAWAKE_STATE", None)
        else:
            os.environ["KEEPAWAKE_STATE"] = old_env
    return bot.sent[0][2] if bot.sent else None


with Pty() as term:
    term.types("y\n")
    check("a question from a live terminal — silently",
          asks_quiet(term.proc.pid), True)
    term.age(600)
    check("a question from an abandoned terminal — with sound",
          asks_quiet(term.proc.pid), False)

# A question with no terminal — a launch from the bot — always with sound.
check("a question with no terminal — with sound", asks_quiet(os.getpid()), False)

# --- a question's message outlives the question no longer -------------------
#
# Once a question closes, its message in the chat becomes its answer — answered
# here, in the terminal or by text — or, when nobody answered, it goes. The
# orchestrator tells how it ended in closed/<id>.json (ask_closed in io.sh);
# the bot's own questions are settled from the state.



def channel_repo(root, name="repo"):
    repo = os.path.join(root, name)
    os.makedirs(os.path.join(repo, ".git", "sclaude", "closed"))
    return repo


def lay_question(repo, qid, prompt="Ship it? [y/n] ", form="yn", options=None):
    question = {"prompt": prompt, "form": form, "context": "", "id": qid,
                "pid": os.getpid()}
    if options:
        question["options"] = options
    with open(os.path.join(repo, ".git", "sclaude", "ask.json"), "w") as fh:
        json.dump(question, fh)


def close_question(repo, qid, reply=None, source="tty"):
    # What the orchestrator does when the question ends: a record when it was
    # answered, then the question leaves the channel.
    d = os.path.join(repo, ".git", "sclaude")
    if reply is not None:
        with open(os.path.join(d, "closed", qid + ".json"), "w") as fh:
            json.dump({"id": qid, "reply": reply, "from": source}, fh)
    try:
        os.unlink(os.path.join(d, "ask.json"))
    except OSError:
        pass


with sandbox() as box:
    repo = channel_repo(box.dir)
    old_repos = repos.known_repos
    repos.known_repos = lambda: [repo]
    try:
        # Answered in the terminal: the question becomes its answer.
        bot = FakeBot()
        lay_question(repo, "q1")
        asks.check_asks(bot)
        check("the question was sent", len(bot.sent), 1)
        check("its message is remembered",
              read()["ask_shown"]["repo"]["msg"], 777)
        close_question(repo, "q1", "y")
        asks.check_asks(bot)
        check("a question answered in the terminal is edited", len(bot.edits), 1)
        edited = bot.edits[0] if bot.edits else (0, "")
        check("into its answer, in the same message", edited[0], 777)
        check_true("the answer reads as the button would",
                   i18n.t("ask.yes") in edited[1])
        check_true("and says where it came from",
                   i18n.t("ask.by.terminal") in edited[1])
        check("nothing was deleted", bot.deletes, [])
        check("the record is read once",
              os.listdir(os.path.join(repo, ".git", "sclaude", "closed")), [])
        check("the repository is forgotten", read()["ask_shown"], {})

        # Closed without an answer: the session died, or the reply was refused.
        bot = FakeBot()
        lay_question(repo, "q2")
        asks.check_asks(bot)
        close_question(repo, "q2")
        asks.check_asks(bot)
        check("an unanswered question is deleted", bot.deletes, [777])
        check("and not edited", bot.edits, [])

        # Older than 48 hours: Telegram refuses the delete, the buttons go.
        bot = FakeBot()
        bot.too_old = True
        lay_question(repo, "q3")
        asks.check_asks(bot)
        close_question(repo, "q3")
        asks.check_asks(bot)
        check("a message too old to delete is edited",
              bot.edits, [(777, i18n.t("msg.stale"))])

        # Two questions between two turns: the first is answered above the
        # second rather than left with live buttons.
        bot = FakeBot()
        lay_question(repo, "q4", "Delete them? [y/n] ")
        asks.check_asks(bot)
        close_question(repo, "q4", "y")
        lay_question(repo, "q5", "Force-delete it? [y/n] ")
        asks.check_asks(bot)
        check("the first of a chain is answered", len(bot.edits), 1)
        check("the second is sent", len(bot.sent), 2)
        check("the second is the one remembered",
              read()["ask_shown"]["repo"]["id"], "q5")

        # A press on the open question: its message becomes the answer.
        h = handling.Handler(bot)
        h.callback({"id": "c", "data": "answer:repo:n",
                    "message": {"message_id": 777}})
        check_true("a press replaces the question with its answer",
                   bot.edits and i18n.t("ask.no") in bot.edits[-1][1])
        check("the press is answered plainly", bot.answers[-1], (None, False))
        check("the message is let go", read()["ask_shown"]["repo"]["msg"], 0)
        # The question lingers in the channel a moment: it is not sent again.
        asks.check_asks(bot)
        check("an answered question is not sent twice", len(bot.sent), 2)
        os.unlink(os.path.join(repo, ".git", "sclaude", "answer.json"))
        close_question(repo, "q5", "n", "channel")
        edits = len(bot.edits)
        asks.check_asks(bot)
        check("its record later changes nothing", len(bot.edits), edits)

        # A press on an old message must not answer the question open now.
        bot = FakeBot()
        h = handling.Handler(bot)
        lay_question(repo, "q6")
        asks.check_asks(bot)
        h.callback({"id": "c", "data": "answer:repo:y",
                    "message": {"message_id": 555}})
        check("a press on an old message says it is closed",
              bot.answers[-1], (i18n.t("ask.gone"), False))
        check("and the old message goes", bot.deletes, [555])
        check("and nothing is answered",
              os.path.exists(os.path.join(repo, ".git", "sclaude", "answer.json")),
              False)

        # A typed answer: the question becomes it, the typed message goes.
        h.message({"text": "y", "message_id": 900})
        check("a typed answer edits the question", bot.edits[-1:], [(777, bot.edits[-1][1] if bot.edits else "")])
        check("and deletes what was typed", bot.deletes[-1:], [900])
        check("and sends nothing new", len(bot.sent), 1)
        os.unlink(os.path.join(repo, ".git", "sclaude", "answer.json"))
        close_question(repo, "q6")

        # A question remembered before message ids were kept is not resent.
        bot = FakeBot()
        lay_question(repo, "q7")
        with state.locked() as st:
            st["ask_shown"] = {"repo": "q7"}
        asks.check_asks(bot)
        check("an old-format stamp still counts as shown", bot.sent, [])
        close_question(repo, "q7")
        asks.check_asks(bot)
        check("and its unknown message is left alone", bot.deletes, [])

        # The repository is gone: its question will never close the usual way.
        bot = FakeBot()
        lay_question(repo, "q8")
        asks.check_asks(bot)
        repos.known_repos = lambda: []
        asks.check_asks(bot)
        check("a vanished repository's question goes", bot.deletes, [777])
    finally:
        repos.known_repos = old_repos

    # The warning before sleep, once its deadline moved without a press on it.
    # The window is stamped from the checks' own now_w: a clock read of its
    # own, a second later on a loaded machine, made every button stale.
    def warned(**kw):
        with state.locked() as st:
            st.update(dict(until_ts=now_w + 600, warned_for_ts=now_w + 600,
                           warn_message_id=31, decision="", updated_ts=now_w))
            st.update(kw)

    now_w = int(time.time())
    warned()
    bot = FakeBot()
    sleep_warning.settle_warning(bot, read(), now_w)
    check("a live warning is left alone", (bot.edits, bot.deletes), ([], []))
    warned(until_ts=now_w + 7200, until_local="21:00")
    sleep_warning.settle_warning(bot, read(), now_w)
    check_true("extended elsewhere — the warning says so",
               bot.edits and bot.edits[-1][0] == 31)
    check("and is let go", read()["warn_message_id"], 0)
    bot = FakeBot()
    warned(until_ts=now_w - 5, decision="sleep")
    sleep_warning.settle_warning(bot, read(), now_w)
    check("released elsewhere — it will sleep",
          bot.edits, [(31, i18n.t("sleep.accepted"))])
    bot = FakeBot()
    warned(until_ts=now_w - 5, warned_for_ts=now_w - 5)
    sleep_warning.settle_warning(bot, read(), now_w)
    check("past its deadline it goes", bot.deletes, [31])

    # No message about sleep outlives its truth: an answer goes at its
    # deadline, and every earlier one with a new warning.
    with state.locked() as st:
        st["sleep_trail"] = []
    sleep_warning.trail(41, now_w + 600)
    sleep_warning.trail(42, now_w - 1)
    bot = FakeBot()
    sleep_warning.sweep_trail(bot, now_w)
    check("an answer past its deadline goes", (bot.deletes, read()["sleep_trail"]),
          ([42], [[41, now_w + 600]]))
    with state.locked() as st:
        st.update(dict(until_ts=now_w + 1200, warned_for_ts=0, warn_message_id=0,
                       decision="", updated_ts=now_w))
    bot = FakeBot()
    # Replaced where check_warning looks it up: sleep_warning imports it by name.
    real_needs = sleep_warning.needs_warning
    sleep_warning.needs_warning = lambda data, now: True
    try:
        sleep_warning.check_warning(bot)
    finally:
        sleep_warning.needs_warning = real_needs
    check("a new warning takes every earlier one away",
          (41 in bot.deletes, read()["sleep_trail"]), (True, []))
    # A press keeps its answer only while true.
    warned()
    bot = FakeBot()
    handling.Handler(bot).callback({"id": "c", "data": "sleep:%d" % (now_w + 600),
                                     "message": {"message_id": 31}})
    check_true("a press's answer is kept while Windows counts its idle time",
               [e[0] for e in read()["sleep_trail"]] == [31]
               and read()["sleep_trail"][0][1] >= now_w + sleep_warning.IDLE_SLEPT_KEEP)
    check("and lets the hard hold go too", read().get("hard_hold"), False)
    # A later reply about sleep takes the earlier one away.
    bot = FakeBot()
    handling.Handler(bot).cmd_extend()
    check("an /extend reply replaces the earlier answer",
          (31 in bot.deletes, [e[0] for e in read()["sleep_trail"]]), (True, [777]))
    # A reply about sleep takes the open warning away too, and an unsent one
    # takes nothing.
    with state.locked() as st:
        st["sleep_trail"] = [[61, now_w + 600]]
        st["warn_message_id"] = 62
    bot = FakeBot()
    sleep_warning.said_sleep(bot, 0, now_w + 600)
    check("an unsent reply replaces nothing", bot.deletes, [])
    sleep_warning.said_sleep(bot, 63, now_w + 600)
    check("a reply replaces the earlier line and the open warning",
          (sorted(bot.deletes), read()["warn_message_id"],
           [e[0] for e in read()["sleep_trail"]]), ([61, 62], 0, [63]))
    with state.locked() as st:
        st["sleep_trail"] = []
    # The network down: the line is kept to be tried again.
    with state.locked() as st:
        st["sleep_trail"] = [[51, now_w - 1]]
    bot = FakeBot()
    bot.offline = True
    bot.delete = lambda mid: False
    sleep_warning.sweep_trail(bot, now_w)
    check("a line the network kept stays to be tried again",
          read()["sleep_trail"], [[51, now_w - 1]])
    with state.locked() as st:
        st["sleep_trail"] = []
    bot = FakeBot()
    warned()
    handling.Handler(bot).callback({"id": "c", "data": "extend:%d" % (now_w + 600),
                                     "message": {"message_id": 31}})
    check("a press on the warning lets it go", read()["warn_message_id"], 0)

    # The question about forgotten holders goes once it is moot.
    with state.locked() as st:
        st.update(dict(hard_hold=False, idle_message_id=41))
    bot = FakeBot()
    sleep_warning.check_idle_hold(bot)
    check("nothing holds — the idle question goes", bot.deletes, [41])
    check("and is forgotten", read()["idle_message_id"], 0)

    # The time question: answered, it becomes the answer; left, it goes.
    state.write(blank())
    bot = FakeBot()
    h = handling.Handler(bot)
    h.callback({"id": "a", "data": "awake_until", "message": {"message_id": 51}})
    check("both messages of the time question are kept",
          read()["awaiting_ids"], {"menu": 51, "prompt": 778})
    h.message({"text": "nonsense", "message_id": 60})
    check("asking again drops the previous box and the bad time", bot.deletes, [778, 60])
    h.message({"text": "23:30", "message_id": 61})
    check("the answer takes the question's place", [e[0] for e in bot.edits[-1:]], [51])
    check("the box and the typed time go", bot.deletes[-2:], [778, 61])
    check("nothing is left to sweep", read()["awaiting_ids"], {})
    h.callback({"id": "a", "data": "awake_until", "message": {"message_id": 52}})
    h.message({"text": "/status", "message_id": 62})
    holding.check_awaiting(bot)
    check("a command leaves the question, and it goes",
          bot.deletes[-2:], [52, 778])
    h.callback({"id": "a", "data": "awake_until", "message": {"message_id": 53}})
    h.callback({"id": "b", "data": "menu_back", "message": {"message_id": 53}})
    deleted = list(bot.deletes)
    holding.check_awaiting(bot)
    check("'back' keeps the message it turned into the menu",
          bot.deletes[len(deleted):], [778])


# --- a topic per feature -----------------------------------------------------
#
# Features run in parallel, each with its own channel (ask/<slug>/), and each
# feature's questions go to its own topic in the chat. The repository's own
# questions stay in the main chat. What the bot knows of a feature lives in the
# feature's worktree; the topic is deleted when the clean-up is through.



def feature_channel(repo, slug):
    d = os.path.join(repo, ".git", "sclaude", "ask", slug)
    os.makedirs(os.path.join(d, "closed"), exist_ok=True)
    return d


def feature_tree(repo, slug):
    tree = os.path.join(os.path.dirname(repo), "%s-%s" % (os.path.basename(repo), slug))
    d = os.path.join(tree, ".sclaude", "local", "feature")
    os.makedirs(d, exist_ok=True)
    # As git writes it in a worktree: it names the repository it belongs to.
    with open(os.path.join(tree, ".git"), "w") as fh:
        fh.write("gitdir: %s/.git/worktrees/%s-%s\n" % (repo, os.path.basename(repo), slug))
    with open(os.path.join(d, "state.json"), "w") as fh:
        json.dump({"step": "development"}, fh)
    return d


def reply_in(channel):
    try:
        with open(os.path.join(channel, "answer.json")) as fh:
            return json.load(fh).get("reply")
    except (OSError, ValueError):
        return None


def lay_in(channel, qid, prompt="Ship it? [y/n] ", form="yn"):
    with open(os.path.join(channel, "ask.json"), "w") as fh:
        json.dump({"prompt": prompt, "form": form, "context": "", "id": qid,
                   "pid": os.getpid()}, fh)


def unlay(channel):
    for f in ("ask.json", "answer.json"):
        try:
            os.unlink(os.path.join(channel, f))
        except OSError:
            pass


# The name: the slug first, since a phone shows about thirty characters of it,
# the repository after it while there is room, and a cut slug marked.
check("a short slug keeps the repository",
      topics.topic_name("shop", "login-fix"), "login-fix · shop")
long_slug = "redirect-after-login-on-safari-when-the-cookie-is-stale"
check_true("a long slug drops the repository",
           "shop" not in topics.topic_name("shop", long_slug))
check_true("and is cut to the limit",
           len(topics.topic_name("shop", long_slug)) <= topics.TOPIC_NAME_MAX)
check_true("a cut is marked", topics.topic_name("shop", long_slug).endswith("…"))
check("a message in the main chat is in no topic",
      topics.message_thread({"message_thread_id": 5}), 0)
check("a message in a topic is in it",
      topics.message_thread({"message_thread_id": 5, "is_topic_message": True}), 5)

with sandbox() as box:
    root = os.path.join(box.dir, "home")
    repo = os.path.join(root, "shop")
    os.makedirs(os.path.join(repo, ".git", "sclaude"))
    old_repos, old_path, old_run = repos.known_repos, repos.repo_path, shell.run
    repos.known_repos = lambda: [repo]
    # The card asks `sclaude status` and systemctl; neither is under test here.
    shell.run = lambda cmd, timeout=25: ""
    repos.repo_path = lambda name: repo if name == "shop" else None
    try:
        a, b = feature_channel(repo, "a"), feature_channel(repo, "b")
        tree_a, tree_b = feature_tree(repo, "a"), feature_tree(repo, "b")
        bot = FakeBot()
        lay_in(a, "qa")
        lay_in(b, "qb")
        lay_in(os.path.join(repo, ".git", "sclaude"), "qr", "Feature name: ", "")
        asks.check_asks(bot)
        # Each new topic opens with the feature's card.
        check("three questions at once all go out, two topics with their cards",
              len(bot.sent), 5)
        rec_a = json.load(open(os.path.join(tree_a, "telegram.json")))
        rec_b = json.load(open(os.path.join(tree_b, "telegram.json")))
        check("the feature's record is in its worktree", rec_a["shown"]["id"], "qa")
        check("its topic too", rec_a["thread"] in bot.topics, True)
        check("the daemon's state keeps only the repository's question",
              sorted(read()["ask_shown"]), ["shop"])
        check("the repository's question stays in the main chat",
              sorted(bot.threads), sorted([0] + [rec_a["thread"], rec_b["thread"]] * 2))
        check("the topic is named after the feature", bot.topics[rec_a["thread"]],
              "a · shop")

        # Typed in a feature's topic, text answers that feature — though
        # three questions are open.
        h = handling.Handler(bot)
        h.message({"text": "y", "message_id": 70, "is_topic_message": True,
                   "message_thread_id": rec_b["thread"]})
        check("a typed answer in a topic reaches its feature", reply_in(b), "y")
        check("and no other channel", reply_in(a), None)
        # In the main chat, the features' questions in their topics do not
        # count: the text answers the one question the main chat shows.
        h.message({"text": "y", "message_id": 71})
        check("main-chat text leaves the topics' questions", reply_in(a), None)
        check("and answers the main chat's",
              reply_in(os.path.join(repo, ".git", "sclaude")), "y")
        os.unlink(os.path.join(repo, ".git", "sclaude", "answer.json"))
        # Shown in the repository's new-feature topic, "Feature name:" is
        # answered there: that topic has no feature of its own yet.
        with state.locked() as st:
            # Shown afresh there: the text above answered it in the main chat.
            st["ask_shown"]["shop"]["thread"] = 977
            st["ask_shown"]["shop"].pop("answered", None)
        h.message({"text": "ok", "message_id": 73})
        check("main-chat text leaves the question shown in the new-feature topic",
              reply_in(os.path.join(repo, ".git", "sclaude")), None)
        h.message({"text": "login-fix", "message_id": 72, "is_topic_message": True,
                   "message_thread_id": 977})
        check("a name typed in the new-feature topic answers its question",
              reply_in(os.path.join(repo, ".git", "sclaude")), "login-fix")
        os.unlink(os.path.join(repo, ".git", "sclaude", "answer.json"))
        with state.locked() as st:
            st["ask_shown"]["shop"]["thread"] = 0

        # A press answers the channel its message shows.
        rec_a["shown"]["msg"] = 801
        with open(os.path.join(tree_a, "telegram.json"), "w") as fh:
            json.dump(rec_a, fh)
        h.callback({"id": "c", "data": "answer:shop:n", "message": {"message_id": 801}})
        check("a press reaches the feature its message shows", reply_in(a), "n")
        check("not the repository's channel",
              reply_in(os.path.join(repo, ".git", "sclaude")), None)
        deletes = list(bot.deletes)
        h.callback({"id": "c", "data": "answer:shop:n", "message": {"message_id": 801}})
        check("a second press on the answer deletes nothing", bot.deletes, deletes)
        check("and is answered plainly", bot.answers[-1], (None, False))

        # The topic deleted by hand: the next question makes a new one.
        bot2 = FakeBot()
        unlay(a)
        asks.check_asks(bot2)
        lay_in(a, "qa2")
        asks.check_asks(bot2)
        rec_a2 = json.load(open(os.path.join(tree_a, "telegram.json")))
        check_true("a deleted topic is made again", rec_a2["thread"] != rec_a["thread"])
        check("and the question arrives in it", bot2.threads[-1], rec_a2["thread"])

        # Without Threaded Mode everything goes to the main chat.
        bot3 = FakeBot()
        bot3.no_topics = True
        c = feature_channel(repo, "c")
        lay_in(c, "qc")
        asks.check_asks(bot3)
        check("no topics — the main chat", bot3.threads, [0])

        with state.locked() as st:
            st["topics_off_until"] = 0     # the refusal above is remembered
        check("nothing is kept outside a worktree",
              os.path.exists(os.path.join(c, "telegram.json")), False)
        # A feature channel with no worktree gets no topic: there would be
        # nowhere to keep it.
        bot3b = FakeBot()
        d = feature_channel(repo, "d")
        lay_in(d, "qd")
        asks.check_asks(bot3b)
        check("no worktree — no topic", (bot3b.topics, bot3b.threads), ({}, [0]))
        unlay(d)

        # The clean-up: the worktree's removal leaves the record in the
        # channel's end mark (ask_feature_end), and the bot deletes the topic
        # named there and the channel at once.
        unlay(a)
        bot4 = FakeBot()
        bot4.topics = dict(bot2.topics)
        asks.check_asks(bot4)
        topics.check_topics(bot4)
        check("a live feature keeps its topic", bot4.deleted_topics, [])
        record = open(os.path.join(tree_a, "telegram.json")).read()
        shutil.rmtree(os.path.dirname(os.path.dirname(os.path.dirname(tree_a))))
        with open(os.path.join(a, "ended"), "w") as fh:
            fh.write(record)
        topics.check_topics(bot4)
        check("the end mark deletes the topic", bot4.deleted_topics, [rec_a2["thread"]])
        check("and the channel", os.path.exists(a), False)

        # A worktree removed by hand: the channel goes after the grace, the
        # topic cannot — its id went with the worktree.
        unlay(b)
        asks.check_asks(bot4)
        shutil.rmtree(os.path.dirname(os.path.dirname(os.path.dirname(tree_b))))
        topics.check_topics(bot4)
        check("a channel changed just now stays", os.path.exists(b), True)
        os.utime(b, (time.time() - topics.TOPIC_GRACE - 1,) * 2)
        topics.check_topics(bot4)
        check("a worktree gone by hand loses its channel", os.path.exists(b), False)
        check("and nothing is deleted blind", bot4.deleted_topics, [rec_a2["thread"]])

        # --- the feature's card ----------------------------------------------
        e = feature_channel(repo, "e")
        tree_e = feature_tree(repo, "e")
        bot5 = FakeBot()
        h5 = handling.Handler(bot5)
        # From the feature list: the card goes to the feature's topic, pinned,
        # and the list says where it went.
        h5.callback({"id": "c", "data": "topic:shop:e", "message": {"message_id": 600}})
        rec_e = json.load(open(os.path.join(tree_e, "telegram.json")))
        check("the list opens the feature's topic", rec_e["thread"] in bot5.topics, True)
        check("its card is the topic's first message",
              (bot5.threads, bot5.sent and rec_e["card"]), ([rec_e["thread"]], 777))
        check("and is not pinned — a pin announces itself in the main chat",
              bot5.pins, [])
        check_true("the list says where the card went",
                   "📌" in bot5.edits[-1][1] and bot5.edits[-1][0] == 600)
        card = bot5.sent[-1][1]
        datas = [b.get("callback_data") for row in card for b in row]
        check_true("the card's buttons name the feature",
                   "fc:go:shop/e" in datas and "fc:acts:shop/e" in datas)
        check("in a topic there is no way back to the list",
              [d for d in datas if d and d.startswith("repo:")], [])
        # Pressed again from the list: a fresh card at the bottom, the old goes.
        old_card = rec_e["card"]
        h5.callback({"id": "c", "data": "topic:shop:e", "message": {"message_id": 600}})
        check("one topic for the feature", len(bot5.topics), 1)
        check("the old card goes", bot5.deletes[-1], old_card)
        # "Menu" typed in the topic: a fresh card, and what was typed goes.
        before = len(bot5.sent)
        h5.message({"text": "/menu", "message_id": 610, "is_topic_message": True,
                    "message_thread_id": rec_e["thread"]})
        check("/menu in a topic brings the card", len(bot5.sent), before + 1)
        check("and what was typed goes", bot5.deletes[-1], 610)
        # A card button whose data could not carry the key: the topic tells.
        bot5.thread = rec_e["thread"]
        h5.callback({"id": "c", "data": "fc:refresh", "message": {"message_id": 620}})
        check("a key-less card button acts on the topic's feature",
              bot5.edits[-1][0], 620)
        check_true("and redraws the card, not 'gone'",
                   i18n.t("feat.gone", slug="?") != bot5.edits[-1][1])
        bot5.thread = 0
        # The dev server buttons act on this feature's server.
        acted = []
        saved_dev, saved_act = card_view.feature_dev, card_view.dev_act
        # Stopped when pressed, up on the next look: the handler waits for the
        # server to come up before redrawing, and one that never does costs
        # its whole ten-second wait.
        looks = []
        card_view.feature_dev = lambda r, sl: (looks.append(1), ("e-label", 3001, len(looks) > 1))[1]
        card_view.dev_act = lambda action, label, wt: acted.append((action, label))
        try:
            h5.callback({"id": "c", "data": "fc:start:shop/e", "message": {"message_id": 621}})
            card = bot5.edits[-1]
        finally:
            card_view.feature_dev, card_view.dev_act = saved_dev, saved_act
        check("start starts this feature's server", acted, [("start", "e-label")])
        # A long key does not fit 64 bytes: the button names its action only.
        check("a long key is left to the topic",
              card_view.card_data("go", "shop/" + "x" * 70), "fc:go")
        # Without Threaded Mode the card takes the list's place, with a way back.
        bot6 = FakeBot()
        bot6.no_topics = True
        f = feature_channel(repo, "f")
        feature_tree(repo, "f")
        handling.Handler(bot6).callback({"id": "c", "data": "topic:shop:f",
                                         "message": {"message_id": 700}})
        check("no topics — the card stands in the list's place", bot6.edits[-1][0], 700)

        with state.locked() as st:
            st["topics_off_until"] = 0     # the refusal above is remembered

        # --- one menu screen in the chat -------------------------------------
        # No open question: a word typed here would be taken for its answer.
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        with state.locked() as st:
            st["screens"] = {}
        bot7 = FakeBot()
        h7 = handling.Handler(bot7)
        sent = iter([801, 802, 803, 804])
        bot7.send = lambda text, kb=None, quiet=False, thread=None: next(sent)
        h7.message({"text": "/menu", "message_id": 90})
        h7.message({"text": "/menu", "message_id": 91})
        check("a new menu replaces the previous one", bot7.deletes, [90, 91, 801])
        h7.message({"text": "what now", "message_id": 92})
        check("an unknown word's menu replaces it too", bot7.deletes[-1], 802)
        check("and the word stays", 92 in bot7.deletes, False)
        # A menu that did something becomes what it did, without buttons, and
        # the next screen leaves that line be.
        h7.callback({"id": "c", "data": "menu_status", "message": {"message_id": 803}})
        check("an answered menu loses its buttons", bot7.edits[-1][0], 803)
        h7.message({"text": "/menu", "message_id": 93})
        check("the next screen leaves the answer be", 803 in bot7.deletes, False)

        # --- a new feature's topic ------------------------------------------
        # Started from the bot, a new feature asks for its name before it has
        # one, in the repository's channel; those questions go to a topic made
        # for it, and the named feature takes that topic over.
        saved_start = sessions.start_sclaude
        sessions.start_sclaude = lambda repo_, args: None
        try:
            bot_n = FakeBot()
            handling.Handler(bot_n).callback({"id": "c", "data": "newfeat:shop",
                                              "message": {"message_id": 710}})
            new_thread = topics.new_topic_of("shop")
            check_true("starting a new feature makes its topic", new_thread in bot_n.topics)
            ch_repo = asks.ask_dir(repo)
            os.makedirs(ch_repo, exist_ok=True)
            # Another orchestrator's question in the repository's channel is
            # the main chat's, the topic waiting or not.
            saved_new = topics.asks_for_new
            topics.asks_for_new = lambda pid: False
            lay_in(ch_repo, "qo", prompt="Which feature? ", form="text")
            asks.check_asks(bot_n)
            check("another orchestrator's question stays in the main chat",
                  bot_n.threads[-1], 0)
            unlay(ch_repo)
            asks.check_asks(bot_n)
            topics.asks_for_new = lambda pid: True
            lay_in(ch_repo, "qn", prompt="Name? ", form="text")
            asks.check_asks(bot_n)
            check("its unnamed questions go to that topic", bot_n.threads[-1], new_thread)
            unlay(ch_repo)
            asks.check_asks(bot_n)
            topics.asks_for_new = saved_new
            feature_tree(repo, "n")
            feature_channel(repo, "n")
            check("the named feature takes the topic over",
                  topics.feature_topic(bot_n, "shop", "n"), new_thread)
            check("renamed for it", bot_n.renames[-1],
                  (new_thread, topics.topic_name("shop", "n")))
            check("and the repository has none waiting", topics.new_topic_of("shop"), 0)

            # Phone access changing redraws the cards in the topics: what a
            # card offers depends on it.
            card_n = json.load(open(os.path.join(os.path.dirname(repo), "shop-n",
                                                 ".sclaude", "local", "feature",
                                                 "telegram.json")))["card"]
            saved_gate = phone_access.gate_origin
            try:
                sleep_warning.PHONE_SEEN[0] = None
                phone_access.gate_origin = lambda *a: ""
                bot_c = FakeBot()
                sleep_warning.check_phone(bot_c)
                check("the first look changes nothing", bot_c.edits, [])
                with state.locked() as st:
                    st["screens"] = {"0": 777}
                phone_access.gate_origin = lambda *a: "https://box.tail1.ts.net:8443"
                sleep_warning.check_phone(bot_c)
                check_true("access turned on redraws the card", card_n in [e[0] for e in bot_c.edits])
                check_true("and the main chat's menu, now the way to the app",
                           (777, menus.chat_menu(0)[0]) in bot_c.edits)
                check("and lists the commands for it", bot_c.listed, True)
                edits = len(bot_c.edits)
                sleep_warning.check_phone(bot_c)
                check("no change, no redraw", len(bot_c.edits), edits)
            finally:
                phone_access.gate_origin = saved_gate
                sleep_warning.PHONE_SEEN[0] = None

            # A feature older than the topic is not the one it was made for.
            topics.new_feature_topic(bot_n, "shop")
            waiting = topics.new_topic_of("shop")
            old_tree = feature_tree(repo, "o")
            feature_channel(repo, "o")
            git_file = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(old_tree))), ".git")
            os.utime(git_file, (time.time() - 3600, time.time() - 3600))
            check_true("an older feature gets a topic of its own",
                       topics.feature_topic(bot_n, "shop", "o") != waiting)
            check("and the new one keeps waiting", topics.new_topic_of("shop"), waiting)

            # A start that asks nothing after the name: the topic is taken
            # over as soon as the worktree is there.
            with state.locked() as st:
                st["new_topics"]["shop"]["since"] = int(time.time()) - 5
            feature_tree(repo, "q")
            topics.check_new_topics(bot_n)
            check("a new worktree takes the topic without a question",
                  json.load(open(os.path.join(os.path.dirname(repo), "shop-q",
                                              ".sclaude", "local", "feature",
                                              "telegram.json")))["thread"], waiting)
            check("and it is renamed", bot_n.renames[-1],
                  (waiting, topics.topic_name("shop", "q")))
            topics.new_feature_topic(bot_n, "shop")
            waiting = topics.new_topic_of("shop")

            # Nobody took it over: it goes after a while. (Every worktree here
            # is made older than it, or one would take it over.)
            gone_since = int(time.time()) - topics.NEW_TOPIC_KEEP - 1
            for git in glob.glob(os.path.join(os.path.dirname(repo), "shop-*", ".git")):
                os.utime(git, (gone_since - 3600, gone_since - 3600))
            with state.locked() as st:
                st["new_topics"]["shop"]["since"] = gone_since
            topics.check_new_topics(bot_n)
            check_true("an abandoned new-feature topic is deleted", waiting in bot_n.deleted_topics)
            check("and forgotten", topics.new_topic_of("shop"), 0)
        finally:
            sessions.start_sclaude = saved_start

        # --- the review's corner cases ---------------------------------------
        # A send that fails as the network does keeps the topic: no second one,
        # and the question is sent again on the next turn.
        g = feature_channel(repo, "g")
        tree_g = feature_tree(repo, "g")
        bot8 = FakeBot()
        topics.feature_topic(bot8, "shop", "g")
        thread_g = json.load(open(os.path.join(tree_g, "telegram.json")))["thread"]
        lay_in(g, "qg")
        bot8.offline = True
        asks.check_asks(bot8)
        check("a failed send makes no second topic",
              json.load(open(os.path.join(tree_g, "telegram.json")))["thread"], thread_g)
        check("and remembers no message", "shown" in json.load(
            open(os.path.join(tree_g, "telegram.json"))), False)
        bot8.offline = False
        asks.check_asks(bot8)
        check("the next turn sends it", bot8.threads[-1], thread_g)
        unlay(g)

        # The end mark stays until the topic is really gone.
        record = open(os.path.join(tree_g, "telegram.json")).read()
        shutil.rmtree(os.path.dirname(os.path.dirname(os.path.dirname(tree_g))))
        with open(os.path.join(g, "ended"), "w") as fh:
            fh.write(record)
        bot8.offline = True
        topics.check_topics(bot8)
        check("a failed topic delete keeps the mark",
              os.path.exists(os.path.join(g, "ended")), True)
        bot8.offline = False
        topics.check_topics(bot8)
        check("the next turn deletes the topic", bot8.deleted_topics, [thread_g])
        check("and then the channel", os.path.exists(g), False)

        # The last question settled before the worktree went: answered, it is
        # replaced by its answer even with no worktree to remember it in.
        h_ch = feature_channel(repo, "h")
        tree_h = feature_tree(repo, "h")
        bot9 = FakeBot()
        bot9.no_topics = True
        lay_in(h_ch, "qh", "Remove all of it? [y/n] ")
        asks.check_asks(bot9)
        record = open(os.path.join(tree_h, "telegram.json")).read()
        with open(os.path.join(h_ch, "closed", "qh.json"), "w") as fh:
            json.dump({"id": "qh", "reply": "y", "from": "tty"}, fh)
        unlay(h_ch)
        shutil.rmtree(os.path.dirname(os.path.dirname(os.path.dirname(tree_h))))
        with open(os.path.join(h_ch, "ended"), "w") as fh:
            fh.write(record)
        asks.check_asks(bot9)
        topics.check_topics(bot9)
        check_true("the last question becomes its answer",
                   bot9.edits and i18n.t("ask.yes") in bot9.edits[-1][1])
        check("rather than being deleted", bot9.deletes, [])

        with state.locked() as st:
            st["topics_off_until"] = 0     # the refusal above is remembered

        # A mark left by an earlier feature of the same name is not this one's.
        i_ch = feature_channel(repo, "i")
        feature_tree(repo, "i")
        open(os.path.join(i_ch, "ended"), "w").close()
        topics.check_topics(FakeBot())
        check("a stale mark under a live worktree goes, the channel stays",
              (os.path.exists(os.path.join(i_ch, "ended")), os.path.exists(i_ch)),
              (False, True))

        # A record is not written into a worktree that is being removed.
        tree_j = feature_tree(repo, "j")
        path_j = topics.record_path(repo, "j")
        shutil.rmtree(os.path.dirname(os.path.dirname(os.path.dirname(tree_j))))
        saved_path = topics.record_path
        topics.record_path = lambda r, sl: path_j
        try:
            topics.save_record(repo, "j", {"thread": 1})
        finally:
            topics.record_path = saved_path
        check("a removed worktree is not made again",
              os.path.exists(os.path.dirname(path_j)), False)

        # Text typed in a topic while "until when?" waits in the main chat is
        # the topic's, not the time.
        with state.locked() as st:
            st["awaiting"] = "awake_until"
            st["awaiting_thread"] = 0
        bot10 = FakeBot()
        handling.Handler(bot10).message({"text": "my-branch", "message_id": 95,
                                         "is_topic_message": True,
                                         "message_thread_id": rec_e["thread"]})
        check("text in a topic is not taken for the time", bot10.asks, [])
        check("the wait goes on", read()["awaiting"], "awake_until")
        with state.locked() as st:
            st["awaiting"] = ""

        # A card outside a topic whose buttons could not carry the feature
        # finds it by its message.
        with state.locked() as st:
            st["main_cards"] = {"700": "shop/f", "701": "shop/e"}
        bot11 = FakeBot()
        handling.Handler(bot11).callback({"id": "c", "data": "fc:refresh",
                                          "message": {"message_id": 701}})
        check_true("a key-less button on a main-chat card finds its feature",
                   bot11.edits and bot11.edits[-1][1] != i18n.t("feat.gone", slug="?"))

        # --- the second review's cases ---------------------------------------
        # A worktree of "shop-admin" is not a feature of "shop".
        other = os.path.join(root, "shop-admin")
        os.makedirs(os.path.join(other, ".git"))
        feature_tree(other, "x")
        check("a neighbour repository's worktree is not this one's feature",
              "admin-x" in topics.feature_records(repo), False)

        # Neither yes nor no typed to a yes/no question stays a question.
        k = feature_channel(repo, "k")
        feature_tree(repo, "k")
        bot12 = FakeBot()
        lay_in(k, "qk")
        asks.check_asks(bot12)
        thread_k = topics.load_record(repo, "k")["thread"]
        edits = len(bot12.edits)
        handling.Handler(bot12).message({"text": "maybe", "message_id": 96,
                                         "is_topic_message": True,
                                         "message_thread_id": thread_k})
        check("'maybe' to a yes/no question is not shown as its answer",
              len(bot12.edits), edits)
        check("and the question's message stays known",
              bool((asks.get_shown("shop/k") or {}).get("msg")), True)
        unlay(k)

        # A mark set aside for a new feature of the same name still deletes the
        # old topic, and leaves the channel to the new feature.
        with open(os.path.join(k, "ended-1"), "w") as fh:
            json.dump({"thread": 4242}, fh)
        bot13 = FakeBot()
        bot13.topics[4242] = "old"
        # On the questions' pass: before the channel's records are read.
        asks.check_asks(bot13)
        check("an old feature's topic goes by its set-aside mark",
              bot13.deleted_topics, [4242])
        check("and the channel stays", (os.path.exists(k),
              os.path.exists(os.path.join(k, "ended-1"))), (True, False))

        # A copied entry the bot has settled since is history, not deleted.
        with open(os.path.join(k, "ended"), "w") as fh:
            json.dump({"shown": {"id": "gone", "msg": 555}}, fh)
        shutil.rmtree(os.path.join(root, "shop-k"))
        bot14 = FakeBot()
        topics.check_topics(bot14)
        check("a settled message is left alone at the end", bot14.deletes, [])

        # Without Threaded Mode the refusal is remembered.
        with state.locked() as st:
            st["topics_off_until"] = 0
        bot15 = FakeBot()
        bot15.no_topics = True
        made = []
        def refuse(nm):
            made.append(nm)
            bot15.last_error = "bad request: the chat is not a forum"
            return 0
        bot15.create_topic = refuse
        feature_tree(repo, "m")
        topics.feature_topic(bot15, "shop", "m")
        topics.feature_topic(bot15, "shop", "m")
        check("a refused topic is not asked for again at once", len(made), 1)
        with state.locked() as st:
            st["topics_off_until"] = 0

        # Any other refusal holds topics off too, longer on each repeat:
        # Telegram has made a broken topic for every such refusal.
        bot15b = FakeBot()
        made = []
        def refuse_wrong_home(nm):
            made.append(nm)
            bot15b.last_error = '{"ok":false,"error_code":400,"description":"bad request: bot_topic_wrong_home"}'
            return 0
        bot15b.create_topic = refuse_wrong_home
        feature_tree(repo, "w")
        before = int(time.time())
        topics.feature_topic(bot15b, "shop", "w")
        topics.feature_topic(bot15b, "shop", "w")
        check("a topic refused with a 400 is not asked for every turn", len(made), 1)
        st = state.read()
        check("the first refusal holds topics off for the first wait",
              st.get("topics_off_until", 0) - before in range(topics.TOPICS_REFUSED_FIRST - 1,
                                                                topics.TOPICS_REFUSED_FIRST + 2), True)
        check("meanwhile a note goes to the main chat",
              card_view.note_topic(bot15b, "shop", "w"), 0)
        with state.locked() as st:
            st["topics_off_until"] = 0
        topics.feature_topic(bot15b, "shop", "w")
        check("a repeat waits twice as long",
              state.read().get("topics_refused_wait"), 2 * topics.TOPICS_REFUSED_FIRST)
        with state.locked() as st:
            st["topics_off_until"] = 0
            st["topics_refused_wait"] = topics.TOPICS_REFUSED_MAX
        topics.feature_topic(bot15b, "shop", "w")
        check("the wait stops growing at its ceiling",
              state.read().get("topics_refused_wait"), topics.TOPICS_REFUSED_MAX)
        with state.locked() as st:
            st["topics_off_until"] = 0
        bot15c = FakeBot()
        check("a topic made again", bool(topics.feature_topic(bot15c, "shop", "w")), True)
        check("clears the wait", state.read().get("topics_refused_wait") or 0, 0)
        offline = FakeBot()
        offline.offline = True
        feature_tree(repo, "v")
        topics.feature_topic(offline, "shop", "v")
        check("the network is not a refusal", state.read().get("topics_off_until") or 0, 0)

        def refusing(body):
            bot = FakeBot()
            tries = []
            def refuse(nm):
                tries.append(nm)
                bot.last_error = body
                return 0
            bot.create_topic = refuse
            return bot, tries
        # A refusal of one request holds that feature alone.
        bot_n, tries = refusing('{"ok":false,"error_code":400,"description":"bad request: topic_name_invalid"}')
        feature_tree(repo, "u")
        topics.feature_topic(bot_n, "shop", "u")
        topics.feature_topic(bot_n, "shop", "u")
        check("a refused name is not asked for every turn", len(tries), 1)
        check("it does not hold the chat", state.read().get("topics_off_until") or 0, 0)
        check("its notes go to the main chat meanwhile", card_view.note_topic(bot_n, "shop", "u"), 0)
        feature_tree(repo, "t")
        check("another feature still gets its topic",
              bool(topics.feature_topic(FakeBot(), "shop", "t")), True)
        topics.TOPIC_REFUSED.clear()
        # A rate limit is not a refusal; a 403 is about the whole chat.
        bot_r, tries = refusing('{"ok":false,"error_code":429,"description":"too many requests"}')
        feature_tree(repo, "s")
        topics.feature_topic(bot_r, "shop", "s")
        topics.feature_topic(bot_r, "shop", "s")
        check("a rate limit is asked again", (len(tries), state.read().get("topics_off_until") or 0),
              (2, 0))
        bot_5, tries = refusing('{"ok":false,"error_code":500,"description":"internal server error"}')
        topics.feature_topic(bot_5, "shop", "s")
        topics.feature_topic(bot_5, "shop", "s")
        check("a server error is asked again",
              (len(tries), state.read().get("topics_off_until") or 0), (2, 0))
        bot_x, tries = refusing('{"ok":false,"error_code":400,"description":"bad request: not enough rights to create a topic"}')
        topics.feature_topic(bot_x, "shop", "s")
        check("an unknown refusal holds the chat", (state.read().get("topics_off_until") or 0) > 0, True)
        with state.locked() as st:
            st["topics_off_until"] = 0
        bot_f, tries = refusing("http error 403: forbidden")
        topics.feature_topic(bot_f, "shop", "s")
        check("a 403 holds the chat", (state.read().get("topics_off_until") or 0) > 0, True)
        # A topic made by the new-feature path clears the wait too.
        with state.locked() as st:
            st["topics_off_until"] = 0
            st.pop("new_topics", None)
        check("a new-feature topic made", bool(topics.new_feature_topic(FakeBot(), "shop")), True)
        check("clears the wait as well", state.read().get("topics_refused_wait") or 0, 0)
        with state.locked() as st:
            st.pop("new_topics", None)

        # The feature list keeps within Telegram's 64 bytes.
        saved_feats, saved_choice = repos.features_of_name, repos.repo_choice
        repos.features_of_name = lambda n: ([("s" * 50, "1/6 plan", ""),
                                                ("t" * 70, "1/6 plan", "")], "")
        repos.repo_choice = lambda: "/home/u/" + "r" * 20
        try:
            datas = [b["callback_data"] for row in sessions.features_keyboard("r" * 20)
                     for b in row]
        finally:
            repos.features_of_name, repos.repo_choice = saved_feats, saved_choice
        check("every button's data fits", all(len(d.encode()) <= 64 for d in datas), True)
        check("a long repository is left out of the data", "topic::" + "s" * 50 in datas, True)

        # --- the third review's cases ----------------------------------------
        n = feature_channel(repo, "n")
        feature_tree(repo, "n")
        bot16 = FakeBot()
        # Ids of its own: other features' messages in this sandbox are 777.
        ids16 = iter(range(5000, 5100))
        plain_send = bot16.send
        bot16.send = lambda text, kb=None, quiet=False, thread=None: (
            plain_send(text, kb, quiet, thread) and next(ids16))
        lay_in(n, "q1", "Delete them? [y/n] ")
        asks.check_asks(bot16)
        m1 = asks.get_shown("shop/n")["msg"]
        # Answered at the laptop, and the next question laid out before the
        # bot's turn: a press on the first must not answer the second.
        unlay(n)
        with open(os.path.join(n, "closed", "q1.json"), "w") as fh:
            json.dump({"id": "q1", "reply": "y", "from": "tty"}, fh)
        lay_in(n, "q2", "Force-delete it? [y/n] ")
        h16 = handling.Handler(bot16)
        h16.callback({"id": "c", "data": "answer:shop:y", "message": {"message_id": m1}})
        check("a press does not answer a question it was not shown", reply_in(n), None)
        check("it says the question is closed", bot16.answers[-1], (i18n.t("ask.gone"), False))
        check("and leaves the message for the loop to answer", bot16.deletes, [])
        asks.check_asks(bot16)
        check_true("the loop turns it into the laptop's answer",
                   any(e[0] == m1 and i18n.t("ask.by.terminal") in e[1] for e in bot16.edits))
        unlay(n)

        # The last question with no record left: its buttons go, its text stays.
        with open(os.path.join(n, "ended"), "w") as fh:
            json.dump({"shown": {"id": "lost", "msg": 556}}, fh)
        shutil.rmtree(os.path.join(root, "shop-n"))
        bot17 = FakeBot()
        topics.check_topics(bot17)
        check("no record — the buttons go, the message stays",
              (bot17.unbuttoned, bot17.deletes), ([556], []))

        # A photo in a feature's topic is not a request for the menu.
        bot18 = FakeBot()
        handling.Handler(bot18).message({"message_id": 97, "is_topic_message": True,
                                         "message_thread_id": rec_e["thread"],
                                         "photo": [{}]})
        check("a photo in a topic stays, no card", (bot18.deletes, bot18.sent), ([], []))

        # --- the fourth review's cases ---------------------------------------
        # The end of a feature leaves what a new feature of the same name has
        # written meanwhile.
        o = feature_channel(repo, "o")
        open(os.path.join(o, "ended"), "w").close()
        lay_in(o, "new-one")
        topics.clear_channel(o)
        check("clearing a channel keeps a new question",
              (os.path.exists(os.path.join(o, "ask.json")),
               os.path.exists(os.path.join(o, "ended"))), (True, False))
        unlay(o)
        topics.clear_channel(o)
        check("and an emptied channel goes", os.path.exists(o), False)

        # --- the fifth review's cases ----------------------------------------
        # Typed text answers only the question the chat shows.
        q = feature_channel(repo, "q")
        feature_tree(repo, "q")
        bot19 = FakeBot()
        ids19 = iter(range(6000, 6100))
        plain19 = bot19.send
        bot19.send = lambda text, kb=None, quiet=False, thread=None: (
            plain19(text, kb, quiet, thread) and next(ids19))
        lay_in(q, "q1", "Branch name: ", "")
        asks.check_asks(bot19)
        thread_q = topics.load_record(repo, "q")["thread"]
        unlay(q)
        lay_in(q, "q2", "Something else: ", "")
        handling.Handler(bot19).message({"text": "main", "message_id": 98,
                                         "is_topic_message": True,
                                         "message_thread_id": thread_q})
        check("typed text does not answer a question not yet shown", reply_in(q), None)
        unlay(q)

        # The short list form is only for the remembered repository.
        saved_feats, saved_choice = repos.features_of_name, repos.repo_choice
        repos.features_of_name = lambda n: ([("s" * 50, "1/6 plan", "")], "")
        repos.repo_choice = lambda: "/elsewhere/other"
        try:
            datas = [b["callback_data"] for row in sessions.features_keyboard("r" * 20)
                     for b in row]
        finally:
            repos.features_of_name, repos.repo_choice = saved_feats, saved_choice
        check("no short form for a repository not remembered",
              [d for d in datas if d.startswith("topic:")], [])

        # A screen in a topic replaces that topic's screen, not the main chat's.
        with state.locked() as st:
            st["screens"] = {}
        bot20 = FakeBot()
        ids20 = iter(range(7000, 7100))
        plain20 = bot20.send
        bot20.send = lambda text, kb=None, quiet=False, thread=None: (
            plain20(text, kb, quiet, thread) and next(ids20))
        h20 = handling.Handler(bot20)
        h20.message({"text": "/settings", "message_id": 99})
        bot20.thread = 77
        h20.message({"text": "/settings", "message_id": 100})
        check("a topic's screen leaves the main chat's", 7000 in bot20.deletes, False)

        # --- the sixth review's cases ----------------------------------------
        # Text in the main chat answers no question the chat has not shown.
        r_ch = feature_channel(repo, "r")
        feature_tree(repo, "r")
        lay_in(r_ch, "unseen")
        handling.Handler(FakeBot()).message({"text": "y", "message_id": 101})
        check("text answers no question not yet shown", reply_in(r_ch), None)
        unlay(r_ch)

        # A worktree whose .git names its repository by a relative path.
        tree_rel = os.path.join(root, "shop-rel")
        os.makedirs(os.path.join(tree_rel, ".sclaude", "local", "feature"))
        with open(os.path.join(tree_rel, ".sclaude", "local", "feature", "telegram.json"), "w") as fh:
            fh.write("{}")
        with open(os.path.join(tree_rel, ".git"), "w") as fh:
            fh.write("gitdir: ../shop/.git/worktrees/shop-rel\n")
        check("a relative gitdir is the worktree's", "rel" in topics.feature_records(repo), True)

        # A question in a feature's topic does not repeat the card above it.
        body = asks.ask_text("shop", {"prompt": "Which?", "form": "", "feature": "e"},
                                 in_topic=True)
        check("no card inside a question in a topic",
              i18n.t("feat.gone", slug="e") in body, False)

        # --- the control review's cases --------------------------------------
        no = asks.answered_text("shop", {"prompt": "Delete?", "form": "yn"}, "n")
        check("a 'no' carries one mark, its own", ("✅" in no, i18n.t("ask.no") in no),
              (False, True))
        typed = asks.answered_text("shop", {"prompt": "Name?", "form": ""}, "x")
        check_true("any other answer is marked answered", "✅ " in typed)

        # A warning unanswered through the night is not "extended" next morning.
        now_n = int(time.time())
        with state.locked() as st:
            st.update(dict(until_ts=now_n + 3600, warned_for_ts=now_n - 30000,
                           warn_message_id=33, decision=""))
        bot21 = FakeBot()
        sleep_warning.settle_warning(bot21, read(), now_n)
        check("a warning past its night goes rather than claim an extension",
              (bot21.edits, bot21.deletes), ([], [33]))

        # Text for a question laid out but not shown yet: not "closed".
        s_ch = feature_channel(repo, "s")
        feature_tree(repo, "s")
        # Every other question in this sandbox closed: one open, one target.
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        lay_in(s_ch, "unshown")
        bot22 = FakeBot()
        handling.Handler(bot22).message({"text": "y", "message_id": 102})
        # Not shown anywhere yet: no topic to point to, it may still come here.
        check("main-chat text for a feature's unshown question says it is coming",
              bot22.sent[-1][0] if bot22.sent else "", i18n.t("ask.notyet"))
        unlay(s_ch)

        # --- the ninth review's case -----------------------------------------
        # A topic not made for a passing reason: the question waits for the
        # next turn rather than settling in the main chat.
        with state.locked() as st:
            st["topics_off_until"] = 0
        t_ch = feature_channel(repo, "t")
        feature_tree(repo, "t")
        lay_in(t_ch, "qt")
        bot23 = FakeBot()
        bot23.offline = True
        asks.check_asks(bot23)
        check("a passing failure to make a topic sends nothing to the main chat",
              bot23.sent, [])
        bot23.offline = False
        asks.check_asks(bot23)
        check_true("the next turn makes the topic and asks there",
                   bot23.threads and bot23.threads[-1] != 0)
        unlay(t_ch)

        # --- the tenth review's cases ----------------------------------------
        check("'+2' is not an option", asks.option_in_range({"form": "pick:3"}, "+2"), False)
        check("'2' is", asks.option_in_range({"form": "pick:3"}, " 2 "), True)
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        u = feature_channel(repo, "u")
        feature_tree(repo, "u")
        lay_in(u, "qu", "Branch name: ", "")
        bot24 = FakeBot()
        asks.check_asks(bot24)
        handling.Handler(bot24).message({"text": "a note", "message_id": 103})
        check("a word in the main chat does not answer a question in a topic",
              (reply_in(u), bot24.sent[-1][0]), (None, i18n.t("ask.intopic")))
        unlay(u)

        # --- the eleventh review's cases -------------------------------------
        # A feature's question in its topic does not keep text typed in the
        # main chat from answering the main chat's own question.
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        v = feature_channel(repo, "v")
        feature_tree(repo, "v")
        lay_in(v, "qv")
        root_ch = os.path.join(repo, ".git", "sclaude")
        lay_in(root_ch, "qname", "Feature name: ", "")
        bot25 = FakeBot()
        ids25 = iter(range(8000, 8100))
        plain25 = bot25.send
        bot25.send = lambda text, kb=None, quiet=False, thread=None: (
            plain25(text, kb, quiet, thread) and next(ids25))
        asks.check_asks(bot25)
        handling.Handler(bot25).message({"text": "new-thing", "message_id": 104})
        check("main-chat text answers the main chat's question",
              (reply_in(root_ch), reply_in(v)), ("new-thing", None))
        unlay(root_ch)

        # A topic renewed after being deleted by hand shows its open question
        # again.
        rec_v = topics.load_record(repo, "v")
        check_true("the question is shown in the topic", (rec_v.get("shown") or {}).get("thread"))
        topics.feature_topic(bot25, "shop", "v", renew=True)
        check("renewing forgets the lost message", "shown" in topics.load_record(repo, "v"), False)
        unlay(v)

        # --- the twelfth review's cases --------------------------------------
        # A feature's question not shown yet does not keep main-chat text from
        # answering the main chat's own question.
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        w = feature_channel(repo, "w")
        feature_tree(repo, "w")
        lay_in(os.path.join(repo, ".git", "sclaude"), "qname2", "Feature name: ", "")
        bot26 = FakeBot()
        asks.check_asks(bot26)
        lay_in(w, "unshown-w")
        handling.Handler(bot26).message({"text": "other-thing", "message_id": 105})
        check("an unshown feature question does not block the main chat's",
              reply_in(os.path.join(repo, ".git", "sclaude")), "other-thing")
        unlay(os.path.join(repo, ".git", "sclaude"))
        unlay(w)

        # A finished channel goes with a killed writer's leftovers in it.
        x_ch = feature_channel(repo, "x")
        open(os.path.join(x_ch, "closed", ".abc.123"), "w").close()
        open(os.path.join(x_ch, "answer.json.99"), "w").close()
        check("leftovers do not keep a finished channel", topics.clear_channel(x_ch), True)

        # --- the thirteenth review's cases -----------------------------------
        # A bad time goes with its box: the chat keeps only the new prompt.
        with state.locked() as st:
            st["awaiting"] = "awake_until"
            st["awaiting_thread"] = 0
        bot27 = FakeBot()
        handling.Handler(bot27).message({"text": "abc", "message_id": 106})
        check("a bad time typed goes", 106 in bot27.deletes, True)
        with state.locked() as st:
            st["awaiting"] = ""
        # A try for a feature gone while it waited does not stay.
        topics.TOPIC_TRIED["gone-repo/none"] = (0, 0)
        asks.check_asks(FakeBot())
        check("gone features leave no tries", "gone-repo/none" in topics.TOPIC_TRIED, False)

        # --- the fourteenth review's cases -----------------------------------
        # A photo while "until when?" waits is not a bad time.
        with state.locked() as st:
            st["awaiting"] = "awake_until"
            st["awaiting_thread"] = 0
        bot28 = FakeBot()
        handling.Handler(bot28).message({"photo": [{}], "message_id": 107})
        check("a photo is not taken for a time", (bot28.deletes, bot28.asks), ([], []))
        with state.locked() as st:
            st["awaiting"] = ""
        # A typed reply that is no answer goes; the question is asked again.
        main_ch = os.path.join(repo, ".git", "sclaude")
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        lay_in(main_ch, "qmaybe")
        bot29 = FakeBot()
        asks.check_asks(bot29)
        handling.Handler(bot29).message({"text": "maybe", "message_id": 108})
        check("a reply that is no answer goes", 108 in bot29.deletes, True)
        unlay(main_ch)
        # Offline, a feature from the list does not get a card in the main chat.
        with state.locked() as st:
            st["topics_off_until"] = 0
        feature_tree(repo, "y")
        bot30 = FakeBot()
        bot30.offline = True
        handling.Handler(bot30).callback({"id": "a", "data": "topic:%s:y" % os.path.basename(repo),
                                          "message": {"message_id": 109}})
        check("offline, the list stays and says so",
              [e[1].endswith(i18n.t("feat.topiclater")) for e in bot30.edits], [True])
        # Past the wait, a refusal that may never pass gives way to the main chat.
        topics.CARD_TRIED[asks.channel_key(os.path.basename(repo), "y")] = (0, int(time.time()))
        handling.Handler(bot30).callback({"id": "a", "data": "topic:%s:y" % os.path.basename(repo),
                                          "message": {"message_id": 110}})
        check("past the wait, the card is drawn here",
              bot30.edits[-1][1].endswith(i18n.t("feat.topiclater")), False)
        # --- the sixteenth review's cases ------------------------------------
        # A failure long ago does not spend a new blip's wait.
        topics.CARD_TRIED[asks.channel_key(os.path.basename(repo), "y")] = (0, 0)
        handling.Handler(bot30).callback({"id": "a", "data": "topic:%s:y" % os.path.basename(repo),
                                          "message": {"message_id": 112}})
        check("an old failure starts no fallback",
              bot30.edits[-1][1].endswith(i18n.t("feat.topiclater")), True)
        # A renewed topic keeps a question shown in the main chat.
        rec_y = topics.load_record(repo, "y")
        rec_y.update(thread=0, shown={"id": "qy", "msg": 55, "thread": 0})
        topics.save_record(repo, "y", rec_y)
        bot32 = FakeBot()
        topics.feature_topic(bot32, os.path.basename(repo), "y", renew=True)
        check("the main chat's copy stays known",
              topics.load_record(repo, "y").get("shown", {}).get("msg"), 55)
        # --- the seventeenth review's cases ----------------------------------
        # Two questions in the main chat: the one replied to takes the text.
        for slug_x, ch_x in asks.ask_channels(repo):
            unlay(ch_x)
        z1, z2 = feature_channel(repo, "z1"), feature_channel(repo, "z2")
        lay_in(z1, "qz1", "Branch name: ", "")
        lay_in(z2, "qz2", "Branch name: ", "")
        bot33 = FakeBot()
        bot33.no_topics = True
        ids33 = iter(range(401, 500))
        real_send = bot33.send
        bot33.send = lambda *a, **k: real_send(*a, **k) and next(ids33)
        asks.check_asks(bot33)
        shown_z2 = (asks.get_shown(asks.channel_key(os.path.basename(repo), "z2")) or {}).get("msg")
        handling.Handler(bot33).message({"text": "loose", "message_id": 113})
        check("two open, no reply: asked which", bot33.sent[-1][0], i18n.t("ask.which"))
        n33 = len(bot33.sent)
        handling.Handler(bot33).message({"text": "stray", "message_id": 117,
                                         "reply_to_message": {"message_id": 99999}})
        check("a reply to neither: asked which",
              (len(bot33.sent) - n33, bot33.sent[-1][0], reply_in(z1), reply_in(z2)),
              (1, i18n.t("ask.which"), None, None))
        handling.Handler(bot33).message({"text": "fix-z2", "message_id": 114,
                                         "reply_to_message": {"message_id": shown_z2}})
        check("the reply answers its question", (reply_in(z1), reply_in(z2)), (None, "fix-z2"))
        # --- the eighteenth review's cases -----------------------------------
        # One of two on screen: text without a reply answers it. The
        # repository's own question is laid out after the turn, not shown yet.
        unlay(z1)
        unlay(z2)
        lay_in(z1, "qz1b", "Branch name: ", "")
        asks.check_asks(bot33)
        main_q = os.path.join(repo, ".git", "sclaude")
        lay_in(main_q, "qmain-late", "Name: ", "")
        handling.Handler(bot33).message({"text": "only-z1", "message_id": 115})
        check("the one on screen takes the text", (reply_in(z1), reply_in(main_q)),
              ("only-z1", None))
        unlay(z1)
        unlay(main_q)
        with state.locked() as st:
            st["topics_off_until"] = 0
        # An out-of-range number typed for a list stays unanswered here.
        lay_in(main_ch, "qpick", "Which one? [1-3] ", "pick:3")
        bot31 = FakeBot()
        asks.check_asks(bot31)
        handling.Handler(bot31).message({"text": "12", "message_id": 111})
        check("a number off the list is not sent on",
              (reply_in(main_ch), bot31.sent[-1][0]), (None, i18n.t("ask.nooption")))
        # A word goes on: a list may take one ("Enter to leave it out").
        handling.Handler(bot31).message({"text": "skip", "message_id": 116})
        check("a word is passed for a list", reply_in(main_ch), "skip")
        check("and is not shown answered before the orchestrator takes it",
              (bot31.edits, 116 in bot31.deletes), ([], True))
        unlay(main_ch)
        # A feature's question in the main chat names its feature.
        check_true("the main chat's copy names the feature",
                   sessions.feature_card(os.path.basename(repo), "y")
                   in asks.ask_text(os.path.basename(repo), {"prompt": "Remove? "}, slug="y"))
    finally:
        repos.known_repos, repos.repo_path = old_repos, old_path
        shell.run = old_run


# ------------------------------------- idling by a tty's two stamps

# A tty has two stamps, and one is not enough. mtime is moved by a program's
# output: a forgotten tab with `tail -f` prints into the void and looks like work
# — because of which the question about a forgotten session was never asked at
# all. atime is moved by reading from the terminal, that is by what was typed,
# but an automaton feeding input into a pty moves it too. Idling is counted by
# the smaller stamp — "nobody is there only when both are silent".
#
# The terminals are real: a faked os.stat would prove only that the fake is set
# up as intended, whereas what we are checking is the kernel's behaviour.

def bash_idle(ttys, heartbeat="/nonexistent"):
    """ttys: names like ['pts/3'] — what ps will show. Prints the idle time."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "bin", "keepawake")
    body = "\n".join([
        subprocess.run(["sed", "-n", "/^idle_seconds()/,/^}/p", script],
                       capture_output=True, text=True).stdout,
        'CODE_HEARTBEAT=%s' % shlex.quote(heartbeat),
        'ps() { printf "%%s\\n" %s; }' % " ".join(shlex.quote(t) for t in ttys),
        "idle_seconds",
    ])
    out = subprocess.run(["bash", "-c", body], capture_output=True, text=True)
    return int(out.stdout.strip() or -1)


def pty_named(age_m, age_a):
    """A live pty with the given stamp ages. Returns (name, process, master)."""
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    proc = subprocess.Popen(["bash", "-c", "read -r x; sleep 30"],
                            stdin=slave, stdout=slave, stderr=slave,
                            preexec_fn=os.setsid, close_fds=True)
    os.close(slave)
    time.sleep(0.3)
    now = time.time()
    os.utime(name, (now - age_a, now - age_m))
    return name, proc, master


# The main check. The stamps have diverged: printing happened a minute ago,
# typing a day ago — that is precisely a forgotten tab with a log. Idling has to
# be counted by the older event. The test fails on a return to plain mtime.
name, proc, master = pty_named(age_m=60, age_a=86400)
try:
    idle = bash_idle([name.replace("/dev/", "")])
    check_true("output to a terminal does not count as presence", idle > 3600)
    check_true("idling is counted by the older stamp", abs(idle - 86400) < 120)
finally:
    proc.kill(); proc.wait(); os.close(master)

# The reverse skew: an automaton fed input (atime is fresh) while there has been
# no output for a long time. Not a person either — one of the stamps is
# silent.
name, proc, master = pty_named(age_m=86400, age_a=60)
try:
    check_true("machine input does not count as presence",
               bash_idle([name.replace("/dev/", "")]) > 3600)
finally:
    proc.kill(); proc.wait(); os.close(master)

# A live person: both stamps are fresh, because the shell echoes what is
# typed.
name, proc, master = pty_named(age_m=5, age_a=5)
try:
    check_true("a live session counts as presence",
               bash_idle([name.replace("/dev/", "")]) < 60)
finally:
    proc.kill(); proc.wait(); os.close(master)

# One live terminal is enough: a forgotten tab next to it spoils nothing.
live, p1, m1 = pty_named(age_m=5, age_a=5)
dead, p2, m2 = pty_named(age_m=60, age_a=86400)
try:
    check_true("one live terminal outweighs a forgotten one",
               bash_idle([live.replace("/dev/", ""),
                          dead.replace("/dev/", "")]) < 60)
finally:
    for p, m in ((p1, m1), (p2, m2)):
        p.kill(); p.wait(); os.close(m)

# The "nothing to measure" placeholder is intact: no sessions is not "a very
# long idle".
check("no terminals — the placeholder", bash_idle([]), 999999)

# A code-server tab holds the machine without a TTY. Its heartbeat is an
# ordinary file that code-server touches once a minute, and mtime there means
# exactly what it says: the two-stamp rule does not apply to it.
hb = os.path.join(tempfile.mkdtemp(), "heartbeat")
open(hb, "w").close()
check_true("code-server's heartbeat counts as presence",
           bash_idle([], heartbeat=hb) < 60)

# ------------------------------------------------------- the choice buttons
#
# A question with the form pick:N arrives in the chat as buttons. While there
# were no option labels, the buttons carried numbers alone — "1 2 3" — and had to
# be pressed while checking against the list in the text above them. Among the
# options there is sometimes "drop the feature", so the cost of a blind press
# here is not zero.


# The labels were passed — a button per option, with its name and its own number
# in the answer.
_kb = asks.ask_keyboard("myapp", {
    "form": "pick:3",
    "options": ["Continue", "Sync with main", "Drop the feature"],
})
check("the choice buttons are labelled", [b[0]["text"] for b in _kb],
      ["Continue", "Sync with main", "Drop the feature"])
check("the choice buttons answer with a number",
      [b[0]["callback_data"] for b in _kb],
      ["answer:myapp:1", "answer:myapp:2", "answer:myapp:3"])

# No labels means the previous behaviour down to the last character: whoever
# does not know about options noticed nothing.
check("without labels the digits remain",
      [b["text"] for row in asks.ask_keyboard("myapp", {"form": "pick:3"}) for b in row],
      ["1", "2", "3"])

# There are as many labels as options — otherwise they cannot be trusted: a list
# that had drifted would label the buttons with the wrong names, and that is
# worse than honest digits.
check("a mismatch in the labels gives digits",
      [b["text"] for row in asks.ask_keyboard(
          "myapp", {"form": "pick:3", "options": ["Continue"]}) for b in row],
      ["1", "2", "3"])

# A long list does become a wall — but at the twenty-fifth option rather than
# the eighth: see the ceiling checks below.

# A label that is too long is cut from the tail: an option's start is what
# matters.
_long = asks.ask_keyboard("myapp", {"form": "pick:1", "options": ["A" * 90]})
check_true("a long label is trimmed", len(_long[0][0]["text"]) <= 60)
check_true("a long label is cut from the tail",
           _long[0][0]["text"].startswith("AAA") and _long[0][0]["text"].endswith("…"))

# An empty label does not leave an empty button: better a number than something
# with nothing for the eye to land on.
check("an empty label is replaced by a number",
      asks.ask_keyboard("myapp", {"form": "pick:1", "options": [""]})[0][0]["text"],
      "1")

# Labelled buttons have a ceiling of their own. Nine options is exactly how many
# the list of actions on a feature has, and with the old shared threshold of
# eight it got no buttons at all — which is what the whole thing was for.
check("nine labelled buttons fit",
      len(asks.ask_keyboard("myapp", {"form": "pick:9",
                                      "options": ["a%d" % i for i in range(9)]})), 9)
check("twenty-four — still yes",
      len(asks.ask_keyboard("myapp", {"form": "pick:24",
                                      "options": ["a%d" % i for i in range(24)]})), 24)
check("twenty-five — as text now",
      asks.ask_keyboard("myapp", {"form": "pick:25",
                                  "options": ["a%d" % i for i in range(25)]}), [])
# The unlabelled ones kept the old one: a digit is checked against the list by
# eye, and by the ninth that costs more than typing the number by hand.
check("nine unlabelled ones do not fit",
      asks.ask_keyboard("myapp", {"form": "pick:9"}), [])

# The numbered list above labelled buttons is the same list a second time. We
# remove precisely that, leaving the lines that explain the question.
_ctx = "71-email · issue #71\n  1)  Continue  step 2/6 development\n  2)  Drop  clears all"
_named = asks.ask_text("myapp", {"form": "pick:2", "prompt": "Which one?",
                                 "context": _ctx, "options": ["Continue", "Drop"]})
check_true("the list above labelled buttons is removed", "1)  Continue" not in _named)
check_true("the line with the issue next to the buttons stayed", "issue #71" in _named)

# Without labels the list has to stay: "3" says nothing until it is written next
# to it what the third option is.
_bare = asks.ask_text("myapp", {"form": "pick:2", "prompt": "Which one?",
                                "context": _ctx})
check_true("the list stayed with numeric buttons", "1)  Continue" in _bare)

# The feature list's buttons: one per feature, taking its card to its topic,
# where the step and the actions are.
_feat_rows = [r for r in sessions.features_keyboard("myapp")
              if r[0]["callback_data"].startswith("topic:")]
for _row in _feat_rows[:1]:
    check("a feature's row is one button", len(_row), 1)
    check_true("the button names the feature",
               _row[0]["callback_data"].split(":", 2)[2] in _row[0]["text"])

# A question about a particular feature is shown with its card. There is nothing
# in the orchestrator to assemble it with — whether the session is alive is known
# to the bot — so the orchestrator only names the feature in the feature field,
# and ask_text builds the card.
_ask_card = asks.ask_text("myapp", {"form": "pick:2", "prompt": "Which one?",
                                    "feature": "no-such-feature",
                                    "options": ["a", "b"]})
check_true("a non-existent feature does not bring the question down",
           "no-such-feature" in _ask_card)
check_true("a question with a card has its own prompt",
           "Which one?" in _ask_card)

# Without the feature field, the previous look down to the last character:
# "myapp is asking".
_plain = asks.ask_text("myapp", {"form": "yn", "prompt": "Ship it? [y/n] "})
check_true("an ordinary question is untouched", "Ship it?" in _plain)
check_true("an ordinary question keeps its header",
           i18n.t("ask.title", repo="myapp", prompt="Ship it? [y/n] ") in _plain)

# The field gets through from the orchestrator: io.sh puts it there from
# ASK_FEATURE.
import subprocess as _sp, tempfile as _tf, json as _js, os as _os
_d = _tf.mkdtemp()
_sp.run(["bash", "-c",
         'source %s/sclaude/lib/core/io.sh; ASK_DIR=%s ASK_FEATURE=my-feat '
         'ask_publish "Which one? [1-2] " "pick:2" "A" "B" >/dev/null'
         % (_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), _d)],
        capture_output=True)
with open(_os.path.join(_d, "ask.json")) as _fh:
    _q = _js.load(_fh)
check("ASK_FEATURE reaches the channel", _q.get("feature"), "my-feat")
# Without the variable there is no field at all: an empty one would mean "a
# feature with no name".
_sp.run(["bash", "-c",
         'source %s/sclaude/lib/core/io.sh; ASK_DIR=%s '
         'ask_publish "Done? [y/n] " "yn" >/dev/null'
         % (_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), _d)],
        capture_output=True)
with open(_os.path.join(_d, "ask.json")) as _fh:
    _q2 = _js.load(_fh)
check("without ASK_FEATURE there is no field", "feature" in _q2, False)

# "Back" among the answers is recognised by the option's label rather than its
# number: its number differs every time — the action list shows only what
# applies.
check_true("Go back is an exit", asks.is_back_option("Go back"))
check_true("none, go back is too", asks.is_back_option("none, go back"))
check_true("the Russian 'Назад' with an arrow", asks.is_back_option("‹ Назад"))
check("a real action does not count as an exit",
      asks.is_back_option("Drop the feature"), False)
check("the 'Continue' item even less so", asks.is_back_option("Continue"), False)
check("an empty label is not an exit", asks.is_back_option(""), False)

# A button's caption is trimmed by bytes rather than characters: Telegram's
# ceiling is in bytes, and 59 Cyrillic characters are 110 bytes, twice as many.
# The non-ASCII data below is the point of the check.
check_true("non-ASCII text fits within the ceiling",
           len(asks.clip_bytes("Продолжить работу над фичей и посмотреть, "
                              "что там происходит", 60).encode("utf-8")) <= 60)
check("we do not touch a short one", asks.clip_bytes("short", 60), "short")
check_true("a trimmed one ends with an ellipsis",
           asks.clip_bytes("A" * 90, 60).endswith("…"))
# The cut must go by characters: slicing bytes would tear a multi-byte character
# in half.
asks.clip_bytes("я" * 90, 60).encode("utf-8")   # must not raise

# The features that ran out of buttons are named in the text. While the sclaude
# status table lay under the header they were at least visible in it; without it
# the ninth feature disappeared from the chat entirely — neither a button nor a
# line.
_saved_feats = repos.features_of_name
try:
    repos.features_of_name = lambda n: (
        [("feat-%d" % i, "2/4 development", "/wt/%d" % i) for i in range(1, 10)], "")
    _nine = repos.repo_text("myapp")
    check_true("the counter counts all nine", "9" in _nine)
    check_true("the ninth feature is named in the text", "feat-9" in _nine)
    check("there are still eight buttons",
          len([r for r in sessions.features_keyboard("myapp")
               if r[0]["callback_data"].startswith("topic:")]), 8)
    # Eight features fit whole — there must then be no extra line.
    repos.features_of_name = lambda n: (
        [("feat-%d" % i, "2/4 development", "/wt/%d" % i) for i in range(1, 9)], "")
    # Both halves of the bilingual string are checked: the bot picks by the
    # client's language, and the addendum must be absent in either.
    check_true("with eight features there is no addendum",
               "Not shown" not in repos.repo_text("myapp")
               and i18n.STRINGS["repo.rest"][0].split(":")[0].strip() not in repos.repo_text("myapp"))
finally:
    repos.features_of_name = _saved_feats

# The "answer with a number" hint is needed exactly when no buttons were
# available.
check_true("with buttons there is no hint about a number",
           i18n.t("ask.pick") not in asks.ask_text(
               "myapp", {"form": "pick:2", "prompt": "Which one?",
                          "options": ["A", "B"]}))
check_true("without buttons there is a hint about a number",
           i18n.t("ask.pick") in asks.ask_text(
               "myapp", {"form": "pick:12", "prompt": "Which one?"}))

# --- which processes are a running sclaude (SCLAUDE_PROC) ------------------
#
# sclaude starts through its `#!/usr/bin/env bash` line, so its command line
# reads "bash /…/sclaude …". The pattern was `^sclaude`, which matched no
# sclaude ever started that way, and a running step held nothing. Real
# processes rather than strings: what pgrep sees is the point.
_ka = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "keepawake")
_pat = subprocess.run(["bash", "-c", "eval \"$(sed -n '/^SCLAUDE_PROC=/p' %s)\"; "
                       "printf %%s \"$SCLAUDE_PROC\"" % shlex.quote(_ka)],
                      capture_output=True, text=True).stdout
_bin = tempfile.mkdtemp(prefix="keepawake-test-proc-")
_procs = {}
try:
    for _name in ("sclaude", "sclaude-watch"):
        with open(os.path.join(_bin, _name), "w") as _fh:
            _fh.write("#!/usr/bin/env bash\nsleep 30\n")
        os.chmod(os.path.join(_bin, _name), 0o755)
        _procs[_name] = subprocess.Popen([os.path.join(_bin, _name), "new", "--issue", "7"])
    # A command that only names sclaude in its arguments is not one.
    _procs["grep"] = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                                       "sclaude"])
    time.sleep(0.5)
    _found = set(int(p) for p in subprocess.run(["pgrep", "-f", _pat], capture_output=True,
                                                 text=True).stdout.split())
    check("a running sclaude, started by its shebang, is found",
          _procs["sclaude"].pid in _found, True)
    check("sclaude-watch is not sclaude", _procs["sclaude-watch"].pid in _found, False)
    check("a command naming sclaude in its arguments is not sclaude",
          _procs["grep"].pid in _found, False)
finally:
    for _p in _procs.values():
        _p.kill()
        _p.wait()
    shutil.rmtree(_bin, ignore_errors=True)


# --- which sclaude features the detector sees (sclaude_states) -------------
#
# A step holds the machine awake only if its feature's state.json is found.
# When the state moved two levels deeper the old `find -maxdepth 3` found
# none, and every check here still passed: none of them looked.
_ka = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "keepawake")
_fn = subprocess.run(["sed", "-n", "/^sclaude_states/,/^}/p", _ka],
                     capture_output=True, text=True).stdout
_home = tempfile.mkdtemp(prefix="keepawake-test-home-")
try:
    _want = os.path.join(_home, "myapp-12-x", ".sclaude", "local", "feature", "state.json")
    os.makedirs(os.path.dirname(_want))
    open(_want, "w").close()
    # Not a feature: the main repository has a .sclaude/ but no feature state.
    os.makedirs(os.path.join(_home, "myapp", ".sclaude", "local"))
    _out = subprocess.run(["bash", "-c", _fn + "\nsclaude_states"],
                          env=dict(os.environ, HOME=_home),
                          capture_output=True, text=True).stdout.split()
    check("sclaude_states finds a feature worktree's state", _out, [_want])
    # And one an older sclaude still runs, in the old place.
    _old = os.path.join(_home, "myapp-13-y", ".feature", "state.json")
    os.makedirs(os.path.dirname(_old))
    open(_old, "w").close()
    _out = subprocess.run(["bash", "-c", _fn + "\nsclaude_states"],
                          env=dict(os.environ, HOME=_home),
                          capture_output=True, text=True).stdout.split()
    check("sclaude_states finds the old place too", sorted(_out), sorted([_want, _old]))
    # The bot reads the old place too, for the same trees.
    check("telegramd reads the old place", sessions.state_path(os.path.dirname(os.path.dirname(_old))), _old)
    check("telegramd prefers the new place",
          sessions.state_path(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_want))))),
          _want)
finally:
    shutil.rmtree(_home, ignore_errors=True)

# The bot's profile texts fit Telegram's limits in both languages: over them
# setMyDescription is refused and the profile keeps its stale text.
from keepawake.i18n import STRINGS as _PROFILE
check("the description fits 512", all(len(x) <= 512 for x in _PROFILE["bot.description"]), True)
check("the short description fits 120", all(len(x) <= 120 for x in _PROFILE["bot.short"]), True)

# The loop's probe runs off the loop: the first look starts it and answers
# "not yet", a later one takes its answer.
phone_access.PROBE_ASYNC = True
phone_access.PROBE.clear()
phone_access.PUBLISHED.update(host="", ok=False, at=0)
_probed = threading.Event()
phone_access.name_published = lambda host: _probed.set() or True
check("the first look does not wait on the probe", phone_access.published("h.ts.net", look=True), False)
_probed.wait(5)
for _ in range(50):
    if phone_access.PROBE.get("h.ts.net") is not None:
        break
    time.sleep(0.05)
check("a later look takes its answer", phone_access.published("h.ts.net", look=True), True)
# While a probe runs the last answer stands — after a restart, the previous
# process's — and no second probe is started.
phone_access.PUBLISHED.update(host="", ok=False, at=0)
with state.locked() as st:
    st["published"] = {"host": "h3.ts.net", "ok": True}
_started = []
phone_access.name_published = lambda host: _started.append(host) or time.sleep(1) or True
check("a restart reads the last answer while probing",
      phone_access.published("h3.ts.net", look=True), True)
phone_access.PUBLISHED.update(host="h3.ts.net", ok=False, at=0)
check("and still while the probe runs", phone_access.published("h3.ts.net", look=True), True)
time.sleep(0.2)
check("one probe at a time", _started, ["h3.ts.net"])
time.sleep(1.2)
phone_access.PROBE.clear()
phone_access.name_published = lambda host: True
def _raises(host):
    raise RuntimeError("a truncated answer")
phone_access.name_published = _raises
phone_access.probe_published("h2.ts.net")
check("a probe that raises still answers", phone_access.PROBE.pop("h2.ts.net", "none"), False)
phone_access.name_published = lambda host: True
phone_access.PROBE_ASYNC = False
phone_access.PUBLISHED.update(host="", ok=False, at=0)
with state.locked() as st:
    st.pop("published", None)

# sclaude-notify --in finds the feature's topic in the bot's own record.
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "bin", "sclaude-notify")) as fh:
    _notify = fh.read()
check("sclaude-notify reads the bot's feature record",
      ("/.sclaude/local/feature/" + topics.FEATURE_RECORD in _notify, '.get("thread")' in _notify),
      (True, True))
check("and knows a lost topic by the bot's own words",
      [w for w in topics.TOPIC_GONE if 'b"%s"' % w not in _notify], [])
import urllib.parse

# And records what it sends to a topic where the bot deletes it from: run
# against a fake Telegram, the id it was given lands in the bot's record.
_tg_dir = tempfile.mkdtemp(prefix="keepawake-test-notify-")
_srv_code = (
    "import http.server, json, sys\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def do_POST(self):\n"
    "        sys.stderr.write(self.rfile.read(int(self.headers['Content-Length'])).decode() + '\\n')\n"
    "        body = json.dumps({'ok': True, 'result': {'message_id': 4321}}).encode()\n"
    "        self.send_response(200); self.end_headers(); self.wfile.write(body)\n"
    "    def log_message(self, *a): pass\n"
    "s = http.server.HTTPServer(('127.0.0.1', 0), H)\n"
    "print(s.server_address[1], flush=True)\n"
    "s.handle_request()\n")
_srv = subprocess.Popen([sys.executable, "-c", _srv_code], stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True)
try:
    _port = _srv.stdout.readline().strip()
    _home = os.path.join(_tg_dir, "home")
    os.makedirs(os.path.join(_home, ".config/keepawake"))
    with open(os.path.join(_home, ".config/keepawake/env"), "w") as fh:
        fh.write("KEEPAWAKE_BOT_TOKEN=t:k\nKEEPAWAKE_CHAT_ID=1\n")
    _wt = os.path.join(_tg_dir, "wt")
    os.makedirs(os.path.join(_wt, ".sclaude/local/feature"))
    with open(os.path.join(_wt, ".sclaude/local/feature", topics.FEATURE_RECORD), "w") as fh:
        json.dump({"thread": 77}, fh)
    _notify_src = _notify.replace("https://api.telegram.org/bot%s/sendMessage",
                                  "http://127.0.0.1:%s/bot%%s/sendMessage" % _port)
    _bin = os.path.join(_tg_dir, "bin")
    os.makedirs(_bin)
    with open(os.path.join(_bin, "sclaude-notify"), "w") as fh:
        fh.write(_notify_src)
    # Beside a copy of the checkout, as the link resolves to one: keepawake/
    # for the record, sclaude/ for macos.sh, which a Mac sources first.
    for _part in ("keepawake", "sclaude"):
        os.symlink(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), _part),
                   os.path.join(_tg_dir, _part))
    _env = dict(os.environ, HOME=_home, KEEPAWAKE_TOPICS=os.path.join(_tg_dir, "topics"))
    subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--in", _wt, "--as", "demo", "hello"],
                   env=_env, timeout=30)
    os.environ["KEEPAWAKE_TOPICS"], _saved_topics = _env["KEEPAWAKE_TOPICS"], os.environ["KEEPAWAKE_TOPICS"]
    try:
        _ledger = state.topic_ledger(77)
        check("sclaude-notify records its message where the bot reads",
              open(_ledger).read() if os.path.exists(_ledger) else None, "4321\n")
        # And keeps what it sent in the feature's journal of its topic:
        # the text, the message Telegram gave it, and nothing of how.
        _jpath = os.path.join(_wt, ".sclaude/local/feature", "telegram-log.jsonl")
        _jlines = open(_jpath).read().splitlines() if os.path.exists(_jpath) else []
        _jone = json.loads(_jlines[0]) if _jlines else {}
        check("sclaude-notify journals its message in the feature",
              (len(_jlines), _jone.get("method"), _jone.get("thread"), _jone.get("sent"),
               _jone.get("text"), _jone.get("ok")),
              (1, "sendMessage", 77, 4321, "<b>hello</b>", True))
        check("the journal keeps no token, chat or address",
              [w for w in ("t:k", "chat_id", "127.0.0.1", "api.telegram") if w in (_jlines or [""])[0]], [])
        # In the topic the text stands alone: the topic is the feature.
        _srv.wait(timeout=10)
        _sent = urllib.parse.parse_qs(_srv.stderr.read().strip().splitlines()[-1])
        check("sclaude-notify names no feature in its topic", _sent.get("text"), ["<b>hello</b>"])

        # A topic gone: the main chat gets the message itself — under the
        # feature's name when one is given — not Telegram's refusal.
        _gone_code = _srv_code.replace(
            "        body = json.dumps({'ok': True, 'result': {'message_id': 4321}}).encode()\n"
            "        self.send_response(200); self.end_headers(); self.wfile.write(body)\n",
            "        if getattr(H, 'n', 0) == 0:\n"
            "            H.n = 1\n"
            "            self.send_response(400); self.end_headers()\n"
            "            self.wfile.write(b'{\"ok\":false,\"description\":\"Bad Request: message thread not found\"}')\n"
            "            return\n"
            "        body = json.dumps({'ok': True, 'result': {'message_id': 4321}}).encode()\n"
            "        self.send_response(200); self.end_headers(); self.wfile.write(body)\n"
        ).replace("s.handle_request()\n", "s.handle_request()\ns.handle_request()\n")
        for _args, _want in ((["--as", "demo"], ["<b>demo: hello</b>"]), ([], ["<b>hello</b>"])):
            _gsrv = subprocess.Popen([sys.executable, "-c", _gone_code], stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True)
            try:
                _gport = _gsrv.stdout.readline().strip()
                with open(os.path.join(_bin, "sclaude-notify"), "w") as fh:
                    fh.write(_notify.replace("https://api.telegram.org/bot%s/sendMessage",
                                             "http://127.0.0.1:%s/bot%%s/sendMessage" % _gport))
                subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--in", _wt] + _args
                               + ["hello"], env=_env, timeout=30)
                _gsrv.wait(timeout=10)
                _last = urllib.parse.parse_qs(_gsrv.stderr.read().strip().splitlines()[-1])
                check("topic gone, main chat gets the message %s" % _args, _last.get("text"), _want)
            finally:
                _gsrv.kill()

        # --ids says what went (demo.py keeps it); --delete takes messages
        # back out of the chat, in one deleteMessages.
        _ids_code = _srv_code.replace(
            "sys.stderr.write(self.rfile",
            "sys.stderr.write(self.path + ' ' + self.rfile"
        ).replace("s.handle_request()\n", "s.handle_request()\ns.handle_request()\n")
        _isrv = subprocess.Popen([sys.executable, "-c", _ids_code], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        try:
            _iport = _isrv.stdout.readline().strip()
            with open(os.path.join(_bin, "sclaude-notify"), "w") as fh:
                fh.write(_notify.replace("https://api.telegram.org/bot%s/sendMessage",
                                         "http://127.0.0.1:%s/bot%%s/sendMessage" % _iport))
            _said = subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--ids", "--in", _wt,
                                    "hello"], env=_env, timeout=30, capture_output=True, text=True)
            _gone = subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--delete", "5",
                                    "--delete", "6"], env=_env, timeout=30, capture_output=True,
                                   text=True, stdin=subprocess.DEVNULL)
            _isrv.wait(timeout=10)
            _asked = _isrv.stderr.read().strip().splitlines()
            _path, _, _form = _asked[-1].partition(" ")
            check("sclaude-notify --ids prints what it sent", _said.stdout, "sent: 4321\n")
            check("sclaude-notify --delete deletes those messages, in the chat, at once",
                  (_gone.returncode, _path.endswith("/deleteMessages"),
                   urllib.parse.parse_qs(_form).get("chat_id"),
                   urllib.parse.parse_qs(_form).get("message_ids")),
                  (0, True, ["1"], ["[5, 6]"]))
        finally:
            _isrv.kill()

        # One gone already is not said; one Telegram will never delete is
        # said apart, as left, not to be tried again; another refusal of one
        # message keeps it and goes on; one about the chat (not found) stops
        # the calls; what stayed is said by its ids, with exit 1.
        _fail_code = (
            "import http.server, sys\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_POST(self):\n"
            "        form = self.rfile.read(int(self.headers['Content-Length'])).decode()\n"
            "        why = (b'message to delete not found' if 'message_id=6' in form\n"
            "               else b\"message can't be deleted\" if 'message_id=7' in form\n"
            "               else b'message is weird' if 'message_id=8' in form\n"
            "               else b'chat not found')\n"
            "        self.send_response(400); self.end_headers()\n"
            "        self.wfile.write(b'{\"ok\":false,\"description\":\"Bad Request: ' + why + b'\"}')\n"
            "    def log_message(self, *a): pass\n"
            "s = http.server.HTTPServer(('127.0.0.1', 0), H)\n"
            "print(s.server_address[1], flush=True)\n"
            "for _ in range(5): s.handle_request()\n")
        _fsrv = subprocess.Popen([sys.executable, "-c", _fail_code], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        try:
            _fport = _fsrv.stdout.readline().strip()
            with open(os.path.join(_bin, "sclaude-notify"), "w") as fh:
                fh.write(_notify.replace("https://api.telegram.org/bot%s/sendMessage",
                                         "http://127.0.0.1:%s/bot%%s/sendMessage" % _fport))
            _gone = subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--delete", "6",
                                    "--delete", "8", "--delete", "7", "--delete", "5"], env=_env, timeout=30,
                                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
            check("sclaude-notify --delete names what stayed, not what was gone already",
                  (_gone.returncode, _gone.stderr.splitlines()),
                  (1, ["sclaude-notify: left in the chat, Telegram will not delete them: 7",
                       "sclaude-notify: not deleted: 8 5"]))
        finally:
            _fsrv.kill()
        _nohome = subprocess.run(["bash", os.path.join(_bin, "sclaude-notify"), "--delete", "5"],
                                 env=dict(_env, HOME=os.path.join(_tg_dir, "nobody")), timeout=30,
                                 capture_output=True, stdin=subprocess.DEVNULL)
        check("sclaude-notify --delete with no bot set up deleted nothing, and says so",
              _nohome.returncode, 1)
    finally:
        os.environ["KEEPAWAKE_TOPICS"] = _saved_topics
finally:
    _srv.kill()
    shutil.rmtree(_tg_dir, ignore_errors=True)

# A feature started at the terminal that has asked nothing has no record of
# the bot's, and is still found by its state.
_root = tempfile.mkdtemp()
_repo = os.path.join(_root, "app")
os.makedirs(os.path.join(_repo, ".git", "worktrees", "app-quiet"))
_wt = os.path.join(_root, "app-quiet")
os.makedirs(os.path.join(_wt, ".sclaude", "local", "feature"))
with open(os.path.join(_wt, ".git"), "w") as fh:
    fh.write("gitdir: %s\n" % os.path.join(_repo, ".git", "worktrees", "app-quiet"))
open(os.path.join(_wt, ".sclaude", "local", "feature", "state.json"), "w").close()
check("a feature with no record of the bot's is not among the records",
      topics.feature_records(_repo), [])
check("but is found by its state", topics.feature_records(_repo, "state.json"), ["quiet"])
shutil.rmtree(_root)

# An answer is given only to the question its caller checked: the one read
# again here can already be the next.
_ch = tempfile.mkdtemp()
with open(os.path.join(_ch, "ask.json"), "w") as fh:
    json.dump({"prompt": "Remove all of it? ", "form": "yn", "id": "q-next",
               "pid": os.getpid()}, fh)
check("an answer meant for another question is refused",
      asks.answer_ask(_ch, "n", "q-ship"), False)
check("and none is written", os.path.exists(os.path.join(_ch, "answer.json")), False)
check("the checked one is answered", asks.answer_ask(_ch, "n", "q-next"), True)
shutil.rmtree(_ch)

# The card's cache line: the session's last request plus the TTL it wrote,
# read from its transcript as the status line reads it.
_projects = tempfile.mkdtemp()
_saved_projects = sessions.CLAUDE_PROJECTS
sessions.CLAUDE_PROJECTS = _projects
try:
    os.makedirs(os.path.join(_projects, "-home-u-app"))
    with open(os.path.join(_projects, "-home-u-app", "s1.jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "assistant", "timestamp": "2026-10-23T10:00:00.000Z",
                             "message": {"model": "claude-opus-5-5", "usage": {
                                 "input_tokens": 5, "cache_creation": {
                                     "ephemeral_1h_input_tokens": 100}}}}) + "\n")
    at = calendar.timegm((2026, 10, 23, 10, 0, 0, 0, 0, 0))
    check("an hour's cache ten minutes on has fifty left",
          sessions.cache_left("s1", now=at + 600), 3000)
    check("and none once the hour is out", sessions.cache_left("s1", now=at + 4000), 0)
    check("a session with no transcript says nothing", sessions.cache_left("nope"), None)
finally:
    sessions.CLAUDE_PROJECTS = _saved_projects
    shutil.rmtree(_projects)

# --------------------------------------- a topic's messages go with the topic
#
# In a private chat a deleted topic leaves its messages in the "All" view, so
# every message sent into a topic is recorded, and deleted before the topic.
import io
import urllib.request

_calls = []
_refuse = set()


class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(req, timeout=None):
    import urllib.parse as _parse
    method = req.full_url.rsplit("/", 1)[1]
    params = dict(_parse.parse_qsl(req.data.decode()))
    _calls.append((method, params))
    if method in _refuse:
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {},
                                     io.BytesIO(b'{"description": "message can\'t be deleted"}'))
    return _Reply(json.dumps({"ok": True, "result": {"message_id": 40 + len(_calls)}}).encode())


_saved_urlopen = urllib.request.urlopen
urllib.request.urlopen = _fake_urlopen
try:
    lbot = botapi.Bot("t:k", 1)
    lbot.send("in the topic", thread=7)
    lbot.send("in the main chat", thread=0)
    lbot.send("another in the topic", thread=7)
    topics.remember_in_topic(7, 5)  # the person's message, from the poll
    with open(state.topic_ledger(7)) as fh:
        check("a topic's messages are recorded, the main chat's are not",
              fh.read().split(), ["41", "43", "5"])
    _calls[:] = []
    check("the topic goes", lbot.delete_topic(7), True)
    check("its messages are deleted before it",
          [(m, p.get("message_ids")) for m, p in _calls],
          [("deleteMessages", "[5, 41, 43]"), ("deleteForumTopic", None)])
    check("and the record with them", os.path.exists(state.topic_ledger(7)), False)
    # A message recorded while the bot deletes is not lost with the record.
    topics.remember_in_topic(9, 1)
    _late = {"done": False}
    _orig_call = lbot.call

    def _call_and_append(method, **params):
        if method == "deleteMessages" and not _late["done"]:
            _late["done"] = True
            topics.remember_in_topic(9, 2)
        return _orig_call(method, **params)
    lbot.call = _call_and_append
    _calls[:] = []
    check("a topic written to meanwhile is not taken yet", lbot.delete_topic(9), False)
    check("and the late id is kept", open(state.topic_ledger(9)).read(), "2\n")
    check("the next turn deletes it", lbot.delete_topic(9), True)
    check("both were deleted",
          [p.get("message_ids") for m, p in _calls if m == "deleteMessages"], ["[1]", "[2]"])
    lbot.call = _orig_call
    # A batch Telegram refuses whole is tried id by id.
    topics.remember_in_topic(8, 9)
    _calls[:] = []
    _refuse.add("deleteMessages")
    lbot.delete_topic(8)
    check("a refused batch goes one by one",
          [m for m, _ in _calls], ["deleteMessages", "deleteMessage", "deleteForumTopic"])
finally:
    urllib.request.urlopen = _saved_urlopen
    _refuse.clear()

# ------------------------------------------------------------- the outcome


# --- the bot restarts on new code ---------------------------------------------
# A module it imports on first use would be looked for where the new layout no
# longer has it: a change under its folders is what ends the loop.
from keepawake import telegramd  # noqa: E402
_code = tempfile.mkdtemp()
try:
    _saved_dirs, _saved_files = telegramd.CODE_DIRS, telegramd.CODE_FILES
    telegramd.CODE_DIRS, telegramd.CODE_FILES = (_code,), ()
    with open(os.path.join(_code, "a.py"), "w") as fh:
        fh.write("x = 1\n")
    os.utime(os.path.join(_code, "a.py"), (1000, 1000))
    _before = telegramd.code_stamp()
    os.makedirs(os.path.join(_code, "sub"))
    with open(os.path.join(_code, "sub", "b.py"), "w") as fh:
        fh.write("y = 1\n")
    check_true("a module added in a subfolder changes the stamp", telegramd.code_stamp() != _before)
    with open(os.path.join(_code, "notes.md"), "w") as fh:
        fh.write("not code\n")
    os.utime(os.path.join(_code, "notes.md"), (10 ** 10, 10 ** 10))
    _after = telegramd.code_stamp()
    check_true("a file that is not code does not", _after < 10 ** 10)
finally:
    telegramd.CODE_DIRS, telegramd.CODE_FILES = _saved_dirs, _saved_files
    shutil.rmtree(_code, ignore_errors=True)
# The bot runs itself again only on code that imports, tried in a child: a
# copy of the checkout imports, and stops importing with one module broken.
_copy = tempfile.mkdtemp()
try:
    for _part in ("keepawake", os.path.join("sclaude", "lib")):
        shutil.copytree(os.path.join(telegramd.ROOT, _part), os.path.join(_copy, _part),
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(telegramd.ROOT, "statusline.py"), _copy)
    check_true("a checkout's code that imports is run", telegramd.new_code_runs(_copy))
    with open(os.path.join(_copy, "sclaude", "lib", "core", "config_menu.py"), "a") as fh:
        fh.write("\ndef broken(:\n")
    check("a module broken mid-edit is not", telegramd.new_code_runs(_copy), False)
finally:
    shutil.rmtree(_copy, ignore_errors=True)

# --- the services the bot drives: systemd's units, launchd's agents ----------
#
# keepawake/units.py says what a button runs on each system; the bench plays
# both wherever it runs (SCLAUDE_OS), with a launchctl and a systemctl that
# answer as the bench says.

from keepawake import units  # noqa: E402

_stubs = tempfile.mkdtemp()
_saved_env = {k: os.environ.get(k) for k in ("SCLAUDE_OS", "PATH", "HOME",
                                              "KEEPAWAKE_BOT_TOKEN", "KEEPAWAKE_CHAT_ID")}
try:
    for _name in ("launchctl", "systemctl"):
        with open(os.path.join(_stubs, _name), "w") as fh:
            fh.write('#!/usr/bin/env bash\n[[ -f "%s/rc" ]] && exit "$(cat "%s/rc")"\n'
                     '[[ -f "%s/out" ]] && cat "%s/out"\nexit 0\n' % ((_stubs,) * 4))
        os.chmod(os.path.join(_stubs, _name), 0o755)
    os.environ["PATH"] = _stubs + ":" + os.environ["PATH"]

    def _answer(out="", rc=None):
        with open(os.path.join(_stubs, "out"), "w") as fh:
            fh.write(out)
        if rc is None:
            if os.path.exists(os.path.join(_stubs, "rc")):
                os.remove(os.path.join(_stubs, "rc"))
        else:
            with open(os.path.join(_stubs, "rc"), "w") as fh:
                fh.write(str(rc))

    os.environ["SCLAUDE_OS"] = "linux"
    check("linux: a button runs systemctl",
          units.command("restart", "code-server.service"), "systemctl --user restart code-server.service")
    _answer("loaded\nactive\n")
    check_true("linux: an active unit is active", units.active("code-server.service"))
    _answer("loaded\ninactive\n")
    check("linux: an inactive one is not", units.status("code-server.service"), False)
    _answer("not-found\ninactive\n")
    check("linux: a unit not installed is no unit", units.status("code-server.service"), None)
    check("linux: the log is the journal's",
          units.log_command(state.BOT_UNIT), "journalctl --user -u keepawake-telegram.service")

    os.environ["SCLAUDE_OS"] = "macos"
    _tgt = "gui/%d/keepawake.code-server" % os.getuid()
    check("macos: start loads the agent if need be, then kickstarts it",
          (units.command("start", "code-server.service").endswith("&& launchctl kickstart " + _tgt),
           "launchctl bootstrap gui/%d " % os.getuid() in units.command("start", "code-server.service")),
          (True, True))
    check("macos: restart kicks it with -k",
          units.command("restart", "code-server.service").endswith("launchctl kickstart -k " + _tgt), True)
    check("macos: stop sends TERM", units.command("stop", "code-server.service"),
          "launchctl kill TERM " + _tgt)
    check("macos: the bot's unit is the bot's agent", units.label(state.BOT_UNIT), "keepawake.telegram")
    _answer("gui/501/keepawake.telegram = {\n\tactive count = 1\n\tstate = running\n}\n")
    check_true("macos: a running agent is active", units.active(state.BOT_UNIT))
    _answer("gui/501/keepawake.code-server = {\n\tstate = not running\n}\n")
    check("macos: a loaded one that does not run is not", units.active("code-server.service"), False)
    check_true("macos: a loaded socket is active", units.active("sclaude-gate.socket"))
    _answer(rc=113)
    check("macos: one launchd does not have is no agent", units.status(state.BOT_UNIT), None)
    check("macos: the log is the agent's file",
          units.log_command(state.BOT_UNIT), "tail -n 50 ~/Library/Logs/sclaude/telegram.log")
    # Phone access not turned on: tailscale's own lines, and what is needed
    # once there — a Tailscale operator on Linux, none with the Mac's app.
    _out = "Funnel is not enabled on your tailnet.\nTo enable, visit:\n  https://login.tailscale.com/f/funnel"
    check("macos: the failure keeps tailscale's link, and asks for no operator",
          (_out.splitlines()[-1].strip() in phone_access.fail_text(_out),
           "--operator" in phone_access.fail_text(_out)), (True, False))
    os.environ["SCLAUDE_OS"] = "linux"
    check_true("linux: the failure names the operator", "--operator" in phone_access.fail_text(_out))
    os.environ["SCLAUDE_OS"] = "macos"

    # The token from the file when the environment has none: launchd has no
    # EnvironmentFile=, and a plist is no place for a secret.
    os.environ["HOME"] = _stubs
    os.environ.pop("KEEPAWAKE_BOT_TOKEN", None)
    os.environ.pop("KEEPAWAKE_CHAT_ID", None)
    os.makedirs(os.path.join(_stubs, ".config", "keepawake"))
    _env = os.path.join(_stubs, ".config", "keepawake", "env")
    with open(_env, "w") as fh:
        fh.write("# a comment\nKEEPAWAKE_BOT_TOKEN='77:abc'\nKEEPAWAKE_CHAT_ID=42\n")
    os.chmod(_env, 0o600)
    check("the token is read from the file", telegramd.load_env(), ("77:abc", "42"))
    os.environ["KEEPAWAKE_BOT_TOKEN"] = "88:env"
    check("the environment's comes first", telegramd.load_env(), ("88:env", "42"))
    os.chmod(_env, 0o644)
    try:
        telegramd.load_env()
        check("a file others can read is refused", "ran", "refused")
    except SystemExit:
        pass

    # code-server for the laptop's browser: Linux's forward on 127.0.0.1:8080,
    # a Mac's code-server at its own address (no forward there).
    os.makedirs(os.path.join(_stubs, ".config", "code-server"))
    _code_cfg = os.path.join(_stubs, ".config", "code-server", "config.yaml")
    with open(_code_cfg, "w") as fh:
        fh.write("bind-addr: 100.64.0.5:8080\npassword: x\n")
    os.environ["SCLAUDE_OS"] = "linux"
    check("linux: the laptop opens code-server through the forward",
          services.code_local(), "http://127.0.0.1:8080")
    os.environ["SCLAUDE_OS"] = "macos"
    check("macos: the laptop opens code-server at its own address",
          services.code_local(), "http://100.64.0.5:8080")
    with open(_code_cfg, "w") as fh:
        fh.write("bind-addr: 0.0.0.0:8081\n")
    check("macos: every address is opened on loopback", services.code_local(), "http://127.0.0.1:8081")
    # localhost stays: code-server bound to it listens on ::1 alone on a Mac,
    # as the proxy's code_local keeps it too.
    with open(_code_cfg, "w") as fh:
        fh.write("bind-addr: localhost:8082\n")
    check("macos: localhost is kept", services.code_local(), "http://localhost:8082")
finally:
    for _k, _v in _saved_env.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
    shutil.rmtree(_stubs, ignore_errors=True)

_sleeper = subprocess.Popen(["sleep", "30"])
try:
    time.sleep(1.2)
    check_true("uptime_of counts a process's seconds", 1 <= shell.uptime_of(_sleeper.pid) <= 5)
finally:
    _sleeper.kill()
    _sleeper.wait()

if failures:
    print("FAILED: %d" % len(failures))
    for name, want, got in failures:
        print("  %s\n    expected: %r\n    got:      %r" % (name, want, got))
    sys.exit(1)

print("keepawake: all checks passed")
