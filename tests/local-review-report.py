#!/usr/bin/env python3
#
# The figures of a review run on this machine (`review: local`), which posts
# its findings as threads like the workflow but runs nowhere GitHub records:
#
#   * review_report.py counts the threads as always, and takes the rounds from
#     the local review's journal instead of the workflow's runs;
#   * run_local_round adds a round to the review session handed one, for its
#     row in the issue;
#   * in `local` the checks GitHub Actions ran are dropped from every reading
#     of the pull request (pr_view), and the mode is read from the main
#     checkout first;
#   * the local review's own words are not taken for a person's;
#   * a pull request that replaced a merged one starts the report afresh;
#   * a pass stopped before it answered is no round that found nothing.
#
# Run it with: python3 tests/local-review-report.py
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, failures, finish  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


tmp = tempfile.mkdtemp()
try:
    wt = os.path.join(tmp, "wt")
    feature = os.path.join(wt, ".sclaude", "local", "feature")
    journal = os.path.join(feature, "review-rounds.jsonl")

    # --- the issue row ------------------------------------------------------------
    write(os.path.join(feature, "state.json"), json.dumps(
        {"steps": {"review": {"runs": [{"session": "s1", "rounds": 1}]}}}))
    # LIB, as sclaude sets it: the round is written through core/state_file.py.
    body = 'LIB="%s"\nsource "%s/review/local_review.sh"\n' % (LIB, LIB)
    for _ in range(2):
        subprocess.run(["bash", "-c", body + 'run_local_round %s s1' % wt], check=True)
    with open(os.path.join(feature, "state.json")) as fh:
        run = json.load(fh)["steps"]["review"]["runs"][0]
    # Opened with its first round counted; each local review that brings it
    # back adds one.
    check("issue-rounds", run.get("rounds"), 3)

    # --- the report ---------------------------------------------------------------
    import review_report
    check("no-journal", review_report.local_runs(wt), None)
    write(journal, "\n".join(json.dumps({"at": "2026-10-15T1%d:00:00+00:00" % i, "seconds": 300,
                                         "base": "x", "head": "h%d" % i, "new": 1, "resolved": 0})
                             for i in range(3)) + "\n")
    runs = review_report.local_runs(wt)
    check("runs", [r["start"].hour for r in runs], [10, 11, 12])
    # Passes over one range are one review run.
    with open(journal, "a") as fh:
        for minute in ("05", "09"):
            fh.write(json.dumps({"at": "2026-10-15T12:%s:00+00:00" % minute, "seconds": 120,
                                 "base": "x", "head": "h2", "new": 1}) + "\n")
    runs = review_report.local_runs(wt)
    check("passes-one-run", ([r["start"].hour for r in runs], runs[-1]["seconds"]),
          ([10, 11, 12], 540.0))
    # A GitHub run's findings posted as a comment, told from its log, are
    # found ones too: the round carries them for the found column.
    unthreaded_journal = os.path.join(feature, "unthreaded.jsonl")
    with open(unthreaded_journal, "w") as fh:
        fh.write(json.dumps({"at": "2026-10-15T13:00:00+00:00", "seconds": 300, "head": "h9",
                             "source": "github", "run": 5, "attempt": 1}) + "\n")
        fh.write(json.dumps({"told": True, "run": 5, "attempt": 1, "log": "gone", "unthreaded": 2}) + "\n")
    saved_journal = review_report.JOURNAL
    review_report.JOURNAL = os.path.relpath(unthreaded_journal, wt)
    try:
        gh_runs = review_report.local_runs(wt)
    finally:
        review_report.JOURNAL = saved_journal
    check("unthreaded-carried", [r["unthreaded"] for r in gh_runs], [2])
    check("unthreaded-in-round", [g["unthreaded"] for g in review_report.rounds([], gh_runs)], [2])
    # A rerun of the run counts in place of its earlier attempt.
    with open(unthreaded_journal, "a") as fh:
        fh.write(json.dumps({"at": "2026-10-15T13:00:00+00:00", "seconds": 300, "head": "h9",
                             "source": "github", "run": 5, "attempt": 2}) + "\n")
        fh.write(json.dumps({"told": True, "run": 5, "attempt": 2, "log": "gone", "unthreaded": 1}) + "\n")
    review_report.JOURNAL = os.path.relpath(unthreaded_journal, wt)
    try:
        gh_runs = review_report.local_runs(wt)
    finally:
        review_report.JOURNAL = saved_journal
    check("unthreaded-rerun-in-place", [r["unthreaded"] for r in gh_runs], [1])
    # A pass's cost is Claude Code's own account in its transcript, under the
    # worktree's directory; a run's is the sum of its passes that have one,
    # and a pass with no session or no transcript is not priced.
    projects = tempfile.mkdtemp()
    tdir = os.path.join(projects, review_report.claude_usage.project_name(os.path.abspath(wt)))
    os.makedirs(tdir)
    for sid, usd in (("p1", 1.25), ("p2", 0.5)):
        write(os.path.join(tdir, sid + ".jsonl"), json.dumps(
            {"type": "cost-state", "sessionId": sid, "totalCostUSD": usd, "modelUsage": {}}) + "\n")
    check("pass-cost", review_report.pass_cost(wt, "p1", projects), 1.25)
    check("pass-cost-no-transcript", review_report.pass_cost(wt, "gone", projects), None)
    check("pass-cost-no-session", review_report.pass_cost(wt, None, projects), None)
    write(journal, "\n".join(json.dumps(r) for r in (
        {"at": "2026-10-15T10:00:00+00:00", "seconds": 60, "base": "x", "head": "h0", "session": "p1"},
        {"at": "2026-10-15T10:05:00+00:00", "seconds": 60, "base": "x", "head": "h0", "session": "p2"},
        {"at": "2026-10-15T11:00:00+00:00", "seconds": 60, "base": "x", "head": "h1"})) + "\n")
    check("run-costs", [r["cost"] for r in review_report.local_runs(wt, None, projects)], [1.75, None])
    # A pass stopped or not recorded is journaled as spent: priced by the
    # report, never taken for a reviewed head (cached, since, round).
    import local_review
    local_review.spent(journal, "x", "h2", 30, "p1")
    check("spent-priced", [r["cost"] for r in review_report.local_runs(wt, None, projects)],
          [1.75, None, 1.25])
    check("spent-not-a-reviewed-head", local_review.main(["cached", journal, "h2"]), 1)
    check("spent-in-rows-only-when-asked",
          (len(local_review.rows(journal)), len(local_review.rows(journal, with_spent=True))), (3, 4))
    # Why an answer was refused is journaled with its spent pass and carried
    # by its run, for the report to count.
    local_review.spent(journal, "x", "h2", 30, "p1", "", "the answer has no 'REVIEW: complete' line")
    check("refused-carried", review_report.local_runs(wt, None, projects)[-1]["refused"],
          ["the answer has no 'REVIEW: complete' line"])
    shutil.rmtree(projects, ignore_errors=True)
    write(journal, "\n".join(json.dumps({"at": "2026-10-15T1%d:00:00+00:00" % i, "seconds": 300,
                                         "base": "x", "head": "h%d" % i, "new": 1, "resolved": 0})
                             for i in range(3)) + "\n")

    def at(h):
        return datetime.datetime(2026, 10, 15, h, 5, tzinfo=datetime.timezone.utc)

    def thread(n, h, fate):
        return {"id": str(n), "cites": set(), "path": "a.ts", "line": n * 20,
                "created": at(h), "round": None, "fate": fate, "left_open": False}

    review_report.threads = lambda cwd, pr, repo: [thread(1, 10, "fixed"), thread(2, 10, "no fix"),
                                                   thread(3, 11, "fixed"), thread(4, 12, "open")]
    review_report.review_runs = lambda cwd, branch, since: failures.append(("workflow-runs-read", "", ""))
    real_pr_created = review_report.pr_created
    review_report.pr_created = lambda cwd, pr: None
    review_report.review_mode = lambda cwd: "local"
    sys.argv = ["review/review_report.py", wt, "7", "o/r", "feature"]
    buf = io.StringIO()
    with redirect_stdout(buf):
        review_report.main()
    out = buf.getvalue()
    check_true("report-says-local", "reviewed on this machine" in out)
    check_true("report-fates", "Fixed 2 of 4 (50%) · without a fix 1 (25%)" in out)
    # The polish round's changes are findings found and fixed like any: in its
    # row, in the totals and in the shares under the table — once its session
    # has ended; while none has, they are not counted yet.
    saved = (review_report.polish_round, review_report.polish_places, review_report.fixers,
             review_report.feature_state)
    review_report.polish_round = lambda cwd, groups: 1
    # Taken, with no time of the owe recorded: the round's one session is /simplify's.
    review_report.feature_state = lambda cwd, _read=saved[3]: dict(_read(cwd), polished=True)
    review_report.polish_places = lambda cwd, groups, i: 5

    def polish_report():
        buf = io.StringIO()
        with redirect_stdout(buf):
            review_report.main()
        text = buf.getvalue()
        rows = {l.split()[0]: l.split() for l in text.splitlines() if l.startswith("  ") and l.split()}
        return text, rows
    try:
        text, rows = polish_report()
        check("polish-not-before-its-session", (rows["2"][5], "Fixed 2 of 4" in text), ("1", True))
        review_report.fixers = lambda groups, people: [[] for _ in groups[:1]] + [[0]] + [[] for _ in groups[2:]]
        text, rows = polish_report()
        check("polish-row-found-and-fixed", (rows["2"][5], rows["2"][6:9], rows["2"][-2]),
              ("6", ["0", "0", "simplify"], "6"))
        check("polish-in-totals", (rows["total"][3], rows["total"][-2]), ("9", "7"))
        check_true("polish-in-shares", "Fixed 7 of 9 (78%)" in text)
    finally:
        (review_report.polish_round, review_report.polish_places, review_report.fixers,
         review_report.feature_state) = saved
    # Findings no session has begun to fix: the fix waits, it is not zero.
    check("fix-waits-for-a-session", [l.split()[8:11] for l in out.splitlines() if l.startswith("  3 ")],
          [["w", "w", "w"]])

    # A last pass stopped before it answered (spent): not a round that found
    # nothing — the report once said so on one stopped in 9 seconds.
    import local_review
    kept = open(journal).read()
    local_review.spent(journal, "h2", "h3", 9, "")
    brief_path = os.path.join(tmp, "brief")
    os.environ["SCLAUDE_REPORT_BRIEF"] = brief_path
    buf = io.StringIO()
    with redirect_stdout(buf):
        review_report.main()
    del os.environ["SCLAUDE_REPORT_BRIEF"]
    out = buf.getvalue()
    check_true("stopped-not-running", "still running" not in out)
    check_true("stopped-not-the-briefs-round", "round 4" not in open(brief_path).read())
    check_true("stopped-said", "Round 4 left no recorded answer" in out)
    # Every round so far stopped: nothing is going, on the phone either.
    write(journal, json.dumps({"at": "2026-10-15T10:00:00+00:00", "seconds": 9, "base": "x",
                               "head": "h0", "spent": True}) + "\n")
    review_report.threads = lambda cwd, pr, repo: []
    os.environ["SCLAUDE_REPORT_BRIEF"] = brief_path
    with redirect_stdout(io.StringIO()):
        review_report.main()
    del os.environ["SCLAUDE_REPORT_BRIEF"]
    check_true("all-stopped-nothing-going", "no review run has answered yet" in open(brief_path).read())
    review_report.threads = lambda cwd, pr, repo: [thread(1, 10, "fixed"), thread(2, 10, "no fix"),
                                                   thread(3, 11, "fixed"), thread(4, 12, "open")]
    write(journal, kept)

    # Switched back to the workflow: a journal left from the local rounds is
    # not read, the workflow's runs are.
    review_report.review_mode = lambda cwd: "github"
    asked = []
    review_report.review_runs = lambda cwd, branch, since: asked.append(branch) or []
    buf = io.StringIO()
    with redirect_stdout(buf):
        review_report.main()
    check("github-mode-reads-workflow-runs", asked, ["feature"])
    check_true("github-mode-not-local", "reviewed on this machine" not in buf.getvalue())

    # --- a second pull request ---------------------------------------------
    # A feature reopened after its merge goes on under a new pull request, in
    # the same state and journal. The report starts when that one opened:
    # counted with it, the merged one's rounds, whose threads are not read,
    # were rounds that found nothing, and its first findings were judged with
    # the merged one's rounds.
    real_gh_json = review_report.gh_json
    review_report.gh_json = lambda args, cwd=None: {"createdAt": "2026-10-15T10:30:00Z"}
    since = real_pr_created(wt, 9)
    # Less a margin for this machine's clock, which stamps the journal.
    check("pr-created", (since.hour, since.minute), (10, 28))
    review_report.gh_json = lambda args, cwd=None: None
    check("pr-created-unreadable", real_pr_created(wt, 9), None)
    review_report.gh_json = real_gh_json
    write(os.path.join(feature, "state.json"), json.dumps({"steps": {"review": {"runs": [
        {"session": s, "started": "2026-10-15T%s:00+00:00" % a, "finished": "2026-10-15T%s:00+00:00" % b,
         "done": True} for s, a, b in (("a", "09:00", "10:00"), ("b", "10:20", "10:50"),
                                       ("c", "11:00", "11:20"))]
        # One of the merged pull request's that never ended, and the last,
        # still going.
        + [{"session": "d", "started": "2026-10-15T09:30:00+00:00"},
           {"session": "e", "started": "2026-10-15T11:30:00+00:00"}]}}}))
    check("since-journal", [r["start"].hour for r in review_report.local_runs(wt, since)], [11, 12])
    # The session that opened the pull request is still the new one's.
    check("since-sessions", [s["start"].strftime("%H:%M") for s in review_report.sessions(wt, since)],
          ["10:20", "11:00", "11:30"])
    check("unknown-since-journal", [r["start"].hour for r in review_report.local_runs(wt)], [10, 11, 12])
    check("unknown-since-sessions", len(review_report.sessions(wt)), 5)
    # No verdict on rounds that may be two pull requests': the opening of
    # the new one could not be read on a reopened feature.
    check("reopened", review_report.reopened(wt), False)
    write(os.path.join(feature, "state.json"), json.dumps({"reopened_pr": 7}))
    check("reopened-after-merge", review_report.reopened(wt), True)

    # capture_reopened_pr records the new pull request a step-4 session opened
    # on a reopened feature, and nothing else: asked of the feature's branch,
    # and only with the tree on it.
    subprocess.run(["git", "init", "-q", "-b", "feat", wt], check=True)

    def captured(state, number, on="feat"):
        subprocess.run(["git", "-C", wt, "symbolic-ref", "HEAD", "refs/heads/" + on], check=True)
        state = dict({"branch": "feat"}, **state)
        write(os.path.join(feature, "state.json"), json.dumps(state))
        subprocess.run(["bash", "-c", 'source "%s/core/state.sh"; for _m in github/github github/issue_sync github/board github/outcome; do source "%s/$_m.sh"; done; '
                        'gh() { [[ "$3" == --json || "$3" == feat ]] && echo %s; }; info() { :; }; '
                        'pr_link_issue() { :; }; pr_setup() { :; }; issue_hold_open() { :; }; '
                        'capture_reopened_pr "%s"' % (LIB, LIB, number, wt)], check=True)
        with open(os.path.join(feature, "state.json")) as fh:
            return json.load(fh).get("pr")
    check("reopened-new-pr", captured({"pr": 7, "reopened_pr": 7}, 9), 9)
    check("reopened-not-yet", captured({"pr": 7, "reopened_pr": 7}, 7), 7)
    check("not-reopened", captured({"pr": 7}, 9), 7)
    check("reopened-already-recorded", captured({"pr": 9, "reopened_pr": 7}, 11), 9)
    check("reopened-tree-elsewhere", captured({"pr": 7, "reopened_pr": 7}, 9, on="other"), 7)
    # Step 4's close records it before its gate, which would read the merged one.
    run_sh = open(os.path.join(LIB, "cycle", "run.sh"), encoding="utf-8").read()
    close = run_sh[run_sh.index("    review)\n      # A reopened feature"):]
    check_true("close-captures-before-gate",
               close.index("capture_reopened_pr") < close.index("review_close_gate"))

    # --- the door the pull request is read through --------------------------
    import pr_context
    rollup = [{"name": "Checks", "workflowName": "Checks", "conclusion": "FAILURE"},
              {"context": pr_context.FINDINGS_CHECK, "state": "FAILURE"},
              {"name": "Vercel", "workflowName": "", "conclusion": "SUCCESS"}]
    real_gh, real_mode = pr_context.gh, pr_context.review_mode
    pr_context.gh = lambda args, cwd=None, **_: json.dumps({"statusCheckRollup": rollup})
    pr_context.review_mode = lambda cwd: "local"
    got = pr_context.pr_view(None, 7, "statusCheckRollup")
    check("local-drops-actions", [c.get("name") for c in got["statusCheckRollup"]], ["Vercel"])
    # The findings check also comes as a check run made through the API: it
    # names no workflow, only itself.
    check("local-drops-findings-run", pr_context.without_actions(
        [{"name": pr_context.FINDINGS_CHECK, "workflowName": "", "conclusion": "FAILURE"}]), [])
    # The findings check comes as a check run and a status: a red one is
    # named once, as red_checks names it.
    real_explained = pr_context.findings_red_explained
    pr_context.findings_red_explained = lambda *a, **k: False
    twice = {"statusCheckRollup": [
        {"name": pr_context.FINDINGS_CHECK, "conclusion": "FAILURE"},
        {"name": "Checks", "conclusion": "FAILURE"},
        {"context": pr_context.FINDINGS_CHECK, "state": "FAILURE"}]}
    check("red-rows-findings-once", [r[0] for r in pr_context.red_rows(None, 7, None, twice)],
          [pr_context.FINDINGS_CHECK, "Checks"])
    pr_context.findings_red_explained = real_explained
    got = pr_context.gh_json(["pr", "view", "7", "--json", "statusCheckRollup"])
    check("raw-read-untouched", len(got["statusCheckRollup"]), 3)
    pr_context.review_mode = lambda cwd: "github"
    got = pr_context.pr_view(None, 7, "statusCheckRollup")
    check("github-keeps-actions", len(got["statusCheckRollup"]), 3)
    pr_context.gh, pr_context.review_mode = real_gh, real_mode

    # And the mode itself: the main checkout first, as project.sh reads it.
    repo = os.path.join(tmp, "repo")
    subprocess.run(["git", "init", "-q", repo], check=True)
    write(os.path.join(repo, ".sclaude", "config.json"), json.dumps({"review": "local"}))
    check("mode-from-main", pr_context.review_mode(repo), "local")
    tree = os.path.join(tmp, "tree")
    write(os.path.join(tree, ".sclaude", "config.json"), json.dumps({"review": "off"}))
    check("mode-from-tree-outside-git", pr_context.review_mode(tree), "off")

    # --- a warning claude printed during a pass -------------------------------
    # Said where the person sees it, every distinct one once a round however
    # many passes repeat it, and only what the pass itself wrote
    # (local_review_cli_warning).
    rlog = os.path.join(tmp, "local-review.log")
    write(rlog, "Warning: an older pass said this.\n")
    old_size = os.path.getsize(rlog)
    with open(rlog, "a") as fh:
        fh.write("--- pass 1\nWarning: this sign-in can end soon.\nnoise\n"
                 "Warning: a second thing.\nWarning: this sign-in can end soon.\n")
    out = subprocess.run(
        ["bash", "-c", body + 'warn() { echo "WARN:$*"; }\n'
         'local_review_cli_warning "%s" %d; local_review_cli_warning "%s" %d'
         % (rlog, old_size, rlog, old_size)],
        capture_output=True, text=True).stdout.splitlines()
    check("cli-warning-each-once-a-round-and-not-from-earlier-passes",
          [ln for ln in out if ln.startswith("WARN:")],
          ["WARN:  claude: Warning: this sign-in can end soon.",
           "WARN:  claude: Warning: a second thing."])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

finish()
