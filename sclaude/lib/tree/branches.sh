#!/usr/bin/env bash
#
# Sorting out the local branches: which have nothing left to hold.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# Which processes work in a tree left behind (proc_cwds), on Linux and macOS.
source "$(dirname "${BASH_SOURCE[0]}")/../core/procinfo.sh"

# --- branches with nothing left to hold --------------------------------------
#
# Branches pile up: the PR is merged, the work is in main, and the local branch
# stays hanging around. Three things say there is nothing left to hold — a
# merged PR, a remote branch that is gone (GitHub deletes it after a merge),
# and a tip whose very tree main has (branch_tree_on_main).
# Everything else is a question for the human rather than the script, so it is
# only displayed.

# A branch's PR state in one word: MERGED, CLOSED, OPEN, or empty when gh does
# not answer or there never was a PR. It costs a network request, so we ask only
# about branches that already look closed.
#
# PR_STATE_KNOWN set (cmd_flow, which has just asked): its answer, PR_STATE,
# rather than the same question again from each caller below it.
# GITHUB_AWAY set (classify_branches, after a fetch stopped by its limit):
# GitHub is out of reach, and neither this nor merged_pr_head asks it — a
# connect would wait out the kernel's SYN retries, two minutes a call.
branch_pr_state() {
  [[ -z "${GITHUB_AWAY:-}" ]] || return 0
  if [[ -n "${PR_STATE_KNOWN:-}" ]]; then
    printf '%s\n' "${PR_STATE:-}"
    return 0
  fi
  gh pr list --head "$1" --state all --limit 1 --json state --jq '.[0].state' \
    2>/dev/null || true
}

# The head commit of the branch's merged PR, or empty when there is none or gh
# does not answer. A squash merge leaves the branch's commits out of main, so
# `git branch -d` refuses; a local tip equal to this commit says the refusal is
# a false alarm — everything the branch holds went into main through the PR.
merged_pr_head() {
  [[ -z "${GITHUB_AWAY:-}" ]] || return 0
  gh pr list --head "$1" --base main --state merged --limit 1 --json headRefOid \
    --jq '.[0].headRefOid // empty' 2>/dev/null || true
}

# Deletes a local branch whose work is in main: `git branch -d`, and when git
# refuses, -D if the local tip is the head of the branch's merged pull request.
# A squash merge leaves the branch's commits out of main, so -d refuses every
# squash-merged branch; the matching head says nothing is lost.
#
# Commits past the pull request's head are let go too when main already holds
# what they change: sclaude's own housekeeping lands on the branch after the
# merge (the deferred entries left to main, a prompt fix carried to main by
# hand), and the branch was kept for commits whose content was on main. The
# test is a merge of the tip into origin/main from the merged head: a result
# with main's own tree adds nothing. Anything else is left alone, and so is
# every branch when git is too old for --merge-base (a refusal, not a guess).
#
#   branch_delete_merged <branch>  → 0 deleted, 2 deleted as squash-merged, 1 kept
branch_delete_merged() {
  local branch="$1"
  git -C "$REPO" branch -d "$branch" >/dev/null 2>&1 && return 0
  branch_squash_held "$branch" \
    || branch_tree_on_main "refs/heads/$branch" >/dev/null || return 1
  git -C "$REPO" branch -D "$branch" >/dev/null 2>&1 && return 2
  return 1
}

# The commit of main whose tree is a branch tip's very tree, or nothing.
# A pull request opened from a branch of another name — a contributor's
# fork fetched here under a name of its own — is not found by the local
# branch's name, and its squash merge leaves the branch's commits out of
# main, so the branch read as never pushed and stayed for good. A squash of
# a tip up to date with main gives main that very tree: nothing the branch
# holds is lost. Only commits main made after the branch left it count: a
# branch whose commits undo themselves has the tree it started from, which
# says nothing about a merge. Looked for among the last BRANCH_TREE_DEPTH.
#
#   branch_tree_on_main <tip>  → prints the commit, 0; 1 when there is none
branch_tree_on_main() {
  local tree base
  tree="$(git -C "$REPO" rev-parse -q --verify "$1^{tree}" 2>/dev/null)" || return 1
  base="$(git -C "$REPO" merge-base "$1" origin/main 2>/dev/null)" || return 1
  git -C "$REPO" log -n "${BRANCH_TREE_DEPTH:-500}" --format='%T %H' "$base..origin/main" 2>/dev/null \
    | awk -v t="$tree" '$1 == t { print $2; found = 1; exit } END { exit !found }'
}

# Whether main holds everything a branch carries by way of its merged pull
# request (the test branch_delete_merged deletes by, above). Asked before a
# tree is removed too, so that it never goes for a branch that stays.
#
#   branch_squash_held <branch> [<tip>] [<merged head>]  → 0 held, 1 not (or not known)
#
# <tip>, when given, is judged rather than the branch's tip read again: the
# one the caller then deletes; <merged head>, when the caller has asked
# GitHub for it already.
branch_squash_held() {
  local branch="$1" tip="${2:-}" head="${3:-}" merged
  [[ -n "$tip" ]] \
    || tip="$(git -C "$REPO" rev-parse -q --verify "refs/heads/$branch" 2>/dev/null)" || return 1
  [[ -n "$head" ]] || head="$(cd "$REPO" && merged_pr_head "$branch")"
  [[ -n "$head" ]] || return 1
  # Merged, and on main's history already: a branch put on main's tip after
  # its merge (branch_align_merged) holds nothing main lacks. A branch with
  # no merged pull request — one just made from main — is not held by this.
  git -C "$REPO" merge-base --is-ancestor "$tip" origin/main 2>/dev/null && return 0
  # The head may be a commit GitHub alone has (pushed from elsewhere, its
  # branch deleted after the merge); a pull request's head can be fetched.
  git -C "$REPO" cat-file -e "$head^{commit}" 2>/dev/null \
    || git -C "$REPO" fetch -q --no-write-fetch-head origin "$head" 2>/dev/null || true
  # A tip behind the merged head (the PR got commits this clone never
  # fetched) is all in it.
  if ! git -C "$REPO" merge-base --is-ancestor "$tip" "$head" 2>/dev/null; then
    git -C "$REPO" merge-base --is-ancestor "$head" "$tip" 2>/dev/null || return 1
    merged="$(git -C "$REPO" merge-tree --write-tree --merge-base="$head" \
                origin/main "$tip" 2>/dev/null)" || return 1
    [[ "$merged" == "$(git -C "$REPO" rev-parse -q --verify 'origin/main^{tree}')" ]] \
      || return 1
  fi
  return 0
}

# Where origin's copy of a branch stands against its merged pull request's
# head: absent (0), at that head (1) — holding nothing main lacks, so it may
# go — or past it, or origin did not answer (2). Asked by its full name: a
# pattern also matches refs/heads/<x>/<branch>.
#
#   origin_copy_at_head <wt> <branch> <merged head>  → 0 absent, 1 at the head, 2 otherwise
origin_copy_at_head() {
  local remote rc=0
  remote="$(git -C "$1" ls-remote --exit-code origin "refs/heads/$2" 2>/dev/null)" || rc=$?
  case "$rc" in
    0) [[ "$remote" != *$'\n'* && "${remote%%[[:space:]]*}" == "$3" ]] && return 1; return 2 ;;
    2) return 0 ;;
    *) return 2 ;;
  esac
}

# The feature's branch put on main's tip once its pull request is merged, so
# that a fix after the merge is a commit on the same branch and its pull
# request carries that commit alone. A squash merge leaves the branch's
# commits out of main's history: a second pull request from it showed them
# all again, and the fix went on a branch of its own. Moved only when the
# merged pull request's head is known, main holds all the branch carries
# (branch_squash_held, the test the clean-up deletes by), the tree has
# nothing uncommitted, origin's copy of the branch is gone or at the merged
# head — then deleted once the branch has moved, so the next push needs no
# force — and no untracked file stands where main tracks one. Otherwise it
# stays (or, when a refused delete cannot even be undone, stays on main with
# a warning), says why, and the retrospective's move past the merged head
# (retro_move_past) is still there for it. A branch already on main is left
# alone.
#
#   branch_align_merged <wt> <branch>
branch_align_merged() {
  local wt="$1" branch="$2" tip
  [[ -n "$wt" && -n "$branch" && "$branch" != main ]] || return 0
  [[ "$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null)" == "$branch" ]] || return 0
  git -C "$wt" fetch -q origin main 2>/dev/null || return 0
  tip="$(git -C "$wt" rev-parse HEAD 2>/dev/null)" || return 0
  git -C "$wt" merge-base --is-ancestor "$tip" origin/main 2>/dev/null && return 0
  if ! tree_clean "$wt"; then
    info "  branch: changes not committed in the tree, so $branch stays where the merge left it"
    return 0
  fi
  local head; head="$(cd "$REPO" && merged_pr_head "$branch")"
  if [[ -z "$head" ]]; then
    info "  branch: the merged pull request's head is not known (GitHub did not answer), so $branch stays where the merge left it"
    return 0
  fi
  if ! branch_squash_held "$branch" "$tip" "$head"; then
    local past; past="$(git -C "$wt" log --format='    %h %s' "$head..HEAD" 2>/dev/null | head -n 10)"
    if [[ -n "$past" ]]; then
      info "  branch: $branch carries commits past its merged pull request that main lacks, so it stays where the merge left it:"
      info "$past"
    else
      info "  branch: main could not be shown to hold all $branch carries, so it stays where the merge left it"
    fi
    return 0
  fi
  # The branch on origin, as retro_move_past treats it: absent is the way
  # clear; at the merged head it holds nothing main lacks and goes, so the
  # fix after the merge is pushed with no force; past that head, or no
  # answer, the branch stays.
  local rc=0 out
  origin_copy_at_head "$wt" "$branch" "$head" || rc=$?
  if [[ "$rc" -eq 2 ]]; then
    info "  branch: origin's $branch is past the merged head, or origin did not answer, so $branch stays where the merge left it"
    return 0
  fi
  # checkout, not reset --hard: it refuses to write over an untracked file
  # that main now tracks at the same path. Origin's copy goes only once the
  # branch has moved; a refused delete puts the branch back, and when even
  # that fails the branch stays on main with a warning naming the delete to
  # make by hand, without which the next push is refused.
  if ! out="$(git -C "$wt" checkout -q -B "$branch" origin/main 2>&1)"; then
    info "  branch: $branch could not be moved onto main, so it stays where the merge left it:"
    info "$(tail -n 4 <<< "$out" | sed 's/^/    /')"
    return 0
  fi
  if [[ "$rc" -eq 1 ]] && ! git -C "$wt" push -q --no-verify origin --delete "$branch" >/dev/null 2>&1; then
    if git -C "$wt" checkout -q -B "$branch" "$tip" >/dev/null 2>&1; then
      info "  branch: origin's $branch could not be deleted, so $branch stays where the merge left it"
      return 0
    fi
    # Not put back either: it stands on main, and is said so, with the
    # delete to make by hand before the next push.
    warn "  branch: $branch is on main, but origin's copy could not be deleted: git push origin --delete $branch"
  fi
  # Where the commits after the merge start (retro_changed_code): the merged
  # head is no longer under the branch. And that head, which holds a split
  # feature's parts that the branch no longer does — origin's copies too,
  # where a local tip may be behind: `done` deletes the parts' branches
  # against it (branches_parts_delete). The first move's: a fix after the
  # merge, merged too, moves the branch again off a head that holds the fix
  # alone.
  local st="$wt/.sclaude/local/feature/state.json"
  state_set "$st" aligned "$(git -C "$wt" rev-parse HEAD)" 2>/dev/null || true
  state_get "$st" aligned_off >/dev/null || state_set "$st" aligned_off "$head" 2>/dev/null || true
  say "Branch $branch aligned with main: a fix after the merge opens a new pull request from it."
  return 0
}

# Sorts the local branches into buckets and prints a line per branch:
#
#   drop  <branch>  <reason>   — nothing left to hold, we offer to delete it
#   keep  <branch>  <reason>   — displayed, but not touched
#
# main and the current branch are not considered at all.
classify_branches() {
  local current merged_list branch state has_own wt tree st part wt_status umbrella held missing=""
  local -A parts_of=() umbrellas=()
  # Without --prune the local refs/remotes/origin/* outlive branches that have
  # long been gone from GitHub, and the whole "the remote branch is gone" check
  # lies. A second of network; we skip silently when there is none.
  # Bounded, like every fetch on the way to the menu: with no internet but a
  # link still up, a connect waits out the kernel's SYN retries, two minutes.
  # A fetch stopped by the limit says GitHub is out of reach, so gh is not
  # asked either (GITHUB_AWAY): its silence reads as "no pull request
  # known", as when it does not answer.
  local GITHUB_AWAY="" fetch_rc=0
  GIT_TERMINAL_PROMPT=0 timeout 20 git -C "$REPO" fetch origin --prune -q 2>/dev/null || fetch_rc=$?
  (( fetch_rc == 124 )) && GITHUB_AWAY=1
  current="$(git -C "$REPO" branch --show-current)"
  # The branches with no commits of their own beyond origin/main. Computed
  # once.
  merged_list="$(git -C "$REPO" branch --merged origin/main --format='%(refname:short)')"
  # The parts' branches of a feature built in parts belong to it while its
  # tree is here: the parts are built on them without a tree of their own,
  # and `sclaude done` deletes them with the feature (parts_branches). So does
  # the feature's own branch: the tree is on a part's, and it stands with no
  # tree and no commits until the parts are joined into it.
  #
  # A tree that is missing (deleted by hand, or on a drive not mounted) cannot
  # say which branches are its feature's, so while one is, an empty branch
  # without a pull request is not offered: it may be the feature's own, or a
  # part's. The commands in its row are not joined into one that runs: one
  # tree may be gone and another only not mounted.
  while IFS= read -r tree; do
    [[ -d "$tree" ]] || missing+="${missing:+ · }git worktree remove $(printf '%q' "$tree")"
    st="$tree/.sclaude/local/feature/state.json"
    [[ -f "$st" ]] || continue
    umbrella=""
    while IFS= read -r part; do
      [[ -n "$part" ]] || continue
      # Read at the first part: most features are not split.
      [[ -n "$umbrella" ]] || umbrella="$(state_get "$st" parts.umbrella 2>/dev/null || true)"
      parts_of["$part"]="$umbrella"
      [[ -n "$umbrella" ]] && umbrellas["$umbrella"]=1
    done < <(parts_branches "$st" 2>/dev/null)
  done < <(git -C "$REPO" worktree list --porcelain | sed -n 's/^worktree //p')

  while IFS=$'\t' read -r branch wt; do
    [[ -z "$branch" || "$branch" == "main" || "$branch" == "$current" ]] && continue

    has_own=1
    grep -qxF "$branch" <<< "$merged_list" && has_own=0

    # A branch with a live worktree is work in progress, however many commits
    # it holds: the orchestrator drives it, and `sclaude done` removes it after
    # the merge. Asking about it here would mean offering to tear down an
    # unfinished feature.
    if [[ -n "${parts_of[$branch]+set}" ]]; then
      printf 'keep\t%s\t%s\n' "$branch" "a part of ${parts_of[$branch]:-a feature in progress}, deleted with it"
      continue
    fi
    if [[ -n "$wt" ]]; then
      # A tree opened by hand outlives its merged pull request with nothing
      # to remove it: `sclaude done` knows only features. It was listed as in
      # progress for good. One with no .sclaude/local at all is not sclaude's
      # — a feature's, a deferred review's with its workshop inside, a
      # recording — and when main holds all its branch carries
      # (branch_squash_held: a merged pull request, nothing past it main
      # lacks) a clean one goes with its branch, review_branches removing the
      # tree first. One with changes of its own, one a process works in (a
      # session, an editor going on after the merge) and one whose status
      # git does not give are the human's. So is a tree that is not there:
      # deleted by hand, or on a drive not mounted now (a feature's gone
      # looks like any other), so it is said, not offered.
      if [[ ! -d "$wt" ]]; then
        printf 'keep\t%s\t%s\n' "$branch" "its worktree is missing (deleted, or not mounted) — if it is gone: git worktree remove $(printf '%q' "$wt")"
        continue
      fi
      if [[ ! -e "$wt/.sclaude/local" ]] && branch_squash_held "$branch"; then
        wt_status="$(git -C "$wt" status --porcelain 2>/dev/null)" || wt_status="unreadable"
        if [[ -z "$wt_status" ]] && ! proc_in_dir "$(readlink -f "$wt")"; then
          printf 'drop\t%s\t%s\n' "$branch" "PR merged, its worktree left behind ($wt)"
        else
          printf 'keep\t%s\t%s\n' "$branch" "PR merged, but its worktree is in use or not clean ($wt)"
        fi
        continue
      fi
      if [[ "$has_own" -eq 0 ]]; then
        printf 'keep\t%s\t%s\n' "$branch" "feature in progress, no commits yet"
      else
        printf 'keep\t%s\t%s\n' "$branch" "feature in progress"
      fi
      continue
    fi
    if [[ -n "${umbrellas[$branch]+set}" ]]; then
      printf 'keep\t%s\t%s\n' "$branch" "feature in progress, built in parts"
      continue
    fi

    # Whether origin/<the same name> exists. We look precisely at the branch of
    # the same name rather than at the upstream: branches here are created from
    # origin/main and their upstream points at main, which is not going
    # anywhere.
    if git -C "$REPO" show-ref --verify --quiet "refs/remotes/origin/$branch"; then
      # The remote branch is in place: the work still lives there. We ask gh
      # only when no commits of its own are left — otherwise this is work in
      # progress.
      if [[ "$has_own" -eq 0 ]]; then
        state="$(branch_pr_state "$branch")"
        if [[ "$state" == "MERGED" ]]; then
          printf 'drop\t%s\t%s\n' "$branch" "PR merged"
        else
          printf 'keep\t%s\t%s\n' "$branch" "nothing of its own beyond main"
        fi
      else
        # Work in progress, said as what is known without asking GitHub: a
        # pull request is not guessed at — a part's branch never has one.
        printf 'keep\t%s\t%s\n' "$branch" "has commits, pushed"
      fi
      continue
    fi

    # There is no remote branch of the same name. Either GitHub removed it
    # after the merge or the branch was never pushed — those are different
    # things, and the PR's state decides between them.
    state="$(branch_pr_state "$branch")"
    case "$state" in
      MERGED) printf 'drop\t%s\t%s\n' "$branch" "PR merged, remote branch gone" ;;
      CLOSED) printf 'keep\t%s\t%s\n' "$branch" "PR closed unmerged — the commits live only here" ;;
      OPEN)   printf 'keep\t%s\t%s\n' "$branch" "PR open, but the remote branch is gone" ;;
      # There never was a PR (or gh is silent). No commits of its own means
      # nothing to hold; if there are, they exist only here, and that is for
      # the human.
      # A tip whose tree main has already (branch_tree_on_main) went in
      # through a pull request of another branch name.
      *)      if [[ "$has_own" -ne 0 ]]; then
                if held="$(branch_tree_on_main "refs/heads/$branch")"; then
                  printf 'drop\t%s\t%s\n' "$branch" "its content is in main as ${held:0:8}"
                else
                  printf 'keep\t%s\t%s\n' "$branch" "never pushed — the commits live only here"
                fi
              elif [[ -n "$missing" ]]; then
                printf 'keep\t%s\t%s\n' "$branch" "no commits, but may belong to a missing worktree — for each one that is gone: $missing"
              else
                printf 'drop\t%s\t%s\n' "$branch" "no commits, no remote branch"
              fi ;;
    esac
  done < <(git -C "$REPO" for-each-ref refs/heads \
             --format='%(refname:short)%09%(worktreepath)')
}

# Shows the breakdown and, if there is anything to delete, offers to do it.
# Called where the human is looking at the overall picture anyway.
review_branches() {
  local rows drop keep answer branch reason
  rows="$(classify_branches)" || return 0
  [[ -z "$rows" ]] && return 0

  drop="$(printf '%s\n' "$rows" | awk -F'\t' '$1 == "drop"')"
  keep="$(printf '%s\n' "$rows" | awk -F'\t' '$1 == "keep"')"

  # The rows of one bucket as a table: the branch and why.
  branches_table() {
    local table="" branch reason
    while IFS=$'\t' read -r _ branch reason; do
      [[ -n "$branch" ]] && table+="  $branch"$'\t'"$reason"$'\n'
    done <<< "$1"
    align_columns "$table"
  }
  if [[ -n "$keep" ]]; then
    echo "${BOLD}Branches in progress:${OFF}"
    branches_table "$keep"
  fi

  [[ -z "$drop" ]] && return 0

  echo ""
  echo "${BOLD}Branches with nothing left to hold:${OFF}"
  branches_table "$drop"

  echo ""
  ask "Delete them? [y/n] " answer yn
  is_yes "$answer" || return 0

  while IFS=$'\t' read -r _ branch reason; do
    [[ -z "$branch" ]] && continue
    # A branch checked out in a tree left behind cannot be deleted while the
    # tree is there. Asked again here, before the tree goes, rather than
    # taken from the list: the question may have waited while a commit was
    # made in the tree, and a GitHub that does not answer now leaves both
    # standing; a process that came into the tree meanwhile keeps it too, and
    # so does a tree that went missing (unmounted, or a feature's deleted).
    # `git worktree remove` without --force takes only a clean one.
    # The tip judged is the one deleted (update-ref with the old value): a
    # commit made after it was read keeps the branch. update-ref leaves the
    # branch's section in the config, which `branch -D` would have taken.
    local bwt btip
    bwt="$(git -C "$REPO" for-each-ref --format='%(worktreepath)' "refs/heads/$branch")"
    if [[ -n "$bwt" ]]; then
      btip="$(git -C "$REPO" rev-parse -q --verify "refs/heads/$branch")"
      if [[ -z "$btip" ]] || ! branch_squash_held "$branch" "$btip"; then
        warn "  $branch — could not confirm main holds all of it (a new commit, or GitHub did not answer); its worktree $bwt left alone"
      elif [[ ! -d "$bwt" ]]; then
        warn "  $branch — its worktree $bwt is missing now; left alone"
      elif proc_in_dir "$(readlink -f "$bwt")"; then
        warn "  $branch — something works in its worktree $bwt now; left alone"
      elif ! git -C "$REPO" worktree remove "$bwt" >/dev/null 2>&1; then
        warn "  $branch — its worktree $bwt could not be removed; left alone"
      elif git -C "$REPO" update-ref -d "refs/heads/$branch" "$btip" >/dev/null 2>&1; then
        git -C "$REPO" config --remove-section "branch.$branch" >/dev/null 2>&1 || true
        echo "  ${GREEN}deleted${OFF} $branch and its worktree $bwt"
      else
        warn "  $branch — its worktree $bwt was removed, but git refused to delete the branch"
      fi
      continue
    fi
    # Only commits a merged PR and main do not hold go to the human
    # (branch_delete_merged).
    local rc=0
    branch_delete_merged "$branch" || rc=$?
    if [[ "$rc" == 0 ]]; then
      echo "  ${GREEN}deleted${OFF} $branch"
    elif [[ "$rc" == 2 ]]; then
      echo "  ${GREEN}deleted${OFF} $branch (squash-merged)"
    else
      warn "  $branch — git refused: it carries commits in neither main nor a merged PR"
      ask "  Force-delete it (git branch -D)? [y/n] " answer yn
      if is_yes "$answer"; then
        git -C "$REPO" branch -D "$branch" >/dev/null && echo "  ${GREEN}deleted${OFF} $branch"
      fi
    fi
  done <<< "$drop"
}

# The parts' branches of a feature being cleaned up (sclaude done): the parts
# were joined into the feature's branch, so each one goes once its commits
# are all in one of that branch's tips — its last, and the one it was moved
# off onto main after the merge (branch_align_merged), which alone holds the
# parts then — the local branch, and origin's as GitHub has it; one carrying
# more is kept, and said. Called only when the feature's branch itself went.
#
#   branches_parts_delete <feature tip>...   (names on stdin, one a line)
branches_parts_delete() {
  local part tip theirs
  # Held by any of the tips given; an empty one holds nothing.
  parts_held() {
    local commit="$1" t; shift
    for t; do
      [[ -n "$t" ]] && git -C "$REPO" merge-base --is-ancestor "$commit" "$t" 2>/dev/null && return 0
    done
    return 1
  }
  while IFS= read -r part; do
    [[ -n "$part" ]] || continue
    tip="$(git -C "$REPO" rev-parse -q --verify "refs/heads/$part" 2>/dev/null || true)"
    if [[ -n "$tip" ]]; then
      if parts_held "$tip" "$@"; then
        git -C "$REPO" branch -D "$part" >/dev/null 2>&1 || true
      else
        warn "  local branch $part kept: it carries commits the feature's branch did not take"
      fi
    fi
    # By its full name: a pattern also matches refs/heads/<x>/<part>.
    theirs="$(git -C "$REPO" ls-remote origin "refs/heads/$part" 2>/dev/null | cut -f1)"
    [[ -n "$theirs" ]] || continue
    if parts_held "$theirs" "$@"; then
      git -C "$REPO" push origin --delete "$part" >/dev/null 2>&1 \
        || warn "  could not delete origin/$part"
    else
      warn "  origin/$part kept: it carries commits the feature's branch did not take"
    fi
  done
}
