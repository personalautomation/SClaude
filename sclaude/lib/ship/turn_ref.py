#!/usr/bin/env python3
"""A line of features waiting for one thing, shared by every developer's
machine: production, or the preview database. Kept as one git ref in the
product's own repository, refs/sclaude/turns/<name>, so it needs no service and
no key beyond the right to push that each of them has.

    turn_ref.py see  <repo> <name>
                     releases counted so far, whether the last ended green,
                     whether one of this clone is in the line:
                     "<n>\\t<green|>\\t<here|>"
    turn_ref.py here <repo> <name> <dir>
                     fails when the turn kept in <dir> may be somebody
                     else's by now
    turn_ref.py keep <repo> <name> <who> <alone|shared> <pid> <dir>
                     stand in the line for process <pid>, and hold the turn,
                     until <dir>/end appears or the process is gone

The ref points at a commit with no parent and no files, whose message is the
line as JSON. A change is a push that names the commit it replaces
(--force-with-lease), so of two at once one is refused and reads again. Such a
ref is no branch: it starts no workflow and no deployment, and a clone does not
fetch it.

Served in the order of coming. `alone` holds when it is first; `shared` when
nobody before it is `alone`: suites run side by side, and do not keep getting
in ahead of a feature that waits to apply migrations.

`keep` writes <dir>/status, one line:
    wait\\t<who is in front>
    held\\t<n>\\t<the entry's id>
    off\\t<why>      the repository cannot be reached or written
    lost\\t          taken off the line: this machine was away too long

It is the only one that pushes for its feature, so a push cut short is its own
to sort out. Its entry carries a count it raises every BEAT seconds. One that
stood still for STALE seconds, by the watching machine's own clock, belongs to
a machine that is off or asleep, and is taken out of the line; so is, within a
few looks, one of this clone whose process and keeper are both gone. <dir>/end holds how the turn ended:
`green` or nothing: then, and when the process is gone without a word, `same`
(nothing was done with it) unless <dir>/used says that it was put to use. A holder that ends in any other way than `same` counts as a release, and as
not green unless it said so: whoever read production before it has to read again.
"""
import hashlib
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid

BEAT = float(os.environ.get("SCLAUDE_TURN_BEAT", 60))
POLL = float(os.environ.get("SCLAUDE_TURN_POLL", 20))
STALE = float(os.environ.get("SCLAUDE_TURN_STALE", 600))
TRIES = 3
NAME = {"GIT_AUTHOR_NAME": "sclaude", "GIT_AUTHOR_EMAIL": "sclaude@localhost",
        "GIT_COMMITTER_NAME": "sclaude", "GIT_COMMITTER_EMAIL": "sclaude@localhost"}


class Unreachable(Exception):
    """The repository did not answer, or refused the write."""


def machine(repo):
    """This machine, user and clone, as a hash: only ever compared with itself.
    An entry from here whose process is gone is taken out soon, so two that
    are not the same must never look it. An image copied to many machines may
    give them all one name and one machine-id, or a clone that is in it one id:
    all of these count."""
    if os.environ.get("SCLAUDE_TURN_HOST"):
        return os.environ["SCLAUDE_TURN_HOST"]
    mine = ""
    try:
        folder = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=30).stdout.strip()
        path = os.path.join(folder, "sclaude-machine")
        if folder and not os.path.exists(path):
            new = "%s.%d" % (path, os.getpid())
            with open(new, "w") as fh:
                fh.write(uuid.uuid4().hex)
            try:
                os.link(new, path)   # whole, or somebody else's
                os.unlink(new)
            except FileExistsError:
                os.unlink(new)
            except OSError:
                os.replace(new, path)   # no hard links here
        with open(path) as fh:
            mine = fh.read().strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    # Not known: like nobody, and ten minutes of silence decide.
    known = [str(os.getuid()), socket.gethostname(), mine or uuid.uuid4().hex]
    try:
        with open("/etc/machine-id") as fh:
            known.append(fh.read().strip())
    except OSError:
        pass
    return hashlib.sha256(" ".join(known).encode()).hexdigest()[:12]


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


class Line:
    def __init__(self, repo, name):
        self.repo, self.ref = repo, "refs/sclaude/turns/" + name
        self.seen, self.dead, self.looked, self.host = {}, {}, None, machine(repo)

    def git(self, *args):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", **NAME)
        try:
            return subprocess.run(["git", "-C", self.repo, "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                                  env=env)
        except (OSError, subprocess.TimeoutExpired) as err:
            raise Unreachable(str(err).splitlines()[0][:200]) from err

    def tip(self):
        out = self.git("ls-remote", "origin", self.ref)
        if out.returncode:
            raise Unreachable(last(out.stderr))
        return out.stdout.split("\t")[0].strip()

    def read(self):
        """(the commit, the line it holds)."""
        for _ in range(TRIES):
            sha = self.tip()
            if not sha:
                return "", {"n": 0, "green": False, "line": []}
            if self.git("cat-file", "-e", sha).returncode:
                # Replaced between the two calls: read again.
                if self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", "origin", sha).returncode:
                    continue
            body = self.git("log", "-1", "--format=%B", sha).stdout
            try:
                state = json.loads(body)
                return sha, {"n": int(state["n"]), "green": bool(state["green"]), "line": list(state["line"])}
            except (ValueError, KeyError, TypeError) as err:
                raise Unreachable("%s holds something else than a line" % self.ref) from err
        raise Unreachable("%s could not be read" % self.ref)

    def change(self, how):
        """The line after `how(state)`, which alters it in place and says
        whether it did. Tried again while others change it meanwhile."""
        for attempt in range(20):
            old, state = self.read()
            if not how(state):
                return state
            tree = self.git("mktree").stdout.strip()
            new = self.git("commit-tree", tree, "-m", json.dumps(state)).stdout.strip()
            if not new:
                raise Unreachable("no commit could be written here")
            out = self.git("push", "-q", "--no-verify", "--force-with-lease=%s:%s" % (self.ref, old),
                           "origin", "%s:%s" % (new, self.ref))
            if out.returncode == 0:
                return state
            # Refused: it went through all the same, or somebody was first, or
            # it is not allowed.
            now = self.tip()
            if now == new:
                return state
            if now == old:
                raise Unreachable(last(out.stderr))
            time.sleep(random.uniform(0, min(0.2 * 2 ** attempt, 3)))
        raise Unreachable("%s is changed by others all the time" % self.ref)

    def clear_dead(self, state, me):
        """Takes out whoever is gone. True when there was one."""
        # Only time spent looking counts. While the repository is out of reach
        # a holder cannot show that it is alive either.
        now, gone = time.monotonic(), []
        passed = 0 if self.looked is None else min(now - self.looked, 2 * POLL)
        self.looked = now
        for entry in state["line"]:
            key = entry["id"]
            if key == me:
                continue
            beat, still = self.seen.get(key, (None, 0))
            still = still + passed if beat == entry["beat"] else 0
            self.seen[key] = (entry["beat"], still)
            # One of this clone whose process is gone is its keeper's to take
            # out, which knows how it ended; killed too, it is still there a few
            # looks later, more than one outage long.
            if entry["host"] == self.host and not alive(entry["pid"]):
                self.dead[key] = self.dead.get(key, -passed) + passed
            if still >= STALE or self.dead.get(key, 0) >= POLL * 2.5:
                gone.append(key)
        for key in gone:
            leave(state, key, "")
        return bool(gone)


def last(text):
    lines = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("hint:")]
    return (lines[-1] if lines else "git said nothing")[:200]


def place(state, me):
    return next((i for i, e in enumerate(state["line"]) if e["id"] == me), None)


def holds(state, me):
    at = place(state, me)
    if at is None:
        return False
    return at == 0 if state["line"][at]["alone"] else not any(e["alone"] for e in state["line"][:at])


def leave(state, me, end):
    """Takes an entry out; a holder's way of ending is kept for the next."""
    at = place(state, me)
    if at is None:
        return False
    if state["line"][at]["alone"] and state["line"][at]["held"] and end != "same":
        state["n"] += 1
        state["green"] = end == "green"
    del state["line"][at]
    return True


def keep(repo, name, who, mode, pid, folder):
    pid, me, line = int(pid), uuid.uuid4().hex[:12], Line(repo, name)
    left = []
    # Ctrl-C and a closed terminal reach this process too, and it has an entry
    # to take out first: it sees its feature's process gone.
    for name_ in (signal.SIGINT, signal.SIGHUP):
        signal.signal(name_, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda *_: left.append(1))

    def tell(*words):
        try:
            with open(os.path.join(folder, "status.new"), "w") as fh:
                fh.write("\t".join(words) + "\n")
            os.replace(os.path.join(folder, "status.new"), os.path.join(folder, "status"))
        except OSError:
            pass

    def shows(when):
        """The last time the others were shown a sign of life (`here`)."""
        try:
            path = os.path.join(folder, "shown")
            with open(path, "w"):
                pass
            os.utime(path, (when, when))
        except OSError:
            pass

    def ended():
        gone = "changed" if os.path.exists(os.path.join(folder, "used")) else "same"
        try:
            with open(os.path.join(folder, "end")) as fh:
                return fh.read().strip() or gone
        except OSError:
            return gone if left or not alive(pid) else None

    entry = {"who": who, "since": time.strftime("%H:%M %Z"), "host": line.host, "pid": pid,
             "alone": mode == "alone", "held": False, "beat": 0}

    def step(state):
        """Joins, or shows that it is still here."""
        nonlocal me
        changed = line.clear_dead(state, me)
        at = place(state, me)
        if at is None:
            if held:
                return changed
            # Back under a new name: one taken out while asleep is known to the
            # others as silent, and would be taken out again. Not before the
            # push under this name is known to have landed: a late one would
            # stand in front of its own feature.
            if me == landed:
                me = uuid.uuid4().hex[:12]
            state["line"].append(dict(entry, id=me))
            at = len(state["line"]) - 1
            changed = True
        mine = state["line"][at]
        # Said in the line before it is acted on: a turn that came to a machine
        # asleep was never used, and is no release.
        comes = holds(state, me) and not mine["held"]
        if comes:
            mine["held"] = True
        if comes or time.monotonic() - beaten >= BEAT:
            mine["beat"] += 1
            changed = True
        return changed

    held, lost, failed, landed = False, False, 0, ""
    beaten = looked = float("-inf")
    while ended() is None:
        now, wall = time.monotonic(), time.time()
        if lost or now - looked < (POLL if failed or not held else BEAT):
            time.sleep(min(0.2, POLL))
            continue
        try:
            state = line.change(step)
            if now - beaten >= BEAT:
                beaten = now
            looked, failed, landed = time.monotonic(), 0, me
            if now == beaten and place(state, me) is not None:
                shows(wall)
        except Unreachable as err:
            failed, looked = failed + 1, time.monotonic()
            # Once in the line it stays there and tries again.
            if not landed:
                if failed >= TRIES:
                    tell("off", str(err))
                    # The push may have gone through with its answer lost.
                    try:
                        line.change(lambda state: leave(state, me, "same"))
                    except Unreachable:
                        pass
                    return
                looked -= POLL * 0.9
            continue
        if place(state, me) is None:
            lost = True
            tell("lost", "")
        elif not held and holds(state, me):
            held = True
            tell("held", str(state["n"]), me)
        elif not held:
            tell("wait", ", ".join(e["who"] for e in state["line"][:place(state, me)]))

    how = ended()
    # A push that failed above may have gone through: the entry is looked for.
    for attempt in range(8):
        try:
            line.change(lambda state: leave(state, me, how))
            break
        except Unreachable:
            time.sleep(min(2 ** attempt, 30) * min(POLL / 20, 1))


def main(argv):
    if len(argv) == 3 and argv[0] == "see":
        try:
            line = Line(argv[1], argv[2])
            state = line.read()[1]
        except Unreachable as err:
            sys.exit(str(err))
        print("%d\t%s\t%s" % (state["n"], "green" if state["green"] else "",
                              "here" if any(e["host"] == line.host for e in state["line"]) else ""))
    elif len(argv) == 4 and argv[0] == "here":
        # Asked first: the clock of a virtual machine may have stood still while
        # its host slept. With no answer, the last sign of life decides: nobody
        # is taken out before STALE seconds of silence, and a laptop just awake,
        # with no network yet, may well be out.
        try:
            with open(os.path.join(argv[3], "status")) as fh:
                mine = fh.read().rstrip("\n").split("\t")[2]
            try:
                there = place(Line(argv[1], argv[2]).read()[1], mine) is not None
            except Unreachable:
                there = 0 <= time.time() - os.path.getmtime(os.path.join(argv[3], "shown")) < STALE * 0.8
        except (OSError, IndexError):
            there = False
        if not there:
            sys.exit(1)
    elif len(argv) == 7 and argv[0] == "keep":
        try:
            keep(*argv[1:])
        finally:
            # Its feature waits for the folder to go; or is gone itself.
            if os.path.exists(os.path.join(argv[6], "end")) or not alive(int(argv[5])):
                shutil.rmtree(argv[6], ignore_errors=True)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
