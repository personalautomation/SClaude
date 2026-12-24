#!/usr/bin/env python3
#
# Step 4 without work to do: a clean review opens no session, and an unchanged
# tree is not tested twice.
#
# Two decisions, each with a cheap way to be wrong:
#
#   * review_state (pr_context.py) says whether the automatic review left
#     anything to answer. A wrong "clean" skips the only look at review
#     comments the cycle has, so every doubt must answer something else.
#
#   * regression_gate skips the local run when the verdict names the tree
#     still in the worktree. A wrong skip calls untested code green, so any
#     change — a commit, an uncommitted edit — must run the suite.
#
# Run it with: python3 tests/review-skip.py
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


def git(*args, cwd):
    return subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True,
                          text=True, check=False).stdout.strip()


# Its imports of its neighbours (local_review), as when it runs as a script.
sys.path.insert(0, os.path.join(LIB, "review"))
spec = importlib.util.spec_from_file_location("pr_context",
                                              os.path.join(LIB, "review", "pr_context.py"))
pr_context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_context)

# The review job as the myapp workflow names it: "Review" without "Claude",
# which only its workflow name supplies.
REVIEW_JOB = "Review — delta, whole PR once all fixed (Opus)"

tmp = tempfile.mkdtemp()
try:
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git("init", "-q", "-b", "main", cwd=repo)
    git("config", "user.email", "t@t", cwd=repo)
    git("config", "user.name", "T", cwd=repo)
    with open(os.path.join(repo, "a.txt"), "w") as fh:
        fh.write("a\n")
    git("add", "-A", cwd=repo)
    git("commit", "-qm", "first", cwd=repo)
    head = git("rev-parse", "HEAD", cwd=repo)

    bot = {"type": "Bot", "login": "claude[bot]"}
    person = {"type": "User", "login": "ilia"}
    green = [{"name": "checks", "status": "COMPLETED", "conclusion": "SUCCESS"},
             {"name": REVIEW_JOB, "workflowName": "Claude Code Review", "status": "COMPLETED", "conclusion": "SUCCESS"},
             {"name": pr_context.FINDINGS_CHECK, "status": "COMPLETED", "conclusion": "SUCCESS"}]

    def world(**over):
        w = {
            "head": head,
            "rollup": green,
            "findings": [{"name": pr_context.FINDINGS_CHECK, "status": "completed",
                          "conclusion": "success", "external_id": "reviewed"}],
            "comments": [{"user": bot, "body": "## Code review\n\nNo issues found."}],
            "inline": [],
            "reviews": [],
        }
        w.update(over)
        return w

    def state(w):
        def fake(args, cwd=None):
            if args[:2] == ["pr", "view"]:
                return {"headRefOid": w["head"], "statusCheckRollup": w["rollup"]}
            path = (args[1] if args[0] == "api" else "").split("?")[0]
            if "check-runs" in path:
                return {"check_runs": w["findings"]}
            # A list is read whole only with --paginate --slurp, which
            # answers with its pages; the first one holds a lone item, so
            # one read past it is what tells a person spoke.
            if "--paginate" not in args or "--slurp" not in args:
                return None
            for end, key in (("/issues/7/comments", "comments"),
                             ("/pulls/7/comments", "inline"),
                             ("/pulls/7/reviews", "reviews")):
                if path.endswith(end):
                    rows = w[key]
                    return [rows[:1], rows[1:]] if len(rows) > 1 else [rows]
            return None
        pr_context.gh_json = fake
        return pr_context.review_state(repo, "7", "o/r")

    # --- clean: the one case that skips the session -------------------------
    check("clean", state(world()), "clean")
    # The bot's own summary and its resolved findings are not a request.
    check("bot-inline-is-the-findings-check",
          state(world(inline=[{"user": bot, "body": "fixed now"}])), "clean")
    check("empty-person-approval-is-clean",
          state(world(reviews=[{"user": person, "state": "APPROVED", "body": ""}])),
          "clean")

    # The workflow posts the verdict as a commit status as well, which the
    # rollup names by `context`. It is the findings check, judged by its run
    # below, and not a red build: here the run says green, so it is clean.
    check("findings-status-is-the-findings-check",
          state(world(rollup=green + [{"context": pr_context.FINDINGS_CHECK,
                                       "state": "FAILURE"}])), "clean")

    # --- dirty: something to answer ------------------------------------------
    check("open-finding", state(world(findings=[{
        "name": pr_context.FINDINGS_CHECK, "status": "completed",
        "conclusion": "failure", "external_id": "reviewed"}])), "dirty")
    check("red-check", state(world(rollup=[dict(green[0], conclusion="FAILURE")]
                                   + green[1:])), "dirty")
    check("person-comment-second-page",
          state(world(comments=[{"user": bot, "body": "## Code review\n\nNo issues found."},
                                {"user": person, "body": "why?"}])), "dirty")
    check("person-comment", state(world(comments=[{"user": person, "body": "why?"}])),
          "dirty")
    check("person-inline", state(world(inline=[{"user": person, "body": "nit"}])),
          "dirty")
    check("changes-requested",
          state(world(reviews=[{"user": person, "state": "CHANGES_REQUESTED",
                                "body": ""}])), "dirty")
    check("review-with-words",
          state(world(reviews=[{"user": person, "state": "COMMENTED",
                                "body": "one thing"}])), "dirty")

    # --- pending: ask again ---------------------------------------------------
    check("no-checks-yet", state(world(rollup=[])), "pending")
    check("running", state(world(rollup=[dict(green[1], status="IN_PROGRESS",
                                              conclusion="")])), "pending")
    check("findings-not-written-yet",
          state(world(findings=[], rollup=green[:2])), "pending")

    # --- unknown: open the session as before ---------------------------------
    check("head-not-pushed", state(world(head="0" * 40)), "unknown")
    check("no-review-workflow", state(world(findings=[], rollup=green[:1])), "unknown")
    # "Preview" contains the letters of "review"; it is not a review check.
    check("preview-check-is-not-a-review",
          state(world(findings=[], rollup=[green[0], {
              "name": "Vercel Preview Comments", "status": "COMPLETED",
              "conclusion": "SUCCESS"}])), "unknown")
    # A repository with no checks at all: pending only just after the push.
    saved = pr_context.recent
    pr_context.recent = lambda created, cwd: False
    check("no-checks-ever", state(world(rollup=[])), "unknown")
    pr_context.recent = saved
    # The workflow-validation skip: green in seconds, nothing read. Nothing for
    # a session to answer either — unless a person said something.
    skipped = [{"name": pr_context.FINDINGS_CHECK, "status": "completed",
                "conclusion": "success", "external_id": "not-reviewed"}]
    check("review-did-not-run", state(world(findings=skipped)), "unreviewed")
    check("review-did-not-run-person-spoke",
          state(world(findings=skipped, comments=[{"user": person, "body": "why?"}])),
          "dirty")
    check("review-no-mark", state(world(findings=[dict(skipped[0], external_id="")])),
          "unknown")
    # Skipped by the `no-review` label, as a project whose review is not
    # GitHub's has it: the review job is SKIPPED and no findings check comes.
    # Not "pending" — that waited the whole REVIEW_WAIT_MAX for nothing.
    labelled = [green[0], dict(green[1], conclusion="SKIPPED")]
    check("review-skipped-by-label", state(world(findings=[], rollup=labelled)),
          "unreviewed: label")
    check("review-skipped-by-label-person-spoke",
          state(world(findings=[], rollup=labelled,
                      comments=[{"user": person, "body": "why?"}])), "dirty")
    # Reviewed on this machine: GitHub Actions does not count at all, since
    # the mode exists for when its minutes ran out and every workflow fails
    # at once. Its checks are dropped as the pull request is read, and with
    # nothing else to wait for the people's word decides.
    actions_red = [dict(green[0], workflowName="Checks", conclusion="FAILURE"),
                   dict(green[1], conclusion="FAILURE"),
                   {"context": pr_context.FINDINGS_CHECK, "state": "FAILURE"}]
    check("without-actions", pr_context.without_actions(
        actions_red + [{"name": "Vercel", "status": "COMPLETED", "conclusion": "SUCCESS"}]),
        [{"name": "Vercel", "status": "COMPLETED", "conclusion": "SUCCESS"}])
    saved_mode, saved_recent = pr_context.review_mode, pr_context.recent
    pr_context.review_mode = lambda cwd: "local"
    # Long after the push: an empty list is "no checks", not "not yet".
    pr_context.recent = lambda created, cwd: False
    check("local-no-checks-is-unreviewed", state(world(findings=[], rollup=[])), "unreviewed")
    check("local-person-spoke", state(world(findings=[], rollup=[],
                                            comments=[{"user": person, "body": "why?"}])),
          "dirty")
    check("local-other-check-red", state(world(findings=[], rollup=[
        {"name": "Vercel", "status": "COMPLETED", "conclusion": "FAILURE"}])), "dirty")
    # Its findings and replies go out under the person's account, signed: they
    # are the review's words, not the person's. A thread still open is caught
    # by the threads, not here.
    signed = {"user": person, "body": "**x**\n\n%s · abc</sub>" % pr_context.LOCAL_SIGNATURE}
    check("local-signed-not-a-person", state(world(findings=[], rollup=[], inline=[signed])),
          "unreviewed")
    # A person's quote-reply carries the signature above their own words: it
    # is theirs.
    quoted = {"user": person, "body": "> **x**\n> %s · abc</sub>\n\nplease also do y"
              % pr_context.LOCAL_SIGNATURE}
    check("local-quote-reply-is-a-person", state(world(findings=[], rollup=[], inline=[quoted])),
          "dirty")
    # Just after a push even a project reviewed here waits for the checks
    # that are not Actions' — a deployment registers seconds later.
    pr_context.recent = lambda created, cwd: True
    check("local-just-pushed-waits", state(world(findings=[], rollup=[])), "pending")
    pr_context.recent = saved_recent
    pr_context.review_mode = saved_mode
    check("review-skipped-by-label-red-check",
          state(world(findings=[], rollup=[dict(green[0], conclusion="FAILURE"),
                                           labelled[1]])), "dirty")

    # A finding outside the diff is a comment, and so is what answers it:
    # neither is somebody speaking. Their "Still open:" is, and so is an
    # answer to an ordinary comment.
    link = "https://github.com/o/r/pull/7#issuecomment-%d"
    found = {"user": person, "html_url": link % 10,
             "body": "`a.py:1` %s — **x**\n\ny" % pr_context.NOT_IN_DIFF}
    left = {"user": person, "html_url": link % 11, "author_association": "OWNER", "body": "Left as it is: fine — " + link % 10}
    check("answered-finding-is-no-talk", state(world(comments=[found, left])), "clean")
    check("a-persons-still-open-is-talk", state(world(comments=[found, left, {
        "user": person, "html_url": link % 12, "body": "Still open: it crashes " + link % 10}])), "dirty")
    check("an-outsiders-answer-is-talk", state(world(comments=[
        found, left, dict(left, author_association="NONE", html_url=link % 13)])), "dirty")
    check("an-answer-to-a-comment-is-talk", state(world(comments=[left])), "dirty")

    # --- a review that did not finish ----------------------------------------
    # Red and marked "not-reviewed", its title saying so (UNFINISHED_TITLE),
    # with no thread open: nothing for a session — the gate runs it again. An
    # open thread or a person's word is still something to answer, and a red
    # check without the phrase stays what it was.
    unfinished = [{"name": pr_context.FINDINGS_CHECK, "status": "completed",
                   "conclusion": "failure", "external_id": "not-reviewed",
                   "output": {"title": "The %s; this commit is not marked reviewed"
                              % pr_context.UNFINISHED_TITLE, "summary": ""}}]
    red_rollup = green[:2] + [dict(green[2], conclusion="FAILURE")]
    saved_threads = pr_context.open_threads
    thread = {"url": "https://example.test/thread#discussion_r1"}
    pr_context.open_threads = lambda cwd, pr, repo, nodes=None: ([], None)
    check("unfinished", state(world(findings=unfinished, rollup=red_rollup)), "unfinished")
    check("unfinished-person-spoke",
          state(world(findings=unfinished, rollup=red_rollup,
                      comments=[{"user": person, "body": "why?"}])), "dirty")
    check("unfinished-other-red", state(world(
        findings=unfinished, rollup=[dict(green[0], conclusion="FAILURE")] + red_rollup[1:])), "dirty")
    check("red-without-the-phrase", state(world(
        findings=[dict(unfinished[0], output={"title": "something else"})], rollup=red_rollup)), "dirty")
    check("unfinished-but-reviewed-is-not", pr_context.review_unfinished(
        dict(unfinished[0], external_id="reviewed")), False)
    # The run the gate starts again: the pull request's own, unless it was
    # skipped — GitHub would skip it again, label and all.
    job = {"name": "Claude review", "workflowName": "Claude review", "conclusion": "SUCCESS",
           "detailsUrl": "https://github.com/o/r/actions/runs/41/job/5"}
    saved_view = pr_context.pr_view
    for tag, conclusion, want in (("named", "SUCCESS", "41"), ("cancelled", "CANCELLED", "41"),
                                  ("skipped", "SKIPPED", "")):
        pr_context.pr_view = lambda *a: {"statusCheckRollup": [dict(job, conclusion=conclusion)]}
        check("rerun-%s" % tag, pr_context.review_run_id(repo, "7"), want)
    pr_context.pr_view = saved_view
    pr_context.open_threads = lambda cwd, pr, repo, nodes=None: ([thread], None)
    check("unfinished-thread-open", state(world(findings=unfinished, rollup=red_rollup)), "dirty")
    # Only a thread the person kept: no session either — it would find
    # nothing to fix; the way in treats it as a clean one does.
    saved_split = pr_context.split_yours
    pr_context.split_yours = lambda cwd, ts: (list(ts), [])
    check("unfinished-only-yours", state(world(findings=unfinished, rollup=red_rollup)), "unfinished")
    pr_context.split_yours = saved_split
    pr_context.open_threads = lambda cwd, pr, repo, nodes=None: (None, None)
    check("unfinished-threads-unread", state(world(findings=unfinished, rollup=red_rollup)), "dirty")

    # The way out asks the same: close_state, with what it reads stubbed.
    def close(rollup, findings, threads=(), mine=()):
        saved = {k: getattr(pr_context, k) for k in (
            "pr_view", "unpushed", "behind_head", "review_finished", "findings_run", "review_mode",
            "split_yours")}
        pr_context.split_yours = lambda cwd, ts: (list(mine), list(ts))
        pr_context.pr_view = lambda cwd, pr, fields: {
            "headRefOid": head, "statusCheckRollup": rollup, "state": "OPEN", "createdAt": ""}
        pr_context.unpushed = lambda cwd, view: 0
        pr_context.behind_head = lambda cwd, h: False
        pr_context.review_finished = lambda *a: True
        pr_context.findings_run = lambda cwd, repo, h: findings[0] if findings else {}
        pr_context.review_mode = lambda cwd: "github"
        pr_context.open_threads = lambda cwd, pr, repo, nodes=None: (list(threads), None)
        try:
            return pr_context.close_state(repo, "7", "o/r")
        finally:
            for k, v in saved.items():
                setattr(pr_context, k, v)

    check("close-unfinished", close(red_rollup, unfinished), "unfinished")
    check("close-unfinished-thread-open", close(red_rollup, unfinished, [thread]).startswith("open:"), True)
    check("close-unfinished-other-red", close(
        [dict(green[0], conclusion="FAILURE")] + red_rollup[1:], unfinished).startswith("open:"), True)
    check("close-red-without-the-phrase", close(
        red_rollup, [dict(unfinished[0], output={"title": "x"})]).startswith("open:"), True)
    # A thread the person kept waits for their hand first: not hidden behind
    # the question about going on unreviewed.
    check("close-unfinished-yours-first", close(red_rollup, unfinished, mine=[thread]), "yours: 1")

    # A skipped review is green in the rollup, and the way out once read it as
    # `ok`: the step closed on a head nobody reviewed, the history saying the
    # review workflow had answered. Skipped by the label (no findings check)
    # or by the workflow's own green `not-reviewed`, unread here:
    # `unreviewed`; read by a pass here: the pass's threads decide. A red
    # `not-reviewed` (capped, unfinished) is no skip, and its red explained
    # away is `ok`.
    # A repository with no review workflow at all: no review check on the
    # head or its earlier commits, and no active workflow named a review.
    # Read as `ok` the step closed as a clean review and the pull request was
    # merged unread; on the way in it opened a session with nothing to do.
    def no_flow(fn, flows, fresh=False):
        names = ("reviewed_before", "gh_list", "review_mode", "recent")
        saved = {k: getattr(pr_context, k) for k in names}
        pr_context.reviewed_before = lambda cwd, pr, repo: (False, False)
        pr_context.gh_list = lambda path, cwd=None, key=None: (
            flows if path.endswith("/actions/workflows") else saved["gh_list"](path, cwd, key))
        pr_context.review_mode = lambda cwd: "github"
        pr_context.recent = lambda created, cwd: fresh
        try:
            return fn()
        finally:
            for k, v in saved.items():
                setattr(pr_context, k, v)
    ci_only = [green[0]]
    ci_flow = [{"name": "Checks", "state": "active"}]
    review_flow = ci_flow + [{"name": "Claude Code Review", "state": "active"}]
    check("close-no-review-workflow", no_flow(lambda: close(ci_only, []), ci_flow),
          "unreviewed: no workflow")
    check("close-review-workflow-not-yet-on-the-head",
          no_flow(lambda: close(ci_only, []), review_flow), "ok")
    check("close-workflows-unread-is-no-verdict", no_flow(lambda: close(ci_only, []), None), "ok")
    check("state-no-review-workflow",
          no_flow(lambda: state(world(rollup=ci_only, findings=[])), ci_flow), "unreviewed: no workflow")
    check("state-review-workflow-not-yet-on-the-head",
          no_flow(lambda: state(world(rollup=ci_only, findings=[])), review_flow), "unknown")
    # No checks at all — no CI either — is the plainest case of it.
    check("close-no-checks-at-all", no_flow(lambda: close([], []), []), "unreviewed: no workflow")
    check("close-no-checks-but-a-thread-open",
          no_flow(lambda: close([], [], [thread]), []).startswith("open:"), True)
    check("state-no-checks-at-all",
          no_flow(lambda: state(world(rollup=[], findings=[])), []), "unreviewed: no workflow")
    # Just after a push the review's check may not be registered yet.
    check("close-within-the-grace-waits",
          no_flow(lambda: close(ci_only, []), ci_flow, fresh=True), "pending")
    check("state-within-the-grace-waits",
          no_flow(lambda: state(world(rollup=ci_only, findings=[])), ci_flow, fresh=True), "pending")
    # What people said still counts with no checks at all.
    check("state-no-checks-but-a-person-spoke",
          no_flow(lambda: state(world(rollup=[], findings=[],
                                      comments=[{"user": person, "body": "please change x"}])), []),
          "dirty")
    # The @claude mention workflow reviews nothing.
    check("close-mention-workflow-is-no-review",
          no_flow(lambda: close(ci_only, []),
                  ci_flow + [{"name": "Claude Code", "path": ".github/workflows/claude.yml", "state": "active"}]),
          "unreviewed: no workflow")
    # A head a pass here read is reviewed, on the way in as on the way out.
    saved_read = pr_context.read_here
    pr_context.read_here = lambda cwd, pr, h: True
    try:
        check("state-no-workflow-read-here", no_flow(lambda: state(world(rollup=ci_only, findings=[])), ci_flow),
              "clean")
        check("close-no-workflow-read-here", no_flow(lambda: close(ci_only, []), ci_flow), "ok")
    finally:
        pr_context.read_here = saved_read
    # A review workflow named without the word, known by its file.
    for name, path in (("AI check", ".github/workflows/claude-code-review.yml"),
                       ("AI check", ".github/workflows/pr_review.yml")):
        check("close-review-workflow-known-as-%s" % os.path.basename(path),
              no_flow(lambda: close(ci_only, []),
                      ci_flow + [{"name": name, "path": path, "state": "active"}]), "ok")
    check("close-skipped-by-label", close(labelled, []), "unreviewed: label")
    check("close-skipped-not-reviewed-mark", close(green, skipped), "unreviewed")
    saved_explained = pr_context.findings_explained
    pr_context.findings_explained = lambda *a, **k: True
    try:
        check("close-red-not-reviewed-explained-is-no-skip",
              close(red_rollup, [dict(skipped[0], conclusion="failure")]), "ok")
    finally:
        pr_context.findings_explained = saved_explained
    check("label-skip", (pr_context.label_skip(labelled), pr_context.label_skip(green)), (True, False))
    check("close-skipped-thread-open", close(labelled, [], [thread]).startswith("open:"), True)
    check("close-skipped-yours-first", close(labelled, [], mine=[thread]), "yours: 1")
    check("close-reviewed", close(green, world()["findings"]), "ok")
    journal = os.path.join(repo, ".sclaude/local/feature")
    os.makedirs(journal, exist_ok=True)
    with open(os.path.join(journal, "review-rounds.jsonl"), "w") as fh:
        fh.write(json.dumps({"at": "2020-01-01T00:00:00Z", "head": head, "pr": "7"}) + "\n")
    check("close-skipped-read-here", close(labelled, []), "ok")
    check("state-skipped-read-here", state(world(findings=[], rollup=labelled)), "clean")
    # A pass that stopped at its cap, or followed up a run's unread files,
    # did not read the head whole.
    for part in ("more", "followup"):
        with open(os.path.join(journal, "review-rounds.jsonl"), "w") as fh:
            fh.write(json.dumps({"at": "2020-01-01T00:00:00Z", "head": head, "pr": "7", part: True}) + "\n")
        check("close-skipped-read-in-part-%s" % part, close(labelled, []), "unreviewed: label")
        check("state-skipped-read-in-part-%s" % part, state(world(findings=[], rollup=labelled)), "unreviewed: label")
    # A run of the workflow is not a read here.
    with open(os.path.join(journal, "review-rounds.jsonl"), "w") as fh:
        fh.write(json.dumps({"at": "2020-01-01T00:00:00Z", "head": head, "pr": "7",
                             "source": "github"}) + "\n")
    check("close-skipped-github-row", close(labelled, []), "unreviewed: label")
    os.remove(os.path.join(journal, "review-rounds.jsonl"))
    pr_context.open_threads = saved_threads

    # --- which check is the review --------------------------------------------
    # The job says "Review" and its workflow says "Claude"; the findings check
    # says "review" too, and is written by the review rather than being it — a
    # green one made in no time would read as a review that never ran.
    check("review-job-is-the-review",
          pr_context.is_claude_review(REVIEW_JOB, "Claude Code Review"), True)
    check("findings-check-is-not-the-review",
          pr_context.is_claude_review(pr_context.FINDINGS_CHECK, "Claude Code Review"), False)
    check("mention-job-is-not-the-review",
          pr_context.is_claude_review(
              "Task from @claude comment — repo on PR branch (Claude, model from comment or default)",
              "Claude on @mention"), False)
    check("preview-is-not-review", pr_context.names_review("Vercel Preview Comments"), False)
    rows = pr_context.checks_table([
        {"name": pr_context.FINDINGS_CHECK, "workflowName": "Claude Code Review",
         "conclusion": "SUCCESS", "startedAt": "2020-01-01T00:00:00Z",
         "completedAt": "2020-01-01T00:00:00Z"}])
    check("findings-check-is-not-judged", pr_context.review_verdict(rows, 0, 0), None)

    # --- the local regression is not run twice on one tree --------------------
    wt = repo
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"), exist_ok=True)
    with open(os.path.join(wt, ".git", "info", "exclude"), "a") as fh:
        fh.write(".sclaude/local/feature\n")

    def gate(tree):
        with open(os.path.join(wt, ".sclaude/local/feature", "state.json"), "w") as fh:
            json.dump({"regression": {"local": {"status": "passed", "tree": tree}}}, fh)
        body = "set -uo pipefail\n"
        body += 'BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; BLUE=""; OFF=""\n'
        for name in ("core/io", "core/ui", "core/steps", "core/state", "tree/worktree", "core/scratch", "ship/regression", "ship/regression_gate", "ship/regression_fix"):
            body += 'source "%s/%s.sh"\n' % (LIB, name)
        body += ('warn() { echo "$*"; }\ninfo() { echo "$*"; }\nsay() { echo "$*"; }\n'
                 'regression_run() { echo RAN; return 0; }\n'
                 'regression_rewind() { :; }\nregression_clear_mark() { :; }\n'
                 'regression_gate "%s" demo local\n' % wt)
        return subprocess.run(["bash", "-c", body], capture_output=True,
                              text=True, timeout=30).stdout

    out = gate(head)
    check("same-tree-not-run-again", "RAN" in out, False)
    check("same-tree-says-so", "not run again" in out, True)

    out = gate("f" * 40)
    check("new-commit-runs", "RAN" in out, True)

    with open(os.path.join(wt, "a.txt"), "w") as fh:
        fh.write("edited\n")
    out = gate(head)
    check("uncommitted-edit-runs", "RAN" in out, True)
    git("checkout", "--", "a.txt", cwd=wt)

    out = gate(None)
    check("no-recorded-tree-runs", "RAN" in out, True)

    # sclaude's own scratch files are not a change to the tree, excluded or not.
    with open(os.path.join(wt, ".vercelignore"), "w") as fh:
        fh.write("x\n")
    out = gate(head)
    check("scratch-paths-do-not-count", "RAN" in out, False)
    os.remove(os.path.join(wt, ".vercelignore"))

    # --- a review sent back is never skipped ---------------------------------
    def skippable(state_blob, watch=None):
        home = os.path.join(tmp, "home")
        shutil.rmtree(home, ignore_errors=True)
        wdir = os.path.join(home, ".claude", "sclaude", "watch")
        os.makedirs(wdir)
        if watch is not None:
            with open(os.path.join(wdir, "demo.json"), "w") as fh:
                json.dump(watch, fh)
        with open(os.path.join(wt, ".sclaude/local/feature", "state.json"), "w") as fh:
            json.dump(state_blob, fh)
        body = "set -uo pipefail\n"
        for name in ("core/io", "core/ui", "core/steps", "core/state", "cycle/watch", "cycle/run", "review/review_round", "review/review_gate"):
            body += 'source "%s/%s.sh"\n' % (LIB, name)
        body += 'review_skippable "%s" demo && echo YES || echo NO\n' % wt
        out = subprocess.run(["bash", "-c", body], capture_output=True, text=True,
                             timeout=30, env=dict(os.environ, HOME=home)).stdout
        return out.strip().endswith("YES")

    check("first-entry-skippable", skippable({"step": "review"}), True)
    check("reopened-not-skippable",
          skippable({"step": "review", "reopened": "review"}), False)
    check("returned-verdict-not-skippable",
          skippable({"step": "review"}, watch={"verdict": "returned"}), False)

finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish()
