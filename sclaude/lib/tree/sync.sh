#!/usr/bin/env bash
#
# The sync with main: step 5 of the cycle the menu shows (cycle_number), run
# only when the feature's branch would not merge.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# A reviewed branch whose pull request conflicts with main went on to the
# preview, to QA and to the merge as if nothing were wrong, and then waited
# there: merge_offer said "it conflicts with main — resolve them and push",
# and merge_wait went on asking GitHub every half minute for hours, for a
# merge nobody could make. The conflict is known long before that, and for
# nothing: `git merge-tree` merges in memory and names the files, with no
# session and no GitHub. So remind_prod asks it before the preview (QA looks
# at the code that will merge, not at the branch alone), again after QA's yes
# and before the hand-off for the merge, and merge_wait asks it while it
# waits — main moves while QA works. On a conflict a session merges main into the branch and pushes,
# and the preview, its regression and QA run again on what it pushed.
#
# A conflict in the deferred logs alone needs no session: they are logs of
# rows (deferred.sh), and their merge is the rows of both sides, which
# sclaude writes itself.

# How often merge_wait looks whether main has moved into a conflict, in
# seconds: a fetch, so not every poll of the merge; overridable and validated
# as MERGE_POLL is.
SYNC_POLL="${SYNC_POLL:-120}"
[[ "$SYNC_POLL" =~ ^[1-9][0-9]*$ ]] || SYNC_POLL=120

# The sync session's model and effort. Its rules are the review step's
# (step_settings review below), its model is not: merging main in and
# resolving the conflicts keeps both sides' intent, a narrower job than a
# review round's, and sonnet does it at a fraction of opus's cost.
SYNC_MODEL="sonnet"
SYNC_EFFORT="medium"

# The branch the tree is on; 1, and nothing printed, when HEAD is detached.
# What the sync merges in: main, or — when the accepted parts of a feature
# become one branch (parts_join → parts_merge_in in parts.sh) — the
# feature's common branch, merged into the last part, set as locals around
# the call: bash hands them to every function the caller calls. SYNC_FROM
# names it; SYNC_REF, when set, is the revision itself (the feature's
# branch as GitHub has it, else as this tree does), and is not fetched. The sync session's path reads it through sync_source.
SYNC_FROM="${SYNC_FROM:-main}"
SYNC_REF="${SYNC_REF:-}"

sync_source() { printf '%s\n' "${SYNC_REF:-origin/$SYNC_FROM}"; }

sync_branch_name() {
  local b
  b="$(git -C "$1" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  [[ -n "$b" && "$b" != "HEAD" ]] || return 1
  printf '%s\n' "$b"
}

# Whether a merge is under way in the tree (MERGE_HEAD).
merge_under_way() {
  [[ -n "$(git -C "$1" rev-parse -q --verify MERGE_HEAD 2>/dev/null)" ]]
}

# Whether a rebase is under way in the tree: one stopped on a conflict, or
# broken off, that nobody finished or backed out.
rebase_under_way() {
  local d
  for d in rebase-merge rebase-apply; do
    [[ -d "$(git -C "$1" rev-parse --path-format=absolute --git-path "$d" 2>/dev/null)" ]] && return 0
  done
  return 1
}

# A rebase that did not go through, backed out: the branch put back where it
# stood. `rebase --abort` can fail (a lock another git process holds, a run
# broken off mid-way); then, while the rebase is still under way, the branch
# is reset to its old head first and the rebase dropped only once that worked
# — dropped first, a failed reset would leave a detached, conflicted tree with
# nothing to say a rebase was under way. A rebase that never started (git
# refused it: uncommitted work) has nothing to undo, and the tree is left as
# it is. Fails when the branch is not back, for the caller to say so rather
# than to report the move as backed out.
#
#   rebase_back <wt> <branch> <old head>
rebase_back() {
  local wt="$1" branch="$2" orig="$3"
  if rebase_under_way "$wt" && ! git -C "$wt" rebase --abort >/dev/null 2>&1; then
    git -C "$wt" checkout -q -f -B "$branch" "$orig" >/dev/null 2>&1 \
      && git -C "$wt" rebase --quit >/dev/null 2>&1
  fi
  [[ "$(git -C "$wt" symbolic-ref -q HEAD 2>/dev/null)" == "refs/heads/$branch" \
     && "$(git -C "$wt" rev-parse HEAD 2>/dev/null)" == "$orig" ]] && ! rebase_under_way "$wt"
}

# Whether the tree holds no uncommitted change to a tracked file.
tree_clean() {
  [[ -z "$(git -C "$1" status --porcelain --untracked-files=no 2>/dev/null)" ]]
}

# Where origin has the tree's branch, as last fetched or pushed; nothing when
# it does not have it.
sync_origin_tip() {
  local b
  b="$(sync_branch_name "$1")" || return 0
  git -C "$1" rev-parse -q --verify "refs/remotes/origin/$b" 2>/dev/null || true
}

# A sync left open, closed: its conflict went another way, and the menu stops
# showing it.
#
#   sync_close_open <state>
sync_close_open() {
  sync_broken_off "$1" || return 0
  session_runs "$1" sync close
}

# Fetches origin's main (SYNC_FROM) and, when origin has it, the tree's
# branch: what merge_conflicts asks about. 1 when main could not be fetched.
sync_fetch() {
  local branch
  [[ -n "$SYNC_REF" ]] || git -C "$1" fetch -q origin "$SYNC_FROM" 2>/dev/null || return 1
  branch="$(sync_branch_name "$1")" \
    && { git -C "$1" fetch -q origin "$branch" 2>/dev/null || true; }
  return 0
}

# What merging origin/main into the branch would leave in conflict, without
# merging anything: the paths, one a line.
#
# The branch is its tip on origin when origin has it: that is what the pull
# request merges. GitHub's "Update branch" or its conflict editor moves only
# that one, and a merge made here and not pushed is not in it yet — counted
# as clean, it sent unpushed code to the preview and a conflicting pull
# request to the merge wait. A branch origin does not have (before step 3)
# is the tree's HEAD. Commits here that origin's tip lacks are asked about
# too: whoever merges main here merges them, and a tip that merges cleanly
# said nothing of theirs. A caller that has just fetched passes `nofetch`.
#
#   merge_conflicts <wt> [nofetch]   → 0 merges cleanly, 1 conflicts (paths
#                                      printed), 2 cannot tell (no network, a
#                                      git without merge-tree --write-tree,
#                                      which came in 2.38)
merge_conflicts() {
  local wt="$1" tip=HEAD branch rc=0
  branch="$(sync_branch_name "$wt")" || branch=""
  if [[ "${2:-}" != nofetch ]]; then
    sync_fetch "$wt" || return 2
  fi
  [[ -n "$branch" ]] && git -C "$wt" rev-parse -q --verify "refs/remotes/origin/$branch" >/dev/null \
    && tip="refs/remotes/origin/$branch"
  merge_conflicts_at "$wt" "$tip" || rc=$?
  if [[ "$rc" -eq 0 && "$tip" != HEAD ]] \
     && ! git -C "$wt" merge-base --is-ancestor HEAD "$tip" 2>/dev/null; then
    merge_conflicts_at "$wt" HEAD || rc=$?
  fi
  return "$rc"
}

# The same for one revision, with nothing fetched.
#
#   merge_conflicts_at <wt> <rev>
merge_conflicts_at() {
  local out rc=0
  out="$(git -C "$1" merge-tree --write-tree --name-only --no-messages "$2" "$(sync_source)" 2>/dev/null)" || rc=$?
  case "$rc" in
    0) return 0 ;;
    # The first line is the tree it would write; the paths follow.
    1) printf '%s\n' "$out" | tail -n +2 | grep -v '^$'; return 1 ;;
    *) return 2 ;;
  esac
}

# Whether what a merge would put on main builds: the pull request's tip
# merged with origin/main, checked in a throwaway worktree with the merged
# tree's `regression.manual` parts — absent, its `local` list without the
# browser's (`e2e`, `smoke`).
#
# GitHub calls a pull request clean when its merge has no textual conflict,
# and nothing else looks: under `review: local` no Actions run, and the
# branch's own regression ran before main moved. A rename on main that the
# branch still calls passes all of that and leaves main unbuildable. Asked
# only when main has commits the tip lacks — otherwise the tip is what merges,
# and its own regression read it — and that touch more than `.sclaude/`
# (`.sclaude/config.json` counts as more). A verdict is kept per tip and main, so the
# merge wait's polls do not build the same pair again.
#
#   merge_build_check <wt>   → 0 builds, or nothing to check; 1 red, the
#                              failing part on stdout; 2 cannot tell (no
#                              network, no part to run, the merge or the
#                              worktree would not go)
# The verdict per pair, in the feature's folder. Named anew when what the
# check reads changed (the merged tree's config, not the main checkout's): a
# verdict cached by the old reader would answer for its pair unbuilt.
MERGE_VERDICT=merge-verdict

merge_build_check() {
  local wt="$1" tip main parts part cmd tmp log cache rc=0 failed=""
  local c_tip c_main c_rc c_failed
  [[ -n "$wt" ]] || return 2
  sync_fetch "$wt" || return 2
  read -r tip main < <(merge_check_pair "$wt")
  [[ -n "$tip" && -n "$main" ]] || return 2
  git -C "$wt" merge-base --is-ancestor "$main" "$tip" 2>/dev/null && return 0
  # main moved by sclaude's own records alone — deferred friction, team rules
  # under .sclaude/, which the friction reviews push past the pull request —
  # changes nothing a build reads: the branch's green stands for the merge.
  # The config is the exception, its parts and commands being the checks.
  local base
  base="$(git -C "$wt" merge-base "$main" "$tip" 2>/dev/null)"
  if [[ -n "$base" ]] \
     && git -C "$wt" diff --quiet "$base" "$main" -- . ':(exclude).sclaude' 2>/dev/null \
     && git -C "$wt" diff --quiet "$base" "$main" -- .sclaude/config.json 2>/dev/null; then
    return 0
  fi

  cache="$wt/.sclaude/local/feature/$MERGE_VERDICT"
  log="$wt/.sclaude/local/feature/merge-check.log"
  mkdir -p "$(dirname "$cache")" 2>/dev/null || return 2
  if [[ -f "$cache" ]] && read -r c_tip c_main c_rc c_failed < "$cache" \
     && [[ "$c_tip" == "$tip" && "$c_main" == "$main" ]]; then
    [[ "$c_rc" -eq 1 ]] && printf '%s\n' "$c_failed"
    return "$c_rc"
  fi

  # Outside the feature's tree, where its own lint and typecheck would read
  # it; one fixed path per feature, so a check cut short is cleared by the next.
  tmp="${TMPDIR:-/tmp}/sclaude-merge-check-$(basename "$wt")"
  git -C "$wt" worktree remove --force "$tmp" >/dev/null 2>&1 || true
  rm -rf "$tmp"
  if ! git -C "$wt" worktree add -q --detach "$tmp" "$tip" >/dev/null 2>&1 \
     || ! git -C "$tmp" -c user.name=sclaude -c user.email=sclaude@localhost \
            merge -q --no-edit origin/main >/dev/null 2>&1; then
    git -C "$wt" worktree remove --force "$tmp" >/dev/null 2>&1 || rm -rf "$tmp"
    return 2
  fi
  # The parts and their commands as the merge has them, not as the main
  # checkout does (project_config): this tree is what main will be, and a
  # pull request that changes how the project is checked — a part dropped,
  # a command rewritten — is checked the way it will be after the merge.
  # Read main first, a part the pull request had removed ran on a tree it
  # no longer fitted, and its red held the merge back.
  parts="$(REPO="$tmp" project_regression_parts manual "$tmp")"
  # No `manual` list: the `local` one, as the config's README says, less the
  # parts that drive a browser — no dev server is brought up for this tree.
  if [[ -z "$parts" ]]; then
    parts="$(REPO="$tmp" project_regression_parts local "$tmp")"
    parts="$(printf '%s\n' $parts | grep -vxE 'e2e|smoke' | tr '\n' ' ')"
    parts="${parts% }"
  fi
  if [[ -z "$parts" ]]; then
    git -C "$wt" worktree remove --force "$tmp" >/dev/null 2>&1 || rm -rf "$tmp"
    return 2
  fi
  info "  Building the PR's ${tip:0:7} merged with main ${main:0:7}: $parts." >&2
  link_env "$tmp" >/dev/null 2>&1
  link_node_modules "$tmp" >/dev/null 2>&1
  log_new "$wt" merge-check.log merge-check
  for part in $parts; do
    cmd="$(REPO="$tmp" regression_command "$part" "" "$tmp")" || { rc=2; break; }
    printf '\n=== %s ===\n$ %s\n\n' "$part" "$cmd" >> "$log"
    if ! ( cd "$tmp" && eval "$cmd" ) >> "$log" 2>&1 < /dev/null; then
      rc=1; failed="$part"; break
    fi
  done
  git -C "$wt" worktree remove --force "$tmp" >/dev/null 2>&1 || rm -rf "$tmp"
  # A check cut short is entered too: the log name now points at it.
  log_end "$wt" merge-check.log "$(case "$rc" in 0) echo passed ;; 1) echo failed ;; *) echo unrunnable ;; esac)" "$parts"
  [[ "$rc" -eq 2 ]] || printf '%s %s %s %s\n' "$tip" "$main" "$rc" "$failed" > "$cache"
  [[ "$rc" -eq 1 ]] && printf '%s\n' "$failed"
  return "$rc"
}

# The pair merge_build_check judges, as this tree last fetched it: the
# branch's tip on origin (HEAD when it has none there) and origin/main.
#
#   merge_check_pair <wt>   → "<tip> <main>"
merge_check_pair() {
  local wt="$1" tip=HEAD branch
  [[ -n "$wt" ]] || { echo; return 0; }
  branch="$(sync_branch_name "$wt")" \
    && git -C "$wt" rev-parse -q --verify "refs/remotes/origin/$branch" >/dev/null \
    && tip="refs/remotes/origin/$branch"
  printf '%s %s\n' "$(git -C "$wt" rev-parse "$tip" 2>/dev/null)" \
    "$(git -C "$wt" rev-parse origin/main 2>/dev/null)"
}

# The part merge_build_check found red for the pair as it stands now, or
# nothing: read from its verdict, nothing built.
#
#   merge_check_red <wt>
merge_check_red() {
  local wt="$1" c_tip c_main c_rc c_failed
  [[ -n "$wt" ]] || return 0
  # stderr first: redirections apply left to right, and a missing verdict
  # (no check made yet) is no news to print.
  read -r c_tip c_main c_rc c_failed 2>/dev/null < "$wt/.sclaude/local/feature/$MERGE_VERDICT" \
    || return 0
  [[ "$c_rc" == 1 && "$c_tip $c_main" == "$(merge_check_pair "$wt")" ]] && printf '%s\n' "$c_failed"
  return 0
}

# Whether every path given is a file of the branch under the deferred folders
# — as DEFERRED_PATHSPECS in deferred.sh names them, matched by git itself, so
# the two cannot drift apart.
#
#   sync_deferred_only <wt> <path>...
sync_deferred_only() {
  local wt="$1" f logs
  shift
  [[ $# -gt 0 ]] || return 1
  logs="$(git -C "$wt" ls-files -- "${DEFERRED_PATHSPECS[@]}" 2>/dev/null)" || return 1
  for f in "$@"; do
    grep -qxF -- "$f" <<< "$logs" || return 1
  done
}

# Whether the tree's branch and its tip on origin have each commits the other
# lacks.
sync_diverged() {
  local wt="$1" remote
  remote="$(sync_origin_tip "$wt")"
  [[ -n "$remote" ]] || return 1
  ! git -C "$wt" merge-base --is-ancestor "$remote" HEAD 2>/dev/null \
    && ! git -C "$wt" merge-base --is-ancestor HEAD "$remote" 2>/dev/null
}

# A merge with main made here and committed, but not pushed: the pull request
# lacks only the push. Pushed then, as a session would have.
#
#   sync_push_pending <wt>   → 0 pushed, 1 nothing of the kind, 2 the push failed
sync_push_pending() {
  local wt="$1" branch remote
  branch="$(sync_branch_name "$wt")" && [[ "$branch" != "main" ]] || return 1
  remote="$(sync_origin_tip "$wt")"
  [[ -n "$remote" && "$(git -C "$wt" rev-parse HEAD)" != "$remote" ]] || return 1
  git -C "$wt" merge-base --is-ancestor "$remote" HEAD 2>/dev/null || return 1
  # And main is in it: the unpushed work is the merge with main, not some
  # other session's commits that happen to merge cleanly.
  git -C "$wt" merge-base --is-ancestor "$(sync_source)" HEAD 2>/dev/null || return 1
  ! merge_under_way "$wt" && tree_clean "$wt" || return 1
  merge_conflicts_at "$wt" HEAD >/dev/null || return 1
  # The push's words are kept: the product's pre-push hook runs here, and a
  # failure said without what it found leaves nothing to go on.
  local push_out
  if ! push_out="$(GIT_TERMINAL_PROMPT=0 git -C "$wt" push -q origin "$branch" 2>&1)"; then
    warn "  $SYNC_FROM is merged into $branch here, but the push failed. Push it by hand:"
    warn "    git -C $wt push origin $branch"
    [[ -z "$push_out" ]] || warn "$(tail -n 12 <<< "$push_out" | sed 's/^/     /')"
    return 2
  fi
  return 0
}

# The branch brought up to its own tip on origin, when that is ahead and the
# tree is clean: a branch updated on GitHub is merged from there, and a sync
# pushed from behind it would be refused.
sync_catch_up() {
  local wt="$1" remote
  remote="$(sync_origin_tip "$wt")"
  [[ -n "$remote" ]] && tree_clean "$wt" && ! merge_under_way "$wt" || return 0
  git -C "$wt" merge-base --is-ancestor HEAD "$remote" 2>/dev/null || return 0
  git -C "$wt" merge -q --ff-only "$remote" >/dev/null 2>&1 || true
}

# Merges origin/main into the branch when only the deferred logs conflict:
# main's rows of each, then the rows the branch added since the two parted
# (deferred_minus of the merge base) less the rows main added since then —
# deferred_to_main sends a branch's rows to main, and they would come twice.
# Not the branch's whole copy: rows it took from main at an earlier merge and
# main has since removed — the monthly review removes what it decided — would
# come back. Nor less all of main's copy: a row the branch repeats on purpose
# (the monthly review counts the repeats) would cancel against the one both
# sides had. Committed, and pushed when origin has the branch —
# one not pushed yet stays local, as a session leaves it. Past hooks, as
# deferred_to_main's push is: the logs are all it resolves, and the rest is
# main's, which passed its own. On any trouble before the commit the merge is
# called off and the tree left as it was.
#
#   sync_deferred <wt> <path>...   → 0 merged (and pushed), 1 not done,
#                                    2 merged here, but the push failed
sync_deferred() {
  local wt="$1" f tmp branch failed=""
  shift
  branch="$(sync_branch_name "$wt")" && [[ "$branch" != "main" ]] || return 1
  tree_clean "$wt" || return 1
  # --no-commit, so that the merge is committed below and only there, after
  # the logs: it stops on their conflicts anyway.
  git -C "$wt" merge -q --no-ff --no-commit "$(sync_source)" >/dev/null 2>&1
  merge_under_way "$wt" || return 1
  tmp="$(mktemp -d)"
  for f in "$@"; do
    # Both sides must have the file: a log one side deleted is a decision,
    # not rows to add up.
    if ! git -C "$wt" show ":3:$f" > "$tmp/main" 2>/dev/null \
       || ! git -C "$wt" show ":2:$f" > "$tmp/branch" 2>/dev/null; then
      failed=1; break
    fi
    # No base: the file came on both sides since, and all of the branch's
    # rows are its own.
    git -C "$wt" show ":1:$f" > "$tmp/base" 2>/dev/null || : > "$tmp/base"
    deferred_minus "$tmp/base" "$tmp/branch" > "$tmp/added" \
      && deferred_minus "$tmp/base" "$tmp/main" > "$tmp/theirs" \
      && deferred_minus "$tmp/theirs" "$tmp/added" > "$tmp/own" \
      && awk '{ print }' "$tmp/main" "$tmp/own" > "$wt/$f" && git -C "$wt" add -- "$f" \
      || { failed=1; break; }
  done
  rm -rf "$tmp"
  if [[ -n "$failed" || -n "$(git -C "$wt" diff --name-only --diff-filter=U 2>/dev/null)" ]] \
     || ! git -C "$wt" commit -q --no-edit --no-verify >/dev/null 2>&1; then
    git -C "$wt" merge --abort >/dev/null 2>&1 || true
    return 1
  fi
  [[ -n "$(sync_origin_tip "$wt")" ]] || return 0
  local push_out
  if ! push_out="$(GIT_TERMINAL_PROMPT=0 git -C "$wt" push -q --no-verify origin "$branch" 2>&1)"; then
    warn "  $SYNC_FROM is merged into $branch here, but the push failed. Push it by hand:"
    warn "    git -C $wt push origin $branch"
    [[ -z "$push_out" ]] || warn "$(tail -n 12 <<< "$push_out" | sed 's/^/     /')"
    return 2
  fi
  return 0
}

# The files where a merge the sync session made left conflict markers: a
# merge on the branch's own line since <before> — where the branch stood
# when the session was launched — whose file holds more marker lines than
# either of its parents, and HEAD still more than they. Counted, not matched: a file with such lines of its
# own (a test fixture, a page about conflicts) has them on a side too.
# Decided with the user: only the session's own merges are looked at —
# markers it committed, refused, and then buried under a later clean merge
# by a session after it, or let through by the next run once the branch
# merges cleanly (the refusal named the files), are left to the review.
#
#   sync_marked <wt> <before>   → one file a line
sync_marked() {
  local wt="$1" before="$2" c f
  [[ -n "$before" ]] || return 0
  for c in $(git -C "$wt" rev-list --first-parent --merges "$before..HEAD" 2>/dev/null); do
    while IFS= read -r -d '' f; do
      local made one two
      # Only a merge that made marker lines of its own — more than either
      # parent had — is looked at; lines added after it count at HEAD too.
      made="$(sync_marker_count "$wt" "$c:$f")"
      [[ "$made" -gt 0 ]] || continue
      one="$(sync_marker_count "$wt" "$c^1:$f")"; two="$(sync_marker_count "$wt" "$c^2:$f")"
      (( made > one && made > two )) || continue
      # Any of them left at HEAD — half a conflict resolved is still one.
      local side=$(( one > two ? one : two ))
      (( $(sync_marker_count "$wt" "HEAD:$f") > side )) && printf '%s\n' "$f"
    done < <(git -C "$wt" diff --name-only -z "$c^1" "$c" 2>/dev/null)
  done | LC_ALL=C sort -u
}

# How many conflict-marker lines a file holds, as <rev>:<path> names it.
sync_marker_count() {
  git -C "$1" show "$2" 2>/dev/null | grep -cE '^(<<<<<<<|>>>>>>>) ' || true
}

# Whether the branch is in the shape a sync leaves it: no merge under way, no
# change left uncommitted, no conflict markers committed, merging cleanly
# with origin/main, and pushed — when
# origin has the branch at all: one not pushed yet (cmd_sync before step 3)
# stays local.
#
#   sync_settled <wt> [before]   (before: where the session found the branch,
#                                 for sync_marked)
#
# A check that cannot be made (no network) does not count against it, as in
# sync_with_main: the push the session made moved origin's ref here already.
sync_settled() {
  local wt="$1" rc=0 remote
  sync_branch_name "$wt" >/dev/null || return 1
  ! merge_under_way "$wt" && tree_clean "$wt" || return 1
  # Files added with their markers still in pass git's own checks — nothing
  # is unmerged, and the tree merges — so they are looked for (sync_marked).
  local marked
  marked="$(sync_marked "$wt" "${2:-}")"
  if [[ -n "$marked" ]]; then
    warn "  Conflict markers committed in:"
    sed 's/^/    /' <<< "$marked" >&2
    return 1
  fi
  merge_conflicts "$wt" >/dev/null || rc=$?
  [[ "$rc" -ne 1 ]] || return 1
  remote="$(sync_origin_tip "$wt")"
  [[ -z "$remote" || "$(git -C "$wt" rev-parse HEAD)" == "$remote" ]]
}

# A pull request handed over for the merge (pr_qa_handoff) goes back to a
# draft when its code is about to change under QA's yes: the sync pushes code
# nobody checked, and until the preview and QA have seen it nothing should
# merge it — here or on GitHub. qa_retest does the same once a fresh preview
# is green; this does not wait for that, which may never come.
#
#   sync_withdraw <wt> <pr> [what moved it]
sync_withdraw() {
  local state="$1/.sclaude/local/feature/state.json" repo
  [[ "$2" =~ ^[0-9]+$ ]] || return 0
  [[ -n "$(state_get "$state" handoff 2>/dev/null | grep -v '^null$')" ]] || return 0
  repo="$(gh_repo)" || return 0
  pr_unhandoff "$1" "$2" "$repo" "PR #$2 is a draft again until the preview and QA have seen ${3:-the sync}."
}

# The sync as remind_prod and the menu take it: sync_with_main, and a pull
# request handed over for the merge made a draft again when the branch moved
# on origin — by the sync's word (3), or by a push the session made before it
# stopped short (1, with a change left uncommitted, say): either way origin
# has code nobody has checked.
#
# Origin's tip is held against the head the hand-off was made on (`handoff`,
# pr_qa_handoff): a branch that moved by other hands — a push from another
# machine, GitHub's "Update branch" — carries code nobody has checked too,
# and the hand-off goes back for it as for the sync, said in its own words.
# Against that head rather than the tip before this call: whatever fetched
# in between — the menu, a step's start, deferred_to_main — had moved the ref
# already, and the commits went unseen. Such commits are 3, as a sync is: the
# code QA passed has changed, and the run starts over on it. Returned as 0,
# remind_prod handed the pull request over again at once, unchecked.
#
# Only a tip with commits the hand-off lacks: a ref not fetched since lags
# behind it, and is not new code. Without that head here to compare with,
# a push the call's own session made before it stopped short (1) still
# counts, by the tip moving during the call.
#
#   sync_gate <wt> <slug> <pr> [nofetch]
#     → sync_with_main's 0, 1 or 3, or 5: taken back for commits from
#       elsewhere with nothing merged — the run starts over as for 3, and
#       nobody is told "merged"
sync_gate() {
  local rc=0 handed tip before
  before="$(sync_origin_tip "$1")"
  sync_with_main "$1" "$2" "${4:-}" || rc=$?
  if [[ "$rc" -eq 3 ]]; then
    sync_withdraw "$1" "$3"
    return "$rc"
  fi
  handed="$(state_get "$1/.sclaude/local/feature/state.json" handoff 2>/dev/null || true)"
  tip="$(sync_origin_tip "$1")"
  if [[ -n "$handed" && "$handed" != "null" ]] && git -C "$1" cat-file -e "$handed^{commit}" 2>/dev/null; then
    if [[ -n "$tip" && "$tip" != "$handed" ]] \
       && ! git -C "$1" merge-base --is-ancestor "$tip" "$handed" 2>/dev/null; then
      if [[ "$rc" -eq 0 ]]; then
        sync_withdraw "$1" "$3" "the commits that reached its branch on origin"
        rc=5
      else
        sync_withdraw "$1" "$3"
      fi
    fi
  elif [[ "$rc" -eq 1 && "$tip" != "$before" ]]; then
    sync_withdraw "$1" "$3"
  fi
  return "$rc"
}

# The merge with main a step's start or the menu makes, when it would stop on
# conflicts: the sync (sync_gate), which names the files and resolves them —
# sclaude itself when only the deferred logs conflict, a session otherwise. A
# merge that would not stop is the caller's, sync_plain_merge.
#
# Neither asks, even when a session resolves the conflicts: the branch has to
# merge with main before its preview and its merge whatever is answered, so a
# "no" — at a step's start or from the menu — only put the same session off.
#
#   sync_offer <wt> <slug> <pr>
#     → 2 no conflict (or cannot tell): the caller merges;
#       otherwise sync_gate's 0, 1, 3 or 5
sync_offer() {
  local crc=0
  merge_conflicts "$1" nofetch >/dev/null || crc=$?
  [[ "$crc" -eq 1 ]] || return 2
  sync_gate "$1" "$2" "$3" nofetch
}

# The plain merge of main into the branch, for a step's start (sync_branch)
# and the menu (cmd_sync), once sync_offer found nothing a session must
# resolve. Merged from the branch's own tip: one updated on origin (another
# machine, GitHub's "Update branch") is caught up first, and one moved both
# here and there is not merged into — the merge would make a third head, and
# its push would be refused.
#
# A merge that stops — on conflicts the check could not foresee (it could not
# tell), or at its commit, a hook of the product's refusing git's own message
# — is backed out: nobody is left a half-merged tree to untangle, from a phone
# they could not. A merge that refused to start (an untracked file in the way)
# left nothing to back out: git has said why.
#
#   sync_plain_merge <wt> <branch> <slug>
#     → 0 merged; 1 not merged, the tree as it stood, and said why;
#       2 a merge left under way that could not be backed out
sync_plain_merge() {
  local wt="$1" branch="$2" slug="$3" unmerged
  sync_catch_up "$wt"
  if sync_diverged "$wt"; then
    warn "  $branch here and on origin have both moved — not merged."
    warn "  Bring them together (git -C $wt pull --no-rebase), then: $SELF sync ${slug:-<feature>}"
    return 1
  fi
  # `--no-edit`: nobody asked for a message, and a merge message editor
  # leaves the orchestrator waiting on a window that may be in another program
  # entirely ("Waiting for your editor to close the file..."), with nothing in
  # the terminal to say what it is waiting for.
  if git -C "$wt" merge --no-edit "$(sync_source)"; then
    echo "  ${GREEN}merged — $branch now carries everything from $SYNC_FROM${OFF}"
    return 0
  fi
  warn ""
  if merge_under_way "$wt"; then
    unmerged="$(git -C "$wt" diff --name-only --diff-filter=U 2>/dev/null)"
    git -C "$wt" merge --abort >/dev/null 2>&1 || return 2
    if [[ -n "$unmerged" ]]; then
      warn "  The merge stopped on conflicts sclaude could not foresee, and was backed out."
    else
      warn "  The merge could not be committed (git says why above), and was backed out."
    fi
  else
    warn "  The merge did not run (git says why above)."
  fi
  return 1
}

# The check, and the sync when it is needed.
#
#   sync_with_main <wt> <slug> [nofetch]   → 0 merges cleanly as it is,
#                                  1 still does not (the run stops),
#                                  3 synced: the branch moved, and what
#                                    followed the old head runs again
#
# "Cannot tell" is 0: a check that could not be made is no reason to stop a
# run, and GitHub says the same thing later in its own words (merge_offer).
sync_with_main() {
  local wt="$1" slug="$2" state="$1/.sclaude/local/feature/state.json"
  local conflicts rc=0 pr issue branch session n prompt settings unfinished="" what
  local -a files extra

  conflicts="$(merge_conflicts "$wt" "${3:-}")" || rc=$?
  # Behind origin's tip (updated on GitHub, its conflict editor perhaps): the
  # tree catches up, and the answer above, which is about that tip, stands —
  # what runs next works on this tree.
  sync_catch_up "$wt"
  # A merge under way here — a sync broken off mid-way, or one by hand — is
  # no clean branch whatever origin's tip says: its files may hold conflict
  # markers, and the preview would deploy them. What is left unmerged is the
  # conflict; with nothing left, the session checks and commits it — said in
  # words of its own, not as a file in conflict.
  if merge_under_way "$wt"; then
    conflicts="$(git -C "$wt" diff --name-only --diff-filter=U 2>/dev/null)"
    [[ -n "$conflicts" ]] || unfinished=1
    rc=1
  elif [[ "$rc" -eq 1 ]]; then
    # Apart both ways — commits here origin lacks, and there that this tree
    # lacks: whatever merges main in here is a push origin refuses.
    if sync_diverged "$wt"; then
      warn "  The branch here and on origin have both moved: bring them together first"
      warn "  (git -C $wt pull --no-rebase), then: $SELF sync $slug"
      return 1
    fi
    # Ahead of origin's tip with main merged: the push is all that is missing.
    local prc=0
    sync_push_pending "$wt" || prc=$?
    if [[ "$prc" -eq 0 ]]; then
      info "  $SYNC_FROM was merged into the branch here and not pushed — pushed it now."
      sync_close_open "$state"
      return 3
    fi
    [[ "$prc" -eq 2 ]] && return 1
  fi
  if [[ "$rc" -ne 1 ]]; then
    # A sync left open whose conflict went another way — resolved by hand,
    # on GitHub, or main moved — is over.
    [[ "$rc" -eq 0 ]] && sync_close_open "$state"
    return 0
  fi
  files=()
  [[ -n "$conflicts" ]] && mapfile -t files <<< "$conflicts"
  what="${#files[@]} file(s) conflict"
  [[ -n "$unfinished" ]] && what="a merge of main is under way here, resolved and not committed"
  pr="$(state_get "$state" pr 2>/dev/null || true)"
  echo ""
  # A feature sent back after its merge (retro_reopen, a production rollback,
  # QA's hand-back) still carries the merged pull request's number until step 3
  # opens the next one, and `reopened_pr` holds that number. Not named once
  # GitHub says it is merged or closed: "PR #N does not merge" about a merged
  # one reads as though the merge itself were in doubt. No answer (no
  # network, or none in ten seconds: it only picks the words) keeps the
  # number, as before.
  local named="$pr" pr_state=""
  if [[ "$pr" =~ ^[0-9]+$ && "$(state_get "$state" reopened_pr 2>/dev/null || true)" == "$pr" ]]; then
    pr_state="$(timeout 10 gh pr view "$pr" --repo "$(gh_repo 2>/dev/null)" --json state --jq .state 2>/dev/null || true)"
    [[ "$pr_state" == MERGED || "$pr_state" == CLOSED ]] && named=""
  fi
  # Reviewed, with its pull request open: what remind_prod calls this for.
  # From the menu (cmd_sync) it may be any step, before a pull request. The
  # prompt says that pull request is open, so a merged one is no review's.
  local reviewed=""
  [[ "$(state_get "$state" step 2>/dev/null || true)" == "done" && "$named" =~ ^[0-9]+$ ]] && reviewed=1
  # A part's branch taking its feature's common branch in (parts.sh): said
  # so, and the session told what that branch holds.
  local from_parts="" moved="main moved"
  [[ "$SYNC_FROM" != main ]] && from_parts=1 moved="$SYNC_FROM moved" named=""
  [[ -n "$unfinished" && -n "$from_parts" ]] && what="a merge of $SYNC_FROM is under way here, resolved and not committed"
  if [[ "$named" =~ ^[0-9]+$ ]]; then
    warn "PR #$pr does not merge with main: $what."
  else
    warn "The branch does not merge with $SYNC_FROM: $what."
  fi
  (( ${#files[@]} )) && printf '%s\n' "${files[@]}" | sed 's/^/    /'

  if [[ -z "$unfinished" ]] && sync_deferred_only "$wt" "${files[@]}"; then
    local drc=0
    sync_deferred "$wt" "${files[@]}" || drc=$?
    if [[ "$drc" -eq 0 ]]; then
      history_edge "$state" y_when merge_check sclaude "$moved"
      history_edge "$state" merge_check main_in sclaude "only the deferred logs" note="${#files[@]} file(s)"
      history_edge "$state" main_in y_on sclaude ""
      sync_close_open "$state"
      info "  Only the deferred logs: $SYNC_FROM is merged in with both sides' rows."
      ask_feed say "$(phase_line finished sync) · only the deferred logs, merged by sclaude"
      return 3
    fi
    # Merged, with nothing left for a session: the next sync pushes it
    # (sync_push_pending), or the person does.
    [[ "$drc" -eq 2 ]] && return 1
    info "  Only the deferred logs, but sclaude could not merge them itself — a session will."
  fi

  issue="$(state_get "$state" issue 2>/dev/null || true)"
  [[ "$issue" == "null" ]] && issue=""
  branch="$(state_get "$state" branch 2>/dev/null || true)"
  # The review step's rules: the session works in the feature's tree and
  # pushes its branch, as a review fix does.
  settings="$(step_settings review "$wt")" \
    || { warn "  The sync was not started: sclaude could not read its rules (see above)."; return 1; }
  mapfile -t extra <<< "$settings"

  # A session the person left goes on where it was; a sync that finished
  # before is a new conflict and a new session.
  local runs_info open resume=""
  runs_info="$(sync_runs_info "$state")"
  IFS=$'\t' read -r n open session <<< "$runs_info"
  [[ "$open" == open ]] || session=""
  if live_session "$wt" "$session" >/dev/null; then
    resume=1
  else
    session="$(new_session_id)"
  fi
  if [[ -z "$resume" ]]; then
    history_edge "$state" y_when merge_check sclaude "$moved"
    history_edge "$state" merge_check sync sclaude "git merge-tree" note="${#files[@]} file(s): $what"
  fi
  session_runs "$state" sync open "$session"
  n="$(sync_runs_info "$state" | cut -f1)"
  [[ "$n" =~ ^[1-9][0-9]*$ ]] || n=1

  echo ""
  echo "${BOLD}${BLUE}── $slug · $(phase_title sync): merge $SYNC_FROM into $branch ──${OFF}"
  info "   $SYNC_MODEL / $SYNC_EFFORT / $(step_mode review) · $wt"
  echo ""
  ask_feed say "$(phase_line "$([[ -n "$resume" ]] && echo resumed || echo started)" sync "$n") · $what"

  rm -f "$(done_marker "$wt")"
  local before; before="$(git -C "$wt" rev-parse -q --verify HEAD 2>/dev/null || true)"
  session_watch_start "$wt" "$session"
  if [[ -n "$resume" ]]; then
    if [[ -n "$unfinished" ]]; then
      prompt="The merge with \`$(sync_source)\` is still under way here: nothing is left unmerged, but it is not committed. Check it and carry on with the sync as agreed above."
    else
      prompt="The branch still does not merge with \`$(sync_source)\`. These files conflict now:"$'\n\n'"$(printf '    %s\n' "${files[@]}")"$'\n\n'"Carry on with the sync as agreed above."
    fi
    ( cd "$wt" && dev_env_load "$wt" && claude_launch --resume "$session" \
        --model "$SYNC_MODEL" --effort "$SYNC_EFFORT" \
        --permission-mode "$(step_mode review)" "${extra[@]}" \
        -n "$(session_label sync "$n")/$slug" "$prompt" )
  else
    prompt="$(SCLAUDE_V_BRANCH="$branch" SCLAUDE_V_CONFLICTS="$conflicts" SCLAUDE_V_UNFINISHED="$unfinished" \
      SCLAUDE_V_REVIEWED="$reviewed" SCLAUDE_V_FROM="$(sync_source)" SCLAUDE_V_FROM_PARTS="$from_parts" \
      SCLAUDE_V_FROM_MAIN="$([[ -z "$from_parts" ]] && echo 1)" \
      SCLAUDE_V_UNREVIEWED="$([[ -z "$reviewed" && -z "$from_parts" ]] && echo 1)" \
      render_prompt sync "$slug" "$pr" "$issue" "$wt")" || { session_watch_stop; return 1; }
    ( cd "$wt" && dev_env_load "$wt" && claude_launch --session-id "$session" \
        --model "$SYNC_MODEL" --effort "$SYNC_EFFORT" \
        --permission-mode "$(step_mode review)" "${extra[@]}" \
        -n "$(session_label sync "$n")/$slug" "$prompt" )
  fi
  session_watch_stop
  session_closed "$(done_marker "$wt")" "$wt" "$session" "" "" sync "$n" || true

  if ! session_started "$wt" "$session"; then
    session_runs "$state" sync drop "$session"
    return 1
  fi
  local settled=""
  sync_settled "$wt" "$before" && settled=1
  if [[ -n "$settled" ]]; then
    session_runs "$state" sync finish "$session"
    history_edge "$state" sync merge_check session "settled"
    history_edge "$state" merge_check main_in sclaude "merges cleanly, pushed"
    history_edge "$state" main_in y_on sclaude ""
  else
    session_runs "$state" sync end "$session"
    history_edge "$state" sync y_stop sclaude "still conflicts, or not pushed"
  fi
  # What got in its way, as after a step's session, once its end is recorded:
  # its friction review reads the log, and changes sclaude where sclaude was in
  # the way (run_friction; an empty log costs nothing). Keyed by the sync's
  # run, as a step's session by its.
  local runs; runs="$(sync_runs_info "$state" | cut -f1)"
  # Not finished, it holds the cycle as a step's does: the run stops, and
  # `sclaude <feature>` returns to it first.
  if ! run_friction "$wt" "$slug" "sync-${runs:-1}"; then
    info "  The feature waits for it: $SELF $slug"
    return 1
  fi
  [[ -n "$settled" ]] && return 3
  echo ""
  warn "The branch still does not merge cleanly with $SYNC_FROM, or is not pushed."
  if [[ -n "$from_parts" ]]; then
    info "  The parts wait for it to become one branch. Carry on with: $SELF $slug"
  elif [[ -n "$reviewed" ]]; then
    info "  The preview, QA and the merge wait for it. Carry on with: $SELF $slug"
  else
    info "  The session is resumed by the next sync: $SELF sync $slug"
  fi
  return 1
}
