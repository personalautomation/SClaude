#!/usr/bin/env bash
#
# Auto mode: `sclaude auto`, and the picker's `auto mode` row. sclaude reads
# the repository's open issues and the links between them, lays them out in
# a queue (auto_queue.py), and takes them one after another, each through its
# whole cycle — plan, code, pull request, review, merge, production — before
# the next one starts from the new main.
#
# The person is away for it, so the cycle's gates answer themselves while
# auto mode drives a feature (auto_gates): the plan on screen is taken as
# approved (session_watch_start, as [n] would), step 2's work is accepted on
# the session's marker (prompts/code.md's <if:auto-run>), QA, the merge and
# the ship go on unasked, the review goes on as under [g], and the friction
# reviews are held for the clean-up. A question auto mode does not answer
# still reaches the person, on the phone too, and waits for them.
#
# The trees are not removed as each feature ends: the features finished wait
# in the record, and the clean-up — each one's retrospective, then its
# removal, asked as `sclaude done` asks — runs once, on the run's real end:
# the queue done, or the run ended (`sclaude auto end`). A stop with the
# queue not done leaves them for that end.
#
# How it ends, at the person's word (`sclaude auto stop`, [a] in sclaude's
# tab, the keys of the pause between two features):
#
#   feature  the feature at work goes to its end, then auto mode stops;
#   step     sclaude stops before the feature's next session, as [N] does
#            (stop_asked); `sclaude auto` later carries on with it;
#   rebuild  after the feature at work the queue is made again and shown,
#            and goes on on the person's word.
#
# And by itself: the queue done, no issue that may start now, or a feature
# that did not reach its end — a question it waits on, a red regression past
# its fixes — which it leaves where it stands, with how to go on.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# The record of the run (auto_queue.py's header says what it holds).
auto_record() { printf '%s/auto.json' "${ASK_DIR:-$REPO/.git/sclaude}"; }

aq() { python3 "$LIB/github/auto_queue.py" "$@"; }

# How many items the list <key> of the JSON file <file> holds; 0 when none.
#
#   auto_count <file> <key>
#
# -1 when the file cannot be read: neither empty nor something to take.
# auto_build and auto_confirm show such a queue and ask about it rather
# than read it as no work; auto_loop's "> 0" takes it as none left.
auto_count() {
  python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get(sys.argv[2]) or []))' "$1" "$2" 2>/dev/null \
    || echo -1
}

# A line of auto mode's own to the phone. Not ask_feed: that writes to a
# feature's topic, and these lines are the run's — said between features, or
# with none at work — so they go to the main chat.
auto_tell() {
  # Silent for what the person expects (started, next); loud for an end.
  "${INSTRUMENTS:-}/bin/sclaude-notify" ${2:+--quiet} "$1" >/dev/null 2>&1 || true
}

# The seconds the pause between two features gives the person to stop or
# rebuild before the next one starts.
AUTO_PAUSE="${AUTO_PAUSE:-30}"

# Whether this very process is the one auto mode runs in. By the pid and its
# start time, as stop_file is: a sclaude run inside one of its sessions is
# another process, and a record left by a run that died is no run.
auto_here() {
  local rec; rec="$(auto_record)"
  [[ -s "$rec" ]] || return 1
  auto_self_start
  aq owns "$rec" "$$" "$AUTO_SELF_START"
}

# This process's start time into AUTO_SELF_START, asked once (called outside
# a $( ), which would lose it): auto_gates is asked at every gate, and the pid
# and its start do not change (an exec of a reload keeps both).
auto_self_start() {
  [[ -n "${AUTO_SELF_START:-}" ]] || AUTO_SELF_START="$(proc_start "$$")"
}

# Whether the cycle's gates answer themselves now: auto mode drives the
# feature this process works on. Not while it cleans up at the end — the
# retrospectives are the person's.
auto_gates() {
  local rec; rec="$(auto_record)"
  [[ -s "$rec" && -z "${AUTO_CLEANING:-}" ]] || return 1
  auto_self_start
  aq owns "$rec" "$$" "$AUTO_SELF_START" current
}

# Whether another live sclaude runs auto mode in this repository.
auto_elsewhere() {
  local rec pid start
  rec="$(auto_record)"
  [[ -s "$rec" ]] || return 1
  pid="$(aq rec "$rec" get pid 2>/dev/null)" || return 1
  start="$(aq rec "$rec" get start 2>/dev/null)" || return 1
  [[ "$pid" != "$$" && "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null \
    && [[ "$(proc_start "$pid")" == "$start" ]]
}

# The stop the person asked for, if any: feature, step, rebuild.
auto_stop_wanted() {
  aq rec "$(auto_record)" get stop 2>/dev/null || true
}

# Whether the run is being ended (auto_forget): the record's `ending`, kept
# there so that a reload of sclaude keeps it too. A plain carry-on takes it
# back, and so does `sclaude auto stop none` from another terminal.
auto_ending() {
  [[ "$(aq rec "$(auto_record)" get ending 2>/dev/null || true)" == "True" ]]
}

# The cycle's end, where a feature would go to its clean-up (cmd_done): in
# auto mode it waits for the clean-up at the end instead, and its server and
# database are put to sleep, so that the trees left standing hold no memory.
# Returns cmd_done's code otherwise.
#
#   cycle_end_done <slug> <wt>
cycle_end_done() {
  local slug="$1" wt="$2"
  if declare -F auto_gates >/dev/null && auto_gates; then
    auto_finished "$slug" "$wt"
    return 0
  fi
  cmd_done "$slug"
}

auto_finished() {
  local slug="$1" wt="$2" rec issue
  rec="$(auto_record)"
  issue="$(state_get "$wt/.sclaude/local/feature/state.json" issue 2>/dev/null || true)"
  aq rec "$rec" push finished "$slug"
  [[ "$issue" =~ ^[0-9]+$ ]] && aq rec "$rec" push finished_issues "$issue"
  ( cmd_dev stop "$slug" >/dev/null 2>&1 ) || true
  echo ""
  say "${GREEN}Auto mode: '$slug' is through its cycle.${OFF} Its tree waits for the clean-up at the end."
}

# `sclaude auto [stop [feature|step|rebuild|none] | status | end]`
cmd_auto() {
  require_repo
  case "${1:-}" in
    "")     auto_start ;;
    stop)   auto_stop_cmd "${2:-}" ;;
    status) auto_status ;;
    end)    auto_forget ;;
    *)      die "sclaude auto: unknown word '$1' (stop, status, end)" ;;
  esac
}

# `sclaude auto end`, and the menu's `end auto mode`: a stopped run brought
# to an end. A feature it left at work goes on to its end first, under the
# run's gates, and the run then ends (auto_end, read from the record's
# `ending`, which a reload of sclaude keeps): each finished feature's
# retrospective, then its removal asked, then the record goes. With none at work, at once. One that
# does not reach its end keeps the record, and says `sclaude auto end`
# brings it back to this end; the menu puts no cursor on carrying it on.
auto_forget() {
  local rec current
  rec="$(auto_record)"
  [[ -s "$rec" ]] || { info "Auto mode is off."; return 0; }
  if auto_here || auto_elsewhere; then
    die "auto mode runs (sclaude pid $(aq rec "$rec" get pid)); stop it first: $SELF auto stop"
  fi
  current="$(auto_current_slug "$rec")"
  if [[ -n "$current" ]] && feature_worktree "$current" quiet >/dev/null; then
    info "Auto mode: '$current' goes on to its end first, then the clean-up."
    auto_carry_on ending
    return 0
  fi
  aq rec "$rec" set current null
  aq rec "$rec" set ending true
  auto_end "is ending"
}

# The slug of the record's feature at work, or nothing.
auto_current_slug() {
  aq rec "$1" get current 2>/dev/null \
    | python3 -c 'import json,sys; print((json.load(sys.stdin) or {}).get("slug") or "")' 2>/dev/null || true
}

# The features a run finished, each taken through what `sclaude done` runs —
# the friction held for it, its retrospective, then the removal, which
# cmd_done asks about as always. No question before it: the retrospective is
# the cycle's own last step, not a choice (the user's word, 2026-12-09), and
# the removal is asked where it happens. The ones cleaned up leave the record.
#
#   auto_cleanup <record>
auto_cleanup() {
  local rec="$1" finished slug
  finished="$(aq rec "$rec" get finished 2>/dev/null | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin)))' 2>/dev/null || true)"
  [[ -n "$finished" ]] || return 0
  info "  Finished, each one's retrospective now, then its clean-up: $finished"
  local AUTO_CLEANING=1
  for slug in $finished; do
    if feature_worktree "$slug" quiet >/dev/null; then
      cmd_done "$slug" || info "  Later: $SELF done $slug"
    fi
    feature_worktree "$slug" quiet >/dev/null || aq rec "$rec" pull finished "$slug"
  done
}

auto_status() {
  local rec; rec="$(auto_record)"
  if [[ ! -s "$rec" ]]; then
    info "Auto mode is off."
    return 0
  fi
  if auto_elsewhere; then
    info "Auto mode runs (sclaude pid $(aq rec "$rec" get pid))."
  else
    info "Auto mode is stopped; $SELF auto carries on."
  fi
  local current stop
  current="$(aq rec "$rec" get current 2>/dev/null || true)"
  stop="$(auto_stop_wanted)"
  [[ -n "$current" ]] && info "  At work: $(python3 -c 'import json,sys; c=json.loads(sys.argv[1]); print("#%s %s" % (c.get("issue"), c.get("slug")))' "$current" 2>/dev/null)"
  [[ -n "$stop" ]] && info "  Asked to stop: $(auto_stop_words "$stop")"
  auto_ending && info "  Being ended: it stops once the feature at work is through, then the clean-up — stopped, $SELF auto end comes back to that end; $SELF auto carries the whole run on instead."
  info "  The queue:"
  aq show "$rec"
}

auto_stop_words() {
  case "$1" in
    feature) echo "finish the feature at work, then stop" ;;
    step)    echo "stop before the feature's next session" ;;
    rebuild) echo "show the queue again after the feature at work" ;;
    stepped) echo "stopped after a step" ;;
    *)       echo "$1" ;;
  esac
}

# `sclaude auto stop [word]`: from another terminal, or this one between
# features. Without a word the person chooses.
auto_stop_cmd() {
  local word="$1" rec answer
  rec="$(auto_record)"
  # A record no running process owns is a run that stopped: nothing to stop.
  [[ -s "$rec" ]] || { info "Auto mode is off."; return 0; }
  { auto_here || auto_elsewhere; } || { info "Auto mode is not running; $SELF auto carries on its stopped queue, $SELF auto end forgets it."; return 0; }
  if [[ -z "$word" ]]; then
    echo ""
    info "How should auto mode stop?"
    info "  1. finish the feature at work, then stop"
    info "  2. stop before the feature's next session (carry on later with $SELF auto)"
    info "  3. after the feature at work, show the queue again"
    info "  4. take back a stop asked before"
    ask "${BOLD}Choose [1-4]: ${OFF}" answer "pick:4" \
      "finish the feature, then stop" "stop after this step" "rebuild the queue after it" "take back"
    case "$answer" in
      1) word=feature ;; 2) word=step ;; 3) word=rebuild ;; 4) word=none ;;
      *) info "Nothing changed."; return 0 ;;
    esac
  fi
  case "$word" in
    feature|step|rebuild) aq rec "$rec" set stop "$word" ;;
    none)                 aq rec "$rec" set stop null; aq rec "$rec" set ending null ;;
    *) die "sclaude auto stop: one of feature, step, rebuild, none" ;;
  esac
  if [[ "$word" == none ]]; then
    info "Auto mode goes on."
  else
    info "Auto mode: $(auto_stop_words "$word")."
  fi
  auto_tell "🤖 Auto mode: $([[ "$word" == none ]] && echo "goes on" || auto_stop_words "$word")" quiet
}

# The stop after a step, for stop_asked: taken once, and the record keeps
# that it was asked, so that the run ends saying so rather than as a failure.
auto_stop_step_taken() {
  auto_here || return 1
  aq rec "$(auto_record)" cas stop step stepped
}

# The issue numbers of the features in progress, which auto mode leaves to
# them.
auto_busy_issues() {
  local slug wt step issue
  while IFS=$'\t' read -r slug wt step; do
    [[ -n "$slug" ]] || continue
    issue="$(state_get "$wt/.sclaude/local/feature/state.json" issue 2>/dev/null || true)"
    [[ "$issue" =~ ^[0-9]+$ ]] && printf '%s\n' "$issue"
  done <<< "$(list_features)"
}

# The candidates into <file>; 1 when gh could not say.
#
#   auto_candidates <file> [fresh]
auto_candidates() {
  local file="$1" take=""
  # shellcheck disable=SC2046
  aq candidates "$(gh_repo)" $(auto_busy_issues) > "$file" 2>/dev/null || return 1
  # The assignees the run takes (auto_assignees): asked at its start, kept
  # in the record for every later read of the list. A fresh start reads
  # none: a record there is the run before, whose choice is not this one's.
  [[ "${2:-}" == fresh ]] || take="$(aq rec "$(auto_record)" get assignees 2>/dev/null \
    | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin) or []))' 2>/dev/null || true)"
  [[ -n "$take" ]] || return 0
  # shellcheck disable=SC2086
  aq take "$file" $take > "$file.take" && mv "$file.take" "$file"
}

# Whose issues the run takes, asked when the candidates are not all mine or
# all nobody's (groups in auto_queue.py): mine, nobody's, then each other
# assignee, several at once. Sets AUTO_TAKE to the keys chosen; 1 when
# nobody answered.
#
#   auto_assignees <candidates file>
auto_assignees() {
  local cands="$1" reply n i key label count
  local -a lines=() keys=() labels=()
  mapfile -t lines < <(aq groups "$cands")
  (( ${#lines[@]} > 1 )) || [[ "${lines[0]:-}" == @* ]] || return 0
  echo ""
  say "${BOLD}Whose issues does auto mode take?${OFF}"
  for i in "${!lines[@]}"; do
    IFS=$'\t' read -r key label count <<< "${lines[$i]}"
    keys+=("$key") labels+=("$label")
    info "  $((i + 1)). $label — $count issue(s)"
  done
  while :; do
    ask "${BOLD}Numbers, several at once (1 2 takes the first two): ${OFF}" reply || return 1
    reply="$(printf '%s' "$reply" | tr ',' ' ' | xargs 2>/dev/null || true)"
    AUTO_TAKE=""
    [[ -n "$reply" ]] || { warn "  Numbers from 1 to ${#keys[@]}."; continue; }
    for n in $reply; do
      if [[ ! "$n" =~ ^[0-9]+$ ]] || (( 10#$n < 1 || 10#$n > ${#keys[@]} )); then
        warn "  Numbers from 1 to ${#keys[@]}."
        continue 2
      fi
      AUTO_TAKE+="${keys[10#$n - 1]} "
    done
    AUTO_TAKE="${AUTO_TAKE% }"
    return 0
  done
}

# The queue into <file>: the candidates read, ordered by a session, mended.
#
#   auto_build <candidates file> <queue file>
auto_build() {
  local cands="$1" queue="$2" answer log
  answer="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-answer.XXXXXX")"
  log="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-log.XXXXXX")"
  if (( $(auto_count "$cands" issues) > 0 )); then
    info "  A session reads the issues and orders them (${AUTO_MODEL:-sonnet})…"
    # The prompt on stdin: a hundred issues with their descriptions pass the
    # 128 KiB one argument may hold.
    if ! ( cd "$REPO" && aq prompt "$cands" | exec timeout "${AUTO_ORDER_TIMEOUT:-600}" claude -p \
        --model "${AUTO_MODEL:-sonnet}" \
        --allowedTools "Read" "Grep" "Glob" \
        --disallowedTools "Edit" "Write" "NotebookEdit" "Bash" \
        >"$answer" 2>"$log" ); then
      warn "  The ordering session did not answer; the order is the plain one (yours first, then the oldest)."
      [[ -s "$log" ]] && warn "  It said: $(tail -n 3 "$log" | tr '\n' ' ')"
    fi
  fi
  aq order "$cands" "$answer" > "$queue"
  rm -f "$answer" "$log"
}

# Shows the queue in <file> and asks for the person's word: 0 to start it as
# it stands (or as they reordered it, written back to <file>), 1 to cancel.
#
#   auto_confirm <candidates file> <queue file>
auto_confirm() {
  local cands="$1" queue="$2" reply n
  while :; do
    echo ""
    if (( $(auto_count "$queue" queue) == 0 )); then
      info "Auto mode: no open issue to take."
      aq show "$queue"
      return 1
    fi
    say "${BOLD}Auto mode's queue${OFF} — each through its whole cycle, the next from the new main:"
    aq show "$queue"
    echo ""
    info "  The gates answer themselves: the plan, the accept, QA, the merge and the ship."
    info "  The trees stay until the clean-up at the end. Stop it with $SELF auto stop, or [a] in this tab."
    # No answer at all — the input ended — is not an Enter.
    ask "${BOLD}Enter starts it; issue numbers in an order of yours take those alone; n cancels: ${OFF}" reply || return 1
    reply="$(printf '%s' "$reply" | tr -d '#,' | xargs 2>/dev/null || true)"
    if [[ -z "$reply" ]]; then
      return 0
    fi
    if is_no "$reply"; then
      return 1
    fi
    for n in $reply; do
      [[ "$n" =~ ^[0-9]+$ ]] || { warn "  Numbers, or Enter, or n."; continue 2; }
    done
    # The person's order is the answer now: what they left out is skipped.
    python3 - "$cands" "$reply" > "$queue.answer" <<'PY'
import json, sys
picked = [int(n) for n in sys.argv[2].split()]
issues = [c["number"] for c in json.load(open(sys.argv[1]))["issues"]]
print(json.dumps({"order": [{"number": n, "why": "your order"} for n in picked],
                  "skip": [{"number": n, "why": "left out by you"} for n in issues if n not in picked]}))
PY
    aq order "$cands" "$queue.answer" > "$queue.mine"
    rm -f "$queue.answer"
    # None of them an issue the queue may take: a typo, asked again over the
    # queue as it was.
    if (( $(auto_count "$queue.mine" queue) == 0 )); then
      warn "  Nothing of $reply can be taken: not an open issue of the list, or one whose blocker you left out."
      rm -f "$queue.mine"
      continue
    fi
    mv "$queue.mine" "$queue"
  done
}

auto_start() {
  local rec cands queue
  rec="$(auto_record)"
  mkdir -p "$(dirname "$rec")"
  if auto_elsewhere; then
    die "auto mode already runs here (sclaude pid $(aq rec "$rec" get pid)); stop it with: $SELF auto stop"
  fi
  local ASK_SLUG=""
  if [[ -s "$rec" ]]; then
    echo ""
    say "${BOLD}Auto mode stopped earlier.${OFF}"
    aq show "$rec"
    local answer=""
    ask "${BOLD}Carry on with it? (n makes the queue again) [y/n] ${OFF}" answer yn || true
    if is_yes "$answer"; then
      auto_carry_on
      return 0
    fi
    is_no "$answer" || { info "Cancelled."; return 0; }
  fi
  cands="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-cands.XXXXXX")"
  queue="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-queue.XXXXXX")"
  info "Auto mode: reading the open issues…"
  local AUTO_TAKE=""
  if ! auto_candidates "$cands" fresh; then
    rm -f "$cands" "$queue"
    die "could not fetch the issue list (gh auth status)"
  fi
  if ! auto_assignees "$cands"; then
    rm -f "$cands" "$queue"
    info "Cancelled."
    return 0
  fi
  if [[ -n "$AUTO_TAKE" ]]; then
    # shellcheck disable=SC2086
    aq take "$cands" $AUTO_TAKE > "$cands.take" && mv "$cands.take" "$cands"
  fi
  auto_build "$cands" "$queue"
  if ! auto_confirm "$cands" "$queue"; then
    rm -f "$cands" "$queue"
    info "Cancelled."
    return 0
  fi
  # The features an earlier run finished and nobody cleaned up yet stay in
  # the record: the clean-up at the end takes them too.
  local finished="[]"
  [[ -s "$rec" ]] && finished="$(aq rec "$rec" get finished 2>/dev/null || echo "[]")"
  aq rec "$rec" new "$$" "$(proc_start "$$")" "$queue"
  aq rec "$rec" set finished "$finished"
  [[ -n "$AUTO_TAKE" ]] && aq rec "$rec" set assignees \
    "$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1:]))' $AUTO_TAKE)"
  rm -f "$cands" "$queue"
  auto_tell "🤖 Auto mode started: $(python3 -c 'import json,sys; q=json.load(open(sys.argv[1]))["queue"]; print(", ".join("#%s" % i["number"] for i in q))' "$rec" 2>/dev/null)" quiet
  auto_loop
}

# The pause before the next feature: <text> said, and the keys taken while
# it counts down. 0 to start, 1 to stop, 2 to rebuild. With nobody at the
# terminal it starts at once: the stop from elsewhere is read all the same.
#
#   auto_pause <text>
auto_pause() {
  local text="$1" left="$AUTO_PAUSE" key got stop
  echo ""
  say "${BOLD}Auto mode — next: $text${OFF}"
  auto_tell "🤖 Auto mode — next: $text" quiet
  if ! keys_usable || [[ "$left" -le 0 ]]; then
    return 0
  fi
  while (( left > 0 )); do
    stop="$(auto_stop_wanted)"
    case "$stop" in
      feature|step) printf '\r\033[2K' >&2; return 1 ;;
      rebuild) printf '\r\033[2K' >&2; return 2 ;;
    esac
    printf '\r\033[2K  %sstarts in %ss%s · Enter now · [s] stop · [r] the queue again' \
      "${DIM:-}" "$left" "${OFF:-}" >&2
    key="" got=""
    IFS= read -rsn1 -t 1 key < /dev/tty && got=1
    case "$key" in
      s|S) printf '\r\033[2K' >&2; return 1 ;;
      r|R) printf '\r\033[2K' >&2; return 2 ;;
    esac
    # Enter: read before the second ran out, as an empty key.
    [[ -n "$got" && -z "$key" ]] && { printf '\r\033[2K' >&2; return 0; }
    left=$((left - 1))
  done
  printf '\r\033[2K' >&2
  return 0
}

# A stopped run taken up again by this process: the feature it left at work
# first, then the rest of its queue — or, given `ending`, only that feature,
# after which the run ends (auto_forget, auto_ending). `sclaude auto` asks
# first; the menu's row is the yes. Both have made sure no live run owns the
# record.
#
#   auto_carry_on [ending]
auto_carry_on() {
  local rec; rec="$(auto_record)"
  local ASK_SLUG=""   # the run's own questions go to the main chat, as auto_start's
  aq rec "$rec" set pid "$$"
  aq rec "$rec" set start "$(proc_start "$$")"
  aq rec "$rec" set stop null
  aq rec "$rec" set ending "$([[ "${1:-}" == ending ]] && echo true || echo null)"
  aq rec "$rec" set ended null
  [[ -n "$(aq rec "$rec" get current 2>/dev/null || true)" ]] \
    && info "  Carrying on with the feature at work first."
  auto_loop
}

# What a stopped run left for the next one, for the menu, from
# `auto_queue.py left`: "<ended>\t<line>\t<slug>" — how it ended (`asked`
# for a stop the person asked for, `blocked` for a queue waiting on
# blockers: the menu puts no cursor on those), the line, and the slug at
# work, maybe empty. Fails when nothing is left, or when the run is alive.
auto_stopped() {
  local rec; rec="$(auto_record)"
  [[ -s "$rec" ]] || return 1
  auto_elsewhere && return 1
  local what; what="$(aq left "$rec" 2>/dev/null)"
  [[ -n "$what" ]] || return 1
  printf '%s\n' "$what"
}

# The run itself: the feature at work first, if a run before left one, then
# the queue, one issue after another.
auto_loop() {
  local rec cands current slug issue title next wt stop
  rec="$(auto_record)"
  cands="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-cands.XXXXXX")"
  while :; do
    current="$(aq rec "$rec" get current 2>/dev/null || true)"
    if [[ -n "$current" ]]; then
      read -r slug issue < <(python3 -c 'import json,sys; c=json.loads(sys.argv[1]); print(c.get("slug") or "-", c.get("issue") or "")' "$current")
      [[ "$slug" == - ]] && slug=""
      if [[ -n "$slug" ]] && wt="$(feature_worktree "$slug" quiet)"; then
        info "Auto mode: carrying on with '$slug'."
        cmd_resume "$slug"
      fi
      if ! auto_outcome "$slug" "$issue"; then
        rm -f "$cands"
        return 0
      fi
      continue
    fi
    stop="$(auto_stop_wanted)"
    if [[ "$stop" == feature || "$stop" == step || "$stop" == stepped ]] || auto_ending; then
      auto_end "stopped as you asked" asked
      break
    fi
    if [[ "$stop" == rebuild ]]; then
      aq rec "$rec" set stop null
      auto_rebuild || { auto_end "stopped: the queue was not taken"; break; }
      continue
    fi
    if ! auto_candidates "$cands"; then
      auto_end "stopped: the issue list could not be fetched (gh auth status)"
      break
    fi
    next="$(aq next "$rec" "$cands")"
    if [[ -z "$next" ]]; then
      if (( $(auto_count "$rec" queue) > 0 )) \
         && auto_waiting "$cands"; then
        auto_end "stopped: what is left of the queue waits on its blockers" blocked
      else
        # What is left is no longer to be taken (closed, or taken up
        # elsewhere): the queue is through, though the record still lists it.
        auto_end "the queue is done" done
      fi
      break
    fi
    issue="${next%%$'\t'*}" title="${next#*$'\t'}"
    local rc=0
    auto_pause "#$issue $title" || rc=$?
    if [[ "$rc" -eq 1 ]]; then
      auto_end "stopped as you asked" asked
      break
    elif [[ "$rc" -eq 2 ]]; then
      auto_rebuild || { auto_end "stopped: the queue was not taken"; break; }
      continue
    fi
    slug="$(slugify "$(suggest_slug "$issue" "$title")")"
    wt="$(dirname "$REPO")/$(basename "$REPO")-$slug"
    if [[ -e "$wt" ]] || git -C "$REPO" show-ref --verify --quiet "refs/heads/feat/$slug"; then
      warn "  #$issue: feat/$slug or its directory is there already — left out of auto mode."
      aq rec "$rec" push failed_issues "$issue"
      continue
    fi
    aq rec "$rec" set current "{\"slug\": \"$slug\", \"issue\": $issue}"
    NEW_BLOCKED_OK=1 NEW_CREATE_ISSUE=no cmd_new "$slug" "$issue"
    if ! auto_outcome "$slug" "$issue"; then
      break
    fi
  done
  rm -f "$cands"
}

# Whether the queue's issues that are left all wait on a blocker.
auto_waiting() {
  python3 - "$(auto_record)" "$1" <<'PY'
import json, sys
rec = json.load(open(sys.argv[1]))
by = {c["number"]: c for c in json.load(open(sys.argv[2]))["issues"]}
gone = set(rec.get("finished_issues") or []) | set(rec.get("failed_issues") or [])
left = [q["number"] for q in rec.get("queue") or [] if q["number"] not in gone and q["number"] in by]
sys.exit(0 if left and all(by[n]["blockers"] for n in left) else 1)
PY
}

# After a feature's run returns: 0 when it is through its cycle and the queue
# goes on, 1 when auto mode ended here (auto_end said why).
#
#   auto_outcome <slug> <issue>
auto_outcome() {
  local slug="$1" issue="$2" rec wt step next="$SELF auto" kind=""
  rec="$(auto_record)"
  # A run being ended comes back to its end, not to its whole queue.
  auto_ending && next="$SELF auto end" kind=asked
  if aq rec "$rec" get finished 2>/dev/null | python3 -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(sys.stdin) else 1)' "$slug"; then
    aq rec "$rec" set current null
    return 0
  fi
  # Not through: it waits for a person, or for a stop that was asked.
  if [[ "$(auto_stop_wanted)" == stepped ]]; then
    aq rec "$rec" set stop null
    auto_end "stopped after a step of '$slug', as you asked; $next carries on with it" asked
    return 1
  fi
  if wt="$(feature_worktree "$slug" quiet)"; then
    step="$(state_get "$wt/.sclaude/local/feature/state.json" step 2>/dev/null || echo "?")"
    auto_end "stopped: '$slug' (#$issue) did not reach its end — it stands at $(step_label "$step" "$wt"). Go on with $SELF $slug, then $next" $kind
  else
    # Gone: dropped, or cleaned up by hand.
    aq rec "$rec" set current null
    [[ "$issue" =~ ^[0-9]+$ ]] && aq rec "$rec" push failed_issues "$issue"
    return 0
  fi
  return 1
}

# The queue made again and shown; 1 when the person did not take it.
auto_rebuild() {
  local rec cands queue
  rec="$(auto_record)"
  cands="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-cands.XXXXXX")"
  queue="$(mktemp "${TMPDIR:-/tmp}/sclaude-auto-queue.XXXXXX")"
  auto_candidates "$cands" || { rm -f "$cands" "$queue"; return 1; }
  auto_build "$cands" "$queue"
  if ! auto_confirm "$cands" "$queue"; then
    rm -f "$cands" "$queue"
    return 1
  fi
  aq rec "$rec" set queue "$(aq rec "$queue" get queue || echo '[]')"
  aq rec "$rec" set skipped "$(aq rec "$queue" get skipped || echo '[]')"
  rm -f "$cands" "$queue"
}

# Auto mode ends: why, and the features it finished. On its real end — the
# run ended (`ending`), or nothing left in the record: no feature at work and
# nothing pending in the queue, whatever the stop that got there — their
# clean-up (auto_cleanup): each one's retrospective, then its removal, asked.
# A queue that waits on its blockers is still pending, and carried on later.
# Otherwise they stay in the record for that end, or for `sclaude done
# <name>`, and it says so.
#
#   auto_end <why> [asked|blocked|other|done]   (done: the queue is through)
auto_end() {
  local why="$1" rec
  rec="$(auto_record)"
  # How it ended (asked, blocked, other), for the menu that offers the run
  # back; first, so that a clean-up cut short below still leaves it said.
  aq rec "$rec" set ended "${2:-other}" 2>/dev/null || true
  echo ""
  say "${BOLD}Auto mode $why.${OFF}"
  auto_tell "🤖 Auto mode $why."
  # The record outlives the run while something is left for the next one: a
  # feature at work, or a queue not done. The pid in it is this process's,
  # which is gone once it ends, so the next `sclaude auto` asks to carry on.
  # A run being ended with no feature left at work (auto_forget): the
  # record goes after this clean-up, so no later run offers it again.
  local ending="" real=""
  if [[ -z "$(aq rec "$rec" get current 2>/dev/null || true)" ]]; then
    if auto_ending; then
      ending=1 real=1
    elif [[ "${2:-}" == done || -z "$(aq pending "$rec" 2>/dev/null)" ]]; then
      real=1
    fi
  fi
  if [[ -n "$real" ]]; then
    auto_cleanup "$rec"
  else
    # The ones removed by hand meanwhile (`sclaude done`) are not named; the
    # record keeps them, and the clean-up at the end passes them over.
    local slug finished=""
    for slug in $(aq rec "$rec" get finished 2>/dev/null | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin)))' 2>/dev/null || true); do
      feature_worktree "$slug" quiet >/dev/null && finished+=" $slug"
    done
    [[ -n "$finished" ]] && info "  Finished, waiting for their clean-up at the run's end (or $SELF done <name>):$finished"
  fi
  # Nothing left — the queue done, no feature at work, none waiting for its
  # clean-up — or the run ended: the record goes, and the next `sclaude auto`
  # makes the queue afresh. Otherwise it offers to carry on with it.
  if [[ -n "$ending" ]]; then
    rm -f "$rec" "$rec.lock"
    info "Auto mode ended: its queue is forgotten, and $SELF auto makes a new one."
  elif [[ -n "$real" ]] \
     && [[ "$(aq rec "$rec" get finished 2>/dev/null || echo '[]')" == "[]" ]]; then
    rm -f "$rec" "$rec.lock"
  fi
  return 0
}
