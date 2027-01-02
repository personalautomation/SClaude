#!/usr/bin/env bash
#
# Turns: one release to production at a time, and no migration applied to the
# preview database under another feature's preview suite — for every developer
# of the product, whichever machine they work on.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# Two features shipping at once blur whose red it is and what a rollback takes
# away. The line itself is turn_ref.py's.
#
# A release made past sclaude takes no turn: regression_deploy_intruded sees it.

# The folders of the turns this process holds, and what the last look at
# production's line said: how many releases so far, whether the last of them
# left production green, whether a feature of this machine is in the line, and
# where main stood on origin.
PROD_TURN="" PREVIEW_TURN=""
PROD_SEEN="" PROD_SEEN_GREEN="" PROD_SEEN_HERE="" PROD_SEEN_MAIN=""

# Stands in a line until the turn comes, and leaves its folder in TURN_DIR. 2
# when the repository cannot be reached or written, with the reason in TURN_WHY.
#
#   turn_take <line> <slug> <alone|shared> <what it waits for>
turn_take() {
  local pid kind="" said="" told=""
  TURN_N="" TURN_WHY=""
  TURN_DIR="$(mktemp -d "${TMPDIR:-/tmp}/sclaude-turn.XXXXXX")" || { TURN_WHY="no temporary folder"; return 2; }
  python3 "$LIB/ship/turn_ref.py" keep "$REPO" "$1" "$2 ($(developer_name))" "$3" "$$" "$TURN_DIR" \
    </dev/null >/dev/null 2>&1 &
  pid=$!
  while :; do
    IFS=$'\t' read -r kind said _ 2>/dev/null < "$TURN_DIR/status" || kind=""
    case "$kind" in
      held)
        [[ -n "$told" ]] && info "  …the turn has come; going on."
        TURN_N="$said"
        return 0 ;;
      wait)
        if [[ "$said" != "$told" ]]; then
          [[ -n "$told" ]] || echo ""
          warn "  Waiting for $4: $said in front."
          [[ -n "$told" ]] || info "  It goes on by itself when the turn comes. Ctrl-C to leave."
          told="$said"
        fi ;;
      off) TURN_WHY="$said" ;;
    esac
    if [[ "$kind" == off ]] || ! kill -0 "$pid" 2>/dev/null; then
      wait "$pid" 2>/dev/null || true
      rm -rf "$TURN_DIR"
      TURN_WHY="${TURN_WHY:-the line could not be kept}"
      return 2
    fi
    sleep 0.2
  done
}

# Gives a turn up, `green` or nothing. The keeper takes the entry out; waited
# for, but not for good — it goes on by itself when the network is slow.
turn_end() {
  local dir="$1" tries=75
  [[ -n "$dir" && -d "$dir" ]] || return 0
  printf '%s\n' "$2" > "$dir/end" 2>/dev/null || true
  while [[ -d "$dir" && $((tries--)) -gt 0 ]]; do sleep 0.2; done
  return 0
}

prod_main_tip() {
  local said _
  for _ in 1 2 3; do
    said="$(GIT_TERMINAL_PROMPT=0 timeout 30 git -C "$REPO" ls-remote origin refs/heads/main 2>/dev/null | cut -f1)"
    [[ -n "$said" ]] && { echo "$said"; return 0; }
    sleep 1
  done
}

# Looks at production's line and at main, before what a ship rests on is read:
# a release counted after this, or a commit on main, makes all of it stale
# (prod_block_ready).
prod_turn_see() {
  local said
  PROD_SEEN_MAIN="$(prod_main_tip)"
  said="$(timeout 60 python3 "$LIB/ship/turn_ref.py" see "$REPO" production 2>/dev/null)"
  PROD_SEEN="$(cut -f1 <<< "$said")" PROD_SEEN_GREEN="$(cut -f2 <<< "$said")" PROD_SEEN_HERE="$(cut -f3 <<< "$said")"
}

# Takes production's turn, waiting for it; 2, and said, when the line cannot be
# reached.
#
#   prod_turn_take <slug>
prod_turn_take() {
  [[ -z "$PROD_TURN" ]] || return 0
  turn_take production "$1" alone "production" && { PROD_TURN="$TURN_DIR"; return 0; }
  warn "  Production's turn could not be taken: $TURN_WHY"
  info "  Another developer may be shipping now, and would not know of this one."
  return 2
}

# Production is about to change: from here on the turn counts as a release,
# however it ends. A suite or a rollback cut off before it began does not.
prod_turn_used() {
  [[ -z "$PROD_TURN" ]] || : > "$PROD_TURN/used"
}

#   prod_turn_end [green]
prod_turn_end() {
  turn_end "$PROD_TURN" "${1:-}"
  PROD_TURN=""
}

# Whether a turn was taken away meanwhile: this machine was asleep or off the
# network too long, and somebody else may have had it since.
#
#   turn_lost <folder> <line>
turn_lost() {
  [[ -n "$1" ]] && ! python3 "$LIB/ship/turn_ref.py" here "$REPO" "$2" "$1" 2>/dev/null
}
prod_turn_lost() { turn_lost "$PROD_TURN" production; }

# The preview database: alone for a feature that applies migrations to it,
# until its preview suite has run; shared for a suite that applies none. Not
# held while QA looks, or while a session fixes a red suite. With the line out of
# reach the preview goes on without it. A turn lost since is taken again, for the
# suite, which must not run into somebody's migrations.
#
#   preview_turn_take <wt> [shared]
preview_turn_take() {
  if [[ -n "$PREVIEW_TURN" ]]; then
    turn_lost "$PREVIEW_TURN" preview-database || return 0
    preview_turn_end
  fi
  turn_take preview-database "$(basename "$1")" "${2:-alone}" "the preview database" \
    && PREVIEW_TURN="$TURN_DIR" \
    || warn "  The preview database's turn could not be taken, going on without it: $TURN_WHY"
  return 0
}

preview_turn_end() {
  turn_end "$PREVIEW_TURN" ""
  PREVIEW_TURN=""
}
