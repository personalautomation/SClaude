#!/usr/bin/env bash
#
# The issue's acceptance criteria as a step leaves them: synced to the
# issue, extended, reworded with the person.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# The approved plan's acceptance criteria, copied into the issue — once.
#
# The orchestrator is the section's only writer, and it writes an empty one
# only: the seeded placeholder, a section with nothing in it, or none at all
# (a body a human wrote, an issue older than the section). Step 1 agrees the
# list inside the plan, and the hook on ExitPlanMode keeps a plan without one
# from being approved; what is left is putting it where it outlives the
# worktree and where QA ticks it. Doing that here rather than asking the
# session to means the markers are always ours.
#
# Once the issue has criteria, the issue is where corrections land: the human
# rewords one in GitHub, adds another, QA notes something under a third. A
# replan that starts from an older list must not write over that, so a plan
# that disagrees with the issue is reported, with what differs, and the human
# decides which side is right.
#
# Never a reason to hold the step. The plan keeps its own copy and every later
# step falls back to it.
sync_acceptance() {
  local wt="$1" slug="$2" ac_issue verdict out word
  ac_issue="$(state_get "$wt/.sclaude/local/feature/state.json" issue || true)"

  # The hook should have made this impossible. Should it have been bypassed —
  # an older session, a hook that failed open — the human hears it now rather
  # than finding an empty checklist at QA.
  verdict="$(python3 "$LIB/cycle/acceptance.py" --verdict "$wt/.sclaude/local/feature/plan.md" 2>/dev/null || true)"
  if [[ "$verdict" == "missing" || "$verdict" == "empty" ]]; then
    warn "  The approved plan has no acceptance criteria — nothing will say what \"done\" means."
    info "  To agree them now: $SELF replan $slug"
    return 0
  fi

  [[ -n "$ac_issue" && "$ac_issue" != "null" ]] || return 0
  out="$(python3 "$LIB/cycle/acceptance.py" --sync "$ac_issue" "$wt/.sclaude/local/feature/plan.md" "$wt" 2>/dev/null || true)"
  word="${out%%$'\n'*}"
  case "$word" in
    written)    info "  Acceptance criteria posted as a comment on issue #$ac_issue — QA ticks them there." ;;
    unchanged|nothing) ;;
    differs)    acceptance_differs "$ac_issue" "the issue was left as it is" "$(tail -n +2 <<<"$out")" ;;
    torn)       warn "  The criteria comment on issue #$ac_issue has one marker without the other — nothing was written."
                info "  Mend the pair in GitHub (<!-- sclaude:ac --> … <!-- /sclaude:ac -->); the next approved plan writes them." ;;
    own-heading) warn "  Issue #$ac_issue already has an \"Acceptance criteria\" heading in its description — nothing was added."
                info "  The agreed list is in .sclaude/local/feature/plan.md; copy it there if QA should tick it." ;;
    *)          warn "  Could not write the acceptance criteria to issue #$ac_issue — they are in .sclaude/local/feature/plan.md only." ;;
  esac
}

# The plan's criteria that read otherwise than the issue's, and where to
# correct them.
#
#   acceptance_differs <issue> <what was done> <lines>
acceptance_differs() {
  local line
  warn "  The plan's acceptance criteria differ from issue #$1 — $2:"
  while IFS= read -r line; do [[ -z "$line" ]] || info "    $line"; done <<<"$3"
  info "  The issue is where corrections land. If the plan is right, edit the criteria in GitHub."
}

# The criteria step 2 added to the plan, appended to the issue's list.
#
# Only new identifiers are written; a criterion worded differently in the plan
# is reported, as sync_acceptance reports it. Quiet when nothing changed: this
# runs after every code session, and as the review closes, with `reworded`.
#
#   extend_acceptance <wt> [reworded]
extend_acceptance() {
  local wt="$1" asked="${2:-}" ac_issue out word line details
  ac_issue="$(state_get "$wt/.sclaude/local/feature/state.json" issue || true)"
  [[ -n "$ac_issue" && "$ac_issue" != "null" && -f "$wt/.sclaude/local/feature/plan.md" ]] || return 0
  out="$(python3 "$LIB/cycle/acceptance.py" --extend "$ac_issue" "$wt/.sclaude/local/feature/plan.md" "$wt" 2>/dev/null || true)"
  word="${out%%$'\n'*}"
  details="$(tail -n +2 <<<"$out")"
  # `reworded`: the caller asks about those itself (reword_acceptance), and
  # "edit them in GitHub" here would contradict its question.
  [[ "$asked" == reworded ]] && details="$(grep -v ' reads differently$' <<<"$details" || true)"
  case "$word" in
    written|extended)
                # What was written, then what was not: a reworded criterion
                # listed under "updated" read as if the issue had taken it.
                local differ
                differ="$(grep ' reads differently$' <<<"$details" || true)"
                details="$(grep -v ' reads differently$' <<<"$details" || true)"
                info "  Acceptance criteria on issue #$ac_issue updated from the plan:"
                while IFS= read -r line; do [[ -n "$line" ]] && info "    $line"; done <<<"$details"
                [[ -z "$differ" ]] || acceptance_differs "$ac_issue" "only new ones are added" "$differ" ;;
    unchanged|nothing) ;;
    differs)    [[ -z "$details" ]] || acceptance_differs "$ac_issue" "only new ones are added" "$details" ;;
    *)          warn "  Could not add the new acceptance criteria to issue #$ac_issue ($word) — they are in .sclaude/local/feature/plan.md only." ;;
  esac
}

# Where two wordings of one criterion part, at a word's start: 0 when what
# they share is too short to be worth saying once. A review rewords the end of
# a criterion more often than not, and the two lines printed whole made the
# reader find the change in two long, nearly equal sentences.
#
#   reword_shared <have> <want>
reword_shared() {
  local a="$1" b="$2" i=0 n
  n=${#a}
  [[ ${#b} -lt $n ]] && n=${#b}
  while [[ $i -lt $n && "${a:i:1}" == "${b:i:1}" ]]; do i=$((i + 1)); done
  while [[ $i -gt 0 && "${a:i-1:1}" != " " ]]; do i=$((i - 1)); done
  [[ $i -ge 40 ]] || i=0
  printf '%s\n' "$i"
}

# The criteria the review reworded in the plan, offered to the issue before QA.
#
# The review changes what a feature does at the person's word, and its session
# rewords the criterion in the plan (prompts/review.md). The issue keeps the old
# text — extend_acceptance writes only new criteria — and QA, or the automatic
# acceptance, then ticked a behaviour nobody built any more. Asked rather than
# written (acceptanceReword: ask, the default): a criterion the person
# reworded in GitHub reads differently from the plan too, and there the issue
# is right. A "no" is remembered for that same difference, so the question
# does not come back with every round. With acceptanceReword: write the plan
# wins without a question, here and as each step 4 session ends
# (reword_after_session).
#
#   reword_acceptance <wt>
reword_acceptance() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" plan="$1/.sclaude/local/feature/plan.md"
  local ac_issue out word details mark kept answer cid have want mode
  ac_issue="$(state_get "$state" issue 2>/dev/null || true)"
  [[ -n "$ac_issue" && "$ac_issue" != "null" && -f "$plan" ]] || return 0
  out="$(python3 "$LIB/cycle/acceptance.py" --reworded "$ac_issue" "$plan" "$wt" 2>/dev/null || true)"
  word="${out%%$'\n'*}"
  [[ "$word" == differs || "$word" == body ]] || return 0
  details="$(tail -n +2 <<<"$out")"
  # The word too: a no about a difference and a warning about criteria kept
  # in the description are different things to have said once.
  mark="$(printf '%s\n%s' "$word" "$details" | sha1sum | cut -c1-16)"
  kept="$(state_get "$state" acceptance.kept 2>/dev/null || true)"
  mode="$(project_reword_mode "$wt")"
  # A no is the ask mode's: under write the plan wins, an old no included.
  [[ "$kept" == "$mark" && "$mode" != write ]] && return 0
  local ids="" id
  while IFS=$'\t' read -r id _; do ids+="${ids:+, }$id"; done <<<"$details"
  # Written without a question: one line says which, the plan above it
  # having just shown the new wording.
  if [[ "$word" == differs && "$mode" == write ]]; then
    reword_write "$ac_issue" "$plan" "$wt" "$ids"
    return 0
  fi
  # The question carries only what explains it: whatever the terminal printed
  # since the last question (a whole step's checks, once) went to the phone
  # with it, and the phone's copy, cut in the middle, lost the wording itself.
  ask_forget
  echo ""
  # The phone gets the criteria by number, the terminal their wording too:
  # the wording of a few criteria ran past what a message holds, and the
  # phone's copy, cut in the middle, lost the question at its end.
  warn "  The plan words ${ids} otherwise than issue #$ac_issue:"
  local cut
  while IFS=$'\t' read -r cid have want; do
    cut="$(reword_shared "$have" "$want")"
    if [[ "$cut" -gt 0 ]]; then
      reword_here "    $cid, in both: ${have:0:cut-1}…"
      reword_here "    $cid in the issue: …${have:cut}"
      reword_here "    $cid in the plan:  …${want:cut}"
    else
      reword_here "    $cid in the issue: $have"
      reword_here "    $cid in the plan:  $want"
    fi
  done <<<"$details"
  info "  QA ticks the issue's wording — a criterion changed in the review and left there is ticked as it was."
  if [[ "$word" == body ]]; then
    warn "  Issue #$ac_issue keeps its criteria in the description, which sclaude never writes: edit them there before QA."
    return 0
  fi
  ask "${BOLD}  Write the plan's wording into issue #$ac_issue? [y/n] ${OFF}" answer yn
  # Only a no is kept: no answer at all (no terminal, no channel) settles
  # nothing, and the question comes again at the next close.
  if is_no "$answer"; then
    state_set "$state" acceptance.kept "$mark" 2>/dev/null || true
    info "  Left as the issue says."
    return 0
  fi
  if ! is_yes "$answer"; then
    warn "  No answer: issue #$ac_issue keeps its wording, and this is asked again as the review next closes."
    return 0
  fi
  reword_write "$ac_issue" "$plan" "$wt" "$ids"
}

# The plan's wording of the criteria that differ, written into the issue.
#
#   reword_write <issue> <plan> <wt> <ids>
reword_write() {
  local out
  out="$(python3 "$LIB/cycle/acceptance.py" --reword "$1" "$2" "$3" 2>/dev/null || true)"
  case "${out%%$'\n'*}" in
    reworded) info "  Issue #$1 now reads as the plan: $4 — those boxes empty again." ;;
    *)        warn "  Could not write $4 into issue #$1 — edit them in GitHub before QA." ;;
  esac
}

# Under acceptanceReword: write, a criterion a step 4 session just reworded
# in the plan reaches the issue as the session ends, not after the close's
# regression. `ask` keeps its question for the close: asked here, it would
# hold the rounds that go on by themselves (night, [g]) mid-review. Only a
# session that ended on its done marker (SESSION_AUTO_CLOSED) and was not
# left for later: one the person stopped (/exit, Ctrl-C, [R]) may leave its
# plan half written. Never on a merged pull request, whose QA is done (the
# close's own guard), the branch read from the state as there.
# Criteria kept in the issue's description are the close's to say, the last
# word before QA: said at every session's end too, it came again and again.
# GitHub is asked about the pull request only once there is something to write.
#
#   reword_after_session <wt> <said key>
reword_after_session() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" plan="$1/.sclaude/local/feature/plan.md"
  local ac_issue out branch ids="" id
  [[ -n "${SESSION_AUTO_CLOSED:-}" && "$2" != later ]] || return 0
  [[ "$(project_reword_mode "$wt")" == write ]] || return 0
  ac_issue="$(state_get "$state" issue 2>/dev/null || true)"
  [[ -n "$ac_issue" && "$ac_issue" != "null" && -f "$plan" ]] || return 0
  out="$(python3 "$LIB/cycle/acceptance.py" --reworded "$ac_issue" "$plan" "$wt" 2>/dev/null || true)"
  [[ "${out%%$'\n'*}" == differs ]] || return 0
  branch="$(state_get "$state" branch 2>/dev/null || true)"
  [[ -n "$branch" && "$(branch_pr_state "$branch")" != MERGED ]] || return 0
  while IFS=$'\t' read -r id _; do ids+="${ids:+, }$id"; done <<<"$(tail -n +2 <<<"$out")"
  reword_write "$ac_issue" "$plan" "$wt" "$ids"
}

# A line of a criterion's wording, for this terminal alone: not kept for the
# question nor said to the topic (info would do both), where the header's
# numbers say which criteria the question is about.
#
#   reword_here <line>
reword_here() {
  echo "${DIM:-}$1${OFF:-}"
}
