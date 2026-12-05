#!/usr/bin/env python3
#
# A bench for local_branches.py: which branches of sclaude's checkout exist on
# this machine alone, and whether their work is on main.
#
# A squash leaves none of a branch's commits on main, so git calls a squashed
# branch unmerged and work found nowhere else looks the same. The failures
# this guards against are quiet ones:
#
#   squashed read as lost    every start warns about clutter, and the warning
#                            that matters is lost among them.
#   lost read as squashed    a workshop's unpublished change is called done.
#   a busy branch listed     a workshop in use, or a feature being built in a
#                            worktree, is flagged while somebody is on it.
#   a pushed branch listed   work already on a remote is not at risk.
#   a deletion read as done  a branch that only removes code has no added line
#                            to find on main, and must not score as landed.
#   moved code read as done  lines a branch moves within a file are in main's
#                            copy already; only what main added counts.
#   a revert read as done    a branch that added work and reverted it has its
#                            base's tree; its work may exist nowhere else, so
#                            such a branch is unclear, never offered to delete.
#
# A bare repository plays origin; its clone plays sclaude's checkout.
#
# Run it with: python3 tests/local-branches.py
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude", "lib", "improve",
                      "local_branches.py")

failures = []


def check(name, got, want):
    if got == want:
        print("  PASS  %s" % name)
    else:
        failures.append(name)
        print("  FAIL  %s" % name)
        print("        want: %r" % (want,))
        print("        got:  %r" % (got,))


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def write(repo, path, lines):
    with open(os.path.join(repo, path), "w") as f:
        f.write("\n".join(lines) + "\n")


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


def run(cmd, repo):
    return subprocess.run([sys.executable, SCRIPT, cmd, repo], capture_output=True, text=True).stdout


with tempfile.TemporaryDirectory() as tmp:
    origin, repo = os.path.join(tmp, "origin.git"), os.path.join(tmp, "checkout")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "clone", "-q", origin, repo], check=True, capture_output=True)
    git(repo, "checkout", "-q", "-b", "main")
    write(repo, "a.sh", ["echo the first line of the orchestrator"])
    commit(repo, "start")
    git(repo, "push", "-q", "origin", "main")

    # Squashed: two commits on a branch, their sum committed once on main, and
    # main moving on in the same file afterwards.
    git(repo, "checkout", "-q", "-b", "feat/squashed")
    write(repo, "a.sh", ["echo the first line of the orchestrator", "echo a feature line one"])
    commit(repo, "one")
    write(repo, "a.sh", ["echo the first line of the orchestrator", "echo a feature line one",
                         "echo a feature line two"])
    commit(repo, "two")
    git(repo, "checkout", "-q", "main")
    write(repo, "a.sh", ["echo the first line of the orchestrator", "echo a feature line one",
                         "echo a feature line two"])
    commit(repo, "feat: the feature, squashed")
    write(repo, "a.sh", ["echo the first line of the orchestrator", "echo a feature line one",
                         "echo a feature line two", "echo main went on after the squash"])
    commit(repo, "later")
    git(repo, "push", "-q", "origin", "main")

    # Lost: a workshop's change that never reached main or a remote.
    git(repo, "checkout", "-q", "-b", "workshop/unpublished", "main")
    write(repo, "b.md", ["a change reviewed and never published", "with a second line of its own"])
    commit(repo, "the unpublished change")

    # Only deletions: nothing added to look for on main.
    git(repo, "checkout", "-q", "-b", "fix/only-deletes", "main")
    write(repo, "a.sh", ["echo the first line of the orchestrator"])
    commit(repo, "remove the feature lines")

    # Moved: the same lines in another order, plus one starting with "++".
    # Forked before main moved on, so main's whole file holds the moved lines
    # while main's own additions since the fork do not.
    git(repo, "checkout", "-q", "-b", "fix/moved", "main~1")
    write(repo, "a.sh", ["echo a feature line two", "echo a feature line one",
                         "echo the first line of the orchestrator",
                         "++ a line that starts like a file header"])
    commit(repo, "reorder")

    # Squashed, then main merged in: its base's tree.
    git(repo, "checkout", "-q", "-b", "dev/merged-up", "feat/squashed")
    git(repo, "merge", "-q", "--no-edit", "-X", "theirs", "main")

    # Added and reverted: its base's tree too.
    git(repo, "checkout", "-q", "-b", "workshop/reverted", "main")
    write(repo, "e.md", ["a fix tried and then reverted on the branch"])
    commit(repo, "try a fix")
    git(repo, "revert", "--no-edit", "HEAD")

    # Pushed: on a remote, so not at risk.
    git(repo, "checkout", "-q", "-b", "exp/pushed", "main")
    write(repo, "c.md", ["an experiment kept on origin on purpose"])
    commit(repo, "experiment")
    git(repo, "push", "-q", "origin", "exp/pushed")

    # Busy: checked out in another worktree.
    git(repo, "checkout", "-q", "main")
    git(repo, "worktree", "add", "-q", "-b", "workshop/in-use", os.path.join(tmp, "ws"))
    write(os.path.join(tmp, "ws"), "d.md", ["a workshop somebody is working in right now"])
    commit(os.path.join(tmp, "ws"), "in progress")
    git(repo, "fetch", "-q", "origin")

    rows = {line.split("\t")[0]: line.split("\t") for line in run("list", repo).splitlines()}
    check("squashed branch is listed", "feat/squashed" in rows, True)
    check("squashed branch's work is on main", rows.get("feat/squashed", [""] * 5)[4], "main")
    check("unpublished branch is listed", "workshop/unpublished" in rows, True)
    check("unpublished branch's work is here alone", rows.get("workshop/unpublished", [""] * 5)[4], "only-here")
    check("unpublished branch's commits counted", rows.get("workshop/unpublished", [""] * 5)[1], "1")
    check("a pushed branch is not listed", "exp/pushed" in rows, False)
    check("a branch in a worktree is not listed", "workshop/in-use" in rows, False)
    check("main is not listed", "main" in rows, False)
    check("a deletion-only branch is here alone", rows.get("fix/only-deletes", [""] * 5)[4], "only-here")
    check("a branch that moved lines is here alone", rows.get("fix/moved", [""] * 5)[4], "only-here")
    check("a branch that took main in after its squash is unclear", rows.get("dev/merged-up", [""] * 5)[3:], ["-", "unclear"])
    check("a branch that reverted its work is unclear", rows.get("workshop/reverted", [""] * 5)[3:], ["-", "unclear"])

    # An unclear branch is named at the start like lost work.
    git(repo, "branch", "-q", "-D", "fix/only-deletes", "fix/moved", "dev/merged-up")
    check("the start's note names an unclear branch", "workshop/reverted" in run("note", repo), True)
    # The note names three at most: keep one branch here alone, and the clutter.
    git(repo, "branch", "-q", "-D", "workshop/reverted")
    note = run("note", repo)
    check("the start's note names the unpublished branch", "workshop/unpublished" in note, True)
    check("the start's note leaves the squashed one out", "feat/squashed" in note, False)

    git(repo, "branch", "-q", "-D", "workshop/unpublished")
    check("no note when nothing is here alone", run("note", repo), "")

    # Worktrees left behind: a tree opened by hand beside the checkout, its
    # branch fast-forwarded into main, nothing in it. One with a change in
    # it, one a process works in, a workshop of either kind and one whose
    # work is not on main (workshop/in-use above) are not.
    def tree(name, branch):
        path = os.path.join(tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        git(repo, "worktree", "add", "-q", "-b", branch, path, "origin/main")
        return path
    left = tree("checkout-left", "fix/left")
    write(left, "f.md", ["a change landed on main by a fast-forward"])
    commit(left, "the change")
    git(left, "push", "-q", "origin", "HEAD:main")
    git(repo, "fetch", "-q", "origin")
    dirty = tree("checkout-dirty", "fix/dirty")
    write(dirty, "scratch.md", ["a file nobody committed"])
    busy = tree("checkout-busy", "fix/busy")
    # Pushed, then squashed onto main: on a remote, and its lines on main.
    pushed = tree("checkout-pushed", "fix/pushed")
    write(pushed, "g.md", ["a pushed change squashed into main later"])
    commit(pushed, "the pushed change")
    git(pushed, "push", "-q", "origin", "fix/pushed")
    git(repo, "checkout", "-q", "--detach", "origin/main")
    write(repo, "g.md", ["a pushed change squashed into main later"])
    commit(repo, "fix: the pushed change, squashed")
    git(repo, "push", "-q", "origin", "HEAD:main")
    git(repo, "checkout", "-q", "main")
    git(repo, "fetch", "-q", "origin")
    # sclaude's own files in it, which git ignores and a removal would take.
    ours = tree("checkout-ours", "fix/ours")
    os.makedirs(os.path.join(ours, ".sclaude", "local"))
    with open(os.path.join(repo, ".git", "info", "exclude"), "a") as fh:
        fh.write(".sclaude/local/\n")
    tree(os.path.join("product", ".sclaude", "local", "instruments"), "workshop/fresh")
    tree("sclaude-workshop-x", "workshop/bench")
    sleeper = subprocess.Popen(["sleep", "60"], cwd=busy)
    try:
        rows = {r.split("\t")[1]: r.split("\t") for r in run("trees", repo).splitlines()}
    finally:
        sleeper.kill()
    check("a tree left behind is listed", rows.get("fix/left", [""])[0], left)
    check("a pushed tree squashed onto main is listed", rows.get("fix/pushed", [""])[0], pushed)
    check("only those", sorted(rows), ["fix/left", "fix/pushed"])
    check("the start's note names it", "checkout-left" in run("note", repo), True)

# The workshops' places are named in local_branches.py by the shapes that
# workshop_dir and workbench_dir build: renamed on one side alone, a live
# workshop would be named as a tree left behind, with a command to remove it.
LIB = os.path.join(os.path.dirname(SCRIPT), "..")
with open(SCRIPT) as fh:
    own = fh.read()
with open(os.path.join(LIB, "improve", "workshop.sh")) as fh:
    workshop = fh.read()
with open(os.path.join(LIB, "improve", "workbench.sh")) as fh:
    workbench = fh.read()
check("the workshop's place is workshop_dir's",
      ('WORKSHOP_TAIL = "/.sclaude/local/instruments"' in own,
       "workshop_dir() { printf '%s/.sclaude/local/instruments\\n'" in workshop), (True, True))
check("the workbench's place is workbench_dir's",
      ('WORKBENCH_HEAD = "sclaude-workshop-"' in own, "workbench_dir() { printf '%s/sclaude-workshop-%s\\n'" in workbench), (True, True))

if failures:
    print("\n%d failed: %s" % (len(failures), ", ".join(failures)))
    sys.exit(1)
print("\nall passed")
