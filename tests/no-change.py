#!/usr/bin/env python3
#
# A feature that changed nothing of its own ends at step 2 (no_change.sh).
#
# An investigation's plan said "no code, no pull request", and its step 2 still
# ran the whole local regression on a tree that was main's product. Guarded here:
#
#   * a branch carrying only sclaude's commits — `.sclaude/` without its
#     config.json, or a friction review's recorded range — is a feature with no
#     change;
#   * a commit of the feature's own, or uncommitted work, is not;
#   * `.sclaude/` goes to main past the hooks, even when main moved meanwhile;
#   * the product files a friction review changed go to main when the person
#     says so, and are left out when they said drop;
#   * a second pass sends nothing twice;
#   * the product's push runs the project's hooks with the main repository's
#     node_modules and .env files, which a bare checkout of main lacks;
#   * a branch that changes only what nothing deploys — `.github/`,
#     `.sclaude/`, `.githooks/`, `docs/`, the root's Markdown — skips the regression and
#     the deploys (no_deploy_feature); anything else, committed or not, does not,
#     nor does .sclaude/config.json, which names the checks, and a merged pull
#     request's files are read by the same globs (no_deploy_path).
#
# Run it with: python3 tests/no-change.py
import json
import os
import shutil
import subprocess
import sys
import tempfile

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude", "lib")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
STATE = ".sclaude/local/feature/state.json"


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True,
                          env=ENV, check=True).stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def commit(wt, path, text, message):
    write(os.path.join(wt, path), text)
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", message)
    return git(wt, "rev-parse", "HEAD")


def run(wt, call, answer="n", repo=""):
    script = ('for m in core/io core/ui core/state core/scratch tree/worktree cycle/no_change; do source "%s/$m.sh"; done\n'
              'info() { echo "INFO $*"; }; warn() { echo "WARN $*"; }\n'
              'ask() { printf -v "$2" %%s "%s"; }\n'
              'REPO="%s"\n'
              '%s; echo "RC $?"' % (LIB, answer, repo, call))
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                          env=ENV, cwd=wt).stdout


def setup(tmp, name):
    origin = os.path.join(tmp, name + ".git")
    wt = os.path.join(tmp, name)
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "clone", "-q", origin, wt], check=True, capture_output=True)
    write(os.path.join(wt, ".gitignore"), ".sclaude/local/\n")
    write(os.path.join(wt, "docs/a.md"), "one\n")
    write(os.path.join(wt, ".sclaude/team/policy.json"), '{"a": 1}\n')
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "base")
    git(wt, "push", "-q", "origin", "HEAD:main")
    git(wt, "switch", "-q", "-c", "feat/12-x")
    write(os.path.join(wt, STATE), json.dumps({"step": "code"}))
    return origin, wt


def state(wt, **values):
    path = os.path.join(wt, STATE)
    data = json.load(open(path))
    data.update(values)
    write(path, json.dumps(data))


def main_show(origin, path):
    try:
        return git(origin, "show", "main:" + path)
    except subprocess.CalledProcessError:
        return None


with tempfile.TemporaryDirectory() as tmp:
    # Only sclaude's commits: a policy change, and a friction fix to a doc
    # whose range the state records.
    origin, wt = setup(tmp, "only-sclaude")
    commit(wt, ".sclaude/team/policy.json", '{"a": 2}\n', "chore(sclaude): policy")
    frm = git(wt, "rev-parse", "HEAD")
    to = commit(wt, "docs/a.md", "one\ntwo\n", "docs: a friction fix")
    state(wt, friction={"plan-1": {"ranges": frm + ".." + to}})
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("only sclaude's commits is no change", "RC 0" in out, True)

    # Reviewed again under the same key: both reviews' commits are sclaude's,
    # the one between them is not.
    own = commit(wt, "docs/b.md", "between\n", "docs: between the reviews")
    to2 = commit(wt, "docs/c.md", "second\n", "docs: a second friction fix")
    state(wt, friction={"plan-1": {"ranges": "%s..%s %s..%s" % (frm, to, own, to2)}})
    out = run(wt, 'no_change_own "%s" "%s"' % (wt, frm))
    check("both reviews of a key are sclaude's", [c for c in out.split() if c in (to, own, to2)], [own])
    git(wt, "reset", "-q", "--hard", to)
    state(wt, friction={"plan-1": {"ranges": frm + ".." + to}})

    # Main moves under another file meanwhile.
    side = os.path.join(tmp, "side")
    subprocess.run(["git", "clone", "-q", origin, side], check=True, capture_output=True)
    commit(side, "other.txt", "x\n", "someone else")
    git(side, "push", "-q", "origin", "HEAD:main")

    # No answer is not a no: nothing is dropped or kept as an answer, and the
    # branch, still holding the doc, must not be deleted.
    out = run(wt, 'no_change_settle "%s"' % wt, answer="")
    check("no answer keeps the branch", ("RC 2" in out, "No answer" in out), (True, True))
    check("no answer is not kept",
          json.load(open(os.path.join(wt, STATE))).get("no_change_product"), None)

    # Dropped: .sclaude goes, the doc does not.
    out = run(wt, 'no_change_settle "%s"' % wt, answer="n")
    check("settle with drop succeeds", "RC 0" in out, True)
    check(".sclaude reaches main", main_show(origin, ".sclaude/team/policy.json"), '{"a": 2}')
    check("main keeps what moved meanwhile", main_show(origin, "other.txt"), "x")
    check("a dropped doc stays off main", main_show(origin, "docs/a.md"), "one")
    check("the answer is kept",
          json.load(open(os.path.join(wt, STATE))).get("no_change_product"), "drop")

    # Again: nothing new on main.
    before = git(origin, "rev-parse", "main")
    out = run(wt, 'no_change_settle "%s"' % wt, answer="y")
    check("second settle succeeds", "RC 0" in out, True)
    check("second settle sends nothing", git(origin, "rev-parse", "main"), before)

    # Sent: the doc reaches main as well.
    origin, wt = setup(tmp, "send")
    frm = git(wt, "rev-parse", "HEAD")
    to = commit(wt, "docs/a.md", "one\ntwo\n", "docs: a friction fix")
    state(wt, friction={"plan-1": {"ranges": frm + ".." + to}})
    out = run(wt, 'no_change_settle "%s"' % wt, answer="y")
    check("settle with send succeeds", "RC 0" in out, True)
    check("a sent doc reaches main", main_show(origin, "docs/a.md"), "one\ntwo")

    # The project's pre-push wants its dependencies and an environment.
    origin, wt = setup(tmp, "hooked")
    write(os.path.join(wt, ".githooks/pre-push"),
          "#!/bin/sh\n[ -d node_modules/pkg ] && [ -e .env.local ] || "
          "{ echo 'no deps or env' >&2; exit 1; }\n")
    os.chmod(os.path.join(wt, ".githooks/pre-push"), 0o755)
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "hooks")
    git(wt, "push", "-q", "--no-verify", "origin", "HEAD:main")
    git(wt, "config", "core.hooksPath", ".githooks")
    frm = git(wt, "rev-parse", "HEAD")
    to = commit(wt, "docs/a.md", "one\ntwo\n", "docs: a friction fix")
    state(wt, friction={"plan-1": {"ranges": frm + ".." + to}})
    main_repo = os.path.join(tmp, "main-repo")
    os.makedirs(os.path.join(main_repo, "node_modules/pkg"))
    write(os.path.join(main_repo, ".env.dev"), "APP_ENV=dev\n")
    os.symlink(os.path.join(main_repo, ".env.dev"), os.path.join(main_repo, ".env.local"))
    out = run(wt, 'no_change_settle "%s"' % wt, answer="y")
    check("a hooked push without deps is refused", "RC 1" in out, True)
    check("the refusal says why", "no deps or env" in out, True)
    out = run(wt, 'no_change_settle "%s"' % wt, answer="y", repo=main_repo)
    check("a hooked push with the main repo's deps goes", "RC 0" in out, True)
    check("the hooked doc reaches main", main_show(origin, "docs/a.md"), "one\ntwo")
    check("main's own node_modules survives",
          os.path.isdir(os.path.join(main_repo, "node_modules/pkg")), True)

    # A person's diff and apply settings do not stop what goes to main.
    origin, wt = setup(tmp, "settings")
    for key, value in (("diff.noprefix", "true"), ("diff.context", "0"), ("color.ui", "always"),
                       ("apply.whitespace", "error")):
        git(wt, "config", key, value)
    lines = ["%d\n" % k for k in range(9)]
    commit(wt, ".sclaude/team/notes.md", "".join(lines), "chore(sclaude): notes")
    git(wt, "push", "-q", "origin", "HEAD:main")
    commit(wt, ".sclaude/team/notes.md", "".join(lines[:4] + ["x \n"] + lines[5:]), "chore(sclaude): a line")
    out = run(wt, 'no_change_settle "%s"' % wt)
    check("the person's git settings do not stop the send", "RC 0" in out, True)
    check("the line reaches main whatever they are",
          "x" in (main_show(origin, ".sclaude/team/notes.md") or ""), True)

    # A commit of the feature's own.
    origin, wt = setup(tmp, "own")
    commit(wt, "app.txt", "feature\n", "feat: the feature")
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("a commit of its own is a change", "RC 1" in out, True)

    # The same product file, outside any friction range, is the feature's.
    origin, wt = setup(tmp, "own-doc")
    commit(wt, "docs/a.md", "one\ntwo\n", "docs: the feature's doc")
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("a doc outside a friction range is a change", "RC 1" in out, True)

    # Uncommitted work.
    origin, wt = setup(tmp, "dirty")
    write(os.path.join(wt, "app.txt"), "half done\n")
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("uncommitted work is a change", "RC 1" in out, True)

    # The clean-up asks again: work of its own since step 2 keeps the branch.
    out = run(wt, 'no_change_settle "%s"' % wt, answer="y")
    check("settle refuses a branch with work of its own", "RC 1" in out, True)

    # An empty branch.
    origin, wt = setup(tmp, "empty")
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("an empty branch is no change", "RC 0" in out, True)

    # A change nothing deploys.
    def no_deploy(wt):
        return "RC 0" in run(wt, 'no_deploy_feature "%s"' % wt)

    origin, wt = setup(tmp, "ci-only")
    commit(wt, ".github/workflows/review.yml", "on: push\n", "ci: the review")
    check("a workflow alone deploys nothing", no_deploy(wt), True)
    commit(wt, ".sclaude/team/policy.json", '{"a": 2}\n', "chore: policy")
    check("a workflow and .sclaude deploy nothing", no_deploy(wt), True)
    write(os.path.join(wt, ".github/dependabot.yml"), "version: 2\n")
    check("an uncommitted workflow deploys nothing", no_deploy(wt), True)
    write(os.path.join(wt, "app.txt"), "new\n")
    check("an untracked product file deploys", no_deploy(wt), False)
    os.remove(os.path.join(wt, "app.txt"))
    git(wt, "checkout", "-q", "HEAD", "--", ".")
    check("without it, nothing deploys again", no_deploy(wt), True)
    write(os.path.join(wt, ".sclaude/config.json"), '{"commands": {"e2e": "x"}}\n')
    check("the config names the checks: not skipped", no_deploy(wt), False)

    # Alone on the branch, the config is the feature's own change, and its
    # tests run; a friction review's edit of it is sclaude's.
    origin, wt = setup(tmp, "config-only")
    frm = git(wt, "rev-parse", "HEAD")
    to = commit(wt, ".sclaude/config.json", '{"commands": {"e2e": "x"}}\n', "chore: e2e")
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("a config change alone is a change", "RC 1" in out, True)
    check("a config change alone is not skipped", no_deploy(wt), False)
    state(wt, friction={"code-1": {"ranges": frm + ".." + to}})
    out = run(wt, 'no_change_feature "%s" >/dev/null' % wt)
    check("a friction review's config change is not the feature's", "RC 0" in out, True)

    origin, wt = setup(tmp, "ci-and-app")
    commit(wt, ".github/workflows/review.yml", "on: push\n", "ci: the review")
    commit(wt, "app.txt", "feature\n", "feat: the feature")
    check("a workflow beside product code deploys", no_deploy(wt), False)

    origin, wt = setup(tmp, "prose")
    commit(wt, "docs/a.md", "one\ntwo\n", "docs: a")
    check("docs deploy nothing", no_deploy(wt), True)
    commit(wt, ".githooks/pre-push", "exit 0\n", "chore: hook")
    check("git hooks deploy nothing", no_deploy(wt), True)
    commit(wt, "README.md", "readme\n", "docs: readme")
    check("the root's Markdown deploys nothing", no_deploy(wt), True)
    commit(wt, "docs/caf\u00e9.md", "x\n", "docs: a name git would quote")
    check("a docs file with an accent deploys nothing", no_deploy(wt), True)
    commit(wt, "app/notes.md", "deep\n", "feat: notes")
    check("Markdown deeper than the root deploys", no_deploy(wt), False)

    origin, wt = setup(tmp, "moved")
    commit(wt, "app.txt", "product\n", "feat: on main already")
    git(wt, "push", "-q", "--no-verify", "origin", "HEAD:main")
    git(wt, "mv", "app.txt", "docs/moved.md")
    check("a product file moved into docs deploys", no_deploy(wt), False)

    # Once merged, the tree may have nothing left to compare, and the pull
    # request's files answer. `gh` runs the filter it is given over GitHub's own
    # shape of the answer.
    if shutil.which("jq"):
        def merged(wt, files, call, pr_state="MERGED"):
            listed = os.path.join(tmp, "files.json")
            write(listed, json.dumps(files))
            return "RC 0" in run(wt, 'timeout() { shift; "$@"; }; gh_repo() { echo o/r; }; branch_pr_state() { echo %s; }; '
                                     'gh() { jq -r "${@: -1}" "%s"; }; %s' % (pr_state, listed, call))

        product, docs = [{"filename": "app.txt"}], [{"filename": "docs/a.md"}]
        origin, wt = setup(tmp, "merge-commit")
        state(wt, pr="7", branch="feat/12-x")
        commit(wt, "app.txt", "feature\n", "feat: the feature")
        git(wt, "push", "-q", "origin", "HEAD:main")
        feature = 'no_deploy_feature "%s"' % wt
        check("a product feature merged as it is deploys", merged(wt, product, feature), False)
        check("docs merged as they are deploy nothing", merged(wt, docs, feature), True)
        check("GitHub silent is the ordinary way", merged(wt, [], feature), False)
        check("no word on the state is not a yes", merged(wt, product, feature, ""), False)
        check("before the merge the tree alone answers", merged(wt, product, feature, "OPEN"), True)
        commit(wt, ".sclaude/team/policy.json", '{"a": 3}\n', "chore(sclaude): after the merge")
        check("a commit of sclaude's after the merge changes nothing", merged(wt, product, feature), False)

        origin, wt = setup(tmp, "squash-and-main")
        state(wt, pr="7", branch="feat/12-x")
        commit(wt, "app.txt", "feature\n", "feat: the feature")
        git(wt, "switch", "-q", "main")
        git(wt, "merge", "-q", "--squash", "feat/12-x")
        git(wt, "commit", "-q", "-m", "squashed")
        git(wt, "push", "-q", "origin", "main")
        git(wt, "switch", "-q", "feat/12-x")
        git(wt, "merge", "-q", "-m", "main into the branch", "main")
        check("a squash with main merged back deploys", merged(wt, product, 'no_deploy_feature "%s"' % wt), False)
        check("a product file renamed into docs is seen",
              merged(wt, [{"filename": "docs/b.md", "previous_filename": "app/b.md"}], "no_deploy_merged 7"), False)

    else:
        print("skipped: no jq, so what a merged pull request carried is not tested")

    # remind_prod's warning, its own lines run: the merge carried more than the
    # branch whose preview and QA were left out.
    deploy = open(os.path.join(LIB, "ship/deploy.sh"), encoding="utf-8").read()
    start = deploy.index("  local merged_unchecked=0\n")
    block = deploy[start:deploy.index("\n  fi\n", start) + 6].replace("local ", "")
    origin, wt = setup(tmp, "warned")
    for name, now, mark, carried, docs, want in (
            ("merged in this pass with product files", 1, 7, 0, False, "0 1"),
            ("a later pass, product files", 0, 7, 0, False, "0 1"),
            ("a later pass, docs alone", 0, 7, 0, True, "1 0"),
            ("the mark of an earlier pull request", 0, 6, 0, False, "0 0"),
            ("an ordinary feature", 0, None, 0, False, "0 0"),
            ("production carries it already", 0, 7, 1, False, "0 0")):
        state(wt, no_deploy_pr=mark)
        out = run(wt, 'pr=7; state="%s"; no_deploy=%d; carried=%d; alarm() { :; }; '
                      'no_deploy_merged() { return %d; }\n%s\n'
                      'echo "SAID $no_deploy $merged_unchecked"'
                  % (os.path.join(wt, STATE), now, carried, not docs, block))
        check("warned: " + name, "SAID " + want in out, True)

    # The mark is written while the pull request is known to be open, and only then.
    start = deploy.index('  [[ "${merged:-}" == "OPEN" ]] \\\n    && state_set "$state" no_deploy_pr')
    line = deploy[start:deploy.index("\n", deploy.index("\n", start) + 1)]
    for merged_word, now, want in (("OPEN", 1, 7), ("OPEN", 0, None), ("MERGED", 0, 5), ("", 0, 5)):
        state(wt, no_deploy_pr=5)
        run(wt, 'pr=7; state="%s"; merged="%s"; no_deploy=%d\n%s' % (os.path.join(wt, STATE), merged_word, now, line))
        with open(os.path.join(wt, STATE)) as fh:
            check("mark: %r, %d" % (merged_word, now), json.load(fh).get("no_deploy_pr"), want)

    # The merged pull request's files, read by the same globs.
    for path, want in ((".github/workflows/a.yml", True), (".githooks/pre-push", True),
                       ("docs/x/y.md", True), ("README.md", True), (".sclaude/team/p.json", True), (".sclaude/config.json", False),
                       ("app/notes.md", False), ("app/page.tsx", False), ("docsite/a.ts", False),
                       (".github", True)):
        got = "RC 0" in run(tmp, 'no_deploy_path "%s"' % path)
        check("no_deploy_path %s" % path, got, want)

finish()
