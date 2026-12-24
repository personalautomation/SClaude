#!/usr/bin/env python3
#
# A snapshot of a pull request's state for step 4 — the checks and the comments.
#
# Step 4 used to fetch this itself: `gh pr checks`, `gh pr view --comments`,
# `gh api .../pulls/N/comments`. Three calls and a paragraph of instructions for
# them, including an explanation that a non-zero exit code from checks means
# "there are red ones" rather than "the command did not work". All of that is
# work paid for in tokens, and it is the same from feature to feature.
#
# But the main thing is not the saving; it is what the session could not do. A
# green review check does not mean the review took place: the workflow
# can finish successfully having checked nothing — when the workflow file
# diverges from the default branch the action writes "Skipping action due to
# workflow validation" and exits with zero in about 13 seconds. That is what
# happened on one pull request: success in 14 seconds and zero comments in both streams.
# The prompt spent a paragraph explaining the difference between "the reviewer
# never got there" and "there are no complaints", and still left the step unable
# to see it. Here it is arithmetic: the duration, the output and the number of
# comments are known exactly.
#
# A snapshot, not a replacement: the data was gathered at the moment the session
# started, and changing it is exactly what step 4 is busy with. So the block
# names its own timestamp, and the prompt keeps the commands for re-reading.
#
# Silent on any trouble: no gh, no network, no permissions — empty output, and
# the prompt keeps its previous instruction. issue_sync and pr_milestone are
# built the same way.
import json
import os
import re
import subprocess
import sys

# A review run is never shorter than this: that is how long the action's refusal
# on workflow validation takes. The threshold has room to spare — a real review
# runs for minutes.
SKIP_SECONDS = 40

# How to investigate a failing check. This used to say "read the log
# (`gh run view <run-id> --log-failed`)" — and for the review job that advice
# leads the wrong way: the flag replays the reviewer's own streaming transcript
# rather than the error. Once it produced 10744 lines (1.5 MB) of JSON
# containing no cause at all. Step 4 obeyed and spent eight calls getting out:
# it downloaded the job's log to a file, downloaded it again with
# --allow-escape-sequences because of escape sequences, grepped for
# `##[error]`, and finally read the cause with `sed` from line 10600. The cause
# turned out to be in the run's final JSON: api_error_status 429, "You've hit
# your session limit".
#
# The text is one for all three places where a failing check is named — the
# snapshot at start-up and both branches of the summary on return: the advice is
# the same, and having diverged the copies would lie in different ways. In the
# branch "there are both new comments and failing checks" there used to be no
# advice at all, and that was forgotten silently: investigating a failed check
# there takes exactly the same work.
RED_CHECK_ADVICE = (
    "A failing check is a review comment like any other, only written by a "
    "machine: find the cause and fix it. Start with `gh run view <run-id> "
    "--json conclusion,jobs` to see which step failed.\n\n"
    "For the Claude review job, don't reach for `--log-failed`: it replays the "
    "reviewer's streamed transcript, which runs to megabytes of JSON with no "
    "error line in it. The cause is in the run's result — grep the job log "
    "for `##[error]` or `is_error:true` and read `api_error_status` and "
    "`result` next to it.\n\n"
    "`api_error_status: 429` with a `result` naming a session limit, or a "
    "job GitHub did not start for the account's spending limit, means the "
    "review could not run on GitHub. Nothing in the diff caused it and no "
    "change to the diff will clear it. Once the reset it names has passed, "
    "rerun it (`gh run rerun <run-id> --failed`). Before that, with "
    "`review: github-local` sclaude "
    "moves the feature's review to this machine itself; otherwise it is mine "
    "to decide: say so plainly, write no marker, instead of hunting for a "
    "fault that isn't there."
)


def gh(args, cwd=None, timeout=60):
    """gh's output, or None. Errors are swallowed: a snapshot is not worth
    stopping the step for."""
    try:
        done = subprocess.run(["gh"] + args, cwd=cwd, capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout


def gh_json(args, cwd=None, timeout=60):
    out = gh(args, cwd, timeout=timeout)
    if out is None:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return data


def gh_list(path, cwd=None, key=None):
    """Every item of a REST list, all its pages, a hundred to a page; None
    when GitHub cannot be read. `key` names the list inside each page for an
    endpoint that answers with an object (check-runs' `check_runs`).
    `--slurp` (gh 2.48, which `sclaude doctor` asks for): `--paginate` alone
    prints a JSON value per page, which past the first does not parse."""
    path += ("&" if "?" in path else "?") + "per_page=100"
    pages = gh_json(["api", path, "--paginate", "--slurp"], cwd=cwd)
    if not isinstance(pages, list):
        return None
    if key:
        pages = [p.get(key) if isinstance(p, dict) else None for p in pages]
    if not all(isinstance(p, list) for p in pages):
        return None
    return [item for page in pages for item in page]


def pr_view(cwd, pr, fields):
    """`gh pr view <pr> --json <fields>`, the pull request as every verdict of
    the cycle reads it; None when GitHub cannot be read.

    A project reviewed on this machine does not run its flow on GitHub
    Actions at all — it chose that because the minutes ran out, and with
    none left every workflow still starts and fails at once, red. So no
    verdict may rest on them: their checks are taken out of the rollup here,
    and what is left is what does not run on Actions (a deployment). What the
    Actions checks did is the regression's `local` stage, which sclaude runs
    itself. Read the pull request's checks through this, never around it.

    A feature that moved here for Claude's limit alone (moved_for) still has
    its minutes, and its CI runs: only the review's own checks leave it. One
    moved for a runner without network loses them all, as for the minutes:
    its CI ran on the same runners in the same outage (the person's choice,
    2026-11-11).
    """
    data = gh_json(["pr", "view", str(pr), "--json", fields], cwd=cwd)
    if isinstance(data, dict) and "statusCheckRollup" in data:
        data["statusCheckRollup"] = verdict_rollup(cwd, data.get("statusCheckRollup") or [])
    return data


def superseded(rollup):
    """The rollup without the runs another run of the same job took over: a
    cancelled one beside a newer run of the same workflow and name that is
    green or still going (a concurrency group cancels the older of two). Two
    cancelled, a cancelled run newer than the green one, a cancelled job
    beside a green one of another workflow, or runs with no start to compare,
    stay."""
    def key(c):
        return (c.get("workflowName") or "", c.get("name") or c.get("context") or "")

    def start(c):
        # gh writes a time GitHub has not set as Go's zero, year 1: no start.
        when = parse_ts(c.get("startedAt"))
        return when if when and when.year > 1 else None

    def taken_over(c):
        began = start(c)
        if (c.get("conclusion") or "").upper() != "CANCELLED" or not began:
            return False
        return any(o is not c and key(o) == key(c)
                   and (start(o) or began) > began
                   and ((o.get("conclusion") or o.get("state") or "").upper() in GREEN or running(o))
                   for o in rollup)
    return [c for c in rollup if not taken_over(c)]


def verdict_rollup(cwd, rollup):
    """The checks a verdict may rest on (pr_view says which), the runs taken
    over by another left out (superseded)."""
    rollup = superseded(rollup)
    if review_mode(cwd) != "local":
        return rollup
    # Read here for Claude's limit alone, or because the pull request is read
    # in review blocks: the project's CI still runs on GitHub and counts.
    if moved_for(cwd) == "quota" or in_blocks(cwd):
        return without_review(rollup)
    return without_actions(rollup)


def in_blocks(cwd):
    """Whether the review is here only because the pull request is read in
    review blocks (BLOCKS_FILE): `github`, or `github-local` with no move
    here (FALLBACK_FILE) — the Actions run, and their CI counts. The same
    rule as project_review_in_blocks in project.sh."""
    key = cwd or os.getcwd()
    if key not in _TOPS:
        review_mode(cwd)
    top = _TOPS.get(key, key)
    setting = _SETTING.get(key)
    return (os.path.isfile(os.path.join(top, BLOCKS_FILE))
            and (setting == "github" or (setting == "github-local"
                                         and not os.path.isfile(os.path.join(top, FALLBACK_FILE)))))


_MODES = {}

# A feature whose review could not run on GitHub — Claude's limit, the
# Actions minutes, or a runner without network — and moved to this machine for the rest of its life:
# written by review_fallback_set in review_round.sh, read by
# project_review_mode in project.sh and by review_mode here.
FALLBACK_FILE = ".sclaude/local/feature/review-fallback"
# A pull request read in review blocks (review_blocks.py), read here over a
# github answer: project_review_mode in project.sh reads it the same way, and
# in_blocks / project_review_in_blocks say when CI still counts.
BLOCKS_FILE = ".sclaude/local/feature/review-blocks.json"
_TOPS = {}


# The review's word as set, before a move or the blocks: in_blocks reads it.
_SETTING = {}


def moved_for(cwd):
    """Why the feature's review moved here — `quota`, `minutes` or `runner`, the mark's
    first field — or "" when it did not."""
    key = cwd or os.getcwd()
    if key not in _TOPS:
        review_mode(cwd)
    try:
        with open(os.path.join(_TOPS.get(key, key), FALLBACK_FILE)) as fh:
            return (fh.readline().split("\t") + [""])[0].strip()
    except OSError:
        return ""


def review_mode(cwd):
    """`github`, `local` or `off`: `review` in .sclaude/config.json, read the
    way project_review_mode in project.sh reads it — this machine's choice in
    the main checkout's .sclaude/local/config.json first (overrides in
    config_menu.py), then the main checkout, the tree only where the main
    checkout has no such key. `github-local` is `github`, or `local` for a
    feature whose review could not run on GitHub and moved here
    (FALLBACK_FILE in its tree)."""
    key = cwd or os.getcwd()
    if key in _MODES:
        return _MODES[key]
    roots = []
    top = ""
    try:
        lines = subprocess.run(["git", "rev-parse", "--path-format=absolute",
                                "--git-common-dir", "--show-toplevel"], cwd=cwd,
                               capture_output=True, text=True, timeout=30).stdout.split("\n")
        if lines and lines[0].strip():
            roots.append(os.path.dirname(lines[0].strip()))
        if len(lines) > 1:
            top = lines[1].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    roots.append(key)
    mode = "github"
    mine = os.path.join(roots[0], ".sclaude", "local", "config.json")
    files = [mine]
    for root in roots:
        files.append(os.path.join(root, ".sclaude", "config.json"))
    for path in files:
        try:
            with open(path) as fh:
                value = json.load(fh).get("review")
        except (OSError, ValueError, AttributeError):
            continue
        if path == mine and value not in ("github", "github-local", "local", "off"):
            continue
        if value is not None:
            mode = value if value in ("local", "off", "github-local") else "github"
            break
    _TOPS[key] = top or key
    _SETTING[key] = mode
    if mode == "github-local":
        mode = "local" if os.path.isfile(os.path.join(top or key, FALLBACK_FILE)) else "github"
    if mode == "github" and os.path.isfile(os.path.join(top or key, BLOCKS_FILE)):
        mode = "local"
    _MODES[key] = mode
    return mode


def without_review(rollup):
    """The rollup without what Claude's subscription runs on Actions: the
    review workflow's jobs, @claude's, and the findings check the review
    writes. A CI check that merely says "review" stays."""
    return [c for c in rollup
            if "claude" not in (c.get("workflowName") or "").lower()
            and not is_claude_review(c.get("name") or "", c.get("workflowName") or "")
            and (c.get("name") or c.get("context") or "") != FINDINGS_CHECK]


def without_actions(rollup):
    """The rollup without what GitHub Actions wrote: its check runs, which
    name their workflow, and the findings check its review workflow posts —
    as a status (`context`) and as a check run made through the API, which
    names no workflow (`name`)."""
    return [c for c in rollup if isinstance(c, dict)
            and not c.get("workflowName")
            and (c.get("name") or c.get("context") or "") != FINDINGS_CHECK]


def duration(started, finished):
    """The seconds between two ISO timestamps, or None."""
    a, b = parse_time(started), parse_time(finished)
    if not a or not b:
        return None
    return (b - a).total_seconds()


# A checks_table row's state that is not red: green, skipped, or not finished.
NOT_RED = ("SUCCESS", "PASS", "COMPLETED", "NEUTRAL", "SKIPPED", "")


def checks_table(rollup):
    """The rows of the checks table."""
    rows = []
    for c in rollup:
        name = c.get("name") or c.get("context") or "?"
        state = (c.get("state") or c.get("conclusion") or "").upper()
        rows.append((name, state, c.get("startedAt"), c.get("completedAt"),
                     c.get("link") or c.get("detailsUrl") or "",
                     c.get("workflowName") or ""))
    return rows


def review_verdict(rows, inline_count, issue_count):
    """Whether the review took place — or the check is green while there was no
    review.

    Returns a string for the prompt, or None when there is nothing to judge.
    """
    for name, state, started, completed, _, workflow in rows:
        if not is_claude_review(name, workflow):
            continue
        if state not in ("SUCCESS", "PASS", "COMPLETED", "NEUTRAL"):
            # A failing check is a comment in its own right, and the prompt
            # already says so. There is nothing to judge here.
            return None
        seconds = duration(started, completed)
        if inline_count == 0 and issue_count == 0 and \
                seconds is not None and seconds < SKIP_SECONDS:
            return (
                "**Check `%s` is green, but no review happened.** It took %d "
                "seconds and left no comments — that's how long a workflow "
                "validation failure takes, not a code review. So the empty "
                "comment list below means \"the reviewer never ran\", not "
                "\"no objections\": don't mistake one for the other and don't "
                "treat the PR as reviewed. If there are no human comments "
                "either, say so plainly."
                % (name, round(seconds))
            )
        if inline_count == 0 and issue_count == 0:
            return (
                "Check `%s` is green and ran for %s, but left no comments. "
                "Probably no objections — but confirm the review actually ran "
                "before treating this as approval."
                % (name, "%ds" % round(seconds) if seconds else "an unknown time")
            )
    return None


def parse_ts(value):
    """An ISO timestamp as a timezone-aware datetime, or None."""
    if not value:
        return None
    import datetime
    try:
        stamp = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    # We treat a naive timestamp as local: `date -Iseconds` writes an offset,
    # but a feature's state also survives being edited by hand.
    if stamp.tzinfo is None:
        stamp = stamp.astimezone()
    return stamp


def render_new(cwd, pr, repo, since):
    """The comments that appeared after the `since` mark — a block for returning
    to step 4.

    Returns an empty string when there is nothing new: the session remembers
    everything that was there when it started anyway, and retelling it means
    spending context on what is already in it.

    We judge by creation time rather than by the number of comments: a comment
    may have been deleted, and then the counter would stay the same alongside a
    new comment.

    The mark comes from the transcript's last entry rather than from the step's
    start. The difference is not cosmetic: step 4's session lives for hours and
    reads the PR all that time, so between its start and its exit comments have
    time both to appear and to be dealt with. Once a session started at 06:15Z
    and finished at 06:48Z, and it dealt with a comment from 06:30Z itself —
    counting from the start would have shown it as new.
    """
    mark = parse_ts(since)
    if not pr or mark is None:
        return ""

    view = pr_view(cwd, pr, "statusCheckRollup,comments,reviews,headRefOid")
    if view is None:
        return ""

    fresh = []
    said = with_reviews(view.get("comments") or [], view)
    # A finding settled since, and the comment that settled it, are no work.
    found = finding_links(said)
    settled = {finding_of(c, found) for c in said
               if link_of(c) not in found and not still_open_reply(c.get("body"))} - {""}
    for c in said:
        stamp = parse_ts(c.get("createdAt"))
        body = (c.get("body") or "").strip()
        if stamp is None or not body or stamp <= mark:
            continue
        if finding_of(c, found) in settled:
            continue
        author = speaker(((c.get("author") or {}).get("login")) or "?", body)
        fresh.append((("**A finding that is a comment, not a thread:** %s" % (c.get("url") or ""))
                      if COMMENT_FINDING.match(body) else "**Discussion — %s:**" % author, body))

    inline = gh_list("repos/%s/pulls/%s/comments" % (repo, pr), cwd) if repo else None
    for c in inline or []:
        stamp = parse_ts(c.get("created_at"))
        body = (c.get("body") or "").strip()
        if stamp is None or not body or stamp <= mark:
            continue
        author = ((c.get("user") or {}).get("login")) or "?"
        path = c.get("path") or "?"
        line = c.get("line") or c.get("original_line") or "?"
        fresh.append(("**`%s:%s` — %s:**" % (path, line, speaker(author, body)), body))

    # Failing checks are a comment too, and on return they mean the same as a
    # new comment: the work is not finished. But unlike comments their state
    # does not accumulate, so we show the current one, without comparing against
    # the mark.
    red = red_rows(cwd, pr, repo, view)

    if not fresh and not red:
        return ""

    out = []
    if fresh:
        out.append("New review comments have appeared on PR #%s since this "
                   "session last looked. Handle them the same way as the "
                   "rest: fix what you agree with, and where you don't, "
                   "explain why to me and leave the decision to me."
                   % pr)
        out.append("")
        for head, body in fresh:
            out.append(head)
            out.append("")
            out.append(body)
            out.append("")
    if red:
        if fresh:
            out.append("Checks are red as well: %s.\n\n%s"
                       % (", ".join("`%s`" % r[0] for r in red),
                          RED_CHECK_ADVICE))
        else:
            out.append("No new comments on PR #%s, but its checks are red: "
                       "%s.\n\n%s"
                       % (pr, ", ".join("`%s`" % r[0] for r in red),
                          RED_CHECK_ADVICE))
        out.append("")

    return "\n".join(out).rstrip("\n")


def red_rows(cwd, pr, repo, view, nodes=None):
    """The checks of `view` that are red and mean work, as checks_table rows;
    `nodes` the review threads when the caller has read them already."""
    rows = checks_table(view.get("statusCheckRollup") or [])
    red = [r for r in rows if r[1] not in NOT_RED]
    # The findings check stays red after the person resolves by hand the
    # threads they kept: it is not run again for that. close_state already
    # lets step 4 close on such a red; told to a session as news, it woke the
    # review of a pull request only to comment `/review` and turn it green.
    if any(r[0] == FINDINGS_CHECK for r in red) and findings_red_explained(cwd, pr, repo, view, nodes):
        red = [r for r in red if r[0] != FINDINGS_CHECK]
    # The findings verdict comes as a check run and a status: it is one check,
    # as in red_checks. Kept twice, the brief line named it twice.
    return [r for i, r in enumerate(red)
            if r[0] != FINDINGS_CHECK or all(o[0] != FINDINGS_CHECK for o in red[:i])]


def merge_red(cwd, pr, repo):
    """Why GitHub calls the pull request UNSTABLE, as one word: `running` (a
    check has not finished), `red` (a check a person or a session has to act
    on), `stale` (the only red is the findings check, and every finding it
    lists is resolved or the person's) or `unknown` (unreadable, or nothing
    red in the rollup to account for UNSTABLE).

    GitHub reads the findings check as it was last written, and it is not run
    again when a thread is resolved by hand or by a session: read as "not
    ready", a `merge: auto` pull request with every finding resolved waited
    for the merge for ever.

    The checks GitHub counts and the verdict does not (verdict_rollup) are
    `stale` too: reviewed on this machine, a feature moved here for Claude's
    limit keeps its red review job for good, and waited on it the same way;
    and a cancelled run a newer run of the same job took over (superseded)
    stays red on GitHub, which reads the rollup as it is.
    """
    view = gh_json(["pr", "view", str(pr), "--json", "statusCheckRollup,headRefOid"], cwd=cwd)
    if not view:
        return "unknown"
    raw = view.get("statusCheckRollup") or []
    rollup = view["statusCheckRollup"] = verdict_rollup(cwd, raw)
    if any(running(c) for c in rollup):
        return "running"
    if red_rows(cwd, pr, repo, view):
        return "red"
    if len(rollup) < len(raw) and red_checks(raw):
        return "stale"
    # Nothing red left only because the findings check was excused: an empty
    # rollup (checks not registered yet) or a cause GitHub does not list is
    # not known to be stale.
    return "stale" if FINDINGS_CHECK in red_checks(rollup) else "unknown"


def with_minor(said, minor):
    """A count with the minor findings among it (a nit or an older bug) said
    beside it. As a part of its own, "4 open minor" after "7 for the review
    to check" read as four more, when the session had fixed all seven."""
    return "%s (%d minor)" % (said, minor) if minor else said


def brief(cwd, pr, repo, since="", handed=False, done=False):
    """Where the review stands, counted, for a line in the feature's topic —
    "" when GitHub cannot say.

    With `since`, when the fix session last looked at the pull request (the
    last entry of its transcript), the last round: what was settled since —
    findings closed as fixed (the review confirmed the fix and resolved them)
    and closed as declined — and what is open, the findings the session had
    seen and not fixed apart from the ones posted since. Without, the open
    findings. Then how many open ones sit on lines changed since they were
    posted (fixed, most likely, and to be checked), the threads the person
    kept, which wait for their hand rather than a session's, and the red
    checks.

      findings: 3 fixed, 1 declined, 2 not fixed yet, 4 new · red: tests

    `handed` keeps to what the session is given to work on — the open
    findings, theirs and new, and the red checks: what is settled, what is
    the person's and how likely a finding is fixed are not its work.

      findings: 2 not fixed yet, 4 new · red: tests

    `done` is the fix session's own account at its end, `since` being when
    its round began: what was closed in the round, what it leaves open of
    what it had — for the review to check when the review runs here, on the
    fixes the session pushed, and still open when it ran in the round — and
    what the review posted meanwhile.

      findings: 1 declined, 5 for the review to check, 0 new · 1 left to you
    """
    nodes = review_threads(cwd, pr, repo)
    if nodes is None:
        return ""
    start = parse_ts(since) if since else None
    mine = yours(cwd)
    fixed = declined = older = newer = outdated = kept = 0
    minor_older = minor_newer = 0
    for t in nodes:
        comments = (t.get("comments") or {}).get("nodes") or []
        first = comments[0] if comments else {}
        # The person's, resolved by their own hand or not: no session's work.
        if first.get("url") in mine:
            if not t.get("isResolved"):
                kept += 1
            continue
        if t.get("isResolved"):
            # Settled in this session: its last word came after the start.
            last = comments[-1] if comments else {}
            when = parse_ts(last.get("createdAt"))
            if start and when and when >= start:
                # The replies, as review_report and the local review read
                # them: the finding itself is no decision.
                if decline_of(comments[1:]) is not None:
                    declined += 1
                else:
                    fixed += 1
            continue
        # Open like any, and told apart: how much of what is open is minor,
        # said beside the count it is part of.
        is_minor = bool(minor_of(first.get("body")))
        when = parse_ts(first.get("createdAt"))
        if start and when and when >= start:
            newer += 1
            minor_newer += is_minor
        else:
            older += 1
            minor_older += is_minor
        if t.get("isOutdated"):
            outdated += 1
    view = pr_view(cwd, pr, "statusCheckRollup,comments,headRefOid")
    if start and done:
        # What it leaves is open only once a review has read its last push.
        # A local review runs after the session; the one in Actions may not
        # have finished on it — a session that stopped waiting for the checks
        # had its fixes told as "still open", as though they were not made.
        unread = review_mode(cwd) == "local" or not review_read_head(cwd, view)
        found = ([] if unread and not fixed else ["%d fixed" % fixed]) \
            + (["%d declined" % declined] if declined else []) \
            + [with_minor("%d %s" % (older, "for the review to check" if unread else "still open"),
                          minor_older),
               with_minor("%d new" % newer, minor_newer)]
    elif start:
        found = ([] if handed else ["%d fixed" % fixed]
                 + (["%d declined" % declined] if declined else [])) \
            + [with_minor("%d not fixed yet" % older, minor_older),
               with_minor("%d new" % newer, minor_newer)]
    else:
        found = [with_minor("%d open" % older, minor_older)]
    if outdated and not handed and not done:
        found.append("%d on lines since changed" % outdated)
    parts = ["findings: " + ", ".join(found)]
    if kept and not handed:
        parts.append("%d left to you" % kept)
    red = red_rows(cwd, pr, repo, view, nodes) if view else []
    if red:
        parts.append("red: " + ", ".join(r[0] for r in red))
    return " · ".join(parts)


# The pull request's review threads that are still open, each as its first
# comment followed by the replies, plus the resolved ones in short.
#
#   (threads, resolved) — threads as dicts with path, line, outdated and
#   comments [{author, body}]; resolved as dicts with path, line, finding and
#   resolution, one sentence each; (None, []) when GitHub cannot answer.
#
# Through GraphQL because only it knows a thread is resolved: the REST list of
# comments carries every comment ever left, and a fresh review session handed
# that list re-read every round already closed — once, dozens of findings
# and their "Resolved automatically" replies, ahead of the few still open. It
# was also read with `--paginate` alone, which prints one array per page, so
# past thirty comments the parse failed and the snapshot showed no inline
# comments at all.
THREADS_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $after: String, $said: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      reviewThreads(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line originalLine
          comments(first: 50) { nodes { author { login __typename } body createdAt url } }
        }
      }
      comments(first: 100, after: $said) {
        pageInfo { hasNextPage endCursor }
        nodes { author { login __typename } authorAssociation body createdAt url }
      }
    }
  }
}
"""


# A comment cut to its claim, for the list of resolved threads. A finding opens
# with the claim in bold and runs on in the same paragraph, so the bold span is
# the claim; the resolver answers "Resolved automatically: fixed in <sha>. <how>",
# and the prefix says nothing the arrow does not.
HEADLINE_CHARS = 200
RESOLVER_PREFIX = "Resolved automatically: "
# The local review's reply on a thread it was handed open and finds fixed only
# in part (local_review.py's still_open): what the fix left out. Without it the
# reviewer could only stay silent, and a thread whose fix took the finding's
# lesser remedy stayed open round after round with nobody told why. It decides
# no fate (decline_of), and the review's map and report take no fix or cited
# thread from it (review_map.py, review_report.py).
STILL_OPEN_PREFIX = "Still open: "
# The author's decline: a reply starting so, from anyone but a Bot, counts the
# thread as declined. Which reply decides is FINDINGS_DECLINED's rule, in the
# project's .github/workflows/claude-code-review.yml; review_report.py follows it.
DECLINE_PREFIX = "Left as it is"
# The last line of every finding and resolving reply a review run on this
# machine posts (local_review.py): it posts under the person's account, and
# this is how its words are told from theirs.
LOCAL_SIGNATURE = "<sub>Local review"
# The first line of a local finding GitHub took on its file rather than on its
# line (local_review.py's post): the thread has no line of its own, so the body
# names it. headline() and thread_line() read it back; without that, every
# such thread reached the next run as "path:? — Line N (outside the diff).",
# with nothing to tell one from another.
OUTSIDE_DIFF = "Line %d (outside the diff)."
OUTSIDE_DIFF_LINE = re.compile(r"^Line (\d+) \(outside the diff\)\.$")
# The first line of a minor finding: `/code-review` marks each finding
# important, pre-existing (a bug the change did not bring) or a nit, and the
# last two are posted with this marker — by local_review.py's post and by the
# prompt of the project's claude-code-review.yml. A minor finding is open
# work like any other for now; the mark tells the fix session how much it
# weighs (review.md) and the topic's line how many of the open ones are
# minor (brief).
#
# Written in plain sight: claude-code-action takes HTML comments out of what it
# posts, so the hidden mark it was before never reached GitHub from a workflow,
# and every nit there read as important. The hidden one is still read: open
# threads carry it.
MINOR_MARK = "**Minor:"
MINOR_KINDS = ("nit", "pre-existing")
MINOR_LINE = re.compile(r"^(?:\*\*Minor: (?P<shown>{0})\*\*|<!-- sclaude:minor (?P<hidden>{0}) -->)$"
                        .format("|".join(MINOR_KINDS)))


# A finding with no line in the diff takes no thread: it is a comment of its
# own in the pull request's conversation, opened by its place and title in
# this shape — by local_review.py's post, and by the prompt of the project's
# claude-code-review.yml (COMMENT_FINDINGS there reads it back the same way).
# NO_THREAD is a dispatched run's, which has no tool for a thread at all.
NOT_IN_DIFF = "(not in this pull request's diff)"
NO_THREAD = "(posted without a thread)"
FROM_LOCAL = "_From the review run on this machine, on %s._"
COMMENT_FINDING = re.compile(
    r"\A`([^`\n]+):(\d+)(?:-\d+)?` (?:%s|%s) — (?:\((%s)\) )?\*\*(.+?)\*\*[ \t]*"
    % (re.escape(NOT_IN_DIFF), re.escape(NO_THREAD), "|".join(MINOR_KINDS)))
# Whose word opens or settles such a finding: anybody may comment on a public
# repository's pull request, while resolving a thread takes write access.
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")


ANSWER_LINK = re.compile(r"https://[^\s),#\]]+#issuecomment-\d+")


def answered_link(body):
    """The comment another one answers, by its link, or "": one that opens as
    a thread's deciding reply does, or the local review's own "Still open:" —
    a person's words that begin so are talk like any other. Its last link is
    the one: that is where every such comment puts it, and the reason before
    it may name another finding, which it settles nothing of."""
    body = (body or "").lstrip()
    links = ANSWER_LINK.findall(body)
    return links[-1] if links and (
        body.startswith((RESOLVER_PREFIX, DECLINE_PREFIX)) or still_open_reply(body)) else ""


def may_settle(c):
    """Whether a comment is by somebody whose word settles a finding: a person
    with a place in the repository, or the workflow. As gh and REST give it."""
    login = ((c.get("author") or c.get("user") or {}).get("login")) or ""
    return ((c.get("authorAssociation") or c.get("author_association")) in TRUSTED
            or login in ("github-actions", "github-actions[bot]"))


def with_reviews(comments, view):
    """The comments with what people wrote submitting a review among them, by
    time: a review's summary is in neither the conversation nor the line
    comments. One that asks for changes says so, without a word too, until its
    author approves. The workflow's own (claude, github-actions) are not."""
    reviews = view.get("reviews") or []
    approved = {((r.get("author") or {}).get("login")): r.get("submittedAt") or ""
                for r in reviews if r.get("state") == "APPROVED"}
    out = list(comments)
    for r in reviews:
        login = ((r.get("author") or {}).get("login")) or "?"
        body = (r.get("body") or "").strip()
        asks = (r.get("state") == "CHANGES_REQUESTED"
                and approved.get(login, "") <= (r.get("submittedAt") or ""))
        if login in ("claude", "github-actions") or not (body or asks):
            continue
        out.append({"author": {"login": login}, "createdAt": r.get("submittedAt"),
                    "body": ("Requested changes. " if asks else "") + body})
    return sorted(out, key=lambda c: c.get("createdAt") or "")


def link_of(c):
    """A comment's link. html_url first: REST's `url` is the API's address."""
    return c.get("html_url") or c.get("url") or ""


def finding_links(comments):
    """The links of the comments that are findings, by their shape alone."""
    return {link_of(c) for c in comments
            if link_of(c) and COMMENT_FINDING.match((c.get("body") or "").strip())}


def finding_of(c, findings):
    """The finding a comment is part of, by its link among <findings>: its
    own, or the one it answers when its author's word settles one; "" for
    talk."""
    if link_of(c) in findings:
        return link_of(c)
    link = answered_link(c.get("body"))
    return link if link in findings and may_settle(c) else ""


def comment_findings(comments):
    """The review's findings among the pull request's comments, each as a
    review thread is given (THREADS_QUERY), `conv` set, so that every reader
    of threads counts, shows and settles them alike.

    A comment has no thread and no Resolve button: what settles it is a later
    comment that ends on its link and begins as a thread's last reply would —
    RESOLVER_PREFIX (the review saw the fix) or DECLINE_PREFIX from a person.
    Until one is there it is open, whether or not a later review finds it
    again. The later comments with its link are its replies."""
    out = []
    for k, c in enumerate(comments):
        body = (c.get("body") or "").strip()
        m = COMMENT_FINDING.match(body)
        author = c.get("author") or {}
        if not m or not c.get("url"):
            continue
        local = body.splitlines()[-1].startswith(FROM_LOCAL.split("%s")[0])
        if not (author.get("__typename") == "Bot" and author.get("login") == "claude"
                or local and c.get("authorAssociation") in TRUSTED):
            continue
        text = "**%s**\n\n%s" % (m.group(4), body[m.end():].strip())
        if local:
            text, _, last = text.rpartition("\n")
            text = "%s\n\n%s · %s" % (text.rstrip(), LOCAL_SIGNATURE, last.rsplit(" ", 1)[-1].rstrip("._"))
        if m.group(3):
            text = "%s\n\n%s" % (minor_mark(m.group(3)), text)
        link = re.compile(re.escape(c["url"]) + r"(?!\d)")
        replies, settled = [], False
        for r in comments[k + 1:]:
            said = r.get("body") or ""
            answers = answered_link(said)
            if not link.search(said) or answers and answers != c["url"]:
                continue
            by = r.get("author") or {}
            bot = by.get("__typename") == "Bot"
            decision = said.lstrip().startswith((RESOLVER_PREFIX, DECLINE_PREFIX))
            if decision:
                if not (by.get("login") == "github-actions" if bot else r.get("authorAssociation") in TRUSTED):
                    continue
                if bot and said.lstrip().startswith(DECLINE_PREFIX):
                    continue
                settled = True
            # Without the link, which says whose reply it is and nothing more.
            said = re.sub(r"[ \t]*(?:—[ \t]*)?" + link.pattern, "", said)
            replies.append(dict(r, body=re.sub(r"\n{3,}", "\n\n", said).strip()))
        first = dict(c, body=text)
        out.append({"id": "", "conv": True, "isResolved": settled, "isOutdated": False,
                    "path": m.group(1), "line": int(m.group(2)), "originalLine": int(m.group(2)),
                    "comments": {"nodes": [first] + replies}})
    return out


def minor_mark(kind):
    """The first line a minor finding of this kind is posted with."""
    return "%s %s**" % (MINOR_MARK, kind)


def body_lines(body):
    """(the minor kind or None, the comment's other non-blank lines): the
    mark is a first line of its own, which no title or place is read from."""
    lines = [l.strip() for l in (body or "").splitlines() if l.strip()]
    m = MINOR_LINE.match(lines[0]) if lines else None
    return (m.group("shown") or m.group("hidden"), lines[1:]) if m else (None, lines)


def outside_diff(body):
    """The line a local finding taken only on its file names in its first
    line, or None — for a comment the local review signed alone."""
    lines = body_lines(body)[1]
    m = OUTSIDE_DIFF_LINE.match(lines[0]) if lines else None
    return int(m.group(1)) if m and signed_locally(body) else None


def minor_of(body):
    """`nit` or `pre-existing` for a finding posted with MINOR_MARK, else None."""
    return body_lines(body)[0]


def thread_line(t):
    """A review thread's line, as review_threads gives the thread: GitHub's,
    else the one outside_diff() reads from its first comment; None."""
    first = ((((t.get("comments") or {}).get("nodes")) or [{}])[0] or {}).get("body")
    return t.get("line") or t.get("originalLine") or outside_diff(first)


def decline_of(comments):
    """The author's decision on a thread, from its replies, or None: the last
    decision reply decides, the resolver's "Resolved automatically" (fixed)
    or a "Left as it is" from anyone but a Bot (declined). FINDINGS_DECLINED's
    rule in the project's review workflow; review_report.py and the local
    review read it here. Each comment is {"body", "author": {"__typename"}}."""
    last = None
    for c in comments:
        body = (c.get("body") or "").lstrip()
        if body.startswith(RESOLVER_PREFIX):
            last = None
        elif (body.startswith(DECLINE_PREFIX)
              and ((c.get("author") or {}).get("__typename")) != "Bot"):
            last = (body.split(":", 1)[-1].strip() if ":" in body else "") or "left as it is"
    return last


def signed_locally(body):
    """Whether a comment is the local review's own: its last line begins with
    LOCAL_SIGNATURE. Not a mere mention — a person's quote-reply carries the
    finding, signature and all, above their own words."""
    lines = [l.strip() for l in (body or "").splitlines() if l.strip()]
    return bool(lines) and lines[-1].startswith(LOCAL_SIGNATURE)


def still_open_reply(body):
    """Whether a comment is the local review's "Still open:" reply."""
    return signed_locally(body) and (body or "").lstrip().startswith(STILL_OPEN_PREFIX)


def still_open_said(bodies):
    """What the last "Still open:" reply among a thread's comments said, or
    "": the next review run is handed it (it sees otherwise only the
    finding's headline), with the word to leave OPEN out while it still
    holds, and the review's map shows it on an open thread."""
    for body in reversed(bodies or []):
        if still_open_reply(body):
            text = body.lstrip()[len(STILL_OPEN_PREFIX):]
            return text.split("\n\n" + LOCAL_SIGNATURE)[0].strip()
    return ""


def speaker(author, body):
    """Who a comment is from, for a session reading the thread: the local
    review posts under the person's account, and a reply of its own shown
    under their login read as the person speaking."""
    return "local review" if signed_locally(body) else author


def headline(body):
    lines = body_lines(body)[1]
    if outside_diff(body) is not None:
        lines = lines[1:]
    line = lines[0] if lines else ""
    if line.startswith("**") and line.find("**", 2) > 2:
        line = line[:line.find("**", 2) + 2]
    if line.startswith(RESOLVER_PREFIX):
        line = line[len(RESOLVER_PREFIX):]
    return line if len(line) <= HEADLINE_CHARS else line[:HEADLINE_CHARS - 1] + "…"


def review_threads(cwd, pr, repo):
    """Every review thread of the pull request as GitHub gives it
    (THREADS_QUERY), all pages, and the review's findings that are comments,
    in the same shape (comment_findings); None when it cannot be read."""
    if not repo or "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    nodes, talk, after, said = [], [], None, None
    while True:
        args = ["api", "graphql", "-f", "query=%s" % THREADS_QUERY,
                "-F", "owner=%s" % owner, "-F", "name=%s" % name,
                "-F", "number=%s" % pr]
        if after:
            args += ["-f", "after=%s" % after]
        if said:
            args += ["-f", "said=%s" % said]
        data = gh_json(args, cwd=cwd)
        try:
            pull = data["data"]["repository"]["pullRequest"]
            page = pull["reviewThreads"]
        except (TypeError, KeyError):
            return None
        # Two lists paged in one request: the one read to its end is asked
        # for what comes after its last entry, which is nothing.
        spoken = pull.get("comments") or {}
        nodes += page.get("nodes") or []
        talk += spoken.get("nodes") or []
        info, more = page.get("pageInfo") or {}, spoken.get("pageInfo") or {}
        if not info.get("hasNextPage") and not more.get("hasNextPage"):
            return nodes + comment_findings(talk)
        after = info.get("endCursor") or after
        said = more.get("endCursor") or said


def fixed_findings(cwd, pr, repo):
    """The review's findings the pull request fixed, one markdown line each,
    "- `path:line` headline": its resolved threads whose replies end on the
    resolver's word (RESOLVER_PREFIX, the fix applied) and carry no later
    decline (decline_of). A thread resolved by hand with no such reply — a
    wrong finding closed, a question answered — is no fix. Stricter than
    decline_of, which reads only the last decision: any reply after the
    resolver's ("still reproduces", even a "thanks") drops the thread, the
    person's choice (2026-11-23) — a finding left out is safer for Current
    behaviour than one written in that did not ship. For the
    epilogue, which writes how the product behaves: a session told only to
    read the pull request for itself did not, and a behaviour the review
    changed went unsaid. [] when none or unreadable."""
    out = []
    for t in review_threads(cwd, pr, repo) or []:
        if not t.get("isResolved"):
            continue
        comments = (t.get("comments") or {}).get("nodes") or []
        replies = comments[1:]
        said = [(c.get("body") or "").lstrip() for c in replies]
        if decline_of(replies) is not None or not said or not said[-1].startswith(RESOLVER_PREFIX):
            continue
        first = (comments[0] or {}).get("body") if comments else ""
        out.append("- `%s:%s` %s" % (t.get("path") or "?", thread_line(t) or "?", headline(first)))
    return out


def open_threads(cwd, pr, repo, nodes=None):
    # `nodes`: review_threads already read by the caller, not asked again.
    if nodes is None:
        nodes = review_threads(cwd, pr, repo)
    if nodes is None:
        return None, []
    threads, resolved = [], []
    for t in nodes:
        comments = [{"author": ((c.get("author") or {}).get("login")) or "?",
                     "body": (c.get("body") or "").strip()}
                    for c in ((t.get("comments") or {}).get("nodes") or [])]
        path = t.get("path") or "?"
        line = thread_line(t) or "?"
        if t.get("isResolved"):
            resolved.append({
                "path": path, "line": line,
                "finding": headline(comments[0]["body"] if comments else ""),
                "resolution": headline(comments[-1]["body"]
                                       if len(comments) > 1 else ""),
            })
            continue
        first = ((t.get("comments") or {}).get("nodes") or [{}])[0] or {}
        threads.append({
            "path": path,
            "line": line,
            "outdated": bool(t.get("isOutdated")),
            "conv": bool(t.get("conv")),
            "created": first.get("createdAt") or "",
            "url": first.get("url") or "",
            "comments": comments,
        })
    return threads, resolved


# Threads the person decided to leave as they are.
#
# A finding the person declines stays open on GitHub: the review does not close
# what was not fixed, and resolving it is the person's own act. Every review
# session used to meet it again as an open thread and ask again — once the
# same `path:line` was put to the person in three rounds running, each
# answered "leave it", and each report said "you close the thread" somewhere in
# its middle, with no link.
#
# So the session that hears the decision writes it down, one line per thread:
#
#     <the thread's link>\t<the decision, in a line>
#
# and from then on the thread is the person's: the snapshot lists it apart and
# tells the session not to ask, a review is not reopened for it, and sclaude
# prints the links to resolve at the end of every review session
# (review_yours_report in review_gate.sh). The link is the thread's first comment's
# url — `…/pull/161#discussion_r4218743695` — which is what both the snapshot
# and `gh api …/pulls/<pr>/comments` (as html_url) give.
YOURS_FILE = ".sclaude/local/feature/review-yours"
# What a decision a night session took for the person (/isleep) carries in
# that file: theirs to confirm in the morning. review.md writes it; by day
# review_night_offer in review_gate.sh counts such threads (night_yours) and, on the
# person's yes, moves their lines to NIGHT_FILE (night_take): the threads are
# then open work again, so the ordinary round opens a session, which the
# snapshot tells to ask the person about each first, with the night's
# proposal beside it.
NIGHT_MARK = "(isleep — to confirm"
NIGHT_FILE = ".sclaude/local/feature/review-night"


def decisions(path):
    """{link: the rest of its line} from a file of thread decisions (YOURS_FILE,
    NIGHT_FILE); {} when none."""
    out = {}
    try:
        with open(path) as fh:
            for line in fh:
                found = re.search(r"https://\S+#(?:discussion_r|issuecomment-)\d+", line)
                if found:
                    out[found.group(0)] = line[found.end():].strip(" \t\n—-:")
    except OSError:
        pass
    return out


def yours(cwd):
    """{link: decision} from the worktree's review-yours file; {} when none."""
    return decisions(os.path.join(cwd, YOURS_FILE))


def night(cwd):
    """{link: the night's proposal} for the threads taken back from
    review-yours to be asked about (NIGHT_FILE); {} when none."""
    return decisions(os.path.join(cwd, NIGHT_FILE))


def night_take(cwd):
    """Move the review-yours lines carrying NIGHT_MARK to NIGHT_FILE; how
    many moved. Their threads are open work again from then on."""
    path = os.path.join(cwd, YOURS_FILE)
    try:
        with open(path) as fh:
            lines = fh.readlines()
    except OSError:
        return 0
    taken = [line for line in lines if NIGHT_MARK in line]
    if not taken:
        return 0
    with open(os.path.join(cwd, NIGHT_FILE), "a") as fh:
        fh.writelines(taken)
    with open(path, "w") as fh:
        fh.writelines(line for line in lines if NIGHT_MARK not in line)
    return len(taken)


def split_yours(cwd, threads):
    """(the person's open threads, the rest)."""
    mine = yours(cwd)
    return ([t for t in threads if t.get("url") in mine],
            [t for t in threads if t.get("url") not in mine])


def open_since(cwd, pr, repo, since):
    """(open before `since`, open from `since` on) — None when unreadable.

    What a review session closed by the orchestrator left behind, split by
    whose it is: a thread open since before the session began was one it was
    fixing, and goes back to it; one opened after is a new round's, and goes to
    a fresh session. `since` is an ISO time; a thread with no readable date
    counts as old, where it is looked at again rather than dropped.
    """
    threads, _ = open_threads(cwd, pr, repo)
    if threads is None:
        return None
    # The person's threads are nobody's work here: see YOURS_FILE.
    threads = split_yours(cwd, threads)[1]
    start = parse_time(since)
    newer = sum(1 for t in threads
                if start and (made := parse_time(t["created"])) and made >= start)
    return len(threads) - newer, newer


def parse_time(t):
    """An ISO time, with Z or an offset, as an aware datetime; None. A time
    without an offset is UTC: GitHub's and the review journal's. parse_ts
    reads one as local, for a state edited by hand."""
    import datetime
    try:
        d = datetime.datetime.fromisoformat((t or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def thread_counts(cwd, pr, repo, since=""):
    """(open now, opened at or after `since`) — None when unreadable.

    A thread is dated by its first comment. `since` is an ISO time with any
    offset; empty counts nothing as new.
    """
    nodes = review_threads(cwd, pr, repo)
    if nodes is None:
        return None
    start = parse_time(since) if since else None
    opened = sum(1 for t in nodes if not t.get("isResolved"))
    new = 0
    for t in nodes:
        first = ((t.get("comments") or {}).get("nodes") or [{}])[0] or {}
        when = parse_time(first.get("createdAt"))
        if start and when and when >= start:
            new += 1
    return opened, new


# The snapshot's parts that may outgrow the prompt, in .sclaude/local/feature/pr/
# of the feature's tree: threads.md every open thread in full, resolved.md
# every resolved one by file, discussion.md the conversation, left.md the
# threads the person left as they are when they are many. Written at every
# snapshot; the prompt shows a part inline while it stays under its budget, and
# otherwise an index — or, past that, a count per file — and where to read it.
PR_DIR = ".sclaude/local/feature/pr"
THREADS_INLINE_MAX = 16000
INDEX_INLINE_MAX = 8000
RESOLVED_INLINE_MAX = 4000
DISCUSSION_INLINE_MAX = 6000
LEFT_INLINE_MAX = 4000


def pr_file(name):
    return "%s/%s" % (PR_DIR, name)


def pr_folder(cwd):
    """The snapshot's folder in a feature's tree, made; None elsewhere."""
    if not os.path.isdir(os.path.join(cwd, os.path.dirname(PR_DIR))):
        return None
    folder = os.path.join(cwd, PR_DIR)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return None
    return folder


def fits(lines, budget, folder):
    """Whether these lines go into the prompt: always where there is no folder
    to put them in instead."""
    return not folder or len("\n".join(lines).encode("utf-8")) <= budget


def write_pr_file(folder, name, lines):
    try:
        with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines).rstrip("\n") + "\n")
    except OSError:
        pass


def thread_rest(t, proposed):
    """An open thread's replies and the night's proposal on it, as lines
    under its first comment."""
    lines = []
    for r in t["comments"][1:]:
        if r["body"]:
            lines += ["> **reply — %s:** %s" % (speaker(r["author"], r["body"]),
                                                 r["body"].replace("\n", "\n> ")), ""]
    if t.get("url") in proposed:
        lines += ["> **Left at night for the person to confirm** — a night session "
                  "proposed: %s. Ask them about it first, as review.md says for the "
                  "threads left at night." % proposed[t["url"]], ""]
    return lines


def placed_note(t):
    """What to know of where an open finding stands, after its place."""
    return (" (a comment, not a thread)" if t.get("conv")
            else " (outdated position)" if t["outdated"] else "")


def thread_text(t, proposed):
    """An open thread's whole text, for threads.md."""
    first = t["comments"][0]
    return (["%s — %s%s" % (speaker(first["author"], first["body"]), t.get("url") or "",
                            placed_note(t)), "",
             first["body"], ""]
            + thread_rest(t, proposed))


def thread_layout(numbered, proposed, folder, what, spent=0):
    """Open threads for the prompt, numbered as in threads.md: whole while they
    fit, then an index, then a count per file. `spent`: bytes of the threads'
    budgets already taken by an earlier call (the night's threads), so that
    the two together keep to the budgets one call has."""
    full, index, per = [], [], {}
    for k, t in numbered:
        first = t["comments"][0]
        where = "`%s:%s`%s" % (t["path"], t["line"], placed_note(t))
        full += ["**%s — %s:** %s" % (where, speaker(first["author"], first["body"]),
                                       t.get("url") or ""), "",
                 first["body"], ""]
        full += thread_rest(t, proposed)
        index.append("- %d. %s — %s %s" % (k, where, headline(first["body"]), t.get("url") or ""))
        per[t["path"]] = per.get(t["path"], 0) + 1
    if fits(full, THREADS_INLINE_MAX - spent, folder):
        return full
    # The index keeps to its own budget and to what the night's threads left
    # of the threads' one: the two groups together stay within that one.
    if fits(index, min(INDEX_INLINE_MAX, THREADS_INLINE_MAX - spent), folder):
        return (["%d %s, too many to show in full here. Each one's whole text, replies "
                 "included, is under its number in `%s`: read a thread there before you "
                 "act on it." % (len(numbered), what, pr_file("threads.md")), ""]
                + index + [""])
    return (["%d %s on %d files, too many to list here. Each one's whole text, replies "
             "included, is in `%s`, under a heading of its number, file and line "
             "(`## 12. path:line`, the file and line in backticks): take the files one by "
             "one, and read each thread there before you act on it."
             % (len(numbered), what, len(per), pr_file("threads.md")), ""]
            + ["- `%s` — %d" % (path, n) for path, n in sorted(per.items())] + [""])


def resolved_lines(pr, resolved):
    """resolved.md's lines, every resolved thread by file, and the line each
    file's heading is on."""
    by_path = {}
    for r in resolved:
        by_path.setdefault(r["path"], []).append(r)
    lines, at = ["# Resolved review threads of pull request #%s, by file" % pr, ""], {}
    for path in sorted(by_path):
        at[path] = len(lines) + 1
        lines += ["## `%s`" % path, ""]
        lines += ["- `:%s` %s → %s" % (r["line"], r["finding"], r["resolution"]
                                       or "closed with no reply") for r in by_path[path]]
        lines.append("")
    return lines, at


def refresh_resolved(cwd, pr, repo):
    """resolved.md written again from GitHub, alone — for a review session
    carried on to the next round, whose prompt and other files still stand.
    False, the file untouched, when the threads cannot be read or there is
    no feature's tree."""
    folder = pr_folder(cwd)
    threads, resolved = open_threads(cwd, pr, repo)
    if not folder or threads is None:
        return False
    write_pr_file(folder, "resolved.md", resolved_lines(pr, resolved)[0])
    return True


def render(cwd, pr, repo):
    if not pr:
        return ""

    view = pr_view(cwd, pr, "statusCheckRollup,reviewDecision,mergeable,comments,reviews,title,url,headRefOid")
    if view is None:
        return ""

    rows = checks_table(view.get("statusCheckRollup") or [])
    nodes = review_threads(cwd, pr, repo)
    threads, resolved = open_threads(cwd, pr, repo, nodes)
    # A finding that is a comment is shown with the threads, and what
    # answers it with it: neither is discussion.
    findings = {t["comments"]["nodes"][0]["url"] for t in nodes or [] if t.get("conv")}

    issue_comments = with_reviews([c for c in view.get("comments") or []
                                   if not finding_of(c, findings)], view)
    # The threads could not be read: no file is written over the last good
    # one with nothing in it.
    unread = threads is None
    mine, threads = split_yours(cwd, threads or [])
    decided = yours(cwd)
    proposed = night(cwd)

    out = []
    red = [r for r in rows if r[1] not in NOT_RED]

    if rows:
        out.append("### PR checks")
        out.append("")
        out.append("| Check | State |")
        out.append("|---|---|")
        for name, state, started, completed, *_ in rows:
            seconds = duration(started, completed)
            shown = state or "?"
            if seconds is not None:
                shown += " · %ds" % round(seconds)
            out.append("| `%s` | %s |" % (name, shown))
        out.append("")
        if red:
            out.append("Red: %s.\n\n%s"
                       % (", ".join("`%s`" % r[0] for r in red),
                          RED_CHECK_ADVICE))
            out.append("")

    verdict = review_verdict(rows, len(threads), len(issue_comments))
    if verdict:
        out.append(verdict)
        out.append("")

    out.append("### Comments")
    out.append("")
    if not threads and not issue_comments:
        out.append("No open review threads and no discussion as of this snapshot.")
        out.append("")
    lead_at = len(out)
    # Where the parts too long for the prompt go: a pull request's threads
    # have no ceiling — hundreds of resolved ones on a long review — and
    # the prompt goes to claude as one argument, held to 128 KiB, and is read
    # at every turn. None outside a feature's tree: everything inline.
    folder = pr_folder(cwd)
    # The parts written only when they do not fit: one left from an earlier
    # snapshot would sit there, out of date, beside the current ones.
    for name in ("left.md", "unposted.md"):
        if folder and os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    # A resolved thread is shown only where a thread is still open on the same
    # file: there a new finding can undo an earlier fix. Once that happened
    # three times in one chain (sweep, guard, action, guard again), each round
    # in a fresh session that could not see what the last one settled.
    open_paths = {t["path"] for t in threads}
    nearby = [r for r in resolved if r["path"] in open_paths]
    if resolved:
        out.append("%d review thread%s already resolved: what they asked for is "
                   "done.%s" % (len(resolved), "" if len(resolved) == 1 else "s",
                                " All of them, by file (a heading with its path), are in "
                                "`%s`." % pr_file("resolved.md") if folder else ""))
        out.append("")
    by_path = {}
    for r in resolved:
        by_path.setdefault(r["path"], []).append(r)
    resolved_md, at = resolved_lines(pr, resolved)
    nearby_full = ["- `%s:%s` %s → %s" % (r["path"], r["line"], r["finding"],
                                         r["resolution"] or "closed with no reply")
                   for r in nearby]
    if nearby and fits(nearby_full, RESOLVED_INLINE_MAX, folder):
        out.append("Resolved on the files that still have open threads. A fix "
                   "that would undo one of these is a reversal, not a fix:")
        out.append("")
        out += nearby_full
        out.append("")
    elif nearby:
        out.append("%d resolved threads on the files that still have open threads. A fix "
                   "that would undo one of these is a reversal, not a fix: before you "
                   "change one of these files, read its section of `%s` (the lines "
                   "given, with offset and limit):" % (len(nearby), pr_file("resolved.md")))
        out.append("")
        out += ["- `%s` — %d, lines %d–%d" % (path, len(by_path[path]), at[path],
                                             at[path] + len(by_path[path]) + 1)
                for path in sorted({r["path"] for r in nearby})]
        out.append("")
    discussion = []
    for c in issue_comments:
        author = ((c.get("author") or {}).get("login")) or "?"
        body = (c.get("body") or "").strip()
        if body:
            discussion.append((author, body))
    full = []
    for author, body in discussion:
        full += ["**Discussion — %s:**" % author, "", body, ""]
    if fits(full, DISCUSSION_INLINE_MAX, folder):
        out += full
    else:
        out.append("**The pull request's discussion** — %d comments, too long to show "
                   "here: each in full under its number in `%s`. Read the ones you act on."
                   % (len(discussion), pr_file("discussion.md")))
        out.append("")
        # The latest ones while they fit: a recent word from the person is
        # what a session must not miss.
        topics = []
        for k in range(len(discussion), 0, -1):
            author, body = discussion[k - 1]
            line = "- %d. %s — %s" % (k, author, headline(body))
            if not fits(topics + [line], INDEX_INLINE_MAX, folder):
                break
            topics.insert(0, line)
        if len(topics) < len(discussion):
            out.append("The latest %d; the %d before them are in the file only."
                       % (len(topics), len(discussion) - len(topics)))
            out.append("")
        out += topics
        out.append("")
    # A night session's proposals are not the person's decisions: listed
    # apart, left alone at night, asked about first by day (review.md).
    proposals = [t for t in mine if NIGHT_MARK in (decided.get(t["url"]) or "")]
    mine = [t for t in mine if t not in proposals]
    if proposals:
        out.append("**Left at night for the person to confirm.** A night session "
                   "proposed leaving these; the person has not answered. At night leave "
                   "them as they are; by day ask about each first, as review.md says for "
                   "the threads left at night:")
        out.append("")
        for t in proposals:
            out.append("- `%s:%s` %s — %s" % (t["path"], t["line"], t["url"],
                                              decided.get(t["url"]) or ""))
        out.append("")
    left = ["- `%s:%s` %s — %s" % (t["path"], t["line"], t["url"],
                                   decided.get(t["url"]) or "leave as it is") for t in mine]
    if mine and fits(left, LEFT_INLINE_MAX, folder):
        out.append("**Left as they are by the person — theirs to resolve on GitHub.** "
                   "They decided these in an earlier session. Don't fix them and "
                   "don't ask about them again; list them, with their links, under "
                   "\"Resolve on GitHub yourself\" in your report:")
        out.append("")
        out += left
        out.append("")
    elif mine:
        write_pr_file(folder, "left.md", ["# Review threads the person left as they are "
                                          "on pull request #%s — not to be fixed, theirs "
                                          "to resolve on GitHub" % pr, ""] + left)
        out.append("**%d threads left as they are by the person — theirs to resolve on "
                   "GitHub**, listed with their links in `%s`. They decided these in an "
                   "earlier session. Don't fix them and don't ask about them again; list "
                   "them, with their links, under \"Resolve on GitHub yourself\" in your "
                   "report." % (len(mine), pr_file("left.md")))
        out.append("")
    shown = [t for t in threads if (t["comments"] or [{"body": ""}])[0]["body"]]
    threads_md = ["# Open review threads of pull request #%s" % pr, ""]
    for k, t in enumerate(shown, 1):
        threads_md.append("## %d. `%s:%s`" % (k, t["path"], t["line"]))
        threads_md.append("")
        threads_md += thread_text(t, proposed)
    numbered = list(enumerate(shown, 1))
    # The threads a night left for the person come first, in any layout:
    # review.md has them asked about before anything else.
    asked = [(k, t) for k, t in numbered if t.get("url") in proposed]
    rest = [(k, t) for k, t in numbered if t.get("url") not in proposed]
    lead = []
    if asked:
        lead += ["**Left at night for the person to confirm — ask about each of these "
                 "first, before anything else, as review.md says for the threads left at "
                 "night.**", ""]
        lead += thread_layout(asked, proposed, folder, "of these threads")
    if rest:
        out += thread_layout(rest, proposed, folder,
                             "open review threads" if not asked else "other open review threads",
                             len("\n".join(lead).encode("utf-8")))
    out[lead_at:lead_at] = lead
    if folder and not unread:
        write_pr_file(folder, "threads.md", threads_md)
        write_pr_file(folder, "resolved.md", resolved_md)
    if folder:
        # From the pull request's view, read whether or not the threads were.
        disc_md = ["# The discussion of pull request #%s" % pr, ""]
        for k, (author, body) in enumerate(discussion, 1):
            disc_md += ["## %d. %s" % (k, author), "", body, ""]
        write_pr_file(folder, "discussion.md", disc_md)

    lost = unposted_findings(cwd, repo, view.get("headRefOid") or "",
                             view.get("statusCheckRollup") or [], issue_comments)
    if lost:
        run_id, reports = lost
        out.append("### Review findings that reached no thread")
        out.append("")
        out.append("The findings check says some of the last run's findings reached "
                   "neither a thread nor a comment of their own. This is the run's whole "
                   "report, from the log of run %s — no need to fetch it. Those listed "
                   "above are the same findings: answer them there. Treat each of the "
                   "others like a review thread: fix it, or say in your report why not. "
                   "It has no thread to reply in or resolve; the next review run reads "
                   "the same range again." % run_id)
        out.append("")
        body = []
        for text in reports:
            body += [text, ""]
        if fits(body, DISCUSSION_INLINE_MAX, folder):
            out += body
        else:
            write_pr_file(folder, "unposted.md", body)
            out.append("The report is too long to show here: it is in `%s`; read it whole."
                       % pr_file("unposted.md"))
            out.append("")

    return "\n".join(out).rstrip("\n")


def feature_in_history(cwd, base="main"):
    """Whether .sclaude/local/feature/ got into the branch's commits — a block for step 3, or
    empty. <base> is the branch the pull request goes into: a part of a split
    feature goes into the feature's common branch (parts.sh).

    The check is deterministic and almost always clean, so the block appears
    only when there is something to talk about: a prompt with an "all clean"
    paragraph is bytes for nothing.
    """
    try:
        done = subprocess.run(
            ["git", "log", "origin/%s..HEAD" % (base or "main"), "--name-only", "--format="],
            cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    if done.returncode != 0:
        return ""
    hits = sorted({line for line in done.stdout.splitlines()
                   if line.startswith(".sclaude/local/feature/") or line == ".sclaude/local/feature"})
    if not hits:
        return ""
    return (
        "**The `.sclaude/local/feature/` directory got into the branch history** — here's "
        "what shows up in the commits:\n\n%s\n\nStrip it from the branch "
        "history before opening the pull request."
        % "\n".join("- `%s`" % h for h in hits)
    )


# The name of the check the review workflow writes after every run: `success`
# with no unresolved finding left on the pull request, `failure` otherwise. Its
# `external_id` is "reviewed" only when the review actually read the commits —
# the workflow-validation skip succeeds in seconds and is marked "not-reviewed".
#
# The workflow writes it twice under this one name: a check run, which is the
# record (the mark, the title and summary read below), and a commit status,
# which is the signal — the check run can land in a check suite the rollup
# hides. In the rollup the status carries the name as `context`, not `name`.
#
# Coupled with `FINDINGS_CHECK` in the project's claude-code-review.yml, which
# writes it and looks its own marks up by it: change both or neither.
# Every string a product's review workflow must write is listed for products
# in docs/setup.md ("What sclaude reads from your review workflow") and shown
# in sclaude/templates/claude-code-review.yml; tests/review-contract.py checks
# both carry them.
FINDINGS_CHECK = "Counts Green/Red sign based on open review comments — whole PR (no AI)"


def names_review(name):
    """Whether a check's name has "review" in it as a word, the findings check
    aside: that one is written by the review, it is not the review.

    As a word: Vercel's "Preview Comments" check contains the letters, and
    matching them left a project with no review workflow waiting the full
    REVIEW_WAIT_MAX on every feature.
    """
    name = (name or "").lower()
    return (name != FINDINGS_CHECK.lower()
            and re.search(r"(^|[^a-z])review([^a-z]|$)", name) is not None)


def review_read_head(cwd, view):
    """Whether the review in Actions has finished on the pull request's head,
    and that head is the checkout's: what it left open, it has read."""
    if not view:
        return False
    try:
        local = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd,
                               capture_output=True, text=True,
                               timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    if not local or view.get("headRefOid") != local:
        return False
    return any(is_claude_review(c.get("name") or "", c.get("workflowName") or "")
               and not running(c) for c in view.get("statusCheckRollup") or [])


def is_claude_review(name, workflow=""):
    """Whether a check is the Claude review job. The job's own name need not say
    "Claude" — "Review — delta, …" does not — so its workflow's name counts.
    """
    return names_review(name) and "claude" in ("%s %s" % (name, workflow)).lower()

GREEN = ("SUCCESS", "NEUTRAL", "SKIPPED")


def running(check):
    """Whether a rollup entry has not finished: a check run not completed, or
    a commit status still pending."""
    status = (check.get("status") or "").upper()
    state = (check.get("conclusion") or check.get("state") or "").upper()
    return bool(status and status != "COMPLETED") or state in ("PENDING", "EXPECTED", "")


def red_checks(rollup):
    """The names of the finished checks that are not green, in rollup order."""
    red = [c.get("name") or c.get("context") or "?" for c in rollup
           if (c.get("conclusion") or c.get("state") or "").upper() not in GREEN]
    # The findings verdict comes as a check run and a status: it is one check.
    return [r for i, r in enumerate(red) if r != FINDINGS_CHECK or FINDINGS_CHECK not in red[:i]]


# How long after a push GitHub may take to register a pull request's checks.
CHECKS_GRACE_SECONDS = 300


def recent(created, cwd):
    """Whether the PR was opened, or HEAD committed, within the grace period."""
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)
    stamps = []
    opened = parse_ts(created)
    if opened:
        stamps.append(opened)
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI"], cwd=cwd,
                             capture_output=True, text=True, timeout=30).stdout.strip()
        committed = parse_ts(out)
        if committed:
            stamps.append(committed)
    except (OSError, subprocess.SubprocessError):
        pass
    if not stamps:
        return False
    return (now - max(stamps)).total_seconds() < CHECKS_GRACE_SECONDS


def review_state(cwd, pr, repo):
    """Whether step 4 has anything open on the pull request, as one word.

    clean    the review ran on the pushed head, left nothing open, every check
             is green, and no person has said anything: no session is needed.
    unreviewed  as clean, except that the workflow skipped the review on
             purpose (marked "not-reviewed"): nothing to answer, and nothing a
             session could do to have it run. `unreviewed: label` when the
             `no-review` label skipped it, which may be sclaude's own left
             over (review_close_gate). `unreviewed: no workflow` when the
             repository has no review workflow at all (no_review_workflow).
    unfinished  the review on the pushed head did not finish, for any of the
             causes at UNFINISHED_TITLE, with nothing else open: no
             session could answer it; the review is run again (the gate).
    dirty    something to answer — a red check, an open finding, a comment.
    pending  checks are still running, or not registered yet: ask again later.
    unknown  this cannot be decided: the head is not pushed, the project has
             no findings check, or the review did not really run. The session
             opens, as it always did.

    Conservative on purpose. A wrong "clean" skips the only look at review
    comments the cycle has; a wrong "unknown" costs one session.
    """
    view = pr_view(cwd, pr, "headRefOid,statusCheckRollup,createdAt")
    if view is None:
        return "unknown"
    head = view.get("headRefOid") or ""
    try:
        local = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd,
                               capture_output=True, text=True,
                               timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if not head or head != local:
        return "unknown"

    rollup = view.get("statusCheckRollup") or []
    # Right after the pull request opens, or the head is pushed, GitHub has not
    # registered its checks yet, and an empty list would read as "everything
    # green". But a repository with no checks at all has an empty list for
    # ever, and waiting on it would cost the whole REVIEW_WAIT_MAX on every
    # feature. So an empty list is "pending" only for a few minutes after the
    # latest of the two moments, and "unknown" after that.
    local = review_mode(cwd) == "local"
    # Just after a push nothing may be registered yet, a deployment check
    # included; past that, an empty list is "no checks" — which a project
    # reviewed here, with Actions left out, may well have.
    if not rollup and recent(view.get("createdAt"), cwd):
        return "pending"
    if any(running(c) for c in rollup):
        return "pending"
    # No checks at all: a repository with no review workflow either, which
    # the mark below reads (no_review_workflow), with what people said.
    absent = no_review_workflow(cwd, pr, repo, rollup, view.get("createdAt"))
    if absent == "wait":
        return "pending"
    if not rollup and not local and absent != "none":
        return "unknown"
    # Somebody's own review — a person writing a comment — is not in the
    # findings check, and neither is a red build. The findings check itself is
    # judged below, where it can be told whether its red is still true.
    for c in rollup:
        state = (c.get("conclusion") or c.get("state") or "").upper()
        if state not in GREEN and (c.get("name") or c.get("context") or "") != FINDINGS_CHECK:
            return "dirty"

    # Reviewed on this machine: sclaude ran that review before asking, and no
    # findings check is written on GitHub. With nothing to wait for and no
    # Actions check counted, only what people said is left to read below.
    latest = {} if local else findings_run(cwd, repo, head)
    if latest is None:
        return "unknown"
    reviews = [c for c in rollup if names_review(c.get("name"))]
    unfinished = False
    if local:
        mark = "not-reviewed"
    elif not latest and label_skip(rollup):
        # The workflow skipped the review by its condition — the `no-review`
        # label, which a project whose review is not GitHub's puts on every
        # pull request (local_review.sh). No findings check will come: waiting
        # for one cost the whole REVIEW_WAIT_MAX. What people said is still
        # read below; nothing else is, so it is "unreviewed" at best — unless
        # a pass here read the head (the gate reads one a leftover label had
        # skipped, review_label_lift). Said as the label's, which the gate
        # tells from the workflow's own skip.
        mark = "reviewed" if read_here(cwd, pr, head) else "label"
    elif not latest and not reviews and absent == "none":
        # A repository with no review workflow: no session can make one run,
        # and one opened for it found nothing to do. Said as not reviewed —
        # unless a pass here read the head.
        mark = "reviewed" if read_here(cwd, pr, head) else "none"
    elif not latest:
        # The review job may still be about to write it; a project without the
        # workflow never will. A review check in the rollup tells them apart.
        return "pending" if reviews else "unknown"
    elif (latest.get("status") or "") != "completed":
        return "pending"
    elif (latest.get("conclusion") or "") != "success":
        # Red only for threads the person kept or resolved by hand is nothing
        # for a session: close_state answers for those (see YOURS_FILE). Nor
        # is red for a review that did not finish, with no thread open but the
        # person's: a session would find nothing to fix, and the review is
        # what has to run again. Their kept threads go as they do on a clean
        # way in — reported as the step closes; the way out waits for them.
        threads, _ = open_threads(cwd, pr, repo)
        rest = split_yours(cwd, threads or [])[1]
        if threads is not None and not rest and review_unfinished(latest):
            unfinished = True
        elif threads is None or rest or not findings_explained(
                cwd, repo, head, {t["url"] for t in rest}, latest):
            return "dirty"
    # Marked "not-reviewed": the workflow skipped the review on purpose (its own
    # file differs from main's). No session can make it run, and one opened for
    # it only says so — so this is "unreviewed", which closes the step the way
    # "clean" does, saying the pull request was not reviewed. Anything else
    # without "reviewed" (an older workflow, no mark) stays "unknown".
    if latest:
        mark = latest.get("external_id") or ""
    if mark not in ("reviewed", "not-reviewed", "label", "none"):
        return "unknown"

    # What people said. The bot's own words are covered by the findings check
    # above — its inline findings are what it counts, and its "No issues found"
    # summary is not a request for anything.
    # A review run on this machine posts under the person's own account; its
    # findings and replies carry LOCAL_SIGNATURE, and are the review's words.
    def human(rows):
        found = finding_links(rows or [])
        return [r for r in (rows or []) if isinstance(r, dict)
                and ((r.get("user") or {}).get("type") or "") != "Bot"
                and not signed_locally(r.get("body"))
                # The review's finding and what answers it, not talk: counted
                # with the threads wherever those are read (review_threads).
                and not finding_of(r, found)]

    base = "repos/%s" % repo
    comments = gh_list("%s/issues/%s/comments" % (base, pr), cwd)
    inline = gh_list("%s/pulls/%s/comments" % (base, pr), cwd)
    reviews = gh_list("%s/pulls/%s/reviews" % (base, pr), cwd)
    if comments is None or inline is None or reviews is None:
        return "unknown"
    if human(comments) or human(inline):
        return "dirty"
    for r in human(reviews):
        if (r.get("state") or "") == "CHANGES_REQUESTED" or (r.get("body") or "").strip():
            return "dirty"
    if unfinished:
        return "unfinished"
    if mark == "label":
        return "unreviewed: label"
    if mark == "none":
        return "unreviewed: no workflow"
    return "clean" if mark == "reviewed" else "unreviewed"


# The Claude review job that could not review on GitHub: the subscription the
# workflow runs under ran out (two features' worth of reviews do it), or the
# account's Actions minutes did and the job never started. Nothing in the diff
# caused either and no session can fix it, so the feature's review moves to
# this machine (review_fallback_switch in review_round.sh). Read from the
# job's log, where the action leaves its result — `api_error_status: 429`,
# claude's own "You've hit your … limit · resets 4am (Europe/Lisbon)", an API
# key's "Credit balance is too low" — and, for a job that never started and
# has no log, from the check run's annotations, where GitHub says why. A
# third cause is the runner's: it could not reach the network while the job
# set itself up, and apt stopped on packages it could not fetch — so the job
# ended before any review began.
QUOTA_429 = re.compile(r'api_error_status"?\s*[:=]\s*429')
# Any limit's name: "session", "weekly", "usage", "5-hour", "Opus"... — a
# name missed here reads the limit's answer as a refused review, run again
# every few minutes until the gate gives up, instead of waited out.
QUOTA_LIMIT = re.compile(r"hit your (?:[\w-]+ )?limit")
QUOTA_RESETS = re.compile(
    r"resets (?:([A-Z][a-z]{2}) (\d{1,2}), )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)"
    r"(?: \(([^)]+)\))?")
QUOTA_CREDIT = re.compile(r"credit balance is too low", re.I)
MINUTES = re.compile(r"job was not started because|spending limit needs to be increased"
                     r"|locked due to a billing issue", re.I)
# apt's own fatal lines, `E: …`: its `W: Failed to fetch … Temporary failure
# resolving` is a warning it carries on past, and a reviewer's tool may print
# "Could not resolve host" in a job that went red for another reason.
RUNNER = re.compile(r"^(?:\S+\s+)?E: (?:Failed to fetch .*Temporary failure resolving"
                    r"|Unable to fetch some archives)", re.M)
JOB_LINK = re.compile(r"/actions/runs/(\d+)/job/(\d+)")


def job_log(cwd, repo, job):
    """An Actions job's log, or None.

    The review job's log is full of the reviewer's colour codes, and gh 2.102
    refuses to print such a response — "the response contains terminal escape
    sequences" — and exits 1 unless told --allow-escape-sequences. Without the
    flag every log read here came back None, silently. An older gh does not know
    the flag, so it is tried without it too.
    """
    path = "repos/%s/actions/jobs/%s/logs" % (repo, job)
    return (gh(["api", "--allow-escape-sequences", path], cwd=cwd)
            or gh(["api", path], cwd=cwd))


def quota_reset(text, now=None):
    """When a "resets 6:50pm (Europe/Lisbon)" in `text` comes: seconds since
    the epoch, or 0 when there is none or it cannot be read.

    Without a date it is the next such time after `now`; with one ("Oct 10,
    4am"), that day in the current year.
    """
    import datetime
    found = QUOTA_RESETS.search(text or "")
    if not found:
        return 0
    month, day, hour, minute, half, zone = found.groups()
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(zone or "UTC")
    except Exception:
        return 0
    hour = int(hour) % 12 + (12 if half == "pm" else 0)
    minute = int(minute or 0)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    local = now.astimezone(tz)
    if month:
        try:
            moment = datetime.datetime.strptime(
                "%d %s %s %d %d" % (local.year, month, day, hour, minute),
                "%Y %b %d %H %M").replace(tzinfo=tz)
        except ValueError:
            return 0
        # "resets Jan 2" read on Dec 30 is next year's.
        if moment < local - datetime.timedelta(days=1):
            moment = moment.replace(year=moment.year + 1)
    else:
        moment = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if moment <= local:
            moment += datetime.timedelta(days=1)
    return int(moment.timestamp())


def job_annotations(cwd, repo, job):
    """The messages GitHub annotated a job's check run with, as one text; ""
    when there are none or they cannot be read. A job's id is its check run's."""
    data = gh_json(["api", "repos/%s/check-runs/%s/annotations" % (repo, job)], cwd=cwd)
    if not isinstance(data, list):
        return ""
    return "\n".join(str(a.get("message") or "") for a in data if isinstance(a, dict))


def review_fallback(cwd, pr, repo):
    """("quota", reset, run), ("minutes", 0, run) or ("runner", 0, run) for a Claude review job
    on the PR that could not review on GitHub, or None. `reset` is when
    Claude's limit resets, seconds since the epoch, 0 when unknown; `run` the
    job's workflow run, for a rerun once the limit has reset.

    Asked of the pull request as GitHub has it: the review's checks are read
    before review_mode would take them out for a feature reviewed here."""
    data = gh_json(["pr", "view", str(pr), "--json", "statusCheckRollup"], cwd=cwd)
    if not isinstance(data, dict):
        return None
    for c in data.get("statusCheckRollup") or []:
        if not is_claude_review(c.get("name") or "", c.get("workflowName") or ""):
            continue
        if (c.get("conclusion") or c.get("state") or "").upper() not in ("FAILURE", "TIMED_OUT"):
            continue
        link = JOB_LINK.search(c.get("detailsUrl") or c.get("link") or "")
        if not link:
            continue
        if MINUTES.search(job_annotations(cwd, repo, link.group(2))):
            return "minutes", 0, link.group(1)
        log = job_log(cwd, repo, link.group(2))
        if not log:
            continue
        if MINUTES.search(log):
            return "minutes", 0, link.group(1)
        # A bare 429 may be a rate limit gone in a minute: only with the
        # reset it names, or claude's own words for a spent limit.
        if ((QUOTA_429.search(log) and QUOTA_RESETS.search(log))
                or QUOTA_LIMIT.search(log) or QUOTA_CREDIT.search(log)):
            # Counted from when the job stopped, not from now: a "resets 4am"
            # read at five has reset already, and is not tomorrow's.
            return "quota", quota_reset(log, parse_ts(c.get("completedAt"))), link.group(1)
        if RUNNER.search(log):
            return "runner", 0, link.group(1)
    return None


def unpushed(cwd, view):
    """How many commits here an open pull request does not carry; 0 otherwise.

    The one definition of "the branch is pushed", for step 3's closing and
    step 4's. Commits on no remote branch, not "HEAD differs from the pull
    request's head": a head that moved ahead — GitHub's "Update branch", a
    push from another machine — differs too, and no push from here can fix
    that. A pull request that is closed or merged carries nothing more, and
    is not asked.
    """
    if view is None or (view.get("state") or "") != "OPEN":
        return 0
    try:
        out = subprocess.run(["git", "rev-list", "--count", "HEAD", "--not", "--remotes"],
                             cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return 0
    count = out.stdout.strip()
    return int(count) if out.returncode == 0 and count.isdigit() else 0


def behind_head(cwd, head):
    """Whether `head` is an older commit of this branch: an ancestor of HEAD
    and not HEAD itself. A head this tree does not have, or one that moved
    ahead (GitHub's "Update branch"), is not."""
    try:
        local = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True,
                               text=True, timeout=30).stdout.strip()
        if not local or local == head:
            return False
        return subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], cwd=cwd,
                              capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def close_state(cwd, pr, repo):
    """Whether step 4 may close, as one line: `ok`, `pending`, `open: <why>`,
    `yours: <n>` when only threads the person decided to keep are open,
    `unreviewed` when nothing is open but nobody reviewed the head
    (skipped_unread; `unreviewed: label` when the label skipped it,
    `unreviewed: no workflow` when nothing in Actions reviews it at all),
    `gone: merged` or `gone: closed` for a pull request no longer open, and
    `unknown` when GitHub did not answer about it.

    Narrower than review_state, which asks whether a session is needed at all
    and counts any comment a person ever left. This asks only whether the
    review has finished with this head and left anything open: a check still
    running, a red one (the findings check among them), or a review thread not
    resolved. Neither `gone` nor `unknown` holds the step — it closed on a
    human's word before this existed, and a network fault must not hold it
    shut — but each is its own word, so that the gate says why it closed
    rather than calling it a clean review, and owes no polish round on a pull
    request that is gone (review_polish_due).
    """
    view = pr_view(cwd, pr, "headRefOid,statusCheckRollup,state,createdAt")
    if view is None:
        return "unknown"
    state = (view.get("state") or "").upper()
    if not state:
        return "unknown"
    if state != "OPEN":
        return "gone: " + state.lower()
    ahead = unpushed(cwd, view)
    if ahead:
        return "open: %d commit(s) here are not pushed, so the pull request does not carry them" % ahead
    # Pushed, and GitHub still names the commit before it as the head: for a
    # few seconds after a push the pull request answers with the old head, its
    # checks all green and its review long done. Once a friction review pushed
    # its commit after the last round, this read `ok` within the same minute,
    # step 4 closed, and the review of that push left two threads on a pull
    # request nobody was watching any more.
    head = view.get("headRefOid") or ""
    if head and behind_head(cwd, head):
        if recent(None, cwd):
            return "pending"
        return ("open: PR #%s still names %s as its head, behind this branch"
                % (pr, head[:8]))
    rollup = view.get("statusCheckRollup") or []
    if not rollup and recent(view.get("createdAt"), cwd):
        return "pending"
    if any(running(c) for c in rollup):
        return "pending"
    absent = no_review_workflow(cwd, pr, repo, rollup, view.get("createdAt"))
    if absent == "wait":
        return "pending"
    if not rollup and review_mode(cwd) != "local" and absent != "none":
        return "ok"
    # The session no longer waits for the review: the gate does, here. A
    # fast CI finishes before the review's check even registers on the head,
    # and the findings check comes after the review — read as "nothing
    # running", the step closed on a push nobody had reviewed.
    if review_mode(cwd) != "local" and not review_finished(cwd, pr, repo, head, rollup):
        return "pending"
    red = red_checks(rollup)
    threads, _ = open_threads(cwd, pr, repo)
    mine, threads = split_yours(cwd, threads or [])
    # The findings check alone red, for a review that did not finish, and no
    # thread open: nothing for a session — the gate runs the review again,
    # once the person's own threads (`yours`) and any other red are dealt with.
    if (FINDINGS_CHECK in red and not threads and review_mode(cwd) != "local"
            and review_unfinished(findings_run(cwd, repo, head))):
        if red == [FINDINGS_CHECK] and not mine:
            return "unfinished"
        red.remove(FINDINGS_CHECK)
    if FINDINGS_CHECK in red and findings_explained(
            cwd, repo, view.get("headRefOid") or "", {t["url"] for t in threads}):
        red.remove(FINDINGS_CHECK)
    why = []
    if red:
        why.append("red: " + ", ".join(red))
    if threads:
        why.append("%d review thread(s) open" % len(threads))
    if why:
        return "open: " + "; ".join(why)
    # Only what the person decided to leave is open: nothing for a session,
    # and the step waits for their hand on GitHub. See YOURS_FILE.
    if mine:
        return "yours: %d" % len(mine)
    # Nothing open, and nobody read this head: a skipped review is green in
    # the rollup, and read as `ok` the step closed saying the review workflow
    # had answered. The gate decides what a skip means (review_close_gate).
    skip = review_mode(cwd) != "local" and skipped_unread(cwd, pr, repo, head, rollup)
    if skip:
        return "unreviewed: label" if skip == "label" else "unreviewed"
    # Nothing in Actions reviews it at all: closed as `ok`, the step said the
    # review had answered, and the pull request was merged unread.
    if absent == "none" and not read_here(cwd, pr, head):
        return "unreviewed: no workflow"
    return "ok"


def no_review_workflow(cwd, pr, repo, rollup, created=None):
    """Under `review: github`, whether nothing in Actions will review this
    pull request: `none` when no active workflow has a review word in its
    name or file and no review check is on any of its commits
    (reviewed_before); `wait` for that within the grace after a push, when
    the check may not be registered yet; empty otherwise, or when any of it
    cannot be read."""
    if review_mode(cwd) != "github":
        return ""
    if any(names_review(c.get("name") or c.get("context")) for c in rollup):
        return ""
    # The one call first: it settles most repositories, which have a review
    # workflow, before the walk over the commits' checks.
    flows = gh_list("repos/%s/actions/workflows" % repo, cwd, key="workflows")
    if flows is None:
        return ""
    def a_review(w):
        words = "%s %s" % (w.get("name") or "", os.path.basename(w.get("path") or ""))
        return names_review(re.sub(r"[-_.]", " ", words))
    if any((w.get("state") or "") == "active" and a_review(w)
           for w in flows if isinstance(w, dict)):
        return ""
    before = reviewed_before(cwd, pr, repo)
    if before is None or before[0]:
        return ""
    return "wait" if recent(created, cwd) else "none"


def skipped_unread(cwd, pr, repo, head, rollup):
    """Whether nobody reviewed `head`, and why: `label` when the review in
    Actions skipped it by its condition (label_skip, no findings check on
    it), `workflow` when it marked its own skip `not-reviewed` on a green
    findings check (its file differs from main's) — the gate tells the two
    apart — None when it was reviewed, or a pass on this machine read it
    whole. A red `not-reviewed` is no skip: the workflow writes it for a
    review capped, unfinished or failed, which close_state answers by its
    red. What cannot be read is not a skip. No review check on the head, no
    review to have skipped: GitHub is not asked."""
    if not any(names_review(c.get("name") or c.get("context")) for c in rollup):
        return None
    run = findings_run(cwd, repo, head)
    if run is None:
        return None
    if run:
        kind = "workflow" if (run.get("external_id") or "") == "not-reviewed" \
            and (run.get("conclusion") or "") == "success" else None
    else:
        kind = "label" if label_skip(rollup) else None
    return kind if kind and not read_here(cwd, pr, head) else None


def label_skip(rollup):
    """Whether the review in Actions skipped the head by its condition, the
    `no-review` label: every review check SKIPPED (and, for the caller to
    ask, no findings check on it)."""
    states = [(c.get("conclusion") or c.get("state") or "").upper() for c in rollup
              if names_review(c.get("name") or c.get("context"))]
    return bool(states) and set(states) == {"SKIPPED"}


def read_here(cwd, pr, head):
    """Whether a pass on this machine read `head` whole (the review's journal):
    not a pass that stopped at its cap, nor one that followed up the files a
    run in Actions left unread."""
    from local_review import JOURNAL, rows
    return any(r["head"] == head and not r.get("more") and not r.get("followup") for r in
               rows(os.path.join(cwd or ".", JOURNAL), pr=pr, local_only=True))


# How many of the pull request's commits to look through for an earlier review.
CHECKS_HISTORY = 20


def reviewed_before(cwd, pr, repo):
    """(review, findings): whether any of the pull request's commits carries a
    review check, and a findings check; None when it cannot be read.

    This is what tells a project with a review workflow from one without: the
    head just pushed has no check yet in either, and waiting for a review that
    never comes would cost the full REVIEW_WAIT_MAX on every push — the trap
    names_review was once caught in. A rebase leaves no earlier commit to
    ask, so a review the journal holds for the pull request counts too.
    """
    view = gh_json(["pr", "view", str(pr), "--json", "commits"], cwd=cwd)
    if view is None:
        return None
    oids = [c.get("oid") for c in (view.get("commits") or []) if c.get("oid")]
    review = findings = False
    for oid in reversed(oids[-CHECKS_HISTORY:]):
        runs = gh_list("repos/%s/commits/%s/check-runs" % (repo, oid), cwd, key="check_runs")
        if runs is None:
            return None
        names = [r.get("name") or "" for r in runs]
        review = review or any(names_review(n) for n in names)
        findings = findings or FINDINGS_CHECK in names
        if review and findings:
            break
    if not review:
        from local_review import JOURNAL, rows
        review = any(r.get("source") == "github"
                     for r in rows(os.path.join(cwd or ".", JOURNAL), pr=pr))
    return review, findings


def review_finished(cwd, pr, repo, head, rollup):
    """Whether the review in Actions has finished with `head`: its check is
    on it and done, and the findings check the review writes after it has
    run — or the pull request never had a review to wait for. A review
    skipped on purpose writes no findings check, nor may one that ended red
    (on Claude's limit, waiting for approval): its red is the gate's to act
    on, at once. A cancelled one is finished only once the findings check
    is written. What cannot be read is finished, as close_state reads it: a
    network fault does not hold the step shut."""
    reviews = [c for c in rollup if names_review(c.get("name") or c.get("context"))]
    if reviews and any(running(c) for c in reviews):
        return False
    states = {(c.get("conclusion") or c.get("state") or "").upper() for c in reviews}
    # Any end that is not green is the gate's red, cancelled aside: a run a
    # concurrency group cancelled is out of the rollup already (superseded),
    # and one cancelled by hand is waited for until the findings check is
    # written, which the workflow does after a cancelled review too.
    if reviews and (states == {"SKIPPED"} or states - set(GREEN) - {"CANCELLED"}):
        return True
    before = reviewed_before(cwd, pr, repo)
    if before is None:
        return True
    expect_review, expect_findings = before
    if not reviews:
        return not expect_review
    if not expect_findings:
        return True
    run = findings_run(cwd, repo, head)
    return run is None or (bool(run) and (run.get("status") or "") == "completed")


def findings_run(cwd, repo, head):
    """The findings check's latest run on `head`: a dict, {} when there is
    none, None when GitHub cannot be read."""
    from urllib.parse import quote
    runs = gh_json(["api", "repos/%s/commits/%s/check-runs?check_name=%s"
                    % (repo, head, quote(FINDINGS_CHECK, safe=""))], cwd=cwd)
    if runs is None:
        return None
    found = [r for r in (runs.get("check_runs") or []) if r.get("name") == FINDINGS_CHECK]
    return found[0] if found else {}


# `sclaude checks`: the wait after a push in step 4, one command and bounded.
#
# The review check registers last: the review job waits for a gate job, so its
# check appears only once the gate has finished, and the findings check later
# still, from a job that waits for the review. `gh pr checks --watch` returns
# when the checks it can see have finished, which right after a push is often
# before either exists — and the session read the rest as final. A loop of the
# session's own waiting for the review fixed that and opened two worse faults:
# with no limit it waited for ever on a push that starts no review (`[skip
# ci]`, the workflow disabled), and with one it stopped quietly, read the
# checks it had as final, and the last push went unreviewed with nobody told.
#
# That wait is not the session's any more: step 4's gate waits for the
# review once the session has ended (review_finished in close_state). The
# session waits only for the other checks — the build, the tests, a
# deployment — bounded by REVIEW_WAIT_MAX, and runs out aloud. Its answer is a line
# starting with one of the words in CHECKS_VERDICTS, and the exit code next to
# it; sclaude/prompts/review.md tells the session what each means.
CHECKS_GREEN, CHECKS_RED, CHECKS_NOT_DONE, CHECKS_UNREADABLE = 0, 1, 3, 4
CHECKS_VERDICTS = {
    CHECKS_GREEN: "green",
    CHECKS_RED: "red",
    CHECKS_NOT_DONE: "not finished",
    CHECKS_UNREADABLE: "could not read",
}
# Reads that may fail in a row before the wait gives up: one blip in half an
# hour of polling is not worth an answer, a network that stays down is.
CHECKS_READ_RETRIES = 4
def wait_checks(cwd, pr, repo, limit, period, say=None, clock=None, sleep=None):
    """Wait for the pull request's checks after a push; the exit code, and the
    verdict line printed last. See CHECKS_VERDICTS for the codes.

    Never for the review: wherever it runs, step 4's gate waits for it, or
    runs it, once the session has ended (review_close_gate), and brings back
    what it finds. So the review's own checks — its jobs, @claude's, the
    findings check — are left out here, and the rest is waited for up to
    `limit` seconds: the build, the tests, a deployment.
    """
    import time
    say = say or (lambda line: (sys.stdout.write(line + "\n"), sys.stdout.flush()))
    clock = clock or time.monotonic
    sleep = sleep or time.sleep

    def span(seconds):
        return "%d min" % round(seconds / 60) if seconds >= 60 else "%d s" % seconds

    def table(rollup):
        for name, state, *_rest in checks_table(rollup):
            say("  %-12s %s" % (state or "PENDING", name))

    def verdict(code, text, rollup=None):
        if rollup:
            table(rollup)
        say("%s: %s" % (CHECKS_VERDICTS[code], text))
        return code

    started, failures, rollup, head = clock(), 0, [], ""
    say("Waiting up to %s for the checks; the review is not waited for here — "
        "sclaude waits for it once this session ends." % span(limit))
    while True:
        view = pr_view(cwd, pr, "headRefOid,statusCheckRollup,state,createdAt")
        if view is None:
            failures += 1
            if failures >= CHECKS_READ_RETRIES:
                return verdict(CHECKS_UNREADABLE, "GitHub did not answer about PR #%s "
                               "%d times in a row; the checks are unknown." % (pr, failures),
                               rollup)
        else:
            failures = 0
            if (view.get("state") or "") != "OPEN":
                return verdict(CHECKS_UNREADABLE, "PR #%s is %s, not open."
                               % (pr, (view.get("state") or "unknown").lower()))
            ahead = unpushed(cwd, view)
            if ahead:
                return verdict(CHECKS_UNREADABLE, "%d commit(s) here are not pushed: "
                               "push first, then wait." % ahead)
            head = view.get("headRefOid") or ""
            rollup = without_review(view.get("statusCheckRollup") or [])
            # For a few seconds after a push the pull request still names the
            # commit before it, its checks long finished: see close_state.
            stale = bool(head) and behind_head(cwd, head)
            if stale and not recent(None, cwd):
                return verdict(CHECKS_UNREADABLE, "PR #%s still names %s as its head, "
                               "behind this branch." % (pr, head[:7]))
            if not stale and checks_finished(rollup, view, cwd):
                red = red_checks(rollup)
                if red:
                    return verdict(CHECKS_RED, "on %s: %s." % (head[:7], ", ".join(red)),
                                   rollup)
                return verdict(CHECKS_GREEN, "every check on %s has finished green."
                               % head[:7], rollup)
        if clock() - started >= limit:
            return verdict(CHECKS_NOT_DONE, "the checks on %s are still running or queued "
                           "after %s." % (head[:7] or "the head", span(limit)), rollup)
        sleep(period)


def checks_finished(rollup, view, cwd):
    """Whether every check on the head has finished. An empty rollup is
    "not yet" just after a push, and "no checks" after that: see review_state."""
    if not rollup:
        return not recent(view.get("createdAt"), cwd)
    return not any(running(c) for c in rollup)


def findings_red_explained(cwd, pr, repo, view, nodes=None):
    """Whether the red findings check on the pull request in `view` has nothing
    in it for a session — findings_explained, given the threads still open
    other than the ones the person kept. False on anything unreadable."""
    head = (view or {}).get("headRefOid") or ""
    if not head or not repo:
        return False
    threads, _ = open_threads(cwd, pr, repo, nodes)
    if threads is None:
        return False
    rest = split_yours(cwd, threads)[1]
    return findings_explained(cwd, repo, head, {t["url"] for t in rest})


def findings_explained(cwd, repo, head, open_urls, run=None):
    """Whether the red findings check has nothing in it for a session.

    The check counts open threads when the review runs and is not run again
    when a thread is resolved by hand — its own summary says so: "A thread
    resolved by hand does not refresh this check". So after the person
    resolves the threads they kept, it stays red on a head with nothing open,
    and read as "red", it sent the work back to a session with nothing to fix.

    Explained when every finding it lists is either resolved by now or the
    person's (not in `open_urls`, the other open threads), and it lists them
    all — its title counts them. A check whose findings were lost
    (UNTHREADED_TITLE) is never explained: those are real findings nothing on
    the pull request stands for.
    """
    if run is None:
        run = findings_run(cwd, repo, head)
    if not run:
        return False
    output = run.get("output") or {}
    title = output.get("title") or ""
    counted = re.match(r"(\d+) unresolved review finding", title)
    links = set(re.findall(r"https://[^\s)\]]+#(?:discussion_r|issuecomment-)\d+", output.get("summary") or ""))
    if not counted or int(counted.group(1)) != len(links):
        return False
    return not (links & set(open_urls))


# The findings check's title when some of what the review found is nowhere it
# can read. Coupled with the project's claude-code-review.yml, like FINDINGS_CHECK.
UNTHREADED_TITLE = "reached neither a thread nor a comment"
# In the findings check's title when the review handed back before the
# code-review skill and every agent it started had finished, failed, was
# cancelled, or ran without the list of what was open before it, or GitHub did
# not answer when the open findings were counted: the check is red, marked
# "not-reviewed", and the head is not reviewed. Coupled the same way.
UNFINISHED_TITLE = "review did not finish"


def review_unfinished(run):
    """Whether a findings run is the review that did not finish: completed,
    red, not marked "reviewed", and saying so in its title."""
    if not run:
        return False
    title = (run.get("output") or {}).get("title") or ""
    return ((run.get("status") or "") == "completed"
            and (run.get("conclusion") or "") != "success"
            and (run.get("external_id") or "") != "reviewed"
            and UNFINISHED_TITLE in title)


def review_run_id(cwd, pr):
    """The workflow run of the Claude review job on the pull request's head,
    for a rerun; "" when the rollup names none. Not a skipped one: GitHub
    replays the event it had, the `no-review` label included, and skips it
    again."""
    view = pr_view(cwd, pr, "statusCheckRollup") or {}
    for c in view.get("statusCheckRollup") or []:
        if (not is_claude_review(c.get("name") or "", c.get("workflowName") or "")
                or (c.get("conclusion") or "").upper() == "SKIPPED"):
            continue
        link = JOB_LINK.search(c.get("detailsUrl") or c.get("link") or "")
        if link:
            return link.group(1)
    return ""
# A line of the review job's log carrying what the code-review skill returned.
SKILL_RESULT = re.compile(r'"content": ("Skill \\"code-review\\" completed.*")\s*,?\s*$')
SKILL_PREAMBLE = re.compile(r'^Skill "code-review" completed[^\n]*\n+(?:Result:\n)?')
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def unposted_findings(cwd, repo, head, rollup, comments):
    """(run id, [the review's reports]) for findings that reached no thread, or None.

    The review job hands the code-review skill a commit range, and with that
    target the skill ignores --comment: its findings come back as text and are
    posted nowhere. The job counts them as `unthreaded` and the findings check
    goes red saying so (UNTHREADED_TITLE). Once three review sessions in a row had to download the
    job log and grep it to learn what they were supposed to fix.

    Nothing when `claude` left a comment in another form than a finding's
    (<comments> has none of those): it is already in the snapshot.
    """
    if not head or any(((c.get("author") or {}).get("login") or "") == "claude"
                       for c in comments):
        return None
    run = findings_run(cwd, repo, head)
    if not run or UNTHREADED_TITLE not in ((run.get("output") or {}).get("title") or ""):
        return None
    for c in rollup:
        if not is_claude_review(c.get("name") or "", c.get("workflowName") or ""):
            continue
        link = JOB_LINK.search(c.get("detailsUrl") or c.get("link") or "")
        log = link and job_log(cwd, repo, link.group(2))
        if not log:
            continue
        reports = []
        for line in log.splitlines():
            m = SKILL_RESULT.search(ANSI.sub("", line))
            if not m:
                continue
            try:
                text = json.loads(m.group(1))
            except ValueError:
                continue
            text = SKILL_PREAMBLE.sub("", text).strip()
            if text:
                reports.append(text)
        if reports:
            return link.group(1), reports
    return None


def yours_open(cwd, pr, repo):
    """The person's threads still open, as lines "link<TAB>path:line<TAB>decision"."""
    threads, _ = open_threads(cwd, pr, repo)
    decided = yours(cwd)
    return ["%s\t%s:%s\t%s" % (t["url"], t["path"], t["line"], decided.get(t["url"]) or "")
            for t in split_yours(cwd, threads or [])[0]]


def night_yours(cwd, pr, repo):
    """How many of the person's open threads a night session left for them
    to confirm (NIGHT_MARK in the decision)."""
    return sum(1 for line in yours_open(cwd, pr, repo)
               if NIGHT_MARK in line.split("\t", 2)[-1])


def pair(got):
    """Two counts on a line, or nothing for None."""
    return "%d %d\n" % got if got is not None else ""


def listed(items):
    return "".join(line + "\n" for line in items)


def fallback_line(got):
    return "%s %d %s\n" % got if got else ""


# The subcommands that print an answer: (arguments after the word, what to
# print from them, what to print when that raises). Silent on any trouble,
# as the snapshot is.
#   --threads <cwd> <pr> <repo> [since]   "<open> <opened since>" (thread_counts)
#   --brief <cwd> <pr> <repo> [since]     one line (brief); --handed the same, kept
#                                         to what a fix session is given; --done its
#                                         account at its end
#   --open-since <cwd> <pr> <repo> <since>  "<older> <newer>" (open_since)
#   --unpushed <cwd> <pr>                 a number (unpushed); 0 when unreadable
#   --fallback <cwd> <pr> <repo>          "<quota|minutes|runner> <reset> <run>" for a
#                                         review that could not run on GitHub (review_fallback)
#   --fixed <cwd> <pr> <repo>             the findings fixed (fixed_findings)
#   --yours <cwd> <pr> <repo>             the person's open threads (yours_open)
#   --night-yours <cwd> <pr> <repo>       a count (night_yours); 0 when unreadable
#   --night-take <cwd>                    how many lines moved (night_take)
#   --close / --state / --merge-red <cwd> <pr> <repo>  one word or line (close_state,
#                                         review_state, merge_red); unknown when unreadable
#   --review-run <cwd> <pr>               the review job's workflow run on the head, to
#                                         run again (review_unfinished_rerun in review_gate.sh)
ANSWERS = {
    "--threads": (3, lambda a: pair(thread_counts(*a[:4])), ""),
    "--brief": (3, lambda a: brief(*a[:4]) + "\n", ""),
    "--handed": (3, lambda a: brief(*a[:4], handed=True) + "\n", ""),
    "--done": (3, lambda a: brief(*a[:4], done=True) + "\n", ""),
    "--open-since": (4, lambda a: pair(open_since(*a[:4])), ""),
    "--unpushed": (2, lambda a: "%d\n" % unpushed(a[0], gh_json(
        ["pr", "view", a[1], "--json", "state"], cwd=a[0])), "0\n"),
    "--fallback": (3, lambda a: fallback_line(review_fallback(*a[:3])), ""),
    "--fixed": (3, lambda a: listed(fixed_findings(*a[:3])), ""),
    "--yours": (3, lambda a: listed(yours_open(*a[:3])), ""),
    "--night-yours": (3, lambda a: "%d\n" % night_yours(*a[:3]), "0\n"),
    "--night-take": (1, lambda a: "%d\n" % night_take(a[0]), "0\n"),
    "--close": (3, lambda a: close_state(*a[:3]) + "\n", "unknown\n"),
    "--state": (3, lambda a: review_state(*a[:3]) + "\n", "unknown\n"),
    "--merge-red": (3, lambda a: merge_red(*a[:3]) + "\n", "unknown\n"),
    "--review-run": (2, lambda a: review_run_id(*a[:2]) + "\n", "\n"),
}


def main():
    word, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if word in ANSWERS:
        need, answer, otherwise = ANSWERS[word]
        if len(args) < need:
            return 0
        try:
            out = answer(args)
        except Exception:
            out = otherwise
        sys.stdout.write(out)
        return 0
    # `--resolved <cwd> <pr> <repo>`: resolved.md written again (refresh_resolved);
    # exit 0 when it was, 1 when it was left as it was.
    if len(sys.argv) >= 5 and word == "--resolved":
        try:
            return 0 if refresh_resolved(*args[:3]) else 1
        except Exception:
            return 1
    # `--wait <cwd> <pr> <repo> <seconds>`: `sclaude checks`, see wait_checks.
    # SCLAUDE_CHECKS_PERIOD sets the seconds between reads.
    if len(sys.argv) >= 6 and sys.argv[1] == "--wait":
        try:
            period = float(os.environ.get("SCLAUDE_CHECKS_PERIOD") or 15)
            return wait_checks(sys.argv[2], sys.argv[3], sys.argv[4],
                               float(sys.argv[5]), period)
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            sys.stdout.write("%s: the wait broke off (%s); the checks are unknown.\n"
                             % (CHECKS_VERDICTS[CHECKS_UNREADABLE], exc))
            return CHECKS_UNREADABLE
    # The fourth argument is a timestamp: with it we assemble not the whole
    # snapshot but only what appeared after it. That is how step 4 returns to the
    # review without re-reading from scratch what it has already dealt with.
    if len(sys.argv) < 4:
        return 0
    cwd, pr, repo = sys.argv[1], sys.argv[2], sys.argv[3]
    since = sys.argv[4] if len(sys.argv) > 4 else ""
    try:
        if since:
            sys.stdout.write(render_new(cwd, pr, repo, since))
        else:
            sys.stdout.write(render(cwd, pr, repo))
    except Exception:
        # The snapshot is a side benefit. Bringing the step down for its sake
        # would mean trading a working cycle for a summary that was not
        # gathered.
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
