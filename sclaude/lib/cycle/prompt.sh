#!/usr/bin/env bash
#
# A step's prompt: sclaude's own text with the gathered blocks put in,
# and what the product and the person add to it.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# A step's prompt lies as a file next to the script; we substitute the feature's
# name and, for the review step, the PR's number. We keep the prompts outside:
# they are edited more often than the logic.
#
# sclaude/lib/cycle/render_prompt.py does the assembling. sed used to do the
# substituting, and that was a mistake waiting to happen: in its replacement `&`
# means the whole matched text and `|` is the delimiter itself. Through
# <feature> that is unreachable (slugify leaves only [a-z0-9-]), but embedding
# gathered data in a prompt — the issue, the PR's checks, the manuals' tables of
# contents — is impossible with such a substitution at all.
#
# The values go as environment variables rather than arguments: an issue's body
# and a PR's list of comments run to kilobytes, and ARG_MAX does not stretch.
#
# The blocks are assembled right here, each best-effort: the gathering did not
# work, there is no network, there is no gh — the block is empty, and the prompt
# keeps its previous instruction inside itself.
render_prompt() {
  local step="$1" slug="$2" pr="${3:-}" issue="${4:-}" wt="${5:-}"
  local file="$PROMPTS/$step.md"
  [[ -f "$file" ]] || die "no prompt for step $step: $file"
  # The tree the product's settings are read in: the feature's, or the main
  # checkout's for a step that has none.
  local root="${wt:-${REPO:-.}}"

  local -x SCLAUDE_V_FEATURE="$slug"
  local -x SCLAUDE_V_PR="${pr:-—}"
  local -x SCLAUDE_V_ISSUE="$issue"
  # Where this feature's dev server is, for the prompts that send the session to
  # it. Every feature has its own now, so a constant here would send one
  # feature's checks to another's code. No tree — the status epilogue — has no
  # server, and the plain address is as good as any.
  local -x SCLAUDE_V_DEV_URL="http://localhost:3000"
  # The deferred file the friction note points at (deferred.sh).
  local -x SCLAUDE_V_DEFERRED="$(deferred_file "$root" "$slug")"
  local -x SCLAUDE_V_DEV_PORT="3000"
  # The product's manuals as its config names them, for the prompts to say
  # where they are rather than one product's pages.
  local -x SCLAUDE_V_MANUALS
  SCLAUDE_V_MANUALS="$(python3 "$LIB/cycle/manual_names.py" "$root" 2>/dev/null || true)"
  # And its own database, when it has one: the conditional paragraph about it
  # drops out of the prompt otherwise.
  local -x SCLAUDE_V_DB_API=""
  # The CLI the product runs its local database with (database.local.cli), so
  # the prompt names that command and not one stack's spelling of it.
  local -x SCLAUDE_V_DB_CLI=""
  [[ -n "$wt" ]] && declare -F db_cli >/dev/null && SCLAUDE_V_DB_CLI="$(db_cli "$wt")"
  # The product's own dev command, its test runner and its hosting, so the
  # prompt says only what holds for this product (dev_command, testRunner,
  # product_uses).
  local -x SCLAUDE_V_DEV_CMD="the dev command" SCLAUDE_V_PLAYWRIGHT="" SCLAUDE_V_VERCEL=""
  declare -F dev_command >/dev/null && SCLAUDE_V_DEV_CMD="$(dev_command "$root")"
  [[ "$(project_get testRunner "$root" 2>/dev/null || echo playwright)" == playwright ]] \
    && SCLAUDE_V_PLAYWRIGHT=1
  declare -F product_uses >/dev/null && product_uses vercel && SCLAUDE_V_VERCEL=1
  # The product's keys, which its sessions reach through the key broker
  # (key_broker.py): said only where it names them.
  local -x SCLAUDE_V_KEYS="" SCLAUDE_V_SECRETS_FILE="" SCLAUDE_V_VAULT=""
  if grep -q '"secrets"' "${REPO:-.}/.sclaude/config.json" 2>/dev/null; then
    SCLAUDE_V_KEYS=1
    # Keys in a vault or the product's workflow (secrets.via): no file.
    if declare -F secrets_via >/dev/null && secrets_via; then
      SCLAUDE_V_VAULT=1
    else
      SCLAUDE_V_SECRETS_FILE="$(python3 "$LIB/core/product_secrets.py" file "${REPO:-.}" 2>/dev/null)"
      [[ -n "$SCLAUDE_V_SECRETS_FILE" ]] || SCLAUDE_V_SECRETS_FILE="the file the product names under secrets"
    fi
  fi
  # The shared environment the feature works against, if it is not the local
  # one — the prompt then says what not to do there.
  local -x SCLAUDE_V_SHARED_DB=""
  [[ -n "$wt" ]] && declare -F db_shared_env >/dev/null \
    && SCLAUDE_V_SHARED_DB="$(db_shared_env "$wt" 2>/dev/null || true)"
  if [[ -n "$wt" && -f "$wt/.sclaude/local/feature/state.json" ]]; then
    SCLAUDE_V_DEV_URL="$(dev_address "$wt")"
    SCLAUDE_V_DEV_PORT="$(feature_port "$wt" || echo 3000)"
    local dbbase; dbbase="$(state_get "$wt/.sclaude/local/feature/state.json" db.base 2>/dev/null || true)"
    [[ -f "$wt/.sclaude/local/feature/db.env" && "$dbbase" =~ ^[0-9]+$ ]] \
      && SCLAUDE_V_DB_API="http://127.0.0.1:$((dbbase + 1))"
  fi
  # Where the project's review runs (project_review_mode): step 3 opens the
  # pull request labelled no-review unless it is GitHub's, and step 4 is told
  # when the findings come from this machine rather than from threads.
  local -x SCLAUDE_V_REVIEW_MODE SCLAUDE_V_NO_REVIEW="" SCLAUDE_V_REVIEW_LOCAL="" SCLAUDE_V_ACTIONS_OFF=""
  # While GitHub's review cannot run (review_fallback_set), a pull request
  # opened now is opened for the review here, labelled.
  [[ "$step" == pr && -n "$wt" ]] && declare -F review_fallback_inherit >/dev/null \
    && review_fallback_inherit "$wt" >&2
  SCLAUDE_V_REVIEW_MODE="$(project_review_mode "$wt")"
  [[ "$SCLAUDE_V_REVIEW_MODE" != "github" ]] && SCLAUDE_V_NO_REVIEW=1
  [[ "$SCLAUDE_V_REVIEW_MODE" == "local" ]] && SCLAUDE_V_REVIEW_LOCAL=1
  # <if:actions-off>: the Actions checks are out of the verdict — all but a
  # feature moved here for Claude's limit alone, or read in review blocks,
  # whose CI still runs (pr_view, in_blocks).
  [[ "$SCLAUDE_V_REVIEW_LOCAL" == 1 && "$(cut -f1 "$wt/.sclaude/local/feature/review-fallback" 2>/dev/null)" != quota ]] \
    && ! project_review_in_blocks "$wt" && SCLAUDE_V_ACTIONS_OFF=1
  # Whether step 2 records a demo (project_demo_mode): <if:demo> in code.md.
  local -x SCLAUDE_V_DEMO=""
  [[ "$(project_demo_mode "$wt")" == on ]] && SCLAUDE_V_DEMO=1
  # Whether /simplify runs (project_simplify_mode): <if:simplify> in code.md
  # alone, so it is read for step 2 alone — every step 2 session, a part's
  # included, over its own change. A prompt of another step that takes the
  # key widens the test below.
  # <if:polish>: step 4's polish round, owed while steps.review.polish is
  # `due` (review_polish_owe in review_gate.sh).
  local -x SCLAUDE_V_SIMPLIFY="" SCLAUDE_V_POLISH=""
  [[ "$step" == code && "$(project_simplify_mode "$wt")" == on ]] && SCLAUDE_V_SIMPLIFY=1
  [[ "$step" == review && -n "$wt" ]] && review_polish_is_due "$wt" && SCLAUDE_V_POLISH=1
  # <if:away> in review.md: [g] is on (review_go_on), so the session asks nothing and takes review.md's path instead.
  local -x SCLAUDE_V_AWAY=""
  [[ "$step" == review && -n "$wt" ]] && declare -F review_go_on >/dev/null \
    && review_go_on "$wt" && SCLAUDE_V_AWAY=1
  # A feature built in parts (parts.sh). <if:in-parts> while a part is built
  # (step 2): <part> of <parts>, its branch built on <part-base> — the part
  # before it, the feature's branch <umbrella> for part 1. <if:parts-built>
  # once every part is built: step 2 checks the whole on the last part's
  # branch. <if:parts-done> once the parts are one branch (parts_join): step
  # 3 opens the feature's pull request into main. <if:asks-accept>: the
  # session ends on the Accept question — every step 2 but a part's, unless
  # the project asks for a look at each part (`partAccept: each`), which also
  # brings back the part's demo. <if:part-alone> is the other side: a part's
  # session that ends on its own marker. <base> is main.
  local -x SCLAUDE_V_BASE="main" SCLAUDE_V_PART="" SCLAUDE_V_PARTS="" SCLAUDE_V_PART_TITLE=""
  local -x SCLAUDE_V_UMBRELLA="" SCLAUDE_V_IN_PARTS="" SCLAUDE_V_PARTS_DONE="" SCLAUDE_V_NOT_IN_PARTS=1
  local -x SCLAUDE_V_PARTS_DROPPED="" SCLAUDE_V_PARTS_BUILT="" SCLAUDE_V_PART_BASE="" SCLAUDE_V_ASKS_ACCEPT=1
  local -x SCLAUDE_V_PART_ALONE=""
  if [[ -n "$wt" && -f "$wt/.sclaude/local/feature/state.json" ]] \
     && declare -F parts_split >/dev/null && parts_split "$wt/.sclaude/local/feature/state.json"; then
    local pstate="$wt/.sclaude/local/feature/state.json"
    SCLAUDE_V_UMBRELLA="$(parts_umbrella "$pstate")"
    SCLAUDE_V_PARTS="$(parts_last "$pstate")"
    if parts_building "$pstate"; then
      SCLAUDE_V_IN_PARTS=1 SCLAUDE_V_NOT_IN_PARTS=""
      SCLAUDE_V_PART="$(parts_now "$pstate")"
      SCLAUDE_V_PART_TITLE="$(state_get "$pstate" "parts.$SCLAUDE_V_PART.title" 2>/dev/null || true)"
      SCLAUDE_V_PART_BASE="$(parts_below "$pstate" "$SCLAUDE_V_PART")"
      SCLAUDE_V_BASE="$SCLAUDE_V_UMBRELLA"
      if parts_unasked "$wt"; then
        SCLAUDE_V_ASKS_ACCEPT="" SCLAUDE_V_DEMO="" SCLAUDE_V_PART_ALONE=1
      fi
    else
      if parts_whole "$pstate"; then
        SCLAUDE_V_PARTS_BUILT=1
      else
        SCLAUDE_V_PARTS_DONE=1
      fi
      local dropped; dropped="$(state_get "$pstate" parts.dropped 2>/dev/null || true)"
      if [[ "$dropped" =~ ^[0-9]+$ ]]; then
        local total; total="$(state_get "$pstate" parts.total)"
        SCLAUDE_V_PARTS_DROPPED="$dropped-$total"
        [[ "$dropped" == "$total" ]] && SCLAUDE_V_PARTS_DROPPED="$dropped"
      fi
    fi
  fi
  # Auto mode drives the feature (auto_gates in auto_run.sh): <if:auto-run>
  # tells step 1 and step 2 that nobody answers — step 1's plan is taken as
  # approved once it is put up, and step 2 ends on its marker, not on the
  # Accept question (<if:asks-accept> off).
  # <if:not-auto-run>: a line that asks the person, left out under it.
  local -x SCLAUDE_V_AUTO_RUN="" SCLAUDE_V_NOT_AUTO_RUN=1
  if declare -F auto_gates >/dev/null && auto_gates; then
    SCLAUDE_V_AUTO_RUN=1 SCLAUDE_V_NOT_AUTO_RUN=""
    SCLAUDE_V_ASKS_ACCEPT=""
  fi
  # The polish round's scope (review_polish_base): <polish-base> is the head
  # step 2's /simplify left, and <if:polish-since> says so; otherwise the
  # whole change from origin/<base>.
  local -x SCLAUDE_V_POLISH_BASE="" SCLAUDE_V_POLISH_SINCE=""
  if [[ -n "$SCLAUDE_V_POLISH" ]]; then
    SCLAUDE_V_POLISH_BASE="$(review_polish_base "$wt")" && SCLAUDE_V_POLISH_SINCE=1 \
      || SCLAUDE_V_POLISH_BASE="origin/$SCLAUDE_V_BASE"
  fi
  # A pull request read in review blocks (review_blocks.sh), for review.md:
  # <if:in-blocks> while one is read, <block> of <blocks> — the last one the
  # seams — and <block-title>; the cut is review-blocks.json.
  local -x SCLAUDE_V_IN_BLOCKS="" SCLAUDE_V_BLOCK="" SCLAUDE_V_BLOCKS="" SCLAUDE_V_BLOCK_TITLE=""
  if [[ "$step" == review && -n "$wt" ]] && declare -F blocks_active >/dev/null && blocks_active "$wt"; then
    SCLAUDE_V_IN_BLOCKS=1
    # The block by its id, as the cut and the journal name it (its place
    # until a split moved the places); the seams by their place.
    local bk; bk="$(blocks_now "$wt")"
    SCLAUDE_V_BLOCK="$(blocks_id "$wt" "$bk")" SCLAUDE_V_BLOCKS="$(blocks_total "$wt")"
    SCLAUDE_V_BLOCK_TITLE="$(python3 -c 'import json,sys; b=json.load(open(sys.argv[1]))["blocks"]; k=int(sys.argv[2]); print(b[k-1]["title"] if k <= len(b) else "the seams between the blocks")' \
      "$(blocks_file "$wt")" "$bk" 2>/dev/null || echo "block $SCLAUDE_V_BLOCK")"
  fi
  local -x SCLAUDE_B_ISSUE_CONTEXT=""
  local -x SCLAUDE_B_MANUAL_TOC=""
  local -x SCLAUDE_B_PR_CONTEXT=""
  local -x SCLAUDE_B_FEATURE_IN_HISTORY=""
  local -x SCLAUDE_B_ISSUE_CHAIN=""
  local -x SCLAUDE_B_REVIEW_FIXED=""
  local -x SCLAUDE_B_ACCEPTANCE=""
  local -x SCLAUDE_B_USER_REQUEST=""
  local -x SCLAUDE_B_REOPENED=""
  # Filled by the caller rather than by the case below: a failed regression is
  # not a property of the step. The same failure reaches `code` from the local
  # stage and `review` from a deployed one, and only regression_fix knows which
  # stage failed and what it printed. Empty here means an ordinary launch, and
  # the block's line drops out of the prompt by itself.
  local -x SCLAUDE_B_REGRESSION="${SCLAUDE_B_REGRESSION:-}"

  case "$step" in
    plan)
      [[ -n "$issue" ]] && SCLAUDE_B_ISSUE_CONTEXT="$(
        python3 "$LIB/github/issue_context.py" "$issue" "$wt" 2>/dev/null || true)"
      SCLAUDE_B_MANUAL_TOC="$(python3 "$LIB/cycle/manual_toc.py" "$wt" 2>/dev/null || true)"
      ;;
    code)
      # What step 1 agreed with the human, read back from the issue rather than
      # carried in the plan. The plan holds a copy — step 1 puts the list at its
      # head — but the issue is where a correction lands: the human edits it in
      # GitHub, and the plan keeps saying what was agreed a week ago.
      #
      # Best-effort like every other block. No issue, no gh, no section — the
      # orchestrator could not write it after step 1, or the human's own
      # "Acceptance criteria" heading kept it from adding one — and the block is
      # empty, its line drops out of the prompt, and the step reads the criteria
      # out of the plan as it would have anyway.
      [[ -n "$issue" ]] && SCLAUDE_B_ACCEPTANCE="$(
        python3 "$LIB/cycle/acceptance.py" ${SCLAUDE_V_PART:+--part "$SCLAUDE_V_PART"} "$issue" "$wt" 2>/dev/null || true)"
      # The "User request" comment step 1 keeps. Step 2 adds to it what the
      # human asked for during development: without it that lived only in a
      # commit footer, and the issue went on describing the planned scope.
      [[ -n "$issue" ]] && SCLAUDE_B_USER_REQUEST="$(
        python3 "$LIB/github/issue_context.py" --request "$issue" "$wt" 2>/dev/null || true)"
      ;;
    pr)
      SCLAUDE_B_FEATURE_IN_HISTORY="$(python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
from pr_context import feature_in_history
sys.stdout.write(feature_in_history(sys.argv[2], sys.argv[3]))' "$LIB" "$wt" "$SCLAUDE_V_BASE" 2>/dev/null || true)"
      # The same plain list as step 2's. It goes into the pull request for the
      # code's reviewer; the boxes stay in the issue, where QA ticks them.
      [[ -n "$issue" ]] && SCLAUDE_B_ACCEPTANCE="$(
        python3 "$LIB/cycle/acceptance.py" ${SCLAUDE_V_PART:+--part "$SCLAUDE_V_PART"} "$issue" "$wt" 2>/dev/null || true)"
      # Back after the merge, for commits the retrospective left (retro.sh): the
      # feature's pull request is merged, and this one carries only them.
      [[ -n "$wt" ]] && SCLAUDE_B_REOPENED="$(retro_pr_block "$wt" 2>/dev/null || true)"
      ;;
    review)
      [[ -n "$pr" ]] && SCLAUDE_B_PR_CONTEXT="$(
        python3 "$LIB/review/pr_context.py" "$wt" "$pr" "$(gh_repo)" 2>/dev/null || true)"
      # The review a production rollback sent the cycle back to. No gate opens
      # it, so nobody else fills the block: without this the session got the
      # ordinary review prompt about a pull request it was told was open, with
      # no word of the failure, the rollback or the new pull request the fix
      # needs — and had nothing to fix.
      if [[ -z "$SCLAUDE_B_REGRESSION" && -n "$wt" ]] \
         && [[ "$(state_get "$wt/.sclaude/local/feature/state.json" reopened_by 2>/dev/null || true)" == "prod" ]]; then
        SCLAUDE_B_REGRESSION="$(regression_fix_block "$wt" prod 2>/dev/null || true)"
      fi
      # The same comment as step 2's: a thread can end in a change of scope,
      # and without it the issue went on describing the scope before it.
      [[ -n "$issue" ]] && SCLAUDE_B_USER_REQUEST="$(
        python3 "$LIB/github/issue_context.py" --request "$issue" "$wt" 2>/dev/null || true)"
      ;;
    status)
      # The directory for gh is the main repository rather than the feature's
      # tree: by this moment there is none. The deployment block is not
      # assembled here — run_status passes it ready, because it knows the
      # outcome of the blocks the human answered a minute ago.
      [[ -n "$issue" ]] && SCLAUDE_B_ISSUE_CHAIN="$(
        python3 "$LIB/github/issue_chain.py" "$issue" "$REPO" 2>/dev/null || true)"
      # The review's fixes, read for the session: told to read the pull
      # request for itself, a session did not, and a behaviour the review
      # changed was missing from the issue's Current behaviour.
      [[ -n "$pr" && "$pr" != null ]] && SCLAUDE_B_REVIEW_FIXED="$(
        python3 "$LIB/review/pr_context.py" --fixed "$REPO" "$pr" "$(gh_repo)" 2>/dev/null || true)"
      ;;
  esac

  # The paragraph on changing sclaude in the tree's workshop (workshop.sh):
  # the retrospective's alone among the steps' prompts. A step's session logs
  # what got in its way (friction.log), and its friction review changes
  # sclaude; `sclaude core-open` is refused it (forbidden-commands.py).
  local -x SCLAUDE_B_WORKSHOP=""
  case "$step" in
    retro|retro-again) SCLAUDE_B_WORKSHOP="$(workshop_rules "$wt")" ;;
  esac

  # The blocks reach render_prompt.py as files, not in its environment: a
  # variable is held to the same 128 KiB as an argument, and a pull request's
  # threads or an issue's comments outgrow it — exec then fails and the step
  # does not start. A block too long to sit in the prompt is spilled by
  # render_prompt.py into the feature's directory (SCLAUDE_SPILL_ROOT).
  local blocks name rc=0
  blocks="$(mktemp -d "${TMPDIR:-/tmp}/sclaude-blocks.XXXXXX")" \
    || die "could not assemble the prompt for step $step"
  for name in $(compgen -e SCLAUDE_B_); do
    printf '%s' "${!name}" > "$blocks/${name#SCLAUDE_B_}"
  done
  local spill=""
  [[ -n "$wt" && -d "$wt/.sclaude/local/feature" ]] && spill="$wt"
  ( for name in $(compgen -e SCLAUDE_B_); do unset "$name"; done
    SCLAUDE_BLOCKS_DIR="$blocks" SCLAUDE_SPILL_ROOT="$spill" \
      exec python3 "$LIB/cycle/render_prompt.py" "$file" "$PROMPTS" ) || rc=$?
  rm -rf -- "$blocks"
  (( rc == 0 )) || die "could not assemble the prompt for step $step"
  prompt_additions "$step" "${wt:-${REPO:-}}"
}

# What the product, and then the person, add to a prompt sclaude ships: the
# text of .sclaude/team/prompts/<step>.md and .sclaude/people/<name>/prompts/
# <step>.md in the tree, each under a heading naming its file. Appended, never
# put in place of sclaude's own text: the prompts carry markers and formats
# sclaude's code reads back, and a product that replaced one would stop
# receiving every later improvement to it. A rule that contradicts sclaude's
# is a change to sclaude, proposed as such.
#
#   prompt_additions <step> <tree>
prompt_additions() {
  local step="$1" tree="$2" name file who
  [[ -n "$tree" ]] || return 0
  name="$(developer_name 2>/dev/null || true)"
  for file in "$tree/.sclaude/team/prompts/$step.md" \
              ${name:+"$tree/.sclaude/people/$name/prompts/$step.md"}; do
    [[ -s "$file" ]] || continue
    if [[ "$file" == */team/* ]]; then who="This product adds"; else who="$name adds"; fi
    printf '\n\n---\n\n**%s** (`%s`):\n\n' "$who" "${file#"$tree"/}"
    cat "$file"
  done
}
