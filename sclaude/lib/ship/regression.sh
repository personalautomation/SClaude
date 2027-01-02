#!/usr/bin/env bash
#
# The regression run: the trace in the world that step 2 was missing. The
# gate that closes a step on it is in regression_gate.sh, the session that
# fixes a red one in regression_fix.sh.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# Three of the four steps close on something that exists outside the
# conversation — an approved plan, a pull request's number, a merged PR — and
# `code` closes on a human saying so. "The code is ready" is a judgement; a
# green test run is the evidence, and this is where it comes from.
#
# The same run is repeated after each deploy, where it answers a different
# question. Locally it asks whether the code is right; on preview and on
# production it asks whether the environment is — the build that was deployed,
# the database it reached, the keys it was given.
#
# No tokens are spent here. This is bash, npm and npx; Claude appears only when
# something fails, and the prompt for that is prompts/_regression-fail.md.

# Which stage runs what.
#
# The parts are named rather than listed as commands so the summary can print a
# short label next to a duration, and so a failure can say which part failed
# without quoting a command line back at the human.
#
# The suite is not given a list of specs per stage, and that is deliberate:
# which of its tests may run against a deployed host is the suite's own rule,
# kept in the one place that can enforce it. Naming them here would restate it,
# and the two copies would drift the first time a group is added.
#
# What the stages really differ by is one variable. E2E_BASE_URL absent means
# the dev server on this machine; set, it names a deployed host, and the suite
# works out the rest — which database the credentials reach, and whether it may
# write there.
#
# A second variable differs by person rather than by stage: SCLAUDE_DEV, the
# name from developer.sh. Two people running the suite against one shared
# database — `dev`, or the preview stage, which always does — each create and
# sweep test accounts there, and a sweep that cannot tell whose accounts are
# whose deletes the other person's in the middle of their run. The project
# decides what to do with the name; sclaude only makes sure every part sees it.
#
# Which parts each stage runs is the project's answer rather than ours, and it
# lives in `.sclaude/config.json` (project.sh). It used to be two strings here, and
# they were this one product's: a second repository would have needed the
# orchestrator edited rather than a file of its own. A project that describes no
# regression simply has none, and the gate says so instead of running a table
# that belongs to somebody else.

# What other processes are and which ports they hold, on Linux and macOS.
source "$(dirname "${BASH_SOURCE[0]}")/../core/procinfo.sh"

# How many fixing attempts one stage gets before the feature is handed back to
# the human. Two, because a test that does not come right in two goes usually
# means the wrong thing is being repaired — and because an unbounded loop
# spends sessions all night on a spec nobody is watching.
REGRESSION_MAX_ATTEMPTS="2"

# How many failed specs an e2e part may collect before it stops, handed to the
# suite as E2E_MAX_FAILURES; a project's config opts in by reading it as its
# runner's maxFailures (Playwright's), and one that does not runs whole.
#
# On 2026-10-26 a feature's local e2e ran 67 minutes instead of fifteen: its dev
# server answered 404 for every page under /pro, and each of 91 specs waited
# out its own timeout against it. The fixing session found the same specs green
# on a fresh server with no change to the code. Ten failures say as much about
# a broken server, or a broken branch, as ninety do; a fixing session reads the
# first few either way and runs the rest itself.
REGRESSION_E2E_MAX_FAILURES=10

# The command behind a named part, from the project's own config.
#
# The parts are named rather than listed as commands for the reason above — a
# summary prints `lint` beside a duration, not a command line — and the mapping
# from a name to a command is the project's to declare. `.sclaude/config.json` holds
# it under `commands`.
#
# `e2e` is the odd one: it takes the address. A deployed stage gives the
# project's own command E2E_BASE_URL rather than having a second command
# declared for it, because the two would drift and the difference between them
# is exactly one variable.
#
# A part with no command is a failure rather than a skip: regression_run stops
# loudly on it. A stage that lists a part the project does not describe is a
# config that disagrees with itself, and running the rest while quietly
# dropping one check is how a suite reports green on work it never did.
#
# Both variables are exported rather than prefixed: a project's command may be
# a chain (`npm run build:e2e && playwright test`), and `VAR=x a && b` gives the
# variable to `a` alone — for the address that meant the suite in the second
# half ran against localhost and reported a deployment green without looking at
# it. The export lives in the subshell the part runs in, and it is written into
# the command so the log's `$ …` line reproduces the run.
regression_command() {
  local part="$1" base="${2:-}" wt="${3:-}" stage="${4:-}" cmd dev
  cmd="$(project_command "$part" "$wt")" || return 1
  [[ -n "$cmd" ]] || return 1
  # `smoke` is the product's own few vital paths of the same suite
  # (project_stage_regression): it looks at the same host the same way.
  local browser=""
  regression_has_browser "$part" && browser=1
  # The gate's rerun of a red suite asks only the specs that failed
  # (REGRESSION_TESTS, one path:line a line, as regression_failed_specs
  # `all` printed them): the rest went green a minute ago on the same tree.
  if [[ -n "$browser" && -n "${REGRESSION_TESTS:-}" ]]; then
    local test args=""
    while IFS= read -r test; do
      [[ -n "$test" ]] && args+=" $(printf '%q' "$test")"
    done <<< "$REGRESSION_TESTS"
    [[ -n "$args" ]] && cmd="$cmd --$args"
  fi
  if [[ -n "$browser" && -n "$base" ]]; then
    cmd="export E2E_BASE_URL=$base; $cmd"
  fi
  # Not on production: its e2e is a read-only look of a few seconds, and a
  # stop there would save nothing.
  if [[ -n "$browser" && ( "$stage" == "local" || "$stage" == "preview" ) ]]; then
    cmd="export E2E_MAX_FAILURES=$REGRESSION_E2E_MAX_FAILURES; $cmd"
  fi
  dev="$(developer_name 2>/dev/null || true)"
  if [[ -n "$dev" ]]; then
    cmd="export SCLAUDE_DEV=$dev; $cmd"
  fi
  # The local stage runs against this feature's own database when it has one
  # (featuredb.sh). Sourced rather than exported by name, so the `$ …` line in
  # the log names the file a person can read, not a row of values.
  if [[ -z "$base" && -n "$wt" && -f "$wt/.sclaude/local/feature/db.env" ]]; then
    cmd="set -a; . $(printf '%q' "$wt/.sclaude/local/feature/db.env"); set +a; $cmd"
  fi
  # The preview stage runs against the credentials the deployment itself reads.
  # A feature on the local stack has its environment link pointing at the
  # local one — for its dev server's sake — and a suite seeding that database
  # while it looks at a deployed preview checks nothing. Switching the link
  # would pull the dev server off its stack, so the file of the environment
  # the product marks `deployed` is sourced instead, the way db.env is above;
  # a project's dotenv loading lets an already-set variable win. Only preview:
  # production is read-only by its host, and its credentials are never loaded.
  local previewenv=""
  [[ -n "$browser" && "$stage" == "preview" && -n "$wt" ]] \
    && previewenv="$(envs file "$wt" "$(envs deployed "$wt")")"
  if [[ -n "$previewenv" && -f "$previewenv" ]]; then
    cmd="set -a; . $(printf '%q' "$previewenv"); set +a; $cmd"
  fi
  # And against this feature's own dev server (feature_test_env says what the
  # suite is told; a step session has the same but PORT, dev_env_load). The
  # port is claimed first if the feature has none yet.
  if [[ -z "$base" && -n "$wt" && -f "$wt/.sclaude/local/feature/state.json" ]]; then
    local testenv
    if feature_port "$wt" >/dev/null && testenv="$(feature_test_env "$wt")" && [[ -n "$testenv" ]]; then
      cmd="export $testenv; $cmd"
    fi
  # A deployed stage names no local server, also where the run inherits one
  # (a fix session's environment, dev_env_load): the `$ …` line reproduces the
  # gate's run wherever it is run again.
  elif [[ -n "$base" ]]; then
    cmd="unset E2E_LOCAL_URL PORT SCLAUDE_DEV_URL SCLAUDE_FEATURE; $cmd"
  fi
  printf '%s' "$cmd"
}

# Which parts a stage runs.
#
# Only the local stage builds and checks the database and the bucket: a
# project's database checks refuse a protected environment outright, both
# create and delete real rows, and a build of a deployed
# commit has already happened on Vercel's side. What is left to ask a deployed
# host is what a browser sees.
#
# `migrations` and `schema` are in the local list although .githooks/pre-push
# runs both: `--no-verify` skips the hook entirely, and they cost seconds. Both
# fail open by construction — no CLI, no credentials, no network and they pass —
# so "this machine cannot answer" never turns into a red regression.
#
# What is deliberately NOT repeated here is the rest of checks.yml — check:bio,
# check:links, check:migrations:style. Those run on every pull request from the
# repository alone, and a second copy in the regression would cost minutes
# without answering anything new. typecheck, lint and build stay because they
# catch before the pull request exists, which is the whole point of a gate on
# step 2, and because this repository is private: Actions minutes come out of a
# monthly quota.
regression_parts() {
  local stage="$1" wt="${2:-}"
  case "$stage" in
    local|preview|prod) ;;
    # `rollback` is the confirmation run that follows a rollback: the same suite
    # against the same production host, asking a different question — whether
    # the release we went back to is serving properly. It is a stage of its own
    # rather than a second `prod` run so that its result cannot be mistaken for
    # the feature's: regression_status "$wt" prod goes on answering about the
    # feature, regression_gate's `passed` short-circuit cannot be tripped by it,
    # regression_red_label mints nothing for it, and regression_clear_mark and
    # regression_rewind leave it alone. Those four are guarded by tests, because
    # widening any of them would quietly turn a rollback's green into the
    # feature's.
    #
    # It borrows prod's list: the host is the same and so is the question's
    # shape, and a project declaring the two separately would be declaring the
    # same thing twice.
    rollback) stage="prod" ;;
    *) return 1 ;;
  esac
  project_regression_parts "$stage" "$wt"
}

# The parts worth running when nothing but the manuals changed since the tree
# last passed locally, or nothing when the whole suite is owed.
#
# The manuals are written in step 3, after step 2's green run, so every feature
# whose pull request touched them paid for a second full regression at the end
# of the review — four and a half minutes, nearly all of it e2e, for a page of
# prose. Skipping it outright would not do: a manual is TSX, and a typo in it
# breaks the build on its way to the preview deploy. So the checks that read
# the code run, and the suite that clicks through the product does not. A spec
# that opens the manuals is left out with it: docs/config.md, `regression`,
# says what that misses.
#
# The subset is the project's `regression.manual`, and there is no default: the
# names of a project's checks are its own, and a guess here would be one
# product's answer applied to another's repository. Absent or empty, the full
# suite runs, as it always did.
#
# Only a change that stands on top of the tested tree counts: `was` must be an
# ancestor of `now`, or the diff between them says nothing about what was run.
# And every changed path must be a declared manual — a regression test added in
# step 3 is not one, and it is exactly what the full suite is for. Renames are
# listed as their two paths: detected, a code file moved onto a manual's path
# would show only the manual, and the page it used to be would go untested.
regression_manual_parts() {
  local wt="$1" was="$2" now="$3" file changed parts
  [[ -n "$was" && "$was" != "null" && -n "$now" ]] || return 1
  git -C "$wt" merge-base --is-ancestor "$was" "$now" 2>/dev/null || return 1
  changed="$(git -C "$wt" diff --name-only --no-renames "$was" "$now" 2>/dev/null)" || return 1
  [[ -n "$changed" ]] || return 1
  # Through project_get, key by key as the parts below are read: a feature
  # adding `manuals` has them before the main checkout does.
  file="$(project_get manuals "$wt")" || return 1
  python3 - "$file" "$changed" <<'PY' 2>/dev/null || return 1
import json, sys
manuals = []
for line in sys.argv[1].splitlines():
    try:
        manuals.append(json.loads(line))
    except ValueError:
        pass
paths = {m.get("path") for m in manuals if isinstance(m, dict)}
changed = [line for line in sys.argv[2].splitlines() if line]
sys.exit(0 if paths and all(c in paths for c in changed) else 1)
PY
  parts="$(project_regression_parts manual "$wt")"
  [[ -n "$parts" ]] || return 1
  printf '%s' "$parts"
}

# Where a stage points the suite. Empty for local — the absence of the variable
# is what names localhost, and an empty string would not be the same thing.
#
# Production's address is the project's to declare, in `.sclaude/config.json`. It was
# read out of the product's own file of environments before, with the
# address itself as a literal fallback — which meant a repository that kept the
# answer anywhere else had its suite aimed at somebody else's production. Being
# wrong about which host is production means running a write-capable suite
# against it, so there is no fallback: unknown is reported as unknown.
regression_base_url() {
  local wt="$1" stage="$2"
  case "$stage" in
    local)   printf '' ;;
    preview) state_get "$wt/.sclaude/local/feature/state.json" regression.preview.url 2>/dev/null || true ;;
    prod|rollback)
      # From the project's own config. It used to be read out of this one
      # product's file of environments, with its address as a literal
      # fallback — so a second repository would have had its suite aimed at
      # somebody else's production. There is no fallback now: an unknown
      # address means the stage cannot run, which regression_run reports as
      # "could not run" rather than as a failure, and that is the honest answer.
      project_prod_url "$wt"
      ;;
  esac
}

# Production deployments that went live while a stage was running, one per line
# as "<url>\t<ready ms>". Exit 0 when there was at least one.
#
# Only production can be intruded on. The preview stage runs against the one
# immutable URL of this branch's own deployment, and nobody else's deploy
# changes what that URL serves. Production's address is an alias, and a
# colleague's `vercel --prod` in the middle of the run moves it: the suite then
# checks half one release and half another, and a red verdict may not be this
# feature's at all.
#
# That matters more here than anywhere, because a red production run is
# answered with an automatic rollback to the release before this feature — and
# with somebody else's release on top, that rollback would take theirs away as
# well. deploy.sh asks this before rolling anything back.
#
# Went live, not was created: a production deployment takes the alias when its
# build finishes, minutes after `vercel --prod` was typed. One created just
# before the run and ready in the middle of it is exactly the case this is
# for, and createdAt would miss it. And only READY ones: a build that failed or
# was cancelled never served anything, and counting it would keep a broken
# production from its rollback for no reason.
#
# The window is (started, finished]: this feature's own deployment was ready
# before its run started and is not an intrusion. What this cannot see is an
# alias moved without a new deployment (`vercel rollback`, `vercel promote`);
# those leave no ready time in the window. Unknown — no vercel, no times —
# answers no, the same as everywhere a listing is silent.
regression_deploy_intruded() {
  local stage="$1" started="$2" finished="$3"
  [[ "$stage" == "prod" && -n "$started" && -n "$finished" ]] || return 1
  vercel_prod_deployments 2>/dev/null \
    | STARTED="$started" FINISHED="$finished" python3 -c '
import datetime, os, sys
def ms(iso):
    return int(datetime.datetime.fromisoformat(iso).timestamp() * 1000)
try:
    lo, hi = ms(os.environ["STARTED"]), ms(os.environ["FINISHED"])
except ValueError:
    sys.exit(1)
found = False
for line in sys.stdin:
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 5 or parts[2] != "READY" or not parts[4].isdigit():
        continue
    if lo < int(parts[4]) <= hi:
        print("%s\t%s" % (parts[0], parts[4]))
        found = True
sys.exit(0 if found else 1)
' 2>/dev/null
}

# passed | failed | none — what the state remembers about a stage.
#
# `none` covers every way of not knowing: no state file, no run yet, a run that
# was killed before it could write its verdict. The gate treats all of those
# the same way, which is to run again.
regression_status() {
  local wt="$1" stage="$2" status
  status="$(state_get "$wt/.sclaude/local/feature/state.json" "regression.$stage.status" 2>/dev/null || true)"
  case "$status" in
    passed|failed) printf '%s' "$status" ;;
    *)             printf 'none' ;;
  esac
}

# Where the timings are kept, and why there.
#
# In the project rather than in the worktree: a worktree dies with the feature,
# and the whole value of these numbers is that the *next* feature starts with
# them. In the main repository's .git/sclaude/, next to the question channel,
# because nothing there is ever committed and nothing else writes to it.
#
# They used to live in tests/artifacts/, and were never there when wanted: that
# is Playwright's outputDir, which it empties at the start of every run. Every
# e2e — the regression's own, and each one a fixing session starts — deleted
# the file, so the next regression began with no estimates at all.
regression_timings_file() {
  local wt="$1" common
  common="$(git -C "${REPO:-$wt}" rev-parse --path-format=absolute \
    --git-common-dir 2>/dev/null)" || return 1
  [[ -n "$common" && -d "$common" ]] || return 1
  mkdir -p "$common/sclaude" 2>/dev/null || return 1
  echo "$common/sclaude/regression-timings.json"
}

# How many successful runs of a part the estimate is drawn from.
REGRESSION_TIMINGS_KEPT=5

# The expected seconds for one part of one stage, or nothing when it has never
# been timed. Silent on every kind of trouble: a missing file, bad JSON, a part
# that is new — an estimate is a courtesy, and a courtesy must not be able to
# stop a run.
#
# The median of the last few successful runs, not the last one alone. One cold
# build or one e2e that waited on a slow container would otherwise set the
# expectation for the whole next run; the median ignores a single outlier
# either way, where a mean is dragged by it. A bare number is the older format,
# one run long, and still reads.
regression_expected() {
  local wt="$1" stage="$2" part="$3" file
  # The gate's rerun of a few failed specs (REGRESSION_TESTS) runs them alone:
  # the whole suite's median said "expected 20m 16s" over one that took 25s.
  [[ -n "${REGRESSION_TESTS:-}" ]] && regression_has_browser "$part" && return 1
  file="$(regression_timings_file "$wt")" || return 1
  python3 - "$file" "$stage" "$part" <<'PY' 2>/dev/null
import json, sys
try:
    with open(sys.argv[1]) as fh:
        data = json.load(fh)
except (OSError, ValueError):
    sys.exit(1)
value = ((data.get(sys.argv[2]) or {}).get(sys.argv[3]))
runs = value if isinstance(value, list) else [value]
runs = sorted(v for v in runs if isinstance(v, (int, float)) and v > 0)
if not runs:
    sys.exit(1)
mid = len(runs) // 2
median = runs[mid] if len(runs) % 2 else (runs[mid - 1] + runs[mid]) / 2
print(int(round(median)))
PY
}

# Records what a part actually took, for the next runs to quote.
#
# Only successful parts: a part that failed usually failed fast — a typecheck
# error lands in seconds — and writing that down would tell the next run to
# expect three seconds for something that takes fifty.
regression_remember() {
  local wt="$1" stage="$2" part="$3" seconds="$4" file
  file="$(regression_timings_file "$wt")" || return 0
  PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$file" "$stage" "$part" "$seconds" "$REGRESSION_TIMINGS_KEPT" <<'PY' 2>/dev/null || true
import json, sys
import state_file
path, stage, part, seconds, kept = sys.argv[1:6]
try:
    with open(path) as fh:
        data = json.load(fh)
except (OSError, ValueError):
    data = {}
if not isinstance(data, dict):
    data = {}
runs = data.setdefault(stage, {}).get(part)
runs = runs if isinstance(runs, list) else ([runs] if isinstance(runs, int) else [])
runs.append(int(seconds))
data[stage][part] = runs[-int(kept):]
state_file.write(path, data, sort_keys=True)
PY
}

# The whole stage's expected seconds, summed from its parts. Empty when no part
# has a figure yet — the first run of a feature on a fresh machine says nothing
# rather than inventing a total out of the two parts it happens to know.
#
# `parts` is the list actually being run, when that is not the stage's own.
regression_expected_total() {
  local wt="$1" stage="$2" parts="${3:-}" part total=0 one known=0
  [[ -n "$parts" ]] || parts="$(regression_parts "$stage" "$wt" 2>/dev/null || true)"
  for part in $parts; do
    one="$(regression_expected "$wt" "$stage" "$part" || true)"
    [[ -n "$one" ]] || continue
    total=$((total + one))
    known=1
  done
  [[ "$known" -eq 1 ]] && printf '%s' "$total"
}

# Seconds as a human reads them. 56s, 4m 30s — never 270s, which has to be
# divided in the head at exactly the moment somebody is waiting.
regression_duration() {
  local total="$1"
  if [[ "$total" -lt 60 ]]; then
    printf '%ds' "$total"
  else
    printf '%dm %02ds' "$((total / 60))" "$((total % 60))"
  fi
}

# The specs that failed, from the log of the part's last attempt, for the line
# that says the run is red: "failed on e2e" alone names a ten-minute suite, and
# the title a spec was given is what tells a reader what broke.
#
# From the summary Playwright ends a run with, whichever reporter wrote the
# rest: it lists each spec that failed in the end, once, without its time, and
# keeps the flaky ones — failed, then passed on a retry — in a block of their
# own, which is not read:
#
#     2 failed
#       [chromium] › e2e/login.spec.ts:14:5 › Login › signs in ──────────
#       [chromium] › e2e/cart.spec.ts:8:3 › adds an item ────────────────
#     1 flaky
#
# A run cut off before its summary falls back to the `list` reporter's lines,
# "✘  12 [chromium] › e2e/login.spec.ts:14:5 › Login › signs in (3.2s)", minus
# those of a spec that passed on a retry after them. Either reads as
# "Login › signs in (login.spec.ts:14)": the first three, and how many more;
# nothing for a part whose log has neither.
#
# With `all`, every one of them as the suite's own command takes it back, its
# path whole and its line, one a line — "e2e/login.spec.ts:14" — for the
# gate's rerun to ask those specs alone (REGRESSION_TESTS).
#
#   regression_failed_specs <log> <first line of the attempt> [all]
regression_failed_specs() {
  python3 - "$1" "${2:-1}" "${3:-}" <<'PY' 2>/dev/null || true
import re, sys

path, start, every = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "all"
try:
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()[start - 1:]
except OSError:
    sys.exit(0)
lines = [re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line) for line in lines]

# "[project] › path:line:col › title", the project optional, the path ending
# at the first " › " so that a space inside it is the path's.
SPEC = re.compile(r"^(?:\[[^\]]*\] › )?((?:.*/)?([^/]+?)):(\d+)(?::\d+)? › (.+)$")

def named(text):
    m = SPEC.match(text.strip())
    if every:
        return "%s:%s" % (m.group(1), m.group(3)) if m else None
    return "%s (%s:%s)" % (m.group(4), m.group(2), m.group(3)) if m else text.strip()

names = []
summary = None
for i, line in enumerate(lines):
    if re.match(r"^\s+\d+ failed\s*$", line):
        summary = i
if summary is not None:
    for line in lines[summary + 1:]:
        if not re.match(r"^\s{4,}\S", line):
            break
        names.append(named(re.sub(r"\s*─+\s*$", "", line)))
else:
    MARK = re.compile(r"^\s+([✓✘])\s+\d+\s+(.*?)(?:\s+\(retry #\d+\))?(?:\s+\([\d.]+(?:ms|s|m|h)\))?\s*$")
    last = {}
    for line in lines:
        m = MARK.match(line)
        if m:
            spec = named(m.group(2))
            last.pop(spec, None)
            last[spec] = m.group(1)
    names = [spec for spec, mark in last.items() if mark == "✘"]

seen = []
for name in names:
    if name and name not in seen:
        seen.append(name)
if every:
    for name in seen:
        print(name)
elif seen:
    more = " (+%d more)" % (len(seen) - 3) if len(seen) > 3 else ""
    print("; ".join(seen[:3]) + more)
PY
}

# Rewrites one part's line in the list printed at the start of a run.
#
# The list stands above the cursor: the part being marked is as many lines up
# as there are parts after it, plus one. So the cursor climbs, clears, writes,
# and comes back down — which is the only way to show "this one is running now"
# without either reprinting the whole table or leaving the terminal silent.
#
# Without a terminal none of that is possible or wanted: escape codes in a
# piped log are rubbish, so the line is printed plainly and the list above it
# simply stays as it was.
#
# `say` is deliberately not used for the in-progress line: it also files the
# text into ASK_CONTEXT for the next question, and a line that is about to be
# overwritten has no business in the context a human is shown.
regression_line() {
  local stage="$1" parts="$2" part="$3" what="$4" seconds="$5" wt="${6:-}" tail="${7:-}"
  local text expected after=0 seen=0 p

  for p in $parts; do
    [[ "$seen" -eq 1 ]] && after=$((after + 1))
    [[ "$p" == "$part" ]] && seen=1
  done

  expected="$(regression_expected "$wt" "$stage" "$part" || true)"
  case "$what" in
    started)
      text="  ${BOLD}$part${OFF}${expected:+ ${DIM}(expected $(regression_duration "$expected"))${OFF}} → ${BLUE}Started${OFF}${tail:+ ${DIM}$tail${OFF}}"
      ;;
    done)
      text="  $part${expected:+ ${DIM}(expected $(regression_duration "$expected"))${OFF}} → ${GREEN}✓ Done${OFF} ${DIM}(took $(regression_duration "$seconds"))${OFF}"
      ;;
    failed)
      text="  $part${expected:+ ${DIM}(expected $(regression_duration "$expected"))${OFF}} → ${RED}✗ Failed${OFF} ${DIM}(after $(regression_duration "$seconds"))${OFF}"
      ;;
  esac

  if [[ -t 1 ]]; then
    # Up past the parts below this one, clear, write, and back down.
    printf '\033[%dA\033[2K%s\n' "$((after + 1))" "$text"
    [[ "$after" -gt 0 ]] && printf '\033[%dB' "$after"
  else
    printf '%s\n' "$text"
  fi
  # The finished line is what a question shown in a messenger should carry —
  # the one that is still running is not.
  [[ "$what" != "started" ]] && ask_note "$text"
  return 0
}

# Whether a deployed stage failed because the deployment is not serving.
#
# Two things have to hold, and neither alone is enough. The suite must have
# failed *entirely* — Playwright prints "Running N tests" and "N failed", and
# those two numbers matching is what "everything" means; a genuine regression
# nearly always leaves something passing. A suite stopped at its cap
# (REGRESSION_E2E_MAX_FAILURES) prints "M did not run" for the rest, and
# "K interrupted" for the specs other workers were still running when it
# stopped; then "everything" is the failed, the interrupted and the not-run
# adding up to what was to run, with nothing passed. And the address must answer with a
# server error or not answer at all, which is the part that says the fault is
# the deployment's rather than the branch's.
#
# Silent and false on anything unclear: no curl, no numbers in the log, a shape
# that does not parse. Calling a real failure "the environment" would send a
# red regression past the gate, which is worse than the session this saves.
regression_environment_broken() {
  local log="$1" base="$2" ran failed cut skipped passed code

  command -v curl >/dev/null 2>&1 || return 1

  ran="$(grep -oE 'Running ([0-9]+) tests' "$log" 2>/dev/null | grep -oE '[0-9]+' | head -1)"
  failed="$(grep -oE '^ *([0-9]+) failed' "$log" 2>/dev/null | grep -oE '[0-9]+' | head -1)"
  cut="$(grep -oE '^ *([0-9]+) interrupted' "$log" 2>/dev/null | grep -oE '[0-9]+' | head -1)"
  skipped="$(grep -oE '^ *([0-9]+) did not run' "$log" 2>/dev/null | grep -oE '[0-9]+' | head -1)"
  passed="$(grep -oE '^ *([0-9]+) passed' "$log" 2>/dev/null | grep -oE '[0-9]+' | head -1)"
  [[ "$ran" =~ ^[0-9]+$ && "$failed" =~ ^[0-9]+$ ]] || return 1
  [[ "${passed:-0}" -eq 0 ]] || return 1
  [[ "$ran" -gt 0 && "$ran" -eq $(( failed + ${cut:-0} + ${skipped:-0} )) ]] || return 1

  # 000 is curl's own "no answer at all" — a host that does not resolve or
  # refuses the connection is as broken as one returning 500.
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 20 "$base/" 2>/dev/null || echo 000)"
  [[ "$code" == "000" || "$code" =~ ^5 ]]
}

# Whether a preview answers with Vercel's sign-in wall rather than the app.
#
# A new Vercel project puts its previews behind Vercel Authentication, and a
# suite sent there meets a login page on every spec: a red regression no
# fixing session can turn green, and the gate would spend two on it. So the
# preview's address is asked once before the suite runs. The wall is told from
# the product's own 401 by Vercel's single sign-on in the answer — the
# `_vercel_sso` cookie, a redirect to vercel.com's `sso-api` or login — never
# by a status alone.
#
# A Protection Bypass for Automation lets the suite through with the header
# `x-vercel-protection-bypass`; where its secret is at hand
# (VERCEL_AUTOMATION_BYPASS_SECRET, in this environment or in the file of the
# deployed environment the suite is given), the probe sends it too, and a
# preview that lets it in is not walled. Sending it from the suite is the
# product's part (docs/troubleshooting.md, vercel-protection).
#
# Silent and false on anything unclear: no curl, no answer, a status that is
# not 3xx, 401 or 403.
regression_vercel_protected() {
  local base="$1" bypass="${2:-}" dir code
  command -v curl >/dev/null 2>&1 || return 1
  dir="$(mktemp -d)" || return 1
  local args=(-s -m 20 -D "$dir/head" -o "$dir/body" -w '%{http_code}')
  # The secret through a file of its own, not the command line, where any
  # local user's ps would read it.
  if [[ -n "$bypass" ]]; then
    ( umask 077; printf 'x-vercel-protection-bypass: %s\n' "$bypass" > "$dir/bypass" )
    args+=(-H "@$dir/bypass")
  fi
  code="$(curl "${args[@]}" "$base/" 2>/dev/null || true)"
  local walled=1
  # The files themselves, no pipe: under pipefail a grep -q that stops
  # early would make the pipe fail and the wall go unseen.
  if [[ "$code" =~ ^(3[0-9][0-9]|401|403)$ ]] \
     && grep -qiE '_vercel_sso|vercel\.com/sso-api|vercel\.com/login' "$dir/head" "$dir/body" 2>/dev/null; then
    walled=0
  fi
  rm -rf "$dir"
  return "$walled"
}

# The bypass secret the preview's suite would have, if any: sclaude's own
# environment, or the file of the environment the product marks `deployed`,
# which regression_command sources for the preview's suite.
regression_vercel_bypass() {
  local wt="$1" file
  file="$(envs file "$wt" "$(envs deployed "$wt" 2>/dev/null)" 2>/dev/null || true)"
  (
    if [[ -n "$file" && -f "$file" ]]; then
      set -a; . "$file" >/dev/null 2>&1; set +a
    fi
    printf '%s' "${VERCEL_AUTOMATION_BYPASS_SECRET:-}"
  )
}

# Whether a local e2e failed because the dev server stopped finishing pages.
#
# On 2026-10-09 a feature's local e2e failed on two specs that open `/`: nine
# /_next/image requests hung inside `next dev`, `load` never fired, and both
# timed out in page.goto. The server had been restarted right before the run —
# regression_run does that — and wedged during it. The fixing session spent a
# quarter of an hour finding that, restarted the server, and the whole suite
# passed with no change to the code.
#
# So the signature is narrow on purpose: every failure is page.goto running out
# of time, and nothing else failed. A failed assertion, a mix of the two, or a
# suite run with retries (each retry prints its own error, so the counts stop
# matching) is the branch's business, and the fixing session gets it as before.
#
# Only the last `=== e2e ===` section is read: the log holds every part of the
# run, and an earlier attempt must not answer for this one.
regression_server_wedged() {
  local log="$1" section failed errors gotos
  section="$(awk '/^=== e2e/ { buf = "" } { buf = buf $0 "\n" } END { printf "%s", buf }' \
    "$log" 2>/dev/null)" || return 1
  failed="$(grep -oE '^ *[0-9]+ failed' <<< "$section" | grep -oE '[0-9]+' | head -1)"
  [[ "$failed" =~ ^[0-9]+$ && "$failed" -gt 0 ]] || return 1
  errors="$(grep -cE '^ *Error: ' <<< "$section")"
  gotos="$(grep -cE '^ *Error: page\.goto: (Test timeout|Timeout) ' <<< "$section")"
  [[ "$errors" -eq "$failed" && "$gotos" -eq "$failed" ]]
}

# Whether the last local e2e stopped at REGRESSION_E2E_MAX_FAILURES.
#
# That many failures is what a broken dev server looks like whatever the specs
# assert: on 2026-10-26 it answered 404 for every page under /pro, and the
# failures were missing headings, missing buttons and locator timeouts — no
# page.goto among them, so regression_server_wedged did not see it. A branch
# that breaks that many specs is possible too; it pays for one more capped run
# on a fresh server, minutes, against an hour of a broken server waited out.
#
# Only the last `=== e2e` section counts, as in regression_server_wedged.
regression_stopped_early() {
  local log="$1"
  awk '/^=== e2e/ { buf = "" } { buf = buf $0 "\n" } END { printf "%s", buf }' "$log" 2>/dev/null \
    | grep -qE 'Testing stopped early after [0-9]+ maximum allowed failures'
}

# The local e2e against the run's own build rather than the dev server.
#
# On 2026-10-26 a project's suite took 9.5 minutes in four workers against its
# `next dev`, and 3.9 against `next start` on the build the run had made a
# minute before: the dev server, compiling and watching, was the whole limit.
# So a project may name, as `commands["e2e:server"]`, how its build is served.
# For the length of the e2e that server takes the feature's port, so the
# address, the cookies and anything allowed by origin stay what they were, and
# the dev server comes back after. Only when `build` ran earlier in the same
# run: a build left from some other day is not the code being judged.
#
# REGRESSION_SERVING_MARK says so to sclaude-proxy, which otherwise starts the
# dev server itself on finding the port closed — in the second between the two
# servers, that start would take the port from the build. ensure_dev clears
# it, and stops a build it finds serving: a dev server asked for later must not
# take the build for itself.
REGRESSION_SERVING_MARK=".sclaude/local/feature/serving-build"

# How the build is served: `commands["e2e:server"]` from the tree's own config,
# never the main checkout's. Every other key is read main first (project.sh),
# but whether a build can stand in for the dev server is a fact about the
# code on the branch — a build that does not identify its tree passes the
# port and cwd checks below and then fails the suite in its setup. So a
# branch begun before main learned to serve its build keeps the dev server.
regression_serve_command() {
  local wt="$1"
  [[ -n "$wt" && -f "$wt/.sclaude/config.json" ]] || return 1
  project_value "$wt/.sclaude/config.json" "commands.e2e:server"
}

# Brings the build up on the feature's port. 0 once it answers from this tree;
# otherwise the dev server is put back and 1 returned, for the suite to run
# against that as it always did.
regression_serve_build() {
  local wt="$1" serve port url log waited=0
  serve="$(regression_serve_command "$wt")" && [[ -n "$serve" ]] || return 1
  port="$(feature_port "$wt")" || return 1
  url="$(dev_address "$wt")"
  log="$wt/.sclaude/local/feature/e2e-server.log"
  touch "$wt/$REGRESSION_SERVING_MARK"
  stop_own_dev "$wt" >/dev/null 2>&1
  log_new "$wt" e2e-server.log e2e-server
  # Started the way ensure_dev starts the dev server, for the same reasons:
  # a session of its own, every stream closed, the feature's database and
  # address in its environment.
  ( cd "$wt" && dev_env_load "$wt" && dev_net_env && export PORT="$port" SCLAUDE_DEV_URL="$url" \
      && setsid --fork bash -c "$serve" > "$log" 2>&1 < /dev/null & ) >/dev/null 2>&1
  # A minute: `next start` is up in well under a second, and anything slower
  # is a server that will not come.
  while (( waited < 120 )); do
    if curl -s -o /dev/null -m 2 "http://127.0.0.1:$port/" 2>/dev/null \
       && dev_in_tree "$(dev_cwd "$(dev_pid "$port")")" "$wt"; then
      return 0
    fi
    sleep 0.5
    waited=$((waited + 1))
  done
  regression_serve_dev "$wt"
  return 1
}

# Puts the dev server back where the build was.
regression_serve_dev() {
  local wt="$1"
  stop_own_dev "$wt" >/dev/null 2>&1
  rm -f "$wt/$REGRESSION_SERVING_MARK"
  ensure_dev "$wt" >/dev/null 2>&1
}

# Every run's log is a file of its own, named by its stage (log_new), and
# regression.log a link to the latest: the gate runs a red stage again before a
# fixing session, and the two runs side by side are that session's best
# evidence — a spec red in both is no flake.
REGRESSION_LOG_DIR=".sclaude/local/feature/logs/regression"

# One run of one stage. Returns 0 when every part passed.
#
# The log is .sclaude/local/feature/regression.log, beside dev.log and friction.log: a
# link to this run's own file (log_new), so it holds this run alone —
# the previous run's output under the same headings is what makes a log
# unusable in a hurry — and the runs before it are still there to compare. The worktree outlives production now — remind_prod cleans up last
# — so this file is still there when a prod failure has to be read.
#
# The phase within a run is not remembered anywhere. A killed run starts again
# from the first part: the parts are minutes each, and resuming into the middle
# of a suite whose earlier half may no longer hold is a guess about state that
# cannot be checked.
#
# `only` replaces the stage's list for this one run — regression_gate passes
# the project's `regression.manual` when nothing but the manuals changed, and
# the red part with the parts after it when it runs a red stage again.
#
# One run on the machine at a time, whichever feature it belongs to: see
# lock.sh. On 2026-10-06 one feature's local e2e timed out while another's work loaded the
# machine beside it, and a fixing session went on proving the code innocent.
#
# The dev server is restarted inside the queue, right before the parts: a
# restart is a compile, and another feature's suite running meanwhile is what
# the queue is for.
#
# Only the runs that load the machine wait: a full local run and a preview's
# e2e. A run of `only` without the suite (regression_has_browser) is a few
# seconds of reading the code; one with it — the gate's rerun of a red e2e —
# loads the machine as a whole run does, and waits; production and
# the check after a rollback are about a live site, and must not stand behind
# another feature's ten-minute suite; and a stage with nothing to run has
# nothing to queue for.
regression_run() {
  local wt="$1" slug="$2" stage="$3" only="${4:-}" rc lock_pid=""
  local lock_file="${DEV_REGISTRY:-}/.regression.lock"

  local parts="" queue=""
  [[ "$stage" == local || "$stage" == preview ]] && parts="$(regression_parts "$stage" "$wt" 2>/dev/null)"
  [[ -n "$parts" && -n "${DEV_REGISTRY:-}" ]] && { [[ -z "$only" ]] || regression_has_browser "$only"; } \
    && declare -F lock_take >/dev/null && queue=1
  while :; do
    # Before the machine's queue: a feature waiting for the preview database
    # must not hold up every other suite. A product with no migrations has
    # nobody to wait for there.
    [[ "$stage" == preview && -n "$parts" && -n "$(project_migrations_dir "$wt")" ]] && preview_turn_take "$wt" shared
    [[ -n "$queue" ]] || break
    # The holder note's words are read by the bot (HOLDER_NOTE in
    # keepawake/sessions.py): a live pid there is this run alive.
    lock_take lock_pid "$lock_file" "$slug, the $stage regression" "a regression"
    # A laptop that slept in this queue may have lost the database: both again.
    [[ "$stage" == preview ]] && turn_lost "$PREVIEW_TURN" preview-database || break
    lock_release "$lock_pid" "$lock_file"
  done

  # The local stage checks this feature's own server and database, and either
  # may have been stopped for idling while the session worked (sclaude-proxy).
  # Brought up here rather than left to the suite: Playwright's webServer would
  # race the proxy's own start for the same port, and nothing would bring the
  # database back for check:rls at all. A no-op when both are already up.
  #
  # Not for a run of `only` without the suite: those are the checks that read
  # the code, and waiting for a server and a database nobody will ask would
  # spend part of the time the shorter run exists to save. A rerun from a red
  # e2e asks both, so it has them restarted as a whole run does.
  #
  # And restarted first, not merely found running. A server that has been up
  # through hours of step work is not the one the suite should judge the code
  # by: one `next dev` had wedged its /_next/image optimiser for a single width,
  # every request for those images hung, `load` never fired, and two landing
  # specs timed out on code nothing was wrong with. A whole fixing session went
  # on finding that and restarting the server by hand — without dev_env_load,
  # which this also replaces. A restart costs under a second, and the suite
  # compiles its pages on first hit either way.
  #
  # A restart before the run does not cover a server that wedges during it —
  # one did, on 2026-10-09, minutes after this one. That case is
  # regression_server_wedged's, and regression_run_body retries e2e on it.
  if [[ "$stage" == "local" ]] && { [[ -z "$only" ]] || regression_has_browser "$only"; } \
     && declare -F ensure_dev >/dev/null; then
    declare -F stop_own_dev >/dev/null && stop_own_dev "$wt"
    ensure_dev "$wt"
  fi

  regression_run_body "$wt" "$slug" "$stage" "$only"
  rc=$?
  declare -F lock_release >/dev/null && lock_release "$lock_pid" "$lock_file"
  [[ "$stage" == preview ]] && preview_turn_end
  return "$rc"
}

# Whether a list of parts drives the product in a browser (e2e, or its
# `smoke`): such a run, whole or a rerun of a few parts, loads the machine
# and asks the feature's server.
regression_has_browser() {
  [[ " $1 " == *" e2e "* || " $1 " == *" smoke "* ]]
}

# The run itself, inside the queue regression_run holds.
#
# REGRESSION_BUILT, set by the gate for its rerun from a part after `build`,
# says the build that part made in the red run is the tree's still, and may be
# served to e2e (regression_serve_build) without building again.
regression_run_body() {
  local wt="$1" slug="$2" stage="$3" only="${4:-}"
  local state="$wt/.sclaude/local/feature/state.json"
  local log="$wt/.sclaude/local/feature/regression.log"
  local base parts part cmd failed="" failed_specs="" passed=0
  local started part_started part_total rc retried why served from
  # The tree under test, taken before the run rather than after it: a change
  # made while the suite ran was not tested, and must not be called green.
  local tree; tree="$(regression_tree "$wt")"

  parts="$(regression_parts "$stage" "$wt")" || { warn "  unknown regression stage: $stage"; return 1; }
  if [[ -n "$only" ]]; then parts="$only"; fi
  base="$(regression_base_url "$wt" "$stage")"

  # A project that describes no regression for this stage has none, and that is
  # a fact about the project rather than a failure of the branch. 2 is the code
  # for "could not run": the gate spends no fixing session on it, because there
  # is nothing for a session to repair — no amount of editing the code conjures
  # a suite nobody has declared.
  if [[ -z "$parts" ]]; then
    echo ""
    local own="$stage"
    [[ "$own" == rollback ]] && own=prod
    if [[ ( "$own" == preview || "$own" == prod ) \
          && "$(project_stage_regression "$own" "$wt")" == none ]]; then
      info "  No $stage regression: ${own}Regression is none in the project config ($SELF config)."
      return 2
    fi
    info "  No $stage regression: .sclaude/config.json describes none for this project."
    [[ -f "${REPO:-$wt}/.sclaude/config.json" ]] \
      || info "  There is no .sclaude/config.json at all — \`$SELF new\` offers to write one."
    return 2
  fi

  # A deployed stage with no address is not a failed regression — it is a
  # regression that cannot be run at all, and saying "failed" would send a
  # session off to fix the tests. Preview writes its address in remind_prod; if
  # it is missing, the deploy is what did not happen.
  if [[ "$stage" != "local" && -z "$base" ]]; then
    warn "  no address for the $stage regression — skipping it."
    [[ "$stage" == "preview" ]] && info "  It is written by the preview deploy; deploy first."
    # Said so the person can tell a project with no production from a
    # siteUrl forgotten: project_prod_suite_declined goes on past the first.
    if [[ "$stage" != "preview" ]]; then
      local prod_env; prod_env="$(environment_production "$wt")"
      if [[ -n "$prod_env" ]]; then
        info "  '$prod_env', production in .sclaude/config.json, has no siteUrl; set one if that is not on purpose."
      else
        info "  .sclaude/config.json singles out no production environment: mark one protected (of several, the one on https)."
      fi
    fi
    # 2, not 1: "could not run" is not "ran and failed". The gate tells them
    # apart because only the second is worth a fixing session — a missing
    # address means the deploy did not happen, and no amount of editing the
    # code will conjure one. Returning 1 here sent Claude off to repair a
    # deployment that was never made.
    return 2
  fi

  # A preview behind Vercel's sign-in wall cannot be tested by any suite, so
  # it is said before one runs (regression_vercel_protected), with 2 for the
  # same reason as above: no edit to the code opens the wall. Only where the
  # product uses Vercel.
  if [[ "$stage" == "preview" && -n "$base" ]] && product_uses vercel "$wt" \
     && regression_vercel_protected "$base" "$(regression_vercel_bypass "$wt")"; then
    echo ""
    warn "  The preview $base answers with Vercel's sign-in page:"
    warn "  Vercel Authentication protects it, and the suite would test that page."
    info "  Turn it off for previews (vercel project protection disable --vercel-authentication),"
    info "  or give the suite a Protection Bypass for Automation, then run it again."
    info "  what to do: https://sclaude.dev/help/#vercel-protection" >&2
    return 2
  fi

  # The plan, before anything runs.
  #
  # A regression takes minutes, and until now it said so only in hindsight: a
  # line appeared once a part had finished, so the terminal sat silent through
  # the longest one and looked hung. The preview stage made that plain — its
  # single e2e part ran ten minutes with nothing on screen.
  #
  # So the whole list is printed up front with what each part is expected to
  # take, the current one is marked as it starts, and its line is rewritten
  # when it ends. Timings are the median of this project's last successful runs.
  # The dev server was restarted by regression_run, before the queue.
  local total_expected; total_expected="$(regression_expected_total "$wt" "$stage" "$only" || true)"
  echo ""
  echo "${BOLD}${BLUE}── $(phase_title regression "$stage")${total_expected:+ (expected $(regression_duration "$total_expected"))} ──${OFF}"
  [[ -n "$base" ]] && info "   $base"
  local own_stage="$stage"
  [[ "$own_stage" == rollback ]] && own_stage=prod
  if [[ "$own_stage" == preview || "$own_stage" == prod ]] && [[ -z "$only" ]]; then
    local word; word="$(project_stage_regression_word "$own_stage" "$wt")"
    [[ -n "$word" ]] && info "   ${own_stage}Regression: $word"
  fi

  local one added=""
  # Said above the list, not beside a part: each part's line is rewritten as
  # it runs. On a whole stage only: a run of a few parts (`only` — the
  # manual list, one part again) takes them from another list or none, and
  # the whole run before it named the stage's.
  [[ -z "$only" ]] && added="$(project_regression_added "$stage" "$wt" 2>/dev/null || true)"
  [[ -n "$added" ]] && info "   this branch adds to main's list: $added"
  for part in $parts; do
    one="$(regression_expected "$wt" "$stage" "$part" || true)"
    printf '  %s%s\n' "$part" \
      "${one:+ ${DIM}(expected $(regression_duration "$one"))${OFF}}"
  done

  log_new "$wt" regression.log "$stage"
  state_set "$state" "regression.$stage.status" running
  # The run's own pid, for the bot to believe "running" only while it lives
  # (regression_alive in keepawake/sessions.py): a kill leaves the status.
  state_set "$state" "regression.$stage.pid" "$$"
  # What the person said of the last red (`sclaude return` on a held
  # production) was for the fix it led to, which is this run's to judge.
  state_set "$state" "regression.$stage.reason" null
  state_set "$state" "regression.$stage.started" "$(date -Iseconds)"
  history_add "$state" "regression.$stage" start
  case "$stage" in
    local)   history_edge "$state" r_local reg_local sclaude "" stage=local ;;
    preview) history_edge "$state" r_preview preview_ok sclaude "" stage=preview ;;
    prod)    history_edge "$state" r_prod prod_ok sclaude "" stage=prod ;;
  esac
  state_set "$state" "regression.$stage.failed_at" null
  state_set "$state" "regression.$stage.failed_tests" null
  # And the previous run's finishing time, or the state reads as a run that
  # ended before it began: started 13:56, finished 09:21.
  state_set "$state" "regression.$stage.finished" null
  # The blocked note is deliberately NOT cleared here, though an earlier version
  # of this did exactly that. It is addressed to the human, and clearing it at
  # the head of the run meant the gate destroyed the message on its way to
  # re-deriving it: four minutes of suite, a fixing session, the same paragraph
  # written again. It is cleared where it is answered — by the gate, once the
  # human says to run again — and kept in regression.notes (blocked_note_keep).

  regression_notify_start "$slug" "$stage" "$base" "$(wc -w <<< "$parts")" "$total_expected"

  started="$(date +%s)"
  for part in $parts; do
    # A part in the table with no command arm is a typo, and skipping it
    # silently is the worst of the answers: the run reports green having
    # quietly not made one of its checks. So it stops, loudly — a table and a
    # case statement that disagree is a thing to fix now rather than to
    # discover in a month by noticing the arithmetic never added up.
    if ! cmd="$(regression_command "$part" "$base" "$wt" "$stage")"; then
      warn "  ✗ $part — no command for this part."
      warn "    It is named in the stage's list but has no arm in"
      warn "    regression_command; the run stops rather than reporting green"
      warn "    on a check it never made."
      info "    what to do: https://sclaude.dev/help/#no-part-command" >&2
      regression_end "$wt" "$stage" "$parts" failed "$part"
      regression_notify_done "$slug" "$stage" "$part" "$passed" "$(wc -w <<< "$parts")" \
        $(( $(date +%s) - started )) "no command for this part"
      return 1
    fi
    part_started="$(date +%s)"

    # The part's line is rewritten in place: it was printed in the list above,
    # and now it says which one is running. Only with a terminal — under a pipe
    # the escape codes would be rubbish in a file, so there the line is simply
    # printed again.
    #
    # `regression_line` counts how far up this part's line is: the parts after
    # it are still below, so the cursor climbs past them.
    regression_line "$stage" "$parts" "$part" started "" "$wt"

    {
      echo ""
      echo "=== $part ==="
      echo "\$ $cmd"
      echo ""
    } >> "$log"

    # The whole run in the worktree, with the output going to the log and
    # nowhere else: a Playwright run prints hundreds of lines, and the point of
    # the table above is that it does not.
    #
    # In the background, so the line can be kept alive while it runs. The first
    # fix printed the list of parts up front, which answers "how long is this"
    # for the local stage's eight — but a deployed stage has exactly one part,
    # `e2e`, and it is the ten-minute one. One line saying `Started` and then
    # silence is what "looks hung" meant the second time.
    #
    # So the log is watched while the part runs. Playwright's `list` reporter
    # writes a line per finished spec and announces the total up front, so the
    # count is a grep over the growing file — five milliseconds, cheap enough
    # for a tick a second.
    #
    # At most twice, for e2e on the local stage alone: once more on a fresh dev
    # server when every failure was a page that never finished loading — see
    # regression_server_wedged — or when the suite stopped at its cap of
    # failures — see regression_stopped_early. The second attempt runs the
    # whole command again rather than only the failed specs: a project may
    # declare it as a chain, and a whole green suite is what the fixing session
    # would have proved.
    retried="" why="" served=""
    if [[ "$stage" == "local" && "$part" == "e2e" ]] \
       && [[ " $parts " == *" build "* || -n "${REGRESSION_BUILT:-}" ]] \
       && [[ -n "$(regression_serve_command "$wt" 2>/dev/null)" ]]; then
      if regression_serve_build "$wt"; then
        served=1
      else
        echo "--- e2e: the build did not come up under e2e:server (.sclaude/local/feature/e2e-server.log); running against the dev server" >> "$log"
      fi
    fi
    while :; do
      from=$(( $(wc -l < "$log") + 1 ))
      ( cd "$wt" && eval "$cmd" ) >> "$log" 2>&1 < /dev/null &
      local part_pid=$!
      if [[ -t 1 ]]; then
        local total done_n failed_n spin=0 frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
        while kill -0 "$part_pid" 2>/dev/null; do
          # `grep -c` prints 0 and exits 1 when nothing matches, so `|| echo 0`
          # appends a second zero and the variable becomes "0\n0". A newline in
          # the tail breaks the rewriting outright: the extra line moves the
          # cursor and every later `\033[NA` climbs to the wrong row.
          #
          # Read from where this attempt began, or a retry counts the first
          # attempt's specs as its own.
          total="$(tail -n +"$from" "$log" 2>/dev/null | grep -oE 'Running ([0-9]+) test' \
            | grep -oE '[0-9]+' | head -1)" || total=""
          done_n="$(tail -n +"$from" "$log" 2>/dev/null \
            | grep -cE '^[[:space:]]+[✓✘][[:space:]]+[0-9]+' | head -1)"
          [[ "$total" =~ ^[0-9]+$ ]] || total=""
          [[ "$done_n" =~ ^[0-9]+$ ]] || done_n=0
          # And how many of those failed, so a run going wrong says so before
          # it ends. A suite in several workers prints the same one line per
          # finished spec, in the order they finish, so both counts hold.
          failed_n="$(tail -n +"$from" "$log" 2>/dev/null \
            | grep -cE '^[[:space:]]+✘[[:space:]]+[0-9]+' | head -1)"
          [[ "$failed_n" =~ ^[1-9][0-9]*$ ]] || failed_n=""
          regression_line "$stage" "$parts" "$part" started "" "$wt" \
            "${frames:spin:1} $(regression_duration $(( $(date +%s) - part_started )))${total:+ · $done_n/$total}${failed_n:+ · $failed_n failed}"
          spin=$(( (spin + 1) % 10 ))
          sleep 1
        done
      fi
      wait "$part_pid"
      rc=$?
      why=""
      if [[ "$rc" -ne 0 && "$stage" == "local" && "$part" == "e2e" && -z "$retried" ]] \
         && declare -F ensure_dev >/dev/null; then
        if regression_server_wedged "$log"; then
          why="every failure was a page that never loaded"
        elif regression_stopped_early "$log"; then
          why="it stopped at $REGRESSION_E2E_MAX_FAILURES failures"
        fi
      fi
      if [[ -n "$why" ]]; then
        retried=1
        {
          echo "--- e2e: $why; restarting the server and running e2e again"
          echo ""
          echo "=== e2e (again, on a fresh server) ==="
          echo "\$ $cmd"
          echo ""
        } >> "$log"
        regression_line "$stage" "$parts" "$part" started "" "$wt" \
          "$why — restarting the server, running again"
        if [[ -n "$served" ]] && regression_serve_build "$wt"; then
          :
        else
          served=""
          declare -F stop_own_dev >/dev/null && stop_own_dev "$wt" >/dev/null 2>&1
          ensure_dev "$wt" >/dev/null 2>&1
        fi
        continue
      fi
      break
    done
    [[ -n "$served" ]] && regression_serve_dev "$wt"
    part_total=$(( $(date +%s) - part_started ))
    local load_after; load_after="$(load_one || true)"
    echo "--- $part: $(regression_duration "$part_total"), load ${load_after:-?} on $(nproc 2>/dev/null || echo ?) CPUs" >> "$log"

    if [[ "$rc" -eq 0 ]]; then
      passed=$((passed + 1))
      regression_line "$stage" "$parts" "$part" done "$part_total" "$wt"
      # Only a successful part is remembered. A failed one usually failed fast
      # — a typecheck error lands in seconds — and writing that down would tell
      # the next run to expect three seconds for something that takes fifty.
      #
      # Two features' runs no longer overlap (the queue in regression_run), and
      # the load each part leaves in the log says what else the machine was
      # doing; the median of the last runs takes care of a single slow one.
      #
      # Not a retried one either: its time is two runs of the suite.
      # Nor a run of a few failed specs (REGRESSION_TESTS): its time is theirs.
      [[ -n "$retried" || -n "${REGRESSION_TESTS:-}" ]] \
        || regression_remember "$wt" "$stage" "$part" "$part_total"
    else
      regression_line "$stage" "$parts" "$part" failed "$part_total" "$wt"
      failed="$part"
      failed_specs="$(regression_failed_specs "$log" "$from")"
      # Every failed spec, path and line, for the gate's rerun to ask those
      # alone — from Playwright's summary, so only where it is the runner,
      # and not from a run cut off at its cap of failures: those are what a
      # broken server looks like, and the rerun needs the whole suite.
      if regression_has_browser "$part" && ! regression_stopped_early "$log" \
         && [[ "$(project_get testRunner "$wt" 2>/dev/null || echo playwright)" == playwright ]]; then
        local failed_tests; failed_tests="$(regression_failed_specs "$log" "$from" all)"
        [[ -n "$failed_tests" ]] && state_set "$state" "regression.$stage.failed_tests" "$failed_tests"
      fi
      # We stop at the first failure. The parts are ordered cheapest first, and
      # a failing typecheck makes everything after it noise — the session that
      # comes next has one thing to fix, not a page of consequences.
      break
    fi
  done

  local elapsed; elapsed=$(( $(date +%s) - started ))
  local count; count="$(wc -w <<< "$parts")"

  # "Everything failed" on a deployed stage is a statement about the deployment,
  # not about the code.
  #
  # This happened on the first real run: preview answered 500 to every request
  # because the project's Supabase variables were never set for that
  # environment, and all twenty specs timed out. The gate called it a red
  # regression and opened a session to repair the tests — which could not have
  # helped, since nothing was wrong with them.
  #
  # So: a deployed stage whose whole suite failed, against an address that is
  # not serving, is reported as "could not run" rather than "ran and failed".
  # Return 2 is the same answer a missing address gives, and the gate already
  # knows not to spend a fixing session on it.
  if [[ -n "$failed" && "$stage" != "local" && -n "$base" ]] \
     && regression_environment_broken "$log" "$base"; then
    # Told apart from a red by prod_red_hold, which then asks for the run
    # again rather than for a rollback.
    regression_end "$wt" "$stage" "$parts" unrunnable "$failed"
    echo ""
    # Said to the phone by regression_notify_done, in a line of its own.
    warn_here "  Every spec failed and $base is not serving."
    warn_here "  That is the environment, not the code — no fixing session will help."
    info "     log: .sclaude/local/feature/regression.log"
    regression_notify_done "$slug" "$stage" "$failed" "$passed" "$count" "$elapsed" "" "$base"
    return 2
  fi

  echo ""
  if [[ -n "$failed" ]]; then
    regression_end "$wt" "$stage" "$parts" failed "$failed"
    # The terminal's line; the topic hears it from regression_notify_done,
    # once, with a sound — through the feed too it came twice.
    warn_here "  ── $passed/$count, $(regression_duration "$elapsed") · failed on $failed${failed_specs:+: $failed_specs}"
    info "     log: .sclaude/local/feature/regression.log"
    regression_notify_done "$slug" "$stage" "$failed" "$passed" "$count" "$elapsed" "$failed_specs" "" "$log"
    return 1
  fi

  state_set "$state" "regression.$stage.tree" "${tree:-null}"
  regression_end "$wt" "$stage" "$parts" passed
  case "$stage" in
    local)   history_edge "$state" reg_local r_on sclaude "the suite" stage=local note="$passed/$count green" ;;
    preview) history_edge "$state" preview_ok r_on sclaude "the suite" stage=preview note="$passed/$count green" ;;
    prod)    history_edge "$state" prod_ok r_on sclaude "the suite" stage=prod note="$passed/$count green" ;;
  esac
  echo "  ${GREEN}── $passed/$count, $(regression_duration "$elapsed") — green.${OFF}"
  regression_notify_done "$slug" "$stage" "" "$passed" "$count" "$elapsed"
  return 0
}

# How a run ended, in the state, its log's runs.tsv and the history:
#   regression_end <wt> <stage> <parts> passed|failed|unrunnable [<failed part>]
# Each way out sets every field, so a mark an earlier run left (unrunnable
# stays through a run started from its hold) never outlives the next end.
regression_end() {
  local wt="$1" stage="$2" parts="$3" outcome="$4" failed_at="${5:-}"
  local state="$wt/.sclaude/local/feature/state.json"
  state_set "$state" "regression.$stage.status" "$([[ "$outcome" == passed ]] && echo passed || echo failed)"
  state_set "$state" "regression.$stage.unrunnable" "$([[ "$outcome" == unrunnable ]] && echo true || echo null)"
  state_set "$state" "regression.$stage.failed_at" "${failed_at:-null}"
  log_end "$wt" regression.log "$outcome" "$stage: $parts"
  state_set "$state" "regression.$stage.finished" "$(date -Iseconds)"
  history_add "$state" "regression.$stage" "$outcome"
}

# The two messages a run sends, one line each in the shape every session's
# start and end take (phase_line): the start quiet, the end quiet when green
# and with a sound when red. Silent by construction when there are no
# credentials — sclaude-notify exits zero without them — so nothing here has to
# ask whether Telegram is set up. They are the topic's one account of the run:
# the terminal's own lines about it stay there.
#
#   regression_notify_start <slug> <stage> <base> <parts> [<expected seconds>]
#   regression_notify_done <slug> <stage> <failed part> <passed> <count> <seconds> [<specs> [<base> [<log>]]]
#
# The failed part empty is green; a base given is a stage that could not run,
# its address not serving. A red part that names no specs — a typecheck, a
# build — brings the last lines of its log instead, the one thing that says
# whether it needs looking at now.
regression_notify_start() {
  local slug="$1" stage="$2" base="$3" parts="$4" expected="${5:-}"
  notify_feature "$slug" --quiet \
    "$(phase_line started regression "$stage")${base:+ ($base)} · $parts $([[ "$parts" == 1 ]] && echo part || echo parts)${expected:+, expected $(regression_duration "$expected")}" \
    2>/dev/null || true
}

regression_notify_done() {
  local slug="$1" stage="$2" failed="$3" passed="$4" count="$5" elapsed="$6" specs="${7:-}" base="${8:-}" log="${9:-}"
  local took; took="$passed/$count, $(regression_duration "$elapsed")"
  if [[ -n "$base" ]]; then
    notify_feature "$slug" \
      "$(phase_line "could not run" regression "$stage") · every spec failed and $base is not serving — the environment, not the code" \
      2>/dev/null || true
  elif [[ -n "$failed" ]]; then
    local tail=""
    [[ -z "$specs" && -n "$log" ]] && tail="$(grep -v '^[[:space:]]*$' "$log" 2>/dev/null | tail -5)"
    notify_feature "$slug" "$(phase_line failed regression "$stage"), on $failed${specs:+: $specs} · $took${tail:+
$tail}" 2>/dev/null || true
  else
    notify_feature "$slug" --quiet "$(phase_line finished regression "$stage"), green · $took" \
      2>/dev/null || true
  fi
}
