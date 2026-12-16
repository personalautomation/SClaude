#!/usr/bin/env python3
#
# A bench for instruments_sync and instruments_propose: how the orchestrator
# keeps itself up to date and how a change to it is proposed.
#
# Everybody installs instruments from one repository, so this is the only way a
# fix reaches a team; and MAINTAINERS decides who may commit the orchestrator
# to main. The failures are all quiet ones:
#
#   no update             every machine runs whatever it cloned months ago.
#   a merge into dirt     somebody's hand edit is mixed with upstream's.
#   a conflict left open  the orchestrator is left half-merged and cannot load.
#   a stranger on main    their friction fix lands on everybody's main.
#   a new branch unpushed dev/<name> never leaves the machine, because a count
#                         against a missing origin/<branch> read as "nothing".
#
# A bare repository plays origin; the clone plays $INSTRUMENTS. $0 is a stub
# that records the re-execution instead of performing it.
#
# Run it with: python3 tests/sync.py
import os
import subprocess
import sys
import tempfile

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude", "lib")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


ENV = {k: v for k, v in os.environ.items()
       if not k.startswith("GIT_") and not k.startswith("SCLAUDE_")}
ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                          text=True, env=ENV).stdout.strip()


def commit(repo, name, text):
    with open(os.path.join(repo, name), "w") as fh:
        fh.write(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit " + name)


class World:
    def __init__(self, tmp, email="me@x.test", maintainers=None, update="auto"):
        self.origin = os.path.join(tmp, "origin.git")
        self.up = os.path.join(tmp, "upstream")   # somebody else's clone
        self.me = os.path.join(tmp, "instruments")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin],
                       env=ENV, check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.up], env=ENV,
                       capture_output=True)
        git(self.up, "config", "user.email", "up@x.test")
        git(self.up, "config", "user.name", "Up")
        if maintainers is not None:
            with open(os.path.join(self.up, "MAINTAINERS"), "w") as fh:
                fh.write("".join(m + "\n" for m in maintainers))
        commit(self.up, "a.txt", "one\n")
        git(self.up, "push", "-q", "origin", "main")
        subprocess.run(["git", "clone", "-q", self.origin, self.me], env=ENV,
                       capture_output=True)
        git(self.me, "config", "user.email", email)
        git(self.me, "config", "user.name", "Me")
        # The cases below are about how an update is taken; the machine's say
        # in whether it is (sclaude.update) has its own, further down.
        git(self.me, "config", "sclaude.update", update)
        self.reexec = os.path.join(tmp, "reexec")
        with open(self.reexec, "w") as fh:
            fh.write('#!/usr/bin/env bash\necho "REEXEC $SCLAUDE_SYNCED $*"\n')
        os.chmod(self.reexec, 0o755)

    def upstream_commit(self, name="b.txt", text="two\n"):
        commit(self.up, name, text)
        git(self.up, "push", "-q", "origin", "main")

    def run(self, fn="instruments_sync", env=None):
        script = """
info() { echo "INFO $*"; }
warn() { echo "WARN $*"; }
INSTRUMENTS=%s
SELF=sclaude
source %s/core/developer.sh
source %s/improve/instruments.sh
# Other sclaude processes on the real machine must not decide this bench.
[[ -n "${OTHERS:-}" ]] && instruments_others() { echo 4242; } || instruments_others() { return 1; }
%s one two
echo "RETURNED"
""" % (self.me, LIB, LIB, fn)
        full = dict(ENV)
        if env:
            full.update(env)
        done = subprocess.run(["bash", "-c", script, self.reexec],
                              capture_output=True, text=True, env=full)
        return done.stdout

    def branch(self):
        return git(self.me, "rev-parse", "--abbrev-ref", "HEAD")


with tempfile.TemporaryDirectory() as tmp:
    print("maintainer on main (no MAINTAINERS file)")
    os.makedirs(os.path.join(tmp, "1"))
    w = World(os.path.join(tmp, "1"))
    out = w.run()
    check("nothing-to-do-returns", "RETURNED" in out and "REEXEC" not in out, True)
    w.upstream_commit()
    out = w.run()
    check("behind-fast-forwards", os.path.isfile(os.path.join(w.me, "b.txt")), True)
    check("behind-reexecutes-with-args", "REEXEC 1 one two" in out, True)
    check("reexec-guard", "REEXEC" in w.run(env={"SCLAUDE_SYNCED": "1"}), False)
    w.upstream_commit("c.txt")
    out = w.run(env={"SCLAUDE_NO_SYNC": "1"})
    check("no-sync-switch", os.path.isfile(os.path.join(w.me, "c.txt")), False)

    print("dirty tree")
    with open(os.path.join(w.me, "a.txt"), "w") as fh:
        fh.write("hand edit\n")
    out = w.run()
    check("dirty-not-updated", os.path.isfile(os.path.join(w.me, "c.txt")), False)
    check("dirty-said", "uncommitted changes" in out, True)
    offered = [l.split("To take it: ", 1)[1] for l in out.splitlines() if "To take it: " in l]
    check("dirty-offers-the-command", (offered, "Stash your changes" in out), (["sclaude update"], True))
    check("dirty-edit-kept", open(os.path.join(w.me, "a.txt")).read(), "hand edit\n")

    print("offline")
    git(w.me, "checkout", "--", "a.txt")
    git(w.me, "remote", "set-url", "origin", os.path.join(tmp, "nowhere.git"))
    out = w.run()
    check("offline-silent", ("RETURNED" in out, "WARN" in out), (True, False))

    print("non-maintainer")
    os.makedirs(os.path.join(tmp, "2"))
    w = World(os.path.join(tmp, "2"), email="Alice.B@x.test",
              maintainers=["boss@x.test"])
    out = w.run()
    # Nobody is moved off main any more: the review sessions do not commit to
    # sclaude. A branch of one's own is made deliberately, to propose a change.
    check("non-maintainer-stays-on-main", w.branch(), "main")
    check("nothing-to-reexecute", "REEXEC" in out, False)
    git(w.me, "switch", "-q", "-c", "dev/alice-b")

    # Upstream moves; the developer's branch has a commit of its own.
    commit(w.me, "mine.txt", "mine\n")
    w.upstream_commit()
    out = w.run()
    check("main-merged-into-own-branch",
          (os.path.isfile(os.path.join(w.me, "b.txt")),
           os.path.isfile(os.path.join(w.me, "mine.txt")), w.branch()),
          (True, True, "dev/alice-b"))

    print("a second proposal's branch")
    git(w.me, "switch", "-q", "-c", "dev/alice-b-20261012-1400")
    w.upstream_commit("second.txt")
    out = w.run()
    check("timestamped-branch-merged", os.path.isfile(os.path.join(w.me, "second.txt")), True)
    git(w.me, "switch", "-q", "dev/alice-b")
    git(w.me, "branch", "-q", "-D", "dev/alice-b-20261012-1400")

    print("conflict")
    commit(w.me, "a.txt", "mine\n")
    w.upstream_commit("a.txt", "theirs\n")
    out = w.run()
    check("conflict-aborted", (git(w.me, "status", "--porcelain"),
                               open(os.path.join(w.me, "a.txt")).read()),
          ("", "mine\n"))
    check("conflict-said", "conflicts" in out, True)


    print("somebody else is running from it")
    w.upstream_commit("d.txt")
    out = w.run(env={"OTHERS": "1"})
    check("others-not-updated", (os.path.isfile(os.path.join(w.me, "d.txt")),
                                 "another sclaude" in out), (False, True))

    print("a branch that is not sclaude's")
    git(w.me, "merge", "--abort")
    git(w.me, "checkout", "-q", "-B", "wip/idea", "HEAD")
    commit(w.me, "idea.txt", "idea\n")
    out = w.run()
    check("wip-not-merged", (os.path.isfile(os.path.join(w.me, "d.txt")),
                             "not" in out and "sclaude's to merge into" in out), (False, True))
    # The way to main is a bare command on a line of its own, pasted whole.
    lines = out.splitlines()
    after = [lines[i + 1].replace("INFO", "").strip() for i, l in enumerate(lines[:-1]) if "Or, to leave" in l]
    check("switch-to-main-alone-on-its-line",
          [a.startswith("git -C ") and ")" not in a for a in after], [True])

    print("a contribution taken in as a squashed pull request")
    # gh answers whether origin is a fork: a stand-in on PATH says it.
    stubs = os.path.join(tmp, "stubs")
    os.makedirs(stubs)
    with open(os.path.join(stubs, "gh"), "w") as fh:
        fh.write('#!/usr/bin/env bash\necho "${FORK:-false}"\n')
    os.chmod(os.path.join(stubs, "gh"), 0o755)
    on_path = {"PATH": stubs + os.pathsep + ENV.get("PATH", "")}

    def squash_world(name):
        os.makedirs(os.path.join(tmp, name))
        sw = World(os.path.join(tmp, name))
        commit(sw.me, "port.txt", "port\n")          # my commits, two of them
        commit(sw.me, "port2.txt", "more\n")
        sw.upstream_commit("port.txt", "port\n")     # main takes them in, squashed
        sw.upstream_commit("port2.txt", "more\n")
        sw.upstream_commit("after.txt", "later\n")   # and moves on
        return sw

    sw = squash_world("3")
    out = sw.run(env=on_path)
    check("taken-in-main-follows", (git(sw.me, "rev-parse", "HEAD") == git(sw.me, "rev-parse", "origin/main"),
                                   "in sclaude's main already" in out, "REEXEC" in out), (True, True, True))

    sw = squash_world("4")
    out = sw.run(env=dict(on_path, FORK="true"))
    check("taken-in-on-a-fork-not-moved", (os.path.isfile(os.path.join(sw.me, "after.txt")),
                                          "consider taking it" in out, "RETURNED" in out), (False, True, True))

    # The branch made from main after the commits: main holds them too.
    sw = squash_world("5")
    git(sw.me, "switch", "-q", "-c", "dev/me-feature")
    out = sw.run(env=on_path)
    check("taken-in-branch-switches-to-main", (sw.branch(), os.path.isfile(os.path.join(sw.me, "after.txt")),
                                              git(sw.me, "rev-parse", "--verify", "-q", "dev/me-feature") != ""),
          ("main", True, True))

    sw = squash_world("6")
    commit(sw.me, "real.txt", "not in main\n")      # work main does not have
    out = sw.run(env=on_path)
    check("own-work-on-main-kept-and-offered", (os.path.isfile(os.path.join(sw.me, "real.txt")),
                                               "diverged" in out, "switch -c dev/me && git" in out,
                                               "RETURNED" in out), (True, True, True, True))
    # dev/<name> taken already (an earlier proposal): the offer names a free one.
    git(sw.me, "branch", "dev/me", "origin/main~3")
    out = sw.run(env=on_path)
    check("offer-names-a-free-branch", ("switch -c dev/me-" in out, "switch -c dev/me &&" in out), (True, False))
    # A branch with no commits of its own, only behind — kept on an older
    # sclaude on purpose — is left where it is, with the note.
    sw2 = squash_world("9")
    git(sw2.me, "switch", "-q", "-c", "pinned", "origin/main")
    sw2.upstream_commit("later.txt", "later\n")
    out2 = sw2.run(env=on_path)
    check("pinned-branch-left-alone", (sw2.branch(), "consider taking it" in out2), ("pinned", True))

    # The command line is only the command: pasted whole, it runs as printed.
    offered = [l.split("To take it: ", 1)[1] for l in out.splitlines() if "To take it: " in l]
    check("offer-line-is-only-the-command", [c for c in offered if "—" in c or "(" in c], [])


    # main tracks the person's fork: started from another branch, main is not moved.
    sw = squash_world("7")
    git(sw.me, "remote", "add", "mine", sw.origin)
    git(sw.me, "fetch", "-q", "mine")
    git(sw.me, "branch", "-q", "--set-upstream-to", "mine/main", "main")
    before = git(sw.me, "rev-parse", "main")
    git(sw.me, "switch", "-q", "-c", "try")
    out = sw.run(env=on_path)
    check("main-on-a-fork-not-reset", (git(sw.me, "rev-parse", "main") == before, sw.branch()), (True, "try"))
    # The same with a main that has nothing of its own: not fast-forwarded either.
    sw = squash_world("10")
    git(sw.me, "remote", "add", "mine", sw.origin)
    git(sw.me, "fetch", "-q", "mine")
    git(sw.me, "switch", "-q", "-c", "try")
    git(sw.me, "branch", "-q", "-f", "main", "mine/main~3")
    git(sw.me, "branch", "-q", "--set-upstream-to", "mine/main", "main")
    before = git(sw.me, "rev-parse", "main")
    out = sw.run(env=on_path)
    check("clean-main-on-a-fork-not-moved", (git(sw.me, "rev-parse", "main") == before, sw.branch()), (True, "try"))

    print("a merge that fails without a conflict")
    git(w.me, "switch", "-q", "dev/alice-b")
    git(w.me, "reset", "-q", "--hard", "HEAD")
    w.upstream_commit("untracked.txt", "theirs\n")
    with open(os.path.join(w.me, "untracked.txt"), "w") as fh:
        fh.write("mine, untracked\n")
    out = w.run()
    check("non-conflict-failure-said-as-such",
          ("could not merge" in out, "conflicts" in out), (True, False))
    check("untracked-file-kept", open(os.path.join(w.me, "untracked.txt")).read(),
          "mine, untracked\n")


# --- the machine's say: sclaude.update ---------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    def fresh(name, update):
        os.makedirs(os.path.join(tmp, name))
        w = World(os.path.join(tmp, name), update=update)
        if not update:
            git(w.me, "config", "--unset", "sclaude.update")
        w.upstream_commit("news.txt", "news\n")
        return w

    print("update off")
    w = fresh("off", "off")
    out = w.run()
    check("off-not-fetched", os.path.exists(os.path.join(w.me, ".git", "FETCH_HEAD")), False)
    check("off-not-taken", os.path.isfile(os.path.join(w.me, "news.txt")), False)

    print("update notify")
    w = fresh("notify", "notify")
    out = w.run()
    check("notify-not-taken", (os.path.isfile(os.path.join(w.me, "news.txt")), "REEXEC" in out), (False, False))
    check("notify-lists-the-commits", ("1 new commit(s)" in out, "edit news.txt" in out), (True, True))
    check("notify-names-the-command", "sclaude update" in out, True)
    out = w.run()
    check("notify-twice-is-a-line", ("edit news.txt" in out, "not taken yet" in out), (False, True))
    out = w.run("units_refresh() { echo UNITS; }\ncmd_update")
    check("update-command-takes-it",
          (os.path.isfile(os.path.join(w.me, "news.txt")), "UNITS" in out, "REEXEC" in out), (True, True, False))
    out = w.run("units_refresh() { :; }\ncmd_update")
    check("update-command-up-to-date", "up to date" in out, True)

    print("update unset")
    w = fresh("unset-pipe", "")
    out = w.run("update_can_ask() { return 1; }\ninstruments_sync")
    check("unset-no-terminal-is-notify",
          (os.path.isfile(os.path.join(w.me, "news.txt")), "sclaude update" in out,
           git(w.me, "config", "sclaude.update")), (False, True, ""))
    w = fresh("unset-tty", "")
    out = w.run('update_can_ask() { return 0; }\nsetting_pick() { printf -v "$1" auto; }\ninstruments_sync')
    check("unset-asked-and-saved", git(w.me, "config", "sclaude.update"), "auto")
    check("unset-answer-applies",
          (os.path.isfile(os.path.join(w.me, "news.txt")), "REEXEC 1 one two" in out), (True, True))
    w = fresh("unset-unanswered", "")
    out = w.run('update_can_ask() { return 0; }\nsetting_pick() { return 1; }\ninstruments_sync')
    check("unset-unanswered-is-notify",
          (os.path.isfile(os.path.join(w.me, "news.txt")), git(w.me, "config", "sclaude.update")), (False, ""))
    w = fresh("bad", "sometimes")
    out = w.run("update_can_ask() { return 1; }\ninstruments_sync")
    check("unknown-word-is-unset", os.path.isfile(os.path.join(w.me, "news.txt")), False)

# --- a non-maintainer's pull request (instruments_propose) -------------------
#
# gh is a stub: it says who the repository is, whether this person may push,
# makes the "fork" as a second bare repository, and records the pull requests
# it is asked to open.
GH_STUB = r"""
gh() {
  case "$1 $2" in
    "repo view") echo boss/sclaude ;;
    "api repos/boss/sclaude") echo "$CAN_PUSH" ;;
    "api user") echo alice ;;
    "repo fork") git init -q --bare "$FORK" && git remote add fork "$FORK"; echo fork >> "$GH_LOG" ;;
    "pr list") [[ -s "$PR_OPEN" ]] && cat "$PR_OPEN" || true ;;
    "pr create") echo "create $*" >> "$GH_LOG"; echo https://pr/1 | tee "$PR_OPEN" ;;
  esac
}
"""

with tempfile.TemporaryDirectory() as tmp:
    for can_push in ("false", "true"):
        print("propose, can push: %s" % can_push)
        base = os.path.join(tmp, can_push)
        os.makedirs(base)
        w = World(base, email="Alice.B@x.test", maintainers=["boss@x.test"])
        git(w.me, "switch", "-q", "-c", "dev/alice-b")
        commit(w.me, "fix.txt", "fix\n")
        log, opened = os.path.join(base, "gh.log"), os.path.join(base, "pr")
        env = {"CAN_PUSH": can_push, "FORK": os.path.join(base, "fork.git"),
               "GH_LOG": log, "PR_OPEN": opened}
        out = w.run(GH_STUB + "instruments_propose dev/alice-b 1", env=env)
        calls = open(log).read() if os.path.exists(log) else ""
        target = os.path.join(base, "fork.git") if can_push == "false" else w.origin
        check("propose-%s-pushed" % can_push,
              git(target, "rev-parse", "--verify", "-q", "refs/heads/dev/alice-b") != "", True)
        check("propose-%s-forked" % can_push, "fork" in calls.split("\n"), can_push == "false")
        check("propose-%s-origin-kept" % can_push, git(w.me, "remote", "get-url", "origin"), w.origin)
        check("propose-%s-pr-opened" % can_push, sum(l.startswith("create ") for l in calls.splitlines()), 1)
        check("propose-%s-pr-head" % can_push,
              ("--head alice:dev/alice-b" if can_push == "false" else "--head dev/alice-b") in calls, True)
        check("propose-%s-said" % can_push, "opened a pull request: https://pr/1" in out, True)
        # The next push updates the same pull request rather than opening another.
        commit(w.me, "fix2.txt", "more\n")
        out = w.run(GH_STUB + "instruments_propose dev/alice-b 1", env=env)
        calls = open(log).read()
        check("propose-%s-one-fork" % can_push, calls.split("\n").count("fork"), 1 if can_push == "false" else 0)
        check("propose-%s-one-pr" % can_push, sum(l.startswith("create ") for l in calls.splitlines()), 1)
        check("propose-%s-pr-updated" % can_push, "your pull request has it" in out, True)

# --- the pull request's branch moved on the remote meanwhile ------------------
#
# Somebody (the same person from another machine, a review's fixes) pushed to
# the branch after this checkout last did. Without PROPOSE_REBASE the push is
# refused and the cause named; with it the commits go on top and the push is a
# fast-forward; commits that clash stop it with code 3, nothing pushed.
with tempfile.TemporaryDirectory() as tmp:
    print("propose onto a branch that moved")
    w = World(tmp, email="Alice.B@x.test", maintainers=["boss@x.test"])
    log, opened = os.path.join(tmp, "gh.log"), os.path.join(tmp, "pr")
    env = {"CAN_PUSH": "true", "FORK": os.path.join(tmp, "fork.git"), "GH_LOG": log, "PR_OPEN": opened}
    git(w.me, "switch", "-q", "-c", "dev/alice-b")
    commit(w.me, "fix.txt", "fix\n")
    w.run(GH_STUB + "instruments_propose dev/alice-b 1", env=env)
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "switch", "-q", "-c", "dev/alice-b", "origin/dev/alice-b")
    commit(w.up, "elsewhere.txt", "from elsewhere\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    commit(w.me, "fix2.txt", "more\n")
    said = 'instruments_propose dev/alice-b 1; echo "RC=$? WHY=$PROPOSE_WHY END"'
    out = w.run(GH_STUB + said, env=env)
    check("moved-plain-refused", "RC=2 " in out, True)
    check("moved-plain-cause", "moved on since the last push) END" in out, True)
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    check("moved-rebased", ("RC=0 " in out, "rebased onto it" in out), (True, True))
    files = git(w.origin, "ls-tree", "--name-only", "dev/alice-b").split()
    check("moved-both-kept", ("elsewhere.txt" in files, "fix2.txt" in files), (True, True))
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "reset", "-q", "--hard", "origin/dev/alice-b")
    commit(w.up, "fix.txt", "theirs\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    commit(w.me, "fix.txt", "mine\n")
    mine = git(w.me, "rev-parse", "HEAD")
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    # The advice names the commits by the head they end on, not HEAD.
    check("moved-clash-names-head", "git cherry origin/dev/alice-b %s " % mine[:12] in out, True)
    check("moved-clash-stops", ("RC=3 " in out, "do not rebase onto it cleanly" in out,
                               "reopen the workshop's session" in out), (True, True, True))
    check("moved-clash-not-left-midway",
          os.path.isdir(os.path.join(w.me, ".git", "rebase-merge")), False)
    check("moved-clash-nothing-pushed",
          git(w.origin, "show", "dev/alice-b:fix.txt"), "theirs")
    git(w.me, "reset", "-q", "--hard", "origin/dev/alice-b")

    # The branch brought up to a later main: only its own commits go on top
    # of the moved branch, not main's, which the pull request does not carry.
    w.upstream_commit("mainonly.txt", "main moved\n")
    git(w.me, "fetch", "-q", "origin")
    git(w.me, "rebase", "-q", "origin/main")
    commit(w.me, "fix3.txt", "mine again\n")
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "reset", "-q", "--hard", "origin/dev/alice-b")
    commit(w.up, "elsewhere2.txt", "again from elsewhere\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    files = git(w.origin, "ls-tree", "--name-only", "dev/alice-b").split()
    check("moved-own-only", ("RC=0 " in out, "fix3.txt" in files, "elsewhere2.txt" in files,
                             "mainonly.txt" in files), (True, True, True, False))

    # The same change pushed there under another diff: the pick comes out
    # empty, which is no clash; it is left out and the rest goes.
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "reset", "-q", "--hard", "origin/dev/alice-b")
    with open(os.path.join(w.up, "same.txt"), "w") as fh:
        fh.write("same\n")
    commit(w.up, "beside.txt", "with it\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    commit(w.me, "same.txt", "same\n")
    commit(w.me, "fix4.txt", "after it\n")
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    files = git(w.origin, "ls-tree", "--name-only", "dev/alice-b").split()
    check("moved-empty-pick-skipped", ("RC=0 " in out, "fix4.txt" in files), (True, True))

    # An untracked file the moved branch adds would be written over: refused.
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "reset", "-q", "--hard", "origin/dev/alice-b")
    commit(w.up, "notes.txt", "theirs\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    commit(w.me, "fix5.txt", "five\n")
    with open(os.path.join(w.me, "notes.txt"), "w") as fh:
        fh.write("my own notes\n")
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    check("moved-untracked-refused", ("RC=3 " in out, "untracked" in out,
                                      open(os.path.join(w.me, "notes.txt")).read()),
          (True, True, "my own notes\n"))
    check("moved-untracked-advice", ("(notes.txt)" in out and "move the new ones out" in out, "reopen the workshop" in out), (True, False))
    os.remove(os.path.join(w.me, "notes.txt"))

    # A rebase refused for another reason than a clash says that reason.
    git(w.up, "fetch", "-q", "origin")
    git(w.up, "reset", "-q", "--hard", "origin/dev/alice-b")
    commit(w.up, "elsewhere3.txt", "once more\n")
    git(w.up, "push", "-q", "origin", "dev/alice-b")
    with open(os.path.join(w.me, "fix3.txt"), "w") as fh:
        fh.write("edited, not committed\n")
    out = w.run(GH_STUB + "PROPOSE_REBASE=1 " + said, env=env)
    check("moved-refused-said", ("RC=3 " in out, "rebase onto it was refused" in out,
                                 "do not rebase onto it cleanly" in out), (True, True, False))

# --- sclaude propose: commits on main become a branch and a pull request ------
with tempfile.TemporaryDirectory() as tmp:
    print("propose from main")
    w = World(tmp, email="Alice.B@x.test", maintainers=["boss@x.test"])
    log, opened = os.path.join(tmp, "gh.log"), os.path.join(tmp, "pr")
    env = {"CAN_PUSH": "false", "FORK": os.path.join(tmp, "fork.git"), "GH_LOG": log, "PR_OPEN": opened}
    stub = GH_STUB + "main_repo() { echo \"$INSTRUMENTS\"; }\ndeferred_files() { :; }\n"
    out = w.run(stub + "cmd_propose", env=env)
    check("propose-nothing", "Nothing to propose" in out, True)
    with open(os.path.join(w.me, "a.txt"), "w") as fh:
        fh.write("edited, not committed\n")
    out = w.run(stub + "cmd_propose", env=env)
    check("propose-dirty-refused", "uncommitted changes" in out, True)
    git(w.me, "checkout", "--", "a.txt")
    commit(w.me, "better.txt", "a better default\n")
    git(w.me, "commit", "-q", "--allow-empty", "-m", "fix: review iteration 1")
    head = git(w.me, "rev-parse", "HEAD")
    out = w.run(stub + "cmd_propose", env=env)
    # Titled by the change it leads with, not by whose fixes they are; a
    # review's round names nothing.
    calls = open(log).read()
    check("propose-titled-by-lead", ("--title edit better.txt --body" in calls, "fixes from" in calls),
          (True, False))
    check("propose-on-own-branch", w.branch(), "dev/alice-b")
    check("propose-branch-has-it", git(w.me, "rev-parse", "dev/alice-b"), head)
    check("propose-main-is-origins", git(w.me, "rev-parse", "main"), git(w.origin, "rev-parse", "main"))
    check("propose-pushed-to-fork", git(env["FORK"], "rev-parse", "--verify", "-q", "refs/heads/dev/alice-b"), head)
    check("propose-opened", "opened a pull request" in out, True)

# --- the net under the switch, and what the prompts tell the session ---------
#
# Read as text: driving run_friction for real needs a feature, a log and a
# claude, and what matters is only that the refusal comes before the session.
RUN = open(os.path.join(LIB, "improve", "friction.sh"), encoding="utf-8").read()
friction = RUN[RUN.index("run_friction() {"):]
friction = friction[:friction.index("\n}\n")]
# The review no longer commits to sclaude, so there is no branch to guard: its
# checkout is read-only to the session instead, set up before the launch.
guard = friction.find("review_guard_settings")
first_claude = friction.find("claude_launch --")
check("friction-guard-before-session", -1 < guard < first_claude, True)
check("friction-no-maintainers-net", "MAINTAINERS does not list you" in friction, False)

PROMPTS = os.path.join(LIB, "..", "prompts")
for name in ("_friction-body.md", "friction.md", "friction-fix.md"):
    text = open(os.path.join(PROMPTS, name), encoding="utf-8").read()
    check("prompt-names-no-main-target-%s" % name,
          [p for p in ("commit it to `main`", "commits straight to `main`")
           if p in text], [])

print("another sclaude is the command, not a word in a prompt")
FAKE_PS = r"""
ps() {
  case "$*" in
    *-eo*) cat <<'ROWS'
  100   100 01:00 claude --resume abc --model opus run the sclaude review and fix the findings
  200   200 02:00 script -q -c sclaude feat /tmp/rec
  201   201 02:00 /bin/bash /home/x/.local/bin/sclaude feat
  300   300 03:00 sclaude status
  400   400 04:00 vim notes-about-sclaude.md
ROWS
    ;;
    *-o\ sid=*) echo 1 ;;
    *) return 1 ;;
  esac
}
"""
done = subprocess.run(
    ["bash", "-c", "source %s/improve/instruments.sh\n%s\ninstruments_others" % (LIB, FAKE_PS)],
    capture_output=True, text=True, env=ENV)
check("others-only-sclaude-commands", done.stdout.strip(),
      "pid 201: sclaude feat, up 02:00, pid 300: sclaude status, up 03:00")

finish()
