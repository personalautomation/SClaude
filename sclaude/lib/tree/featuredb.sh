#!/usr/bin/env bash
#
# A feature's own local Supabase.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.
#
# Two features working against one local database see each other's schema — a
# migration written in one lands under the other — and a `db reset` in one wipes
# the other's data. So a feature whose environment is the project's local stack
# gets a stack of its own: its own containers, its own volumes, its own block of
# ports. The rewriting of the config and the environment file it leaves behind
# are in feature_db.py; this file decides when, and runs the CLI.
#
# What a project declares, in .sclaude/config.json:
#
#   "database": { "local": {
#       "environment": "localdb",           the environment that means "local"
#       "exclude": ["studio", …],           containers a feature does not need
#       "setup": "npm run seed",            run once, on a new stack
#       "env": { "NEXT_PUBLIC_SUPABASE_URL": "API_URL", … },
#       "cli": "npx --yes supabase"         optional; this is the default
#   } }
#
# `env` maps the project's variable names to the keys `supabase status -o env`
# prints. The result is .sclaude/local/feature/db.env, and every process sclaude starts in the
# feature — the dev server, the regression, the claude session — sources it.
# A project's own dotenv loading must let an already-set variable win, or the
# file's values would be overwritten by .env.local's shared ones.
#
# No declaration, no stack: the feature keeps whatever .env.local points at, as
# before.

# What other processes are and which ports they hold, on Linux and macOS.
source "$(dirname "${BASH_SOURCE[0]}")/../core/procinfo.sh"

# The blocks of ports stacks are given, ten each. Well clear of the main stack's
# 54320-54329 and of the dev servers' 3100-3199.
DB_BLOCK_FIRST=55000
DB_BLOCK_LAST=55990
# Feature stacks the removal left on the machine, in the main checkout (db_left).
STACKS_LEFT=".sclaude/local/stacks-left"

db_cli() {
  local cli; cli="$(project_tree_first database.local.cli "$1" 2>/dev/null || true)"
  echo "${cli:-npx --yes supabase}"
}

# Should this tree have a stack of its own right now?
#
# Not the main repository: its stack is the one everybody already has, on the
# ports in its own config. Not under a pinned DEV_PORT — that is the integration
# bench, which must not start containers. And only while the tree's environment
# is the local one: a feature on the shared cloud project has nothing local to
# isolate.
db_wanted() {
  local wt="$1" want
  [[ "$wt" != "${REPO:-}" ]] || return 1
  [[ -z "${DEV_PORT_PINNED:-}" ]] || return 1
  [[ -f "$wt/supabase/config.toml" ]] || return 1
  want="$(project_get database.local.environment "$wt" 2>/dev/null || true)"
  [[ -n "$want" ]] || return 1
  [[ "$(environment_current "$wt")" == "$want" ]]
}

# The TCP port ranges Windows keeps from everybody, as "start-end" words: on
# WSL, Docker Desktop cannot publish a port in one ("ports are not available
# … /forwards/expose returned unexpected status: 500"), though nothing listens
# there. WinNAT reserves such ranges at boot, wherever the dynamic range is,
# and they can cover most of the blocks below. Nothing where netsh.exe is not
# on the PATH — Linux, macOS, WSL without interop. A `netsh.exe` that is a
# shell function — the tests' stand-in — is called as it is.
windows_excluded_ports() {
  command -v netsh.exe >/dev/null 2>&1 || return 0
  if [[ "$(type -t netsh.exe)" == "function" ]]; then
    netsh.exe int ipv4 show excludedportrange protocol=tcp
  else
    timeout 10 netsh.exe int ipv4 show excludedportrange protocol=tcp 2>/dev/null
  fi | tr -d '\r' | awk '$1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ { printf "%s-%s ", $1, $2 }'
}

# Whether the block starting at $1 has a port in one of the ranges $2 names.
block_excluded() {
  local base="$1" range
  for range in $2; do
    (( ${range%-*} <= base + 9 && ${range#*-} >= base )) && return 0
  done
  return 1
}

# This tree's block of ports: recorded once in its state as db.base, under the
# same lock the dev ports are claimed with. A block is free when no other
# registered tree has recorded it, nothing listens on any port in it and
# Windows does not keep any of it (windows_excluded_ports). A recorded block
# that Windows has come to keep since is given up for another: every start on
# it fails the same way, step after step.
db_base() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" base listening excluded
  base="$(state_get "$state" db.base 2>/dev/null)"
  excluded="$(windows_excluded_ports)"
  if [[ "$base" =~ ^[0-9]+$ ]]; then
    block_excluded "$base" "$excluded" || { echo "$base"; return 0; }
    info "  database: Windows now reserves ports in $base-$((base + 9)) — moving this feature's database to another block" >&2
  fi
  mkdir -p "$DEV_REGISTRY" || return 1
  (
    flock -w 10 9 || exit 1
    listening="$(ports_listening | tr '\n' ' ')"
    PYTHONPATH="${STATE_CORE:-${LIB:-}/core}" python3 - "$wt" "$state" "$DEV_REGISTRY" "$DB_BLOCK_FIRST" "$DB_BLOCK_LAST" \
      "$listening" "$excluded" <<'PY'
import json, os, sys
import state_file

wt, state, registry, first, last, listening, excluded = sys.argv[1:8]
first, last = int(first), int(last)
listening = {int(p) for p in listening.split() if p.isdigit()}
excluded = [tuple(int(n) for n in r.split("-")) for r in excluded.split()]
real = os.path.realpath(wt)

taken = set()
for name in os.listdir(registry):
    tree = os.path.realpath(os.path.join(registry, name))
    if tree == real or not os.path.islink(os.path.join(registry, name)):
        continue
    try:
        with open(os.path.join(tree, ".sclaude/local/feature", "state.json")) as fh:
            base = (json.load(fh).get("db") or {}).get("base")
    except (OSError, ValueError, AttributeError):
        continue
    if isinstance(base, int):
        taken.add(base)

for base in range(first, last + 1, 10):
    if base in taken or any(p in listening for p in range(base, base + 10)):
        continue
    if any(lo <= base + 9 and hi >= base for lo, hi in excluded):
        continue
    with state_file.update(state) as data:
        data.setdefault("db", {})["base"] = base
    print(base)
    sys.exit(0)
sys.stderr.write("no free block of ports in %d-%d\n" % (first, last))
sys.exit(1)
PY
  ) 9>"$DEV_REGISTRY/.lock"
}

# The stack's project_id: the project's own, suffixed with the feature's label,
# so `docker ps` says whose containers they are.
#
# Kept to what the Supabase CLI keeps before naming anything: characters
# outside [a-zA-Z0-9_.-] become "_", and the whole is cut to 40 characters.
# The containers carry the CLI's form, so a longer id names a container that
# does not exist — a long feature label made the copy of the main database
# fail with "No such container". A longer id is cut short of 40 and ends in a
# hash of the whole, or two labels alike in their first 40 characters would
# share one stack.
#
# Recorded in the state as db.project_id the first time, and read from there
# afterwards. A stack started before the hash, under the CLI's plain cut, is
# found by its container and keeps that name: a new one would leave it, with
# its data, behind.
db_project_id() {
  local wt="$1" state="$1/.sclaude/local/feature/state.json" own label id cut
  id="$(state_get "$state" db.project_id 2>/dev/null)"
  [[ -n "$id" ]] && { echo "$id"; return 0; }
  own="$(sed -n 's/^project_id *= *"\([^"]*\)".*/\1/p' "$wt/supabase/config.toml" | head -1)"
  label="$(state_get "$state" dev.label 2>/dev/null)"
  [[ -n "$label" ]] || label="$(basename "$wt")"
  id="$(sed -E 's/[^a-zA-Z0-9_.-]+/_/g' <<<"${own:-project}-$label")"
  if (( ${#id} > 40 )); then
    cut="${id:0:40}"
    if docker inspect "$(db_container "$cut")" >/dev/null 2>&1; then
      id="$cut"
    else
      id="${id:0:31}-$(printf '%s' "$id" | sha1sum | cut -c1-8)"
    fi
  fi
  [[ -f "$state" ]] && state_set "$state" db.project_id "$id"
  echo "$id"
}

# .sclaude/local/feature/supabase/supabase: the rewritten config, and a symlink for
# everything else in the tree's supabase/. Rebuilt on every start, so a change
# to the config inside the feature reaches its stack. The CLI's own .temp and
# .branches are the stack's, not the tree's, and are left alone.
db_workdir() {
  local wt="$1" base="$2" dir="$1/.sclaude/local/feature/supabase/supabase" entry name
  mkdir -p "$dir" || return 1
  python3 "$LIB/tree/feature_db.py" config "$wt/supabase/config.toml" "$dir/config.toml" \
    "$(db_project_id "$wt")" "$base" || return 1
  shopt -s nullglob dotglob
  for entry in "$wt"/supabase/*; do
    name="$(basename "$entry")"
    case "$name" in config.toml|.temp|.branches) continue ;; esac
    [[ -L "$dir/$name" || ! -e "$dir/$name" ]] || continue
    ln -sfn "$entry" "$dir/$name"
  done
  shopt -u nullglob dotglob
}

# Whether the Docker daemon answers; what it said on stderr goes to stdout.
# Bounded: a half-started Docker Desktop accepts the connection and never
# replies, and an unbounded `docker info` would hang the step with it
# (bin/wsl-update guards the same probe). A `docker` that is a shell function —
# the tests' stand-in — is called as it is: timeout runs programs only.
docker_info() {
  if [[ "$(type -t docker)" == "function" ]]; then
    docker info 2>&1 >/dev/null
  else
    timeout 20 docker info 2>&1 >/dev/null
  fi
}

docker_up() {
  docker_info >/dev/null
}

# Where Docker Desktop's launcher is, reached from WSL, or nothing.
#
# SCLAUDE_DOCKER_DESKTOP first. Then this Windows user's own install and the
# machine-wide one, both asked of Windows rather than assumed under /mnt/c: the
# automount root is configurable, and on a shared machine the first install a
# glob over every user finds may be somebody else's.
docker_desktop_exe() {
  local local_app="" candidate
  if command -v cmd.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
    local_app="$(cd /mnt/c 2>/dev/null || cd /; timeout 10 cmd.exe /c 'echo %LOCALAPPDATA%' 2>/dev/null | tr -d '\r')"
    [[ "$local_app" == *%* ]] && local_app=""
  fi
  for candidate in "${SCLAUDE_DOCKER_DESKTOP:-}" \
      "${local_app:+$(wslpath -u "$local_app" 2>/dev/null)/Programs/DockerDesktop/Docker Desktop.exe}" \
      "$(wslpath -u 'C:\Program Files\Docker\Docker\Docker Desktop.exe' 2>/dev/null)"; do
    [[ -n "$candidate" && -f "$candidate" ]] && { echo "$candidate"; return 0; }
  done
  return 1
}

# Brings Docker up when it is down and a stack needs it. Returns 1 when it
# cannot, and the caller falls back as it always did.
#
# On 2026-10-10 a feature's local regression failed on a database check with Docker
# stopped: no stack answered, the fixing session found that, wrote
# regression.blocked and stopped. sclaude had already said "Docker is not
# running" at the start of the step, and starting it was one command. So
# sclaude starts it itself rather than only saying so.
#
# Three ways in, the first that applies: Docker Desktop on Windows, reached
# from WSL (docker_desktop_exe), Docker Desktop on macOS, or a docker.service
# under systemd, started only where sudo needs no password: a password prompt
# in the middle of a step would hang it with nobody told.
#
# Only a daemon that is not there is started. A socket this user may not open,
# or a CLI that is missing, is not something starting Docker mends, and it is
# not tried.
#
# The wait is bounded: Docker Desktop takes about half a minute, and
# SCLAUDE_DOCKER_WAIT (seconds, 120 by default) caps it. A start that did not
# bring it up is remembered for ten minutes (DOCKER_FAILED): every step, every
# `sclaude dev` and every page the proxy starts calls this, and each would
# otherwise wait the whole limit again for the same answer.
#
# SCLAUDE_DOCKER_START=off starts nothing, for the tests and for a machine
# where Docker is somebody else's to run.
DOCKER_FAILED="${SCLAUDE_DEV_REGISTRY:-$HOME/.claude/sclaude/dev}/.docker-failed"
# Returns 2 when the reason was the socket's permission, said here: Docker
# running or not does not change it, so the caller says no more about why.
docker_ensure() {
  docker_up && { rm -f "$DOCKER_FAILED"; return 0; }
  [[ "${SCLAUDE_DOCKER_START:-on}" != "off" ]] || return 1
  if [[ -n "$(find "$DOCKER_FAILED" -mmin -10 2>/dev/null)" ]]; then
    warn "  docker: a start failed less than ten minutes ago — not waiting for it again"
    return 1
  fi
  local why exe="" waited=0 limit="${SCLAUDE_DOCKER_WAIT:-120}"
  [[ "$limit" =~ ^[0-9]+$ ]] || limit=120
  why="$(docker_info || true)"
  case "$why" in
    *"permission denied"*)
      warn "  docker: this user may not use the Docker socket"
      info "  what to do: https://sclaude.dev/help/#docker-socket" >&2
      return 2 ;;
  esac
  if exe="$(docker_desktop_exe)"; then
    info "  docker: not running — starting Docker Desktop…"
    ( setsid "$exe" </dev/null >/dev/null 2>&1 & )
  elif [[ "${OSTYPE:-}" == darwin* && -d /Applications/Docker.app ]]; then
    info "  docker: not running — starting Docker Desktop…"
    open -g -a /Applications/Docker.app >/dev/null 2>&1 || { touch "$DOCKER_FAILED" 2>/dev/null; return 1; }
  elif command -v systemctl >/dev/null 2>&1 && systemctl cat docker.service >/dev/null 2>&1 \
       && ! systemctl is-active --quiet docker && sudo -n true 2>/dev/null; then
    info "  docker: not running — starting docker.service…"
    sudo -n systemctl start docker >/dev/null 2>&1 || { touch "$DOCKER_FAILED" 2>/dev/null; return 1; }
  else
    return 1
  fi
  while ! docker_up; do
    if (( waited >= limit )); then
      warn "  docker: still not up after ${limit}s"
      mkdir -p "$(dirname "$DOCKER_FAILED")" 2>/dev/null && touch "$DOCKER_FAILED" 2>/dev/null
      return 1
    fi
    sleep 2
    waited=$((waited + 2))
  done
  rm -f "$DOCKER_FAILED"
  info "  docker: up after ${waited}s"
  return 0
}

# Waits for a stack whose start failed to answer `status` after all.
#
# A failed start is not always a stack that is down. Started a second time
# while its containers are still coming up — after Docker itself has just
# started, or beside a lazy start of the dev server — the CLI says "already
# running … container is not ready: starting" and exits non-zero, and a moment
# later the stack is up. Taken at its word, the feature fell back to the shared
# local database, which lacks the feature's own migrations, and its pages
# failed on columns that database has never had.
#
# Only while the stack's database container is running: one that is not there
# or has stopped — a port taken, a broken config — is a start that failed, and
# the fall-back stays as quick as it was, rather than costing the whole wait on
# every step and every lazy start of the dev server. Bounded by SCLAUDE_DB_WAIT
# seconds (120 by default).
db_wait_up() {
  local wt="$1" cli="$2" dir="$3" waited=0 limit="${SCLAUDE_DB_WAIT:-120}" db
  [[ "$limit" =~ ^[0-9]+$ ]] || limit=120
  db="$(db_container "$(db_project_id "$wt")")"
  [[ "$(docker inspect -f '{{.State.Running}}' "$db" 2>/dev/null)" == "true" ]] || return 1
  # Said before the wait: it can run to the limit with nothing else printed.
  info "  database: the start reported a failure, but its container is running — waiting up to ${limit}s for it…"
  while (( waited < limit )); do
    [[ "$(docker inspect -f '{{.State.Running}}' "$db" 2>/dev/null)" == "true" ]] || return 1
    (cd "$wt" && $cli status --workdir "$dir" -o env) >/dev/null 2>&1 && {
      info "  database: the stack came up after all (${waited}s)"
      return 0
    }
    sleep 2
    waited=$((waited + 2))
  done
  return 1
}

# Whether this tree's stack is running on a block other than $2: its database
# container publishes Postgres on a port that is not the block's.
#
# A recorded block Windows has come to keep is moved (db_base) while the stack
# may still be up on it. The config was rewritten to the new block, `status`
# still answered — it finds the containers by project_id — so nothing started
# them again, and the environment file named ports nobody listened on: every
# check that reached the database in the middle of a regression got
# "connection refused". The published port is asked of Docker rather than the
# block compared before and after: a lazy start of the dev server beside the
# regression may be the one that moved it.
db_on_other_block() {
  local wt="$1" base="$2" db port
  db="$(db_container "$(db_project_id "$wt")")"
  [[ "$(docker inspect -f '{{.State.Running}}' "$db" 2>/dev/null)" == "true" ]] || return 1
  port="$(docker port "$db" 5432/tcp 2>/dev/null | head -1 | tr -d '\r')"
  port="${port##*:}"
  [[ "$port" =~ ^[0-9]+$ && "$port" != "$((base + 2))" ]]
}

# Starts this feature's stack if it should have one, and writes the file that
# points the feature at it. Removes that file whenever the feature should not
# have one — a feature switched to the cloud project must not keep sourcing a
# local address.
#
# A stack that cannot be started is loud and not fatal: the feature then works
# against the shared local database, as every feature did before, and the
# warning says so rather than letting it look isolated.
ensure_db() {
  local wt="$1" dir="$1/.sclaude/local/feature/supabase" envf="$1/.sclaude/local/feature/db.env"
  local log="$1/.sclaude/local/feature/db.log" state="$1/.sclaude/local/feature/state.json"
  local base cli exclude status

  if ! db_wanted "$wt"; then
    rm -f "$envf"
    return 0
  fi
  local up=0
  docker_ensure || up=$?
  if [[ "$up" -ne 0 ]]; then
    rm -f "$envf"
    if [[ "$up" -eq 2 ]]; then
      warn "  database: this feature shares the main local database"
      return 0
    elif [[ "${SCLAUDE_DOCKER_START:-on}" == "off" ]]; then
      warn "  database: Docker is not running — this feature shares the main local database"
    else
      warn "  database: Docker is not running and sclaude could not start it — this feature shares the main local database"
    fi
    info "  what to do: https://sclaude.dev/help/#docker-down" >&2
    return 0
  fi
  base="$(db_base "$wt")" || { rm -f "$envf"; warn "  database: no free block of ports — sharing the main local database"; return 0; }
  db_workdir "$wt" "$base" || { rm -f "$envf"; warn "  database: could not lay out $dir"; return 0; }
  cli="$(db_cli "$wt")"
  # Every step below runs it: missing, each failed in its own words, none of
  # which named the cause, and one advised a rebuild that could not help.
  local missing
  if missing="$(command_missing "$cli")"; then
    rm -f "$envf"
    warn "  database: \`$missing\` is not on this process's PATH — the feature's own database was neither started nor migrated; sharing the main local database"
    info "  what to do: https://sclaude.dev/help/#command-not-on-path" >&2
    return 0
  fi

  # Stopped, its data kept, so the start below brings it up on this block.
  # Looked at and stopped under the feature's lock: a lazy start of the dev
  # server beside the regression saw the same old block, and its stop, landing
  # after the regression had started the stack again, would take it down
  # under its tests. Behind the lock the second one finds it stopped, or up
  # on this block already. A stop that failed, or left it running on the old
  # block, is the bug again — `status` answers, nothing starts — so it falls
  # back loudly.
  db_lock "$wt"
  if db_on_other_block "$wt" "$base"; then
    info "  database: this feature's stack runs on another block of ports — restarting it on $base-$((base + 9)) (its data is kept)…"
    if ! (cd "$wt" && $cli stop --workdir "$dir") >> "$log" 2>&1 \
       || db_on_other_block "$wt" "$base"; then
      db_unlock
      rm -f "$envf"
      warn "  database: could not stop this feature's stack on its old block of ports — see .sclaude/local/feature/db.log; sharing the main local database"
      info "  what to do: https://sclaude.dev/help/#db-old-ports" >&2
      return 0
    fi
  fi
  db_unlock

  local started=""
  if ! (cd "$wt" && $cli status --workdir "$dir" -o env) >/dev/null 2>&1; then
    started=1
    if [[ "$(state_get "$state" db.ready 2>/dev/null)" == "true" ]]; then
      info "  database: starting this feature's own Supabase again (its data is kept)…"
    else
      info "  database: starting this feature's own Supabase (a new one takes about a minute)…"
    fi
    exclude="$(project_get database.local.exclude "$wt" 2>/dev/null | paste -sd, -)"
    local logged; logged="$(stat -c %s "$log" 2>/dev/null || echo 0)"
    # No lock around the start: a double start was seen once and the stack
    # survived it, while each lock tried brought a new failure of its own (a
    # descriptor kept by Docker Desktop, a wait against the proxy's limit).
    if ! (cd "$wt" && $cli start --workdir "$dir" ${exclude:+-x "$exclude"}) >> "$log" 2>&1 \
       && ! db_wait_up "$wt" "$cli" "$dir"; then
      rm -f "$envf"
      warn "  database: supabase start failed — see .sclaude/local/feature/db.log; sharing the main local database"
      info "  what to do: https://sclaude.dev/help/#db-start" >&2
      # Docker refusing to publish a port nothing listens on is, on Windows, a
      # range the system keeps; the warning alone sent nobody there.
      if tail -c +"$((logged + 1))" "$log" 2>/dev/null | grep -q "ports are not available"; then
        warn "  database: Docker could not publish ports $base-$((base + 9)); on Windows, \`netsh int ipv4 show excludedportrange protocol=tcp\` lists the ranges it keeps, and restarting the winnat service as an administrator frees them"
      fi
      return 0
    fi
  fi

  # Migrations the stack has not seen: the feature's own, written since the
  # last start, and main's, merged in by sync_branch or rebased under by
  # sync_unpublished. One out of order — main brought one numbered below one
  # already applied here — applies all the same (--include-all): refused, it
  # left the suite running on a schema without main's change. One that still
  # fails is the stack's alone, and rebuilding it is the answer.
  #
  # Before them, the ones applied already and changed since: `migration up`
  # never runs a version twice, so a migration edited after it ran — a fix
  # in review, a feature's migrations folded into one — left the stack on
  # the old SQL with nothing said, and the feature was tried on a schema it
  # no longer has. Such a stack is built again from the migrations, the
  # reset `sclaude dev --rebuild-db` runs, and filled again below; what the
  # feature made in it since its fill goes, the same as there. Not within
  # db_rebuild, which resets it next anyway.
  #
  # From here to the fill under the feature's lock: a lazy start of the dev
  # server runs this beside the regression's, and both saw the same changed
  # migration — two resets, the second wiping the first one's fill under its
  # tests, and the fill run twice. The second waits, finds the stack current
  # and the fill done (db_lock). Only here, not around the start (above).
  #
  # Neither under db_rebuild, which resets and fills it next: a stack not
  # filled yet was filled here and then again there, a copy of minutes twice.
  local stale="" reset_failed="" rebuilding="${DB_REBUILDING:-}"
  db_lock "$wt"
  [[ -n "$rebuilding" ]] || stale="$(db_stale "$wt" "$dir" | paste -sd, - | sed 's/,/, /g')"
  if [[ -n "$rebuilding" ]]; then
    :
  elif [[ -n "$stale" ]]; then
    info "  database: applied migrations no longer match their files ($stale) — building it again from this feature's migrations…"
    state_set "$state" db.ready false
    state_set "$state" db.copied false
    if ! (cd "$wt" && $cli db reset --workdir "$dir") >> "$log" 2>&1; then
      warn "  database: the reset failed — see .sclaude/local/feature/db.log; rebuild it with: sclaude dev --rebuild-db"
      reset_failed=1
    fi
  elif ! (cd "$wt" && $cli migration up --include-all --workdir "$dir") >> "$log" 2>&1; then
    warn "  database: pending migrations did not apply — see .sclaude/local/feature/db.log."
    warn "  This feature's database is its own; rebuild it with: sclaude dev --rebuild-db"
  fi

  # The temporary file is this process's own: a lazy start of the dev server
  # can run this beside the regression's, and with one shared name the first
  # mv took the file from under the second ("mv: cannot stat …db.env.tmp").
  status="$(cd "$wt" && $cli status --workdir "$dir" -o env 2>/dev/null)"
  if ! python3 "$LIB/tree/feature_db.py" envfile "$(project_config_with database.local "$wt")" "$dir" \
         <<<"$status" > "$envf.tmp.$$"; then
    rm -f "$envf" "$envf.tmp.$$"
    db_unlock
    warn "  database: the stack did not report every value the project maps — sharing the main local database"
    return 0
  fi
  mv "$envf.tmp.$$" "$envf"

  # Filled once: a new stack has the schema and nothing else, and a feature
  # that cannot sign anybody in cannot be looked at.
  # Not after a reset that failed: a fill over half a schema fails too, or
  # worse, and db_rebuild leaves it unfilled the same way.
  [[ -n "$reset_failed$rebuilding" || "$(state_get "$state" db.ready 2>/dev/null)" == "true" ]] || db_fill "$wt"
  db_unlock
  # Said when the stack was started here, else once in this process: a
  # database already up said so again at every session and regression.
  if [[ -n "$started" || "${DB_SAID:-}" != "$wt" ]]; then
    info "  database: this feature's own, API :$((base + 1)), Postgres :$((base + 2))"
  fi
  DB_SAID="$wt"
}

# Fills the stack the way the product asked for: a copy of the main local
# database (db_copy_main) where it sets copyFromMain, else its own `setup`
# command. sclaude decides nothing about the data itself — what a filled
# database holds is the product's to say. Fails when the setup does.
db_fill() {
  local wt="$1" envf="$1/.sclaude/local/feature/db.env" log="$1/.sclaude/local/feature/db.log"
  local state="$1/.sclaude/local/feature/state.json" setup
  if db_copy_main "$wt"; then
    state_set "$state" db.ready true
    return 0
  fi
  setup="$(project_get database.local.setup "$wt" 2>/dev/null || true)"
  if [[ -n "$setup" ]]; then
    info "  database: filling it ($setup)…"
    if (cd "$wt" && set -a && . "$envf" && set +a && eval "$setup") >> "$log" 2>&1; then
      state_set "$state" db.ready true
      state_set "$state" db.filled "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
      return 0
    fi
    warn "  database: $setup failed — see .sclaude/local/feature/db.log"
    return 1
  fi
  state_set "$state" db.ready true
}

# `sclaude dev --rebuild-db`: the feature's database built again from its
# migrations and filled again, as a new stack is. A session that resets the
# database itself leaves it empty — the fill happens once, and nothing tells a
# reset apart from a database the project keeps empty — so the hook sends a
# plain reset of the feature's own stack here (supabase-own-reset). People
# the feature made since the first fill go with the reset; what they left in
# object storage stays behind, a cost and not a loss.
db_rebuild() {
  local wt="$1" envf="$1/.sclaude/local/feature/db.env" state="$1/.sclaude/local/feature/state.json"
  DB_REBUILDING=1 ensure_db "$wt"
  [[ -f "$envf" ]] || { warn "  database: this feature has no local database of its own — nothing rebuilt"; return 1; }
  info "  database: building it again from this feature's migrations…"
  # Not ready from here on: a reset that fails half way leaves the database
  # emptied, and the next start has to fill it once it is whole again.
  # Under the lock ensure_db takes for its own reset and fill, so a start
  # beside it waits rather than migrating or filling it half way.
  db_lock "$wt"
  state_set "$state" db.ready false
  state_set "$state" db.copied false
  if ! (cd "$wt" && $(db_cli "$wt") db reset \
          --workdir "$wt/.sclaude/local/feature/supabase") >> "$wt/.sclaude/local/feature/db.log" 2>&1; then
    db_unlock
    warn "  database: the reset failed — see .sclaude/local/feature/db.log"
    return 1
  fi
  db_fill "$wt"
  local rc=$?
  db_unlock
  return "$rc"
}

# The feature's database lock, around a stack's restart off a block it no
# longer has, and from the stale-migration check (or a rebuild's reset) to the
# fill: two starts at once restart, reset and fill it once. Said when it
# has to wait, since a reset and a copy take minutes and the wait looks like a
# hang; given up after SCLAUDE_DB_LOCK_WAIT seconds (900) with a warning, as a
# holder that never ends must not stop the feature. Released by hand: what
# the fill started inherits the descriptor.
DB_LOCK_FD=""
db_lock() {
  local limit="${SCLAUDE_DB_LOCK_WAIT:-900}"
  [[ "$limit" =~ ^[0-9]+$ ]] || limit=900
  exec {DB_LOCK_FD}>"$1/.sclaude/local/feature/db.lock"
  flock -n "$DB_LOCK_FD" && return 0
  info "  database: another start of this feature's database is restarting, resetting or filling it — waiting for it…"
  flock -w "$limit" "$DB_LOCK_FD" && return 0
  warn "  database: still busy after ${limit}s — going on without waiting"
}

db_unlock() {
  [[ -n "$DB_LOCK_FD" ]] || return 0
  flock -u "$DB_LOCK_FD"
  exec {DB_LOCK_FD}>&-
  DB_LOCK_FD=""
}

# The Postgres container of a stack, by its project_id.
db_container() { echo "supabase_db_$1"; }

# The main local stack's Postgres container, by the project_id in the main
# checkout's config, kept to the CLI's form as db_project_id keeps a
# feature's. Asked of the main checkout before a feature's tree: a branch
# that renames the project_id carries the new name, and the main stack runs
# under the old one.
db_main_container() {
  local own
  own="$(sed -n 's/^project_id *= *"\([^"]*\)".*/\1/p' "$1/supabase/config.toml" 2>/dev/null | head -1)"
  [[ -n "$own" ]] || return 1
  own="$(sed -E 's/[^a-zA-Z0-9_.-]+/_/g' <<<"$own")"
  db_container "${own:0:40}"
}

# The migrations this feature's stack applied and no longer matches, one a
# line: `<version> changed` (its file edited since) or `<version> gone` (its
# file no longer there). Nothing when the stack could not be asked: a rebuild
# throws data away, and it is done only on an answer.
db_stale() {
  local wt="$1" dir="$2" db
  db="$(db_container "$(db_project_id "$wt")")"
  docker exec "$db" psql -U supabase_admin -d postgres -Atc \
    "select coalesce(json_agg(json_build_object('v', version, 's', statements)), '[]') from supabase_migrations.schema_migrations" \
    2>/dev/null | python3 "$LIB/tree/feature_db.py" stale "$dir/supabase/migrations"
}

# The migration versions a stack has applied, one a line, in order.
db_applied() {
  docker exec "$1" psql -U supabase_admin -d postgres -Atc \
    "select version from supabase_migrations.schema_migrations order by version" 2>/dev/null
}

# The versions of the migration files a listing names — the part of each
# name before its first "_", as the Supabase CLI reads it. The folder is the
# CLI's, supabase/migrations under its workdir, whatever else a product's
# config names: it is the one `migration up` and `db reset` apply.
db_file_versions() {
  sed -n 's#^\(.*/\)\{0,1\}\([0-9][0-9]*\)_[^/]*\.sql$#\2#p' | sort
}

# The main local stack, brought up to main's migrations: the files on
# origin/main (main when there is no remote), whatever the main checkout has
# checked out — another session may have it on a branch.
#
# Every feature's stack is filled from it (db_copy_main), and nothing applied
# what a merge brought: features have stacks of their own, so the main one is
# no longer where anybody writes migrations. It fell weeks behind, each copy
# carried rows shaped for an old schema, and main's migrations that came after
# then failed on them in the feature.
#
# Run at the end of a cycle, once the merge is in, and before every copy. Quiet
# when nothing is pending. A stack that is not running is left so, and a
# failure is a warning and no more: the main stack is the developer's, and
# sclaude does not rebuild it.
db_main_up() {
  local repo="${REPO:-}" main ref pending tmp cli log
  [[ -n "$repo" && -f "$repo/supabase/config.toml" ]] || return 0
  [[ -n "$(project_get database.local.environment "$repo" 2>/dev/null || true)" ]] || return 0
  main="$(db_main_container "$repo")" || return 0
  [[ "$(docker inspect -f '{{.State.Running}}' "$main" 2>/dev/null)" == "true" ]] || return 0
  ref=origin/main
  git -C "$repo" rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=main
  git -C "$repo" rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || return 0
  local applied files foreign
  applied="$(db_applied "$main" | sort)"
  files="$(git -C "$repo" ls-tree --name-only "$ref" supabase/migrations/ 2>/dev/null | db_file_versions)"
  pending="$(comm -13 <(printf '%s\n' "$applied") <(printf '%s\n' "$files") | grep -c .)"
  [[ "$pending" -gt 0 ]] || return 0
  # Versions the stack has and main does not — a feature that ran on this
  # database, a migration renamed before its merge: the CLI refuses every
  # migration then, so it is said once, by name, rather than tried and failed.
  foreign="$(comm -23 <(printf '%s\n' "$applied") <(printf '%s\n' "$files") | grep . | paste -sd' ')"
  if [[ -n "$foreign" ]]; then
    warn "  database: the main local database has migrations main does not ($foreign),"
    warn "  so main's $pending new one(s) cannot be applied to it. Look at it in the main checkout."
    return 0
  fi

  # A workdir of main's own: its config and its migrations, so a branch
  # checked out in the main tree does not decide what the stack gets.
  tmp="$(mktemp -d)" || return 0
  mkdir -p "$tmp/supabase"
  if ! git -C "$repo" show "$ref:supabase/config.toml" > "$tmp/supabase/config.toml" 2>/dev/null \
     || ! git -C "$repo" archive "$ref" supabase/migrations | tar -x -C "$tmp" 2>/dev/null; then
    rm -rf "$tmp"
    warn "  database: could not read main's migrations — the main local database stays as it is"
    return 0
  fi
  # Everything else of the tree's supabase/ beside them, as db_workdir gives a
  # feature's stack: the config can name templates, a .env or seed files, and
  # without them it does not load.
  local entry
  shopt -s nullglob dotglob
  for entry in "$repo"/supabase/*; do
    case "$(basename "$entry")" in config.toml|migrations|.temp|.branches) continue ;; esac
    ln -sfn "$entry" "$tmp/supabase/$(basename "$entry")"
  done
  shopt -u nullglob dotglob
  log="$repo/.sclaude/local/db-main.log"
  mkdir -p "$(dirname "$log")"
  cli="$(db_cli "$repo")"
  info "  database: applying main's $pending new migration(s) to the main local database…"
  # --include-all: features merge in another order than their migrations are
  # numbered, and one numbered below the last applied is main's all the same;
  # without it the CLI refused it, and the stack stayed behind for good.
  # Under a lock: features end their cycles and fill new stacks in parallel,
  # and two runs on the one database clashed on the same migrations.
  if ! ( flock -w 300 9 || exit 1
         cd "$repo" && $cli migration up --include-all --workdir "$tmp" ) 9>"$repo/.sclaude/local/db-main.lock" >> "$log" 2>&1; then
    warn "  database: they did not apply — see $log"
    warn "  The main local database stays behind main; look before anything rebuilds it."
  else
    # Said when it went well too: the line above ends in "…", and the run
    # ended on it with no word that the database caught up.
    info "✓ database: main's $pending new migration(s) applied to the main local database."
  fi
  rm -rf "$tmp"
  return 0
}

# The feature's stack built again from its own migrations, empty, for the seed
# to fill: what a copy that went wrong leaves behind otherwise is a schema
# that is neither main's nor the feature's.
db_feature_rebuild() {
  local wt="$1"
  (cd "$wt" && $(db_cli "$wt") db reset --no-seed \
     --workdir "$wt/.sclaude/local/feature/supabase") >> "$wt/.sclaude/local/feature/db.log" 2>&1 && return 0
  warn "  database: rebuilding this feature's database failed — rebuild it with: sclaude dev --rebuild-db"
  return 1
}

# The feature's own migrations, applied to its stack again after the copy set
# it back to main's schema; warned about when they do not apply.
db_feature_up() {
  local wt="$1"
  (cd "$wt" && $(db_cli "$wt") migration up --include-all \
     --workdir "$wt/.sclaude/local/feature/supabase") >> "$wt/.sclaude/local/feature/db.log" 2>&1 && return 0
  warn "  database: this feature's migrations did not apply — see .sclaude/local/feature/db.log."
  warn "  This feature's database is its own; rebuild it with: sclaude dev --rebuild-db"
  return 1
}

# The copy given up, said, and the stack built again from the feature's own
# migrations when it was set back to main's schema for the copy ($2): the seed
# fills it instead.
db_copy_failed() {
  rm -f "$1/.sclaude/local/feature/db-copy.sql"
  [[ -n "$2" ]] && db_feature_rebuild "$1"
  warn "  database: $3; filling from the seed instead"
}

# Fills a new stack with the main local database's data, when the project asks
# for that (`copyFromMain`) and the main stack is running. Fails otherwise, and
# the caller falls back to the project's setup.
#
# A copy rather than a seed because the main database is what a developer has
# built up to look at things with, not only what a seed makes, and because the
# ids come with it: whatever the project keeps outside the database under a
# row's id is already there for the copied rows. A seed makes new rows with
# new ids.
#
# Data only, over the schema the main database has: the feature's stack is set
# back to main's last migration first (db reset --version) when it has more,
# public's tables are emptied, main's rows go in, and only then do the
# feature's own migrations apply — over main's data, as they will over
# production's. Emptied because a migration that inserts reference rows with
# generated ids inserted them in both stacks under different ids: kept, the
# feature's rows stood and main's were skipped as conflicts, while main's rows
# pointing at them loaded with foreign keys off and pointed at nothing — until
# a later migration put a foreign key back and failed on them.
#
# That needs every migration main has applied to be one of the tree's, and the
# tree to have none main lacks below main's last: otherwise the schemas cannot
# be made one, and the copy goes as INSERT ... ON CONFLICT DO NOTHING over the
# feature's schema as it stands, the rows a migration inserted kept as the
# feature has them.
#
# Triggers and foreign keys are off for the load (session_replication_role),
# so the order of tables does not matter. auth.schema_migrations is GoTrue's
# own and is left out. A row that no longer fits — a column the feature made
# NOT NULL, say — is an error in the log and is not copied; the rest is.
#
# Columns are named in every INSERT (--column-inserts), not given by position:
# the main database is often migrations behind, and a positional row from an
# older table fills the new table's columns in order — a value lands in the
# wrong column, or a column added since is left NULL. Named, a column the main
# database lacks takes its default, and one the feature dropped is an error.
#
# A main database behind the feature's migrations is the usual reason rows do
# not fit, so the warning says so and names how far behind it is.
#
# When the copy was made is recorded (db.filled), and that it was (db.copied):
# the project's teardown is told the time, and works out for itself which of
# the stack's rows are the main database's — what a row is, sclaude does not
# know.
db_copy_main() {
  local wt="$1" log="$1/.sclaude/local/feature/db.log" state="$1/.sclaude/local/feature/state.json"
  local main feature errors
  [[ "$(project_get database.local.copyFromMain "$wt" 2>/dev/null)" == "true" ]] || return 1
  main="$(db_main_container "${REPO:-}" 2>/dev/null || db_main_container "$wt")" || return 1
  feature="$(db_container "$(db_project_id "$wt")")"
  # A Docker started a moment ago (docker_ensure) is still bringing the main
  # stack's containers back, and a copy refused now is refused for good: the
  # seed fills the stack and db.ready is set. So a stack that exists is given
  # half a minute to come up; one that does not is answered at once.
  local tries=0
  while [[ "$(docker inspect -f '{{.State.Running}}' "$main" 2>/dev/null)" != "true" ]]; do
    if (( tries >= 15 )) || ! docker inspect "$main" >/dev/null 2>&1; then
      warn "  database: the main local stack is not running — filling from the seed instead"
      return 1
    fi
    sleep 2
    tries=$((tries + 1))
  done
  # Asked before the dump, so the warning names the cause: a load into a
  # container that is not there only said "loading the copy failed".
  if ! docker inspect "$feature" >/dev/null 2>&1; then
    warn "  database: no container $feature for this feature's stack — filling from the seed instead"
    return 1
  fi
  db_main_up

  info "  database: copying the main local database into it…"
  # To a file first, and checked, rather than piped straight in: a dump that
  # fails half way — the main stack stopping mid-copy, a permission refused —
  # would otherwise load whatever it had produced, report no errors, and mark a
  # half-empty database as filled for good. A failed dump leaves the stack
  # empty and falls back to the seed. Taken before the feature's schema is set
  # back below, so that a failed dump leaves the stack as its migrations built it.
  # Main's migrations and its rows read together, under the lock db_main_up
  # applies migrations under: read apart, a parallel update could move the
  # main database between them, and the feature's schema be set to a version
  # its loaded rows were not dumped at.
  local dump="$wt/.sclaude/local/feature/db-copy.sql" theirs newest wipe="" reset="" lock
  lock="${REPO:-$wt}/.sclaude/local/db-main.lock"
  mkdir -p "$(dirname "$lock")" 2>/dev/null
  exec 8>"$lock"
  flock -w 300 8 || true
  theirs="$(db_applied "$main")"
  newest="$(tail -1 <<<"$theirs")"
  if ! docker exec "$main" pg_dump -U supabase_admin -d postgres --data-only --column-inserts \
         --on-conflict-do-nothing --schema=auth --schema=public \
         --exclude-table=auth.schema_migrations > "$dump" 2>>"$log" \
     || ! grep -q '^INSERT INTO' "$dump"; then
    exec 8>&-
    rm -f "$dump"
    warn "  database: copying the main database failed — see .sclaude/local/feature/db.log; filling from the seed instead"
    return 1
  fi
  exec 8>&-

  if [[ -n "$newest" ]] && cmp -s <(sort <<<"$theirs") \
       <(ls "$wt/supabase/migrations" 2>/dev/null | db_file_versions | awk -v n="$newest" '$0 + 0 <= n + 0'); then
    if [[ "$(db_applied "$feature")" != "$theirs" ]]; then
      info "  database: setting this feature's schema back to the main database's ($newest) for the copy…"
      (cd "$wt" && $(db_cli "$wt") db reset --version "$newest" --no-seed \
         --workdir "$wt/.sclaude/local/feature/supabase") >> "$log" 2>&1 \
        || { db_copy_failed "$wt" 1 "setting it back failed — see .sclaude/local/feature/db.log"; return 1; }
      reset=1
    fi
    wipe="$(docker exec "$feature" psql -U supabase_admin -d postgres -Atc \
      "select string_agg(format('%I.%I', schemaname, tablename), ', ') from pg_tables where schemaname = 'public'" 2>>"$log")"
    # Set back, the stack has main's reference rows under ids of its own
    # again: without the list to empty them by, main's rows would point at
    # nothing — the very fault this copy is shaped against.
    if [[ -n "$reset" && -z "$wipe" ]]; then
      db_copy_failed "$wt" 1 "could not list this feature's tables to empty them — see .sclaude/local/feature/db.log"
      return 1
    fi
  fi

  # Emptied on its own, stopping at an error: inside the load, a TRUNCATE
  # refused — a table outside public pointing into it — was one more error
  # line, and the feature's rows stood where main's were meant to go.
  if [[ -n "$wipe" ]] && ! docker exec "$feature" psql -U supabase_admin -d postgres -q -v ON_ERROR_STOP=1 \
         -c "SET session_replication_role = replica;" -c "TRUNCATE $wipe;" >>"$log" 2>&1; then
    # Set back, its reference rows are under ids of its own: main's would
    # load beside them and point at nothing. Not set back, the schema is
    # main's already and the rows go in as before.
    if [[ -n "$reset" ]]; then
      db_copy_failed "$wt" 1 "emptying this feature's tables failed — see .sclaude/local/feature/db.log"
      return 1
    fi
    warn "  database: emptying this feature's tables failed — main's rows go in beside the feature's, as before"
  fi
  local out rc
  out="$(docker exec -i "$feature" psql -U supabase_admin -d postgres -q \
           -c "SET session_replication_role = replica;" -f - < "$dump" 2>&1 >/dev/null)"
  rc=$?
  rm -f "$dump"
  printf '%s\n' "$out" >> "$log"
  # Set back to main's schema, the stack lacks the feature's own migrations
  # until they apply over main's rows. A load that failed, or migrations that
  # do not apply over them, leave it on a schema that is neither: it is built
  # again from the feature's migrations, and the seed fills it.
  if [[ "$rc" -ne 0 ]]; then
    db_copy_failed "$wt" "$reset" "loading the copy failed — see .sclaude/local/feature/db.log"
    return 1
  fi
  if [[ -n "$reset" ]] && ! db_feature_up "$wt"; then
    db_copy_failed "$wt" 1 "its migrations did not apply over the copy"
    return 1
  fi
  errors="$(grep -c 'ERROR:' <<<"$out")"
  state_set "$state" db.filled "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  state_set "$state" db.copied true
  if [[ "${errors:-0}" -gt 0 ]]; then
    warn "  database: copied, but $errors row(s) did not fit this feature's schema — see .sclaude/local/feature/db.log"
    warn "  by table: $(db_error_tables <<<"$out")"
    db_warn_main_behind "$main" "$feature"
  fi
  info "  database: the main database copied into it"
  return 0
}

# Where the rows that did not fit belong, from psql's errors on stdin:
# "1278 in public.activities, 3 in public.tiers".
db_error_tables() {
  grep -oE 'ERROR: .* relation "[^"]+"' | sed -E 's/.*relation "([^"]+)"/\1/' \
    | sort | uniq -c | sort -rn \
    | awk '{ printf "%s%s in %s", (NR > 1 ? ", " : ""), $1, ($2 ~ /\./ ? $2 : "public." $2) }'
}

# Says so when the main database has not applied migrations this feature's
# stack has — the usual reason its rows do not fit. A feature's own new
# migrations are counted too; on a fresh branch there are none.
db_warn_main_behind() {
  local main="$1" feature="$2" mine theirs missing newest
  theirs="$(db_applied "$main")" || return 0
  mine="$(db_applied "$feature")" || return 0
  missing="$(comm -13 <(sort <<<"$theirs") <(sort <<<"$mine") | grep -c .)"
  [[ "$missing" -gt 0 ]] || return 0
  newest="$(tail -1 <<<"$theirs")"
  warn "  The main local database is $missing migration(s) behind this feature's (it stops at ${newest:-none})."
  warn "  Bring it up to date in the main checkout with: $(db_cli "${REPO:-.}") migration up"
}

# The shared environment this feature works against, when it is not the
# project's local one: prints its name, or fails. A feature on the cloud dev
# project shares its database with the whole team.
db_shared_env() {
  local wt="$1" want name
  want="$(project_get database.local.environment "$wt" 2>/dev/null || true)"
  [[ -n "$want" ]] || return 1
  name="$(environment_current "$wt")"
  [[ -n "$name" && "$name" != "$want" ]] || return 1
  echo "$name"
}

# Does this feature change the database — its migrations differ from main's,
# committed or not?
db_touches_schema() {
  local wt="$1" dir base
  dir="$(project_migrations_dir "$wt" 2>/dev/null || true)"
  [[ -n "$dir" ]] || return 1
  base="$(git -C "$wt" merge-base HEAD origin/main 2>/dev/null \
          || git -C "$wt" merge-base HEAD main 2>/dev/null)" || return 1
  [[ -n "$(git -C "$wt" diff --name-only "$base" -- "$dir" 2>/dev/null)" \
     || -n "$(git -C "$wt" status --porcelain -- "$dir" 2>/dev/null)" ]]
}

# Said at the start of a step, not refused: the cloud project is a legitimate
# place to work, only not for a change to the schema, which lands under every
# other feature pointed at it. The session's hook asks the same before a push.
db_shared_warning() {
  local wt="$1" name own
  name="$(db_shared_env "$wt")" || return 0
  db_touches_schema "$wt" || return 0
  own="$(project_get database.local.environment "$wt" 2>/dev/null)"
  warn ""
  warn "  database: this feature changes the schema ($(project_migrations_dir "$wt")),"
  warn "  but works against \"$name\", which the whole team shares — every feature"
  warn "  pointed there sees these migrations. Database work belongs on \"$own\","
  warn "  where the feature gets a database of its own: SCLAUDE_ENV=$own for one run,"
  warn "  or rm $(environment_file) to be asked again"
}

# Loads this feature's database environment into the current shell, if it has
# one. For the subshells that start the dev server and the claude session.
db_env_load() {
  local envf="$1/.sclaude/local/feature/db.env"
  [[ -f "$envf" ]] || return 0
  set -a
  # shellcheck source=/dev/null
  . "$envf"
  set +a
}

# Stops the stack and keeps its data: the next ensure_db brings it back as it
# was, in seconds rather than the minute a new one takes. For a server stopped
# by hand or for idling.
db_stop() {
  local wt="$1" dir="$1/.sclaude/local/feature/supabase"
  [[ -f "$dir/supabase/config.toml" ]] || return 0
  docker_up || return 0
  (cd "$wt" && $(db_cli "$wt") stop --workdir "$dir") >/dev/null 2>&1 \
    && echo "  ${GREEN}feature database stopped${OFF} (its data is kept)"
  return 0
}

# What the local databases left behind outside themselves, swept when no
# feature is in progress: the project's `sweep` (database.local), run in the
# main checkout. A feature's teardown can remove only what is surely its own
# (what appeared after its stack was filled); the rest — a seed's uploads
# done again, a feature's older files — stays, owned by nobody. With no
# feature's tree on the machine the main local database is the only one left,
# which is when the project can tell what nobody uses. Run by the menu at
# that moment, and by `sclaude done` once it has removed a feature's tree;
# what the sweep says goes to its log and its last line here — nothing here
# when it said nothing: a sweep with nothing to remove has nothing to tell,
# and a line saying so stood above the menu at every start.
# Not fatal either way: a sweep that refuses (a database that does not
# answer) leaves things as they were.
#
#   db_sweep
db_sweep() {
  local sweep log out last
  sweep="$(project_get database.local.sweep "$REPO" 2>/dev/null || true)"
  [[ -n "$sweep" ]] || return 0
  [[ -z "$(list_features)" ]] || return 0
  # A feature's stack the removal left behind (db_left) may still point into
  # the same storage: no sweep while one is written down.
  local left
  left="$(grep -v '^[[:space:]]*$' "$REPO/$STACKS_LEFT" 2>/dev/null | paste -sd' ' -)"
  if [[ -n "$left" ]]; then
    info "  database: no sweep — a removed feature's database is still on this machine ($left)."
    info "            Remove it in Docker, then its line in $REPO/$STACKS_LEFT."
    return 0
  fi
  log="$REPO/.sclaude/local/sweep.log"
  mkdir -p "$(dirname "$log")" 2>/dev/null || true
  # Bounded: it runs before the picker, and a store or a database that does
  # not answer must not hold sclaude's start.
  local rc=0 limit=300 began=$SECONDS
  out="$(cd "$REPO" && timeout "$limit" bash -c "$sweep" 2>&1 </dev/null)" || rc=$?
  last="$(tail -1 <<< "$out" | sed 's/^ *//')"
  if (( rc == 0 )); then
    [[ -z "$last" ]] || info "  database: $last"
  elif (( rc == 124 && SECONDS - began >= limit )); then
    # Stopped by the limit, not a 124 of the sweep's own.
    info "  database: the sweep was stopped after ${limit}s, perhaps part done — ${last:-no answer} (.sclaude/local/sweep.log)"
  else
    info "  database: the sweep left things as they were — ${last:-no answer} (.sclaude/local/sweep.log)"
  fi
  printf '\n%s · %s\n%s\n' "$(date -u +%FT%TZ)" "$sweep" "$out" >> "$log" 2>/dev/null || true
  return 0
}

# Removes the stack and its data. Only for a tree about to be removed — the
# volumes are the feature's database, and nothing else holds a copy.
#
# What the database owned outside itself goes first: the project's `teardown`
# (for example, the objects its people have in object storage, a bucket every
# local database of the developer's shares). It needs the database to ask who was in it, so a
# stack stopped for idling is started for the purpose. It is told when the
# stack was filled (SCLAUDE_DB_FILLED); which of its rows came from the main
# database it asks the main database itself. A failed teardown is said, not fatal: a leftover object is a
# cost, and the tree is going either way.
db_remove() {
  local wt="$1" dir="$1/.sclaude/local/feature/supabase" envf="$1/.sclaude/local/feature/db.env"
  local log="$1/.sclaude/local/feature/db.log" cli teardown exclude
  [[ -f "$dir/supabase/config.toml" ]] || return 0
  # Started if it has to be: this is the last moment anything knows the stack
  # and its teardown exist — the tree goes next, and with it db.env.
  local up=0
  docker_ensure || up=$?
  if [[ "$up" -ne 0 ]]; then
    # 2: the socket refused, said already; Docker itself may well be up.
    [[ "$up" -eq 2 ]] && warn "  database: this feature's stack is left behind" \
      || warn "  database: Docker is down — this feature's stack is left behind"
    db_left "$wt"
    return 0
  fi
  cli="$(db_cli "$wt")"
  teardown="$(project_get database.local.teardown "$wt" 2>/dev/null || true)"
  if [[ -n "$teardown" && -f "$envf" ]]; then
    if ! (cd "$wt" && $cli status --workdir "$dir" -o env) >/dev/null 2>&1; then
      exclude="$(project_get database.local.exclude "$wt" 2>/dev/null | paste -sd, -)"
      (cd "$wt" && $cli start --workdir "$dir" ${exclude:+-x "$exclude"}) >> "$log" 2>&1
    fi
    # Exported rather than prefixed: `eval` is a special builtin, and an
    # assignment in front of one is not passed to what it runs.
    if (cd "$wt" && set -a && . "$envf" && set +a \
          && export SCLAUDE_DB_FILLED="$(state_get "$wt/.sclaude/local/feature/state.json" db.filled 2>/dev/null)" \
          && eval "$teardown") >> "$log" 2>&1; then
      tail -1 "$log" | sed 's/^ */  /'
    else
      warn "  database: $teardown failed — what it owned outside the database may remain (.sclaude/local/feature/db.log)"
    fi
  fi
  if (cd "$wt" && $cli stop --no-backup --workdir "$dir") >/dev/null 2>&1; then
    echo "  ${GREEN}feature database removed${OFF}"
  else
    warn "  database: this feature's stack could not be removed — it is left behind"
    db_left "$wt"
  fi
  return 0
}

# A feature's stack the removal left on the machine, written down in the main
# checkout (STACKS_LEFT): the tree that knew it goes next, and the project's
# sweep must not run while it may still point into the same storage
# (db_sweep). One line a stack, its project_id, until the person removes it
# and the line with it.
#
#   db_left <wt>
db_left() {
  local f="$REPO/$STACKS_LEFT" id
  id="$(db_project_id "$1" 2>/dev/null)" || return 0
  [[ -n "$id" ]] || return 0
  mkdir -p "$(dirname "$f")" 2>/dev/null || true
  grep -qxF "$id" "$f" 2>/dev/null || echo "$id" >> "$f"
}
