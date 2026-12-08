#!/usr/bin/env bash
#
# Step 4's gate, on the way in and on the way out: it asks the pull request
# whether the review finished with nothing open, the threads the person kept,
# and the reports.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# The way back to a session, from the gate or from the local review whose
# pass found something; each spelled out, as the map's arrows are.
#
#   review_back_edge <wt> <review_close|review_run> <by> <how> [<key>=<value>…]
review_back_edge() {
  local wt="$1" from="$2"
  shift 2
  # From the review's block, or standing in it still (a session sent back
  # with no answer read, a wait that ran out): out of it first.
  review_leave_run "$wt" sclaude "$([[ "$from" == review_run ]] && echo findings || echo "the gate's answer")"
  cycle_edge "$wt" review_close review "$@"
}

# Out of the review's block to the gate, when the feature stands in it — the
# pull request just opened, or a session's push just made — and has not left
# it by a way of its own: the review in Actions finished, a pass found
# nothing, the person ended the search. 1 when it stood elsewhere.
#
#   review_leave_run <wt> <by> <how> [<key>=<value>…]
review_leave_run() {
  local wt="$1"
  shift
  [[ "$(last_place "$wt" pr_check review_run review_close review preview)" == review_run ]] || return 1
  cycle_edge "$wt" review_run review_close "$@"
}


# The files a review run on GitHub did not open, read here: after the run on
# this head has answered, its log (review_log.py) says what it opened, and a
# delta that left some of the files its commits changed unopened has them
# read by one pass on this machine, as a review here follows up its own
# (unread in local_review.py). Once a head: the pass is journaled as the
# run's (followed). Prints the pass's count of what is open; 1 when nothing
# was to read, or the log could not tell.
#
#   review_github_followup <wt> <pr> <edges>
review_github_followup() {
  local wt="$1" pr="$2" edges="$3" journal head got
  journal="$(review_journal "$wt")"
  head="$(git -C "$wt" rev-parse HEAD 2>/dev/null)" || return 1
  python3 "$LIB/review/local_review.py" followed "$journal" "$head" "$pr" 2>/dev/null && return 1
  # GitHub stores a job's log as the job ends, and may not give it whole for
  # a little while after: a minute of looks, then the map asks again later.
  if ! python3 "$LIB/review/local_review.py" github-sync "$wt" "$pr" 6 2>/dev/null; then
    warn "  The review's runs or their logs could not be read: what the automatic review opened is not known, and files it may have skipped are not read here." >&2
    return 1
  fi
  local rc=0
  got="$(python3 "$LIB/review/local_review.py" github-unread "$wt" "$journal" "$head" "$pr" 2>/dev/null)" || rc=$?
  # 4: no run of the workflow reviewed this head — the gate says why itself.
  [[ "$rc" -eq 4 ]] && return 1
  if [[ "$rc" -ne 0 ]]; then
    warn "  What the automatic review on GitHub opened is not known (its job's log is not here, or the branch was rewritten): files it may have skipped are not read here." >&2
    return 1
  fi
  [[ "$got" == *$'\n'* ]] || return 1
  local follow="${got%%$'\n'*}" files="${got#*$'\n'}"
  echo "" >&2
  info "  The automatic review on GitHub did not open $(wc -l <<<"$files") file(s) the commits since the last review changed: reading their changes here." >&2
  [[ "$edges" -eq 0 ]] || cycle_edge "$wt" review_close review_run sclaude "files the review in Actions did not open" >&2
  # Its stdout is the count: what else is said goes to stderr.
  local count
  count="$(LOCAL_REVIEW_FOLLOW="$follow" LOCAL_REVIEW_FILES="$files" local_review "$wt" "$pr")" || count="failed"
  if [[ ! "$count" =~ ^[0-9]+$ ]]; then
    # Its usage limit is said here: this pass is not waited for, and the
    # topic's line about its end left the limit to whoever waits.
    local limit_file; limit_file="$(local_review_file "$wt" -limit)"
    if [[ -f "$limit_file" ]]; then
      local reset; reset="$(cat "$limit_file" 2>/dev/null)"; rm -f "$limit_file"
      local at="unknown"
      [[ "$reset" =~ ^[0-9]+$ && "$reset" -gt 0 ]] && at="$(date -d "@$reset" +%H:%M)"
      warn "  Claude's usage limit (resets $at): the files the review in Actions did not open are not read here." >&2
      [[ -n "${ASK_SLUG:-}" ]] && notify_feature "$ASK_SLUG" --wt "$wt" \
        "Claude's usage limit (resets $at): the files the review in Actions did not open were not read on this machine." >/dev/null 2>&1
    fi
    warn "  That pass did not complete; its log: $(local_review_file "$wt" .log). The review in Actions stands as it answered." >&2
    [[ "$edges" -eq 0 ]] || cycle_edge "$wt" review_run review_close sclaude "the review on this machine" note="it did not complete" >&2
    return 1
  fi
  [[ "$count" -eq 0 && "$edges" -eq 1 ]] && cycle_edge "$wt" review_run review_close sclaude "nothing found" >&2
  echo "$count"
}

# Where a feature stands as step 4 opens, by the ways its history wrote:
# `out` before the step (the pull request just opened, or nothing written),
# `gate` where an entry was left in the gate, `session` at the session —
# or past step 4 (`later`), sent back by a way no code writes into the
# session (a hand-back taken up at the next start, a rollback, a return
# from a held production): then the gate's ways would hang from the last
# pass's close, and none are written.
#
#   review_entry_place <wt>
review_entry_place() {
  # Just past step 3, the pull request opened: the feature stands in the
  # review's block, entered from step 3's check, and is out of step 4 yet.
  local last
  last="$(tac "$1/.sclaude/local/feature/history.jsonl" 2>/dev/null \
    | sed -n 's/.*"what": "edge", "op": "\([a-z0-9_]*\) \(review_run\|review_close\|review\|preview\)".*/\1 \2/p' | head -1)"
  [[ "$last" == "pr_check review_run" || "$last" == "pr_check review_close" ]] && { echo out; return; }
  case "$(last_place "$1" pr_check review_close review_run review \
            preview in_qa qa_check qa_verdict handoff merge merge_wait merged ship prod hold_ways epilogue)" in
    review) echo session ;;
    review_close|review_run) echo gate ;;
    pr_check|"") echo out ;;
    *) echo later ;;
  esac
}

# Why nobody reviewed a head the review in Actions skipped, as the end of a
# sentence: the config's `review: off`, or a skip of the workflow's own.
#
#   review_skip_words <wt> [word]   (the gate's word, for the reason)
review_skip_words() {
  if [[ "${2:-}" == "unreviewed: no workflow" ]]; then
    echo "the repository has no review workflow, so nothing reviews it under review: github — add the workflow, or review on this machine ($SELF config set review local)."
  elif [[ "$(project_review_mode "$1")" == off ]]; then
    echo "the project config turns the review off ($SELF config)."
  else
    echo "the review in Actions skipped it (the no-review label on the pull request, or the workflow marked it not-reviewed)."
  fi
}

# May step 4 close? Waits out a review still running, then, if anything is
# left open, goes back to a review session unasked — held instead when the
# person left the last one with [g] off. Returns 0 to go on closing.
#
#   review_close_gate <wt> <slug> <pr> [entry|quiet]
#
# Its answer, as `pr_context.py --close` gives it: `ok`, `pending`,
# `open: <why>`, `yours: <n>`, `unreviewed` (`unreviewed: label` when the
# label skipped the head), `gone: merged|closed` or
# `unknown` (close_state). None of the last three holds the step: it closes
# saying why, not as a clean review — `unreviewed` once the skip is known to
# be somebody's decision (the gate's loop).
#
# With `entry` or `quiet`, the same gate opens step 4, before any session.
# `quiet` writes none of the gate's ways to the history: run_step gives it
# where the feature stands at the session already, or past step 4
# (review_entry_place) — it came there by a way of its own, or by one no
# code writes. With a known REVIEW_KNOWN_COUNT (review: local,
# the search ended, counted by run_step) no pass runs and that count decides;
# `?`, a count that could not be read, opens the session. 0 when the
# step may close with no session at all, 1 when a session is needed, which
# run_step then opens — the gate asks nothing and opens none itself. It asks
# the pull request the way in's question, `pr_context.py --state` (clean,
# unreviewed or `unreviewed: label`, dirty, pending, unknown): conservative where the way out is
# lenient — a person's comment anywhere, or a state that cannot be read, is a
# session — since a wrong "clean" here skips the only look at what people
# wrote. The word it ended on is left in REVIEW_ENTRY_WORD, and the local
# review's count of what is open (or `failed`) in REVIEW_ENTRY_COUNT, for the
# session run_step opens.
review_close_gate() {
  local wt="$1" slug="$2" pr="$3" entry="${4:-}" word waited=0 announced=0 answer repo said="" said_read=0 failed=0 go_box=""
  local gate_reported=0 question=--close skippable=1 edges=1 unfinished=0 ran_out=""
  if [[ -n "$entry" ]]; then
    question=--state
    [[ "$entry" == quiet ]] && edges=0
    # A session of its own already (one interrupted is resumed, never
    # skipped), or the review sent back: the pull request is not asked —
    # the session opens whatever it shows, so nothing is waited for, no
    # rerun after the quota either — only the local pass gives its count.
    review_skippable "$wt" "$slug" || skippable=0
  fi
  REVIEW_ENTRY_WORD="" REVIEW_ENTRY_COUNT=""
  # The polish round's session, if this gate follows one, is over.
  [[ -n "$entry" ]] || review_polish_taken "$wt"
  # Where the way back to a session starts: the gate, or the local review
  # when the gate's own pass found something.
  local back_from=review_close
  # Who let the step close, for the history's way out of the gate, written
  # as the step closes (after_step); the way back is written here.
  REVIEW_CLOSE_BY=sclaude REVIEW_CLOSE_HOW="nothing open on the PR" REVIEW_CLOSE_NOTE=""
  # The person let a head go unreviewed: no polish round on it (review_polish_due).
  REVIEW_UNREVIEWED=""
  # No pull request to ask: the way out lets the step close, the way in
  # opens the session, as it did before the gate was asked there.
  local unread=0; [[ -n "$entry" ]] && unread=1
  [[ -n "$pr" && "$pr" != "null" ]] || return "$unread"
  command -v gh >/dev/null 2>&1 || return "$unread"
  repo="$(gh_repo 2>/dev/null || true)"
  [[ -n "$repo" ]] || return "$unread"
  # A project that reviews on this machine: the review the workflow would run
  # after the session's push runs here, once the pull request has nothing
  # open but review threads — it resolves the ones the push fixed and posts
  # what it finds, and the pull request is asked again. Not before: a red
  # check or an unpushed commit sends the work back anyway, and a review of
  # it would be paid for nothing. A review that did not run is put to the
  # person rather than sent back to a session, which could do nothing about
  # it and would end the same way.
  #
  # On the way in the pass runs whatever the pull request shows — the session
  # it opens starts on the findings — except once the person ended the
  # search: what is open then goes to the session as it is.
  # A pull request too big for one review is cut into blocks first, once
  # (review_blocks.sh): read in blocks, it is read here.
  declare -F blocks_ensure >/dev/null && blocks_ensure "$wt" "$pr"
  local local_due=0 followed_head=""
  [[ "$(project_review_mode "$wt")" == "local" ]] && local_due=1
  if [[ -n "$entry" && -n "${REVIEW_KNOWN_COUNT:-}" ]]; then
    local_due=0
    REVIEW_ENTRY_COUNT="$REVIEW_KNOWN_COUNT"
  fi
  # In the review's block with a count already known: it stands for the
  # pass, and the feature goes on to the gate. The review in Actions leaves
  # the block once it has answered (below).
  if [[ "$edges" -eq 1 && "$local_due" -eq 0 && -n "${REVIEW_KNOWN_COUNT:-}" ]]; then
    review_leave_run "$wt" person "you ended the search" note="${REVIEW_KNOWN_COUNT} finding(s) open"
  fi
  while :; do
    # Findings the review on this machine left open are open, whatever the
    # pull request answers: its own threads are not in review_state's word;
    # nor is a count that could not be read.
    if [[ -n "$entry" && "$REVIEW_ENTRY_COUNT" =~ ^[1-9][0-9]*$ ]]; then
      word="open: the review on this machine leaves $REVIEW_ENTRY_COUNT finding(s) open"
      break
    fi
    if [[ -n "$entry" && "$REVIEW_ENTRY_COUNT" == "?" ]]; then
      word="open: the threads the review left could not be counted"
      break
    fi
    if [[ -n "$entry" && "$skippable" -eq 0 ]]; then
      word="open: the step's own session"
    else
      word="$(python3 "$LIB/review/pr_context.py" "$question" "$wt" "$pr" "$repo" 2>/dev/null || true)"
      # The review in Actions has answered this head: out of its block — by
      # the workflow only where it reviewed the head, not where it skipped it.
      if [[ "$word" != pending && "$edges" -eq 1 && "$local_due" -eq 0 ]]; then
        if [[ "$word" == "unreviewed: no workflow" ]]; then
          review_leave_run "$wt" sclaude "no review workflow in Actions"
        elif [[ "$word" == unreviewed* ]]; then
          review_leave_run "$wt" sclaude "the review in Actions skipped the head"
        else
          review_leave_run "$wt" github "the review workflow"
        fi
      fi
      # The review in Actions could not run — Claude's limit, no minutes, a
      # runner without network:
      # under `github-local` the feature's review moves here and its pass
      # runs at once; under `github` step 4 stops, saying why.
      if [[ "$word" == open:*red:* || "$word" == dirty ]] && [[ "$local_due" -eq 0 ]] \
          && [[ "$(project_review_mode "$wt")" == github ]]; then
        if review_reset_rerun "$wt" "$pr" "$repo"; then
          [[ "$edges" -eq 0 ]] || cycle_edge "$wt" review_close review_run sclaude "Claude's limit has reset" note="the review runs again"
          continue
        fi
        case "$(project_review_setting "$wt")" in
          github-local)
            if review_fallback_switch "$wt" "$slug" "$pr" "$repo"; then
              local_due=1
              continue
            fi ;;
          github)
            if review_github_stopped "$wt" "$slug" "$pr" "$repo"; then
              REVIEW_ENTRY_WORD=stopped
              [[ "$edges" -eq 0 ]] || review_back_edge "$wt" review_close none "" note="GitHub's review could not run"
              return 1
            fi ;;
        esac
      fi
    fi
    # Nobody reviewed this head: the review in Actions skipped it. A skip by
    # sclaude's own `no-review`, left from a review that was not GitHub's
    # (review_label_lift takes it off, so the next push is reviewed), is
    # nobody's decision: under `github-local` the head is read here, once;
    # under `github` the step stops, saying how to have it read. Any other
    # skip — the person's label, the workflow's own `not-reviewed`, `review:
    # off` — is a decision, and the step closes saying the head was not
    # reviewed (below).
    # Not once the person let the head go unreviewed after that pass failed.
    if [[ "$word" == "unreviewed: label" && "$local_due" -eq 0 && -z "$REVIEW_UNREVIEWED" ]] \
        && [[ "$(project_review_mode "$wt")" == github ]] \
        && ! local_review_done "$wt" && review_label_lift "$wt" "$pr"; then
      local skip_head; skip_head="$(git -C "$wt" rev-parse --short HEAD 2>/dev/null)"
      {
        echo ""
        warn "  The automatic review skipped PR #$pr at $skip_head: the no-review label was left from a review that was not GitHub's."
      } >&2
      if [[ "$(project_review_setting "$wt")" == github-local ]]; then
        info "  review: github-local — this head is reviewed on this machine." >&2
        local_due=1
      else
        {
          info "  review: github — step 4 stops here. With the label off, push to the branch, or start the review"
          info "  on GitHub by hand, then come back with: $SELF $slug"
        } >&2
        notify_feature "$slug" --wt "$wt" --quiet \
          "The automatic review skipped PR #$pr at $skip_head (a no-review label left from a review that was not GitHub's); step 4 stopped (review: github)." \
          >/dev/null 2>&1 || true
        [[ -n "$entry" ]] && REVIEW_ENTRY_WORD=stopped
        [[ "$edges" -eq 0 ]] || review_back_edge "$wt" review_close none "" note="the review in Actions skipped the head"
        return 1
      fi
    fi
    # The review in Actions answered a head, reading a delta it did not open
    # all of: those files are read here first, once a head — unless the
    # person ended the search, which looks for nothing new.
    # Not on a head the pull request does not carry (nothing to post on), a
    # review skipped on purpose or a word that could not be read. A red check
    # does not hold it: the session goes on from the next head, and the next
    # run reads only the commits after this one — what this delta skipped
    # would be read by nobody.
    local word_read=1
    case "$word" in
      pending|unfinished|unknown|unreviewed*|gone:*|*"not pushed"*|*"still names"*) word_read=0 ;;
    esac
    if [[ "$local_due" -eq 0 && "$word_read" -eq 1 ]] \
        && [[ "$followed_head" != "$(git -C "$wt" rev-parse HEAD 2>/dev/null)" ]] \
        && [[ "$(project_review_mode "$wt")" == github && -z "$(review_enough "$wt")" ]]; then
      followed_head="$(git -C "$wt" rev-parse HEAD 2>/dev/null)"
      local fcount
      if fcount="$(review_github_followup "$wt" "$pr" "$edges")"; then
        if [[ "$fcount" -gt 0 ]]; then
          back_from=review_run
          word="open: the review on this machine leaves $fcount finding(s) open"
          break
        fi
        continue
      fi
    fi
    # The review in Actions handed back before it finished, and nothing else
    # is open: a session would find nothing to fix. It runs again, once by
    # itself on a head; when that does not finish either, the head is
    # unreviewed, and going on so is the person's word ([g] runs it again).
    if [[ "$word" == unfinished ]]; then
      local unf_head unf_mark="$wt/.sclaude/local/feature/review-unfinished.head" unf_run=0
      unf_head="$(git -C "$wt" rev-parse HEAD 2>/dev/null)"
      # The person chose on the way in to go on with this head unreviewed: the
      # close right after it is not asked again. Taken once — the mark goes
      # back to the bare head, so a later step 4 on it asks afresh.
      if [[ -z "$entry" && -f "$unf_mark" && "$(cat "$unf_mark" 2>/dev/null)" == "$unf_head go-on" ]]; then
        printf '%s\n' "$unf_head" > "$unf_mark" 2>/dev/null
        REVIEW_CLOSE_BY=person REVIEW_CLOSE_HOW="" \
          REVIEW_CLOSE_NOTE="the head unreviewed: the review in Actions did not finish"
        [[ -n "$entry" ]] && REVIEW_ENTRY_WORD=unfinished
        return 0
      fi
      if [[ ! -f "$unf_mark" || "$(cat "$unf_mark" 2>/dev/null)" != "$unf_head" ]]; then
        printf '%s\n' "$unf_head" > "$unf_mark" 2>/dev/null
        review_unfinished_rerun "$wt" "$pr" && unf_run=1
      fi
      if [[ "$unf_run" -eq 0 ]]; then
        unfinished=$((unfinished + 1))
        warn ""
        warn "  The automatic review of PR #$pr did not finish on ${unf_head:0:8}, run again as well: this head is unreviewed."
        if review_go_on "$wt" && [[ "$unfinished" -le "$REVIEW_GO_ON_RETRIES" ]]; then
          info "  [g] go on by itself is ticked: running it again in $((unfinished * REVIEW_GO_ON_PAUSE))s ($unfinished of $REVIEW_GO_ON_RETRIES)."
          review_go_on_pause "$wt" $((unfinished * REVIEW_GO_ON_PAUSE)) \
            && review_unfinished_rerun "$wt" "$pr" && unf_run=1
        fi
      fi
      local unf_left=""
      if [[ "$unf_run" -eq 0 ]]; then
        if ! ask "${BOLD}Go on with this head unreviewed? n runs the review again [y/n] ${OFF}" answer yn; then
          unf_left="Left open. Come back with: $SELF $slug"; ASKED_HOW=""
        elif ! is_yes "$answer"; then
          review_unfinished_rerun "$wt" "$pr" && unf_run=1 \
            || unf_left="It could not be started again. Left open; come back with: $SELF $slug"
        fi
      fi
      if [[ "$unf_run" -eq 1 ]]; then
        # The rerun is a new review to wait for, with a wait of its own.
        waited=0 announced=0
        [[ "$edges" -eq 0 ]] || cycle_edge "$wt" review_close review_run sclaude "the review did not finish" note="it runs again"
        continue
      fi
      if [[ -n "$unf_left" ]]; then
        info "  $unf_left"
        [[ "$edges" -eq 0 ]] || review_back_edge "$wt" review_close \
          "$( [[ -n "$ASKED_HOW" ]] && echo person || echo none)" "$ASKED_HOW" note="the review in Actions did not finish"
        # On the way in a 1 opens a session, which would find nothing to fix:
        # the step stops here instead, as it does when GitHub's review cannot
        # run, and the feature's topic hears it too.
        if [[ -n "$entry" ]]; then
          REVIEW_ENTRY_WORD=stopped
          notify_feature "$slug" --wt "$wt" --quiet \
            "The automatic review of PR #$pr did not finish on ${unf_head:0:8}; step 4 is stopped. Come back with: $SELF $slug" \
            >/dev/null 2>&1 || true
        fi
        return 1
      fi
      [[ -n "$entry" ]] && printf '%s go-on\n' "$unf_head" > "$unf_mark" 2>/dev/null
      REVIEW_CLOSE_BY=person REVIEW_CLOSE_HOW="$ASKED_HOW" \
        REVIEW_CLOSE_NOTE="the head unreviewed: the review in Actions did not finish"
      [[ -n "$entry" ]] && REVIEW_ENTRY_WORD=unfinished
      return 0
    fi
    # On the way in the local pass comes first, whatever is still running:
    # what it finds is the session's; a wait is only for a close.
    if [[ "$word" != "pending" || ( -n "$entry" && "$local_due" -eq 1 ) ]]; then
      # `unknown` as `ok`: GitHub not answering is no reason to skip the pass,
      # which says so itself when it cannot post.
      if [[ "$local_due" -eq 1 ]] && [[ -n "$entry" || "$word" == "ok" || "$word" == unknown || "$word" == yours:* \
            || "$word" == unreviewed* \
            || "$word" =~ ^open:\ [0-9]+\ review\ thread\(s\)\ open$ ]]; then
        local_due=0
        local count
        # The search ended: the session's fixes are checked only when the
        # person says so — a pass is paid for, and they stopped the review
        # to stop paying for rounds.
        if [[ -n "$(review_enough "$wt")" ]] && ! local_review_done "$wt"; then
          [[ "$edges" -eq 0 ]] || review_leave_run "$wt" person "you ended the search"
          count="$(local_review_count "$wt" "$pr")" || count="?"
          echo ""
          info "  You ended the search for new findings; $count thread(s) are open on PR #$pr."
          if review_go_on "$wt"; then
            info "  [g] go on by itself is ticked: checking the fixes with a review pass."
            answer=1
          else
            # One choice of three, asked once: as two yes/no questions in a
            # row it was answered twice, the second only after the first's "no".
            info "    1) Check the fixes with a review pass — it resolves the threads they fixed and looks for nothing new"
            local close_what close_label
            { read -r close_what; read -r close_label; } < <(review_close_words "$wt")
            info "    2) $close_what, with the $count thread(s) as they are"
            info "    3) Leave it open and come back later"
            # Asked again on anything but 1-3: a stray Enter left in the
            # terminal read as "leave it open" and ended the step. No answer
            # at all (nobody to ask) leaves it open, as before.
            while :; do
              ask "${BOLD}Choose 1-3: ${OFF}" answer "pick:3" \
                "Check the fixes" "$close_label" "Leave it open" || { answer=3; ASKED_HOW=""; break; }
              [[ "$answer" == [123] ]] && break
              printf '%s\n' "  Answer 1, 2 or 3." >&2
            done
          fi
          if [[ "$answer" != 1 ]]; then
            if [[ "$answer" != 2 ]]; then
              info "  Left open. Come back with: $SELF $slug"
              review_back_edge "$wt" review_close "$( [[ -n "$ASKED_HOW" ]] && echo person || echo none)" \
                "$ASKED_HOW" note="left open, $count thread(s)"
              return 1
            fi
            [[ "$count" =~ ^[0-9]+$ ]] \
              && state_set "$wt/.sclaude/local/feature/state.json" steps.review.left_open "$count" 2>/dev/null
            local closes="${close_label#Close }"
            say "${BOLD}${closes^} closes as you said, with the threads as they are.${OFF}"
            REVIEW_CLOSE_BY=person REVIEW_CLOSE_HOW="$ASKED_HOW" REVIEW_CLOSE_NOTE="$count thread(s) left as they are"
            return 0
          fi
        fi
        # The pass the gate runs is a block of the map's own: from the gate
        # to the local review, and from it back to the gate, or on to a
        # session with what it found (the way back below starts there).
        # Standing in the block already (the pull request just opened, a
        # session's push just made), the pass is that stay.
        [[ "$edges" -eq 0 ]] || [[ "$(last_place "$wt" pr_check review_run review_close review preview)" == review_run ]] \
          || cycle_edge "$wt" review_close review_run sclaude "review: local" note="${word}"
        # On the way in, a head the gate reviewed already was reported where
        # it ran: its table is not printed again before the session.
        local fresh_pass=1
        [[ -n "$entry" ]] && local_review_done "$wt" && fresh_pass=0
        count="$(local_review "$wt" "$pr")" || count="failed"
        [[ -n "$entry" ]] && REVIEW_ENTRY_COUNT="$count"
        # Nothing printed is read as nothing found below, and recorded so.
        if [[ "$count" =~ ^[0-9]*$ ]]; then
          [[ "${count:-0}" -eq 0 && "$edges" -eq 1 ]] && cycle_edge "$wt" review_run review_close sclaude "nothing found"
          [[ "${count:-0}" -gt 0 ]] && back_from=review_run
        fi
        if [[ "$count" == "failed" ]]; then
          # Claude's usage limit (local_review_run): waited out here, and the
          # pass run again — not the question, not [g]'s counted retries,
          # which would meet the same limit until it resets. Not a failed
          # review either: no edge out of the pass, which the map shows the
          # feature still in, and the topic hears it once, from the wait.
          local limit_file why_file why=""
          limit_file="$(local_review_file "$wt" -limit)"
          why_file="$(local_review_file "$wt" -why)"
          [[ -s "$why_file" ]] && why="$(cat "$why_file" 2>/dev/null)"
          rm -f "$why_file"
          if [[ -f "$limit_file" ]]; then
            local reset; reset="$(cat "$limit_file" 2>/dev/null)"
            rm -f "$limit_file"
            review_limit_wait "$wt" "${reset:-0}" "$slug"
            local_due=1
            continue
          fi
          [[ "$edges" -eq 0 ]] || cycle_edge "$wt" review_run review_close sclaude "the review on this machine" note="it did not complete"
          failed=$((failed + 1))
          warn ""
          # The question carries why, and only that: what was printed before
          # it (the flow, the pass's lines) is not its context, and the
          # reason was printed in local_review's subshell, out of its reach.
          # Here alone: the topic heard it from local_review already.
          ask_forget
          [[ -n "$why" ]] && warn_here "  $why"
          warn "  The review on this machine did not complete on $(git -C "$wt" rev-parse --short HEAD 2>/dev/null) — it did not run, or a pass was refused (anything posted stays open); its log: $(local_review_file "$wt" .log)"
          # On the way in the session opens on what is open, as before the
          # gate was asked there; the pass runs again at its end.
          if [[ -n "$entry" ]]; then
            word="open: the review on this machine did not complete"
            break
          fi
          # A "no" is not "leave": the review is what the person wants, so it
          # runs again here, rather than at the next `sclaude` they would
          # have to type. Only no answer at all (nobody to ask) leaves it open.
          if review_go_on "$wt" && [[ "$failed" -le "$REVIEW_GO_ON_RETRIES" ]]; then
            # After a pause that grows, a minute more each time: a failure
            # that lasts — a usage limit, the network — would otherwise spend
            # every retry in a minute.
            info "  [g] go on by itself is ticked: reviewing it again in $((failed * REVIEW_GO_ON_PAUSE))s ($failed of $REVIEW_GO_ON_RETRIES)."
            if review_go_on_pause "$wt" $((failed * REVIEW_GO_ON_PAUSE)); then
              local_due=1
              continue
            fi
          fi
          if ! ask "${BOLD}Go on with this head unreviewed? n reviews it again [y/n] ${OFF}" answer yn; then
            info "  Left open. Come back with: $SELF $slug"
            review_back_edge "$wt" review_close none "" note="the review on this machine did not complete"
            return 1
          fi
          is_yes "$answer" && REVIEW_CLOSE_BY=person REVIEW_CLOSE_HOW="$ASKED_HOW" \
            REVIEW_CLOSE_NOTE="the head unreviewed: the review on this machine did not complete" \
            REVIEW_UNREVIEWED=1
          if ! is_yes "$answer"; then
            info "  Reviewing it again; Ctrl-C leaves, and the next \`$SELF\` starts it again."
            local_due=1
            continue
          fi
        elif [[ "$count" -eq 0 ]]; then
          # Nothing left open: the step closes on this pass, and its round
          # (found nothing, nothing to fix) ends the table the person last saw
          # — unless that table is the one just printed on this head, by the
          # pass on the way into step 4.
          # Not to the topic: its line for this pass says nothing is open,
          # and the numbers under it said the same again.
          [[ "$fresh_pass" -eq 1 ]] && REVIEW_REPORT_QUIET=1 review_report_unshown "$wt" "$slug"
          gate_reported=1
        elif [[ "$count" -gt 0 ]]; then
          # The round's table, the fix session's row with it (the session's
          # end printed none, a pass being next: session_ended), where the
          # person decides whether to go on fixing. Not to the topic: its
          # line for this pass says what is open, and the fix session's start
          # says the findings.
          [[ "$fresh_pass" -eq 1 ]] && REVIEW_REPORT_QUIET=1 review_report "$wt" "$slug"
          gate_reported=1
          # Open by its own count, not by asking GitHub again: a finding in
          # the conversation, or one still waiting to be posted, is no thread
          # for the pull request to show.
          word="open: the review on this machine leaves $count finding(s) open"
          break
        fi
        continue
      fi
      break
    fi
    if [[ "$waited" -ge "$REVIEW_WAIT_MAX" ]]; then
      word="open: the automatic review of PR #$pr has not finished" ran_out=1
      break
    fi
    if [[ "$announced" -eq 0 ]]; then
      announced=1
      if [[ -n "$entry" ]]; then
        info "  Waiting for the automatic review of PR #$pr to finish."
      else
        info "  The automatic review of PR #$pr is still running; step 4 closes once it has finished."
      fi
      info "  Ctrl-C to leave — the feature resumes here with: $SELF $slug"
    fi
    # `s` here as in the local review, for the review in Actions: what it
    # posts now is the last search — a session still takes what was open
    # before, but what the reviews after it find new is left on the pull
    # request (see below). A local review takes its keys itself.
    # Read once a wait, and kept here after: a python per poll for a hint.
    # [g] too: it decides the questions after this wait in Actions as well.
    [[ "$said_read" -eq 1 ]] || { said="$(review_enough "$wt")"; go_box="$(review_go_box "$wt")"; said_read=1; }
    if [[ -t 1 ]]; then
      local hint="only if you want to step in: ${BOLD}[s]${OFF} last review for new findings" what="the review"
      [[ "$local_due" -eq 1 ]] && { what="the checks"; hint=""; }
      [[ -n "$said" && -n "$hint" ]] && hint="the last review for new findings · ${BOLD}[s]${OFF} takes it back"
      [[ -n "$hint" ]] && hint+=" · $go_box ${BOLD}[g]${OFF} go on by itself"
      printf '\r\033[2K\033[?7l  %sRunning by itself%s — waiting for %s of PR #%s (%s so far)%s\033[?7h' \
        "$DIM" "$OFF" "$what" "$pr" "$(regression_duration "$waited")" "${hint:+ · $hint}"
    fi
    local began=$SECONDS
    poll_pause "$MERGE_POLL"
    waited=$((waited + SECONDS - began))
    # Cleared before the next look: what that prints starts a line of its own.
    [[ -t 1 ]] && printf '\r\033[2K'
    if [[ "$POLL_KEY" == [gG] && "$local_due" -eq 0 ]]; then
      review_go_on_toggle "$wt"; go_box="$(review_go_box "$wt")"
    fi
    if [[ "$POLL_KEY" == [sS] && "$local_due" -eq 0 ]]; then
      if [[ -n "$said" ]]; then said=""; review_enough_set "$wt" ""
      else said=pass; review_enough_set "$wt" pass
      fi
    fi
  done
  # The way in: closed with no session when nothing is open and nothing
  # waits for one; else run_step opens the session, which asks nothing here.
  if [[ -n "$entry" ]]; then
    REVIEW_ENTRY_WORD="$word"
    if [[ "$skippable" -eq 1 && ( "$word" == clean || "$word" == unreviewed* ) ]]; then
      REVIEW_CLOSE_NOTE="$word"
      return 0
    fi
    [[ "$edges" -eq 0 ]] || review_back_edge "$wt" "$back_from" sclaude "something open on the PR" note="$word"
    return 1
  fi
  # The search ended (review_enough), with the review in Actions: it cannot
  # be told to only check the fixes, so what it posted after the last session
  # began is left on the pull request; what that session had and did not
  # settle goes the ordinary way. A local review posts nothing new by then.
  if [[ -n "$(review_enough "$wt")" && "$word" =~ ^open:\ [0-9]+\ review\ thread\(s\)\ open$ ]]; then
    local split older newer
    split="$(python3 "$LIB/review/pr_context.py" --open-since "$wt" "$pr" "$repo" \
               "$(review_session_since "$wt")" 2>/dev/null || true)"
    read -r older newer <<<"$split"
    if [[ "${older:-}" == "0" && "${newer:-0}" -gt 0 ]]; then
      review_close_report "$wt" "$slug" "$gate_reported" "$announced"
      review_enough_close "$wt" "$pr" "$newer"
      REVIEW_CLOSE_HOW="you ended the search" REVIEW_CLOSE_NOTE="$newer finding(s) left on the PR"
      return 0
    fi
  fi
  # Only the threads the person kept: no session, a wait for their hand. Once
  # they are resolved the pull request is asked again from the top — whatever
  # else is open by then takes the ordinary way.
  if [[ "$word" == yours:* ]]; then
    if review_night_offer "$wt" "$slug" "$pr" "$repo"; then
      # review_back_edge's two writes, spelled out: its call with `person`
      # would read to the map's test as an edge to a place called so.
      review_leave_run "$wt" sclaude "the gate's answer"
      cycle_edge "$wt" review_close review person "$ASKED_HOW" note="threads left at night"
      # Taken back: the threads are open work again, and the round goes the
      # way any open thread does — a fresh session (the one resumed would be
      # the night's, told to decide), and the gate after it as after any.
      python3 "$LIB/review/pr_context.py" --night-take "$wt" >/dev/null 2>&1 || true
      state_set "$wt/.sclaude/local/feature/state.json" steps.review.session null
      run_step "$wt" "$slug" review
      return 1
    fi
    review_yours_wait "$wt" "$slug" "$pr" "$repo" || return 1
    review_close_gate "$wt" "$slug" "$pr"
    return $?
  fi
  # Nothing left open: a polish round is owed before the step closes,
  # /simplify over what changed since step 2's own /simplify
  # (review_polish_due). It is open work like any, and goes back to a
  # session the way below — held the same
  # when the person left the last session, counted against [g]'s ceiling.
  # GitHub not answering keeps it owed: one failed look would otherwise lose
  # it for good, no later gate asking again.
  local polish=0 polish_scope="over the whole change"
  if [[ "$word" == ok || "$word" == unknown ]] && review_polish_due "$wt"; then
    review_polish_owe "$wt"
    polish=1
    [[ -n "$REVIEW_POLISH_BASE" ]] && polish_scope="over what changed since step 2's /simplify"
    word="open: a polish round is owed — /simplify $polish_scope"
  fi
  # A pull request merged or closed, one GitHub did not answer about, or a
  # head the review skipped on purpose: nothing holds the step, and it closes
  # saying so, not as a clean review.
  case "$word" in
    unreviewed*)
      # The person's own "go on unreviewed" (a pass that failed) is the word
      # the history keeps.
      [[ -n "$REVIEW_UNREVIEWED" ]] || {
        REVIEW_CLOSE_HOW="the review was skipped" REVIEW_CLOSE_NOTE="the head unreviewed" REVIEW_UNREVIEWED=1
        warn "  PR #$pr was NOT reviewed at $(git -C "$wt" rev-parse --short HEAD 2>/dev/null): $(review_skip_words "$wt" "$word")"
      } ;;
    gone:*)
      REVIEW_CLOSE_HOW="the PR is ${word#gone: }"
      info "  PR #$pr is ${word#gone: }: step 4 closes, nothing more to read on it." ;;
    unknown)
      REVIEW_CLOSE_HOW="the PR could not be read"
      warn "  GitHub did not answer about PR #$pr: step 4 closes on what the review last showed." ;;
  esac
  [[ "$word" == open:* ]] || review_close_report "$wt" "$slug" "$gate_reported" "$announced"
  [[ "$word" == open:* ]] || return 0

  # Findings left open are what a report printed on this head says, its
  # last round yellow (review_report.py): said again here, in two more lines,
  # they were read as news. With no report on this head that showed these
  # findings and rounds — the review in Actions posted more or finished a
  # run while the gate waited, the person resolved some, a gate reached with
  # no session before it — the report is printed now, and the topic hears
  # it as it hears every report. Anything else that holds
  # the step — a red check, a review still running — is not in the table,
  # and is said.
  # The report's message on the feature's topic carries the newest session's
  # row only; this says where the review stands from the fix session's last
  # look (docs/keepawake.md).
  # And where the last round left it, counted from the fix session's last
  # look: what the review confirmed fixed, what the session had seen and
  # did not fix, what the review found since (brief in pr_context.py).
  # Not for the polish round: nothing is open, and its line says so.
  local standing=""
  [[ "$polish" -eq 1 ]] || standing="$(python3 "$LIB/review/pr_context.py" --brief "$wt" "$pr" "$repo" \
                "$(review_last_look "$wt")" 2>/dev/null || true)"
  if [[ "$word" =~ ^open:\ ([0-9]+\ review\ thread\(s\)\ open|the\ review\ on\ this\ machine\ leaves\ [0-9]+\ finding\(s\)\ open)$ ]]; then
    # Printed by this gate's own pass just now; else asked again, and said
    # only when what it shows — the open findings and the rounds — is not
    # what was last shown on this head.
    [[ "$gate_reported" -eq 0 ]] && review_report_unshown "$wt" "$slug"
    # And kept for a question that may follow ([g]'s ceiling, then "Close
    # step 4 anyway?"): the phone shows a question with the lines before it
    # (ask_note), and this is what that question is about.
    # Without a sound: the next session opens by itself, and a question that
    # may follow rings on its own, with these lines in its context.
    # On the topic, the standing in place of the count when there is one:
    # the review's own line ("finished · N open") gave the count just before.
    # The round's verdict: edited into the local review pass's message when
    # that pass closed just before it (FEED_TAIL, ask_feed) — not into a fix
    # session's end when the review ran on GitHub.
    FEED_TAIL=local-review ask_feed say "Step 4 is not done — ${standing:-${word#open: }.}"
    ask_note "Step 4 is not done — ${word#open: }."
    [[ -n "$standing" ]] && ask_note "  $standing"
  elif [[ "$polish" -eq 1 ]]; then
    # No failure: nothing is open. info keeps it for [g]'s ceiling question
    # too (ask_note), which would otherwise not say what "it" is.
    local told="Nothing is left open on PR #$pr: a polish round — /simplify $polish_scope."
    echo ""
    info "  $told"
    # To the phone too: info's indented line stays in the terminal's feed.
    ask_feed say "$told"
  else
    # The round's table, owed by a session's end that left it to a pass this
    # gate did not run.
    [[ "$gate_reported" -eq 0 && -n "${REVIEW_REPORT_OWED:-}" ]] && review_report_unshown "$wt" "$slug"
    warn ""
    warn "${BOLD}Step 4 is not done — ${word#open: }.${OFF}"
    [[ -n "$standing" ]] && warn "  $standing"
  fi
  # Back to a session unasked, whoever closed the last one: the person ends
  # the rounds with the review's keys — [s] (⏭ on the topic) makes the next
  # session the last for new findings, [n]/[r] in sclaude's tab act at once —
  # and a question here only held the rounds until somebody came to answer
  # it. The one question left is [g]'s ceiling: thirty rounds unattended,
  # and the person decides whether there is a thirty-first.
  local go_on=0
  if review_go_on "$wt"; then
    review_go_on_round "$wt" && go_on=1 || go_on=2
  fi
  # Said before the next session: rounds fed by their own fixes are what
  # [s] is for — not before the polish round, which finds nothing to stop.
  [[ "$polish" -eq 1 ]] || review_stuck_say "$wt"
  # Except after the person left the session (/exit, Ctrl-C) with [g] off:
  # that is their word to stop, and going back unasked reopened the same
  # conversation within seconds when it had committed nothing new.
  if [[ -n "${SESSION_EXITED:-}" && "$go_on" -eq 0 ]]; then
    info "  You left the session: step 4 stays open. Come back with: $SELF $slug"
    review_back_edge "$wt" "$back_from" person "${SESSION_HOW:-/exit or Ctrl-C}" note="held: ${word#open: }"
    return 1
  fi
  # Unsaid: the session's own heading follows, its status line with [s].
  local back_by=sclaude back_how="back unasked"
  [[ "$go_on" -eq 1 ]] && back_how="[g] — you are away"
  if [[ "$go_on" -eq 2 ]]; then
    ask "${BOLD}Back to a review session for it? [y/n] ${OFF}" answer yn && back_by=person || back_by=none
    back_how="$ASKED_HOW ([g]'s ceiling)"
  else
    answer=y
  fi
  if is_yes "$answer"; then
    review_back_edge "$wt" "$back_from" "$back_by" "$back_how" note="${word#open: }"
    # A session sclaude closed: review_reopen picks the session, a fresh one
    # for a new round, as it does unasked. Not the polish round's: its
    # session is a fresh one already (review_polish_owe), and review_reopen
    # would read GitHub again and may say the rounds are stuck, which the
    # polish is not.
    if [[ -n "${SESSION_AUTO_CLOSED:-}" && "$polish" -eq 0 ]]; then
      # Whether the wait gave up on the review, not the seconds it took: a
      # look after the last poll can find the review done, its findings for a
      # session.
      review_reopen "$wt" "$slug" "$pr" "$repo" "$ran_out"
      return 1
    fi
    run_step "$wt" "$slug" review
    return 1
  fi
  ask "${BOLD}Close step 4 anyway, with that left as it is? [y/n] ${OFF}" answer yn && back_by=person || back_by=none
  if ! is_yes "$answer"; then
    info "  Left open. Come back with: $SELF $slug"
    review_back_edge "$wt" "$back_from" "$back_by" "$ASKED_HOW" note="held: ${word#open: }"
    return 1
  fi
  REVIEW_CLOSE_BY=person REVIEW_CLOSE_HOW="$ASKED_HOW" REVIEW_CLOSE_NOTE="closed anyway: ${word#open: }"
  # A polish round declined is not one taken: a later gate (a regression's
  # fix pushed) would otherwise count it so (review_polish_taken), and a
  # later step 4 owes it again.
  [[ "$polish" -eq 0 ]] || state_set "$wt/.sclaude/local/feature/state.json" steps.review.polish null
  return 0
}

# Step 4's polish round, two marks of two scopes. `steps.review.polish` is
# `due` while its session is owed or open — review_skippable keeps the way in
# from skipping it, and render_prompt reads it as <if:polish> — a mark of the
# round, gone with the round's other fields (step_rewind_to, blocks_next).
# `polished`, the feature's, says the round was taken, from the first gate
# after its session (review_polish_taken), so that the rounds after it are
# ordinary ones: once a feature, nothing clears it.
#
# Owed when the gate's answer leaves nothing open on a head the review read
# (`ok`, or `unknown`; never `gone`, a pull request merged or closed) — not
# under `review: off`, not on a head the person let go unreviewed — with
# `simplify` on, not once the person ended the search (they stopped the
# rounds to stop paying for them), and not while blocks before the last are
# read: /simplify reads the whole pull request, which the blocks after are
# still to review. Nor when nothing changed since step 2's own /simplify
# (review_polish_base): it read that very change. 1 when none is owed.
# Leaves the base it found in REVIEW_POLISH_BASE, empty when none, for the
# gate's words.
#
#   review_polish_due <wt>
review_polish_due() {
  local wt="$1"
  REVIEW_POLISH_BASE=""
  # The cheapest first: once taken, nothing else is asked.
  [[ "$(state_get "$wt/.sclaude/local/feature/state.json" polished 2>/dev/null || true)" == true ]] && return 1
  [[ -z "${REVIEW_UNREVIEWED:-}" ]] || return 1
  [[ "$(project_simplify_mode "$wt")" == on && "$(project_review_mode "$wt")" != off ]] || return 1
  [[ -z "$(review_enough "$wt")" ]] || return 1
  declare -F blocks_before_last >/dev/null && blocks_before_last "$wt" && return 1
  REVIEW_POLISH_BASE="$(review_polish_base "$wt")" \
    && git -C "$wt" diff --quiet "$REVIEW_POLISH_BASE" HEAD 2>/dev/null && return 1
  return 0
}

# Where the polish round's /simplify starts: steps.code.head, which
# review_polish_mark keeps, and step 2's own /simplify had read whole. Run
# again over the whole pull request, the polish rewrote what
# step 2 had cleaned and the review had accepted since, and the review's next
# round found what the rewrite lost. Printed when that head is still under
# this one with only commits on this branch between; nothing, and 1, when it
# is not recorded (a feature built in parts, or from before), was rebased
# away, or main was merged in since — its changes would be read as the
# branch's own. The polish then reads the whole change, as it did.
#
#   review_polish_base <wt>
review_polish_base() {
  local wt="$1" head
  head="$(state_get "$wt/.sclaude/local/feature/state.json" steps.code.head 2>/dev/null || true)"
  [[ "$head" =~ ^[0-9a-f]{40}$ ]] || return 1
  git -C "$wt" merge-base --is-ancestor "$head" HEAD 2>/dev/null || return 1
  [[ -z "$(git -C "$wt" rev-list --merges "$head..HEAD" 2>/dev/null)" ]] || return 1
  printf '%s\n' "$head"
}

# The end of a step 2 session: where the polish round will start from
# (steps.code.head, review_polish_base), its only writer. Kept — the head —
# when the session ended on its own done marker with no key of sclaude's
# tab said (<own> non-empty): it ran /simplify over the whole change last
# (<if:simplify> in code.md). Cleared on any other end — /exit, [n]/[N]
# (whose marker the watcher writes when the session has not, the two not
# told apart), [R] — which may follow commits made on remarks before
# /simplify ran again: a longer polish, never a commit left unread. Cleared
# too under `simplify: off`, and for a part's session, which simplifies its
# part alone; the session over the joined parts reads the whole and sets it.
#
#   review_polish_mark <wt> [<own>]
review_polish_mark() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json"
  if [[ -z "${2:-}" || "$(project_simplify_mode "$wt")" != on ]] \
     || { declare -F parts_building >/dev/null && parts_building "$state"; }; then
    state_set "$state" steps.code.head null
    return 0
  fi
  state_set "$state" steps.code.head "$(git -C "$wt" rev-parse HEAD 2>/dev/null)"
}

# Whether the polish round is owed now (`due`): its session's prompt says so
# (<if:polish>, render_prompt) and the way in does not skip it
# (review_skippable).
#
#   review_polish_is_due <wt>
review_polish_is_due() {
  [[ "$(state_get "$1/.sclaude/local/feature/state.json" steps.review.polish 2>/dev/null || true)" == due ]]
}

# The polish round owed (`due`), for a fresh session — the conversation
# before it was about findings, and its prompt is the round's own. The gate
# sends it back the way it sends any open work; its push takes the ordinary
# review pass, and the gate after it closes the step — or, the review finding
# something in it, sends that the ordinary way.
#
#   review_polish_owe <wt>
review_polish_owe() {
  local state="$1/.sclaude/local/feature/state.json"
  state_set "$state" steps.review.polish due
  # The head the clean pass read: the round the polish is the fixing of, as
  # the review's report and map name it (polish_round in review_report.py
  # and review_map.py).
  state_set "$state" polish_head "$(git -C "$1" rev-parse HEAD 2>/dev/null)"
  # And when: /simplify's session is the first of the round's begun after it,
  # which the report tells apart from the round's own fixers (polish_apart).
  state_set "$state" polish_owed_at "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)"
  state_set "$state" steps.review.session null
}

# The gate after the polish round's session: the round is taken, whatever
# its session did — left with /exit too, the person's word on it.
#
#   review_polish_taken <wt>
review_polish_taken() {
  local state="$1/.sclaude/local/feature/state.json"
  review_polish_is_due "$1" || return 0
  state_set "$state" polished true
  state_set "$state" steps.review.polish null
}

# Step 4 closes with the findings the review in Actions posted after the
# person ended the search (review_enough): they stay open threads on the
# pull request, nothing is resolved or dropped for it.
#
#   review_enough_close <wt> <pr> <count>
review_enough_close() {
  local wt="$1" pr="$2" count="$3"
  state_set "$wt/.sclaude/local/feature/state.json" steps.review.left_open "$count" 2>/dev/null
  say "${BOLD}Step 4 closes: you ended the search for new findings.${OFF}"
  info "  $count finding(s) the review posted after that stay open on PR #$pr as they are."
}

# The review threads the person decided to leave as they are, and that are
# still open: theirs to resolve on GitHub (see YOURS_FILE in pr_context.py).
#
#   review_yours_report <wt> <pr> [<repo>]
#
# Printed by sclaude itself at the end of every review session rather than left
# to the session's report: once three reports in a row said "you close the
# thread" in their middle, with no link, and the thread came back each round.
# Prints nothing when there is nothing to resolve. Returns 0 when it printed.
review_yours_report() {
  local wt="$1" pr="$2" repo="${3:-}" lines link where note
  [[ -s "$wt/.sclaude/local/feature/review-yours" && -n "$pr" && "$pr" != "null" ]] || return 1
  [[ -n "$repo" ]] || repo="$(gh_repo 2>/dev/null || true)"
  [[ -n "$repo" ]] || return 1
  lines="$(python3 "$LIB/review/pr_context.py" --yours "$wt" "$pr" "$repo" 2>/dev/null || true)"
  [[ -n "$lines" ]] || return 1
  echo ""
  say "${BOLD}Yours to resolve on GitHub — you decided to leave these as they are:${OFF}"
  # Each thread on one line, without an indent, and the instruction too: the
  # feed takes no indented line, and the heading reached the phone alone,
  # naming threads it never listed.
  while IFS=$'\t' read -r link where note; do
    say "• $where${note:+ — $note}: $link"
  done <<< "$lines"
  info "Open each link and press \"Resolve conversation\". Until then the review counts them as open, and step 4 cannot close."
  return 0
}

# Decisions a night session took for the person (NIGHT_MARK in
# pr_context.py) are theirs to confirm: offered a session that asks about
# each and, on their yes, replies and resolves the thread itself — rather
# than left for their hand on GitHub. The question waits for the person, so
# at night it waits. 0 when they took the session.
#
#   review_night_offer <wt> <slug> <pr> <repo>
review_night_offer() {
  local wt="$1" slug="$2" pr="$3" repo="$4" night answer
  night="$(python3 "$LIB/review/pr_context.py" --night-yours "$wt" "$pr" "$repo" 2>/dev/null || echo 0)"
  [[ "${night:-0}" =~ ^[0-9]+$ && "$night" -gt 0 ]] || return 1
  echo ""
  say "${BOLD}$night review thread(s) were left at night for you to confirm.${OFF}"
  notify_feature "$slug" --wt "$wt" \
    "PR #$pr: $night review thread(s) were left at night for you to confirm." \
    >/dev/null 2>&1 || true
  # A night still on would reach the session (sclaude's own prompt does not
  # end it), which would then decide again instead of asking: the person
  # answering here is back, so a yes ends it.
  local isleep="$INSTRUMENTS/skills/isleep/night.py" ends=""
  [[ -f "$isleep" ]] && python3 "$isleep" active >/dev/null 2>&1 && ends=" (this ends the night)"
  ask "${BOLD}Go through them with a review session now$ends? [y/n] ${OFF}" answer yn
  is_yes "$answer" || return 1
  [[ -n "$ends" ]] && python3 "$isleep" off --away \
    "The person ended the night by answering sclaude (its terminal or the phone), and they have just written." \
    >/dev/null 2>&1
  return 0
}

# Step 4 has nothing open but the threads the person kept: no session for
# them, only a wait for the person to resolve them on GitHub.
#
#   review_yours_wait <wt> <slug> <pr> <repo>
#
# Returns 0 once none of them is open, 1 when the person leaves (Ctrl-C ends
# sclaude itself; a "no" leaves the step open). Whether anything else is open
# is the caller's to ask again.
review_yours_wait() {
  local wt="$1" slug="$2" pr="$3" repo="$4" word answer
  # Asked even when the links could not be read: answering "resolved" for the
  # person sent the gate round again, asking GitHub the same thing for ever.
  review_yours_report "$wt" "$pr" "$repo" \
    || warn "  Threads you decided to leave are still open on PR #$pr — resolve them there."
  notify_feature "$slug" --wt "$wt" \
    "PR #$pr waits for you — resolve on GitHub the review threads you decided to leave as they are." \
    >/dev/null 2>&1 || true
  while :; do
    ask "${BOLD}Resolved them? [y/n] ${OFF}" answer yn
    if ! is_yes "$answer"; then
      info "  Left open. Come back with: $SELF $slug"
      return 1
    fi
    word="$(python3 "$LIB/review/pr_context.py" --close "$wt" "$pr" "$repo" 2>/dev/null || true)"
    [[ "$word" == yours:* ]] || return 0
    warn "  GitHub still shows ${word#yours: } of them open."
    review_yours_report "$wt" "$pr" "$repo" || true
  done
}

# What a product's review sessions cost, from review_context_log's log.
cmd_review_stats() {
  local root
  root="$(main_repo 2>/dev/null)" || die "run it inside a product's repository"
  python3 "$LIB/review/review_stats.py" "$root/.sclaude/local/review-context.log"
}

# Whether another review round is worth it: rounds, findings fixed and closed
# without a fix, findings on earlier fixes and cost.
# Counted from the pull request and the feature's state, without a model.
# Printed at the close of every review round and by `sclaude review-report`.
#
#   review_report <wt> <slug>
# The report, unless what it would show is what the last report in this
# process showed on this head (REVIEW_REPORTED, written by review_report).
#
# With REVIEW_REPORT_ROUNDS_ONLY set, as a fix session works: only when a
# round finished since the last report, whatever the head — the session's
# commits and resolved threads alone are not news to the terminal.
#
#   review_report_unshown <wt> <slug>
review_report_unshown() {
  local unless=""
  # Unset until a report in this process showed something (set -u).
  local reported="${REVIEW_REPORTED:-}"
  if [[ -n "$reported" && -n "${REVIEW_REPORT_ROUNDS_ONLY:-}" ]]; then
    unless="${reported#* }"
  elif [[ -n "$reported" && "${reported%% *}" == "$(git -C "$1" rev-parse HEAD 2>/dev/null)" ]]; then
    unless="${reported#* }"
  fi
  REVIEW_REPORT_UNLESS="$unless" review_report "$1" "$2"
}

# The table step 4 closes on: how the review ended. The last report this
# process printed may still show a run going (its row all waits), and the
# gate then waited for that run to finish — closing on it said nothing, and
# the regression's lines followed the table with its last round never filled
# in. Printed when the gate did not print one itself and either waited for a
# run or a report on this feature's pull request was shown in this process
# (REVIEW_REPORTED_FOR, on any head: one the threads could not be read for
# keeps the last), not another feature's or pull request's, or a session's
# end left the round's table to a pass (REVIEW_REPORT_OWED, session_ended);
# and only when it differs from what was last shown on this head. A gate that
# closed at once on a fresh start prints nothing.
#
#   review_close_report <wt> <slug> <gate_reported> <announced>
review_close_report() {
  [[ "$3" -eq 0 ]] || return 0
  local pr; pr="$(state_get "$1/.sclaude/local/feature/state.json" pr 2>/dev/null || true)"
  [[ "$4" -eq 1 || -n "${REVIEW_REPORT_OWED:-}" || "${REVIEW_REPORTED_FOR:-}" == "$1#$pr" ]] || return 0
  review_report_unshown "$1" "$2"
}

# The round's table a session's end left to a pass (REVIEW_REPORT_OWED,
# session_ended), when the gate printed none on its way out: an answer that
# closed the step or left it open at the gate's question, a pass that failed.
#
#   review_owed_table <wt> <slug>
review_owed_table() {
  [[ -n "${REVIEW_REPORT_OWED:-}" ]] || return 0
  review_report_unshown "$1" "$2"
}

review_report() {
  local wt="$1" slug="$2" state pr repo
  state="$wt/.sclaude/local/feature/state.json"
  pr="$(state_get "$state" pr 2>/dev/null || true)"
  [[ -n "$pr" && "$pr" != "null" ]] || return 0
  repo="$(gh_repo 2>/dev/null || true)"
  # The last session's numbers go to the feature's topic as well, a message
  # per round (ask_notice) — not for the report between two passes of one
  # local review (REVIEW_REPORT_QUIET), which would send one each pass.
  local brief stuck shown; brief="$(mktemp)"; stuck="$(mktemp)"; shown="$(mktemp)"
  # <REVIEW_REPORT_UNLESS>: what the report last showed on this head, as it
  # wrote it ("open:<ids> rounds:<finished>/<all>", review_report.py); the
  # same again, it prints and sends nothing (review_close_gate).
  SCLAUDE_REPORT_BRIEF="$brief" SCLAUDE_REPORT_STUCK="$stuck" SCLAUDE_REPORT_OPEN="$shown" \
    SCLAUDE_REPORT_UNLESS="${REVIEW_REPORT_UNLESS:-}" \
    SCLAUDE_REPORT_ROUNDS_ONLY="${REVIEW_REPORT_ROUNDS_ONLY:-}" \
    python3 "$LIB/review/review_report.py" "$wt" "$pr" "$repo" \
    "$(state_get "$state" branch 2>/dev/null || true)" 2>/dev/null || true
  # The verdict, when the fixes keep feeding the review, for review_stuck_say;
  # "-" when they did not, and nothing when the report could not tell, which
  # keeps what was there.
  local verdict; verdict="$(cat "$stuck" 2>/dev/null)"
  if [[ "$verdict" == "-" ]]; then
    state_set "$state" steps.review.stuck "" 2>/dev/null || true
  elif [[ -n "$verdict" ]]; then
    state_set "$state" steps.review.stuck "$verdict" 2>/dev/null || true
    state_set "$state" steps.review.stuck_pr "$pr" 2>/dev/null || true
  fi
  local ASK_SLUG="$slug"
  # The head the terminal last saw a report on, and what it showed: the open
  # findings and the rounds (review_close_gate). Kept as it was when nothing was printed:
  # the threads unreadable, or a fix session's report with no round finished.
  # The same as last shown counts as shown (review_report.py), and pays a
  # table a session's end left owed.
  # And whose: review_close_report asks whether this feature's pull request
  # had a report shown in the process, whatever head it was on.
  [[ -s "$shown" ]] && REVIEW_REPORTED="$(git -C "$wt" rev-parse HEAD 2>/dev/null) $(cat "$shown")" \
    && REVIEW_REPORTED_FOR="$wt#$pr" && REVIEW_REPORT_OWED=""
  [[ -n "${REVIEW_REPORT_QUIET:-}" ]] || ask_notice "$(cat "$brief" 2>/dev/null)"
  rm -f "$brief" "$stuck" "$shown"
}

cmd_review_report() {
  require_repo
  local slug="${1:-}" wt
  [[ -n "$slug" ]] || die "name the feature: $SELF review-report <name>"
  wt="$(feature_worktree "$slug")" || die "no such feature: $slug"
  review_report "$wt" "$slug"
}

# `sclaude checks [<pr>]`: step 4's wait after a push, from the feature's
# worktree; the pull request of the current branch when none is named. Its
# exit code is the verdict: see wait_checks in pr_context.py. Not `die`, whose
# 1 is the verdict "red": what stops it before the wait is "could not read".
cmd_checks() {
  local pr="${1:-}" wt repo
  wt="$(git rev-parse --show-toplevel 2>/dev/null)" \
    || { echo "could not read: not a git repository: $(pwd)"; exit 4; }
  # The main checkout: this machine's config over the project's.
  REPO="$(cd "$wt" && main_repo)" || REPO=""
  if [[ -z "$pr" ]]; then
    pr="$(cd "$wt" && gh pr view --json number --jq .number 2>/dev/null)" \
      || { echo "could not read: no pull request for this branch; name it, $SELF checks <pr>"; exit 4; }
  fi
  [[ "$pr" =~ ^[0-9]+$ ]] || { echo "could not read: not a pull request number: $pr"; exit 4; }
  repo="$(REPO="$wt" gh_repo)"
  local rc=0
  python3 "$LIB/review/pr_context.py" --wait "$wt" "$pr" "$repo" "$REVIEW_WAIT_MAX" || rc=$?
  # A verdict on a review run (green, red, the head unreviewed): sclaude's tab
  # prints the report by it (review_pane_keys). Not "could not read".
  (( rc <= 3 )) && printf '%s %s %s\n' "$rc" "$(git -C "$wt" rev-parse --short HEAD 2>/dev/null)" "$(date +%s)" \
    > "$(review_checked_file "$wt")" 2>/dev/null
  exit "$rc"
}

# What closing the review now closes, for the question after the person ended
# the search: two lines, the option and its button. Read in blocks, closing it
# closes the block and the next one is read (blocks_next) — "step 4" there
# promised an end the review is far from; the last block, the seams, ends it.
#
#   review_close_words <wt>
review_close_words() {
  if declare -F blocks_before_last >/dev/null && blocks_before_last "$1"; then
    local bk bt now next; bk="$(blocks_now "$1")"; bt="$(blocks_total "$1")"
    now="$(blocks_label "$1" "$bk" "$bt")"; next="$(blocks_label "$1" $((bk + 1)) "$bt")"
    printf 'Close %s now and go on to %s\nClose %s\n' "$now" "$next" "$now"
    return 0
  fi
  printf 'Close step 4 now\nClose step 4\n'
}
