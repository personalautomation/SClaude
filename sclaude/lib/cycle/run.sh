#!/usr/bin/env bash
#
# Launching a step and moving to the next one: the session, its end, and
# what is checked before the feature goes on.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# --- launching a step --------------------------------------------------------

# Who is holding the session open. Prints a human-readable "where exactly", or
# nothing if the session is free.
#
# We ask claude itself rather than pgrep. The previous pattern looked for the
# UUID in the command line — and found nothing for a session started without
# arguments: in `ps` it looks simply like "claude", while the UUID lives inside
# the process. Verified: pgrep finds a session started by sclaude (which has
# --session-id in its line) but does not see a neighbouring window opened by
# hand — and "busy" is precisely the case where a human is already sitting in
# the conversation.
#
# With two entrances the cost of the mistake grew: not noticing a holder, the
# orchestrator launches claude over an open session, that exits immediately, and
# the step looks as though it finished instantly.
#
# `claude agents --json` knows both interactive and background sessions and needs
# no terminal — verified under the daemon. Silent on any trouble: no claude, no
# answer, broken JSON — we consider the session free and go on as before. A false
# "busy" is worse than a missed one: it stops the work entirely.
#
# Any id of the conversation counts: Claude Code may have carried it on under a
# new one, which is what it reports, and claude_launch would resume that one
# (session_transcript in state.sh).
#
#   session_holder <session> <dir its transcripts are kept for>
session_holder() {
  local session="$1" ids
  [[ -n "$session" ]] || return 0
  ids="$(python3 "$LIB/cycle/session_end.py" chain "$(transcript_dir "$2")/$session.jsonl" 2>/dev/null \
    | sed 's#.*/##; s#\.jsonl$##')"
  timeout 15 claude agents --json 2>/dev/null | SCLAUDE_SESSION="${ids:-$session}" python3 -c '
import json, os, sys
want = os.environ["SCLAUDE_SESSION"].split()
try:
    agents = json.load(sys.stdin)
except (ValueError, OSError):
    sys.exit(0)
if not isinstance(agents, list):
    sys.exit(0)
for a in agents:
    if not isinstance(a, dict) or a.get("sessionId") not in want:
        continue
    # We name what this session can be found by: for a background one the short
    # id for `claude attach`, for an interactive one the pid of the window it is
    # open in.
    if a.get("id"):
        print("background session %s — claude attach %s" % (a["id"], a["id"]))
    elif a.get("pid"):
        print("pid %s" % a["pid"])
    else:
        print("another window")
    break
' 2>/dev/null || true
}

run_step() {
  # <opening>: what sclaude itself has to tell the session it opens — why an
  # automatic return brought it back, or what the person said is wrong. A
  # parameter rather than a global, so it reaches this session or none: a
  # global left set by a run that opened nothing went to the next session
  # opened, whatever step that was.
  # <kept>: `kept` when review_reopen keeps a new round in the recorded
  # session; counted only if that session is resumed here, for the same
  # reason. A start that stops short (no terminal, the session held in
  # another tab) counts nothing, and the `sclaude <name>` after it resumes
  # the session without the word, so that round goes uncounted: the user's
  # decision of 2026-11-03 — the count is statistics, and a mark kept in the
  # state to cover it counted rounds nobody kept.
  local wt="$1" slug="$2" step="$3" told="${4:-}" kept="${5:-}"
  local state="$wt/.sclaude/local/feature/state.json"
  local model effort mode session prompt pr
  # For this call alone, taken before any way out of it: left set, it would
  # silence the "resuming" line of a later session it was never said for.
  local kept_said="${REVIEW_KEPT_SAID:-}"; REVIEW_KEPT_SAID=""
  stop_asked "step '$(step_title "$step")'" "$slug" && return 0
  # While a review session works in its own tab, this terminal takes the
  # review's boxes, [s] and [g] (review_pane_keys); the tab wait in
  # claude_launch_once calls it. Set in the launch's own subshell below
  # (pane_keys_for), not here: bash's `local` reaches every function this one
  # calls, and the friction review launched after the session would take the
  # boxes too.

  model="$(step_model "$step")"
  effort="$(step_effort "$step")"
  mode="$(step_mode "$step")"
  # A feature built in parts (parts.sh): the tree on the part at work before
  # anything below asks which branch, which pull request. A plan split after
  # step 2 began is taken up here too, its work so far becoming part 1. The
  # whole accepted and the parts not yet one branch — a run cut off after the
  # Accept — they become one first (parts_join), which goes on itself.
  [[ "$step" == code ]] && { parts_capture "$wt" || return 0; }
  if [[ "$step" == code || "$step" == pr || "$step" == review ]] && parts_open "$state"; then
    if parts_joining "$state"; then
      parts_join "$wt" "$slug"
      return 0
    fi
    parts_enter "$wt" || return 0
  fi
  [[ "$step" == "review" ]] && capture_reopened_pr "$wt"
  pr="$(state_get "$state" pr || true)"
  local issue; issue="$(state_get "$state" issue || true)"
  # A new feature reaches its first step without naming itself to
  # feature_worktree.
  declare -F term_attach >/dev/null && term_attach "$wt"
  declare -F tab_title >/dev/null && tab_title "$slug"

  # A merged PR closes everything left of the cycle: the work is in main, the
  # review took place, and there is nothing left to check a preview on. There is
  # nothing to ask here — the steps with nothing to do are simply marked as
  # passed.
  #
  # Unless somebody has since said the review did not, in fact, take place.
  # That claim is the one thing this shortcut cannot see. QA now looks before
  # the merge, but a branch can still be merged by hand while QA has it, and
  # features started under the old order (merge, then QA) were merged by the
  # time QA answered. QA hands it back, the cycle is put on `review` — and this
  # line read the merge,
  # concluded there was nothing to do, marked the steps passed again and
  # returned to the production reminder. The rewind was undone in the same
  # breath it was made, and the preview verdict cleared with it.
  #
  # So a step that was deliberately reopened is not closed by a merge. The mark
  # is written by whoever reopened it rather than inferred from the state: an
  # open `review.done` looks the same whether the cycle was sent back or has
  # simply not got there yet, and reading it that way would stop step 3 closing
  # on a merge — which is the case the shortcut exists for.
  #
  # It is cleared when the step closes for real (after_step), so it describes
  # this pass and not the feature.
  local reopened
  reopened="$(state_get "$state" reopened 2>/dev/null || true)"
  # Except a reopening by a preview fix. That fix is green on the preview
  # already, and remind_prod carries it on to QA and the merge in the same run
  # without ever coming back to this step — so after the merge the mark holds
  # nothing, and honouring it opened a review of a merged pull request that
  # after_step then refused to close, waiting for a second pull request nobody
  # needed.
  [[ "$(state_get "$state" reopened_by 2>/dev/null || true)" == "preview" ]] && reopened=""
  if [[ "$reopened" != "$step" ]] && [[ "$step" == "pr" || "$step" == "review" ]]; then
    local branch pr_state
    branch="$(state_get "$state" branch || true)"
    if [[ -n "$branch" ]] && [[ "$(branch_pr_state "$branch")" == "MERGED" ]]; then
      capture_pr "$wt"
      echo ""
      info "The PR for $branch is already merged — nothing left to do in step '$(step_title "$step")'$(
        [[ "$step" == "pr" ]] && printf " or '%s'" "$(step_title review)"
      )."
      step_close_merged "$wt"
      issue_sync "$wt"
      echo "${GREEN}Feature '$slug' is through its session steps.${OFF}"
      remind_prod "$wt" "$slug"
      return 0
    fi
  fi

  # A feature with no change of its own has no pull request to open
  # (no_change.sh). after_step ends such a feature as step 2 closes; this is
  # for one whose step 2 closed without that check, before it existed.
  if [[ "$step" == "pr" && ( -z "$pr" || "$pr" == "null" ) ]] && no_change_feature "$wt" >/dev/null; then
    no_change_finish "$wt" "$slug"
    return 0
  fi

  # Entering step 4 invalidates step 2's regression.
  #
  # Without this the gate at the end of the review is a no-op: step 2 closed
  # green, nothing ever clears the verdict, and `regression_gate` short-circuits
  # on `passed` without running anything — which is exactly the case the gate
  # was added for, since step 4 pushes fixes to the branch and the green run was
  # about code that has since changed.
  #
  # Only the local stage, and only here. The deployed stages are about
  # deployments that have not happened yet at this point, and clearing them
  # would throw away a preview verdict that is still true.
  #
  # Unless the verdict names the tree it was about and that tree is still the
  # one here: regression_gate compares them, so a review that changed nothing
  # does not run the suite a second time, and one that changed anything does.
  # A verdict with no tree recorded is cleared as before.
  if [[ "$step" == "review" ]]; then
    local tested; tested="$(state_get "$state" regression.local.tree 2>/dev/null || true)"
    [[ -n "$tested" && "$tested" != "null" ]] \
      || state_set "$state" regression.local.status null
    state_set "$state" regression.local.attempts 0
    # A new round, so its first red is rerun once before a session (the gate).
    state_set "$state" regression.local.orchestrator_fixes 0
  fi

  # The banner and the lines under it, except for the review's next round in
  # the same session (kept_said): they came twenty times over one step 4,
  # each right under the round's own report, with nothing in them changed.
  # Entering a step is announced, with where to look at it, once a step in a
  # run of sclaude (STEP_ANNOUNCED, "<slug> <step>"): a fresh session for the
  # review's next findings, or its polish round, printed the same four lines
  # again under the round's report. A step gone back to (step_rewind_to: a
  # return after the preview or QA), the next part (parts_built) and the next
  # review block clear it and are announced again.
  local quiet_banner="$kept_said"
  [[ "${STEP_ANNOUNCED:-}" == "$slug $step" ]] && quiet_banner=1
  STEP_ANNOUNCED="$slug $step"
  if [[ -z "$quiet_banner" ]]; then
    echo ""
    echo "${BOLD}${BLUE}── $slug · $(phase_title step "$step") ──${OFF}"
  fi
  # A new step: what the last one printed explains none of its questions, and
  # it went to the phone with the first of them (ask_forget).
  ask_forget
  # The topic hears of the step's session once it is opened, below, and of the
  # step itself when it closes: entering it here is often a return to one that
  # goes on. The indented lines under the banner stay here (notices.py).
  # Where to look at it, before anything else: with a server per feature,
  # localhost:3000 is the list of features, and the feature's own address is
  # the one thing a person needs from this header. Through the proxy, the
  # page that lists the feature's users, each a sign-in without a password
  # (users_page in bin/sclaude-proxy): the address alone was said again by
  # the dev server's line below, and landed on a sign-in form.
  local users map
  if [[ -z "$quiet_banner" ]]; then
    if users="$(dev_users_address "$wt")"; then
      echo "   ${BOLD}Sign in as any user: $users${OFF}"
    else
      echo "   ${BOLD}Open it at $(dev_address "$wt")${OFF}"
    fi
    map="$(flow_address "$wt")" && info "   Where it stands: $map"
    info "   $model / $effort / $mode · $wt"
  fi
  # A step whose session is finished, and which waits only on the local
  # regression (after_step marks it, and session_ended on step 2's accept in
  # the session, before the friction review), goes back to its closing check.
  # So does step 1 or 2 closed with [n] or [N] in sclaude's tab
  # (session_take_as_done) and left on the way.
  # Resuming the session instead put the person in front of its old report:
  # the watcher clears the marker on the way in, nothing in the session writes
  # it again, and the conversation stood open until somebody typed /exit.
  # Anything sclaude has to tell the session (<told>) opens it as before.
  #
  # The mark stays, so that a check left on the way (Ctrl-C in step 4's wait
  # for the review, "left open") comes back here next time; a check that
  # sends the step back to its session (step 4's open threads) calls run_step
  # from inside after_step, whose RUN_STEP_IN_GATE makes that one open it.
  # Step 4's fixes from the regression are pushed first, as on the way into a
  # session, so the review reads them; nobody was at a session's end to
  # answer for it.
  if [[ -z "$told" && -z "${RUN_STEP_IN_GATE:-}" \
        && "$(state_get "$state" "steps.$step.gate" 2>/dev/null || true)" == "true" ]]; then
    info "   The session is finished; the step waits only for its closing checks."
    # Not on a regression gate's restart on new code (regression_restart):
    # its fix is not green yet, and the gate pushes it when it is.
    [[ "$step" == "review" ]] && ! regression_carry_for "$wt" "$slug" local \
      && { regression_push_fix "$wt" "${pr:-}" || true; }
    SESSION_AUTO_CLOSED=""; SESSION_EXITED=""
    after_step "$wt" "$slug" "$step" gate
    return 0
  fi
  # Before the server and before the session: merging main in under a running
  # server means changing the code under its feet, and a merge stalled on
  # conflicts leaves a tree on which a session must not be opened at all. A
  # refusal here is the one case where a step does not start.
  #
  # Not into a part's branch while the parts are built: the branches stay off
  # main until they are one (parts_join), and the feature's branch takes main
  # from then on, as any other.
  parts_open "$state" || { sync_branch "$wt" || return 0; }

  # A review that passed clean has nothing for a session to answer.
  #
  # Decided here — after sync_branch, which can move HEAD, and before the dev
  # server and Chrome, which a step that opens no session has no use for.
  #
  # Only on a first entry, and never on a review that was sent back: QA's
  # return, a red deployed stage or a replan all mark `reopened`, and a return
  # can arrive with no comment at all — a silent hand-back is still a hand-back,
  # and skipping it sent the cycle straight back to QA with nothing changed,
  # round and round. The verdict is checked too, for a return the timer saw
  # before the rewind was written.
  #
  # A review the workflow skipped on purpose ("unreviewed") closes the step too:
  # a session could only say the review did not run. It is said here instead.
  # So does one that did not finish ("unfinished") once the person chose to go
  # on with the head unreviewed (review_close_gate); it is said here too.
  #
  # A project whose review is not GitHub's (project_review_mode) has its pull
  # request labelled so the workflow skips itself; one that reviews on this
  # machine is reviewed here, on the head the session would open on. Findings
  # keep the session; none leave the step to the checks and the comments.
  local review_word="" review_mode="" local_count=""
  if [[ "$step" == "review" ]]; then
    # What a regression's fixing session committed, which it is not told to
    # push, goes to the pull request first: the review reads only what the
    # pull request carries, and with four such commits behind it the review
    # here did not run and the session was told so, for a person to push.
    regression_push_fix "$wt" "${pr:-}" || true
    review_fallback_inherit "$wt"
    review_mode="$(project_review_mode "$wt")"
    review_label_sync "$wt" "$pr"
    # Where the feature stands by its history decides the ways written:
    # from the draft pull request on the way into step 4, from the gate's
    # place when an entry was left there, none (quiet) where it stands at
    # the session already or past step 4.
    local here; here="$(review_entry_place "$wt")"
    # The search ended: read once, and what the review left open counted
    # once, for the way in and for the gate (REVIEW_KNOWN_COUNT); a count
    # that could not be read is `?`, which opens the session.
    local enough="" known=""
    [[ "$review_mode" == local ]] && enough="$(review_enough "$wt")"
    if [[ -n "$enough" && -n "${pr:-}" && "$pr" != null ]]; then
      known="$(local_review_count "$wt" "$pr" 2>/dev/null)" || known=""
      [[ "$known" =~ ^[0-9]+$ ]] || known="?"
    fi
    # Step 4 opens on its own gate, the one each of its sessions ends on
    # (review_close_gate): the local review's pass, the wait for the review
    # in Actions, the report — asked the way in's question. Nothing open and
    # nothing waiting for a session: the step closes with none at all.
    REVIEW_KNOWN_COUNT="$known" review_close_gate "$wt" "$slug" "${pr:-}" \
      "$([[ "$here" == session || "$here" == later ]] && echo quiet || echo entry)" && review_word="$REVIEW_ENTRY_WORD"
    local_count="$REVIEW_ENTRY_COUNT"
    # The gate stopped the step and said why: `review: github` and GitHub's
    # review could not run, or a review that did not finish left open.
    [[ "$REVIEW_ENTRY_WORD" == stopped ]] && return 0
    # The gate may have moved the review here (review_fallback_switch).
    review_mode="$(project_review_mode "$wt")"
  fi
  if [[ "$review_word" == "clean" || "$review_word" == unreviewed* || "$review_word" == "unfinished" ]]; then
    state_set "$state" "steps.$step.started" "$(date -Iseconds)"
    if [[ "$review_word" == "clean" ]]; then
      say "${GREEN}✓ The automatic review of PR #$pr passed with no findings, no comments and every check green.${OFF}"
    elif [[ "$review_word" == "unfinished" ]]; then
      warn "  PR #$pr was NOT reviewed: the automatic review did not finish on this head, and you chose to go on."
    elif [[ "$review_mode" == "local" ]]; then
      say "${GREEN}✓ The review on this machine found nothing in PR #$pr; every check is green and nobody commented.${OFF}"
    else
      warn "  PR #$pr was NOT reviewed: $(review_skip_words "$wt" "$review_word")"
      info "  Every check is green and nobody commented."
    fi
    info "  Nothing open on the pull request, so no review session is opened."
    after_step "$wt" "$slug" "$step"
    return 0
  fi
  # Not started without its rules: a session whose policy could not be read
  # would run with none of the product's bans (policy_rules says why on the
  # terminal). Before the dev server and Chrome, which a step that does not
  # start would leave running for nothing.
  local settings
  settings="$(step_settings "$step" "$wt")" \
    || { warn "  The step was not started: sclaude could not read its rules (see above)."; return 1; }
  ensure_dev "$wt"
  ensure_chrome "$wt"
  echo ""

  # We name the session ourselves: a UUID generated in advance survives any way
  # of leaving claude, whereas fishing the id out of ~/.claude/projects after the
  # fact means guessing which of the files was just written.
  session="$(state_get "$state" "steps.$step.session" || true)"

  # A dead id — one whose conversation never took place — is forgotten: an
  # empty one below leads into the first-launch branch by itself, while one that
  # is non-empty and dead prevents starting at all. The boundary is worked out in
  # live_session (state.sh), and so is what it costs.
  if [[ -n "$session" ]] && ! live_session "$wt" "$session" >/dev/null; then
    info "   the session recorded for this step never started — beginning a new one"
    # Its run goes too: left open, with no end, it was counted as running
    # until now — one such run made a 16-minute session read as eight hours
    # in the review's report.
    session_runs "$state" "steps.$step" drop "$session"
    session=""
  fi

  # An open session cannot be opened a second time: claude exits immediately,
  # printing "Resume this session with…". From the outside that is
  # indistinguishable from a step that finished instantly, and the human then
  # answers "finished?" about something that never began. So we check ourselves
  # and name the culprit.
  local holder
  if [[ -n "$session" ]]; then
    holder="$(session_holder "$session" "$wt")"
    if [[ -n "$holder" ]]; then
      warn ""
      warn "  This step's session is already open elsewhere ($holder)."
      warn "  Close it there and try again — or just carry on where it is open."
      return 0
    fi
  fi

  local -a extra; mapfile -t extra <<< "$settings"

  # The local review's findings are threads on the pull request, so they reach
  # the session as the workflow's do: in the snapshot of a fresh one, and as
  # news to a resumed one (review_news). What is counted here is the round —
  # one per reviewed head handed to a session, as the workflow's runs are.
  local local_round=0
  if [[ "$local_count" =~ ^[1-9] ]]; then
    local lhead; lhead="$(local_review_head "$wt")"
    if [[ -z "$session" || "$(state_get "$state" steps.review.local_told 2>/dev/null || true)" != "$lhead" ]]; then
      state_set "$state" steps.review.local_told "$lhead"
      local_round=1
    fi
  elif [[ "$local_count" == "failed" ]]; then
    told="$(printf 'The review on this machine did not complete on this head — it did not run, or a pass was refused (its log: `%s`; anything a pass posted is open on the pull request): say so in your report, and handle what the pull request itself shows.%s' \
      "$(local_review_file "$wt" .log | sed "s|^$wt/||")" "${told:+$'\n\n'$told}")"
  fi

  # A step's conversation needs a terminal, and without one we stop rather than
  # work around it.
  #
  # This used to launch `claude --bg` instead: the session would connect to
  # Remote Control and the conversation continue in the mobile app. It was
  # written for an entrance nobody uses. Every way the cycle is actually driven
  # gives a terminal — Termius over ssh is a real tty, and so is the terminal
  # inside code-server. Nothing automated starts a step at all: sclaude-watch
  # only polls GitHub and prints `sclaude <slug>` for a human to run, and the
  # Telegram bot's buttons open sclaude in a tab of Windows Terminal on the
  # laptop (`start_sclaude` in keepawake/sessions.py), a terminal like any.
  #
  # So a step with no terminal is not a phone, it is a mistake — sclaude invoked
  # by something that was never meant to invoke it: `ssh host sclaude <feature>`
  # without -t, a systemd unit, a cron line, a wrapper reading the output
  # through a pipe. Carrying on there costs more than stopping. The step goes
  # somewhere nobody is watching, after_step is never reached, and with it go
  # the next step and the friction review; the orchestrator returns as though
  # it had done its work.
  #
  # We check openability in a subshell: a bare `: < /dev/tty 2>/dev/null` prints
  # "No such device or address" past the suppression when there is no terminal at
  # all. Around a subshell the redirection covers the open error too. The same
  # device is in pick_start and in ask.
  if ! ( exec < /dev/tty ) 2>/dev/null; then
    warn ""
    warn "  No terminal — this step will not start."
    warn ""
    warn "  A step's conversation needs a tty, and by design every entrance has"
    warn "  one: ssh with a terminal, or the terminal inside code-server."
    warn "  Reaching this means $SELF was invoked by something that cannot give"
    warn "  one — ssh without -t, a systemd unit, cron, or a pipe."
    warn ""
    warn "  Nothing has been started and nothing recorded; the feature stays"
    warn "  where it was. Run it again from a real terminal: $SELF $slug"
    return 1
  fi

  if [[ -n "$session" ]]; then
    # The review may have moved on while the session was closed. What appeared
    # we pass as a prompt: a `--resume` without one opens the conversation
    # silently, and the human would have to retell what is new.
    local news; news="$(review_news "$wt" "$step")"
    # What QA said while nobody was here. The watcher saved it beside the watch
    # file rather than summarising it, so the session gets the comments as they
    # were written — it is answering a person, and a paraphrase of a complaint
    # is a poor thing to answer.
    local qa; qa="$(watch_notes "$slug")"
    if [[ -n "$qa" ]]; then
      news="$(printf '%s\n\n%s\n\n%s\n' "${news:-}" "$(return_brief "$wt" "$issue" "$pr")" "$qa")"
      info "   resuming this step's session — the feature was returned to development"
    elif [[ -n "$news" ]]; then
      # Said already, with its reason, when sclaude kept this session for
      # the next round just now (review_keep's line, REVIEW_KEPT_SAID).
      [[ -n "$kept_said" ]] || info "   resuming this step's session — the PR has moved on since"
    elif [[ -z "$kept_said" ]]; then
      # Not when sclaude kept it for the next round just now: that session
      # was not interrupted, and review_keep's line said why it goes on.
      info "   resuming this step's interrupted session"
    fi
    # Whatever there is to tell, and nothing when there is nothing: a silent
    # `--resume` opens the previous conversation and the human carries it on
    # themselves.
    #
    # An opening line used to be invented here when there was no news and the
    # step was going into the background — a session nobody was sitting at
    # would otherwise stand with an "idle — send a prompt to start" mark while
    # the human had been sent to the Claude app. Background steps are refused
    # now, so there is always somebody at the terminal, and a manufactured
    # prompt would only talk over them.
    # What sclaude itself has to tell it goes first.
    local opening="$news"
    [[ -n "$told" ]] && opening="$(printf '%s%s' "$told" "${news:+$'\n\n'$news}")"
    # A round of step 4 says whether [g] is on (review_go_on): it may have
    # changed since the session opened, and a question asked while the person
    # is away waits for nobody (<if:away> in review.md, for the first round).
    if [[ "$step" == review && -n "$opening" ]] && declare -F review_go_on >/dev/null; then
      if review_go_on "$wt"; then
        opening+=$'\n\n'"[g] is on: I am away this round. Ask me nothing, as review.md says for while I am away."
      else
        opening+=$'\n\n'"[g] is off this round: ask me as review.md says."
      fi
    fi
    if [[ "$step" == code && "$(state_get "$state" steps.code.replanned 2>/dev/null || true)" == true ]]; then
      local part; part="$(parts_label "$state")"
      opening="**The feature was planned again since you last worked on it.** Read \`.sclaude/local/feature/plan.md\` again in full: it replaces the plan you remember. Check with \`git status\` which branch you are on, then bring what is built in line with the plan.${part:+ Build only $part.}${opening:+$'\n\n'$opening}"
    fi
    # No marker_gone for step 1, which writes no marker: the plan's approval
    # closes it.
    if [[ -n "$opening" && "$step" != "plan" ]]; then
      opening="$(printf '%s\n\n%s' "$opening" "$(marker_gone .sclaude/local/feature/session-done)")"
    fi
    RUN_STEP_LAUNCHED=1
    state_set "$state" "steps.$step.gate" null
    step_run "$wt" "$step" open "$session"
    local brief; brief="$(review_brief "$wt" "$step" resumed)"
    # Where this round begins, for the account the session's end gives.
    [[ "$step" == "review" ]] && review_round_begins "$wt"
    ask_feed say "$(phase_line resumed step "$step" "$(step_session_number "$state" "$step" "$session")")$(review_block_told "$wt" "$step")${brief:+ · $brief}${qa:+ · returned by QA}"
    # A round review_reopen kept in this session counts here, as on the round
    # marker's path: the session's next row in review-context.log says which
    # of its rounds it ends (segment in review_stats.py), and in Actions the
    # issue's row how many it worked. A local review's row counts reviewed
    # heads handed to the session instead (run_local_round below): a new
    # thread from a person, with no pass on a new head, adds none there.
    if [[ "$step" == "review" && "$kept" == "kept" ]]; then
      local kept_rounds; kept_rounds="$(state_get "$state" steps.review.rounds 2>/dev/null || true)"
      [[ "$kept_rounds" =~ ^[0-9]+$ ]] || kept_rounds=0
      kept_rounds=$((kept_rounds + 1))
      state_set "$state" steps.review.rounds "$kept_rounds"
      [[ "$review_mode" == "local" ]] || run_rounds "$wt" "$session" "$((kept_rounds + 1))"
    fi
    [[ "$step" == "review" ]] && run_comments "$wt" "$session" "$pr"
    [[ "$local_round" -eq 1 ]] && run_local_round "$wt" "$session"
    # The issue hears of it too, as on the fresh path below. A review session
    # that carries on into its next round comes back through here, its row now
    # counting the findings that round brought; without this the issue kept the
    # first round's count until the session finally ended.
    issue_sync "$wt"
    # Where the review stands, before its session takes it: unless the same
    # table was just printed on this head (review_report_unshown).
    [[ "$step" == "review" ]] && review_report_unshown "$wt" "$slug"
    session_watch_start "$wt" "$session" "" "" "$step"
    ( cd "$wt" && dev_env_load "$wt" && pane_keys_for "$step" "$wt" "$slug" && session_git_env "$session" && claude_launch --resume "$session" \
        --model "$model" --effort "$effort" \
        --permission-mode "$mode" "${extra[@]}" -n "$(session_label step "$state" "$step" "$session")/$slug" ${opening:+"$opening"} )
    session_watch_stop
  else
    session="$(new_session_id)"
    [[ "$step" == code ]] && parts_opened "$state" "$session"
    state_set "$state" "steps.$step.session" "$session"
    # The step's start, for the summary in the issue. We write it only for a new
    # session: for a resumed one the step began then, not now.
    state_set "$state" "steps.$step.started" "$(date -Iseconds)"
    # The rounds a review session closed are counted per session (see
    # review_context_log).
    [[ "$step" == "review" ]] && state_set "$state" "steps.$step.rounds" null
    step_run "$wt" "$step" open "$session"
    [[ "$step" == "review" ]] && run_comments "$wt" "$session" "$pr"
    [[ "$step" == "review" ]] && run_rounds "$wt" "$session" 1
    prompt="$(render_prompt "$step" "$slug" "$pr" "$issue" "$wt")"
    # QA's comments reach a fresh session too. They used to be read only on the
    # resume path, so a hand-back that arrived after the recorded session had
    # gone — the transcript cleaned up, the step closed days ago — was appended
    # to a prompt nobody built and then filed away by watch_seen at the end of
    # this same function: consumed without ever having been shown. A hand-back
    # arriving late is precisely when the transcript is most likely to be gone.
    local qa_fresh returned=""; qa_fresh="$(watch_notes "$slug")"
    # A return with nothing collected is still a return — the card moved with
    # no comment, or the reason is on a line the copy missed — and the session
    # must hear that it was sent back, or it opens on an empty list of review
    # comments and calls the step done.
    if [[ -n "$qa_fresh" ]] || [[ "$step" == "review" \
          && "$(state_get "$state" reopened_by 2>/dev/null || true)" == "returned" ]]; then
      prompt="$(printf '%s\n\n%s\n' "$prompt" "$(return_brief "$wt" "$issue" "$pr")")"
      [[ -n "$qa_fresh" ]] && prompt="$(printf '%s\n\n%s\n' "$prompt" "$qa_fresh")"
      # Whether QA sent it back goes on the line below.
      returned=" · returned by QA"
    fi
    # We update the summary here rather than only at transitions: the session's
    # id is known right now, and the step will live for hours. Otherwise a dash
    # stands on the "in progress" line in the issue all that time — and there is
    # nothing to return to a running step from another machine
    # (`claude --resume`) by.
    # Told something by sclaude — a session that could not be resumed is
    # opened afresh, and what was meant for it still reaches it.
    [[ -n "$told" ]] && prompt="$(printf '%s\n\n%s\n' "$prompt" "$told")"
    local brief; brief="$(review_brief "$wt" "$step")"
    [[ "$step" == "review" ]] && { review_round_ends "$wt"; review_round_begins "$wt"; }
    ask_feed say "$(phase_line started step "$step" "$(step_session_number "$state" "$step" "$session")")$(review_block_told "$wt" "$step")${brief:+ · $brief}$returned"
    RUN_STEP_LAUNCHED=1
    state_set "$state" "steps.$step.gate" null
    issue_sync "$wt"
    # The findings the session opens on, as a table here: the first review
    # run's included, which no session's end had printed yet.
    [[ "$step" == "review" ]] && review_report_unshown "$wt" "$slug"
    session_watch_start "$wt" "$session" "" "" "$step"
    ( cd "$wt" && dev_env_load "$wt" && pane_keys_for "$step" "$wt" "$slug" && session_git_env "$session" && claude_launch --session-id "$session" \
        --model "$model" --effort "$effort" \
        --permission-mode "$mode" "${extra[@]}" -n "$(session_label step "$state" "$step" "$session")/$slug" "$prompt" )
    session_watch_stop
  fi

  # Told above, or a new conversation, which read the new plan.
  [[ "$step" == code ]] && state_set "$state" steps.code.replanned null

  # The session may have run for hours, and sclaude may have changed under it:
  # what follows is then done by the new code rather than by what this process
  # loaded at its start. See code_reload.
  code_reload "$slug" "$step" "$session"
  session_ended "$wt" "$slug" "$step" "$session"
}

# What happens once a step's claude has exited: the round's rotation, the
# step's record, and the way on. Split out of run_step so that a process whose
# code went stale while the session ran can hand exactly this part to a fresh
# one (`sclaude _session-ended`).
session_ended() {
  local wt="$1" slug="$2" step="$3" session="$4"
  local state="$wt/.sclaude/local/feature/state.json"
  # after_step reads these as run_step's; after code_reload there is no
  # run_step above, and `set -u` stops on the first of them.
  local pr issue
  pr="$(state_get "$state" pr 2>/dev/null || true)"
  issue="$(state_get "$state" issue 2>/dev/null || true)"
  # What the review handed this session over all its rounds, before its row
  # is written for the last time.
  [[ "$step" == "review" ]] && run_comments "$wt" "$session" "$pr"
  # And what this launch of it cost, for the review report.
  [[ "$step" == "review" ]] && run_cost "$wt" "$session"

  # A session that never got going did not work — it refused to start. Asking
  # "is the step finished?" after that means offering to close a step that never
  # was.
  #
  # By the transcript rather than by the clock: see session_started. The clock
  # timed the wrapper and let a stillborn session through whenever the launch
  # itself took longer than the threshold.
  if ! session_started "$wt" "$session"; then
    # The topic heard it started: it hears this end, numbered while the run
    # is still there to number it.
    ask_feed say "$(phase_line ended step "$step" "$(step_session_number "$state" "$step" "$session")") · claude exited at once, see the terminal"
    step_run "$wt" "$step" drop "$session"
    warn ""
    warn "  claude exited immediately — the step never started."
    # Run in a tab, it printed there, and the tab went with it: what is
    # "above" here is sclaude's own output. The tab's log kept the rest.
    local tab_end=""
    pane_marked "$session" && tab_end="$(pane_last_exit "$wt")"
    if [[ -n "$tab_end" ]]; then
      local code="${tab_end%%$'\n'*}" line
      case "$code" in
        130|143) warn "  Its tab ended it (exit $code): Ctrl-C there, or the tab was closed." ;;
        0)       warn "  It exited on its own (exit 0) before the session began." ;;
        *)       warn "  It exited with code $code." ;;
      esac
      if [[ "$tab_end" == *$'\n'* ]]; then
        info "  What it wrote:"
        while IFS= read -r line; do info "    $line"; done <<<"${tab_end#*$'\n'}"
      fi
      info "  The tab's log: $PANE_LOG. The step stays where it was."
    else
      warn "  See what it printed above; the step stays where it was."
    fi
    return 0
  fi
  # The person's word from sclaude's tab, if they gave one (session_keys in
  # pane.sh). Forward ([n], [N]) is acted on below, once the watcher's marker
  # has made it a session sclaude closed. Again, later ([R]) closed it as
  # /exit would, so a marker it wrote meanwhile is not acted on: the
  # person's word came after it.
  local said_key taken_at=""
  said_key="$(session_ctl_take "$session")"
  [[ "$said_key" == later ]] && rm -f "$(done_marker "$wt")"
  # When the key closed it: the marker the watcher wrote then (capture_plan).
  # To the fraction of a second: the plan's call may be written in the same
  # second, just before.
  [[ "$said_key" == next* ]] && taken_at="$(stat -c %.Y "$(done_marker "$wt")" 2>/dev/null || true)"
  # The session said it was done and the watcher closed it: its report is
  # printed here, since claude's screen went with it, and the gates after it
  # act on what they find without asking — the person did not type /exit, so
  # nobody is at the session's end to answer. See done_marker. Step 4's gate
  # goes back to a session unasked either way, unless the person left the
  # session with [g] off (SESSION_EXITED below, review_close_gate).
  SESSION_AUTO_CLOSED=""
  session_closed "$(done_marker "$wt")" "$wt" "$session" "" "$(review_tally "$wt" "$step")" \
    step "$step" "$(step_session_number "$state" "$step" "$session")" \
    && SESSION_AUTO_CLOSED=1
  # Left by the person — /exit, or Ctrl-C in sclaude's tab — with no key of
  # sclaude's tab said: step 4's gate holds the rounds there (review_close_gate).
  SESSION_EXITED=""
  [[ -z "$SESSION_AUTO_CLOSED" && -z "$said_key" ]] && SESSION_EXITED=1
  # Who ended it, for the history's way out of the session and the gates
  # after it: the session on its marker, the person by a key of sclaude's
  # tab, or by /exit or Ctrl-C.
  SESSION_BY=person
  case "$said_key" in
    next)       SESSION_HOW="tab [n]" ;;
    next-later) SESSION_HOW="tab [N]" ;;
    # Auto mode took the plan on screen as approved (session_watch_start).
    next-auto)  SESSION_BY=sclaude SESSION_HOW="auto mode" ;;
    later)      SESSION_HOW="tab [R]" ;;
    *) if [[ -n "$SESSION_AUTO_CLOSED" ]]; then SESSION_BY=session SESSION_HOW="its done marker"
       else SESSION_HOW="/exit or Ctrl-C"; fi ;;
  esac
  [[ "$step" == "review" && -n "$SESSION_AUTO_CLOSED" ]] && review_round_ends "$wt"
  # Step 2 asks its question in its own dialog (code_accepted). A yes there
  # finishes the session as the terminal's yes does: the step waits for the
  # regression alone (`steps.code.gate`), so after_step asks nothing, and a
  # start after an interruption on the way — the friction review cut off, a
  # Ctrl-C — goes to the regression rather than back into this session.
  # after_step writes the criteria: before reading the yes on a pass that is
  # not back at the gate, and on every pass before the step closes.
  #
  # A part nobody is asked about is finished by its own marker the same way,
  # once it holds commits: the marker is gone by now, and a finished session
  # reopened after an interruption has nothing to write it again for.
  if [[ "$step" == "code" && -n "$SESSION_AUTO_CLOSED" ]]; then
    if code_accepted "$wt" "$session"; then
      code_taken "$state" person "Accept in the session's dialog"
    elif [[ -z "$said_key" ]] && parts_unasked "$wt" && parts_committed "$wt"; then
      code_taken "$state" sclaude "part $(parts_now "$state"): asked once the parts are in"
    # Auto mode: nobody is asked (code.md's <if:auto-run>), and the
    # session's marker is its end; the regression still decides.
    elif [[ -z "$said_key" ]] && declare -F auto_gates >/dev/null && auto_gates; then
      code_taken "$state" sclaude "auto mode"
    fi
  fi
  # [n] or [N] in sclaude's tab is the same yes, and for step 1 the approval
  # of the plan on screen: after_step then goes on without asking.
  if [[ "$said_key" == next* && -n "$SESSION_AUTO_CLOSED" ]]; then
    session_take_as_done "$wt" "$step" "$taken_at" || true
  fi
  # Left by the person in a tab of its own: the tab closed with its last
  # message, which is often the one that says what is left — once a review
  # session's account of what it resolved and what it waits for went with it.
  if pane_marked "$session" && [[ -z "$SESSION_AUTO_CLOSED" ]]; then
    session_report "$wt" "$session"
  fi
  plan_report "$wt" "$step"
  if [[ "$step" == "review" ]]; then
    reword_after_session "$wt" "$said_key" || true
    review_yours_report "$wt" "$pr" || true
  fi
  # The review's table — unless a pass on this machine reads the session's
  # push next: its table, made after this session, carries the session's row
  # too, and printed here as well the two stood one under the other with a
  # heading between, three times in one review. Owed, should the gate end
  # without a pass (review_close_report).
  if [[ "$step" == "review" ]]; then
    if [[ "$said_key" != later && "$(project_review_mode "$wt")" == local ]] && ! local_review_done "$wt"; then
      REVIEW_REPORT_OWED=1
    else
      review_report "$wt" "$slug"
    fi
  fi
  if [[ "$step" == "review" ]]; then
    local closed_rounds; closed_rounds="$(state_get "$state" "steps.$step.rounds" 2>/dev/null || true)"
    [[ "$closed_rounds" =~ ^[0-9]+$ ]] || closed_rounds=0
    review_context_log "$wt" "$slug" "$session" "$([[ -n "$SESSION_AUTO_CLOSED" ]] && echo done || echo exit)" \
      "$(review_context "$wt" "$session")" "$closed_rounds"
  fi
  # A session that wrote its marker ended its own work, and its row in the
  # issue says so: without a reason an earlier row reads "interrupted", as it
  # did for every review session the review on this machine sent back to.
  step_run "$wt" "$step" end "$session" "${SESSION_AUTO_CLOSED:+finished}"
  # Where step 4's polish round will start: kept for a session that ended
  # on its own marker, no key of the tab said (review_polish_mark).
  [[ "$step" == code ]] \
    && review_polish_mark "$wt" "$([[ -n "$SESSION_AUTO_CLOSED" && -z "$said_key" ]] && echo own)"

  # The way out of the session to the step's check — not after [R], which
  # leaves the step where it is. Before the friction review: one cut off
  # leaves the check to the next start's gate, which does not write it.
  if [[ "$said_key" != later ]]; then
    case "$step" in
      plan)   cycle_edge "$wt" plan approve "$SESSION_BY" "$SESSION_HOW" ;;
      code)   cycle_edge "$wt" code works "$SESSION_BY" "$SESSION_HOW" ;;
      pr)     cycle_edge "$wt" pr pr_check "$SESSION_BY" "$SESSION_HOW" ;;
      # Wherever the review runs, it reads the push next: step 4's gate
      # waits for it or runs it. With none, straight to the gate.
      review) if [[ "$(project_review_mode "$wt")" == off ]]; then
                cycle_edge "$wt" review review_close "$SESSION_BY" "$SESSION_HOW"
              else
                cycle_edge "$wt" review review_run "$SESSION_BY" "$SESSION_HOW"
              fi ;;
    esac
  fi

  # The friction review follows every session, not every step.
  #
  # It used to run once the step closed, on the reasoning that the fix is
  # needed by the step about to start. The reasoning holds, one level down: the
  # next thing to start is the next session, and that is often the same step's.
  # The review step rotates a session per round of the automatic review — one pull
  # request ran seven — so a ban the first round hit could be met by every round after
  # it and still be reviewed only once, at the end. A session that leaves the
  # step open (a "no" to the question, an unmerged review) used to carry its
  # entries into the next one with nobody reading them.
  #
  # Before after_step rather than after it: after_step leads into the next step
  # and does not come back, and on the last step it leads to remind_prod, whose
  # cmd_done removes the tree with .sclaude/local/feature/ and an unread log in it. Closing a
  # step after this adds no review of its own — its last session has just had
  # one.
  #
  # If the review did not take place — a limit, a closed terminal — we stop
  # here, as between steps before: the session is recorded, and
  # `sclaude <feature>` returns to the review first (cmd_resume).
  if ! run_friction "$wt" "$slug" "$(step_run_key "$state" "$step" "$session")"; then
    info "  The feature waits for it: $SELF $slug"
    return 0
  fi

  # The QA hand-back has been delivered: the session above was given it as its
  # opening prompt. Clearing it here, before after_step, rather than after:
  # after_step leads into the next step and does not come back, so anything
  # below it would run only when the whole remaining cycle has unwound.
  #
  # Left uncleared, the same comments were prepended to every later resume of
  # this feature — and, worse, suppressed the accurate `review_news` message,
  # because the QA branch is tested first. The session kept being told to
  # address complaints it had already addressed.
  watch_seen "$slug"

  # [R]: everything a person's /exit is followed by has run, the friction
  # review included; the step's checks are not, and the step stays.
  if [[ "$said_key" == later ]]; then
    echo ""
    say_here "${BOLD}Closed at your word ([R]): the step stays where it is.${OFF}"
    info "  Come back with: $SELF $slug — it opens this conversation again."
    return 0
  fi

  after_step "$wt" "$slug" "$step"
}

# What [n] and [N] in sclaude's tab take as said for a step's session
# (session_keys in pane.sh), beside the marker the watcher writes: the
# answers that end steps 1 and 2 in the session itself — the plan on screen
# approved, step 2's work accepted. Marked as the step's gate, which
# after_step reads as that yes; step 1's plan is read back now, its call still
# unanswered in the transcript (capture_plan reads the gate). With no plan
# presented there is nothing to take, and it returns 1: after_step then sends
# the session back to present one, as after any end without a plan. Steps 3
# and 4 end on their marker alone.
#
#   session_take_as_done <wt> <step> [<seconds it was closed at>]
session_take_as_done() {
  local wt="$1" step="$2" taken_at="${3:-}" state="$1/.sclaude/local/feature/state.json"
  case "$step" in
    plan)
      state_set "$state" "steps.$step.gate" true
      state_set "$state" "steps.$step.taken_at" "${taken_at:-null}"
      if ! capture_plan "$wt"; then
        state_set "$state" "steps.$step.gate" null
        warn "  No plan was presented in the session, so there is none to take as approved."
        return 1
      fi ;;
    code)
      code_taken "$state" person "$SESSION_HOW"
      # Written as the session ends, as on a yes in the session (after_step).
      extend_acceptance "$wt" ;;
  esac
  return 0
}

# Step 2's session is finished, and who took its work as done: the person, or
# sclaude on a part's own marker. Kept with the gate, not worked out from
# `partAccept` when the gate is read: the setting may have changed since.
# `accept_by` holds for as long as the gate does — a part's marker is no
# Accept once the project asks for one. `accept_how` only until after_step
# has written the history's row, so that a run cut off before it still
# writes it, and one cut off after it does not write it twice.
#
#   code_taken <state> person|sclaude <how>
code_taken() {
  state_set "$1" steps.code.accept_by "$2"
  state_set "$1" steps.code.accept_how "$3"
  state_set "$1" steps.code.gate true
}

# Leaving a session means nothing in itself — a step is closed by its result
# rather than by a process that has ended. While there is no result, launching
# again returns to the same step with the same context.
#
# We ask only where the result cannot be looked at. Three steps out of four leave
# a checkable trace, and each has its own:
#
#   plan   — the approved plan, which is .sclaude/local/feature/plan.md. It is approved in the
#            session itself, in a dialogue where the plan is visible whole;
#            asking the same thing a second time, when the plan is no longer
#            before one's eyes, means teaching people to hit Enter without
#            looking.
#   pr     — the PR that was opened. gh shows it, and step 4 needs its number
#            anyway.
#   review — a merged PR. The review ended not when the window closed but when
#            the work travelled into main.
#
# That leaves `code`: "the code is ready" is a judgement, it leaves no trace in
# the world, and only a human can close the step.
#
# A question whose answer is already known is not insurance but a habit of
# answering without looking. Should a human get it wrong, the feature travels to
# a review of a PR that does not exist. Changing one's mind after an automatic
# close is possible: `sclaude replan <feature>` returns the feature to step 1.
after_step() {
  # <gate_only>: "gate" when run_step comes straight back to the closing
  # check of a step whose session is already finished (`steps.<step>.gate`).
  local wt="$1" slug="$2" step="$3" gate_only="${4:-}"
  local state="$wt/.sclaude/local/feature/state.json" next answer
  # A run_step called from the checks below (step 4's open threads) is sent
  # to the session, and must open it rather than take run_step's way back to
  # these checks on `steps.<step>.gate`.
  # Local, so it ends with this call however it returns.
  local RUN_STEP_IN_GATE=1

  echo ""
  case "$step" in
    plan)
      if ! capture_plan "$wt"; then
        # Whoever ended the session moved on to the check, which found nothing.
        cycle_edge "$wt" approve plan_check "${SESSION_BY:-person}" "${SESSION_HOW:-}"
        cycle_edge "$wt" plan_check plan sclaude "capture_plan" note="no approved plan text"
        # Back to the session next time, not to this check: a gate marked by
        # [n] or [N] (session_take_as_done) found nothing to close on.
        state_set "$state" "steps.$step.gate" null
        warn "  No approved plan in this session — the step is not finished."
        auto_return "$wt" "$slug" "$step" \
          "**sclaude could not read the approved plan's text**, so step 1 is not finished: the plan was approved, but the text behind it was not kept. Present the plan for approval again, in full." \
          && return 0
        info "  Approve the plan in the session (it is shown for review), then leave."
        info "  Come back with: $SELF $slug"
        return 0
      fi
      # The approval: in the session's dialog, or [n] in sclaude's tab, or
      # auto mode's (session_watch_start).
      if [[ "${SESSION_HOW:-}" == "auto mode" ]]; then
        cycle_edge "$wt" approve plan_check sclaude "auto mode"
      elif [[ "${SESSION_HOW:-}" == "tab ["* ]]; then
        cycle_edge "$wt" approve plan_check person "$SESSION_HOW"
      else
        cycle_edge "$wt" approve plan_check person "the plan approved in the session"
      fi
      info "  Plan saved to .sclaude/local/feature/plan.md — it is what step 2 starts from."
      sync_acceptance "$wt" "$slug" && cycle_edge "$wt" plan_check ac sclaude "the issue's criteria"
      ;;
    pr)
      # capture_pr asks gh for the number and puts it into the state — and it
      # is the check as well: the number appeared there, so there is a PR.
      # capture_pr itself says nothing about either a missing PR or a missing
      # network, so we look at the state.
      local number
      capture_pr "$wt"
      number="$(state_get "$state" pr || true)"
      # Reopened after a merge, the branch still answers with the merged pull
      # request until the new one is open, and that number is not this step done.
      local seen; seen="$(state_get "$state" reopened_pr 2>/dev/null || true)"
      [[ -n "$seen" && "$seen" != "null" && "$number" == "$seen" ]] && number=""
      if [[ -z "$number" || "$number" == "null" ]]; then
        cycle_edge "$wt" pr_check pr sclaude "gh" note="no pull request for the branch"
        warn "  No pull request for this branch yet — the step is not finished."
        auto_return "$wt" "$slug" "$step" \
          "**sclaude found no pull request for this branch**, so step 3 is not finished. Open it, then finish as the prompt says." \
          && return 0
        info "  Open it in the session, then leave."
        info "  Come back with: $SELF $slug"
        return 0
      fi
      # The pull request is what the automatic review reads. A commit left
      # unpushed is one step 4 starts without and the review never sees.
      local unpushed
      unpushed="$(python3 "$LIB/review/pr_context.py" --unpushed "$wt" "$number" 2>/dev/null || true)"
      if [[ "$unpushed" =~ ^[1-9][0-9]*$ ]]; then
        cycle_edge "$wt" pr_check pr sclaude "gh" note="$unpushed commit(s) not pushed"
        warn "  $unpushed commit(s) here are not on GitHub — PR #$number does not carry them."
        auto_return "$wt" "$slug" "$step" \
          "**$unpushed commit(s) on this branch are not pushed**, so PR #$number does not carry them. Push the branch, then finish as the prompt says." \
          && return 0
        info "  Push it in the session, then leave."
        info "  Come back with: $SELF $slug"
        return 0
      fi
      ;;
    review)
      # A reopened feature's session opened its new pull request just now:
      # everything below — the gate, the push, the close — is about that one.
      capture_reopened_pr "$wt"
      pr="$(state_get "$state" pr 2>/dev/null || true)"
      # Leaving the session is not the review being done. Once a third round's
      # session exited while the automatic review of its push was still
      # running, and that review then opened six new threads: closing here
      # would have sent the feature to QA with them. So the step closes only
      # once the review has finished with the pushed head and left nothing
      # open — or when the human says to close it anyway.
      #
      # Not again on a regression gate's restart (regression_restart): this check
      # passed before that gate began, and the fix held back since would read
      # here as "not pushed".
      if ! regression_carry_for "$wt" "$slug" local && ! review_close_gate "$wt" "$slug" "${pr:-}"; then
        review_owed_table "$wt" "$slug"
        return 0
      fi
      review_owed_table "$wt" "$slug"
      # The release candidate's own gate. Step 4 pushes fixes to the branch,
      # and between the last of them and the merge nothing ran the suite: the
      # regression from step 2 was green about code that has since changed.
      #
      # Red here keeps the step open: the preview QA will look at is built from
      # this tree, and handing QA a branch the suite already fails on wastes
      # the one check only a person can make.
      #
      # Not for a change nothing deploys (no_change.sh): there is no preview
      # for QA, and the suite would test main's product.
      if no_deploy_feature "$wt"; then
        no_deploy_say "No local regression before the merge."
        # For after the merge, should it have carried more (remind_prod); and an
        # earlier run's red is no longer about this tree.
        state_set "$state" no_deploy_pr "${pr:-null}"
        state_set "$state" regression.local.status null
      else
        state_set "$state" no_deploy_pr null
        # Marked as step 2's is, and for the same hang (run_step).
        state_set "$state" "steps.$step.gate" true
        if ! regression_gate "$wt" "$slug" local; then
          [[ -n "${REGRESSION_TAKEN_OVER:-}" ]] && state_set "$state" "steps.$step.gate" null
          info "  The review waits for a green regression: $SELF $slug"
          return 0
        fi
      fi
      # A red run above opens a fixing session, which commits its fix and is
      # not told to push (a step's next session pushes it on the way in, in
      # run_step, but the step may close right here). review_close_gate has
      # already asked whether the pull request carries every commit, so
      # nothing asked again: once
      # the fix went green here, the preview was deployed from this tree with
      # it, QA accepted that preview — and the pull request merged without it.
      # So it is pushed now, and the review reads it like any other push.
      local fix_pushed=0
      regression_push_fix "$wt" "${pr:-}" || fix_pushed=$?
      # A refused push goes to the session, told why: a passing blip it just
      # pushes again, a pre-push hook or a branch moved on GitHub it fixes,
      # and a worktree left on main or detached it puts back on the branch.
      # Back to it by itself after a session that closed itself (at most
      # AUTO_RETURNS), straight away on run_step's way back; after a /exit
      # the next start opens it, the mark gone.
      if [[ "$fix_pushed" -eq 2 ]]; then
        state_set "$state" "steps.$step.gate" null
        # Empty, not an error, on a detached HEAD.
        local here; here="$(git -C "$wt" branch --show-current 2>/dev/null || true)"
        local unpushed="**The regression's fix could not be pushed to PR #${pr:-?}.** sclaude's push was refused, or the worktree is not on the feature's branch (${here:-a detached HEAD} now). Get the commits onto the pull request — push them, fix what refused the push (a pre-push hook, a branch that moved on GitHub), or bring them onto the feature's branch — then finish as the prompt says."
        auto_return "$wt" "$slug" "$step" "$unpushed" && return 0
        if [[ "$gate_only" == "gate" ]]; then
          run_step "$wt" "$slug" "$step" "$unpushed"
          return 0
        fi
        info "  The review waits for the fix to reach PR #${pr:-?}: $SELF $slug"
        return 0
      fi
      if [[ "$fix_pushed" -eq 0 ]] && ! review_close_gate "$wt" "$slug" "${pr:-}"; then
        review_owed_table "$wt" "$slug"
        return 0
      fi
      review_owed_table "$wt" "$slug"
      local branch; branch="$(state_get "$state" branch || true)"
      # The review closes here and the pull request stays open.
      #
      # This used to wait for the merge, and that put the whole back half of the
      # cycle in the wrong order: the preview, its regression, "In QA" and the
      # QA watch all live in remind_prod, which runs only once this step has
      # closed — so the branch was merged first and QA looked at main
      # afterwards, when their verdict could no longer hold anything back.
      # One feature showed it plainly: the review step closed in the same
      # second its pull request was merged, and the preview was deployed after both.
      #
      # The order now is review → preview → QA → merge. The waits for QA and
      # for the merge are in remind_prod (qa_wait, merge_wait), after the
      # deployment QA is meant to look at exists.
      #
      # One merged case is still refused: after a hand-back from a feature that
      # was merged before QA saw it (the old order), the branch's pull request
      # is still that merged one. `reopened_pr` records the number QA saw, and a
      # merged pull request cannot be reopened, so the fix needs a new one before
      # this step may close. A pull request that is still open takes the fix
      # itself, and closes the step as any other would.
      #
      # capture_pr has already run for this step, so `pr` is whatever the branch
      # carries now rather than what the state remembered.
      # The fix must stay on the branch the state names. Every later question
      # — which pull request, is it merged, what the preview deploys — is
      # asked of that name, and a fix on another branch leaves the old one
      # answering MERGED: the review would close on it, the preview and QA be
      # skipped as already merged, and production ship main without the fix.
      local on_branch; on_branch="$(git -C "$wt" branch --show-current 2>/dev/null || true)"
      if [[ -n "$branch" && -n "$on_branch" && "$on_branch" != "$branch" ]]; then
        echo ""
        warn "  The worktree is on $on_branch, and this feature is $branch."
        info "  sclaude follows the feature by its branch, so the fix has to be on it:"
        info "  switch back, merge $on_branch into it (or cherry-pick the fix), push,"
        info "  and open the pull request from $branch."
        info "  Come back with: $SELF $slug"
        # Its session's work, not these checks' again (run_step's way back).
        state_set "$state" "steps.$step.gate" null
        return 0
      fi

      local seen_pr; seen_pr="$(state_get "$state" reopened_pr 2>/dev/null || true)"
      local now_pr; now_pr="$(state_get "$state" pr 2>/dev/null || true)"
      local pr_state=""
      [[ -n "$branch" ]] && pr_state="$(branch_pr_state "$branch")"
      if [[ -n "$seen_pr" && "$seen_pr" != "null" && "$seen_pr" == "$now_pr" \
            && "$pr_state" == "MERGED" ]]; then
        echo ""
        case "$(state_get "$state" reopened_by 2>/dev/null || true)" in
          prod) if [[ "$(state_get "$state" regression.prod.deploy_failed 2>/dev/null || true)" =~ ^(null)?$ ]]; then
                  warn "  This is still the pull request production was rolled back from (#$seen_pr)."
                else
                  warn "  This is still the pull request whose ship to production failed (#$seen_pr)."
                fi ;;
          returned|qa) warn "  This is still the pull request the feature was returned on (#$seen_pr)." ;;
          *)    warn "  This is still the merged pull request the review was reopened on (#$seen_pr)." ;;
        esac
        info "  A merged pull request cannot be reopened, so the fix needs one of"
        info "  its own; the review stays open until the branch carries it."
        info "  Come back with: $SELF $slug"
        # The session opens the new pull request: it is where the next start goes.
        state_set "$state" "steps.$step.gate" null
        return 0
      fi

      # Before QA reads the criteria: a merged pull request has had its QA.
      if [[ "$pr_state" != "MERGED" ]]; then
        extend_acceptance "$wt" reworded
        reword_acceptance "$wt"
      fi
      if blocks_before_last "$wt"; then
        info "  The review of $(blocks_label "$wt") of PR #${pr:-?} closed."
      elif [[ "$pr_state" == "MERGED" ]]; then
        info "  PR #${pr:-?} is merged — the review is done."
      else
        # What comes next is remind_prod's to say, a few lines on ("PR #N is
        # open. Next: …"): said here too, it came twice in five lines.
        info "  Review closed."
      fi
      ;;
    *)
      # Criteria the session agreed with the human mid-step are in the plan
      # only; QA ticks in the issue. Written as the session ends — before the
      # question, or on an accept in the session — so that the list does not
      # wait for the person or the regression; and again before the step
      # closes, since step 3 copies the issue's list into the pull request:
      # that one catches a write cut off or refused, a pass back at the gate,
      # and criteria a fixing session added. It writes only what the issue
      # lacks, and leaves rewordings to the first write and to step 4. Never a hold: a write GitHub
      # refuses is warned about, and the plan keeps the list (sync_acceptance).
      #
      # Once the work is taken as done (code_taken) there is nothing to ask
      # again: back at the gate (run_step, `steps.code.gate`), or straight
      # from session_ended — accepted in the session itself, through the
      # question code.md ends on, with a key of sclaude's tab, or, for a part
      # nobody is asked about (parts_unasked), by its own marker. Otherwise it
      # is asked here: the session left with /exit, a proposal still open, a
      # part with no commit of its own, or a gate a part's marker set where
      # the project now asks for an Accept of each part. An empty part must
      # not pass unasked: no_deploy_feature would skip its regression, and
      # the next part would start on top of it.
      local accept_by accept_how gate asked=""
      gate="$(state_get "$state" "steps.$step.gate" 2>/dev/null || true)"
      accept_by="$(state_get "$state" steps.code.accept_by 2>/dev/null || true)"
      accept_how="$(state_get "$state" steps.code.accept_how 2>/dev/null || true)"
      [[ "$gate_only" == "gate" && -z "$accept_how" ]] || extend_acceptance "$wt"
      # Taken by auto mode, it goes on while auto mode drives the feature; a
      # person who carries it on after auto mode stopped is asked.
      if [[ "$gate" == "true" ]] && { [[ "$accept_by" != sclaude ]] || parts_unasked "$wt" \
           || { declare -F auto_gates >/dev/null && auto_gates; }; }; then
        answer=y
        # Said only for a key in this terminal: an Accept in the session's
        # dialog is in the session's last message, printed just above, and the
        # line naming both ways told nobody which one it had been.
        [[ "$gate_only" != "gate" && "$accept_how" == "tab ["* ]] \
          && info "  You accepted the work with ${accept_how#tab } in this terminal."
      else
        # What a no is followed by is chosen with the question: `partAccept`
        # may change while it waits.
        local question wrong_ask wrong_lead
        if parts_unasked "$wt"; then
          local part_now part_next="the next part starts on top of it"
          part_now="$(parts_now "$state")"
          (( part_now < $(parts_last "$state") )) || part_next="the whole feature is checked next"
          if ! parts_committed "$wt"; then
            warn "  No commit of part $part_now's own was found on its branch."
          else
            info "  Part $part_now was not taken as built when its session ended."
          fi
          [[ -z "$(worktree_dirt "$wt")" ]] \
            || warn "  The tree has uncommitted work, which is not in the part until it is committed."
          question="Take part $part_now as built? On a yes $part_next."
          wrong_ask="What should the session do?"
          wrong_lead="Part $part_now is not finished. The person says:"
        else
          [[ "$gate" == "true" ]] \
            && info "  The part ended on its own marker; the project now asks for your Accept of each part."
          question="Please check everything yourself after AI. Do you confirm that everything works as it should?"
          wrong_ask="What is not working?"
          wrong_lead="The person checked the work and it does not work yet:"
        fi
        asked=1 accept_by=person
        ask "${BOLD}$question [y/n] ${OFF}" answer yn || true
        accept_how="$ASKED_HOW"
      fi
      if ! is_yes "$answer"; then
        # Not taken after all: a part's marker, where one had set the gate,
        # does not stand against a no. No answer is not one: the gate stays,
        # and the next start asks again.
        is_no "$answer" && state_set "$state" "steps.$step.gate" null
        # Back to the same session, which knows what it built: a person is in
        # the loop, so there is no limit on how often. What they say is wrong
        # becomes its first message, rather than opening on an empty prompt.
        local wrong=""
        ask "${BOLD}$wrong_ask It goes back to the session as your message (Enter to leave the step for later): ${OFF}" wrong || true
        if [[ -z "$wrong" ]]; then
          info "The step stays current. Come back with: $SELF $slug"
          return 0
        fi
        # A remark is a no, whatever the answer before it was.
        state_set "$state" "steps.$step.gate" null
        info "  Back to the development session."
        cycle_edge "$wt" works code person "$ASKED_HOW" note="${wrong:0:200}"
        run_step "$wt" "$slug" "$step" "**$wrong_lead** $wrong"
        return 0
      fi
      if [[ -n "$asked" || -n "$accept_how" ]]; then
        cycle_edge "$wt" works pr "$accept_by" "$accept_how"
        state_set "$state" steps.code.accept_by "$accept_by"
        state_set "$state" steps.code.accept_how null
      fi
      # The human's word says the work is done; the regression says whether it
      # works. This is the trace in the world that `code` was missing — the
      # other three steps have one, and until now this step closed on a
      # judgement alone.
      #
      # After the question rather than before it: a run takes minutes, and
      # spending them on a step the human was not claiming to have finished is
      # how a gate teaches people to dread the question. The gate opens a
      # fixing session itself when the run is red, so there is nothing to say
      # here beyond where the feature now waits.
      #
      # Unless the feature changed nothing of its own: then there is nothing
      # for the suite, the pull request or a deployment to be about, and the
      # cycle ends here (no_change.sh).
      #
      # And no regression for a change nothing deploys (no_change.sh): the
      # suite would test main's product, which this branch does not touch.
      if ! parts_building "$state" && no_change_feature "$wt" >/dev/null; then
        no_change_finish "$wt" "$slug" code
        return 0
      fi
      if no_deploy_feature "$wt"; then
        if parts_building "$state"; then
          no_deploy_say "No local regression for this part."
        else
          no_deploy_say "No local regression: the pull request and its review come next."
        fi
        # An earlier run's red is no longer about this tree.
        state_set "$state" regression.local.status null
      else
        # The session is finished and the person has confirmed it: from here
        # the step waits on the regression alone. Marked before the run, so
        # that a red one, or a Ctrl-C in it, brings the next `sclaude
        # <feature>` back here rather than into the finished session (see
        # run_step).
        state_set "$state" "steps.$step.gate" true
        if ! regression_gate "$wt" "$slug" local; then
          # Out of fixing sessions, and the person said they would take it on:
          # the next start opens the step's session for them, not the suite.
          [[ -n "${REGRESSION_TAKEN_OVER:-}" ]] && state_set "$state" "steps.$step.gate" null
          info "  The step waits for a green regression: $SELF $slug"
          return 0
        fi
      fi
      # `reworded`: a criterion worded otherwise in the issue was reported by
      # the write above, and step 4 asks about it (reword_acceptance).
      extend_acceptance "$wt" reworded
      ;;
  esac

  step_run "$wt" "$step" close
  case "$step" in
    plan)   cycle_edge "$wt" plan_check code sclaude "the plan kept in plan.md" ;;
    pr)     if [[ "$(project_review_mode "$wt")" == off ]]; then
              cycle_edge "$wt" pr_check review_close sclaude "gh" note="PR #${number:-?}, all pushed"
            else
              cycle_edge "$wt" pr_check review_run sclaude "gh" note="PR #${number:-?}, all pushed"
            fi ;;
    review) cycle_edge "$wt" review_close preview "${REVIEW_CLOSE_BY:-sclaude}" "${REVIEW_CLOSE_HOW:-}" \
              note="${REVIEW_CLOSE_NOTE:-}" ;;
  esac
  # A part built or a review block read is not the step done: the topic
  # hears "Part n/m built" or "Block n/m reviewed" below, and a "Step done"
  # before each of them said the step had ended while it went on. The
  # review's is said after blocks_next, which tells the seams' close last.
  if [[ "$step" != review ]] && ! { [[ "$step" == code ]] && parts_building "$state"; }; then
    ask_feed say "$(phase_line done step "$step")"
  fi
  # The automatic returns are counted per closing of a step: a step that
  # closed has used none of them on its next run.
  state_set "$state" "steps.$step.auto_returns" null 2>/dev/null || true
  state_set "$state" "steps.$step.gate" null 2>/dev/null || true
  state_set "$state" "steps.$step.done" true
  state_set "$state" "steps.$step.finished" "$(date -Iseconds)"
  # The person's "enough" was about this round of step 4: a review the
  # feature is sent back to starts without it.
  if [[ "$step" == "review" ]]; then
    state_set "$state" steps.review.enough null
    # [g] is the person's for the whole review; its rounds count afresh.
    state_set "$state" steps.review.go_on_rounds null
    state_set "$state" steps.review.go_on_ceiling null
    review_said_drop
  fi
  # The step closed for real, so it is no longer a reopened one. The mark
  # describes a pass rather than the feature: left behind, it would keep a
  # merged PR from ever closing this step again.
  state_set "$state" reopened null 2>/dev/null || true
  state_set "$state" reopened_pr null 2>/dev/null || true
  state_set "$state" reopened_by null 2>/dev/null || true

  # A part built: the next part's session — or the whole feature's (parts.sh).
  if [[ "$step" == code ]] && parts_building "$state"; then
    parts_built "$wt" "$slug"
    return 0
  fi
  # The whole accepted: the parts become one branch, and the feature goes on
  # as one, its pull request opened from it (parts_join).
  if [[ "$step" == code ]] && parts_whole "$state"; then
    history_add "$state" parts accepted
    state_set "$state" parts.accepted true
    parts_join "$wt" "$slug"
    return 0
  fi
  # A review block closed: the next one is read (review_blocks.sh).
  if [[ "$step" == review ]] && blocks_next "$wt" "$slug"; then
    # A new block's reading, not a round of the last: announced again.
    STEP_ANNOUNCED=""
    run_step "$wt" "$slug" review
    return 0
  fi
  [[ "$step" == review ]] && ask_feed say "$(phase_line done step "$step")"

  if ! next="$(step_next "$step")"; then
    state_set "$state" step "done"
    issue_sync "$wt"
    echo ""
    echo "${GREEN}Feature '$slug' is through its session steps.${OFF}"
    remind_prod "$wt" "$slug"
    return 0
  fi

  state_set "$state" step "$next"

  # The PR's number is already in the state: capture_pr wrote it when closing
  # step 3 — step 4 needs it to read the comments. So the summary goes into the
  # issue with the number rather than without it.
  issue_sync "$wt"

  # There is no "shall we go on?" question here: a closed step is what
  # readiness to go on means, and a confirmation with nothing to prevent only
  # teaches people to hit Enter without looking. Changing one's mind is still
  # possible — Ctrl-C.
  run_step "$wt" "$slug" "$next"
}

# Back to the session of a step whose closing check failed, when sclaude
# closed it rather than a person — so there is nobody at its end to ask.
#
#   auto_return <wt> <slug> <step> <why>
#
# The same session is resumed, told <why>: it knows what it tried and where it
# stopped, and a fresh one would have to find that out again. At most
# AUTO_RETURNS times per closing of the step; after that, and after a person's
# /exit, it returns 1 and the caller says what to do by hand. Every return
# spends the subscription's limit, and a check that fails twice is more likely
# a problem for a person than for a third try.
AUTO_RETURNS=2
auto_return() {
  local wt="$1" slug="$2" step="$3" why="$4" state="$1/.sclaude/local/feature/state.json" used
  [[ -n "${SESSION_AUTO_CLOSED:-}" ]] || return 1
  used="$(state_get "$state" "steps.$step.auto_returns" 2>/dev/null || true)"
  [[ "$used" =~ ^[0-9]+$ ]] || used=0
  if [[ "$used" -ge "$AUTO_RETURNS" ]]; then
    warn "  $used automatic returns to the session did not help — it needs you."
    return 1
  fi
  # Counted before the session opens: its own end comes back here, and must
  # see this return as spent. Given back if run_step opened nothing — a merge
  # conflict, the session open elsewhere — so the caller says what to do by
  # hand, and the next attempt still has it.
  state_set "$state" "steps.$step.auto_returns" "$((used + 1))"
  info "  Back to the same session ($((used + 1)) of $AUTO_RETURNS automatic returns)."
  RUN_STEP_LAUNCHED=""
  run_step "$wt" "$slug" "$step" "$why"
  if [[ -z "$RUN_STEP_LAUNCHED" ]]; then
    state_set "$state" "steps.$step.auto_returns" "$used"
    return 1
  fi
  return 0
}

# Pushes what a regression's fixing session committed and the open pull
# request does not carry yet. See the step-4 close in after_step.
#
#   regression_push_fix <wt> <pr>  → 0 pushed, 1 nothing to push, 2 push failed
regression_push_fix() {
  local wt="$1" pr="$2" ahead branch
  [[ -n "$pr" && "$pr" != "null" ]] || return 1
  # Deferred entries sent to main whose commit the branch could not drop at
  # the time go first: they are no fix, and pushed they would come back
  # twice with the branch's merge.
  deferred_reset_pending "$wt" || true
  ahead="$(python3 "$LIB/review/pr_context.py" --unpushed "$wt" "$pr" 2>/dev/null || true)"
  [[ "$ahead" =~ ^[1-9][0-9]*$ ]] || return 1
  branch="$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  [[ -n "$branch" && "$branch" != "HEAD" && "$branch" != "main" ]] || return 2
  # What those commits are: main merged in on the way into the step
  # (sync_branch) is no fix of the regression's, and was said to be one.
  local own merges chores
  own="$(git -C "$wt" rev-list --no-merges --count HEAD --not --remotes 2>/dev/null || echo "$ahead")"
  merges=$(( ahead - own ))
  # sclaude's own bookkeeping commits (chore(sclaude): deferred entries and
  # the like) are no fix of the regression's either.
  chores="$(git -C "$wt" log --no-merges --format=%s HEAD --not --remotes 2>/dev/null | grep -c '^chore(sclaude):' || true)"
  echo ""
  if (( own > 0 && own == chores )); then
    info "  sclaude's own bookkeeping is $ahead commit(s) PR #$pr does not carry — pushing $branch."
  elif (( own == 0 )); then
    info "  main, merged in, is $ahead commit(s) PR #$pr does not carry — pushing $branch."
  elif (( merges > 0 )); then
    info "  The regression's fix and main merged in are $ahead commit(s) PR #$pr does not carry — pushing $branch."
  else
    info "  The regression's fix is $ahead commit(s) PR #$pr does not carry — pushing $branch."
  fi
  # The push's words are kept, not printed: the project's pre-push hook runs
  # here, and its whole run filled the screen for one line that mattered. A
  # failure shows its tail, which says what the hook found.
  local push_out
  if push_out="$(git -C "$wt" push -q origin "$branch" 2>&1)"; then
    info "  pushed; the automatic review reads it before step 4 closes"
    return 0
  fi
  warn "  could not push $branch, so PR #$pr still lacks the fix. Push it by hand:"
  warn "    git -C $wt push origin $branch"
  [[ -z "$push_out" ]] || warn "$(tail -n 12 <<< "$push_out" | sed 's/^/     /')"
  return 2
}

# The git a step's session runs commits with: its hooks go through
# sclaude/githooks, which add `Sclaude-Session: <id>` to every commit message
# and then run the project's own hooks. Exported into the subshell claude is
# launched from, so it reaches claude's commands and nothing else — the
# repository's config is not touched, and a commit made by hand is as before.
# GIT_CONFIG_* is appended to, not replaced, in case something set it already.
#
#   session_git_env <session>
session_git_env() {
  local n="${GIT_CONFIG_COUNT:-0}"
  [[ "$n" =~ ^[0-9]+$ ]] || n=0
  export SCLAUDE_SESSION="$1"
  export "GIT_CONFIG_KEY_$n=core.hooksPath"
  export "GIT_CONFIG_VALUE_$n=$INSTRUMENTS/sclaude/githooks"
  export GIT_CONFIG_COUNT=$((n + 1))
}

# What this process's code is: bin/sclaude and every module it sourced.
# The prompts are left out — they are read afresh for every session anyway.
code_fingerprint() {
  cat "$INSTRUMENTS/bin/sclaude" "$LIB"/*/*.sh 2>/dev/null | cksum
}

# Continue on the code on disk, if it is no longer the code this process runs.
#
#   code_reload <slug> <step> <session>
#
# bash holds the functions it sourced, so a sclaude started before a fix keeps
# the old behaviour to the end — and a step's session lives for hours. The fix
# for step 4's rounds landed while a review session ran, and on that
# session's /exit the old code would have closed the step with new findings
# still open. Here, between claude's exit and anything done about it, the
# process replaces itself with the current sclaude, which picks up where this
# one stands. It does not return when it reloads.
code_reload() {
  [[ -n "${SCLAUDE_CODE:-}" && -z "${SCLAUDE_NO_RELOAD:-}" ]] || return 0
  [[ "$(code_fingerprint)" != "$SCLAUDE_CODE" ]] || return 0
  # The terminal may have been left mid-redraw by claude.
  stty sane 2>/dev/null || true
  info ""
  info "  sclaude changed while the session ran — continuing on the new code."
  exec "$INSTRUMENTS/bin/sclaude" _session-ended "$@"
}

# What a session is told when the feature it opens on was returned to
# development, ahead of the notes the orchestrator collected.
#
#   return_brief <wt> <issue> <pr>
#
# The notes are a copy, taken when the return was noticed; the session is told
# where the originals are and from when, so it reads them itself — a reply
# added since, or a thread on a line, is part of what it has to answer. One
# text for every way back: QA, a late review finding, a second thought.
return_brief() {
  local wt="$1" issue="$2" pr="$3" since
  [[ "$issue" == "null" ]] && issue=""
  [[ "$pr" == "null" ]] && pr=""
  since="$(state_get "$wt/.sclaude/local/feature/state.json" reopened_since 2>/dev/null || true)"
  [[ "$since" == "null" ]] && since=""
  printf '**This feature was returned to development.** What has to be done is what was said about it%s' \
    "${since:+ since $since}"
  printf ' — on the issue%s and on the pull request%s, its conversation and the comments on its lines. ' \
    "${issue:+ (#$issue)}" "${pr:+ (#$pr)}"
  printf 'Read those yourself before anything else'
  [[ -n "$issue" || -n "$pr" ]] && printf ':'
  [[ -n "$issue" ]] && printf ' `gh issue view %s --json comments`' "$issue"
  [[ -n "$pr" ]] && printf '%s `gh pr view %s --comments` and `gh api --paginate repos/{owner}/{repo}/pulls/%s/comments`' \
    "${issue:+,}" "$pr" "$pr"
  printf '. Below is what the orchestrator collected when the feature was returned, the reason first when one was given.\n'
}

# The plan, printed in the orchestrator's terminal when it is new to the person
# reading it there.
#
#   plan_report <wt> <step>
#
# The last message is not the plan. Step 1 ends with a report about the plan,
# while the plan itself was in the approval dialogue, which went with claude's
# screen; a later step that reworks the plan (code.md allows it, once agreed)
# says so somewhere in the conversation, and not necessarily last. So:
#
#   * after step 1 the approved plan is printed whole, every time — a replan
#     included;
#   * after any other session only what changed is printed, when
#     .sclaude/local/feature/plan.md differs from the copy printed last: the
#     lines added and removed, one line around each, under the heading of the
#     plan they sit in — the person read the whole plan once, and a reprint of
#     it hides a one-line change in a screen of text they already know.
#
# .sclaude/local/feature/plan.printed is that copy. A feature planned before it existed has
# none: the plan is then taken as seen, since there is nothing to tell a change
# from.
plan_report() {
  local wt="$1" step="$2" plan="$1/.sclaude/local/feature/plan.md" printed="$1/.sclaude/local/feature/plan.printed"
  local headline told
  if [[ "$step" == "plan" ]]; then
    capture_plan "$wt" || return 0
    # Its size, not its text: the person approved it in the session a minute
    # ago, the session's last message just above sums it up, and the
    # criteria go to the issue. Printed whole, it was a screen of text they
    # already knew, and the session's report scrolled away under it.
    local criteria lines
    criteria="$(grep -cE '^[[:space:]]*- \[[ xX]\] (~~)?AC[0-9]+' "$plan" 2>/dev/null)" || criteria=0
    lines="$(wc -l < "$plan" 2>/dev/null | tr -d ' ')"
    headline="Approved plan: .sclaude/local/feature/plan.md · $criteria acceptance criteria · ${lines:-0} lines"
    told="Plan approved"
  else
    [[ -s "$plan" ]] || return 0
    if [[ ! -e "$printed" ]]; then
      cp "$plan" "$printed" 2>/dev/null || true
      return 0
    fi
    cmp -s "$plan" "$printed" && return 0
    # The change is printed for this terminal alone; the topic gets how much
    # of it changed, a path being nothing to a phone.
    local added removed
    read -r added removed < <(diff "$printed" "$plan" 2>/dev/null \
      | awk '/^>/ { a++ } /^</ { r++ } END { print a + 0, r + 0 }')
    headline="Plan changed (.sclaude/local/feature/plan.md) · +$added −$removed lines:"
    told="Plan changed · +$added −$removed lines"
  fi
  ask_feed say "$told"
  echo ""
  say_here "${BOLD}$headline${OFF}"
  if [[ "$step" != "plan" ]]; then
    echo ""
    plan_changes "$printed" "$plan"
    echo ""
    echo "  The whole plan: .sclaude/local/feature/plan.md"
  fi
  echo ""
  cp "$plan" "$printed" 2>/dev/null || true
}

# What changed between two versions of a plan, indented for the terminal: each
# stretch of change opens with the heading of the plan it sits under, then its
# lines with + for added, - for removed and one line of context on each side.
#
#   plan_changes <old> <new>
#
# The heading is read from the new plan here rather than taken from diff -F,
# which cuts the line to 40 bytes (a multi-byte character in half) and takes
# any line starting with # — a shell comment in a fenced block included. A
# heading is a Markdown one ("#", "##"… then a space) outside a fence. A
# stretch whose first line is a heading needs none above it, and one with no
# heading above it gets none.
plan_changes() {
  diff -U1 "$1" "$2" 2>/dev/null | awk '
    FILENAME != "-" {
      if (/^(```|~~~)/) fence = !fence
      else if (!fence && /^#+ /) heading[FNR] = $0
      next
    }
    FNR <= 2 && /^(---|\+\+\+) / { next }
    /^@@/ {
      split($3, at, ",")
      start = substr(at[1], 2) + 0
      above = ""
      for (n = start - 1; n > 0; n--) if (n in heading) { above = heading[n]; break }
      if (shown++) print ""
      first = 1
      next
    }
    {
      if (first && above != "" && !(/^ / && (start in heading))) print "  " above
      first = 0
      print "  " $0
    }' "$2" -
}
