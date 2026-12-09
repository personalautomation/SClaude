#!/usr/bin/env bash
#
# A retrospective over a finished feature, while everything it left is still there.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# cmd_done removes the worktree, and with it the last copy of a lot: the state,
# the plan, the friction logs, the record of the terminal (terminal.sh). So
# right before it asks, a Claude session reads all of that and answers three
# questions, from what is written there and nothing else:
#
#   1. what the person may have missed — a warning that scrolled past, a
#      question answered in a hurry, something promised and not done;
#   2. how the person could work better, by what actually happened;
#   3. what sclaude could do better, by what this feature ran into.
#
# It runs in plan mode, as the friction reviews do: it reads and reports, and
# changes nothing — the product, sclaude's workshop (core-open is given to it
# without a question) — before the person has approved a plan for it. In auto
# mode that yes was the prompt's word alone.
#
# With nothing in 1 and nothing in 3 the session closes itself, with nothing to
# approve: plan mode forbids it the done marker, so it ends its report on
# RETRO_NOTHING_SAID instead, which the watcher reads as one (session_end.py
# watch-said), and its report is printed here. With anything to act on it
# stays open, and the person talks it through there: the worktree is still in
# place for whatever they decide to finish in it.
#
# A later clean-up goes back into the same conversation (retro-again.md),
# told what ran since its last turn, to look at its report again.
#
# What the conversation fixes in the project is committed on the feature's own
# branch. cmd_done then finds the commits (retro_changed_code) and puts the
# feature back on step 3 (retro_reopen): from there they go the way the
# feature's own did — pull request, review, preview, QA, merge — and the
# automatic review's findings reach a session like any other round's. Once a
# retrospective opened a pull request from a branch and worktree of its own
# instead; the review left two findings on it, and nothing
# in sclaude knew the pull request was there.
#
#   SCLAUDE_RETRO=off   skip it.

# How many of the branch's commits the second pass is listed; the rest it is
# told the number of, and reads with git.
RETRO_SINCE_COMMITS=40

# The line the session ends its report on when it has nothing to act on, which
# closes it; the prompts are given it as <nothing-said>.
RETRO_NOTHING_SAID="Nothing to act on: sclaude closes this session."

# What the second pass is told when nothing ran since the first.
RETRO_NOTHING_SINCE="Nothing but this clean-up: no step, review or sync ran, and no commit reached the branch. So this is me coming back to the conversation: carry on with it, and check your report against what is on disk now."

# The person's list of declined proposals, in and out of a retrospective.
# The session works on a copy in its tree, and `.base` beside it
# (`.sclaude/local/feature/retro-declined.md.base`) is the list as the copy
# was taken: what goes back is only the lines the session added
# since, appended to the list as it is by then, so two retrospectives at once,
# or the person's own edit meanwhile, lose nothing, and a session that wrote
# nothing writes nothing.
#
#   retro_declined_in <copy> <list>     a copy is left from a pass that ended
#                                       before carrying it back: carried back
#                                       first; then a fresh copy, or none
#   retro_declined_back <copy> <list>   the lines added since the copy, back

# Lines appended to a file, each on a line of its own — after a last line
# saved without a final newline too. Nothing for no lines.
retro_declined_append() {
  local file="$1" lines="$2"
  [[ -n "$lines" ]] || return 0
  { [[ ! -s "$file" || -z "$(tail -c 1 "$file")" ]] || printf '\n' >> "$file"; } \
    && printf '%s\n' "$lines" >> "$file"
}

retro_declined_in() {
  local here="$1" home="$2"
  # A copy that could not go back stays, the one place its lines are, and
  # takes in what the list gained meanwhile, so this pass reads it too.
  if [[ -f "$here" ]] && ! retro_declined_back "$here" "$home"; then
    if [[ -f "$home" ]]; then
      local f; for f in "$here" "$here.base"; do
        [[ -f "$f" ]] && retro_declined_append "$f" "$(grep -vxF -f "$f" "$home" 2>/dev/null || true)"
      done
    fi
    return 0
  fi
  rm -f "$here" "$here.base"
  [[ -f "$home" ]] || return 0
  # A copy that could not be taken is no copy: nothing to carry back later.
  { cp "$home" "$here" && cp "$home" "$here.base"; } 2>/dev/null || rm -f "$here" "$here.base"
}

retro_declined_back() {
  local here="$1" home="$2" base="$1.base" added
  [[ -f "$here" ]] || return 0
  if [[ -f "$base" ]]; then
    added="$(grep -vxF -f "$base" "$here" 2>/dev/null || true)"
  else
    added="$(cat "$here")"
  fi
  # Not twice: a line already in the list, from another hand, stays one line.
  [[ -f "$home" && -n "$added" ]] && added="$(grep -vxF -f "$home" <<< "$added" || true)"
  if [[ -n "$added" ]]; then
    { mkdir -p "${home%/*}" && retro_declined_append "$home" "$added"; } 2>/dev/null \
      || { warn "  The declined proposals the retrospective wrote could not reach your list ($home): copy them from $here before the clean-up removes the tree."; return 1; }
  fi
  cp "$here" "$base" 2>/dev/null || true
}

run_retro() {
  local wt="$1" slug="$2" pr="${3:-}" issue="${4:-}"
  RETRO_INSTRUMENTS_CHANGED=""
  local fstate="$wt/.sclaude/local/feature/state.json"
  [[ "${SCLAUDE_RETRO:-on}" != "off" ]] || return 0
  # A conversation needs somebody at the terminal; the epilogue run with none
  # (a timer, the bot off WSL) has nobody to hold it open for. From the phone
  # on WSL it has its tab, and its session reaches the phone.
  [[ -t 0 && -t 1 ]] || return 0
  [[ -f "$PROMPTS/retro.md" ]] || return 0
  # Every clean-up holds one, and a second is the first conversation resumed,
  # told what has happened since its last turn (retro_since) and asked to go
  # over what it said again. Once a second pass was skipped as already paid
  # for: a person who had left with Ctrl-C could not get back into it, and a
  # feature that went round the cycle again — a rollback, the retrospective's
  # own fixes — was never looked back on a second time. Resuming costs less
  # than starting over, and keeps what the first pass read and was told.
  # A run that never answered — dropped, or killed before its first reply —
  # left no conversation to resume.
  #
  # The conversation is the newest one that answered: a later run killed
  # before its first reply does not hide the one before it.
  local last="" since="" answers_before=0
  if [[ -f "$fstate" ]]; then
    local candidate count at answered_at="" fallback=""
    local -a unanswered=()
    while IFS=$'\t' read -r candidate fallback; do
      IFS=$'\t' read -r count at < <(retro_answers "$(session_transcript "$wt" "$candidate")")
      if (( ${count:-0} > 0 )); then
        last="$candidate" answers_before="$count" answered_at="${at:-$fallback}"
        break
      fi
      unanswered+=("$candidate")
    done < <(python3 - "$fstate" <<'PY' 2>/dev/null
import json, sys
runs = ((json.load(open(sys.argv[1])).get("retro") or {}).get("runs")) or []
for r in reversed([r for r in runs if isinstance(r, dict) and r.get("session")]):
    print("%s\t%s" % (r["session"], r.get("finished") or ""))
PY
)
    # Runs after it that never answered go: closing marks the last run done,
    # and that has to be the one resumed.
    if [[ -n "$last" ]]; then
      for candidate in "${unanswered[@]}"; do
        session_runs "$fstate" retro drop "$candidate"
      done
    fi
    # Since the time of its last answer, read from the conversation itself (the
    # run's end when the records carry no time): the run's fields move on a
    # pass that never answered, and one cut off has only its start, which
    # would count its own commits as news. The commits from the head it last
    # left (retro.head), when it recorded one.
    if [[ -n "$last" ]]; then
      # Main as it is: its commits a sync merged in are left out by it, and a
      # stale copy would list them as the branch's own.
      GIT_TERMINAL_PROMPT=0 timeout 20 git -C "$wt" fetch -q origin main 2>/dev/null || true
      since="$(retro_since "$wt" "$answered_at" \
        "$(state_get "$fstate" retro.head 2>/dev/null || true)")"
      # Nothing has run since — a "no" to the clean-up brought `done` back —
      # so a pass would only repeat itself, and is paid for. Offered, not held:
      # the person who wants back into the conversation says so.
      if [[ -z "$since" && -n "$answered_at" ]]; then
        local again
        ask "${BOLD}Nothing has run on '$slug' since its retrospective. Go back into it? [y/n] ${OFF}" again yn
        is_yes "$again" || return 0
      fi
    fi
  fi

  local terminal session done_file prompt
  terminal="$(term_render "$wt" 2>/dev/null || true)"
  # The project's config as sclaude reads it on this machine — the main
  # checkout's, with the choices `sclaude config` keeps outside git over it —
  # copied where the session reads.
  local config="$wt/.sclaude/local/feature/main-config.json"
  python3 "$LIB/core/config_menu.py" effective "$REPO/.sclaude/config.json" > "$config" 2>/dev/null \
    || cp "$REPO/.sclaude/config.json" "$config" 2>/dev/null || echo '{}' > "$config"
  # Where the feature's way left the process map, played as its page plays it
  # (process.py off): the map or the code is wrong there, and the
  # retrospective is the one session that looks back over the whole way.
  local map_off=""
  [[ -f "$fstate" ]] \
    && map_off="$(timeout 60 python3 "$LIB/flow/process.py" off "$fstate" 2>/dev/null || true)"
  # What reached sclaude since the feature started — an earlier
  # retrospective's fixes among them, so that this one does not propose them
  # again (retro_sclaude_since).
  local sclaude_since=""
  [[ -f "$fstate" ]] && sclaude_since="$(retro_sclaude_since "$(state_get "$fstate" created 2>/dev/null || true)")"
  session="${last:-$(new_session_id)}"
  done_file="${TMPDIR:-/tmp}/sclaude-retro-$slug.done"
  rm -f "$done_file"

  # The pull request's number, or nothing: a feature with no change of its own
  # (no_change.sh) has none, and render_prompt fills an empty <pr> with a dash.
  local pr_number="$pr" no_change=""
  [[ "$pr_number" == "null" ]] && pr_number=""
  [[ "$(state_get "$fstate" no_change 2>/dev/null || true)" == "true" ]] && no_change=1

  # The same values for both prompts: the rules on sclaude's checkout may have
  # changed since the first pass, and the second is given them as they are.
  local template=retro since_block=""
  if [[ -n "$last" ]]; then
    template=retro-again
    since_block="${since:-$RETRO_NOTHING_SINCE}"
  fi
  # What went to the feature's Telegram topic and came back
  # (keepawake/tg_journal.py), when anything did.
  local tg_log="$wt/.sclaude/local/feature/telegram-log.jsonl"
  [[ -s "$tg_log" ]] || tg_log=""
  # The person's own list of proposals declined at earlier retrospectives,
  # kept in the main checkout so it outlives every feature. The session reads
  # and writes a copy in its tree, where its file tools go without a question
  # (and which is not the live checkout when the product is sclaude itself);
  # what it added is carried back once it ends (retro_declined_back).
  local declined="$REPO/.sclaude/local/retro-declined.md"
  local declined_here="$wt/.sclaude/local/feature/retro-declined.md"
  retro_declined_in "$declined_here" "$declined"
  prompt="$(SCLAUDE_V_TERMINAL="${terminal:-}" \
    SCLAUDE_V_TELEGRAM_LOG="$tg_log" \
    SCLAUDE_B_SINCE="$since_block" \
    SCLAUDE_B_MAP_OFF="$map_off" \
    SCLAUDE_B_SCLAUDE_SINCE="$sclaude_since" \
    SCLAUDE_V_SCLAUDE_SINCE="${sclaude_since:+1}" \
    SCLAUDE_V_MAP_OFF="${map_off:+1}" \
    SCLAUDE_V_PR_NUMBER="$pr_number" \
    SCLAUDE_V_NO_CHANGE="$no_change" \
    SCLAUDE_V_TERMINAL_RAW="$(term_mirror "$wt")" \
    SCLAUDE_V_TRANSCRIPTS="$(transcripts_mirror "$wt")" \
    SCLAUDE_V_WORKTREE="$wt" \
    SCLAUDE_V_BRANCH="$(state_get "$fstate" branch 2>/dev/null || true)" \
    SCLAUDE_V_INSTRUMENTS="$INSTRUMENTS" \
    SCLAUDE_V_CONFIG="$config" \
    SCLAUDE_V_RETRO_DECLINED="$declined_here" \
    SCLAUDE_V_NOTHING_SAID="$RETRO_NOTHING_SAID" \
    render_prompt "$template" "$slug" "$pr" "$issue" "$wt")" || return 0

  echo ""
  echo "${BOLD}${BLUE}── $slug · $(phase_title retro), before the clean-up ──${OFF}"
  info "   opus / medium / plan · $wt"
  [[ -n "$last" ]] \
    && info "   the same conversation again, told what happened since its last turn"
  if [[ -n "$terminal" ]]; then
    info "   the terminal, as it was: $terminal"
  else
    info "   no terminal recording for this feature — it reads the state and the transcripts"
  fi
  info "   It closes by itself if it finds nothing to act on. SCLAUDE_RETRO=off skips it."
  echo ""

  # The rules first: a session refused here leaves no watcher and no open run.
  local -a guard=()
  local guard_out
  guard_out="$(review_guard_settings "$wt")" \
    || { warn "  The retrospective was not started: sclaude could not read its rules (see above)."; return 1; }
  mapfile -t guard <<< "$guard_out"
  # Past every reason not to start: the topic hears of a start that happens.
  ask_feed say "$(phase_line "$([[ -n "$last" ]] && echo resumed || echo started)" retro)"

  [[ -f "$fstate" ]] && session_runs "$fstate" retro open "$session"
  # The issue's summary was last written by the epilogue: the friction review
  # before this one and this conversation itself are only in the state until
  # the clean-up writes it again.
  SCLAUDE_SUMMARY_RUNNING=retro issue_sync "$wt"
  local project_before project_after
  project_before="$(git -C "$wt" rev-parse HEAD 2>/dev/null || true)"

  session_watch_start "" "$session" "$done_file" "$wt" retro "$RETRO_NOTHING_SAID"
  local before_instruments; before_instruments="$(instruments_state)"
  local -a which=(--session-id "$session")
  [[ -n "$last" ]] && which=(--resume "$session")
  # With the feature's own database, as a step's session has it
  # (dev_env_load): the retrospective may fix the product on its branch and
  # check the fix, and a check run without it reaches another database.
  ( cd "$wt" && dev_env_load "$wt" && claude_launch "${which[@]}" --model opus --effort medium \
      "${guard[@]}" \
      --permission-mode plan --add-dir "$INSTRUMENTS" \
      -n "$(session_label retro)/$slug" "$prompt" )
  session_watch_stop
  retro_declined_back "$declined_here" "$declined"
  # The live checkout moved on while it ran: what it published was brought in
  # (workshop_live_update), or another hand updated it.
  local instruments_moved=""
  [[ "$(instruments_state | cut -d' ' -f1)" != "${before_instruments%% *}" ]] && instruments_moved=1
  instruments_unchanged "$before_instruments" "retrospective" "$wt" || true
  # A resumed conversation has the first pass's answers already: this pass
  # ran only if it added one. One that did not — refused at the door, left at
  # once — is neither reported nor counted, and its run keeps its last end.
  local answered="" answers_after
  answers_after="$(retro_answers "$(session_transcript "$wt" "$session")" | cut -f1)"
  (( ${answers_after:-0} > answers_before )) && answered=1
  # The close always, for its line in the topic: the start was said.
  session_closed "$done_file" "$wt" "$session" "nothing to act on" "" retro \
    || { [[ -n "$answered" ]] && retro_report "$wt" "$session" "$answers_before"; } || true

  if [[ -f "$fstate" ]]; then
    if [[ -n "$answered" ]]; then
      session_runs "$fstate" retro finish "$session"
      # For cmd_done, which then stops short of the clean-up: sclaude's code
      # changed under the running bash. Only for a run recorded as done,
      # which the next `sclaude done` does not hold again.
      RETRO_INSTRUMENTS_CHANGED="$instruments_moved"
    elif [[ -z "$last" ]]; then
      session_runs "$fstate" retro drop "$session"
    fi
    # Written again as it ends: the "in progress" its start wrote would
    # otherwise stand until a clean-up that may not follow.
    issue_sync "$wt"
  fi

  # Deferred entries go to main by themselves (deferred_to_main): three lines
  # of log once sent a merged feature round the whole cycle again.
  [[ -n "$project_before" ]] && { deferred_to_main "$wt" "$project_before" || true; }
  # Where this pass left the branch, past deferred_to_main's own commit: the
  # next pass's commits start there.
  [[ -n "$answered" && -f "$fstate" ]] \
    && state_set "$fstate" retro.head "$(git -C "$wt" rev-parse HEAD 2>/dev/null || true)" 2>/dev/null

  # Whether the conversation changed the project's code. Kept in the state
  # rather than in a variable: a "no" to the clean-up, or a run cut off before
  # cmd_done got to it, brings `done` back later without a retrospective, and the
  # commits still need their pull request (retro_changed_code).
  project_after="$(git -C "$wt" rev-parse HEAD 2>/dev/null || true)"
  if [[ -f "$fstate" && -n "$project_before" && -n "$project_after" \
        && "$project_before" != "$project_after" ]]; then
    state_set "$fstate" retro.project_from "$project_before"
    state_set "$fstate" retro.project_to "$project_after"
  fi

  # What it changed in the product is the product's, and the branch above
  # carries it; what it changed in sclaude is said above.
  return 0
}

# The commits that reached sclaude's checkout since <day> (the feature's
# start), newest first, one line each, the newest RETRO_SINCE_COMMITS of them
# and the count of the rest. Nothing for none, or for no day.
#
#   retro_sclaude_since <YYYY-MM-DD>
retro_sclaude_since() {
  local day="$1" lines total
  [[ "$day" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || return 0
  lines="$(git -C "$INSTRUMENTS" log --since="$day 00:00" --format='- %h %ad %s' --date=short HEAD 2>/dev/null)" || return 0
  [[ -n "$lines" ]] || return 0
  total="$(wc -l <<< "$lines")"
  head -n "$RETRO_SINCE_COMMITS" <<< "$lines"
  (( total > RETRO_SINCE_COMMITS )) \
    && echo "- … and $((total - RETRO_SINCE_COMMITS)) older ones: git -C $INSTRUMENTS log --since=$day"
  return 0
}

# What has happened to a feature since <when>, the end of its retrospective's
# last turn, for the second pass (retro-again.md): every run of a step, a
# review, a sync or a friction review that started after it — the epilogue
# is left out, since every clean-up runs one; a rollback or a reopening shows
# as the steps that ran again — and the branch's own commits since, main's
# merged in left out. Nothing at all when nothing happened.
#
#   retro_since <wt> <when> [head]
#
# The commits from [head] when the repository still has it — exact, where a
# date misses what a merge with main brought in — and by their date otherwise.
retro_since() {
  local wt="$1" when="$2" head="${3:-}" state="$1/.sclaude/local/feature/state.json"
  [[ -n "$when" && -f "$state" ]] || return 0
  # A list that could not be read says so rather than coming out empty, which
  # would tell the person and the model that nothing ran.
  python3 - "$state" "$when" <<'PY' 2>/dev/null \
    || echo "- sclaude could not read what ran since from state.json: read it there yourself"
import json, sys
from datetime import datetime

state, when = json.load(open(sys.argv[1])), sys.argv[2]
since = datetime.fromisoformat(when)

lines = []

def walk(node, path):
    if not isinstance(node, dict):
        return
    if path in ("retro", "epilogue"):
        return
    for run in node.get("runs") or []:
        if not isinstance(run, dict):
            continue
        try:
            started = datetime.fromisoformat(run.get("started") or "")
            finished = datetime.fromisoformat(run["finished"]) if run.get("finished") else None
            how = "finished %s" % run["finished"] if finished else "not finished"
            if started > since:
                lines.append((started.timestamp(),
                              "- %s: a session started %s, %s" % (path, run["started"], how)))
            # A conversation entered again is one run with its first start:
            # one resumed since shows by its end.
            elif finished and finished > since:
                lines.append((finished.timestamp(), "- %s: a session started %s and resumed since, %s"
                              % (path, run["started"], how)))
        except (TypeError, ValueError):
            continue
    for key, value in node.items():
        if key != "runs" and isinstance(value, dict):
            walk(value, "%s.%s" % (path, key) if path else key)

walk(state, "")
for _, line in sorted(lines):
    print(line)
PY
  # --cherry-pick: step 3 rebases the retrospective's commits after a squash
  # merge, and the copies are not news.
  if [[ -n "$head" && "$head" != "null" ]] && git -C "$wt" cat-file -e "$head^{commit}" 2>/dev/null; then
    git -C "$wt" log --right-only --cherry-pick --no-merges \
      --format='- commit %h %s (%ci)' "$head...HEAD" --not origin/main 2>/dev/null
  else
    git -C "$wt" log --no-merges --since="@$(date -d "$when" +%s 2>/dev/null || echo 0)" \
      --format='- commit %h %s (%ci)' HEAD --not origin/main 2>/dev/null
  fi | awk -v cap="$RETRO_SINCE_COMMITS" 'NR <= cap { print } END { if (NR > cap) printf "- and %d more commits\n", NR - cap }'
}

# How many answers a conversation holds, and when it gave its last one (an
# ISO time, or nothing), in one read of a transcript that runs to megabytes:
# what a resumed pass is measured against. An answer is an `assistant`
# record, as session_started counts them.
#
#   retro_answers <transcript>   → <count><TAB><time>
retro_answers() {
  [[ -f "$1" ]] || { printf '0\t\n'; return 0; }
  python3 - "$1" <<'PY' 2>/dev/null || printf '0\t\n'
import json, sys
n, last = 0, ""
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        entry = json.loads(line)
    except ValueError:
        continue
    # An API error or a usage limit is written as an assistant record too.
    # Counted as session_end.py's answer() counts them, which reads from
    # here on for the pass's report (retro_report): a subagent's record
    # in the file is none.
    if isinstance(entry, dict) and entry.get("type") == "assistant" \
            and not entry.get("isApiErrorMessage") and not entry.get("isSidechain"):
        n += 1
        last = (entry.get("timestamp") or last).replace("Z", "+00:00")
print("%d\t%s" % (n, last))
PY
}

# The point the branch was put on main at its merge (branch_align_merged),
# while it is still under the branch's tip; nothing otherwise.
#
#   retro_aligned <wt>
retro_aligned() {
  local aligned
  aligned="$(state_get "$1/.sclaude/local/feature/state.json" aligned 2>/dev/null || true)"
  [[ -n "$aligned" && "$aligned" != null ]] \
    && git -C "$1" merge-base --is-ancestor "$aligned" HEAD 2>/dev/null && echo "$aligned"
  return 0
}

# Commits on the feature's branch that its merged pull request did not carry,
# when the retrospective made any — or nothing.
#
#   retro_changed_code <wt> <branch>  → their count, or nothing
#
# Only when the retrospective changed the code: a branch can carry other commits
# past the merge (an unpushed regression fix, say), and those are not
# what this sends back to step 3. Once the second pull request is merged, its
# head carries the commits and the count is nothing again.
#
# Counted from the merged pull request's head rather than from origin/main: a
# squash merge leaves every commit of the feature outside main, and all of them
# would count.
retro_changed_code() {
  local wt="$1" branch="$2" head n to
  [[ -n "$branch" ]] || return 0
  to="$(state_get "$wt/.sclaude/local/feature/state.json" retro.project_to 2>/dev/null || true)"
  [[ -n "$to" && "$to" != "null" ]] || return 0
  head="$(cd "$REPO" && merged_pr_head "$branch")"
  [[ -n "$head" ]] || return 0
  git -C "$wt" cat-file -e "$head^{commit}" 2>/dev/null \
    || git -C "$wt" fetch -q origin "$head" 2>/dev/null || return 0
  # Put on main's tip after the merge (branch_align_merged): counted from
  # there, or all of main since the branch left it would count.
  local aligned; aligned="$(retro_aligned "$wt")"
  if [[ -n "$aligned" ]] && ! git -C "$wt" merge-base --is-ancestor "$head" HEAD 2>/dev/null; then
    # Main merged in since (a sync) is not the retrospective's: what main
    # holds goes, and so does the merge that brought it.
    n="$(git -C "$wt" rev-list --count --no-merges "$aligned..HEAD" ^origin/main 2>/dev/null || true)"
    [[ "$n" =~ ^[1-9][0-9]*$ ]] && echo "$n"
    return 0
  fi
  n="$(git -C "$wt" rev-list --count "$head..HEAD" 2>/dev/null || true)"
  [[ "$n" =~ ^[1-9][0-9]*$ ]] && echo "$n"
  return 0
}

# The branch moved onto origin/main with only the commits past its merged
# pull request's head, before step 3 takes it again. A pull request squashed
# (or rebased) into main leaves its commits on the branch and out of main's
# history: merging main in before step 3 then met them in conflicts with
# their own squash, a sync session resolved those, and step 3 still cut the
# branch again from main by hand. A copy of the branch on origin still at
# the merged head holds nothing main lacks: it is deleted there first, so
# step 3 pushes the moved branch with no force. Left as it is — for that
# sync — when the head is unknown or already in main's history (a merge
# commit), when the branch took main in after the merge, when origin holds it
# past that head or does not answer, with changes not committed, or when the
# move stops on a conflict.
#
#   retro_move_past <wt>
retro_move_past() {
  local wt="$1" branch head n rc=0 gone=""
  branch="$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  [[ -n "$branch" && "$branch" != "HEAD" && "$branch" != "main" ]] || return 0
  head="$(cd "$REPO" && merged_pr_head "$branch")"
  [[ -n "$head" ]] || return 0
  git -C "$wt" fetch -q origin main 2>/dev/null || true
  git -C "$wt" merge-base --is-ancestor "$head" HEAD 2>/dev/null || return 0
  git -C "$wt" merge-base --is-ancestor "$head" origin/main 2>/dev/null && return 0
  # Main merged in after the merge (a sync, a regression's fix): replaying
  # it would flatten what that merge resolved — the sync before step 3 does it.
  [[ -z "$(git -C "$wt" rev-list --merges "$head..HEAD" 2>/dev/null)" ]] || return 0
  n="$(git -C "$wt" rev-list --count "$head..HEAD" 2>/dev/null || echo 0)"
  [[ "$n" =~ ^[1-9][0-9]*$ ]] || return 0
  [[ -z "$(git -C "$wt" status --porcelain --untracked-files=no 2>/dev/null)" ]] || return 0
  # The branch on origin: absent is the way clear; at the merged head it
  # holds nothing main lacks and goes now rather than at the clean-up, so
  # step 3 pushes the moved branch with no force; anything past that head, or
  # no answer from origin, leaves the branch as it is.
  origin_copy_at_head "$wt" "$branch" "$head" || rc=$?
  case "$rc" in
    1) gone=1 ;;
    2) return 0 ;;
  esac
  if [[ -n "$gone" ]] && ! git -C "$wt" push -q --no-verify origin --delete "$branch" >/dev/null 2>&1; then
    return 0
  fi
  local orig; orig="$(git -C "$wt" rev-parse HEAD 2>/dev/null)"
  if git -C "$wt" rebase -q --onto origin/main "$head" >/dev/null 2>&1; then
    # Step 3 is told by this, not by guessing from the history (retro_pr_range).
    state_set "$wt/.sclaude/local/feature/state.json" retro.moved "$(git -C "$wt" rev-parse origin/main)" 2>/dev/null || true
    # Off the parts of a split feature, as branch_align_merged moves it.
    state_get "$wt/.sclaude/local/feature/state.json" aligned_off >/dev/null \
      || state_set "$wt/.sclaude/local/feature/state.json" aligned_off "$head" 2>/dev/null || true
    info "  branch: its $n commit(s) past the merged pull request now stand on origin/main"
  else
    if rebase_back "$wt" "$branch" "$orig"; then
      info "  branch: its commits past the merged pull request do not move onto origin/main cleanly; main is merged in before step 3"
    else
      warn "  branch: moving its commits onto origin/main stopped, and $branch could not be put back at ${orig:0:8}: look at git status in $wt before step 3"
    fi
  fi
  return 0
}

# Back at work, so back in progress on the board: from Done only — a column
# a person moved the issue to themselves stays (issue_move_status moves only
# from the column it names). Left in Done, the issue said the feature was
# finished through a whole second round of pull request and review, until
# the preview moved it on to QA. For both ways the retrospective sends a
# feature back to step 3 (retro_reopen, and `sclaude done` for a feature that
# had no change of its own).
#
#   retro_board_back <issue>
retro_board_back() {
  [[ -n "${QA_DONE:-}" && -n "${PROGRESS_TO:-}" ]] || return 0
  issue_move_status "$1" "$QA_DONE" "$PROGRESS_TO"
}

# Puts the feature back on step 3, so the commits go out the way the feature's
# own did: step 3 opens their pull request, step 4 takes the automatic review's
# findings, and the preview, QA and the merge follow as after any review.
#
#   retro_reopen <wt> <merged pr> <slug>
#
# The marks are the ones a production rollback writes (regression.sh). The
# branch's merged pull request still answers for it: `reopened` keeps run_step
# from closing step 3 on it at once, and `reopened_pr` keeps after_step from
# taking its number for the new one. The preview verdict goes too: it was given
# on code without these commits.
retro_reopen() {
  local wt="$1" old="$2" slug="$3" state="$1/.sclaude/local/feature/state.json"
  [[ -f "$state" ]] || return 1
  state_set "$state" retro.moved null 2>/dev/null || true
  retro_move_past "$wt"
  step_rewind_to "$wt" pr pr review
  state_set "$state" reopened pr 2>/dev/null || true
  state_set "$state" reopened_by retro 2>/dev/null || true
  [[ -n "$old" && "$old" != "null" ]] \
    && state_set "$state" reopened_pr "$old" 2>/dev/null || true
  state_set "$state" regression.preview.status null 2>/dev/null || true
  # The hand-off was the merged pull request's: the new one is not handed over
  # until its own QA, and sync_gate would take it "back" at once.
  state_set "$state" handoff null 2>/dev/null || true
  # Fresh conversations for both steps. A closed step keeps its session's id,
  # and run_step resumes whatever id it finds: once step 3 reopened
  # the conversation that had opened the first pull request three days before, with no word of
  # the new commits, and it sat waiting for input. The runs stay, and so do
  # their rows in the issue.
  state_set "$state" steps.pr.session null 2>/dev/null || true
  state_set "$state" steps.review.session null 2>/dev/null || true
  # QA said yes to the merged pull request, and the watch on that answer is
  # spent: the new one is put to QA again, and watch_start arms a fresh watch
  # then. Left armed, it read the board moving the issue back to In progress —
  # on its reopening, or on the new pull request linking it — as QA handing the
  # feature back, and the cycle would have gone round the review once more with
  # sclaude's own status comments for QA's notes.
  watch_stop "$slug"
  local issue; issue="$(state_get "$state" issue 2>/dev/null || true)"
  issue_hold_open "$issue"
  retro_board_back "$issue"
  issue_sync "$wt"
  return 0
}

# Which commits the second pull request carries, as step 3 is told it, by
# where the branch stands: moved onto main's tip, as retro_move_past wrote
# down (retro.moved) — never guessed from the history, which cannot tell a
# moved branch from one that never held the head; still holding the merged
# head, with a rebase asked for when main squashed it in; or carrying a merge
# past the head, which a rebase would flatten, so none is asked for and the
# commits are read by first parent. A head not here is fetched, as
# retro_changed_code does; one that cannot be had (gh, the network) is named
# by its place, and the rebase sentence stays — unless the branch was put on
# main at the merge (`aligned`), which is told as such, with no rebase.
#
#   retro_pr_range <wt> <merged pr>
retro_pr_range() {
  local wt="$1" old="$2" state="$1/.sclaude/local/feature/state.json" mh short="<head of #$2>" here=""
  mh="$(cd "$REPO" && merged_pr_head "$(state_get "$state" branch)")"
  [[ -n "$mh" ]] && { git -C "$wt" cat-file -e "$mh^{commit}" 2>/dev/null \
                      || git -C "$wt" fetch -q origin "$mh" 2>/dev/null; } && here=1
  # Put on main's tip at the merge (branch_align_merged): the commits after
  # that point, which main holds, whatever main did since.
  local aligned; aligned="$(retro_aligned "$wt")"
  if [[ -n "$aligned" && -z "$(state_get "$state" retro.moved 2>/dev/null || true)" ]] \
     && { [[ -z "$here" ]] || ! git -C "$wt" merge-base --is-ancestor "$mh" HEAD 2>/dev/null; }; then
    printf '%s' "It carries only the commits made after the branch was put on main once #$old was merged: \`git log --no-merges $(git -C "$wt" rev-parse --short "$aligned")..HEAD ^origin/main\`. Do not rebase it: the pull request's diff against \`main\` is what they change."
    return 0
  fi
  # Moved: as written down, or plainly so — the head gone from the branch and
  # main's tip on it (a rebase step 3 itself made, before a restart).
  if [[ -n "$(state_get "$state" retro.moved 2>/dev/null || true)" ]] \
     || { [[ -n "$here" ]] && ! git -C "$wt" merge-base --is-ancestor "$mh" HEAD 2>/dev/null \
          && git -C "$wt" merge-base --is-ancestor origin/main HEAD 2>/dev/null; }; then
    printf '%s' "It carries only the commits #$old did not, already moved onto \`origin/main\`: \`git log origin/main..HEAD\`."
    return 0
  fi
  if [[ -n "$here" ]]; then
    short="$(git -C "$wt" rev-parse --short "$mh")"
    if [[ -n "$(git -C "$wt" rev-list --merges "$mh..HEAD" 2>/dev/null)" ]]; then
      printf '%s' "It carries only the commits #$old did not: \`git log --first-parent --no-merges $short..HEAD\`. The branch took main in after #$old was merged: do not rebase it, which would undo what that merge resolved; the pull request's diff against \`main\` is what it changes."
      return 0
    fi
  fi
  printf '%s' "It carries only the commits #$old did not: \`git log $short..HEAD\`. When \`origin/main..HEAD\` shows more than those (#$old was squash-merged), rebase them onto \`origin/main\` first, so the pull request holds nothing that is already merged."
}

# The paragraph step 3 is given when retro_reopen sent the feature back to it,
# or nothing.
#
#   retro_pr_block <wt>
retro_pr_block() {
  local state="$1/.sclaude/local/feature/state.json" old
  [[ "$(state_get "$state" reopened_by 2>/dev/null || true)" == "retro" ]] || return 0
  old="$(state_get "$state" reopened_pr 2>/dev/null || true)"
  [[ -n "$old" && "$old" != "null" ]] || return 0
  cat <<EOF
**This is a second pull request for the feature.** PR #$old carried it and is merged. Since then the retrospective over the feature committed more on this branch, and sclaude sent the feature back to this step for them. A merged pull request cannot be reopened, so open a new one from this branch.

- $(retro_pr_range "$1" "$old")
- Its description says what these commits change and why, and names #$old as the pull request the feature shipped in. The acceptance criteria are the feature's and were checked on #$old: list only those these commits touch, and if they touch none, say so in place of the list.
- The manuals and the regression test question are about these commits only.
EOF
}

# What the retrospective said, printed in this terminal once the person has left
# it: claude's screen goes with the process, and the report is the one record
# of the retrospective a reader of this terminal has. The report ends the
# pass's first turn; when the conversation went on after it, its last message
# follows, since that is where what was decided is. A pass that resumed an
# earlier conversation begins after that conversation's answers (the third
# argument, retro_answers' count before it ran): its first turn is read from
# there, or the report printed would be the first pass's.
#
#   retro_report <wt> <session> [answers before]
retro_report() {
  local transcript report last before="${3:-0}" pass=""
  [[ "$before" =~ ^[0-9]+$ ]] || before=0
  (( before > 0 )) && pass=", this pass,"
  transcript="$(session_transcript "$1" "$2")"
  last="$(python3 "$LIB/cycle/session_end.py" last "$transcript" 2>/dev/null || true)"
  report="$(python3 "$LIB/cycle/session_end.py" first "$transcript" "$before" 2>/dev/null || true)"
  [[ -n "$report" ]] || report="$last"
  [[ -n "$report" ]] || return 0
  echo ""
  # The heading says where the report is: the report itself is printed with
  # an indent, which the feed does not take, and a heading ending in ":"
  # reached the phone with nothing after it.
  say "${BOLD}The retrospective's report${pass} is on the terminal, below.${OFF}"
  echo ""
  printf '%s\n' "$report" | sed 's/^/  /'
  if [[ -n "$last" && "$last" != "$report" ]]; then
    echo ""
    say "${BOLD}And its last message, after the conversation, below it.${OFF}"
    echo ""
    printf '%s\n' "$last" | sed 's/^/  /'
  fi
  echo ""
}
