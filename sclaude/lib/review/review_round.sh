#!/usr/bin/env bash
#
# Step 4's rounds: what the review said since the session last looked,
# when a round begins and ends, and whether the same conversation takes the
# next one or a fresh session does.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# The comments that appeared on a PR while step 4's session was closed.
#
# Returning to step 4 goes through `--resume`, and that opens the previous
# conversation silently and without a prompt: the session sees exactly what it
# saw when it left. The review meanwhile goes on — a reviewer adds a comment, a
# check turns red from somebody else's merge into main — and the human had to
# retell that by hand, to a session that would not think to re-read for itself.
#
# We count from the transcript's last entry, that is from the moment the step
# last did something. Not from `steps.review.started`: the session lives for
# hours and reads the PR all that time, so a comment that arrived mid-work has
# already been dealt with — while from the start it would look new.
#
# Silent on any trouble: no transcript, no gh, no network — an empty string, and
# the return goes as before, with a silent `--resume`. This is a summary, not a
# condition of the work.
review_news() {
  local wt="$1" step="$2"
  local state="$wt/.sclaude/local/feature/state.json" pr since

  [[ "$step" == "review" ]] || return 0
  pr="$(state_get "$state" pr || true)"
  [[ -n "$pr" && "$pr" != "null" ]] || return 0

  since="$(review_last_look "$wt")"
  [[ -n "$since" ]] || return 0

  python3 "$LIB/review/pr_context.py" "$wt" "$pr" "$(gh_repo)" "$since" 2>/dev/null || true
}

# What a fix session is handed, counted, for its line in the topic:
# "findings: 2 not fixed yet, 4 new · red: tests" (brief in pr_context.py),
# split at the session's last look for a resumed one. Nothing for another
# step, or when GitHub cannot say.
#
#   review_brief <wt> <step> [resumed]
review_brief() {
  local wt="$1" step="$2" pr
  [[ "$step" == "review" ]] || return 0
  pr="$(state_get "$wt/.sclaude/local/feature/state.json" pr 2>/dev/null || true)"
  [[ -n "$pr" && "$pr" != "null" ]] || return 0
  python3 "$LIB/review/pr_context.py" --handed "$wt" "$pr" "$(gh_repo)" \
    ${3:+"$(review_last_look "$wt")"} 2>/dev/null || true
}

# The block a fix session works on, for its line in the topic, when the pull
# request is read in blocks (review_blocks.sh): " · block 2/5". Nothing for
# another step or a review read whole.
#
#   review_block_told <wt> <step>
review_block_told() {
  [[ "$2" == "review" ]] && declare -F blocks_active >/dev/null && blocks_active "$1" || return 0
  printf ' · %s' "$(blocks_label "$1")"
}

# When the review step's session last looked at the pull request: its
# transcript's last entry, the mark review_news counts new comments from.
# The entry's time is the file's mtime: the transcript is appended to on every
# message, so that is precisely "when the step last worked", with no reason to
# read the whole jsonl for it. Not the round's start (round_since): a session
# carries on past its last look. Empty with no session or transcript.
#
#   review_last_look <wt>
review_last_look() {
  local session transcript
  session="$(state_get "$1/.sclaude/local/feature/state.json" steps.review.session 2>/dev/null || true)"
  [[ -n "$session" && "$session" != "null" ]] || return 0
  transcript="$(session_transcript "$1" "$session")"
  [[ -f "$transcript" ]] && date -Iseconds -r "$transcript" 2>/dev/null
  return 0
}

# Where a fix session's round begins: now, and the head it starts from. From
# its launch rather than its last look: what the review on this machine
# confirmed between two rounds is the earlier round's, said at its end.
# Only once the last round ended (review_round_ends): a session a person left
# and came back to is the same round, and its tally counts all of it.
#
#   review_round_begins <wt>
review_round_begins() {
  local state="$1/.sclaude/local/feature/state.json"
  [[ "$(state_get "$state" steps.review.round_open 2>/dev/null || true)" == "true" ]] && return 0
  state_set "$state" steps.review.round_since "$(date -Iseconds)"
  state_set "$state" steps.review.round_head "$(git -C "$1" rev-parse HEAD 2>/dev/null || echo null)"
  state_set "$state" steps.review.round_open true
}

# A round is over: sclaude closed the session on its report, or the review
# closed the round. The next launch begins a new one.
review_round_ends() {
  state_set "$1/.sclaude/local/feature/state.json" steps.review.round_open null 2>/dev/null || true
}

# What a fix session leaves at its end, for its line in the topic: the
# commits it made in its round and how the findings stand (brief --done):
# "2 commits · findings: 1 declined, 5 for the review to check, 0 new".
# The round is from its launch (review_round_begins). Nothing for another
# step, or when there is no round to count.
#
#   review_tally <wt> <step>
review_tally() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" pr since head commits standing
  [[ "$2" == "review" ]] || return 0
  pr="$(state_get "$state" pr 2>/dev/null || true)"
  since="$(state_get "$state" steps.review.round_since 2>/dev/null || true)"
  [[ -n "$pr" && "$pr" != "null" && -n "$since" && "$since" != "null" ]] || return 0
  # From the head it started on, not by date: a rebase or a merge of main
  # dates every commit anew. A head no longer in the history (rebased away)
  # counts nothing rather than everything.
  head="$(state_get "$state" steps.review.round_head 2>/dev/null || true)"
  if [[ -n "$head" && "$head" != "null" ]] && git -C "$wt" merge-base --is-ancestor "$head" HEAD 2>/dev/null; then
    commits="$(git -C "$wt" rev-list --count --first-parent --no-merges "$head..HEAD" 2>/dev/null || echo 0)"
  else
    commits=0
  fi
  standing="$(python3 "$LIB/review/pr_context.py" --done "$wt" "$pr" "$(gh_repo)" "$since" 2>/dev/null || true)"
  printf '%s %s%s\n' "$commits" "$([[ "$commits" == 1 ]] && echo commit || echo commits)" \
    "${standing:+ · $standing}"
}

# May step 4 close without a session, if the review turns out clean?
#
# Not when the step has a session of its own already — an interrupted one is
# resumed, never skipped — and not when anything sent the review back.
review_skippable() {
  local wt="$1" slug="$2" state="$1/.sclaude/local/feature/state.json" session
  session="$(state_get "$state" steps.review.session 2>/dev/null || true)"
  if [[ -n "$session" && "$session" != "null" ]] && live_session "$wt" "$session" >/dev/null; then
    return 1
  fi
  [[ "$(state_get "$state" reopened 2>/dev/null || true)" == "review" ]] && return 1
  # The polish round is owed (review_polish_owe): nothing open is its point.
  review_polish_is_due "$wt" && return 1
  [[ "$(watch_verdict "$slug")" == "returned" ]] && return 1
  [[ -z "$(watch_notes "$slug")" ]] || return 1
  return 0
}

# The automatic review could not run on GitHub: the subscription the workflow
# runs under hit Claude's limit, the account's Actions minutes ran out and
# the job never started, or the runner could not reach the network to set
# the job up. What follows is the project's `review`: under
# `github-local` the feature's review moves to this machine
# (review_fallback_switch); under `github` step 4 stops and says why
# (review_github_stopped) — no session can fix it, and waiting for a reset
# nobody can see is not the person's choice.
#
#   review_fallback_why <wt> <pr> <repo>   → "<quota|minutes|runner> <reset> <run>", or 1
review_fallback_why() {
  local got why
  got="$(python3 "$LIB/review/pr_context.py" --fallback "$1" "$2" "$3" 2>/dev/null || true)"
  read -r why _ <<<"$got"
  [[ "$why" == quota || "$why" == minutes || "$why" == runner ]] || return 1
  echo "$got"
}

# The review job stopped on Claude's limit, and the reset its log names has
# passed: run it again on GitHub — under any `review` — rather than stop or
# move for a limit no longer in force. Two minutes past the reset, as the
# machine's window counts it: a rerun at the very minute fails on a limit
# not lifted yet, and its new failure names tomorrow's reset.
#
#   review_reset_rerun <wt> <pr> <repo>
#
# 0 when the job runs again — started here, or by somebody already; the
# caller waits for it as for any review. 1 when it is no such job, or the
# rerun was refused: then the red is put where any job that could not run
# goes (review_fallback_switch, review_github_stopped).
review_reset_rerun() {
  local got why reset run status now
  got="$(python3 "$LIB/review/pr_context.py" --fallback "$1" "$2" "$3" 2>/dev/null || true)"
  read -r why reset run <<<"$got"
  [[ "$why" == quota && "$reset" =~ ^[0-9]+$ && "$run" =~ ^[0-9]+$ ]] || return 1
  now="$(date +%s)"
  (( reset > 0 && reset <= now )) || return 1
  (( reset + 120 > now )) && sleep $(( reset + 120 - now ))
  # Already running again — ours from a moment ago, still shown as the old
  # failure, or somebody else's: nothing to start, only to wait for.
  status="$(cd "$1" && gh run view "$run" --json status --jq .status 2>/dev/null || true)"
  if [[ -n "$status" && "$status" != completed ]]; then
    sleep "${MERGE_POLL:-30}"
    return 0
  fi
  (cd "$1" && gh run rerun "$run" --failed >/dev/null 2>&1) || return 1
  info "  The automatic review of PR #$2 stopped on Claude's limit, which has reset since: it runs again (run $run)." >&2
  # GitHub takes a moment to mark the rerun as running; asked at once, the
  # pull request still shows the failure.
  sleep "${MERGE_POLL:-30}"
  return 0
}

# Run the review in Actions again on the pull request's head, after it did
# not finish (pr_context.review_unfinished): the whole run, by
# GitHub's own rerun, so any project's review workflow takes it — a comment
# command would be one project's. 0 once it is started (the caller asks the
# pull request again, which waits on it), 1 when no run could be
# started: none named, the one named skipped, or GitHub refused.
#
#   review_unfinished_rerun <wt> <pr>
review_unfinished_rerun() {
  local run
  local before
  run="$(python3 "$LIB/review/pr_context.py" --review-run "$1" "$2" 2>/dev/null || true)"
  [[ "$run" =~ ^[0-9]+$ ]] || return 1
  before="$(cd "$1" && gh run view "$run" --json attempt --jq .attempt 2>/dev/null || true)"
  (cd "$1" && gh run rerun "$run" >/dev/null 2>&1) || return 1
  info "  The automatic review of PR #$2 did not finish on $(git -C "$1" rev-parse --short HEAD 2>/dev/null): it runs again (run $run)." >&2
  # GitHub takes a while to start the rerun — longer on a busy queue — and
  # until then the pull request still shows the old red, which would read as
  # the rerun not finishing either. Waited for until the run is on a newer
  # attempt (one that already ended counts) or shows running, up to ten polls.
  info "  Waiting for GitHub to start it." >&2
  local i got
  for (( i = 0; i < 10; i++ )); do
    sleep "${MERGE_POLL:-30}"
    got="$(cd "$1" && gh run view "$run" --json attempt,status --jq '"\(.attempt) \(.status)"' 2>/dev/null || true)"
    [[ -n "$got" ]] || continue
    [[ "${got#* }" != completed ]] && break
    [[ "$before" =~ ^[0-9]+$ && "${got%% *}" =~ ^[0-9]+$ && "${got%% *}" -gt "$before" ]] && break
  done
  return 0
}

# The cause in words, for the terminal and the topic.
#
#   review_fallback_words <quota|minutes|runner>
review_fallback_words() {
  case "$1" in
    quota) echo "the Claude usage limit of its GitHub subscription" ;;
    runner) echo "GitHub's runner could not reach the network to set the job up" ;;
    *) echo "no Actions minutes left on the GitHub account" ;;
  esac
}

# `github-local`: move the feature's review here.
#
#   review_fallback_switch <wt> <slug> <pr> <repo>
#
# Returns 0 when it moved it — the caller runs the local pass and asks the
# pull request again, the review's checks now out of the verdict (pr_view;
# for Claude's limit alone the CI's checks stay in it) — and 1 when the
# review did not fail for any of the three; then everything goes on as before.
# A review that cannot run here either (the same subscription) ends as any
# local pass that did not run: retried under [g], put to the person
# otherwise. Everything it prints goes to stderr, as the gate's waits
# (review_close_gate) print theirs.
review_fallback_switch() {
  local wt="$1" slug="$2" pr="$3" repo="$4" got why reset
  got="$(review_fallback_why "$wt" "$pr" "$repo")" || return 1
  read -r why reset _ <<<"$got"
  review_fallback_set "$wt" "$why" "$reset"
  {
    echo ""
    warn "  The automatic review of PR #$pr could not run on GitHub: $(review_fallback_words "$why") — not the code."
    info "  review: github-local — this feature is reviewed on this machine from now on."
  } >&2
  review_label_sync "$wt" "$pr" >&2
  notify_feature "$slug" --wt "$wt" --quiet \
    "The automatic review of PR #$pr could not run on GitHub ($(review_fallback_words "$why")); the feature is reviewed on this machine now (review: github-local)." \
    >/dev/null 2>&1 || true
  return 0
}

# `github`: say why the review cannot run and what the person can do.
# Returns 1 when it did not fail for any of the three.
#
#   review_github_stopped <wt> <slug> <pr> <repo>
review_github_stopped() {
  local wt="$1" slug="$2" pr="$3" repo="$4" got why reset when=""
  got="$(review_fallback_why "$wt" "$pr" "$repo")" || return 1
  read -r why reset _ <<<"$got"
  if [[ "$reset" =~ ^[0-9]+$ && "$reset" -gt "$(date +%s)" ]]; then
    when=" (it resets at $(date -d "@$reset" '+%d %b %H:%M'))"
  elif [[ "$reset" =~ ^[0-9]+$ && "$reset" -gt 0 ]]; then
    when=" (it has reset, but GitHub refused to rerun the job)"
  fi
  {
    echo ""
    warn "  The automatic review of PR #$pr could not run on GitHub: $(review_fallback_words "$why")$when — not the code."
    info "  review: github — step 4 stops here. Rerun the review on GitHub once it can run, or set"
    info "  review to github-local or local ($SELF config) to have it reviewed on this machine."
    info "  Come back with: $SELF $slug"
    info "  what to do: https://sclaude.dev/help/#review-on-github"
  } >&2
  notify_feature "$slug" --wt "$wt" --quiet \
    "The automatic review of PR #$pr could not run on GitHub ($(review_fallback_words "$why")$when); step 4 stopped (review: github)." \
    >/dev/null 2>&1 || true
  return 0
}

# Mark the feature as reviewed here, and the machine for a while, so that
# the next feature to reach step 3 or 4 does not wait for its own review to
# fail first (review_fallback_inherit). For Claude's limit, until it resets
# — or five hours, its window, when the log did not say; none when the reset
# it names has passed already (the rerun was refused, review_reset_rerun);
# for the minutes, a day: a job GitHub does not
# start costs nothing, so a day later the next feature tries GitHub again; for
# a runner without network, an hour: such outages pass, and the next feature
# should not be held off GitHub's review for a day by one. A
# window already longer is kept: a short limit does not end a day without
# minutes. The feature's mark says why, and that GitHub's review ran on it
# (`seen`), where an inherited one did not (`inherited`).
#
#   review_fallback_set <wt> <quota|minutes|runner> [reset]
review_fallback_set() {
  local wt="$1" why="$2" reset="${3:-0}" until now mark old
  now="$(date +%s)"
  mkdir -p "$wt/.sclaude/local/feature" 2>/dev/null || true
  printf '%s\t%s\tseen\n' "$why" "$(date -Iseconds)" > "$wt/.sclaude/local/feature/review-fallback" 2>/dev/null || true
  if [[ "$why" == quota ]]; then
    [[ "$reset" =~ ^[0-9]+$ ]] || reset=0
    if (( reset > now )); then until=$(( reset + 120 ))
    elif (( reset > 0 )); then return 0
    else until=$(( now + 5 * 3600 )); fi
  elif [[ "$why" == runner ]]; then
    until=$(( now + 3600 ))
  else
    until=$(( now + 24 * 3600 ))
  fi
  [[ -n "${REPO:-}" && -d "$REPO" ]] || return 0
  mark="$REPO/.sclaude/local/review-fallback"
  old="$(cut -f1 "$mark" 2>/dev/null || true)"
  [[ "$old" =~ ^[0-9]+$ ]] && (( old > until )) && return 0
  mkdir -p "$REPO/.sclaude/local" 2>/dev/null || true
  printf '%s\t%s\n' "$until" "$why" > "$mark" 2>/dev/null || true
}

# A feature reaching step 3 or 4 under `github-local` while the machine's
# mark says GitHub's review cannot run (review_fallback_set) is reviewed here
# at once. A feature that moved stays here to its end: its pull request
# carries `no-review`, and a review switched back mid-way would read it from
# the start again.
#
#   review_fallback_inherit <wt>
review_fallback_inherit() {
  local wt="$1" mark until why
  mark="${REPO:-}/.sclaude/local/review-fallback"
  [[ -n "${REPO:-}" && -f "$mark" ]] || return 0
  [[ "$(project_review_setting "$wt")" == github-local ]] || return 0
  [[ "$(project_review_mode "$wt")" == github ]] || return 0
  IFS=$'\t' read -r until why < "$mark" || true
  [[ "$until" =~ ^[0-9]+$ && "$until" -gt "$(date +%s)" ]] || return 0
  mkdir -p "$wt/.sclaude/local/feature" 2>/dev/null || true
  printf '%s\t%s\tinherited\n' "$why" "$(date -Iseconds)" > "$wt/.sclaude/local/feature/review-fallback" 2>/dev/null || true
  info "  GitHub's review could not run on this machine's last try ($(review_fallback_words "$why")) until $(date -d "@$until" '+%d %b %H:%M'): this feature is reviewed on this machine (review: github-local)."
}

# When the review step's current session began: its first run's start, or
# nothing. What --open-since splits the open threads by.
#
#   review_session_since <wt>
review_session_since() {
  local state="$1/.sclaude/local/feature/state.json" session
  session="$(state_get "$state" steps.review.session 2>/dev/null || true)"
  python3 - "$state" "$session" <<'PY' 2>/dev/null || true
import json, sys
with open(sys.argv[1]) as fh:
    runs = ((json.load(fh).get("steps") or {}).get("review") or {}).get("runs") or []
starts = [r.get("started") or "" for r in runs
          if isinstance(r, dict) and r.get("session") == sys.argv[2]]
print(min((s for s in starts if s), default=""))
PY
}

# Where a review that is not done goes, when its session was closed by the
# orchestrator rather than by a person: unasked with [g] ticked, on the
# person's yes without it (review_close_gate).
#
#   review_reopen <wt> <slug> <pr> <repo> <ran_out>
#
# By whose work is left, the way review.md tells a session to decide for
# itself:
#
#   * the automatic review has not finished (<ran_out>, the gate's wait gave
#     up on it) — there is nothing to fix yet, and no session is opened for it;
#   * threads open since before the session began, or a red check — that
#     session's own work, and it knows why it changed what it did: it is
#     resumed, and told what is still open;
#   * only threads opened after it began — a new round: to the same session
#     while review_keep says its context is light and cached, to a fresh one
#     otherwise.
review_reopen() {
  local wt="$1" slug="$2" pr="$3" repo="$4" ran_out="$5"
  local state="$wt/.sclaude/local/feature/state.json" since split older newer session held tokens why
  if [[ -n "$ran_out" ]]; then
    info "  Nothing to fix until it has finished. Come back with: $SELF $slug"
    return 0
  fi
  since="$(review_session_since "$wt")"
  split="$(python3 "$LIB/review/pr_context.py" --open-since "$wt" "$pr" "$repo" "$since" 2>/dev/null || true)"
  read -r older newer <<<"$split"
  # Which session it is, the session's heading says ("resuming" or not).
  if [[ "${older:-}" == "0" && "${newer:-0}" -gt 0 ]]; then
    session="$(state_get "$state" steps.review.session 2>/dev/null || true)"
    [[ "$session" == "null" ]] && session=""
    if [[ -n "$session" ]]; then
      held="$(review_context "$wt" "$session")"
      read -r tokens _ <<<"$held"
      if why="$(review_keep "$wt" "$session" "$held")"; then
        # The round it closed is counted by run_step, and only once it has
        # resumed this session (`kept`).
        # Why it is the same session goes on the tab's own line, which says
        # "same session, resumed" (PANE_RESUME_WHY, pane.sh): a line of its
        # own before it said the same thing twice. In place, there is no
        # such line, and this one says it.
        # The size alone there: the rest — under the limit, the cache likely
        # alive — is the rule every resume meets, said again every round.
        PANE_RESUME_WHY="context $((tokens / 1000))k"
        pane_available 2>/dev/null \
          || info "  Its context is light ($((tokens / 1000))k tokens) and $why: the same session takes the findings still open."
        REVIEW_KEPT_SAID=1  # run_step leaves out its own "resuming" line
        # resolved.md written again, alone: the carry-on sends the session
        # there for a file new to it, and threads resolved since its launch —
        # by the person, by a night check — are there only once it is. The
        # other files of the snapshot stay as its prompt named them (its
        # threads by number, the threads the person left). When GitHub cannot
        # be read the file stays too, and the carry-on says it is old.
        local fresh=""
        python3 "$LIB/review/pr_context.py" --resolved "$wt" "$pr" "$repo" >/dev/null 2>&1 && fresh=1
        run_step "$wt" "$slug" review "$(review_carry_on "$tokens" "$fresh")" kept
        return 0
      fi
      info "  The new findings go to a fresh session, without this one's context: $why."
    fi
    review_stuck_say "$wt"
    state_set "$state" steps.review.session null
  fi
  run_step "$wt" "$slug" review
}

# Says, once a pull request and loudly, that the review's report finds the rounds
# fed by their own fixes round after round (steps.review.stuck, written
# by review_report), and how
# to end the search: each round's new findings went to a fresh session for as
# long as the person did not press `s` — eighteen rounds on one feature, most
# of their findings in what users do not see. Said, not asked: whether the
# rounds wait for somebody is [g]'s to say, and without it the question after
# this is asked anyway (review_close_gate). The keys that end the search are
# there too: `s` while a review pass runs, ⏭ on the topic's message of the
# pass and of the session (review_enough).
#
#   review_stuck_say <wt>
review_stuck_say() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" said pr
  said="$(state_get "$state" steps.review.stuck 2>/dev/null || true)"
  [[ -n "$said" && "$said" != "null" ]] || return 0
  [[ -z "$(review_enough "$wt")" ]] || return 0
  # Once per pull request, by its number: a feature reopened after its merge
  # goes on under a new one, whose rounds were said about nothing yet, and a
  # verdict on the merged one's is no verdict on them (review_report).
  # A state from before the keying: a verdict with no number is the current
  # pull request's, and `true` said for it.
  local verdict_pr said_for
  pr="$(state_get "$state" pr 2>/dev/null || true)"
  verdict_pr="$(state_get "$state" steps.review.stuck_pr 2>/dev/null || true)"
  [[ -n "$verdict_pr" && "$verdict_pr" != "null" ]] || verdict_pr="$pr"
  said_for="$(state_get "$state" steps.review.stuck_said 2>/dev/null || true)"
  [[ "$said_for" == "true" ]] && said_for="$pr"
  [[ "$verdict_pr" == "$pr" && "$said_for" != "$pr" ]] || return 0
  state_set "$state" steps.review.stuck_said "$pr" 2>/dev/null || true
  # To the feature's topic alone, where ⏭ is: the terminal has just printed
  # the verdict in red under the report, and [s] stands on every status line
  # of the review, so the same words there were read twice.
  ask_feed warn "  The review's report: $said"
  ask_feed warn "  To make this the last session for new findings: [s] while a review pass runs, or ⏭ on the feature's topic. The open findings still go to a session."
  # A question after it ([g]'s ceiling) shows it on the phone as its context.
  ask_note "  The review's report: $said"
  return 0
}

# The review step, one round per session. A review round: the session fixes
# the open findings — the ones that take much reading through subagents, so its own context holds the
# coordination rather than every file it read — pushes, and ends on its done
# marker; step 4's gate then waits for the review of that push, or runs it
# here, and what it finds goes back to a session (review_reopen). Not always
# a fresh one: a fresh one starts from nothing on a pull request this one has
# been settling, and pays the door again — the plan, the snapshot, the rules.
# So while the conversation's context is light (REVIEW_CONTEXT_MAX_TOKENS,
# REVIEW_CONTEXT_MAX_PCT) and its prompt cache is likely alive (review_keep), the same session
# is resumed with the new findings (review_carry_on). The cache lives from the
# last request, not with the process: a session resumed after a wait reads it
# as one that waited inside would have.

# How full a review session's context is.
#
#   review_context <wt> <session>   → "<tokens now> <tokens at start> <pct> <window>"
#
# The tokens are read from the transcript (session_end.py context); the share
# and the window from what the status line last left for the session
# (CONTEXT_FILE in statusline.py), since only Claude Code knows the window. The
# share is of the auto-compact window, the window the model's own: one is not a
# percentage of the other. A share it did not leave is "-": the round then
# rotates as it always did.
review_context() {
  local wt="$1" session="$2" tokens pct="" size="" file
  # The status line names its file by the id Claude Code has now.
  file="/tmp/claude-statusline-context-$(session_latest "$wt" "$session")"
  tokens="$(python3 "$LIB/cycle/session_end.py" context "$(session_transcript "$wt" "$session")" 2>/dev/null || true)"
  [[ -n "$tokens" ]] || tokens="- -"
  if [[ -s "$file" ]]; then
    read -r pct size < <(python3 - "$file" <<'PY' 2>/dev/null || true
import json, sys
with open(sys.argv[1]) as fh:
    d = json.load(fh)
size = d.get("context_window_size")
print("%d %s" % (round(d["used_percentage"]), size if isinstance(size, int) else "-"))
PY
)
  fi
  echo "$tokens ${pct:--} ${size:--}"
}

# Whether the next review round stays in the session that closed this one.
#
#   review_keep <wt> <session> <held>   → exit 0 to keep it; prints why
#
# <held> is review_context's line. Kept only while all hold:
#
#   * its context is under REVIEW_CONTEXT_MAX_TOKENS — a heavy one goes on
#     dragging every file the earlier rounds read;
#   * and under REVIEW_CONTEXT_MAX_PCT of its auto-compact window, so that a
#     smaller window does not compact in the middle of the round;
#   * its prompt cache is likely alive: the last request it made is younger
#     than REVIEW_CACHE_TTL less REVIEW_CACHE_MARGIN. Resumed after that, the
#     whole context is sent again uncached, and a fresh session costs less.
#
# A size, a share or a time that cannot be read sends the round to a fresh session,
# as it always went.
review_keep() {
  local wt="$1" session="$2" held="$3" tokens pct at idle limit
  read -r tokens _ pct _ <<<"$held"
  if ! [[ "$tokens" =~ ^[0-9]+$ ]]; then
    echo "the size of its context is unknown"
    return 1
  fi
  if [[ "$tokens" -ge "$REVIEW_CONTEXT_MAX_TOKENS" ]]; then
    echo "its context holds $((tokens / 1000))k tokens ($((REVIEW_CONTEXT_MAX_TOKENS / 1000))k or more)"
    return 1
  fi
  if ! [[ "$pct" =~ ^[0-9]+$ ]]; then
    echo "its share of the context window is unknown"
    return 1
  fi
  if [[ "$pct" -ge "$REVIEW_CONTEXT_MAX_PCT" ]]; then
    echo "its context is at ${pct}% of the window it is compacted at (${REVIEW_CONTEXT_MAX_PCT}% or more)"
    return 1
  fi
  at="$(python3 "$LIB/cycle/session_end.py" requested "$(session_transcript "$wt" "$session")" 2>/dev/null || true)"
  if ! [[ "$at" =~ ^[0-9]+$ ]]; then
    echo "the time of its last request could not be read"
    return 1
  fi
  idle=$(( $(date +%s) - at ))
  (( idle < 0 )) && idle=0
  limit=$(( REVIEW_CACHE_TTL - REVIEW_CACHE_MARGIN ))
  if [[ "$idle" -ge "$limit" ]]; then
    echo "its last request was $((idle / 60)) min ago, and its prompt cache has likely expired (kept for $((limit / 60)) min)"
    return 1
  fi
  echo "its prompt cache is likely alive (last request $((idle / 60)) min ago)"
  return 0
}


# One line per review session's end, in the main tree's .sclaude/local/,
# where it outlives the feature's worktree; tab-separated:
#
#   <time> <feature> <session> <outcome> <tokens now> <tokens at start> <pct> <window> <rounds> <comments> <reversals>
#
# The outcome is "done" (sclaude closed it on its done marker) or "exit" (a
# person did); every round ends its session, so a row is a round. Older logs
# also hold "carried on" and "fresh session", written when a round ended
# inside its session. rounds is how many
# rounds the session closed, comments the threads the review handed it
# (run_comments), reversals the findings the session declined since the last
# row because they would undo a settled fix (reversals_file). It is what
# REVIEW_CONTEXT_MAX_TOKENS is to be judged by — `sclaude review-stats` reads it:
# what a round costs, what a session costs before it starts, how large its
# context was at the end, and whether the sessions that carried on did worse.
review_context_log() {
  local wt="$1" slug="$2" session="$3" outcome="$4" held="$5" rounds="$6" root comments reversals
  root="$(scratch_root "$wt")" || return 0
  # Each row holds the stretch since the one before it: the lines after the
  # last `#` mark, which the count leaves behind it. The lines themselves
  # stay — the review's map colours each such thread by them for good.
  local rf; rf="$(reversals_file "$wt")"
  reversals="$(awk '/^#/ { n = 0; next } NF { n++ } END { print n + 0 }' "$rf" 2>/dev/null || true)"
  [[ "$reversals" =~ ^[0-9]+$ ]] || reversals=0
  (( reversals )) && printf '# counted %s\n' "$(date -Iseconds)" >> "$rf" 2>/dev/null
  comments="$(python3 - "$wt/.sclaude/local/feature/state.json" "$session" <<'PY' 2>/dev/null || true
import json, sys
with open(sys.argv[1]) as fh:
    runs = ((json.load(fh).get("steps") or {}).get("review") or {}).get("runs") or []
mine = [r for r in runs if isinstance(r, dict) and r.get("session") == sys.argv[2]]
print(mine[-1].get("comments", "-") if mine else "-")
PY
)"
  mkdir -p "$root/.sclaude/local" 2>/dev/null || return 0
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -Iseconds)" "$slug" "$session" "$outcome" \
    "$(tr ' ' '\t' <<<"${held:-- - - -}")" "${rounds:--}" "${comments:--}" "$reversals" \
    >> "$root/.sclaude/local/review-context.log" 2>/dev/null || true
}

# Where a review session notes a finding it declined because applying it would
# undo a fix the pull request had already settled — one line each, the
# thread's link and what it would undo. review.md asks for it; the count goes
# into review_context_log, the measure of whether a long session still holds
# on to what it settled, which marks what it counted with a `#` line; the
# review's map (REVERSALS in review_map.py) reads the links.
reversals_file() {
  echo "$1/.sclaude/local/feature/review-reversals"
}

# What the same review session is told when it takes the next round. It has
# the plan, the request comment and its own rounds in view already, so it is
# not sent through step 1's checklist again — only to the resolved threads of
# a file it has not read them for, which earlier sessions settled.
# review_reopen writes resolved.md again first (pr_context.py --resolved).
#
#   review_carry_on <tokens> [fresh]   fresh: resolved.md was written again for it
review_carry_on() {
  local as_of="sclaude wrote it again for this round; a file without a section has no resolved thread"
  [[ -n "${2:-}" ]] || as_of="it is as of this session's start (GitHub could not be read for this round): for a file without a section, ask GitHub whether any of its threads were resolved since — \`gh api graphql\` on the pull request's reviewThreads, with isResolved and path"
  printf '%s' "**The review read your last push, and this conversation takes what it found.** Your context holds $(($1 / 1000))k tokens — light enough for this round, where sclaude opens a fresh session for a heavy one — and is still cached, so the findings still open are yours now: what this conversation settled stays in view while you fix them. Re-read the pull request (\`gh pr checks <pr>\`, \`gh pr view <pr> --json comments,reviews --jq '(.comments[] | .url, .author.login, .body), (.reviews[] | .author.login, .state, .body)'\`, \`gh api --paginate repos/{owner}/{repo}/pulls/<pr>/comments\`); its open threads are your list, and with them its open findings outside the diff, each a comment that opens with its place (step 1 says how one is answered). Work them as step 1 of the prompt says, through subagents where it pays. The plan, the request comment and what this conversation settled you have already; what you may not have is what earlier sessions settled on a file new to you: before you edit a file whose section of \`.sclaude/local/feature/pr/resolved.md\` you have not read, find it there by its heading and read it — $as_of — and a change that would undo one of those threads is put to me, not made. From here they are threads you are fixing, and the round ends by the same rules as before."
}
