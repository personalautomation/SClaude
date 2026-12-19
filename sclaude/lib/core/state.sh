#!/usr/bin/env bash
#
# The repository and a feature's state: where the root is and which features are
# in progress.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

# This folder, for the writers of a feature's state: they change it through
# state_file.py (a lock and a whole-file write), and find it here — taken
# once, as the file is sourced, since a function cut out and run elsewhere
# (as the benches do) has no file of its own to look beside.
STATE_CORE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- the repository ----------------------------------------------------------

# The repository's main worktree — the one all the others branch off. We look for
# it from the current directory so that sclaude works from inside a feature's
# worktree too.
main_repo() {
  local common
  common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || return 1
  # The main worktree's .git lies inside the repository itself; for linked
  # worktrees git-common-dir points to the same place, so this is enough.
  dirname "$common"
}

# What an older sclaude left in a product, put where this one reads it.
#
# Everything sclaude keeps in a product moved into .sclaude/: a tree's working
# state from .feature/ to .sclaude/local/feature/, the config from
# .sclaude.json to .sclaude/config.json. The state is machine-local and moved
# here, in the main repository and every worktree, so a feature in flight is
# not lost. The config is tracked, and moving it is a change to the product,
# by its own pull request, so it is only said, every run, until it is done.
#
# Not while another sclaude runs: one started before the move reads its state
# from .feature/ and would lose it mid-step. And git is told to ignore the new
# place before anything lands there, since a tree made by an older sclaude
# excludes only .feature, and a step's `git add -A` would put the state files
# in its pull request.
layout_migrate() {
  local wt others=""
  while IFS= read -r wt; do
    [[ -d "$wt/.feature" && ! -e "$wt/.sclaude/local/feature" ]] || continue
    if [[ -z "$others" ]] && declare -F instruments_others >/dev/null; then
      others="$(instruments_others)" || others="none"
    fi
    if [[ -n "$others" && "$others" != "none" ]]; then
      info "  ${wt}/.feature stays where it is while another sclaude runs ($others)"
      continue
    fi
    declare -F scratch_hide >/dev/null && scratch_hide "$wt"
    mkdir -p "$wt/.sclaude/local" && mv "$wt/.feature" "$wt/.sclaude/local/feature" \
      && info "  moved ${wt}/.feature to .sclaude/local/feature (sclaude keeps its state there now)"
  done < <(git -C "$REPO" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p')
  if [[ -f "$REPO/.sclaude.json" && ! -f "$REPO/.sclaude/config.json" ]]; then
    warn "  $REPO has the old .sclaude.json, which sclaude no longer reads: no"
    warn "  regression, board or environments apply until it is .sclaude/config.json"
    warn "  (git mv .sclaude.json .sclaude/config.json, by the product's own pull request)."
  fi
  local old
  if declare -F envs >/dev/null && old="$(envs old "$REPO")"; then
    warn "  $old"
  fi
  return 0
}

require_repo() {
  REPO="$(main_repo)" || die "not a git repository: $(pwd)"
  [[ -n "$REPO" ]] || die "could not find the repository root"
  layout_migrate
  # The board's column and field names are the project's (project.sh).
  board_load
}

# --- a feature's state -------------------------------------------------------
#
# We read JSON with python rather than grep: a field may move, and a wrong value
# read silently here means launching the wrong step.

state_get() {
  local file="$1" path="$2"
  python3 - "$file" "$path" <<'PY' 2>/dev/null
import json, sys
try:
    with open(sys.argv[1]) as fh:
        node = json.load(fh)
except (OSError, ValueError):
    sys.exit(1)
for key in sys.argv[2].split('.'):
    if not isinstance(node, dict) or key not in node:
        sys.exit(1)
    node = node[key]
if node is None:
    sys.exit(1)
print(node if not isinstance(node, bool) else str(node).lower())
PY
}

# Every scalar field of a record at once, into an associative array the
# caller names, keyed by its dotted path: one python start where a function
# reading a dozen fields paid a dozen, some 25 ms each — the menu does it for
# every feature it lists. A missing or null field is absent, as state_get
# fails on it; true and false read as state_get prints them. Only for code
# that writes nothing to the record meanwhile: the copy does not follow the
# file. tests/state-file.py checks the paths read from `snap` as it checks
# state_get's.
#
#   local -A snap; state_snapshot "$state" snap
#   step="${snap[step]:-?}"
state_snapshot() {
  local __file="$1" __k __v
  local -n __into="$2"
  __into=()
  while IFS= read -r -d '' __k && IFS= read -r -d '' __v; do
    __into["$__k"]="$__v"
  done < <(python3 - "$__file" <<'SNAP' 2>/dev/null
import json, sys
try:
    with open(sys.argv[1]) as fh:
        data = json.load(fh)
except (OSError, ValueError):
    sys.exit(0)


def walk(node, path):
    if isinstance(node, dict):
        for key, value in node.items():
            walk(value, path + [str(key)])
    elif node is not None and not isinstance(node, list) and path:
        text = str(node).lower() if isinstance(node, bool) else str(node)
        sys.stdout.write(".".join(path) + "\0" + text + "\0")


walk(data, [])
SNAP
  )
}

state_set() {
  local file="$1" path="$2" value="$3"
  PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$file" "$path" "$value" <<'PY'
import json, sys
path, keys, value = sys.argv[1], sys.argv[2].split('.'), sys.argv[3]
import state_file
state_file.lock(path)
with open(path) as fh:
    data = json.load(fh)
node = data
for key in keys[:-1]:
    node = node.setdefault(key, {})
# Numbers as numbers: issue puts a number here, and cmd_new writes it as an int
# directly. As a string next to a number in the same field, the state would read
# differently depending on where the feature started from.
if value.isdigit():
    node[keys[-1]] = int(value)
else:
    node[keys[-1]] = {'true': True, 'false': False, 'null': None}.get(value, value)
state_file.write(path, data)
PY
}

# A new claude session id. Named in advance by every launch, so the id is in
# the state before the conversation exists and survives any way of leaving it.
new_session_id() {
  python3 -c 'import uuid; print(uuid.uuid4())'
}

# The claude conversations a step or a friction review ran in, for the summary
# in the issue.
#
#   session_runs <state> <node> open  <session>   before claude starts
#   session_runs <state> <node> end   <session>   after it exits
#   session_runs <state> <node> drop  <session>   it exited without a conversation
#   session_runs <state> <node> stall <session>   the same, kept as a record
#   session_runs <state> <node> close             the node closed; its last run did it
#   session_runs <state> <node> finish <session> [outcome]   end, then close
#
# <node> is a dotted path — `steps.review`, `friction.fix-preview-1` — and the
# list lives at <node>.runs, one entry per conversation. The same conversation
# entered several times is one entry: its start is the first entry, its end the
# last exit — `open` keeps a start it already has and `end` always overwrites.
# A new conversation is a new entry, and the summary shows each of them.
#
# JSON written directly rather than through state_set, which carries scalars
# only. The node's own `started`/`finished` stay as they were: metrics and the
# review's idle clock read them.
session_runs() {
  local file="$1" node="$2" op="$3" session="${4:-}" outcome="${5:-}"
  SCLAUDE_RUN="${SCLAUDE_RUN:-}" SCLAUDE_ABOUT="${SCLAUDE_ABOUT:-}" \
    PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$file" "$node" "$op" "$session" "$(date -Iseconds)" "$outcome" <<'PYRUN' 2>/dev/null || true
import json, sys
path, dotted, op, session, now, outcome = sys.argv[1:7]
import os
import state_file


def part_of(data):
    """The part a run is about: the state's (state_file.part_about), unless
    the caller names one (SCLAUDE_ABOUT_PART) — a part's demo is recorded
    after the state has moved on to the next part (demo_part, demo.sh)."""
    named = os.environ.get("SCLAUDE_ABOUT_PART", "")
    return {"part": named} if named else state_file.part_about(data)


state_file.lock(path)
with open(path) as fh:
    data = json.load(fh)
node = data
for key in dotted.split("."):
    node = node.setdefault(key, {})
runs = node.get("runs")
if not isinstance(runs, list):
    runs = []
    # A node that began before this field: its recorded session is the first
    # run, and it began when the node did.
    if op == "open" and session and node.get("session") == session and node.get("started"):
        runs.append({"session": session, "started": node["started"]})
mine = [r for r in runs if r.get("session") == session] if session else []
if op == "open":
    if not mine:
        runs.append({"session": session, "started": now})
        # The part of a feature built in parts this conversation works on
        # (state_file.part_about): the summary and the costs tell the parts apart.
        about = part_of(data)
        if about:
            runs[-1]["part"] = about["part"]
        # What it is about, where one node runs for more than one thing (a
        # demo refreshed, or a part's demo): the summary names it by this.
        if os.environ.get("SCLAUDE_ABOUT"):
            runs[-1]["about"] = os.environ["SCLAUDE_ABOUT"]
    # Resumed after a stall or a close on its marker: the conversation is
    # going now, whatever it did at the door or how it ended the first time.
    for r in mine:
        r.pop("stalled", None)
        r.pop("outcome", None)
        # When it was taken up again: a run that keeps its end (below) is
        # going once more while this is later than that end, and one whose
        # sclaude was killed is going again from now.
        r["resumed"] = now
        # A step rewound (step_rewind_to writes its done as false) and its
        # session resumed: the run that closed it is open again. Only there:
        # a retrospective resumed without an answer keeps its last end, and
        # its node has no done of its own.
        if node.get("done") is False:
            r.pop("done", None)
if op in ("end", "finish"):
    for r in mine:
        r["finished"] = now
        # A session ended by the orchestrator rather than by a person says why
        # — the review step's rotation: "fixes confirmed". Shown in the issue
        # in place of "interrupted", which is what an earlier row would read.
        # An end without one clears an earlier reason: a session closed on
        # its marker and resumed, then left by the person, was interrupted.
        if op == "end":
            if outcome:
                r["outcome"] = outcome
            else:
                r.pop("outcome", None)
if op == "drop":
    runs = [r for r in runs if not (r.get("session") == session and not r.get("finished"))]
if op == "stall":
    for r in mine:
        r["stalled"] = True
if op in ("close", "finish"):
    if runs:
        runs[-1]["done"] = True
        # For a friction review, what it came to (fixed, reviewed): the node's
        # own fields describe only the latest review, and an earlier row
        # would otherwise lose its answer.
        if outcome:
            runs[-1]["outcome"] = outcome
node["runs"] = runs
state_file.write(path, data)
# The same moment in the feature's history (history_add): runs keep one
# entry per conversation, and a conversation entered three times leaves its
# first start and its last end there — the history keeps every sitting.
if os.path.basename(path) == "state.json":
    row = {"at": now, "what": dotted, "op": op}
    if session:
        row["session"] = session
    if outcome:
        row["outcome"] = outcome
    if os.environ.get("SCLAUDE_RUN"):
        row["run"] = os.environ["SCLAUDE_RUN"]
    # What the session is about, where one node runs for more than one
    # thing (the status: the preview's, or the cycle's end).
    if os.environ.get("SCLAUDE_ABOUT"):
        row["about"] = os.environ["SCLAUDE_ABOUT"]
    # The part, as history_add says it (state_file.part_about).
    row.update(part_of(data))
    with open(os.path.join(os.path.dirname(path), "history.jsonl"), "a") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    # And on the feature's audit trail (audit.py), beside it.
    import audit
    audit.add(audit.tree_of(path), dict(row, kind="history"))
PYRUN
}

# A command a person ran on the feature at the terminal, once per process,
# in its history: one more time they stepped in. The feature is looked up
# from subshells too, so the process is told by its run id in the file (its
# pid and start, SCLAUDE_RUN, which every line carries: a pid alone comes
# round again) rather than by a variable.
history_command() {
  local state="$1/.sclaude/local/feature/state.json"
  [[ -t 0 && -n "${SCLAUDE_COMMAND:-}" && -n "${SCLAUDE_RUN:-}" ]] || return 0
  grep -qs "\"what\": \"command\".*\"run\": \"${SCLAUDE_RUN//./\\.}\"" "${state%/*}/history.jsonl" \
    && return 0
  history_add "$state" command "$SCLAUDE_COMMAND"
}

# The feature's history: one line of JSON per thing that began or ended, in
# the order it happened, beside its state — `.sclaude/local/feature/history.jsonl`.
# state.json keeps where each thing stands now, and loses the earlier times a
# stage was entered; this keeps them all. The process map plays a feature's
# way through the cycle from it (`history` in sclaude/lib/flow/process_history.py, which
# names the file again as HISTORY_FILE). session_runs writes the sessions'
# lines itself; everything else calls this.
#
#   history_add <state> <what> <op> [<key>=<value>…]
#
# <what> is a dotted name — regression.preview, fix.local, deploy.prod, qa,
# workshop — and <op> what happened to it: start, passed, failed, in, …
# A way taken on a map is an `edge` row (history_edge, below).
history_add() {
  local state="$1" what="$2" op="$3" extra="" kv value
  shift 3
  [[ -n "$state" && -d "${state%/*}" ]] || return 0
  # Which sclaude process wrote it (SCLAUDE_RUN, bin/sclaude): a run cut off
  # ends where its own last line is.
  [[ -n "${SCLAUDE_RUN:-}" ]] && set -- "$@" run="$SCLAUDE_RUN"
  # Which part of a feature built in parts (parts.sh) it happened in: `part`
  # the part's number while the parts are built or reviewed, `whole` while
  # the whole is checked and after the last part is in; with the
  # part's branch and pull request. Read only where the state holds parts,
  # and never over a part= the caller gave.
  local about
  if [[ " $* " != *" part="* ]] && grep -q '"parts": {' "$state" 2>/dev/null \
     && about="$(parts_about "$state")" && [[ -n "$about" ]]; then
    # shellcheck disable=SC2086
    set -- "$@" $about
  fi
  for kv in "$@"; do
    value="${kv#*=}"
    value="${value//\\/\\\\}"; value="${value//\"/\\\"}"; value="${value//[[:cntrl:]]/ }"
    extra+=", \"${kv%%=*}\": \"$value\""
  done
  local row
  row="$(printf '{"at": "%s", "what": "%s", "op": "%s"%s}' "$(date -Iseconds)" "$what" "$op" "$extra")"
  printf '%s\n' "$row" >> "${state%/*}/history.jsonl" 2>/dev/null
  # And on the feature's audit trail (audit.py), beside it; a
  # way taken on a map is the map's, not a thing that happened.
  [[ "$what" == edge ]] \
    || python3 "$STATE_CORE/audit.py" add "${state%/*}/../../.." \
         "${row%\}}, \"kind\": \"history\"}" 2>/dev/null
  return 0
}

# What history_add and session_runs say of the part a row is about: nothing
# for a feature not built in parts; `part=<n> part_branch=<b>` while part
# <n> is built; `part=whole` once every part is built: the whole checked,
# the parts joined, and the feature after. Words without spaces, one a field.
#
#   parts_about <state>
parts_about() {
  PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$1" <<'PY' 2>/dev/null || true
import json, sys
import state_file
try:
    data = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    sys.exit(0)
print(" ".join("%s=%s" % kv for kv in state_file.part_about(data).items()))
PY
}

# A way taken on one of the process maps, the moment the code takes it: the
# map's two places (their ids in sclaude/lib/flow/process_model.py), who took
# it and how, and what else is known then. The page plays the feature along
# these where they are, and says by each place who took the way into it;
# `tests/process.py` fails on a pair the maps do not draw, and on an arrow
# the maps draw that nothing writes and is not listed as seen only by others.
#
#   history_edge <state> <from> <to> <by> <how> [<key>=<value>…]
#
# <by>: person, setting (a machine's or a project's), sclaude (a check of its
# own), session (what a Claude session's report said), qa, github, none
# (nobody answered). <how>: where it came from — "terminal", "phone", "tab
# [n]", "dialog", "sclaude.leaks=off", "git merge-tree"… A note= says what was
# known (counts, context, the tests that were red); a pass's edge names its
# pass: session= (the workshop), key= (a friction review), stage= (a run).
history_edge() {
  local state="$1" from="$2" to="$3" by="$4" how="${5:-}"
  shift 5 2>/dev/null || shift $#
  [[ -n "$how" ]] && set -- how="$how" "$@"
  history_add "$state" edge "$from $to" by="$by" "$@"
}

# Once in a pass of the cycle's end: a way a later run would only take again
# on paper (the merge before the ship question, asked at every pass). A
# feature sent back since — to the review or the pull request (a rollback, the
# retrospective's code), or to the preview (main moved under QA or the merge
# wait) — takes it anew. The pattern names those places by their ids in
# process_model.py: a way back to another one goes in it too.
#
#   once_edge <tree> <from> <to> <by> <how> [<key>=<value>…]
once_edge() {
  edge_taken "$1" "$2" "$3" && return 0
  cycle_edge "$@"
}

# Where the newest written way into one of <place>s led: the place a
# feature stands on as its history has it, for a way back taken from wherever
# that is. Only those places count — the passes' maps (friction, the sync, a
# run) write into the same file meanwhile.
#
#   last_place <tree> <place>…
last_place() {
  local h="$1/.sclaude/local/feature/history.jsonl" to
  shift
  tac "$h" 2>/dev/null | sed -n 's/.*"what": "edge", "op": "[a-z0-9_]* \([a-z0-9_]*\)".*/\1/p' \
    | while read -r to; do
        [[ " $* " == *" $to "* ]] && { echo "$to"; break; }
      done
}

# Whether that way was taken in this pass, as once_edge counts it.
#
#   edge_taken <tree> <from> <to>
edge_taken() {
  local h="$1/.sclaude/local/feature/history.jsonl"
  # Process substitution rather than a pipe into grep -q, as in
  # environment_saved: grep stops at its first match, the reader gets
  # SIGPIPE, and under `set -o pipefail` (bin/sclaude) the pipeline fails —
  # so once the history outgrew the pipe's buffer a way taken read as not
  # taken, and once_edge wrote it again.
  [[ -f "$h" ]] && grep -qF "\"op\": \"$2 $3\"" \
    < <(tac "$h" | sed -n '/"op": "[a-z_]* \(review\|pr\|preview\)"/q;p')
}

# The same in a feature's tree.
#
#   cycle_edge <tree> <from> <to> <by> <how> [<key>=<value>…]
cycle_edge() {
  local wt="$1"
  shift
  history_edge "$wt/.sclaude/local/feature/state.json" "$@"
}

# The sessions directory in ~/.claude/projects: the worktree's path with
# everything but letters and digits replaced by a hyphen. Verified against every
# directory on this machine.
#
# This has already lived as three copies — in capture_plan, run_friction and
# collect_denials — and nothing stopped them diverging. Here we do without
# python: bash substitution does exactly the same, and no process is started per
# call.
transcript_dir() {
  local encoded="${1//[^a-zA-Z0-9]/-}"
  echo "$HOME/.claude/projects/$encoded"
}

# The tree's sessions directory, mirrored into the tree for a session that
# reads transcripts (the friction review, the retrospective); prints the
# mirror's path. Claude Code asks at every start whether to trust a directory
# passed with --add-dir that no session was started in, and ~/.claude/projects
# is one, so handing it over that way put a question before every such review.
# The tree is the session's own directory, trusted already. Hard links, so a
# feature's megabytes of transcripts take no room twice and go with the tree;
# a copy where the two are on different file systems.
# Made again at each launch, at the same path, so a resumed session finds
# what it was told.
transcripts_mirror() {
  local wt="$1" src dest
  src="$(transcript_dir "$wt")"
  dest="$wt/.sclaude/local/transcripts"
  scratch_hide "$wt"
  mkdir -p "$dest"
  if [[ -d "$src" ]]; then
    cp -alf "$src/." "$dest/" 2>/dev/null || cp -af "$src/." "$dest/" 2>/dev/null || true
  fi
  echo "$dest"
}

# The transcript a session's conversation lives in now, and its id.
#
# Claude Code may carry a conversation on under a new id while the process
# runs, in a new transcript that holds all of it (`chain` in session_end.py).
# sclaude keeps the id it launched with — in state.json, in the process's
# arguments, in SCLAUDE_SESSION — and finds the live transcript from it here.
# A missing transcript is printed as it would be named, as before.
#
#   session_transcript <dir> <session>   → the path
#   session_latest <dir> <session>       → the id that path is named by
SESSION_END_PY="$(cd "$(dirname "${BASH_SOURCE[0]}")/../cycle" && pwd)/session_end.py"
session_transcript() {
  local first="$(transcript_dir "$1")/$2.jsonl"
  python3 "$SESSION_END_PY" chain "$first" 2>/dev/null | tail -n 1 | grep . || echo "$first"
}

session_latest() {
  local path; path="$(session_transcript "$1" "$2")"
  path="${path##*/}"
  echo "${path%.jsonl}"
}

# Whether a recorded session id is live: prints it if the conversation took
# place, and nothing if it did not.
#
# The id is written before claude is launched, and not every launch survives as
# far as a conversation: should claude refuse to start — or hit a limit at the
# very start — the state keeps the id of a session that does not exist. From
# then on it is poison: a `--resume` on it exits with "No conversation found
# with session ID", and the resume branch is chosen precisely by a non-empty id,
# so returning will never work again. That is how one feature
# stood idle for a day.
#
# The boundary is the transcript file: every conversation that took place has
# one, and only those do. No file means there was no session, and the id must be
# forgotten rather than repaired; an empty one leads the caller into the
# first-launch branch.
#
# A separate function rather than a line inside run_step, because there is now
# more than one place: the cycle's step, the friction review, the epilogue. Every
# new place written afresh would breed the same trouble — and it has already cost
# a day of standing still.
live_session() {
  local wt="$1" session="$2"
  [[ -n "$session" && "$session" != "null" ]] || return 1
  [[ -f "$(transcript_dir "$wt")/$session.jsonl" ]] || return 1
  echo "$session"
}

# Did the session actually run, or did claude exit at the door?
#
# Both callers used to ask this of the wall clock — "did it live five seconds?"
# — and the clock answers a different question. It times the wrapper: the
# launch, the prompt being assembled, the process winding down. A session that
# died on entry can spend seven seconds doing that, and seven is more than five,
# so the check passed and the caller went on to close a review that had read
# nothing. That is how one feature got `fix-preview-3`: 0.2 seconds of
# conversation, not one word from the model, marked `done`.
#
# The transcript is the honest witness. A session that ran leaves at least one
# `assistant` record; one that refused leaves only the scaffolding — the mode,
# the title, the attachments. So we count assistant records, and the answer
# does not depend on how long anything took.
#
# No transcript at all also means it never ran: --session-id writes the file as
# the conversation starts, so its absence is not a timing race.
session_started() {
  local wt="$1" session="$2"
  local file
  file="$(session_transcript "$wt" "$session")"
  [[ -f "$file" ]] || return 1
  python3 - "$file" <<'PY'
import json, sys
try:
    with open(sys.argv[1]) as fh:
        for line in fh:
            try:
                if json.loads(line).get("type") == "assistant":
                    sys.exit(0)
            except ValueError:
                continue
except OSError:
    pass
sys.exit(1)
PY
}

# Which friction review is unfinished, if any: prints its key, or nothing.
#
# The reviews are kept per key — `friction.<step>` for a step's review,
# `friction.fix-<stage>-<n>` for a fixing session's — because one flat slot
# could hold only the latest: the review after step 3 overwrote the one after
# step 2, and its session id was gone. Nothing read that id afterwards, so the
# loss was invisible; it became visible the moment the issue's summary wanted
# to name every review.
#
# Five places ask "is something unfinished?" — run_friction, the action list,
# cmd_resume, cmd_friction, cmd_reset — and each of them used to read one key.
# Under the per-key shape that question is a scan, and a scan written five times
# is five chances to write it differently. Hence one function.
#
# Unfinished means: a session id was recorded and `done` is not true. That is
# the same pair the flat version tested, only now over every key.
friction_pending() {
  python3 - "$1" <<'PY' 2>/dev/null
import json, sys
try:
    with open(sys.argv[1]) as fh:
        reviews = json.load(fh).get("friction") or {}
except (OSError, ValueError):
    sys.exit(1)
# A dict of dicts is the new shape. The old flat one had "session" as a direct
# key, and a feature written by an older sclaude could still be in flight — it
# is reported under its own name so the caller resumes it rather than losing it.
if isinstance(reviews.get("session"), str) and not reviews.get("done"):
    print(reviews.get("after") or "?")
    sys.exit(0)
for key, node in reviews.items():
    if not isinstance(node, dict):
        continue
    if node.get("session") and not node.get("done"):
        print(key)
        sys.exit(0)
sys.exit(1)
PY
}

# The verdict a friction review left behind: prints `kind<TAB>note`, or nothing.
#
# The review decides the one thing no amount of reading the commits recovers:
# whether a restriction was lifted or confirmed as deliberate. A `git log` over
# the review's commits answers the first and is silent about the second — a
# review that read every entry, found each ban working as intended and changed
# nothing leaves no commit at all, and so left no trace in the issue beyond the
# word `reviewed`.
#
# So the review says it in words, as the last line it prints, and we read that
# line back out of its transcript. Not a file it writes: the review runs in
# sclaude's checkout with the feature's tree outside its scope, and widening that
# scope to let it write one bookkeeping file would hand the session that edits
# the orchestrator a writable path into the product — the very confusion
# _friction.py's log_path docstring records as having happened once already.
#
# The transcript is the same witness session_started uses, read the same way:
# assistant records, `message.content[]` blocks of type `text`. We take the
# LAST such line, because a session that was interrupted and resumed may have
# printed one per attempt and only the final one describes what was actually
# left behind.
friction_verdict() {
  local wt="$1" session="$2" file
  [[ -n "$session" && "$session" != "null" ]] || return 1
  file="$(session_transcript "$wt" "$session")"
  [[ -f "$file" ]] || return 1
  python3 - "$file" <<'PY' 2>/dev/null
import json, re, sys

# The kinds the prompts offer. Anything else is not a verdict: the model was
# quoting the instruction back, or writing about the line rather than printing
# it, and a wrong word here would reach the issue as though it were a decision.
KINDS = ("lifted", "deliberate", "deferred", "mixed")
PATTERN = re.compile(r"^\s*sclaude-verdict:\s*(\w+)\s*(?:[—:-]\s*(.*))?$")

found = None
try:
    with open(sys.argv[1], encoding="utf-8", errors="replace") as fh:
        for line in fh:
            # Cheap check before the parse, as in collect-denials.py: a review's
            # transcript is large and almost every line is not this one.
            if "sclaude-verdict" not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("type") != "assistant":
                continue
            content = (entry.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                for text_line in (block.get("text") or "").splitlines():
                    match = PATTERN.match(text_line)
                    if not match:
                        continue
                    kind = match.group(1).lower()
                    if kind in KINDS:
                        found = (kind, " ".join((match.group(2) or "").split()))
except OSError:
    sys.exit(1)

if not found:
    sys.exit(1)
print("%s\t%s" % found)
PY
}

# --- the epilogue's state ----------------------------------------------------
#
# The epilogue — the session that writes "Current status" to the issue and its
# parents — is the only thing with nowhere reliable to keep its state in the
# feature's tree. It runs before the cleanup, but one that broke off is finished
# later (`sclaude epilogue`), possibly after the cleanup has removed the tree
# along with state.json. And it can be interrupted exactly like everything else — and was
# interrupted silently: the feature is already `done`, the menu will not show
# it, and nobody learns that the section in the issue stayed as it was.
#
# So it has a file of its own — and that lies outside the repositories
# altogether: ~/.claude/sclaude/epilogue/<feature>.json.
#
# At first it lay in the repository itself, and that was a mistake. $REPO is the
# product's tree, foreign to sclaude: steps 2-4 work next to it, where a
# `git add -A` is an everyday thing, and a service directory with session ids
# would ride into somebody else's commit. A line in .gitignore would have to be
# kept in every repository sclaude looks after — and added there by us at that.
#
# In the home directory there is no such worry at all, and the place is right in
# meaning: this is one machine's state, exactly like the session transcripts that
# lie there too.
#
# The feature's name is in the file's name: it has already been through slugify,
# so it never contains a slash or dots — such a name will not lead out of the
# directory.
epilogue_dir() {
  echo "$HOME/.claude/sclaude/epilogue"
}

epilogue_state() {
  record_file "$(epilogue_dir)" "$1"
}

# <dir>/<slug>.json, made an empty record when it is missing or unreadable;
# prints its path. The epilogue's and the QA watch's records (watch_state).
#
#   record_file <dir> <slug>
record_file() {
  local dir="$1" file="$1/$2.json"
  mkdir -p "$dir" 2>/dev/null || return 1
  # We create not only a missing file but an unreadable one too. Its writes
  # are whole now (state_file.py renames a finished file over it), but a file
  # left empty or cut short by the old writes, a full disk or a hand would be
  # dead: state_get says nothing, state_set dies parsing the JSON, and the
  # session id is not written at all — that is, the epilogue becomes
  # unrecoverable again, from the very trouble this file was created for.
  if [[ ! -s "$file" ]] || ! python3 -c 'import json,sys; json.load(open(sys.argv[1]))' \
       "$file" 2>/dev/null; then
    echo '{}' > "$file" || return 1
  fi
  echo "$file"
}

# Remove the epilogue's state: it has done its work.
#
# This file's whole point is to survive an interruption. It has survived — or
# was not needed at all — and there is no longer any reason to keep it: nobody
# reads a closed record, neither pending_epilogues nor the menu nor the issue.
# Leaving it "just in case" would mean accumulating a file per completed feature
# for ever.
#
# Two callers come here: run_status, having closed the epilogue, and
# cmd_abandon — an abandoned feature has no use for a waiting epilogue.
#
# Silently and without dying: the file may be absent (the epilogue ran without
# state — epilogue_state did not get created), and that is no reason to bring
# down either the end of a successful cycle or the abandoning of a feature.
epilogue_forget() {
  local slug="$1"
  [[ -n "$slug" ]] || return 0
  # With the record's lock, which state_file.py makes beside it.
  rm -f "$(epilogue_dir)/$slug.json" "$(epilogue_dir)/$slug.json.lock" 2>/dev/null || true
}

# An unclosed epilogue's age as a human string: "2h ago", "3d ago". Needed in
# the offer to finish it: an interruption a minute ago and one last week are
# different news, and are decided differently.
epilogue_age() {
  local started="$1"
  [[ -n "$started" && "$started" != "null" ]] || { echo "at an unknown time"; return 0; }
  local then now delta
  then="$(date -d "$started" +%s 2>/dev/null)" || { echo "at an unknown time"; return 0; }
  now="$(date +%s)"
  delta=$((now - then))
  if   [[ "$delta" -lt 3600 ]];  then echo "$((delta / 60))m ago"
  elif [[ "$delta" -lt 86400 ]]; then echo "$((delta / 3600))h ago"
  else                                echo "$((delta / 86400))d ago"
  fi
}

# Every unclosed epilogue: prints "<slug>\t<file>", one per line.
# Empty output is normal: usually there are none at all.
pending_epilogues() {
  local dir file slug; dir="$(epilogue_dir)"
  [[ -d "$dir" ]] || return 0
  for file in "$dir"/*.json; do
    [[ -f "$file" ]] || continue
    # The file's very existence is the "waiting": a closed epilogue deletes its
    # own file. The check for done stays as insurance against a record left over
    # from the previous arrangement — it costs little, whereas working out later
    # "why the menu is offering something already done" costs a lot.
    [[ "$(state_get "$file" done || echo false)" == "true" ]] && continue
    [[ -n "$(state_get "$file" session || true)" ]] || continue
    slug="$(basename "$file" .json)"
    printf '%s\t%s\n' "$slug" "$file"
  done
}

# Every feature under sclaude's management: the worktrees that have a
# .sclaude/local/feature/state.json. Prints "<slug>\t<worktree>\t<step>", one line per
# feature. One python for every tree, where two state_get each cost the menu
# and every command naming a feature two process starts per tree. A feature
# with no name is left out and a missing step reads "?", as state_get has it.
list_features() {
  git -C "$REPO" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p' \
    | python3 -c '
import json, sys
for wt in sys.stdin.read().splitlines():
    try:
        with open(wt + "/.sclaude/local/feature/state.json") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        continue
    if not isinstance(data, dict) or data.get("feature") is None:
        continue
    step = data.get("step")
    step = "?" if step is None else str(step).lower() if isinstance(step, bool) else step
    print("%s\t%s\t%s" % (data["feature"], wt, step))
' 2>/dev/null
}

# Also where a recorded run (terminal.sh) is tied to the feature it works on,
# and its tab named for it: every command that names a feature comes through
# here.
#
#   feature_worktree <slug> [quiet]
feature_worktree() {
  local wt
  wt="$(list_features | awk -F'\t' -v want="$1" '$1 == want { print $2; found = 1 } END { exit !found }')" \
    || return 1
  # quiet: a report about the feature (cmd_flow), not work on it — the
  # terminal's record and the tab's title are left as they are.
  if [[ "${2:-}" != quiet ]]; then
    history_command "$wt"
    declare -F term_attach >/dev/null && term_attach "$wt"
    declare -F tab_title >/dev/null && tab_title "$1"
  fi
  printf '%s\n' "$wt"
}

# --- the cycle's record ------------------------------------------------------
#
# One line per finished feature, appended to ~/.claude/sclaude/cycles.jsonl
# before the worktree goes. Everything the cycle measured about itself lives in
# .sclaude/local/feature/state.json, and that file dies with the tree: until now no feature's
# timings, fixing attempts or friction verdicts outlived the clean-up, so the
# questions they answer — is the cycle getting faster, which step holds it up,
# are two fixing attempts enough — could not be asked at all.
#
# Outside every repository, for the reason epilogue_state and the QA watch are:
# $REPO is the product's tree, where steps 2-4 work and `git add -A` is an
# everyday thing, and a service file with timings would ride into somebody
# else's commit.
#
# Silent and never fatal. A record that cannot be written is a measurement lost,
# and losing one must not stand in the way of cleaning up a merged feature or
# abandoning a dead one. The whole call is best-effort down to the `|| true`.
#
# `outcome` says how the feature left — `done` for a merged one, `dropped` for
# an abandoned one. They are kept in the same file and must never be averaged
# together: an abandoned feature's timings describe a decision, not a cycle.
metrics_append() {
  local wt="$1" outcome="$2" state="$1/.sclaude/local/feature/state.json"
  [[ -f "$state" ]] || return 0
  # The product, named in the record: the state never carried it, and every
  # record said "repo": null — nothing to tell two products' records apart by.
  local repo="${REPO:-}"
  [[ -n "$repo" ]] || repo="$(cd "$wt" 2>/dev/null && main_repo)" || repo=""
  SCLAUDE_DEVELOPER="$(developer_name 2>/dev/null || true)" SCLAUDE_REPO="$repo" \
    python3 "$LIB/metrics/metrics.py" "$state" "$outcome" 2>/dev/null || true
  # To the product team's own repository, where its .sclaude/config.json names
  # one under `metrics` — this product's records only (metrics.py). In the
  # background: a push over the network has no business delaying the clean-up
  # of a merged feature, and a failure only means the next record carries this
  # one along with it.
  local dev url
  dev="$(developer_name 2>/dev/null || true)"
  url="$(project_get metrics "$repo" 2>/dev/null || true)"
  if [[ -n "$dev" && -n "$url" && -n "$repo" && -z "${SCLAUDE_NO_SYNC:-}" ]]; then
    ( python3 "$LIB/metrics/metrics.py" publish "$dev" "$url" "$repo" >/dev/null 2>&1 & )
  fi
  # A finished feature is when the DORA numbers move: rebuilt now, not at the
  # next stale start.
  dora_refresh "$repo" force
}

# The product's DORA page (dora.py), rebuilt in the background: `sclaude`
# asks on every conversational start, and dora.py does nothing while the page
# is younger than SCLAUDE_DORA_EVERY. `force` rebuilds whatever its age.
#
# Only where there is something to read it from — a Vercel link or a GitHub
# remote. A bench's repository has neither, and a process left running after
# the bench removed its tree is noise in every test that counts them.
# setsid, so neither the terminal closing nor a step's process group ending
# takes a minute of network calls down halfway.
dora_refresh() {
  local repo="$1" force="${2:-}"
  [[ -n "$repo" && -d "$repo/.git" && -z "${SCLAUDE_NO_SYNC:-}" ]] || return 0
  [[ -f "$repo/.vercel/project.json" ]] \
    || git -C "$repo" remote get-url origin 2>/dev/null | grep -q 'github\.com' \
    || return 0
  ( cd / && exec setsid python3 "$LIB/metrics/dora.py" refresh "$repo" ${force:+--force} \
      </dev/null >/dev/null 2>&1 & )
}
