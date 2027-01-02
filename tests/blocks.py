#!/usr/bin/env python3
#
# A test bench for six functions whose failures are silent.
#
# The rule that chose them is not coverage but this: does a mistake here
# announce itself? A function that dies with an error needs no bench — you find
# out. A function that quietly does the wrong thing is how `abandon_traces`
# showed an empty table before an irreversible deletion for months, and how
# `write_vercelignore` never once wrote its file.
#
#   run_block           the epilogue's contract — "what is shown is what runs",
#                       and the chain breaks at the first error. A divergence
#                       here is worse than no list at all, and nothing checked
#                       it.
#   worktree_dirt       decides whether the human is told "you are about to lose
#                       work". Same role as abandon_traces, same cost.
#   branch_has_migrations  decides whether prod gets a db:promote first. Wrong
#                       one way, a pointless promote; wrong the other, code
#                       shipped against a schema that was never pushed.
#   dev_cwd             which tree the server on the port belongs to. Wrong, and
#                       somebody is offered a restart of somebody else's server.
#   vercel_project_flag the `--project` for a preview. Empty once already, and
#                       it created a spare Vercel project that had to be deleted
#                       by hand.
#
# These run the real functions in a real repository. Where a function shells out
# to something that costs money or reaches the network — vercel, git push — the
# command is shadowed by a stub that records what it was asked to do, because
# the question is what the function decides, not what the world answers.
#
# Run it with: python3 tests/blocks.py
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


def _cfg(path):
    """The path of a product's config, its .sclaude/ folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude", "lib")
ROOT_BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "sclaude")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402


def run_bash(script, cwd, modules=("core/io", "core/ui", "core/state", "core/steps", "core/project", "tree/worktree", "ship/deploy", "ship/shipped", "ship/vercel", "ship/qa", "ship/merge", "ship/demo", "core/scratch"),
             stdin="", env=None):
    """The real functions in a real shell, with the network shadowed out."""
    body = "set -uo pipefail\n"
    body += 'BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; BLUE=""; OFF=""\n'
    for name in modules:
        body += 'source "%s/%s.sh"\n' % (LIB, name)
    # die/warn/info/say live in bin/sclaude rather than in a module, and the
    # modules call them freely. Declared here in the same shape — warn to
    # stderr, the rest to stdout — because a bench that let them default to
    # nothing would be exercising a shell the orchestrator never runs.
    body += ('die()  { echo "$*" >&2; exit 1; }\n'
             'warn() { echo "$*" >&2; }\n'
             'info() { echo "$*"; }\n'
             'say()  { echo "$*"; }\n')
    body += script
    out = subprocess.run(["bash", "-c", body], cwd=cwd, input=stdin,
                         capture_output=True, text=True, timeout=30,
                         env=env or dict(os.environ, SCLAUDE_ASK_TTY="0"))
    return out.stdout, out.stderr, out.returncode


def git(*args, cwd):
    return subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True,
                          text=True, check=False)


tmp = tempfile.mkdtemp()
try:
    REPO = os.path.join(tmp, "repo")
    os.makedirs(REPO)
    git("init", "-q", "-b", "main", cwd=REPO)
    git("config", "user.email", "t@t", cwd=REPO)
    git("config", "user.name", "T", cwd=REPO)
    os.makedirs(os.path.join(REPO, "supabase", "migrations"))
    with open(os.path.join(REPO, "supabase", "migrations", "0001_a.sql"), "w") as fh:
        fh.write("create table t (id int);\n")
    # The project's own config. branch_has_migrations asks it where migrations
    # live rather than assuming, so a repository that does not say has none —
    # which is the case a few lines further down.
    with open(_cfg(os.path.join(REPO, ".sclaude/config.json")), "w") as fh:
        json.dump({"database": {"migrations": "supabase/migrations"}}, fh)
    git("add", "-A", cwd=REPO)
    git("commit", "-qm", "first", cwd=REPO)

    origin = os.path.join(tmp, "origin.git")
    subprocess.run(["git", "clone", "-q", "--bare", REPO, origin],
                   capture_output=True, check=False)
    git("remote", "add", "origin", origin, cwd=REPO)
    git("fetch", "-q", "origin", cwd=REPO)

    # --- run_block -----------------------------------------------------------
    #
    # Its own comment states the contract: "Showing exactly what will be run and
    # then running exactly that is the whole point: a list that diverges from
    # the deed is worse than no list at all." Nothing held it to that.

    marks = os.path.join(tmp, "marks")

    def block(commands, answer="y"):
        """Runs run_block with the given commands and returns (output, rc)."""
        if os.path.exists(marks):
            os.remove(marks)
        quoted = " ".join('"%s"' % c for c in commands)
        out, err, rc = run_bash(
            'ask() { printf -v "$2" %%s "%s"; }\n'
            'run_block "T" "note" "Go?" %s' % (answer, quoted),
            tmp, stdin="")
        # Both streams: `warn` goes to stderr and `say` to stdout, and what is
        # under test is what reaches the person in front of the terminal.
        return out + err, rc

    # No answer at all is not a no: 3, so the caller asks again later.
    if os.path.exists(marks):
        os.remove(marks)
    out, err, rc = run_bash('ask() { return 1; }\nrun_block "T" "note" "Go?" "echo one >> %s"' % marks, tmp, stdin="")
    check("block-unanswered-is-3", (rc, os.path.exists(marks)), (3, False))

    # Every command is shown, and shown before the question. The human agrees to
    # what they can see.
    out, rc = block(['echo one >> %s' % marks, 'echo two >> %s' % marks])
    check("block-shows-every-command",
          out.count("echo one") + out.count("echo two") >= 2, True)
    check("block-runs-them-all",
          open(marks).read().split(), ["one", "two"])
    check("block-reports-success", rc, 0)
    check_true("block-says-done", "T — done." in out)

    # A refusal runs nothing and is not a failure of the block — it is an
    # answer, and remind_prod reads the code to decide what to offer next.
    out, rc = block(['echo one >> %s' % marks], answer="n")
    check("block-refusal-runs-nothing", os.path.exists(marks), False)
    check("block-refusal-returns-one", rc, 1)
    check_true("block-refusal-says-skipped", "skipped" in out)

    # The chain stops at the first error. This is the one that matters: after a
    # failed `db:promote` there is nothing to ship, and carrying on would deploy
    # code against a schema that was never pushed.
    out, rc = block(['echo one >> %s' % marks, 'false',
                     'echo three >> %s' % marks])
    check("block-stops-at-the-first-error",
          open(marks).read().split(), ["one"])
    # 2, apart from a refusal's 1: a deploy that failed is told to the topic.
    check("block-error-returns-two", rc, 2)
    check("block-error-said-in-the-terminal-alone", "command not found" in out, False)
    check_true("block-error-says-the-rest-did-not-run",
               "The rest of this block did not run" in out)

    # A preview deploy tells the topic when it starts and how it ended, once:
    # the address it got, or that it failed after every try, loud.
    fixes = os.path.join(tmp, "fixes")

    def shipped(succeed):
        ask_dir = tempfile.mkdtemp()
        wtree = tempfile.mkdtemp()
        os.makedirs(os.path.join(wtree, ".sclaude", "local", "feature"))
        # A deploy that fails its tries records the command at work, for the
        # session the gate opens on it.
        stub = ('preview_deploy() { [[ -n "$SCLAUDE_BLOCK_AT" ]] && echo "vercel x" > "$SCLAUDE_BLOCK_AT"; %s; }\n'
                'deploy_remember() { :; }\nalarm() { echo "$*" >&2; }\n'
                'state_set() { [[ "$2" == regression.preview.deploy_failed ]] && echo "$3" > %s; return 0; }\n'
                'PREVIEW_TRIES=2; PREVIEW_RETRY_PAUSE=0\n'
                % ('echo https://p.example > "$SCLAUDE_VERCEL_URL_FILE"' if succeed else 'return 2', fixes))
        run_bash(stub + 'preview_ship "%s"' % wtree, tmp,
                 env=dict(os.environ, SCLAUDE_ASK_TTY="0", ASK_DIR=ask_dir, ASK_SLUG="demo"))
        feed = os.path.join(ask_dir, "ask", "demo", "notes", "feed.tsv")
        with open(feed) as fh:
            return [l.split("\t")[1] + " " + l.split("\t")[3].rstrip("\n") for l in fh]

    check("preview-told", shipped(True),
          ["say 🚀 Deploy started: preview", "say 🚀 Deploy finished: preview · https://p.example"])
    check("preview-failure-told-loud-once", shipped(False),
          ["say 🚀 Deploy started: preview",
           "alarm 🚀 Deploy failed: preview · 2 tries, the log is in the terminal"])
    check("preview-failure-names-the-command", open(fixes).read().strip(), "vercel x")

    # `cd` from the first line survives into the second. The whole block runs in
    # one subshell for this reason, and the prod block leans on it: `cd $REPO`,
    # then `git pull`, then `vercel --prod`.
    out, rc = block(['cd %s' % REPO, 'pwd >> %s' % marks])
    check("block-cd-survives", open(marks).read().strip(), REPO)

    # And it does not leak: the caller's directory is unchanged afterwards.
    out, _, _ = run_bash(
        'ask() { printf -v "$2" %%s y; }\n'
        'run_block "T" "" "Go?" "cd %s" >/dev/null; pwd' % REPO, tmp)
    check("block-cd-does-not-leak", out.strip().split("\n")[-1], tmp)

    # A product's own deploy: the last URL its last line prints is kept for the
    # caller, colours and closing punctuation off, and the `cd` before it holds.
    urlf = os.path.join(tmp, "url")
    out, _, _ = run_bash(
        'ask() { printf -v "$2" %%s y; }\n'
        'SCLAUDE_VERCEL_URL_FILE=%s run_block "T" "" "Go?" "cd %s" '
        '"pwd > %s; printf \'Ready: \\033[32mhttps://p.example/x\\033[0m.\\n\'" >/dev/null'
        % (urlf, REPO, marks), tmp)
    check("block-own-deploy-url", (open(urlf).read().strip() if os.path.exists(urlf) else "",
                                   open(marks).read().strip()), ("https://p.example/x", REPO))

    # --- main_unpushed --------------------------------------------------------
    #
    # Decides whether production stops before its question. Silent wrongly, and
    # the block ships commits nobody pushed or fails on its pull after the yes;
    # loud wrongly, and a level main is refused production.

    other = os.path.join(tmp, "other")
    subprocess.run(["git", "clone", "-q", origin, other], capture_output=True, check=False)
    git("config", "user.email", "t@t", cwd=other)
    git("config", "user.name", "T", cwd=other)
    out, _, _ = run_bash('main_unpushed %s' % REPO, tmp)
    check("unpushed-silent-when-level", out.strip(), "")

    # Behind only: what a plain pull fast-forwards, nothing to stop for.
    git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=other)
    git("push", "-q", "origin", "HEAD:main", cwd=other)
    out, _, _ = run_bash('main_unpushed %s' % REPO, tmp)
    check("unpushed-silent-when-only-behind", out.strip(), "")

    # A local commit on top: diverged, the case that stopped a pull halfway.
    # Seen with no fetch: a commit made here is on no older origin/main.
    git("commit", "-q", "--allow-empty", "-m", "local only", cwd=REPO)
    out, _, _ = run_bash('main_unpushed %s' % REPO, tmp)
    check_true("unpushed-names-the-local-commit", "local only" in out)
    check("unpushed-hides-what-origin-has", "theirs" in out, False)

    # --- prod_main_unready: the stop itself -----------------------------------
    #
    # Production stops on that commit, and says what it is and what to do,
    # without pushing, rebasing or dropping anything.
    stop = 'LIB=%s\nalarm() { echo "ALARM $*"; }\nprod_main_unready %s; echo "rc=$?"' % (LIB, REPO)
    out, err, _ = run_bash(stop, tmp)
    check_true("stop-on-unpushed", "rc=0" in out and "local only" in out)
    check_true("stop-says-push", "push origin main" in out)
    check("stop-no-rebase-advice", "--rebase" in out, False)
    git("reset", "-q", "--hard", "HEAD~1", cwd=REPO)
    out, _, _ = run_bash(stop, tmp)
    check("stop-silent-when-level", out.strip(), "rc=1")
    # A change not committed is in what `vercel --prod` uploads, as unpushed.
    with open(os.path.join(REPO, "edited.txt"), "w") as fh:
        fh.write("x\n")
    out, _, _ = run_bash(stop, tmp)
    check_true("stop-on-uncommitted", "rc=0" in out and "edited.txt" in out and "stash" in out)
    os.remove(os.path.join(REPO, "edited.txt"))
    # And sclaude's own scratch in the tree is not a change to stop for.
    os.makedirs(os.path.join(REPO, ".sclaude", "local"), exist_ok=True)
    with open(os.path.join(REPO, ".sclaude", "local", "x"), "w") as fh:
        fh.write("x\n")
    out, _, _ = run_bash(stop, tmp)
    check("stop-ignores-scratch", out.strip(), "rc=1")
    # sclaude's config edited here must be what origin holds: a change of
    # whitespace alone is the same settings, and not a stop.
    config_path = os.path.join(REPO, ".sclaude", "config.json")
    kept = open(config_path).read() if os.path.exists(config_path) else None
    with open(config_path, "w") as fh:
        fh.write((kept or "{}") + "\n")
    out, _, _ = run_bash(stop, tmp)
    check("stop-ignores-the-same-config", out.strip(), "rc=1")
    # A setting changed here and not on origin stops it, and the key is shown.
    with open(config_path, "w") as fh:
        json.dump(dict(json.loads(kept or "{}"), ship="auto"), fh)
    out, _, _ = run_bash(stop, tmp)
    check_true("stop-on-a-config-edit",
               "rc=0" in out and 'ship: "auto" · (none)' in out and "checkout origin/main" in out)
    # Compared as written: true here is not 1 on origin, and a key set to
    # null here is not one origin lacks.
    with open(config_path, "w") as fh:
        json.dump(dict(json.loads(kept or "{}"), qa=True, merge=None), fh)
    with open(config_path + ".origin", "w") as fh:
        json.dump(dict(json.loads(kept or "{}"), qa=1), fh)
    diff = subprocess.run(["python3", os.path.join(LIB, "ship", "config_diff.py"),
                           config_path, config_path + ".origin"],
                          capture_output=True, text=True).stdout
    os.remove(config_path + ".origin")
    check("config-diff-typed", sorted(diff.splitlines()),
          ["merge\tnull\t(none)", "qa\ttrue\t1"])
    with open(config_path, "w") as fh:
        json.dump(dict(json.loads(kept or "{}"), ship="auto"), fh)
    # Origin moving the file on while it is edited here: both sides shown.
    other_config = os.path.join(other, ".sclaude", "config.json")
    os.makedirs(os.path.dirname(other_config), exist_ok=True)
    git("pull", "-q", "origin", "main", cwd=other)
    with open(other_config, "w") as fh:
        json.dump(dict(json.loads(kept or "{}"), ship="ask"), fh)
    git("add", "-f", ".sclaude/config.json", cwd=other)
    git("commit", "-q", "-m", "their config", cwd=other)
    git("push", "-q", "origin", "HEAD:main", cwd=other)
    out, _, _ = run_bash(stop, tmp)
    check_true("stop-shows-both-sides", "rc=0" in out and 'ship: "auto" · "ask"' in out)
    # Equal to origin's, though main is behind: the pull brings the rest.
    with open(config_path, "w") as fh:
        fh.write(open(other_config).read())
    out, _, _ = run_bash(stop, tmp)
    check("go-when-equal-to-origin", out.strip(), "rc=1")
    git("reset", "-q", "--hard", "HEAD~1", cwd=other)
    git("push", "-q", "-f", "origin", "HEAD:main", cwd=other)
    git("fetch", "-q", "origin", cwd=REPO)
    if kept is None:
        os.remove(config_path)
    else:
        with open(config_path, "w") as fh:
            fh.write(kept)

    # The pulls in the production blocks never merge: with pull.rebase=false
    # set somewhere a plain pull would make a merge commit and ship it.
    deploy_src = "".join(open(os.path.join(LIB, _m)).read() for _m in ("ship/deploy.sh", "ship/shipped.sh", "ship/vercel.sh", "ship/qa.sh", "ship/merge.sh", "ship/demo.sh"))
    check("prod-pulls-are-ff-only",
          re.findall(r'"git pull[^"]*"', deploy_src),
          ['"git pull --ff-only --autostash"'])
    # In remind_prod the stop comes after the rollback notes and before the
    # riders, whose fetch empties the range the notes read; it returns before
    # any production block; and main_unpushed fetches nothing.
    prod = deploy_src[deploy_src.index("remind_prod() {"):]
    notes = prod.index('rollback_remember_migrations "$wt"')
    stop_at = prod.index('prod_main_unready "$REPO" && unready=1')
    check_true("stop-after-notes-before-riders",
               notes < stop_at < prod.index('riders="$(prod_riders'))
    stop_at = prod.index('if [[ "$unready" -eq 1 ]]; then')
    check_true("stop-returns-before-the-blocks",
               "return 0" in prod[stop_at:prod.index("\n    fi", stop_at)]
               and prod.index("\n    fi", stop_at) < prod.index("run_block", stop_at))
    unpushed_src = deploy_src[deploy_src.index("main_unpushed() {"):]
    check("unpushed-no-fetch", "fetch" in unpushed_src[:unpushed_src.index("\n}")], False)
    # Asked once it is merged, and before the riders; the block says the answer.
    check_true("promote-asked-after-the-merge",
               prod.index('once_edge "$wt" merged ship') < prod.index('promote_note="$(promote_why "$wt")"') < notes)
    check_true("block-says-the-note",
               'note="$promote_note"' in prod and '"$prod_red${prod_note:-$note}"' in prod)
    # Nor does the promote's last line claim what it applied: the product's
    # tool says that; sclaude knows the command went through and where main is.
    out, _, _ = run_bash('REPO=%s; prod_promote_said' % REPO, tmp)
    check_true("promote-said-only-what-is-known",
               out.startswith("✓ the promote command went through; main at ")
               and "migrations" not in out)

    # --- worktree_dirt -------------------------------------------------------
    #
    # What the human is shown before the worktree is destroyed. The orchestrator's
    # own files must not appear there: the question has to mean "you are losing
    # work", not "the script left its rubbish".

    with open(os.path.join(REPO, "real.txt"), "w") as fh:
        fh.write("work\n")
    os.makedirs(os.path.join(REPO, ".sclaude/local/feature"), exist_ok=True)
    with open(os.path.join(REPO, ".sclaude/local/feature", "state.json"), "w") as fh:
        fh.write("{}\n")
    with open(os.path.join(REPO, ".vercelignore"), "w") as fh:
        fh.write(".env\n")

    out, _, _ = run_bash('worktree_dirt %s' % REPO, tmp)
    lines = [l for l in out.splitlines() if l.strip()]
    check_true("dirt-reports-real-work", any("real.txt" in l for l in lines))
    check("dirt-hides-the-feature-dir",
          any(".sclaude/local/feature" in l for l in lines), False)
    check("dirt-hides-vercelignore",
          any(".vercelignore" in l for l in lines), False)

    # A clean tree says nothing at all — that is what makes the caller's `if`
    # meaningful.
    os.remove(os.path.join(REPO, "real.txt"))
    out, _, _ = run_bash('worktree_dirt %s' % REPO, tmp)
    check("dirt-silent-when-clean", out.strip(), "")

    # A path that merely starts with a hidden one is not hidden: `.featurex` is
    # somebody's file, and swallowing it would hide real work.
    with open(os.path.join(REPO, ".featurex"), "w") as fh:
        fh.write("mine\n")
    out, _, _ = run_bash('worktree_dirt %s' % REPO, tmp)
    check_true("dirt-does-not-swallow-a-prefix-match", ".featurex" in out)
    os.remove(os.path.join(REPO, ".featurex"))

    # --- branch_has_migrations ----------------------------------------------
    #
    # Decides whether production is offered a db:promote. It compares against
    # origin/main, so a migration already in main is not this branch's.

    git("checkout", "-q", "-b", "feat/plain", cwd=REPO)
    with open(os.path.join(REPO, "code.ts"), "w") as fh:
        fh.write("x\n")
    git("add", "-A", cwd=REPO)
    git("commit", "-qm", "code only", cwd=REPO)
    _, _, rc = run_bash('branch_has_migrations %s' % REPO, tmp)
    check("migrations-false-without-any", rc != 0, True)

    with open(os.path.join(REPO, "supabase", "migrations", "0002_b.sql"), "w") as fh:
        fh.write("alter table t add column c int;\n")
    git("add", "-A", cwd=REPO)
    git("commit", "-qm", "a migration", cwd=REPO)
    _, _, rc = run_bash('REPO=%s; branch_has_migrations %s' % (REPO, REPO), tmp,
                        modules=("core/ui", "core/state", "core/project", "tree/worktree", "ship/deploy", "ship/shipped", "ship/vercel", "ship/qa", "ship/merge", "ship/demo", "core/scratch"))
    check("migrations-true-when-the-branch-adds-one", rc, 0)

    # Merged with a merge commit, the branch is on main and the range is empty:
    # the pull request's files answer, and silence is told apart from none.
    if shutil.which("jq"):
        listed = os.path.join(tmp, "files.json")
        state_path = os.path.join(REPO, ".sclaude/local/feature/state.json")

        def after_merge(call, files, pr_state="MERGED"):
            with open(_cfg(state_path), "w") as fh:
                json.dump({"pr": 7, "branch": "feat/plain"}, fh)
            with open(listed, "w") as fh:
                json.dump(files, fh)
            gh = 'jq -r "${@: -1}" "%s"' % listed if files is not None else "return 1"
            out, err, rc = run_bash(
                'REPO=%s; timeout() { shift; "$@"; }; gh_repo() { echo o/r; }; branch_pr_state() { echo %s; }; gh() { %s; }; %s'
                % (REPO, pr_state, gh, call), tmp,
                modules=("core/ui", "core/state", "core/project", "tree/worktree", "cycle/no_change",
                         "ship/shipped", "ship/rollback"))
            return (out + err).strip(), rc

        brought = [{"filename": "supabase/migrations/0002_b.sql", "status": "added"},
                   {"filename": "supabase/migrations/0001_a.sql", "status": "modified"},
                   {"filename": "supabase/migrations-old/1.sql", "status": "added"},
                   {"filename": "code.ts", "status": "added"}]
        has = "branch_has_migrations %s" % REPO
        kept_state = open(state_path).read()
        main_was = git("rev-parse", "origin/main", cwd=REPO).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", "HEAD", cwd=REPO)
        check("migrations-true-after-a-merge-commit", after_merge(has, brought)[1], 0)
        check("migrations-false-after-a-merge-without-any", after_merge(has, brought[2:])[1] != 0, True)
        check("migrations-unknown-when-the-files-are-silent", after_merge(has, None)[1], 2)
        check("migrations-unknown-when-github-is-silent", after_merge(has, None, "")[1], 2)
        check("migrations-true-when-the-state-alone-is-silent", after_merge(has, brought, "")[1], 0)
        check("migrations-false-while-the-pr-is-open", after_merge(has, brought, "OPEN")[1] != 0, True)
        check("rollback-note-after-a-merge-commit",
              after_merge("rollback_remember_migrations %s 7; state_get %s deploy.prod.migrations" % (REPO, state_path),
                          brought)[0], "supabase/migrations/0002_b.sql")
        git("update-ref", "refs/remotes/origin/main", main_was, cwd=REPO)
        with open(state_path, "w") as fh:
            fh.write(kept_state)
        # After a squash the range still lists what this tree holds; what was
        # pushed from elsewhere is in the pull request alone.
        elsewhere = brought[:1] + [{"filename": "supabase/migrations/0003_c.sql", "status": "added"}]
        check("migrations-of-the-pull-request-once-merged",
              after_merge("branch_migrations %s added" % REPO, elsewhere)[0].split(),
              ["supabase/migrations/0002_b.sql", "supabase/migrations/0003_c.sql"])
        with open(state_path, "w") as fh:
            fh.write(kept_state)
    else:
        print("skipped: no jq, so the migrations of a merged pull request are not tested")

    # --- what a rollback offers to reverse ----------------------------------
    #
    # By the two commits: the feature's migrations in the release that shipped
    # and not in the one production goes back to.
    hist = os.path.join(tmp, "hist")
    os.makedirs(os.path.join(hist, "supabase/migrations"))
    git("init", "-q", "-b", "main", cwd=hist)
    git("config", "user.email", "t@t", cwd=hist)
    git("config", "user.name", "T", cwd=hist)
    with open(_cfg(os.path.join(hist, ".sclaude/config.json")), "w") as fh:
        json.dump({"database": {"migrations": "supabase/migrations"}}, fh)

    def release(*names):
        for name in names:
            with open(os.path.join(hist, "supabase/migrations", name), "w") as fh:
                fh.write("create table t%s (id int);\n-- down:\n-- drop table t%s;\n" % (name[:4], name[:4]))
        git("add", "-A", ".sclaude/config.json", "supabase", cwd=hist)
        git("commit", "-q", "--allow-empty", "-m", "release", cwd=hist)
        return git("rev-parse", "HEAD", cwd=hist).stdout.strip()

    before, first, second, third = release("0001_a.sql"), release("0002_b.sql"), release(), release("0003_c.sql")
    tree = os.path.join(tmp, "hist-tree")
    git("worktree", "add", "-q", "--detach", tree, before, cwd=hist)
    hist_state = _cfg(os.path.join(tree, ".sclaude/local/feature/state.json"))
    m2, m3 = "supabase/migrations/0002_b.sql", "supabase/migrations/0003_c.sql"

    def rolled(call, recorded, shipped, target, pr_lists=None):
        with open(hist_state, "w") as fh:
            json.dump({"pr": 9, "branch": "feat/x", "issue": 1,
                       "deploy": {"prod": {"migrations": recorded, "sha": shipped, "pr": 9}},
                       "rollback": {"prod": {"url": "https://old", "sha": target}}}, fh)
        said = "printf '%s\\n' " + " ".join(pr_lists) if pr_lists else ("return 1" if pr_lists is None else ":")
        out, err, _ = run_bash(
            'REPO=%s; LIB=%s; SELF=sclaude; pr_files() { %s; }; rollback_vercel() { :; }; rollback_keep_log() { :; }\n'
            'prod_turn_lost() { return 1; }; prod_turn_used() { :; }; history_add() { :; }; ask() { printf -v "$2" n; }; is_yes() { [[ "$1" == y ]]; }; is_no() { [[ "$1" == n ]]; }\n%s'
            % (hist, LIB, said, call), tmp,
            modules=("core/ui", "core/state", "core/project", "tree/worktree", "ship/shipped", "ship/rollback"))
        return out + err

    offers = "rollback_migrations_list %s" % tree
    check("rollback-leaves-what-the-earlier-release-stands-on", rolled(offers, m2, second, first).split(), [])
    check("rollback-takes-what-an-unshipped-release-left", rolled(offers, m2, second, before).split(), [m2])
    check("rollback-takes-both-releases-back-to-before-them",
          rolled(offers, m2 + " " + m3, third, before).split(), [m3, m2])
    check("rollback-leaves-out-what-never-shipped", rolled(offers, m2 + " " + m3, second, before).split(), [m2])
    check("rollback-note-adds-to-the-record",
          rolled("rollback_remember_migrations %s 9; state_get %s deploy.prod.migrations" % (tree, hist_state),
                 m2, third, before, [m3]).split(), [m2, m3])
    # The tree stands before 0002 and never held it: the block is read as shipped.
    check_true("rollback-reads-the-file-as-shipped", '"destructive"' in rolled("echo %s | rollback_classified %s" % (m2, tree), m2, second, before))

    # The whole rollback, and its answer on the schema.
    whole = 'rollback_prod "%s" x --auto; echo "RC $? DB $(state_get "%s" rollback.db.status)"' % (tree, hist_state)
    check_true("rollback-of-a-second-release-offers-nothing", "RC 0 DB none" in rolled(whole, m2, second, first))
    check_true("rollback-of-the-first-release-asks", "RC 0 DB declined" in rolled(whole, m2, first, before))
    said = rolled(whole, m3, third, before)
    check_true("rollback-names-what-rode-along", m2 in said and "drop table t0003" in said and "drop table t0002" not in said)
    said = rolled(whole, None, second, before)
    check_true("rollback-of-nothing-noted-says-what-stays", "RC 0 DB ahead" in said and m2 in said)
    check_true("rollback-to-an-unknown-commit-offers-nothing", "RC 0 DB unknown" in rolled(whole, m2, second, None))
    check_true("rollback-to-the-live-release-refuses", "RC 1" in rolled(whole, m2, first, first))

    # Another feature's release on top, recorded by a ship that was not made.
    check_true("rollback-to-a-later-release-refuses", "RC 1" in rolled(whole, m2, first, third))
    # GitHub silent at the ship, and answering now.
    check_true("rollback-asks-github-of-what-nobody-noted", "DB declined" in rolled(whole, None, second, before, [m2]))
    # What took something away and stays applied is a hazard, its block
    # runnable or not; the feature's own is one only when it cannot be run.
    with open(os.path.join(hist, "supabase/migrations/0006_f.sql"), "w") as fh:
        fh.write("alter table t0001 drop column id;\n-- down:\n-- alter table t0001 add column id int;\n")
    dropped = release()
    hazard = 'rollback_forward_hazard %s; echo "HAZARD $?"' % tree
    m6 = "supabase/migrations/0006_f.sql"
    check_true("hazard-of-a-rider-that-stays", "HAZARD 0" in rolled(hazard, None, dropped, third))
    check_true("no-hazard-of-ones-own-that-can-go-back", "HAZARD 1" in rolled(hazard, m6, dropped, third))

    drops_on = ""
    for name, sql in (("0007_g.sql", "alter table t0002 drop column id;\n"), ("0008_h.sql", "create table h (id int);\n")):
        with open(os.path.join(hist, "supabase/migrations", name), "w") as fh:
            fh.write(sql)
        adds_on = release()
        drops_on = drops_on or adds_on
    m7, m8 = "supabase/migrations/0007_g.sql", "supabase/migrations/0008_h.sql"
    check_true("hazard-of-ones-own-with-no-way-back", "HAZARD 0" in rolled(hazard, m7, drops_on, dropped))
    check_true("hazard-of-a-set-not-all-reversible", "HAZARD 0" in rolled(hazard, " ".join((m6, m7, m8)), adds_on, third))
    check_true("no-hazard-of-what-only-adds", "HAZARD 1" in rolled(hazard, m8, adds_on, drops_on))

    # More SQL than an environment variable holds, and a line separator in it.
    with open(os.path.join(hist, "supabase/migrations/0009_i.sql"), "w", encoding="utf-8") as fh:
        fh.write("create table i (id int);\n-- down:\n-- drop table i;\u2028\n" + "-- delete from i where id = 1;\n" * 8000)
    m9 = "supabase/migrations/0009_i.sql"
    check_true("hazard-through-a-long-down-block", "HAZARD 0" in rolled(hazard, m7 + " " + m9, release(), dropped))
    # Nobody noted the feature's own, which can go back: GitHub is asked before
    # a question is made of it.
    check_true("no-question-over-ones-own-unnoted",
               "Roll the code back anyway" not in rolled(
                   'ask() { echo "$1"; printf -v "$2" n; }; ' + whole, None, dropped, third, [m6]))

    # A folder for each migration, every file by the same name.
    nested = release()
    for name in ("0004_d", "0005_e"):
        os.makedirs(os.path.join(hist, "supabase/migrations", name))
        nested = release(name + "/migration.sql")
    m45 = ["supabase/migrations/0005_e/migration.sql", "supabase/migrations/0004_d/migration.sql"]
    said = rolled("rollback_migrations_list %s | rollback_classified %s" % (tree, tree), " ".join(m45), nested, third)
    check_true("rollback-reads-each-folder-of-its-own", "t0004" in said and "t0005" in said
               and '"file": "0004_d", "version": "0004"' in said)

    # --- preview_apply_migrations -------------------------------------------
    #
    # Runs the project's apply from the tree, and never stops the preview: the
    # database is shared, so a refusal there may be another branch's doing.
    alarm_fn = 'alarm() { echo "$*" >&2; }\n'
    cfg = os.path.join(REPO, ".sclaude/config.json")
    with open(cfg) as fh:
        plain_cfg = fh.read()

    def with_apply(cmd):
        data = json.loads(plain_cfg)
        if cmd is not None:
            data["database"]["applyPreview"] = cmd
        with open(cfg, "w") as fh:
            json.dump(data, fh)

    with_apply(None)
    _, err, rc = run_bash(alarm_fn + 'REPO=%s; preview_apply_migrations %s' % (REPO, REPO), tmp)
    check("apply-without-a-command-does-not-stop-the-preview", rc, 0)
    check_true("apply-without-a-command-says-so", "no applyPreview" in err)

    where = os.path.join(tmp, "applied-from")
    with_apply("pwd > %s" % where)
    _, _, rc = run_bash(alarm_fn + 'REPO=%s; preview_apply_migrations %s' % (REPO, REPO), tmp)
    check("apply-runs-the-command", rc, 0)
    with open(where) as fh:
        check("apply-runs-in-the-tree", os.path.realpath(fh.read().strip()),
              os.path.realpath(REPO))

    with_apply("false")
    _, err, rc = run_bash(alarm_fn + 'REPO=%s; preview_apply_migrations %s' % (REPO, REPO), tmp)
    check("a-failed-apply-is-reported", rc, 1)
    check_true("a-failed-apply-says-the-preview-goes-anyway", "deployed anyway" in err)
    with open(cfg, "w") as fh:
        fh.write(plain_cfg)

    # A project that does not say where migrations live has none as far as the
    # cycle is concerned: no promote is offered and no rollback looks for down
    # blocks. Silence is the answer rather than a guessed directory, which would
    # be this one product's layout applied to somebody else's repository.
    os.rename(os.path.join(REPO, ".sclaude/config.json"),
              os.path.join(REPO, ".sclaude/config.json.off"))
    _, _, rc = run_bash('REPO=%s; branch_has_migrations %s' % (REPO, REPO), tmp,
                        modules=("core/ui", "core/state", "core/project", "tree/worktree", "ship/deploy", "ship/shipped", "ship/vercel", "ship/qa", "ship/merge", "ship/demo", "core/scratch"))
    check("migrations-false-without-a-config", rc != 0, True)
    os.rename(os.path.join(REPO, ".sclaude/config.json.off"),
              os.path.join(REPO, ".sclaude/config.json"))

    # A migration that is already in main is not the branch's — otherwise every
    # feature would be offered a promote for somebody else's work.
    git("checkout", "-q", "main", cwd=REPO)
    _, _, rc = run_bash('branch_has_migrations %s' % REPO, tmp)
    check("migrations-false-on-main-itself", rc != 0, True)

    # --- vercel_project_flag -------------------------------------------------
    #
    # Empty once already, and a `vercel` without it created a second project on
    # hosting that had to be deleted by hand.

    os.makedirs(os.path.join(REPO, ".vercel"), exist_ok=True)
    with open(os.path.join(REPO, ".vercel", "project.json"), "w") as fh:
        json.dump({"projectId": "x", "projectName": "agora"}, fh)
    out, _, _ = run_bash('REPO=%s; vercel_project_flag' % REPO, tmp)
    check("project-flag-from-the-link", out, " --project agora")

    # Nothing readable means nothing printed rather than a broken flag: a
    # ` --project ` with no name would make vercel fail on a flag instead of
    # deploying.
    with open(os.path.join(REPO, ".vercel", "project.json"), "w") as fh:
        fh.write("{not json")
    out, _, _ = run_bash('REPO=%s; vercel_project_flag' % REPO, tmp)
    check("project-flag-empty-when-unreadable", out, "")

    os.remove(os.path.join(REPO, ".vercel", "project.json"))
    out, _, _ = run_bash('REPO=%s; vercel_project_flag' % REPO, tmp)
    check("project-flag-empty-without-a-link", out, "")

    # An apostrophe in the path is why this reads the file through an argument
    # rather than through the source. The check is that it survives at all.
    odd = os.path.join(tmp, "it's")
    os.makedirs(os.path.join(odd, ".vercel"))
    with open(os.path.join(odd, ".vercel", "project.json"), "w") as fh:
        json.dump({"projectName": "agora"}, fh)
    out, _, _ = run_bash('REPO="%s"; vercel_project_flag' % odd, tmp)
    check("project-flag-survives-an-apostrophe", out, " --project agora")

    # --- dev_cwd -------------------------------------------------------------
    #
    # Which tree a running server belongs to. The port is shared, so this is what
    # decides whether the human is told "another feature's server is on 3000".

    sleeper = subprocess.Popen(["sleep", "20"], cwd=REPO)
    try:
        out, _, _ = run_bash('dev_cwd %d' % sleeper.pid, tmp)
        check("dev-cwd-names-the-directory", out.strip(), os.path.realpath(REPO))
    finally:
        sleeper.kill()
        sleeper.wait()

    # A pid that is gone answers nothing rather than guessing, and an empty
    # argument is refused: `readlink /proc//cwd` would otherwise resolve to
    # something.
    out, _, rc = run_bash('dev_cwd 999999', tmp)
    check("dev-cwd-silent-for-a-dead-pid", out.strip(), "")
    out, _, rc = run_bash('dev_cwd ""', tmp)
    check("dev-cwd-refuses-an-empty-pid", rc != 0, True)

    # --- the rollback's own silent failures ----------------------------------
    #
    # Three findings from a review of this work, each the same shape as the bugs
    # the bench above exists for: nothing failed, and the wrong thing was
    # reported.

    rollback_src = open(os.path.join(LIB, "ship", "rollback.sh"), encoding="utf-8").read()

    # A failed psql was reported as a successful schema revert. `rc=1` is itself
    # a command, so it resets PIPESTATUS to (0), and `${PIPESTATUS[0]:-$rc}`
    # found a set, non-empty zero and never fell back. The `partial` branch was
    # unreachable: production was half-reverted, the operator was told it was
    # back, `reverted` went into the incident and the metrics, and the schema
    # dump ran against a half-reverted database.
    # Read as code: the fix leaves a comment quoting the broken line verbatim,
    # which is what makes it useful to the next reader — and a plain substring
    # search would find the explanation and call the bug present.
    def code_lines(text):
        return [ln for ln in text.splitlines() if not ln.strip().startswith("#")]

    check_true("psql-status-is-not-read-from-PIPESTATUS",
               not any("PIPESTATUS[0]:-$rc" in ln for ln in code_lines(rollback_src)))
    check_true("psql-status-is-rc",
               re.search(r'-f "\$sql"(?:.|\n){0,200}?if \[\[ "\$rc" -eq 0 \]\]',
                         rollback_src) is not None)

    # The shape itself, run for real: this is what made the bug invisible.
    out, _, _ = run_bash(
        'if (exit 3) | sed "s/^/  /"; then rc=0; else rc=1; fi\n'
        'echo "rc=$rc pipestatus=${PIPESTATUS[0]}"', tmp, modules=())
    check("assignment-resets-pipestatus", out.strip(), "rc=1 pipestatus=0")

    # The confirmation run must tell "could not run" from "red". Every other
    # caller in the cycle does; this one reported a suite that never ran as
    # production still being broken, and paged somebody about it.
    # Inside the function, not merely somewhere in the file: the first version
    # of this check searched the whole source, and a mutation that deleted the
    # guard from rollback_confirm still passed on another function's copy. A
    # test that greps the file for a defence is a test that cannot tell where
    # the defence is.
    confirm_body = rollback_src[rollback_src.index("rollback_confirm() {"):]
    confirm_body = confirm_body[:confirm_body.index("\n}")]
    check_true("confirmation-separates-could-not-run",
               '"$rc" -eq 2' in confirm_body)
    check_true("confirmation-does-not-page-on-could-not-run",
               '"$rc" -eq 2' in confirm_body
               and confirm_body.index('"$rc" -eq 2') < confirm_body.index("notify_feature"))

    # The status is what decides, as the function's own comment always
    # claimed. Throwing it away meant a rollback that landed after `--timeout`
    # expired was reported as a failure — and then nothing downstream ran: no
    # confirmation, no incident, no rewind, and no mark to stop the next pass
    # skipping the fix. Its success sentence, or production serving the
    # target, says it landed; tests/regression.py plays each answer.
    check_true("poll-result-decides",
               "was rolled back to ${url#https://}" in rollback_src
               and '"$live" != "$url"' in rollback_src)

    # The typed command gates on having shipped, as the action list does.
    sclaude_src = open(os.path.join(LIB, "commands", "feature_commands.sh"), encoding="utf-8").read()
    cmd_body = sclaude_src[sclaude_src.index("cmd_rollback() {"):]
    cmd_body = cmd_body[:cmd_body.index("\n}")]
    # Code only, again — and this one earned the rule a third time. The comment
    # explaining the gate names `deploy.prod.sha`, so a mutation that deleted
    # the gate itself left the string behind and the check passed. Three
    # findings in this bench have now had the same shape: a test that reads
    # prose is a test that cannot see the code go.
    cmd_code = "\n".join(code_lines(cmd_body))
    check_true("cmd-rollback-gates-on-a-shipped-feature",
               "deploy.prod.sha" in cmd_code)
    check_true("cmd-rollback-gates-before-acting",
               "deploy.prod.sha" in cmd_code
               and cmd_code.index("deploy.prod.sha") < cmd_code.index("rollback_prod"))

finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish()
