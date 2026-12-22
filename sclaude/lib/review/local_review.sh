#!/usr/bin/env bash
#
# The review of a pull request when the project does not want it in Actions:
# `review` in .sclaude/config.json (project_review_mode).
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# The review workflow runs on a GitHub runner, and the runner is billed by the
# minute for the whole time it waits on the model, on top of the tokens. A
# private repository on the free plan has 2000 such minutes a month, and two
# weeks of reviews spent them. So a project can say where its review runs:
#
#   github  the workflow, as before; nothing here applies.
#   local   sclaude runs the same /code-review on this machine, headless, on
#           the head step 4 opens on and again on each head a review session
#           leaves, and posts its findings as threads on the pull request,
#           as the workflow does (local_review.py). Tokens only, no runner
#           minutes.
#   off     no review at all; step 4 answers only the checks and what people
#           wrote.
#
# Both of the last two put the `no-review` label on the pull request, the
# workflow's own switch: its jobs are then skipped by their condition, and a
# skipped job costs no minutes. The label is asked for at step 3 (pr.md) so the
# pull request is opened with it, and put on again here at step 4 for one
# opened before.

# How the headless review runs. The workflow's own choice: Opus at `medium`.
LOCAL_REVIEW_MODEL="${LOCAL_REVIEW_MODEL:-opus}"
LOCAL_REVIEW_LEVEL="${LOCAL_REVIEW_LEVEL:-medium}"
# The review is asked for every finding (--max-findings all), so one pass
# hands back the whole list. A pass that found exactly this many — the cap of
# the skill's own recipe for the model and level above, the same as the
# workflow's REVIEW_CAP ("≤10 findings" for Opus at `medium`; change one, look
# up the other) — may have run where the flag was not taken and stopped with
# more unsaid, so the same range is read again, told what was just posted,
# for the next batch — what the workflow does by leaving such a run's commit
# unmarked. More than the cap is a whole list, not read again; a whole list
# of exactly the cap costs one pass that finds nothing new.
# At most LOCAL_REVIEW_PASSES passes a head, so a review that keeps finding
# cannot hold the step for ever.
LOCAL_REVIEW_CAP="${LOCAL_REVIEW_CAP:-10}"
LOCAL_REVIEW_PASSES="${LOCAL_REVIEW_PASSES:-5}"

# The local review's own files, beside the feature's other scratch. The
# findings are not among them: they are threads on the pull request.
#
#   review-rounds.jsonl         the review's journal, wherever it ran
#                               (review_journal, JOURNAL in local_review.py):
#                               one line per run: when, how long, the range,
#                               how many posted and resolved — the rounds the
#                               report counts, and the head last reviewed
#   local-review-unposted.json  findings GitHub would not take yet, posted on
#                               the next call and counted open until then
#   local-review-answer.md      the last run's answer, as the model gave it
#   local-review-refused.md     every answer record refused, appended, a line heading each
#   local-review.log            every pass's stderr and record's, appended, a line
#                               heading each pass: a refusal's cause outlives the next pass
review_journal() {
  echo "$1/.sclaude/local/feature/review-rounds.jsonl"
}

local_review_file() {
  echo "$1/.sclaude/local/feature/local-review$2"
}

# Put the `no-review` label on the pull request when the project's review is
# not GitHub's, and take it off when it is GitHub's again. Silent and
# best-effort: a label that could not be put on costs one review's minutes,
# not the step.
#
# sclaude's own label is the feature's `review_label` in its state: `on` once
# it put the label on, or found it on under a review not GitHub's (step 3's
# `/pr no-review`, which the prompt asks for on the config's behalf), and
# `lifted` once it took it off. Only that label is taken off: one the person
# put on under GitHub's review is their decision (skills/pr).
#
#   review_label_sync <wt> <pr>
review_label_sync() {
  local wt="$1" pr="$2" mode
  [[ -n "$pr" && "$pr" != "null" ]] || return 0
  mode="$(project_review_mode "$wt")"
  if [[ "$mode" == "github" ]]; then
    [[ "$(state_get "$wt/.sclaude/local/feature/state.json" review_label 2>/dev/null || true)" == on ]] \
      && { review_label_lift "$wt" "$pr" >/dev/null || true; }
    return 0
  fi
  command -v gh >/dev/null 2>&1 || return 0
  ( cd "$wt" || exit 0
    state=".sclaude/local/feature/state.json"
    if gh pr view "$pr" --json labels --jq '.labels[].name' 2>/dev/null | grep -qx no-review; then
      # Found on: sclaude's only where the project's own setting is not
      # GitHub's. Read in blocks, a feature is reviewed here under GitHub's
      # setting, and a label already on is the person's (blocks.label_before).
      case "$(project_review_setting "$wt")" in
        local|off) state_set "$state" review_label on 2>/dev/null ;;
      esac
      exit 0
    fi
    gh label create no-review --color d4c5f9 \
      --description "Skip the automatic Claude code review on this pull request" >/dev/null 2>&1 || true
    if gh pr edit "$pr" --add-label no-review >/dev/null 2>&1; then
      state_set "$state" review_label on 2>/dev/null
      info "  PR #$pr labelled no-review: this project's review is \`$mode\`, not GitHub's."
    fi
  ) || true
  return 0
}

# Under GitHub's review, whether a skip of the review in Actions was
# sclaude's label left from a review that was not GitHub's (review_label_sync):
# 0 when it was — the label is taken off now, if it is still on, so that the
# next push is reviewed — 1 when the feature has no such label, which makes a
# skip the person's or the workflow's own.
#
#   review_label_lift <wt> <pr>
review_label_lift() {
  local wt="$1" pr="$2" state was
  state="$wt/.sclaude/local/feature/state.json"
  was="$(state_get "$state" review_label 2>/dev/null || true)"
  [[ "$was" == on || "$was" == lifted ]] || return 1
  command -v gh >/dev/null 2>&1 || return 0
  if [[ "$was" == lifted ]]; then
    # Taken off, and on again since: somebody put it back, and that is theirs.
    if (cd "$wt" && gh pr view "$pr" --json labels --jq '.labels[].name' 2>/dev/null) | grep -qx no-review; then
      state_set "$state" review_label null 2>/dev/null
      return 1
    fi
    return 0
  fi
  review_label_off "$wt" "$pr" \
    && info "  PR #$pr: the no-review label is off — this project's review is GitHub's again." >&2
  return 0
}

# Take `no-review` off the pull request; sclaude's own label (`review_label`
# on) is marked lifted. 1 when GitHub refused.
#
#   review_label_off <wt> <pr>
review_label_off() {
  local state="$1/.sclaude/local/feature/state.json"
  (cd "$1" && gh pr edit "$2" --remove-label no-review >/dev/null 2>&1) || return 1
  [[ "$(state_get "$state" review_label 2>/dev/null || true)" == on ]] \
    && state_set "$state" review_label lifted 2>/dev/null
  return 0
}

# Switch the repository's own GitHub Actions workflows off for `review: local`,
# and back on for `github` or `github-local` — the ones this switched off, and
# no others. A feature that moved to the review here (review_fallback_set)
# switches nothing: the move is the feature's, not the project's.
#
#   review_actions_sync <repo root> <mode>
#
# `local` is for when the Actions minutes ran out, and with none left every
# workflow still starts on each push and fails at once — a red run and an
# email each time, about nothing in the code. A disabled workflow does not
# start. This is the repository's setting (`gh workflow disable`), not a
# change to the workflow files, which stay as the project keeps them. Only
# the ones in .github/workflows: what GitHub runs for itself (Dependabot) is
# not the project's to switch. Which ones were switched off is kept in the
# main tree's scratch, so `github` turns back on exactly those, not a
# workflow somebody disabled for a reason of their own. `off` changes
# nothing: no review is not no CI.
review_actions_sync() {
  local root="$1" mode="$2" list id name
  command -v gh >/dev/null 2>&1 || return 0
  list="$root/.sclaude/local/actions-disabled"
  case "$mode" in
    local)
      mkdir -p "$(dirname "$list")" 2>/dev/null || return 0
      while IFS=$'\t' read -r id name; do
        [[ -n "$id" ]] || continue
        if (cd "$root" && gh workflow disable "$id" >/dev/null 2>&1); then
          printf '%s\t%s\n' "$id" "$name" >> "$list"
          info "  GitHub Actions: \"$name\" switched off — it fails without minutes and mails about it."
        else
          warn "  GitHub Actions: could not switch \"$name\" off (gh workflow disable $id)."
        fi
      done < <(cd "$root" && gh api "repos/{owner}/{repo}/actions/workflows" --paginate \
                 --jq '.workflows[] | select(.state == "active" and (.path | startswith(".github/workflows/"))) | "\(.id)\t\(.name)"' 2>/dev/null)
      ;;
    github|github-local)
      [[ -s "$list" ]] || return 0
      while IFS=$'\t' read -r id name; do
        [[ -n "$id" ]] || continue
        if (cd "$root" && gh workflow enable "$id" >/dev/null 2>&1); then
          info "  GitHub Actions: \"$name\" switched back on."
        else
          warn "  GitHub Actions: could not switch \"$name\" back on (gh workflow enable $id)."
        fi
      done < "$list"
      rm -f "$list"
      ;;
  esac
  return 0
}

# Review the tree's HEAD on this machine, unless that head has been reviewed
# already; print how many review threads are open.
#
#   local_review <wt> <pr>   → <count> on stdout; 1 when the review did not run
#
# The first run reads the whole pull request (origin/main...HEAD); later runs
# read only the commits since the last head reviewed, as the workflow's review
# reads a push, and check at the new head every thread still open — resolving
# the ones the code no longer has. The count is of every open thread, old and
# new, less the ones the person keeps to resolve by hand: a session that fixed
# half of them and was interrupted finds the other half open on GitHub.
# Everything it says goes to stderr: stdout is the count.
local_review() {
  # What it told the topic it started, for the end when it leaves early:
  # GitHub not answering, an answer it could not record. A pass the person
  # stopped with [n n] still ends as finished, with what is open; Ctrl-C is
  # told by the pass's own trap.
  local -a LOCAL_REVIEW_TOLD=()
  # Why, when a pass's answer was refused: said instead of "see the terminal".
  local LOCAL_REVIEW_WHY=""
  local rc=0
  # The gate calls this in a subshell: why it failed (-why) and the reset
  # of a usage limit it stopped on (-limit) reach it in files, which the
  # gate takes (review_close_gate). None left from an earlier run.
  rm -f "$(local_review_file "$1" -why)" "$(local_review_file "$1" -limit)" 2>/dev/null
  local_review_run "$@" || rc=$?
  trap - INT TERM HUP
  local_review_mark "$1" null
  [[ "$rc" -ne 0 && -n "$LOCAL_REVIEW_WHY" ]] \
    && printf '%s\n' "$LOCAL_REVIEW_WHY" > "$(local_review_file "$1" -why)" 2>/dev/null
  # On Claude's usage limit the topic hears the limit once, from the wait
  # that follows (review_limit_wait): the pass only ends here.
  local why="${LOCAL_REVIEW_WHY:-it did not complete, see the terminal}"
  [[ -f "$(local_review_file "$1" -limit)" ]] && why=""
  [[ "$rc" -eq 0 || ${#LOCAL_REVIEW_TOLD[@]} -eq 0 ]] \
    || ask_feed say "$(phase_line ended local-review "${LOCAL_REVIEW_TOLD[@]}")${why:+ · $why}"
  return "$rc"
}

# When the passes began, for the process map (position in process_position.py), which
# stands the feature on them meanwhile; null once they end, however they end.
# One left by a kill is believed for three hours at most.
#
#   local_review_mark <wt> <time|null>
local_review_mark() {
  state_set "$1/.sclaude/local/feature/state.json" review.local.running "$2" 2>/dev/null || true
}

# A pass's scope over some files alone, which <who> left unopened: what the
# branch's own commits from <base> to <head> changed in them. Each path quoted
# for the command the pass is given: a name with a space is one path.
#
#   local_review_files_scope <who> <base> <head> <file>...
local_review_files_scope() {
  local who="$1" base="$2" head="$3" quoted
  shift 3
  quoted="$(printf "'%s' " "${@//\'/\'\\\'\'}")"
  printf '%s' "only these files, which $who did not open: ${quoted% }. What the branch's own commits in that range changed in them, each commit read whole: \`git log --first-parent --no-merges -p $base..$head -- ${quoted% }\`"
}

# Each distinct warning claude printed into the log since <size>, said once
# a round (a round is a subshell of its own): a pass's stderr goes to the log,
# which nobody reads, and a sign-in about to end was said there unseen.
#
#   local_review_cli_warning <log> <size before the claude run>
LOCAL_REVIEW_CLI_SAID=$'\n'
local_review_cli_warning() {
  local line
  while IFS= read -r line; do
    [[ "$LOCAL_REVIEW_CLI_SAID" == *$'\n'"$line"$'\n'* ]] && continue
    LOCAL_REVIEW_CLI_SAID+="$line"$'\n'
    warn "  claude: $line"
  done < <(tail -c +"$(( ${2:-0} + 1 ))" "$1" 2>/dev/null | grep '^Warning:')
}

local_review_run() {
  local wt="$1" pr="$2" head last base scope count answer repo talked
  local journal; journal="$(review_journal "$wt")"
  local rlog; rlog="$(local_review_file "$wt" .log)"
  # A round says its warnings afresh, whatever a cut before it said.
  LOCAL_REVIEW_CLI_SAID=$'\n'
  head="$(git -C "$wt" rev-parse HEAD 2>/dev/null)" || return 1
  repo="$(REPO="$wt" gh_repo 2>/dev/null || true)"
  [[ -n "$repo" ]] || { warn "  No GitHub repository for $wt: the local review did not run." >&2; return 1; }
  # A thread is posted on a commit of the pull request: a head it does not
  # carry yet cannot take one.
  if ! local_review_pushed "$wt" "$pr"; then
    warn "  ${head:0:7} is not the head of PR #$pr: the local review posts on what the pull request carries. Push, then run $SELF again." >&2
    return 1
  fi
  # A pull request read in blocks (review_blocks.sh): the journal counts
  # the block's runs apart, and its first read reads its files whole.
  local -x SCLAUDE_REVIEW_BLOCK="" SCLAUDE_REVIEW_READ=""
  # What a GitHub run on this head left unopened (review_github_followup in
  # review_gate.sh): "<base> <run> <attempt>", and the files in
  # LOCAL_REVIEW_FILES. One pass over their changes, recorded as that run's
  # (SCLAUDE_REVIEW_FOLLOWS, record in local_review.py).
  local follow="${LOCAL_REVIEW_FOLLOW:-}"
  local -x SCLAUDE_REVIEW_FOLLOWS="$follow"
  local block="" first=""
  if [[ -z "$follow" ]] && declare -F blocks_active >/dev/null && blocks_active "$wt"; then
    block="$(blocks_id "$wt")"
    SCLAUDE_REVIEW_BLOCK="$block"
    python3 "$LIB/review/local_review.py" first "$journal" "$head" "$pr" 2>/dev/null && first=1
    # A first read under way (a capped pass followed up on its head) goes
    # on as it began; any other whole read comes to a block within the size.
    local begun=""
    [[ -n "$first" ]] && begun="$(python3 "$LIB/review/local_review.py" whole "$journal" "$pr" 2>/dev/null || true)"
    # Its files changed by more than a block is cut to since it was last
    # read whole (a rework, a large fix): read whole again, so that no line
    # of it is left to a diff too long to read well — even on a head a
    # round already read as a diff.
    # Once the person ended the search a pass only checks the fixes: the
    # block is not read whole, and they are told so.
    if [[ -z "$first" ]] && blocks_stale "$wt" "$head"; then
      if [[ -z "$(review_enough "$wt")" ]]; then
        first=1
        info "  Block $block changed by a block's size since it was read whole: it is read whole again." >&2
      else
        warn "  Block $block changed by a block's size since it was read whole; you ended the search, so it is not read whole again." >&2
      fi
    fi
    # About to be read whole and past the size: split by behaviour first,
    # the read going to its first part, a block of its own (a new id: its
    # first read).
    if [[ -n "$first" && -z "$begun" ]] && blocks_split "$wt" "$head"; then
      block="$(blocks_id "$wt")"
      SCLAUDE_REVIEW_BLOCK="$block"
    fi
    SCLAUDE_REVIEW_READ="${first:+first}"
  fi
  if [[ -z "$first" && -z "$follow" ]] && python3 "$LIB/review/local_review.py" cached "$journal" "$head" "$pr" 2>/dev/null; then
    python3 "$LIB/review/local_review.py" open "$wt" "$pr" "$repo" "$journal" 2>/dev/null || return 1
    return 0
  fi
  # From this pull request's last head reviewed — or, when this head was left
  # with more to read (a capped pass whose follow-up never ran), over the same
  # range again.
  last="$(python3 "$LIB/review/local_review.py" since "$journal" "$head" "$pr" 2>/dev/null || true)"
  local merges="" since_last=""
  if [[ -n "$follow" ]]; then
    base="${follow%% *}"
    local -a files=()
    mapfile -t files <<<"${LOCAL_REVIEW_FILES:-}"
    scope="$(local_review_files_scope "the automatic review on GitHub over the commits since the last review" \
               "$base" "$head" "${files[@]}")"
  elif [[ -n "$first" ]]; then
    # A block's first read: its own files whole, its criteria, its place
    # among the other blocks — or, the last, the seams.
    base="$(blocks_base "$wt")"
    scope="$(blocks_scope "$wt" "$head" 2>>"$rlog")"
    [[ -n "$base" && -n "$scope" ]] || { warn "  The cut of PR #$pr into blocks could not be read: the local review did not run." >&2; return 1; }
  elif [[ -n "$last" && "$last" != "$head" ]] && git -C "$wt" merge-base --is-ancestor "$last" "$head" 2>/dev/null; then
    base="$last"
    since_last=1
    merges="$(git -C "$wt" rev-list --merges "$last..$head" 2>/dev/null | tr '\n' ' ')"
    if [[ -z "${merges// /}" ]]; then
      scope="the commits since the last review: \`git diff $base..$head\`"
    else
      # A merge since then (main into the branch, a sync) brought code that
      # is not this pull request's: the commits made here are read, each in
      # full, and the merges for how they resolved conflicts — never the
      # range's diff, which carries everything the merges brought.
      scope="the commits since the last review that were made on this branch, each read whole: \`git log --first-parent --no-merges -p $base..$head\`; and, for each merge in that range (${merges% }), only how it resolved its conflicts: \`git show --remerge-diff <merge>\` (empty when it had none). Not \`git diff $base..$head\`: the merges brought code from other branches, reviewed there"
    fi
    # A round's fixes read across the whole pull request, with the blocks
    # already read whose files they changed.
    [[ -n "$block" ]] && scope+="$(blocks_touched "$wt" "$base" "$head")"
  else
    # From where the branch left main.
    if declare -F blocks_base >/dev/null; then base="$(blocks_base "$wt")"
    else base="$(git -C "$wt" merge-base origin/main "$head" 2>/dev/null)"; fi
    [[ -n "$base" ]] || return 1
    scope="the whole pull request: \`git diff $base..$head\`"
  fi
  # Once the person said the search is over (review_enough), a head is only
  # checked: which open findings its commits fixed, nothing new looked for.
  local verify=""
  [[ -n "$(review_enough "$wt")" ]] && verify=1

  command -v claude >/dev/null 2>&1 || { warn "  No claude on this machine: the local review did not run." >&2; return 1; }
  # The headings are printed past info: a line of info that is not indented
  # goes to the feature's topic, which hears of the pass by its own phase
  # line (ask_feed below).
  # A heading alone: the keys are on the pass's status line below it, ticked
  # as they are pressed. Their full story was nine lines every pass, read
  # once and then scrolled past the report the person came for; a line of
  # them above the status line said the same twice.
  echo "" >&2
  if [[ -n "$verify" ]]; then
    printf '%s\n' "${BOLD}── Checking the fixes · PR #${pr:-?} · $LOCAL_REVIEW_MODEL · ${base:0:7}..${head:0:7} ──${OFF}" >&2
    info "  You ended the search for new findings: this only resolves what the commits fixed." >&2
  else
    printf '%s\n' "${BOLD}── Review pass · PR #${pr:-?}${block:+ · $(blocks_label "$wt")} · $LOCAL_REVIEW_MODEL, $LOCAL_REVIEW_LEVEL · ${base:0:7}..${head:0:7} ──${OFF}" >&2
  fi

  local earlier began new more cap pass=1 round retried="" caught_up="" read_by=""
  # A follow-up is itself the reading of what was left: none after it.
  [[ -n "$follow" ]] && caught_up=1
  round="$(python3 "$LIB/review/local_review.py" round "$journal" "$head" "$pr" 2>/dev/null || echo 1)"
  answer="$(local_review_file "$wt" -answer.md)"
  # The lines above are indented, and the topic leaves those out: it hears
  # of the review by these two, here and at the end.
  # The block read, for the topic: which one the pass is on.
  local told_block=""
  [[ -n "$block" ]] && told_block="$(blocks_label "$wt")"
  # An array: a "?" for a missing PR, split from a string, globbed. The
  # start and every end take it, so that their tags pair up.
  LOCAL_REVIEW_TOLD=("${pr:-?}" "$round" "$verify" "$told_block")
  ask_feed say "$(phase_line started local-review "${LOCAL_REVIEW_TOLD[@]}")"
  history_add "$wt/.sclaude/local/feature/state.json" review.local start
  local_review_mark "$wt" "$(date -Iseconds)"
  # Ctrl-C between passes too — while a pass's answer is recorded, or the
  # report printed — ends what the topic heard start: exit leaves the subshell
  # local_review runs in before its wrapper could say it.
  local between='local_review_mark "$wt" null; ask_feed say "$(phase_line ended local-review "${LOCAL_REVIEW_TOLD[@]}") · stopped"; exit 130'
  trap "$between" INT TERM HUP
  while :; do
    # The comments of this pass alone: a count read by `open` has none.
    talked=0
    if ! earlier="$(python3 "$LIB/review/local_review.py" prompt "$wt" "$pr" "$repo" "$journal" 2>>"$rlog")"; then
      warn "  GitHub did not say which findings are open: the local review did not run pass $pass." >&2
      # The refused pass's second try could not start: it stays refused, the
      # review not done — never "finished" on the earlier passes alone.
      if [[ "$retried" == "$pass" ]]; then
        LOCAL_REVIEW_WHY="⚠️ pass $pass refused: $why; its second try could not start; the head is not taken as reviewed"
        return 1
      fi
      [[ "$pass" -gt 1 ]] || return 1
      count="$(python3 "$LIB/review/local_review.py" open "$wt" "$pr" "$repo" "$journal" 2>/dev/null)" || return 1
      break
    fi
    # Nothing open to check: no model to ask, the head is recorded as read.
    # The open findings are the block local_review.py prompt heads "still
    # open"; the rest of what it says (declined, fixed) is no work here.
    if [[ -n "$verify" && "$earlier" != *"still open"* ]]; then
      printf 'FINDINGS: 0\n' > "$answer"
      read -r count new more talked < <(python3 "$LIB/review/local_review.py" record "$wt" "$pr" "$repo" "$answer" \
                                   "$base" "$head" 0 "$journal" 0 verify 2>>"$rlog") \
        || count="$(python3 "$LIB/review/local_review.py" open "$wt" "$pr" "$repo" "$journal" 2>/dev/null)" || return 1
      break
    fi
    local text
    if [[ -n "$verify" ]]; then text="$(local_review_verify_prompt "$pr" "$head" "$scope" "$earlier")"
    else text="$(local_review_prompt "$pr" "$head" "$scope" "$earlier")"
    fi
    began=$SECONDS
    # Named by sclaude, as every other session is, so that the issue's summary
    # can list the pass (the journal keeps it, record in local_review.py).
    local pass_session; pass_session="$(python3 -c 'import uuid; print(uuid.uuid4())')"
    # In the background, so that the wait can take the keys above: a review
    # that goes round after round is where the person decides it is enough.
    # A background job of a script ignores Ctrl-C, so the trap passes it on.
    # Into a file of its own until it ends: a pass stopped half-way leaves
    # the last whole answer where it was.
    printf '\n--- pass %s · %s · %s..%s · %s\n' "$pass" "$(date -Iseconds)" "${base:0:7}" "${head:0:7}" "$pass_session" \
      >> "$rlog"
    # The answer is text, not --json-schema structured output: with a schema
    # the forked code-review skill takes the StructuredOutput tool itself and
    # hands the session back nothing but "Skill execution completed" — the
    # findings stay in the fork (seen live, 2026-11-18: 3 of 4 and 5 of 5 lost).
    # The prompt on stdin rather than as an argument: it carries the plan's
    # criteria and the block's files, grows with the feature, and Linux will
    # not start a program with one argument over 128 KiB. A here-string, not
    # a pipe: exec'ed alone, claude is the process $! names, which a stop
    # kills; at the end of a pipe it outlived the subshell and went on.
    local log_at; log_at="$(stat -c %s "$rlog" 2>/dev/null || echo 0)"
    local -a launch=(-p --session-id "$pass_session" \
             --model "$LOCAL_REVIEW_MODEL" \
             --allowedTools "Read" "Grep" "Glob" "Skill" "Agent" \
               "Bash(git diff:*)" "Bash(git log:*)" "Bash(git show:*)" "Bash(git blame:*)" \
             --disallowedTools "Edit" "Write" "NotebookEdit" "Bash(gh:*)" \
               "Bash(git push:*)" "Bash(git commit:*)")
    # On the feature's audit trail as every session that does its work: the
    # launch's hash takes the prompt on stdin as its last argument.
    SCLAUDE_STEP_KIND=local-review audit_session "$wt" start "$pass_session" "${launch[@]}" "$text"
    ( cd "$wt" && exec claude "${launch[@]}" >"$answer.part" 2>>"$rlog" <<<"$text" ) &
    local pid=$!
    # The end told here too, the pass stopped first.
    trap 'kill -TERM "$pid" 2>/dev/null; local_review_mark "$wt" null; stty echo < /dev/tty 2>/dev/null; printf '"'"'\033[?25h'"'"' >&2; ask_feed say "$(phase_line ended local-review "${LOCAL_REVIEW_TOLD[@]}") · stopped"; exit 130' INT TERM HUP
    local stopped=0 LOCAL_REVIEW_EXIT=
    local_review_wait "$wt" "$pid" "$pass" "$began" "$verify" "$round" || stopped=1
    trap "$between" INT TERM HUP
    audit_session "$wt" end "$pass_session" "$( ((stopped)) && echo stopped || echo "${LOCAL_REVIEW_EXIT:-?}")"
    local_review_cli_warning "$rlog" "$log_at"
    if [[ "$stopped" -eq 1 ]]; then
      rm -f "$answer.part"
      # Not a review of the head, but a conversation that cost: journaled
      # for the report to price (spent in local_review.py).
      python3 "$LIB/review/local_review.py" spent "$journal" "$base" "$head" "$((SECONDS - began))" \
        "$pass_session" "$pr" 2>/dev/null || true
      warn "  Stopped pass $pass as you said, and the search for new findings with it; what earlier passes and rounds posted stays open on PR #$pr" >&2
      warn "  and goes to the review session." >&2
      count="$(python3 "$LIB/review/local_review.py" open "$wt" "$pr" "$repo" "$journal" 2>/dev/null)" || return 1
      break
    fi
    mv -f "$answer.part" "$answer"
    # Every pass over this range that answered: what any of them opened is read.
    read_by+="${read_by:+,}$pass_session"
    # The last pass allowed records no "more": the head is done with what it
    # has, rather than read again on every later call.
    cap="$LOCAL_REVIEW_CAP"; [[ "$pass" -ge "$LOCAL_REVIEW_PASSES" || -n "$verify" ]] && cap=0
    # On a line of its own, after whatever claude left unended.
    printf '\n' >> "$rlog"
    local lines_before; lines_before="$(wc -l < "$rlog" 2>/dev/null || echo 0)"
    if ! read -r count new more talked < <(SCLAUDE_REVIEW_SESSION="$pass_session" \
                                    python3 "$LIB/review/local_review.py" record "$wt" "$pr" "$repo" "$answer" \
                                      "$base" "$head" "$((SECONDS - began))" "$journal" "$cap" ${verify:+verify} \
                                      2>>"$rlog") || [[ -z "${count:-}" ]]; then
      # Claude's usage limit (LIMIT in local_review.py): not a refusal. Run
      # again now it would meet the same limit, so it is not; journaled as a
      # conversation that cost, without a reason the report counts refused;
      # the reset goes to the gate (review_limit_wait) through a file, this
      # running in its subshell.
      local limit; limit="$(tail -n "+$((lines_before + 1))" "$rlog" 2>/dev/null | sed -n 's/^limit: //p' | tail -n 1)"
      if [[ -n "$limit" ]]; then
        python3 "$LIB/review/local_review.py" spent "$journal" "$base" "$head" "$((SECONDS - began))" \
          "$pass_session" "$pr" 2>/dev/null || true
        [[ "$limit" =~ ^[0-9]+$ ]] || limit=0
        printf '%s\n' "$limit" > "$(local_review_file "$wt" -limit)" 2>/dev/null || true
        local resets="its reset time not given"
        [[ "$limit" -gt 0 ]] && resets="resets $(date -d "@$limit" +%H:%M)"
        warn "  Claude's usage limit — $resets: pass $pass of the local review did not run; the head is not taken as reviewed." >&2
        LOCAL_REVIEW_WHY="⚠️ Claude's usage limit — $resets; the head is not taken as reviewed"
        return 1
      fi
      # Why (REFUSED in local_review.py), from what record just wrote: into
      # the journal, here and the topic. A failure that gave none (a crash)
      # points at the log, which keeps it.
      local why; why="$(tail -n "+$((lines_before + 1))" "$rlog" 2>/dev/null | sed -n 's/^refused: //p' | tail -n 1)"
      [[ -n "$why" ]] || why="no reason given (see local-review.log)"
      python3 "$LIB/review/local_review.py" spent "$journal" "$base" "$head" "$((SECONDS - began))" \
        "$pass_session" "$pr" "$why" 2>/dev/null || true
      # Kept, every refused answer, for the person to read: the try after
      # it writes the answer file again.
      { printf '\n--- pass %s refused · %s · %s\n' "$pass" "$(date -Iseconds)" "$why"; cat "$answer"; } \
        >> "$(local_review_file "$wt" -refused.md)" 2>/dev/null || true
      # One rule for every refusal (the user's word, 2026-11-18): the pass
      # runs once more at once, on the same head — a refused answer is most
      # often an interim one; refused again, the review is not done.
      if [[ "$retried" != "$pass" ]]; then
        retried="$pass"
        warn "  Pass $pass of the local review was refused: $why — running it once more." >&2
        continue
      fi
      # Refused twice: the review is not done, the first pass or a later one
      # — a later pass is where the rest of a capped range was. A run on this
      # head reads that range again (the earlier pass's row keeps its
      # "more"); the gate asks the person, or under [g] tries again. The
      # topic hears why (LOCAL_REVIEW_WHY, said by local_review).
      warn "  Pass $pass of the local review was refused twice: $why." >&2
      warn "  Its answers: $(local_review_file "$wt" -refused.md); the head is not taken as reviewed." >&2
      LOCAL_REVIEW_WHY="⚠️ pass $pass refused twice: $why; the head is not taken as reviewed"
      return 1
    fi
    # By what the pass found, not what GitHub took: a capped pass with a
    # finding refused is still capped.
    if [[ "${more:-0}" == 1 && -n "$(review_enough "$wt")" ]]; then
      info "  That pass found the cap, but you ended the search: no pass $((pass + 1))." >&2
      break
    fi
    if [[ "${more:-0}" != 1 ]]; then
      # A pass over the commits since the last review picks what it opens:
      # a file a fix changed that it never opened is read by nobody after it
      # — the blocks after this one read their own files. Once per head, a
      # short pass reads those files' changes alone, as one round with this
      # one; the run is marked owing it (owed) until it has.
      local -a unread=()
      if [[ -n "$since_last" && -z "$verify" && -z "$caught_up" && "$pass" -lt "$LOCAL_REVIEW_PASSES" ]]; then
        mapfile -t unread < <(python3 "$LIB/review/local_review.py" unread "$wt" "$base" "$head" "$read_by" \
                                2>>"$rlog")
      fi
      if (( ${#unread[@]} )) && python3 "$LIB/review/local_review.py" owed "$journal" 2>/dev/null; then
        caught_up=1
        pass=$((pass + 1))
        scope="$(local_review_files_scope "the pass before this one over the same commits" \
                   "$base" "$head" "${unread[@]}")"
        info "  That pass did not open ${#unread[@]} file(s) the commits changed: reading their changes alone, pass $pass." >&2
        continue
      fi
      [[ "$pass" -ge "$LOCAL_REVIEW_PASSES" && "$new" -eq "$LOCAL_REVIEW_CAP" ]] \
        && warn "  Pass $pass still found the cap; stopping at $LOCAL_REVIEW_PASSES passes — more may be left unsaid." >&2
      break
    fi
    pass=$((pass + 1))
    # Where the review stands with that pass posted, before the next one
    # reads on: to stderr, stdout being the count, and not to the topic,
    # which hears of the review once it ends.
    declare -F review_report >/dev/null \
      && REVIEW_REPORT_QUIET=1 review_report "$wt" "${ASK_SLUG:-}" >&2
    info "  That pass found the cap ($LOCAL_REVIEW_CAP): reading ${base:0:7}..${head:0:7} again for the rest, pass $pass." >&2
  done
  # What it leaves open is the report's to say, printed after it
  # (review_close_gate), nothing open included.
  # The findings posted to the conversation said apart from the threads:
  # "11 open" here, then "10 open" in the fix session's own line, read as one
  # finding lost between them.
  local open_said="$count open"
  if [[ "$talked" =~ ^[1-9][0-9]*$ && "$count" -ge "$talked" ]]; then
    open_said="$((count - talked)) open + $talked comment"
    [[ "$talked" -gt 1 ]] && open_said+="s"
  fi
  ask_feed say "$(phase_line finished local-review "${LOCAL_REVIEW_TOLD[@]}") · $open_said"
  history_add "$wt/.sclaude/local/feature/state.json" review.local end open="$count"
  echo "$count"
}

# Wait for a pass of the local review, taking the person's keys meanwhile.
#
#   local_review_wait <wt> <pid> <pass> <began> [verify] [round]
#
# The keys end the search for new findings (review_enough): `s` lets this
# pass finish and be posted, and it is the last to look; pressed again it
# takes that back. `g` goes round [g]'s three states, auto → on → off
# (review_go_on_toggle). Both are drawn as boxes on the status line, ticked
# until they apply, so a word given
# minutes ago is still seen. `n` stops the pass now — what it had found is not posted,
# since a finding exists only in the answer the pass ends with — and so wants
# pressing twice. Either way what is open goes to the review session. Nothing
# here asks Telegram: a question every round would be noise on the phone —
# the topic's message that the pass started carries the same two as buttons
# instead (review_said_take), and a press is taken here as a key is. Without
# a terminal it is a wait for those. Everything goes to stderr: local_review answers on stdout.
# A check of the fixes (verify) takes only `g`: the search is over already.
# Returns 1 when the person stopped the pass.
local_review_wait() {
  local wt="$1" pid="$2" pass="$3" began="$4" verify="${5:-}" round="${6:-1}" armed=0 armed_at=0 said go="" hint t tty="" which said_file
  # The round as the report names it (round_name); a pass is another read of this head,
  # after one that found the cap, so the first pass goes unsaid.
  which="round $round"; [[ "$pass" -gt 1 ]] && which+=", pass $pass"
  # The word from the state alone: a press in the topic that came as the
  # pass started is the loop's below to take, with the wait's meaning — a
  # stop now that stops it. Taken here, it was turned into "last pass" and
  # the pass ran on to its end.
  said="$(review_enough "$wt" keep)"
  go="$(review_go_box "$wt")"
  said_file="$(review_said_file)" || said_file=""
  # No echo while it waits: a key pressed between two reads would otherwise
  # land on the status line. No cursor either: blinking after the last key in
  # the hint, it read as that option being picked, or as a field to type in.
  if keys_usable; then
    tty=1
    stty -echo < /dev/tty 2>/dev/null
    printf '\033[?25l' >&2
  fi
  while kill -0 "$pid" 2>/dev/null; do
    # `n` once only arms the stop, for five seconds or until another key.
    [[ "$armed" -eq 1 && $((SECONDS - armed_at)) -ge 5 ]] && armed=0
    if [[ -n "$tty" ]]; then
      t=$((SECONDS - began))
      if [[ -n "$verify" ]]; then
        hint="checking the fixes only · $go ${BOLD}[g]${OFF} go on by itself"
      elif [[ "$armed" -eq 1 ]]; then
        hint="press ${BOLD}[n]${OFF} again: drop this pass and end the search for new findings · any other key: carry on"
      else
        hint="$(review_box "$said") ${BOLD}[s]${OFF} last pass for new findings · $go ${BOLD}[g]${OFF} go on by itself · ${BOLD}[n n]${OFF} stop, end the search"
      fi
      # Not "Human in the loop", as the waits that need the person say: this
      # one goes on by itself, and the keys are there only to step in.
      printf '\r\033[2K\033[?7l  %sRunning by itself%s — local review, %s (%dm%02ds) · %s\033[?7h' \
        "$DIM" "$OFF" "$which" $((t / 60)) $((t % 60)) "$hint" >&2
    fi
    poll_pause 1
    # A press in the topic: as the keys, with no second press to wait for —
    # the phone asked for it already. A key pressed here in the same second
    # is still taken after it — the first n of a stop, say. Not an `s`: it
    # turns the last pass over, and would undo the word the phone just gave.
    if [[ -z "$verify" && -n "$said_file" && -f "$said_file" ]]; then
      case "$(review_said_take "$wt" wait)" in
        now)  POLL_KEY=n; armed=1 ;;
        pass) said=pass; [[ "$POLL_KEY" == [sS] ]] && POLL_KEY="" ;;
        back) said=""; [[ "$POLL_KEY" == [sS] ]] && POLL_KEY="" ;;
      esac
    fi
    [[ -n "$POLL_KEY" ]] || continue
    [[ -n "$verify" && "$POLL_KEY" != [gG] ]] && continue
    case "$POLL_KEY" in
      # Lower case only: the letter and case of the session keys in
      # sclaude's tab (session_keys in pane.sh), where n is forward, now.
      n)
        if [[ "$armed" -eq 1 ]]; then
          review_enough_set "$wt" now
          kill -TERM "$pid" 2>/dev/null
          wait "$pid" 2>/dev/null
          [[ -n "$tty" ]] && { printf '\r\033[2K\033[?25h' >&2; stty echo < /dev/tty 2>/dev/null; }
          return 1
        fi
        armed=1; armed_at=$SECONDS; continue ;;
      s|S)
        if [[ "$said" == pass ]]; then said=""; else said=pass; fi
        review_enough_set "$wt" "$said" ;;
      g|G)
        review_go_on_toggle "$wt"; go="$(review_go_box "$wt")" ;;
    esac
    armed=0
  done
  # claude's own exit status, for the pass's end on the audit trail.
  wait "$pid" 2>/dev/null; LOCAL_REVIEW_EXIT=$?
  [[ -n "$tty" ]] && { printf '\r\033[2K\033[?25h' >&2; stty echo < /dev/tty 2>/dev/null; }
  return 0
}

# The person's word that the review has found enough: the search for new
# findings is over. What is open still goes to a review session — those
# findings are paid for — but no review starts by itself after it: the gate
# asks the person whether to check the session's fixes, and that check only
# judges the open findings (local_review_verify_prompt), so the rounds end
# instead of finding something new each time. Kept in the feature's state
# until step 4 closes (after_step) or is rewound or closed by a merge, so a
# Ctrl-C or a session in between does not forget it.
#
#   pass  said with `s`: the pass running when it was said was the last;
#   now   said with `n n`: that pass was stopped. Otherwise the same.
#
review_enough() {
  local said
  # `keep` leaves a press in the topic unread, for a wait that takes it.
  [[ "${2:-}" == keep ]] || review_said_take "$1" >/dev/null
  said="$(state_get "$1/.sclaude/local/feature/state.json" steps.review.enough 2>/dev/null || true)"
  [[ "$said" == pass || "$said" == now ]] && echo "$said"
  return 0
}

review_enough_set() {
  state_set "$1/.sclaude/local/feature/state.json" steps.review.enough "${2:-null}" 2>/dev/null || true
}

# The person's word that the review goes on by itself, `g` while a pass runs:
# none of the questions after the review is asked. A pass that did not run
# is run again (REVIEW_GO_ON_RETRIES times in a row, then asked: one that
# keeps failing fails for a reason a person has to see), the fixes are
# checked once the search is over, and what is open goes back to a review
# session — REVIEW_GO_ON_ROUNDS times a step 4, then it is off for that step 4
# (review_go_on_capped) and the person asked: rounds that never converge would otherwise go on paying
# all night.
#
# Three states in steps.review.go_on: true, ticked by the person; false,
# taken off by them; null, the project's sleep_mode decides (project_sleep_mode):
# `on` ticks it for every feature, `off` leaves it off, and `auto`, the
# default, ticks it while an /isleep night over every session is on
# (skills/isleep/night.py active) — not an `/isleep here` one. The person's word, either way, outlasts step 4 closing and the
# cycle being sent back — to them it is all one review, the sessions only
# rotate to save context; the rounds' count starts again each step 4.
REVIEW_GO_ON_RETRIES="${REVIEW_GO_ON_RETRIES:-10}"
# The pause before the n-th retry, n times this many seconds.
REVIEW_GO_ON_PAUSE="${REVIEW_GO_ON_PAUSE:-60}"
REVIEW_GO_ON_ROUNDS="${REVIEW_GO_ON_ROUNDS:-30}"

review_go_on() {
  # Auto mode: the person is away for the whole queue (auto_gates in
  # auto_run.sh), whatever the box says.
  declare -F auto_gates >/dev/null && auto_gates && return 0
  review_go_on_capped "$1" && return 1
  case "$(state_get "$1/.sclaude/local/feature/state.json" steps.review.go_on 2>/dev/null || true)" in
    true) return 0 ;;
    false) return 1 ;;
  esac
  [[ -n "$(review_go_on_by "$1")" ]]
}

# What ticks [g] when the person said nothing: `sleep_mode` (set to on),
# `night` (auto, a night on), or nothing. Either reader missing reads as off.
#
#   review_go_on_by <wt>
review_go_on_by() {
  local mode=auto night="${INSTRUMENTS:-}/skills/isleep/night.py"
  declare -F project_sleep_mode >/dev/null && mode="$(project_sleep_mode "$1" 2>/dev/null || echo auto)"
  case "$mode" in
    on)  echo sleep_mode ;;
    off) ;;
    *)   [[ -f "$night" ]] && python3 "$night" active >/dev/null 2>&1 && echo night ;;
  esac
  return 0
}

# The 30-round ceiling's mark: [g] off for this step 4 only, whatever the
# box says, and the person asked. Cleared with the rounds' count, when step 4
# closes or the cycle is sent back — the next step 4 follows the box again —
# and by any press of `g`, which is the person's word from then on.
review_go_on_capped() {
  [[ "$(state_get "$1/.sclaude/local/feature/state.json" steps.review.go_on_ceiling 2>/dev/null || true)" == true ]]
}

# `g`: the box's three states in turn, auto → on → off → auto. By the state
# kept, not by what the night makes of auto: a press means the same however
# the box was drawn a moment before.
#
#   review_go_on_toggle <wt>
review_go_on_toggle() {
  # Pressed at the ceiling, the box was drawn off: the press ticks it.
  review_go_on_capped "$1" && { review_go_on_set "$1" true; return 0; }
  case "$(state_get "$1/.sclaude/local/feature/state.json" steps.review.go_on 2>/dev/null || true)" in
    true)  review_go_on_set "$1" false ;;
    false) review_go_on_set "$1" "" ;;
    *)     review_go_on_set "$1" true ;;
  esac
}

# The box as drawn: ☑ on, ☐ off, and for auto what the setting makes of it,
# with why when it ticks it.
#
#   review_go_box <wt>   → ☑ | ☐ | auto ☐ | auto ☑ (night) | auto ☑ (sleep_mode)
review_go_box() {
  local by
  review_go_on_capped "$1" && { printf '☐ (%s rounds)' "$REVIEW_GO_ON_ROUNDS"; return 0; }
  case "$(state_get "$1/.sclaude/local/feature/state.json" steps.review.go_on 2>/dev/null || true)" in
    true)  printf '☑'; return 0 ;;
    false) printf '☐'; return 0 ;;
  esac
  by="$(review_go_on_by "$1")"
  if [[ -n "$by" ]]; then printf 'auto ☑ (%s)' "$by"; else printf 'auto ☐'; fi
}

# true, false, or "" for null (the setting decides). The count of its rounds
# starts again either way.
review_go_on_set() {
  state_set "$1/.sclaude/local/feature/state.json" steps.review.go_on "${2:-null}" 2>/dev/null || true
  state_set "$1/.sclaude/local/feature/state.json" steps.review.go_on_rounds null 2>/dev/null || true
  state_set "$1/.sclaude/local/feature/state.json" steps.review.go_on_ceiling null 2>/dev/null || true
}

# One more round [g] sends back to a review session, counted; at the ceiling
# [g] is off for this step 4 instead (steps.review.go_on_ceiling, the box left
# as it was), and the caller asks.
#
#   review_go_on_round <wt>   → 0: go back; 1: the ceiling, ask
review_go_on_round() {
  local state="$1/.sclaude/local/feature/state.json" used
  used="$(state_get "$state" steps.review.go_on_rounds 2>/dev/null || true)"
  [[ "$used" =~ ^[0-9]+$ ]] || used=0
  if [[ "$used" -ge "$REVIEW_GO_ON_ROUNDS" ]]; then
    warn "  [g] go on by itself sent the review back $used times, its ceiling: it is off for this step 4, and you decide."
    # Off for this step 4 only (review_go_on_capped): written as the box's
    # off, it would outlast the step as the person's word, and no later night
    # would drive this feature again.
    state_set "$state" steps.review.go_on_ceiling true 2>/dev/null || true
    return 1
  fi
  state_set "$state" steps.review.go_on_rounds "$((used + 1))" 2>/dev/null || true
  info "  [g] go on by itself is ticked: back to a review session ($((used + 1)) of $REVIEW_GO_ON_ROUNDS rounds)."
  return 0
}

# The boxes while a review session works in its own tab (pane_keys_for,
# called by the tab wait in claude_launch_once once a second): [s] and [g] as during a
# pass, drawn on a status line of their own. [s] said now ends the search, as
# ⏭ on the session's start in the topic does: after the session sclaude asks
# whether to check its fixes, or checks them with [g] ticked. The state is read when a key is pressed
# and every ten seconds, not every second: a python per poll for a hint, and
# a press from the phone shows within ten seconds.
#
# A review run the session waited on in its tab (`sclaude checks`, which
# writes review-checked as it returns) prints the report here, between the
# status lines: a session that takes the next rounds up itself otherwise
# left this terminal without a table until it ended, three rounds later.
#
#   review_pane_keys <wt> <slug> <key>
REVIEW_PANE_TICK=0
REVIEW_PANE_CHECKED=""
review_pane_keys() {
  local wt="$1" slug="$2" key="${3:-}"
  local checked; checked="$(review_checked_file "$wt")"
  if [[ -s "$checked" && "$(cat "$checked" 2>/dev/null)" != "$REVIEW_PANE_CHECKED" ]]; then
    local first="$REVIEW_PANE_CHECKED"
    REVIEW_PANE_CHECKED="$(cat "$checked" 2>/dev/null)"
    # Not on the first look: a mark left before this launch was reported.
    if [[ -n "$first" || "${REVIEW_PANE_TICK:-0}" -gt 0 ]]; then
      printf '\r\033[2K\033[?25h' >&2
      REVIEW_REPORT_ROUNDS_ONLY=1 review_report_unshown "$wt" "$slug" >&2
      REVIEW_PANE_TICK=0
    fi
  fi
  case "$key" in
    s|S) if [[ -n "$(review_enough "$wt")" ]]; then review_enough_set "$wt" ""; else review_enough_set "$wt" pass; fi
         REVIEW_PANE_TICK=0 ;;
    g|G) review_go_on_toggle "$wt"
         REVIEW_PANE_TICK=0 ;;
  esac
  if (( REVIEW_PANE_TICK % 10 == 0 )); then
    REVIEW_PANE_SAID="$(review_enough "$wt")"
    REVIEW_PANE_GO="$(review_go_box "$wt")"
    # No cursor: blinking after the last box, it read as a field to type in.
    (( REVIEW_PANE_TICK == 0 )) && printf '\033[?25l' >&2
  fi
  REVIEW_PANE_TICK=$((REVIEW_PANE_TICK + 1))
  # The session's own keys after the review's: [k]'s box and a key pressed
  # once (session_keys_tail in pane.sh).
  local tail=""
  declare -F session_keys_tail >/dev/null && [[ -n "${SESSION_KEYS_ID:-}" ]] && tail="$(session_keys_tail)"
  printf '\r\033[2K\033[?7l  %sIn its tab%s · %s %s[s]%s last round · %s %s[g]%s go on by itself%s\033[?7h' \
    "$DIM" "$OFF" "$(review_box "$REVIEW_PANE_SAID")" "$BOLD" "$OFF" "$REVIEW_PANE_GO" "$BOLD" "$OFF" "$tail" >&2
}

# Which keys a step's session launch hands the tab wait (PANE_KEYS): the
# review's boxes for step 4, none otherwise. Called in the launch's own
# subshell, so the array ends with it.
#
#   pane_keys_for <step> <wt> <slug>
pane_keys_for() {
  PANE_KEYS=()
  [[ "$1" == review ]] && PANE_KEYS=(review_pane_keys "$2" "${3:-}")
  return 0
}

# The mark `sclaude checks` leaves as it returns on a finished review run:
# its exit code and the head it waited on (cmd_checks in review_gate.sh).
#
#   review_checked_file <wt>
review_checked_file() {
  echo "$1/.sclaude/local/feature/review-checked"
}

# The pause before [g] retries a failed pass, with its box on a status line:
# `g` takes it off, and the question is asked at once instead of after the
# wait. Returns 1 when [g] is off by its end: `g` pressed, or a night that
# ticked it ended meanwhile.
#
#   review_go_on_pause <wt> <seconds>
review_go_on_pause() {
  # The box drawn once: each drawing is three pythons (the state, the
  # setting, the night), and the wait is up to ten minutes of seconds.
  local wt="$1" left="$2" box
  box="$(review_go_box "$wt")"
  while (( left > 0 )); do
    keys_usable && printf '\r\033[2K\033[?7l  %sWaiting to retry%s (%ds) · %s %s[g]%s go on by itself — g takes it off\033[?7h' \
      "$DIM" "$OFF" "$left" "$box" "$BOLD" "$OFF" >&2
    poll_pause 1
    left=$((left - 1))
    if [[ "$POLL_KEY" == [gG] ]]; then
      review_go_on_set "$wt" false
      keys_usable && printf '\r\033[2K' >&2
      return 1
    fi
  done
  keys_usable && printf '\r\033[2K' >&2
  # Asked again at the end: a night that ended meanwhile untick the box.
  review_go_on "$wt"
}

# Claude's usage limit stopped a pass (local_review_run left its reset in
# local-review-limit): the review waits until a minute past the reset — half
# an hour from now when the answer did not say when — as a step's session on
# its limit does (session_watch.sh), and the gate then runs it again. A reset
# already past (the clock, or a time read as today's) waits LIMIT_RETRY too:
# a wait of nothing would run the pass and this notice again at once. Neither
# the question nor [g]'s retries: any answer before the reset meets the same
# limit. The terminal and the feature's topic are told when; Ctrl-C leaves,
# as during any wait, and the next `sclaude` starts it again.
#
#   review_limit_wait <wt> <reset, seconds since the epoch, or 0> [slug]
review_limit_wait() {
  local wt="$1" reset="$2" slug="${3:-${ASK_SLUG:-}}" due="" now at
  now="$(date +%s)"
  [[ "$reset" =~ ^[0-9]+$ && "$reset" -gt 0 ]] && due=$(( reset + ${LIMIT_MARGIN:-60} ))
  [[ -n "$due" ]] && (( due > now )) || due=$(( now + ${LIMIT_RETRY:-1800} ))
  at="$(date -d "@$due" +%H:%M)"
  warn_here "  Claude's usage limit — the review runs again by itself at $at; Ctrl-C leaves."
  [[ -n "$slug" ]] && notify_feature "$slug" --wt "$wt" \
    "Claude's usage limit — the review runs again by itself at $at." >/dev/null 2>&1
  while now="$(date +%s)"; (( now < due )); do
    keys_usable && printf '\r\033[2K\033[?7l  %sWaiting for Claude%s — its usage limit; the review runs again at %s (%dm left) · Ctrl-C leaves\033[?7h' \
      "$DIM" "$OFF" "$at" $(( (due - now + 59) / 60 )) >&2
    poll_pause $(( due - now < 10 ? due - now : 10 ))
  done
  keys_usable && printf '\r\033[2K' >&2
  return 0
}

# A box for a key's word: ticked when the word is given.
#
#   review_box <word>   → ☑ for a word, ☐ for none
review_box() {
  if [[ -n "$1" ]]; then printf '☑'; else printf '☐'; fi
}

# The same word said from the phone: the buttons the bot puts on the topic's
# message that a review pass or a fix session started (keepawake/review_keys.py)
# write it into the feature's channel, and it is taken from there here.
#
#   pass  the last pass, or round, for new findings — the terminal's [s];
#   back  taken back — [s] again;
#   now   stop the running pass — [n n]. Taken outside a pass's wait (a press
#         that came as the pass ended) it is a pass: there is nothing to stop.
#
#   review_said_take <wt> [wait]   → the word taken, "" for none
#
# With `wait`, the caller is a pass's wait and does the stopping: the word is
# kept as it was said.
REVIEW_SAID_FILE=review-said

review_said_file() {
  # As ask_channel: a plain slug, and not a feature whose clean-up has ended.
  [[ -n "${ASK_DIR:-}" && "${ASK_SLUG:-}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ \
     && "$ASK_SLUG" != "${ASK_ENDED:-}" ]] || return 1
  echo "$ASK_DIR/ask/$ASK_SLUG/$REVIEW_SAID_FILE"
}

# A press nobody took goes with the "enough" it would have set: wherever that
# is cleared — step 4 closed, the cycle sent back — a word left in the file
# would be taken by the next review, about a round it was not said in.
review_said_drop() {
  local file
  file="$(review_said_file)" && rm -f "$file"
  return 0
}

review_said_take() {
  local file word
  file="$(review_said_file)" && [[ -f "$file" ]] || return 0
  # Renamed before it is read: a press that lands meanwhile writes a file
  # of its own, taken next time, rather than one removed unread.
  mv -f "$file" "$file.$$" 2>/dev/null || return 0
  word="$(head -c 16 "$file.$$" 2>/dev/null)"
  rm -f "$file.$$"
  case "$word" in
    pass) review_enough_set "$1" pass ;;
    now)  if [[ "${2:-}" == wait ]]; then review_enough_set "$1" now; else review_enough_set "$1" pass; word=pass; fi ;;
    back) review_enough_set "$1" "" ;;
    *)    return 0 ;;
  esac
  echo "$word"
}

# How many review threads are open on the pull request, read from it: no
# pass runs.
#
#   local_review_count <wt> <pr>   → <count>; 1 when GitHub cannot be read
local_review_count() {
  local wt="$1" pr="$2" repo
  repo="$(REPO="$wt" gh_repo 2>/dev/null || true)"
  [[ -n "$repo" ]] || return 1
  python3 "$LIB/review/local_review.py" open "$wt" "$pr" "$repo" "$(review_journal "$wt")" 2>/dev/null
}

# Whether the tree's HEAD has had its local review already: a call to
# local_review would then run nothing.
local_review_done() {
  local head
  head="$(git -C "$1" rev-parse HEAD 2>/dev/null)" || return 1
  # A block to be read whole again has its pass still to come on this head.
  if declare -F blocks_active >/dev/null && blocks_active "$1" && [[ -z "$(review_enough "$1")" ]] \
      && blocks_stale "$1" "$head"; then
    return 1
  fi
  python3 "$LIB/review/local_review.py" cached "$(review_journal "$1")" "$head" \
    "$(state_get "$1/.sclaude/local/feature/state.json" pr 2>/dev/null || true)" 2>/dev/null
}

# What the headless check is told once the search for new findings is over:
# only the open findings, against the commits since the last review — no
# /code-review, so a round of fixes costs a read of its diff, not a review.
#
#   local_review_verify_prompt <pr> <head> <scope> <earlier>
local_review_verify_prompt() {
  local pr="$1" head="$2" scope="$3" earlier="$4"
  cat <<TEXT
You are checking fixes on pull request #${pr:-?} unattended, on the developer's machine. Nobody will answer a question and nothing will wake you: when you end your turn the run is over.

The search for new findings on this pull request is over. Do not review the code for anything else, and do not invoke the \`code-review\` skill. Your one job: read $scope (the tree is checked out at $head), then judge each finding below against the code as it is here.

$earlier

Post nothing to GitHub and change no file: sclaude resolves the threads from your answer. Answer with nothing else: a \`RESOLVED: <id> — <how, in a sentence>\` line for each finding the code no longer has, an \`OPEN: <id> — <what is still missing, in a sentence>\` line for each fixed only in part (a fix that is a remedy the finding itself offered resolves it), and last a line of its own, \`FINDINGS: 0\`.
TEXT
}

# What the headless review is told. The scope sentence follows the workflow's
# own, so that a local review reads what an Actions one would; what it is told
# about earlier findings is read from the pull request (local_review.py prompt).
#
#   local_review_prompt <pr> <head> <scope> <earlier>
local_review_prompt() {
  local pr="$1" head="$2" scope="$3" earlier="$4"
  cat <<TEXT
You are reviewing pull request #${pr:-?} unattended, on the developer's machine. Nobody will answer a question and nothing will wake you: when you end your turn the process exits and the run is over, whatever was still pending.

So never end a turn to wait for something. If a tool tells you an agent is running in the background and that you will be notified, you will not be — collect its result within this same turn before you continue, and if you cannot, do that step's work yourself instead. Do not schedule a wakeup, do not poll, and do not stop after launching work to report that you are waiting for it.

Invoke the \`code-review\` skill with the Skill tool, with these arguments on one line:

    $LOCAL_REVIEW_LEVEL --max-findings all --include-nits --include-pre-existing <scope>

where <scope> is plain words saying: review $scope; review every changed file in it, none left out as unimportant, generated files may be skimmed; the tree is checked out at $head, so read the code as it is here; do not run the app, or any build or test; if .sclaude/local/feature/plan.md has a section headed "Stays as it is", a change in the scope to what it names is a finding.${earlier:+ Add to the scope, verbatim, what follows about earlier findings.}
TEXT
  [[ -n "$earlier" ]] && printf '\n%s\n' "$earlier"
  cat <<TEXT

Post nothing to GitHub and change no file: sclaude posts your findings from your answer.

When the skill is done, answer with nothing else. First the new findings, one per section:

### <path>:<line> — [<severity>] <the finding in one line>
<the failure scenario: concrete inputs or state, and the wrong result>

<severity> is the mark the skill gave the finding — \`important\`, \`pre-existing\` or \`nit\` — and \`important\` when it gave none. Keep its mark: it is posted with the finding and tells whoever fixes it how much it weighs. Report every finding, whatever its mark.

A concern about the whole pull request goes on the file and line it is most about: a finding is a thread, and a thread needs a place.

then a \`RESOLVED: <id> — <how, in a sentence>\` line for each earlier open finding the code no longer has, and an \`OPEN: <id> — <what is still missing, in a sentence>\` line for each fixed only in part (a fix that is a remedy the finding itself offered resolves it), then a line of its own, \`FINDINGS: <n>\`, the number of new findings above — \`FINDINGS: 0\` when there are none — and last, only once the skill and every agent it started have finished, the line \`REVIEW: complete\`. An answer without it is taken as unfinished, and the head is not recorded as reviewed.
TEXT
}

# One more round handed to a resumed review session, for its row in the
# issue: the threads it was given are counted by run_comments, as on GitHub;
# the rounds are the reviews it worked through, the first counted when it
# opened (run_rounds), one more for each local review that brought it back.
#
#   run_local_round <wt> <session>
run_local_round() {
  local wt="$1" session="$2"
  [[ -n "$session" ]] || return 0
  PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$wt/.sclaude/local/feature/state.json" "$session" <<'PY' 2>/dev/null || true
import json, sys
path, session = sys.argv[1:3]
import state_file
state_file.lock(path)
with open(path) as fh:
    data = json.load(fh)
runs = ((data.get("steps") or {}).get("review") or {}).get("runs") or []
mine = [r for r in runs if isinstance(r, dict) and r.get("session") == session]
if not mine:
    sys.exit(0)
run = mine[-1]
run["rounds"] = (run.get("rounds") if isinstance(run.get("rounds"), int) else 0) + 1
state_file.write(path, data)
PY
}

# Whether the tree's HEAD is the head of the pull request: what a thread can
# be posted on. Asked of GitHub rather than of the upstream, which a branch
# made from origin/main keeps pointing at until somebody pushes with -u.
#
#   local_review_pushed <wt> <pr>
local_review_pushed() {
  local wt="$1" pr="$2" remote
  remote="$(cd "$wt" && gh pr view "$pr" --json headRefOid --jq .headRefOid 2>/dev/null)" || return 1
  [[ -n "$remote" && "$remote" == "$(git -C "$wt" rev-parse HEAD 2>/dev/null)" ]]
}

# The head the last local review covered, or nothing.
local_review_head() {
  python3 "$LIB/review/local_review.py" base "$(review_journal "$1")" \
    "$(state_get "$1/.sclaude/local/feature/state.json" pr 2>/dev/null || true)" 2>/dev/null || true
}
