#!/usr/bin/env python3
#
# One release to production at a time, and the preview database to one feature
# while it applies migrations, across every developer's machine
# (sclaude/lib/ship/turns.sh and turn_ref.py). Run on real git: one shared
# repository, and a clone for each machine.
#
# Guarded here:
#
#   * of several that come at once one holds the turn, the rest wait in the
#     order of coming and go on by themselves;
#   * the turn is taken after the yes, never while the question stands, and a
#     release made since production was read — during the wait or before the
#     yes — stops the ship before its first command;
#   * the yes stands only when that release went green and nothing new rides
#     along; otherwise it is asked again;
#   * a holder that is killed, on this machine or another, does not keep it, one
#     that is alive keeps it, and one that lost it can tell;
#   * suites on the preview database run side by side, one with migrations waits
#     for those before it and is not overtaken;
#   * with the repository out of reach production asks, a preview goes on;
#   * the line starts no branch, and no hook of the product runs for it.
#
# Run it with: python3 tests/turns.py
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib")


def read(rel):
    with open(os.path.join(LIB, rel)) as fh:
        return fh.read()


def function(name, text):
    return re.search(r"^%s\(\) \{\n.*?^\}\n" % name, text, re.S | re.M).group(0)


DEPLOY = read("ship/deploy.sh")
tmp = tempfile.mkdtemp()
# A beat well inside the time after which a silent one is taken out.
ENV = dict(os.environ, SCLAUDE_TURN_BEAT="1", SCLAUDE_TURN_POLL="0.3", SCLAUDE_TURN_STALE="6", TMPDIR=tmp,
           GIT_CONFIG_GLOBAL="/dev/null", LIB=LIB)


def git(where, *args):
    return subprocess.run(["git", "-C", where, *args], capture_output=True, text=True, env=ENV)


def world(name):
    """A shared repository with machines a and b, each refusing its own pushes by hook."""
    base = os.path.join(tmp, name)
    os.makedirs(base)
    git(base, "init", "-q", "--bare", "-b", "main", "origin")
    blob = ("-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit-tree", "-m", "main")
    origin = os.path.join(base, "origin")
    git(origin, "update-ref", "refs/heads/main", git(origin, *blob, git(origin, "hash-object", "-w", "-t", "tree",
                                                                        "/dev/null").stdout.strip()).stdout.strip())
    for m in "ab":
        git(base, "clone", "-q", os.path.join(base, "origin"), m)
        hook = os.path.join(base, m, ".git", "hooks", "pre-push")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\necho ran >> %s/hook-ran\nexit 1\n" % base)
        os.chmod(hook, 0o755)
    return base


HEAD = """set -uo pipefail
BOLD= DIM= OFF= BLUE= GREEN= RED= YELLOW=
source %s/ship/turns.sh
warn() { echo "WARN $*"; }; info() { echo "INFO $*"; }; warn_here() { :; }; say_here() { :; }; secrets_export() { :; }
is_yes() { [[ "$1" == y ]]; }; is_no() { [[ "$1" == n ]]; }; deploy_log_add() { :; }; developer_name() { echo "$M"; }
ask() { echo "ASKED${PROD_TURN:+ HOLDING}"; printf -v "$2" "${SAY:-y}"; }
environment_snapshot() { echo "snapshot, held=${PROD_TURN:+1}" >&2; echo kept; }
ready() { local slug="$1" promote_cmd="${2:-}" snapshot=""; prod_block_ready; }
until_file() { while [[ ! -e "$W/$1" ]]; do sleep 0.1; done; }
ship() { slug="$1" promote_cmd="" snapshot=""
  SCLAUDE_BLOCK_READY=prod_block_ready run_block Production "" "${2:-}" "touch $W/shipped-$1"; echo "rc=$? held=${PROD_TURN:+1}"; }
""" % LIB + function("run_block", read("ship/vercel.sh")) + function("prod_block_ready", DEPLOY)


def start(base, machine, body):
    env = dict(ENV, W=base, M=machine, REPO=os.path.join(base, machine), SCLAUDE_TURN_HOST="host-" + machine)
    return subprocess.Popen(["bash", "-c", HEAD + body], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, stdin=subprocess.DEVNULL, env=env, start_new_session=True)


def end(proc):
    return proc.communicate(timeout=40)[0]


def run(base, machine, body):
    return end(start(base, machine, body))


def touch(base, name):
    open(os.path.join(base, name), "w").close()


def there(base, name):
    return os.path.exists(os.path.join(base, name))


def until(what, why):
    stop = time.monotonic() + 30
    while not what():
        assert time.monotonic() < stop, why
        time.sleep(0.05)


def line(base, name="production"):
    out = git(os.path.join(base, "origin"), "log", "-1", "--format=%B", "refs/sclaude/turns/" + name)
    return json.loads(out.stdout) if out.returncode == 0 else {"line": []}


# Every scenario has a world of its own, so they run side by side.
def alone(base):
    out = run(base, "a", 'prod_turn_see; ship a "Ship?"; prod_turn_end green')
    check_true("alone-ships", "rc=0 held=1" in out and there(base, "shipped-a"))
    check("question-holds-no-turn", "ASKED HOLDING" in out, False)
    check("green-is-kept", (line(base)["n"], line(base)["green"], line(base)["line"]), (1, True, []))
    out = run(base, "b", 'SAY=n; prod_turn_see; echo "seen=$PROD_SEEN$PROD_SEEN_GREEN"; ship b "Ship?"')
    check_true("the-other-machine-sees-it", "seen=1green" in out)
    check_true("a-no-takes-no-turn", "rc=1 held=\n" in out and line(base)["n"] == 1)
    # Given up with nothing done, it changes nothing for the next.
    run(base, "b", "prod_turn_take b; prod_turn_end")
    check("same-counts-nothing", (line(base)["n"], line(base)["green"]), (1, True))
    out = run(base, "a", "prod_turn_see; ready a promote; prod_turn_end")
    check_true("environment-kept-under-the-turn", "snapshot, held=1" in out)
    check("changed-is-not-green", (line(base)["n"], line(base)["green"]), (2, False))
    refs = git(os.path.join(base, "origin"), "for-each-ref", "--format=%(refname)").stdout.split()
    check("no-branch-made", refs, ["refs/heads/main", "refs/sclaude/turns/production"])
    check("no-hook-of-the-product", there(base, "hook-ran"), False)
    check("names-nobody-in-git", git(os.path.join(base, "origin"), "log", "-1", "--format=%ae%ce",
                                     "refs/sclaude/turns/production").stdout.strip(), "sclaude@localhostsclaude@localhost")


def overnight(base):
    """A release came and went while the question stood: nobody is in front."""
    out = run(base, "b", """prod_turn_see; ( prod_turn_see; PROD_TURN=""; prod_turn_take a; prod_turn_end green )
ship b "Ship?" """)
    check_true("a-yes-on-stale-facts-runs-nothing", "rc=4 held=\n" in out and not there(base, "shipped-b"))


def waits(base, how, green):
    first = start(base, "a", "prod_turn_see; ship a; touch $W/first; until_file go; " + how)
    until(lambda: there(base, "first"), "first")
    second = start(base, "b", "prod_turn_see; ship b; touch $W/told; until_file again; prod_turn_see; "
                              'echo "green=$PROD_SEEN_GREEN"; ship b; prod_turn_end green')
    until(lambda: len(line(base)["line"]) == 2, "second in the line")
    # Longer than a silent holder gets: this one is alive, and keeps it.
    time.sleep(8 if how == "prod_turn_end green" else 1)
    check(how + ": waits", second.poll() is None and not there(base, "shipped-b") and not there(base, "told"), True)
    touch(base, "go")
    # Reaped first: a dead child nobody waited for still looks alive.
    first.wait(timeout=30)
    until(lambda: there(base, "told"), "told")
    touch(base, "again")
    out = end(second)
    check_true(how + ": names the one in front", "a (a) in front" in out and "goes on by itself" in out)
    check_true(how + ": nothing ran before reading again", "rc=4 held=\n" in out)
    check_true(how + ": then ships", "green=%s\n" % green in out and "rc=0 held=1" in out and there(base, "shipped-b"))
    check(how + ": nobody left", line(base)["line"], [])


def cut_off(base):
    """Ctrl-C on a suite by hand, or at a rollback's question: no release."""
    run(base, "a", "prod_turn_see; ship a; prod_turn_end green")
    run(base, "a", "prod_turn_take a")
    until(lambda: not line(base)["line"], "left")
    check("cut-off-before-use-counts-nothing", (line(base)["n"], line(base)["green"]), (1, True))
    run(base, "a", "prod_turn_take a; prod_turn_used")
    until(lambda: not line(base)["line"], "left again")
    check("cut-off-in-use-is-not-green", (line(base)["n"], line(base)["green"]), (2, False))


def preview_lost(base):
    """Taken out while its preview was deployed: in the line again for the suite."""
    first = start(base, "a", """preview_turn_take /x/a; one="$PREVIEW_TURN"
git -C "$REPO" push -q --no-verify origin :refs/sclaude/turns/preview-database
touch $W/gone; until_file b-in; touch $W/back
preview_turn_take /x/a shared; [[ -e "$W/b-out" ]] && echo after-b; [[ -n "$PREVIEW_TURN" && "$PREVIEW_TURN" != "$one" ]] && echo anew; echo "last=$(grep -c held "$PREVIEW_TURN/status")"
preview_turn_end""")
    until(lambda: there(base, "gone"), "gone")
    run(base, "b", "preview_turn_take /x/b; touch $W/b-in; until_file back; sleep 2; touch $W/b-out; preview_turn_end")
    out = end(first)
    check_true("a-lost-preview-turn-waits-again", "anew" in out and "last=1" in out and "after-b" in out)


def slept_in_the_queue(base):
    """The database lost while the suite waited for the machine: both again."""
    body = function("regression_run", read("ship/regression.sh"))
    out = run(base, "a", body + """DEV_REGISTRY=$W; regression_parts() { echo e2e; }; project_migrations_dir() { echo m; }; ensure_dev() { :; }
lock_take() { echo "queue turn=${PREVIEW_TURN:+1}"; [[ -e $W/slept ]] && return; touch $W/slept
  git -C "$REPO" push -q --no-verify origin :refs/sclaude/turns/preview-database; }
lock_release() { echo leaves; }; regression_run_body() { turn_lost "$PREVIEW_TURN" preview-database && echo lost; echo suite; }
regression_run /x/a a preview; echo "left=$PREVIEW_TURN" """)
    check("the-suite-runs-with-the-turn", [x for x in out.split("\n") if x and "WARN" not in x],
          ["queue turn=1", "leaves", "queue turn=1", "suite", "leaves", "left="])


def other_machine_gone(base):
    """Killed whole, keeper and all, on a machine that cannot be asked."""
    first = start(base, "a", "prod_turn_see; ship a; touch $W/first; sleep 60")
    until(lambda: there(base, "first"), "first")
    os.killpg(first.pid, 9)
    first.communicate()
    check("the-entry-stays-behind", len(line(base)["line"]), 1)
    began = time.monotonic()
    out = run(base, "b", "prod_turn_see; ship b")
    check_true("taken-after-it-stood-still", "rc=4" in out and time.monotonic() - began >= 5)
    check("a-vanished-release-is-not-green", (line(base)["n"], line(base)["green"]), (1, False))


def same_machine_gone(base):
    first = start(base, "a", "prod_turn_see; ship a; touch $W/first; sleep 60")
    until(lambda: there(base, "first"), "first")
    os.killpg(first.pid, 9)
    first.communicate()
    began = time.monotonic()
    out = run(base, "a", "prod_turn_see; ship b")
    check_true("one-of-this-machine-at-once", "rc=4" in out and time.monotonic() - began < 5)


def lost(base):
    out = run(base, "a", """prod_turn_see; ship a; prod_turn_lost && echo early
git -C "$REPO" push -q --no-verify origin :refs/sclaude/turns/production
prod_turn_lost && echo LOST; prod_turn_end green""")
    check_true("a-turn-taken-away-is-known", "LOST" in out and "early" not in out)


def asleep(base):
    """A laptop that slept in the middle of its block runs no more of it."""
    first = start(base, "a", """prod_turn_see; slug=a promote_cmd="" snapshot=""
SCLAUDE_BLOCK_READY=prod_block_ready run_block P "" "" "touch $W/one; until_file woken" "touch $W/two"; echo "rc=$?"
prod_turn_lost && echo LOST""")
    until(lambda: there(base, "one"), "one")
    os.killpg(first.pid, 19)
    # The keeper sleeps with its laptop, wherever its process group is.
    out = run(base, "b", "prod_turn_see; ship b; prod_turn_see; ship b; prod_turn_end green")
    check_true("the-next-one-ships-meanwhile", there(base, "shipped-b"))
    touch(base, "woken")
    os.killpg(first.pid, 18)
    out = end(first)
    check_true("a-woken-block-stops", "rc=4" in out and "LOST" in out and not there(base, "two"))


def promote_cut(base):
    """Lost during the promote: its record still goes to main, no other git
    command runs, and a record refused is no failed ship."""
    body = """prod_turn_see; slug=a promote_cmd="" snapshot=""
SCLAUDE_BLOCK_RECORD=$'git --version\\n%s' SCLAUDE_BLOCK_READY=prod_block_ready run_block P "" "" \\
  'git -C "$REPO" push -q --no-verify origin :refs/sclaude/turns/production' "git --version" "%s" "git version; touch $W/deployed"
echo "rc=$?" """
    out = run(base, "a", body % ("true", "true"))
    check_true("the-record-goes-on-the-deploy-does-not", "git version" in out and "rc=4" in out and not there(base, "deployed"))
    out = run(base, "a", body.replace('"git version; touch $W/deployed"', '"git --version"') % ("true", "true"))
    check_true("a-deploy-that-reads-like-the-record", "rc=4" in out and "git version" not in out)
    out = run(base, "a", body % ("false", "false"))
    check_true("a-record-refused-after-the-loss", "rc=4" in out and not there(base, "deployed"))


def woken_without_network(base):
    """It cannot ask, and had been silent long enough to have been taken out."""
    first = start(base, "a", """prod_turn_see; ship a; touch $W/first; until_file woken
prod_turn_lost && echo LOST""")
    until(lambda: there(base, "first"), "first")
    keeper = subprocess.run(["pgrep", "-f", "turn_ref.py keep " + base], capture_output=True, text=True).stdout.split()
    for pid in keeper:
        os.kill(int(pid), 19)
    time.sleep(6)
    os.rename(os.path.join(base, "origin"), os.path.join(base, "away"))
    touch(base, "woken")
    out = end(first)
    for pid in keeper:
        os.kill(int(pid), 9)
    check_true("no-answer-after-a-long-silence-is-a-loss", "LOST" in out)


def sleeping_waiter(base):
    """First in the line but asleep: it held nothing, and counts as nothing."""
    first = start(base, "a", "prod_turn_take h; touch $W/first; until_file go; prod_turn_end green")
    until(lambda: there(base, "first"), "first")
    second = start(base, "b", "prod_turn_take s; touch $W/second")
    until(lambda: len(line(base)["line"]) == 2, "second in the line")
    for pid in subprocess.run(["pgrep", "-f", "turn_ref.py keep " + os.path.join(base, "b")], capture_output=True,
                              text=True).stdout.split():
        os.kill(int(pid), 9)
    os.killpg(second.pid, 9)
    second.communicate()
    touch(base, "go")
    end(first)
    run(base, "a", "prod_turn_take w; prod_turn_end")
    check("a-sleeping-waiter-is-no-release", (line(base)["n"], line(base)["green"], there(base, "second")), (1, True, False))


def outage(base):
    """Out of reach for longer than a silent holder gets: the living one stays."""
    first = start(base, "a", "prod_turn_see; ship a; touch $W/first; until_file go; prod_turn_lost && echo LOST; prod_turn_end green")
    until(lambda: there(base, "first"), "first")
    second = start(base, "b", "prod_turn_take b; touch $W/second; prod_turn_end")
    until(lambda: len(line(base)["line"]) == 2, "second in the line")
    os.rename(os.path.join(base, "origin"), os.path.join(base, "away"))
    time.sleep(8)
    os.rename(os.path.join(base, "away"), os.path.join(base, "origin"))
    time.sleep(2)
    check("an-outage-throws-nobody-out", there(base, "second"), False)
    touch(base, "go")
    check("and-nothing-was-lost", "LOST" in end(first), False)
    end(second)
    check("then-the-second", there(base, "second"), True)


def main_moved(base):
    """Merged by somebody while the question stood."""
    out = run(base, "b", "prod_turn_see; ship b; prod_turn_end")
    check_true("main-as-it-was-ships", "rc=0" in out)
    os.remove(os.path.join(base, "shipped-b"))
    out = run(base, "b", "prod_turn_see; PROD_SEEN_MAIN=older; ship b; echo line=$PROD_TURN")
    check_true("main-moved-reads-again", "rc=4 held=\n" in out and not there(base, "shipped-b"))


def crowd(base):
    """Six at once from two machines: one at a time, and each gets its turn."""
    body = """prod_turn_take %d; echo "in %d" >> $W/log; sleep 0.3; echo "out %d" >> $W/log; prod_turn_end green"""
    procs = [start(base, "ab"[i % 2], body % (i, i, i)) for i in range(6)]
    for p in procs:
        end(p)
    with open(os.path.join(base, "log")) as fh:
        log = fh.read().split("\n")[:-1]
    check("crowd-all-came", sorted(log), sorted(["in %d" % i for i in range(6)] + ["out %d" % i for i in range(6)]))
    check("crowd-one-at-a-time", all(log[i][3:] == log[i + 1][4:] for i in range(0, 12, 2)), True)
    check("crowd-counted", line(base)["n"], 6)


def unreachable(base):
    shutil.rmtree(os.path.join(base, "origin"))
    out = run(base, "a", "prod_turn_see; ship a")
    check_true("out-of-reach-asks", "ASKED" in out and "rc=0 held=\n" in out and "could not be taken" in out)
    out = run(base, "a", "SAY=n; prod_turn_see; ship b; echo \"$SHIP_STOPPED/$SHIP_STOPPED_BY\"")
    check_true("out-of-reach-a-no-runs-nothing", "rc=3" in out and "Not shipped without production's turn/person" in out and not there(base, "shipped-b"))
    out = run(base, "a", "preview_turn_take /x/a; echo went on")
    check_true("out-of-reach-a-preview-goes-on", "went on" in out and "ASKED" not in out)


def preview(base):
    """A suite, then migrations, then a suite: the last does not overtake."""
    def take(machine, name, mode):
        return start(base, machine, "preview_turn_take /x/%s %s; touch $W/in-%s; until_file go-%s; preview_turn_end"
                     % (name, mode, name, name))
    def size(n):
        until(lambda: len(line(base, "preview-database")["line"]) == n, "%d in the line" % n)
    one = take("a", "one", "shared")
    until(lambda: there(base, "in-one"), "one")
    two = take("b", "two", "shared")
    until(lambda: there(base, "in-two"), "suites side by side")
    alone_ = take("a", "alone", "")
    size(3)
    late = take("b", "late", "shared")
    size(4)
    time.sleep(1)
    check("migrations-wait-for-the-suites", there(base, "in-alone"), False)
    touch(base, "go-one")
    touch(base, "go-two")
    until(lambda: there(base, "in-alone"), "alone")
    time.sleep(1)
    check("a-suite-waits-for-the-migrations", there(base, "in-late"), False)
    touch(base, "go-alone")
    until(lambda: there(base, "in-late"), "late")
    touch(base, "go-late")
    for p in (one, two, alone_, late):
        end(p)
    check("preview-nobody-left", line(base, "preview-database")["line"], [])
    out = run(base, "a", 'preview_turn_take /x/a; one="$PREVIEW_TURN"; preview_turn_take /x/a shared; '
                         '[[ -n "$one" && "$one" == "$PREVIEW_TURN" ]] && echo same; preview_turn_end; echo "left=$PREVIEW_TURN"')
    check("the-suite-keeps-the-turn", out.split(), ["same", "left="])


from concurrent.futures import ThreadPoolExecutor  # noqa: E402

jobs = [(alone,), (overnight,), (waits, "prod_turn_end green", "green"), (waits, "prod_turn_end", ""),
        (waits, "kill -9 $$", ""), (other_machine_gone,), (same_machine_gone,), (lost,), (cut_off,), (preview_lost,), (slept_in_the_queue,), (asleep,), (promote_cut,), (woken_without_network,), (sleeping_waiter,), (outage,), (main_moved,), (crowd,),
        (unreachable,), (preview,)]
with ThreadPoolExecutor(7) as pool:
    done = [pool.submit(job[0], world("w%d" % i), *job[1:]) for i, job in enumerate(jobs)]
for job, got in zip(jobs, done):
    check("finished: " + " ".join(map(str, (job[0].__name__, *job[1:]))), repr(got.exception()), "None")

# --- after a release that came first: remind_prod's own lines -------------------
lines = re.search(r"  # A yes was given in the pass before this one.*?\n(?=\n  # The question and the ship it leads to)",
                  DEPLOY, re.S).group(0)
A, C = "feature\t7\t-\tfeat/a\t-", "feature\t9\t-\tfeat/c\t-"


def again(green="green", riders="", rc=0, base="Ship?", ask=None, agreed="Ship?", had="", before=True, seen=2, was=1, main="m", waited=""):
    script = """warn() { :; }; info() { :; }; git() { echo m; }; REPO=.; PROD_SEEN_MAIN="${11}" waited="${12}"
pass() { local PROD_SEEN_GREEN="$1" riders="$2" riders_rc="$3" prod_base="$4" prod_ask="$5" prod_same=0 ship_mode=ask
local yes_base="$6" yes_riders="$7" yes_how=phone yes="$8" PROD_SEEN="$9" yes_seen="${10}"
%s
echo "[$prod_ask] $ship_agreed"; }
pass "$@"
""" % lines
    return subprocess.run(["bash", "-uc", script, "x", green, riders, str(rc), base, base if ask is None else ask, agreed, had,
                           "1" if before else "", str(seen), str(was), main, waited],
                          capture_output=True, text=True).stdout.strip()


check("green-goes-on", again(), "[] phone")
check("the-rider-agreed-to-has-shipped", again(had=A), "[] phone")
check("auto-goes-on-after-a-wider-yes", again(base="", agreed="", had=A), "[] phone")
check("a-rider-agreed-to-still-rides", again(riders=C, had=A + "\n" + C), "[] phone")
check("a-new-rider-asks", again(riders=C, had=A), "[Ship?]")
check("not-green-asks", again(green=""), "[Ship?]")
check("auto-not-green-asks", again(green="", base="", agreed=""), "[Ship to production?]")
check("no-release-but-main-moved-goes-on", again(green="", seen=1), "[] phone")
check("never-a-release-goes-on", again(green="", seen=0, was=""), "[] phone")
check("main-not-fetched-asks", again(main="newer"), "[Ship?]")
check("no-answer-from-the-line-asks", again(seen=""), "[Ship?]")
check("riders-not-looked-at-asks", again(rc=2), "[Ship?]")
check("another-question-asks", again(base="Ship anyway?"), "[Ship anyway?]")
check("no-yes-before-changes-nothing", again(before=False), "[Ship?]")

# --- every way out of a ship gives the turn up --------------------------------
after = DEPLOY[DEPLOY.index("# A release was made since this pass read production"):]
for name, upto in (("stale", 'if [[ -n "$prod_stale" ]]; then\n    prod_turn_end\n'),
                   ("intruded", 'if [[ "$prod_rc" -eq 1 ]]; then\n        prod_turn_end\n'),
                   ("not-rolled-back", 'if [[ "$rb_rc" -ne 0 ]]; then\n        prod_turn_end\n'),
                   ("rolled-back", 'rollback_confirm "$wt" "$slug"\n      prod_turn_end\n')):
    check_true("gives-up-" + name, upto in after)
check("green-said-twice-only", after.count("prod_turn_end green"), 2)
failed = function("ship_failed", DEPLOY)
check_true("failed-ship-gives-up-before-its-session",
           failed.index('regression_run "$wt" "$slug" prod') < failed.index("prod_turn_end") < failed.index("regression_fix "))
check_true("looks-before-it-reads", DEPLOY.index("prod_turn_see") < DEPLOY.index('rollback_remember_previous "$wt"'))

top = function("remind_prod", DEPLOY)
# An argument of the next pass, and gone with it: kept, it would ship a later fix unasked.
check("a-yes-is-carried-once", DEPLOY.count('remind_prod "$wt" "$slug" "$ship_how" "$prod_base" "$riders" "$PROD_SEEN"'), 1)

# The main tree holds something: another release of this machine is waited for,
# and main looked at while the turn is held; leftovers stop the ship after that.
gate = top[top.index("    prod_turn_see\n"):top.index('    rollback_remember_previous "$wt"\n')]


def uneven(here, left, yes=""):
    body = """here="$1" left="$2" yes="$3" yes_seen=1 wt=w slug=s issue= pr= merged= preview_live= SELF=sclaude REPO=. waited="" PROD_TURN="" n=4
main_unpushed() { [[ "$left" -gt 0 ]] && echo commit; }; worktree_dirt() { :; }
prod_turn_see() { PROD_SEEN_HERE="$here" PROD_SEEN=$((++n)); }
prod_turn_take() { PROD_TURN=t left=$((left - 1)); echo waits; }; prod_turn_end() { PROD_TURN=""; }
prod_main_unready() { echo "looks held=$PROD_TURN"; [[ "$left" -gt 0 ]]; }
cycle_edge() { :; }; info() { :; }; run_status() { echo "stops held=$PROD_TURN"; }
pass() {
%s
echo "on waited=$waited held=$PROD_TURN seen=$PROD_SEEN from=$yes_seen"; }
pass""" % gate
    return subprocess.run(["bash", "-uc", body, "x", here, str(left), yes], capture_output=True, text=True, timeout=20).stdout.split("\n")[:-1]


check("a-level-main-goes-on", uneven("here", 0), ["looks held=", "on waited= held= seen=5 from=1"])
check("another-promote-is-waited-for", uneven("here", 1), ["waits", "looks held=t", "on waited=1 held= seen=6 from=5"])
check("a-yes-keeps-what-it-was-given-on", uneven("here", 1, "1")[-1], "on waited=1 held= seen=6 from=1")
check("leftovers-stop-after-one-wait", uneven("here", 9), ["waits", "looks held=t", "stops held="])
check("leftovers-with-nobody-about-wait-for-nobody", uneven("", 9), ["looks held=", "stops held="])
# ship: auto, nobody asked yet: what it waited for went red, so it asks.
check("waited-for-a-red-one-asks", again(green="", before=False, waited="1", ask=""), "[Ship to production?]")
check("waited-for-a-green-one-ships", again(before=False, waited="1", ask=""), "[]")

# A machine is told by its clone: copies of one image may share everything else.
base = world("machines")
env = {k: v for k, v in ENV.items() if k != "SCLAUDE_TURN_HOST"}
said = [subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import turn_ref\n"
                        "print(turn_ref.machine(sys.argv[2]))", os.path.join(LIB, "ship"), os.path.join(base, m)],
                       capture_output=True, text=True, env=env).stdout for m in "aab"]
check_true("a-clone-knows-itself-and-no-other", said[0] and said[0] == said[1] != said[2])

# Back in the line after being taken out, its push lands late: the same name is
# tried again, or the feature would wait behind itself.
out = subprocess.run([sys.executable, "-c", """import os, sys, tempfile
sys.path.insert(0, sys.argv[1])
import turn_ref
ids, folder = [], tempfile.mkdtemp()
class Late(turn_ref.Line):
    def change(self, how):
        state = {"n": 0, "green": False, "line": [dict(id="x", who="x", host="x", pid=1, alone=True, held=True, beat=0)]}
        how(state)
        if len(ids) < 3:
            ids.append(state["line"][-1]["id"])
            if len(ids) == 2:
                raise turn_ref.Unreachable("late")
            if len(ids) == 3:
                open(os.path.join(folder, "end"), "w").close()
        return state
turn_ref.Line = Late
turn_ref.keep(sys.argv[2], "production", "me", "alone", str(os.getpid()), folder)
print(ids[0] != ids[1], ids[1] == ids[2])""", os.path.join(LIB, "ship"), os.path.join(base, "a")],
                     capture_output=True, text=True, env=env, timeout=30)
check("a-late-push-keeps-its-name", out.stdout.strip() or out.stderr[-300:], "True True")

# --- the preview's -------------------------------------------------------------
apply = function("preview_apply_migrations", read("ship/vercel.sh"))
check_true("taken-before-the-migrations", apply.index('preview_turn_take "$wt"') < apply.index('eval "$cmd"'))
restart = function("regression_restart", read("ship/regression_gate.sh"))
check_true("given-up-before-a-restart", restart.index("preview_turn_end") < restart.index("exec "))

left = [n for n in os.listdir(tmp) if n.startswith("sclaude-turn.")]
# The four whose keeper was killed leave their folders, and nobody else does.
check("no-folders-left", len(left) <= 4, True)
shutil.rmtree(tmp, ignore_errors=True)
finish()
