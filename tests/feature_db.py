#!/usr/bin/env python3
#
# A feature's own local Supabase: the rewritten config, the environment file,
# and ensure_db deciding when a feature gets a stack at all.
#
# The stack itself is a stub here — a script that records how it was called and
# answers `status` the way the CLI does. What is at stake is the orchestration:
# two features must never share a block of ports, the main repository's stack
# must never be the one rewritten, a feature on the cloud project must not keep
# sourcing a local address, and the seed runs once, not on every step.
#
# Run it with: python3 tests/feature_db.py
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "sclaude", "lib")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path

import feature_db  # noqa: E402


def _cfg(path):
    """The path of a product's config, its .sclaude/ folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


CONFIG = """# a comment with port = 1
project_id = "myapp"

[api]
enabled = true
port = 54321

[db]
port = 54322
shadow_port = 54320

[db.pooler]
port = 54329

[studio]
port = 54323

[inbucket]
port = 54324
# smtp_port = 54325

[auth.email.smtp]
# port = 587

[edge_runtime]
inspector_port = 8083

[analytics]
port = 54327

[remotes.staging]
project_id = "should-stay"
"""


def config_cases():
    out = feature_db.rewrite_config(CONFIG, "myapp-a", 55010)
    lines = out.split("\n")
    check("project_id at the top", 'project_id = "myapp-a"' in lines, True)
    check("project_id in a section untouched", 'project_id = "should-stay"' in lines, True)
    for want in ("port = 55011", "port = 55012", "shadow_port = 55010", "port = 55019",
                 "port = 55013", "port = 55014", "inspector_port = 55018", "port = 55017"):
        check("rewritten: " + want, want in lines, True)
    check("comments untouched", "# a comment with port = 1" in lines
          and "# port = 587" in lines and "# smtp_port = 54325" in lines, True)
    check("no original port left", any("5432" in l and not l.startswith("#")
                                       for l in lines), False)


def env_cases():
    status = feature_db.parse_status('API_URL="http://127.0.0.1:55011"\n'
                                     'SECRET_KEY="a b$c"\nnoise\n')
    check("status parsed", status.get("API_URL"), "http://127.0.0.1:55011")
    lines = feature_db.env_lines({"URL": "API_URL", "SECRET": "SECRET_KEY"}, status, "/w d")
    check("workdir is always there", "SUPABASE_WORKDIR='/w d'" in lines, True)
    check("values are shell-quoted", "SECRET='a b$c'" in lines, True)
    check("a missing key fails", feature_db.env_lines({"X": "NOPE"}, status, "/w"), None)


STUB_CLI = r"""#!/usr/bin/env bash
# Records every call; answers `status` only once `start` has run.
echo "$*" >> "$STUB_LOG"
dir=""
while [[ $# -gt 0 ]]; do
  [[ "$1" == "--workdir" ]] && dir="$2"
  shift
done
case "$(tail -1 "$STUB_LOG")" in
  start*)
    # STUB_START=late: the containers come up, but the CLI exits non-zero, as
    # it does when started again while they are still starting.
    # STUB_START=dead: nothing comes up.
    [[ "${STUB_START:-}" == dead ]] && exit 1
    touch "$dir/.started"
    [[ "${STUB_START:-}" == late ]] && exit 1
    exit 0 ;;
  status*)
    [[ -f "$dir/.started" ]] || exit 1
    base=$(sed -n 's/^port = \(5[0-9]*1\)$/\1/p' "$dir/supabase/config.toml" | head -1)
    echo "API_URL=\"http://127.0.0.1:$base\""
    echo "SECRET_KEY=\"sb_secret_x\""
    exit 0 ;;
  "migration up"*)
    ls "$dir/supabase/migrations" 2>/dev/null | sed 's/^/  has /' >> "$STUB_LOG"
    exit 0 ;;
  stop*) rm -f "$dir/.started"; exit 0 ;;
esac
"""


def on_env(wt, name):
    """Put a tree on an environment: its .env.local points at that file."""
    link = os.path.join(wt, ".env.local")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(".env." + name, link)


ENVIRONMENTS = {"localdb": {"env": ".env.localdb"}, "dev": {"env": ".env.dev"}}


def feature_tree(root, name, env="localdb"):
    wt = os.path.join(root, name)
    os.makedirs(os.path.join(wt, ".sclaude/local/feature"))
    os.makedirs(os.path.join(wt, "supabase", "migrations"))
    os.makedirs(os.path.join(wt, "supabase", ".temp"))
    with open(os.path.join(wt, "supabase", "config.toml"), "w") as fh:
        fh.write(CONFIG)
    for env_name in ("localdb", "dev"):
        with open(os.path.join(wt, ".env." + env_name), "w") as fh:
            fh.write("APP_ENV=%s\n" % env_name)
    on_env(wt, env)
    with open(os.path.join(wt, ".sclaude/local/feature", "state.json"), "w") as fh:
        json.dump({"feature": name, "dev": {"label": name, "port": 3100}}, fh)
    return wt


def write_config(wt, cli, setup):
    with open(_cfg(os.path.join(wt, ".sclaude/config.json")), "w") as fh:
        json.dump({"environments": ENVIRONMENTS,
                   "database": {"local": {
            "environment": "localdb",
            "exclude": ["studio", "realtime"],
            "setup": setup,
            "cli": cli,
            "env": {"NEXT_PUBLIC_SUPABASE_URL": "API_URL",
                    "SUPABASE_SECRET_KEY": "SECRET_KEY"},
        }}}, fh)


def bash(root, body, env=None):
    script = """
set -uo pipefail
info() { echo "INFO $*"; }
warn() { echo "WARN $*"; }
GREEN=""; OFF=""
LIB="%s"
REPO="%s/repo"
docker() { return 0; }
# No ranges Windows keeps, unless a case says so: on WSL the real netsh.exe
# would answer with this machine's.
netsh.exe() { :; }
source "$LIB/core/state.sh"
source "$LIB/core/project.sh"
source "$LIB/core/environment.sh"
source "$LIB/tree/worktree.sh"
source "$LIB/tree/featuredb.sh"
%s
""" % (LIB, root, body)
    full = dict(os.environ)
    full.pop("DEV_PORT", None)
    full.update({"HOME": root, "SCLAUDE_DEV_REGISTRY": os.path.join(root, "registry"),
                 "STUB_LOG": os.path.join(root, "cli.log"),
                 # Not the machine's real proxy: nothing listens here, so the
                 # answers do not depend on whether it happens to be running.
                 "SCLAUDE_PROXY_PORT": "1",
                 # A stub stack answers at once or never: nothing here is worth
                 # the real wait for one that is still coming up.
                 "SCLAUDE_DB_WAIT": "0"})
    full.update(env or {})
    # stdin closed: the stub docker's exec reads its input to the end, and run
    # outside tests/run (which closes it) the bench's own stdin never ends.
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                          env=full, timeout=60, stdin=subprocess.DEVNULL)
    return done.stdout


def calls(root):
    try:
        with open(os.path.join(root, "cli.log")) as fh:
            return [l.strip() for l in fh]
    except OSError:
        return []


def state(wt):
    with open(os.path.join(wt, ".sclaude/local/feature", "state.json")) as fh:
        return json.load(fh)


def ensure_cases():
    root = tempfile.mkdtemp(prefix="sclaude-featuredb-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        os.makedirs(os.path.join(root, "registry"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)
        seeded = os.path.join(root, "seeded")

        a = feature_tree(root, "a")
        write_config(a, cli, "echo run >> %s; test -n \"$NEXT_PUBLIC_SUPABASE_URL\"" % seeded)
        os.symlink(a, os.path.join(root, "registry", "a"))

        out = bash(root, 'ensure_db "%s"' % a)
        envf = os.path.join(a, ".sclaude/local/feature", "db.env")
        check("a feature on localdb gets a stack", os.path.isfile(envf), True)
        started = [c for c in calls(root) if c.startswith("start")]
        check("started once, with the exclusions",
              len(started) == 1 and "-x studio,realtime" in started[0], True)
        base = state(a).get("db", {}).get("base")
        check("a block is recorded", isinstance(base, int), True)
        text = open(envf).read() if os.path.isfile(envf) else ""
        check("the env points at the feature's API",
              "NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:%s" % ((base or 0) + 1) in text, True)
        check("the env carries the workdir", "SUPABASE_WORKDIR=" in text, True)
        workdir = os.path.join(a, ".sclaude/local/feature", "supabase", "supabase")
        check("the config is rewritten", 'project_id = "myapp-a"' in
              open(os.path.join(workdir, "config.toml")).read(), True)
        check("the tree's config is untouched", 'project_id = "myapp"' in
              open(os.path.join(a, "supabase", "config.toml")).read(), True)
        check("migrations are the tree's", os.path.realpath(os.path.join(workdir, "migrations")),
              os.path.realpath(os.path.join(a, "supabase", "migrations")))
        check("the CLI's .temp is not shared", os.path.exists(os.path.join(workdir, ".temp")), False)
        check("the setup ran, with the env loaded", open(seeded).read().count("run"), 1)
        check("ready is recorded", state(a).get("db", {}).get("ready"), True)

        bash(root, 'ensure_db "%s"' % a)
        check("a running stack is not started again",
              len([c for c in calls(root) if c.startswith("start")]), 1)
        check("the setup does not run twice", open(seeded).read().count("run"), 1)
        check("migrations are applied every time",
              len([c for c in calls(root) if c.startswith("migration up")]), 2)

        # `sclaude dev --rebuild-db`: the reset a session would have run, then
        # the same fill — never the reset alone, which left the stack empty.
        state_file = os.path.join(a, ".sclaude/local/feature", "state.json")
        bash(root, 'state_set "%s" db.copied true' % state_file)
        before = len(calls(root))
        out = bash(root, 'db_rebuild "%s"' % a)
        resets = [c for c in calls(root)[before:] if c.startswith("db reset")]
        check("a rebuild resets the feature's own stack",
              len(resets) == 1 and os.path.join(a, ".sclaude/local/feature/supabase") in resets[0], True)
        check("and fills it again", open(seeded).read().count("run"), 2)
        check("a rebuild ends ready", state(a).get("db", {}).get("ready"), True)
        check("a seeded rebuild names no copied list", state(a).get("db", {}).get("copied"), False)
        bash(root, 'ensure_db "%s"' % a)
        check("the fill does not run again after a rebuild", open(seeded).read().count("run"), 2)
        failing = os.path.join(root, "fails-reset")
        with open(failing, "w") as fh:
            fh.write('#!/usr/bin/env bash\n[[ "$1" == db ]] && exit 1\nexec "%s" "$@"\n' % cli)
        os.chmod(failing, 0o755)
        with open(os.path.join(a, ".sclaude/config.json")) as fh:
            cfg = json.load(fh)
        cfg["database"]["local"]["cli"] = failing
        with open(os.path.join(a, ".sclaude/config.json"), "w") as fh:
            json.dump(cfg, fh)
        out = bash(root, 'db_rebuild "%s"; echo "rc=$?"' % a)
        check("a failed reset is said and fills nothing",
              "the reset failed" in out and "rc=1" in out
              and open(seeded).read().count("run") == 2, True)
        cfg["database"]["local"]["cli"] = cli
        with open(os.path.join(a, ".sclaude/config.json"), "w") as fh:
            json.dump(cfg, fh)
        # A rebuild of a stack not filled yet fills it once: the start it
        # runs first leaves the migrations and the fill to the reset.
        fills = open(seeded).read().count("run")
        before = len(calls(root))
        bash(root, 'db_rebuild "%s"' % a)
        check("a rebuild of an unfilled stack fills it once",
              open(seeded).read().count("run") - fills, 1)
        check("and applies no migration before its reset",
              any(c.startswith("migration up") for c in calls(root)[before:]), False)

        # The id kept to what the Supabase CLI keeps, 40 characters of
        # [a-zA-Z0-9_.-]: the containers carry that form, so a longer id names
        # a container that is not there. A longer one ends in a hash, so two
        # labels alike in their first 40 characters get two stacks.
        none = "docker() { return 1; }\n"
        one = feature_tree(root, "153-a-feature-label-long-enough/to-cut")
        two = feature_tree(root, "153-a-feature-label-long-enough/to-cut-too")
        first = bash(root, none + 'db_project_id "%s"' % one).strip()
        check("a long id fits the CLI's 40", len(first) <= 40 and
              re.fullmatch(r"[a-zA-Z0-9_.-]+", first) is not None, True)
        check("a long id keeps its start", first.startswith("myapp-153-a-feature-label"), True)
        check("labels alike in 40 characters get two ids",
              first != bash(root, none + 'db_project_id "%s"' % two).strip(), True)
        check("the id is recorded", state(one).get("db", {}).get("project_id"), first)
        check("a short id is left whole", bash(root, none + 'db_project_id "%s"' % a).strip(),
              "myapp-a")
        # A stack started under the plain cut keeps its name.
        old = feature_tree(root, "153-a-feature-label-long-enough-started-before")
        check("a stack under the plain cut keeps it",
              bash(root, 'db_project_id "%s"' % old).strip(),
              "myapp-153-a-feature-label-long-enough-started-before"[:40])

        # A second feature: another block.
        b = feature_tree(root, "b")
        write_config(b, cli, "")
        os.symlink(b, os.path.join(root, "registry", "b"))
        bash(root, 'ensure_db "%s"' % b)
        check("another feature, another block",
              state(b).get("db", {}).get("base") not in (None, base), True)

        # A block with something listening in it is skipped.
        c = feature_tree(root, "c")
        write_config(c, cli, "")
        os.symlink(c, os.path.join(root, "registry", "c"))
        held = socket.socket()
        held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        taken = None
        for guess in range(55000, 56000, 10):
            if guess in (base, state(b)["db"]["base"]):
                continue
            try:
                held.bind(("127.0.0.1", guess + 5))
                held.listen(1)
                taken = guess
                break
            except OSError:
                continue
        bash(root, 'db_base "%s" >/dev/null' % c)
        if shutil.which("ss") and taken is not None:
            check("a block in use is skipped", state(c)["db"]["base"] != taken, True)
        held.close()

        # Blocks Windows keeps are skipped, though nothing listens in them:
        # Docker Desktop cannot publish a port there.
        kept = ('netsh.exe() { printf "Start Port    End Port\\r\\n----------\\r\\n'
                '     55000       55299\\r\\n     55406       55505     *\\r\\n"; }; ')
        f = feature_tree(root, "f")
        write_config(f, cli, "")
        os.symlink(f, os.path.join(root, "registry", "f"))
        bash(root, kept + 'db_base "%s" >/dev/null' % f)
        fbase = state(f).get("db", {}).get("base")
        check("a block Windows keeps is not given",
              isinstance(fbase, int) and not (fbase + 9 >= 55000 and fbase <= 55299)
              and not (fbase + 9 >= 55406 and fbase <= 55505), True)
        # A block recorded before Windows came to keep it is moved, rather
        # than every start failing on it the same way.
        f_state = os.path.join(f, ".sclaude/local/feature", "state.json")
        bash(root, 'state_set "%s" db.base 55100' % f_state)
        out = bash(root, kept + 'db_base "%s" 2>&1' % f)
        moved = state(f).get("db", {}).get("base")
        check("a recorded block Windows now keeps is moved",
              (moved != 55100 and str(moved) in out, "Windows now reserves ports in 55100-55109" in out),
              (True, True))
        bash(root, 'state_set "%s" db.base 55100' % f_state)
        check("without netsh.exe a recorded block stays",
              bash(root, 'db_base "%s" 2>&1' % f).strip(), "55100")

        # A start Docker refuses for its ports says where to look.
        refused = os.path.join(root, "refuses-ports")
        with open(refused, "w") as fh:
            fh.write('#!/usr/bin/env bash\necho "$*" >> "$STUB_LOG"\n'
                     '[[ "$1" == start ]] && { echo "Error response from daemon: ports are not '
                     'available: exposing port TCP 0.0.0.0:55002"; exit 1; }\nexit 1\n')
        os.chmod(refused, 0o755)
        write_config(f, refused, "")
        out = bash(root, 'ensure_db "%s"' % f)
        check("a refused port names the ranges Windows keeps",
              ("supabase start failed" in out, "Docker could not publish ports 55100-55109" in out,
               "excludedportrange" in out), (True, True, True))
        write_config(f, cli, "")
        out = bash(root, 'ensure_db "%s"' % f, {"STUB_START": "dead"})
        check("another failure does not blame the ports",
              ("supabase start failed" in out, "Docker could not publish" in out), (True, False))

        # A block moved while its stack ran: the stack is started again on
        # the new one, or the environment file names ports nobody listens on.
        g = feature_tree(root, "g")
        write_config(g, cli, "")
        os.symlink(g, os.path.join(root, "registry", "g"))
        bash(root, 'ensure_db "%s"' % g)
        g_state = os.path.join(g, ".sclaude/local/feature", "state.json")
        old = state(g)["db"]["base"]
        last = int(bash(root, 'echo "$DB_BLOCK_LAST"'))
        new = old + 10 if old + 10 <= last else old - 10
        bash(root, 'state_set "%s" db.base %d' % (g_state, new))
        os.remove(os.path.join(root, "cli.log"))
        # Running while the stub CLI's stack is started: a stop takes it down.
        up = os.path.join(g, ".sclaude/local/feature/supabase", ".started")
        on_old = ('docker() { case "$1" in inspect) [[ -f "%s" ]] && echo true ;; '
                  'port) echo "0.0.0.0:%d"; echo "[::]:%d" ;; esac; return 0; }\n' % (up, old + 2, old + 2))
        out = bash(root, on_old + 'ensure_db "%s"' % g)
        verbs = [c.split()[0] for c in calls(root) if c.split()[0] in ("stop", "start")]
        with open(os.path.join(g, ".sclaude/local/feature", "db.env")) as fh:
            genv = fh.read()
        check("a stack left on its old block is restarted on the new one",
              (verbs, "restarting it on %d" % new in out, "127.0.0.1:%d\n" % (new + 1) in genv),
              (["stop", "start"], True, True))
        os.remove(os.path.join(root, "cli.log"))
        on_new = on_old.replace(str(old + 2), str(new + 2))
        out = bash(root, on_new + 'ensure_db "%s"' % g)
        check("a stack on its own block is left running",
              ([c for c in calls(root) if c.startswith(("stop", "start"))], "restarting" in out),
              ([], False))

        # A stop that leaves it on the old block falls back, rather than
        # pointing the feature at ports nobody listens on.
        stuck = os.path.join(root, "stop-fails")
        with open(stuck, "w") as fh:
            fh.write('#!/usr/bin/env bash\n[[ "$1" == stop ]] && { echo "$*" >> "$STUB_LOG"; exit 1; }\n'
                     'exec "%s" "$@"\n' % cli)
        os.chmod(stuck, 0o755)
        write_config(g, stuck, "")
        os.remove(os.path.join(root, "cli.log"))
        out = bash(root, on_old + 'ensure_db "%s"' % g)
        check("a stack the stop cannot move falls back loudly",
              ("could not stop this feature's stack" in out,
               os.path.exists(os.path.join(g, ".sclaude/local/feature", "db.env")),
               [c.split()[0] for c in calls(root)]), (True, False, ["stop"]))
        os.remove(os.path.join(root, "cli.log"))
        write_config(g, cli, "")

        # Switched to the cloud project: the local address must go.
        on_env(a, "dev")
        bash(root, 'ensure_db "%s"' % a)
        check("a feature off localdb drops the env", os.path.exists(envf), False)

        # The main repository never gets a stack of its own.
        repo = os.path.join(root, "repo")
        shutil.rmtree(repo)
        shutil.copytree(b, repo, symlinks=True)
        before = len(calls(root))
        bash(root, 'ensure_db "%s"' % repo)
        check("the main repository is left alone", len(calls(root)), before)

        # A pinned port is the bench: no containers.
        d = feature_tree(root, "d")
        write_config(d, cli, "")
        before = len(calls(root))
        bash(root, 'ensure_db "%s"' % d, {"DEV_PORT": "4000"})
        check("a pinned port starts no stack", len(calls(root)), before)

        # No declaration, no stack. The main repository's config is the
        # fallback for a tree without one, so it goes too.
        os.remove(os.path.join(repo, ".sclaude/config.json"))
        e = feature_tree(root, "e")
        before = len(calls(root))
        bash(root, 'ensure_db "%s"' % e)
        check("an undeclared project starts no stack", len(calls(root)), before)

        # Docker down and nothing to start it with: loud, and no env file.
        out = bash(root, 'docker() { return 1; }; ensure_db "%s"' % b,
                   {"SCLAUDE_DOCKER_START": "off"})
        check("Docker down says so", "Docker is not running" in out, True)
        check("Docker down leaves no env",
              os.path.exists(os.path.join(b, ".sclaude/local/feature", "db.env")), False)

        # Docker down with Docker Desktop to hand: sclaude starts it and
        # waits. The fake launcher leaves the flag the fake docker answers by.
        flag = os.path.join(root, "docker-up")
        exe = os.path.join(root, "Docker Desktop.exe")
        with open(exe, "w") as fh:
            fh.write("#!/usr/bin/env bash\ntouch %s\n" % flag)
        os.chmod(exe, 0o755)
        out = bash(root, 'info() { echo "$*"; }; docker() { [[ -e %s ]]; }; '
                         'docker_ensure && echo ENSURED' % flag,
                   {"SCLAUDE_DOCKER_DESKTOP": exe})
        check("Docker Desktop is started", "starting Docker Desktop" in out, True)
        check("Docker is waited for", "ENSURED" in out and os.path.exists(flag), True)
        os.remove(flag)
        idle = os.path.join(root, "Idle Desktop.exe")
        with open(idle, "w") as fh:
            fh.write("#!/usr/bin/env bash\n")
        os.chmod(idle, 0o755)
        out = bash(root, 'docker() { return 1; }; docker_ensure || echo GAVE-UP',
                   {"SCLAUDE_DOCKER_DESKTOP": idle, "SCLAUDE_DOCKER_WAIT": "2"})
        check("a launcher that never brings it up is given up on",
              "GAVE-UP" in out or "still not up" in out, True)
        # And the failure is remembered: the next call does not wait again.
        out = bash(root, 'docker() { return 1; }; s=$SECONDS; docker_ensure; echo "TOOK $((SECONDS - s))"',
                   {"SCLAUDE_DOCKER_DESKTOP": idle, "SCLAUDE_DOCKER_WAIT": "6"})
        # Not waited for: well under the six seconds asked, though the call
        # itself may take a second or two under the suite's load.
        took = re.search(r"TOOK (\d+)", out)
        check("a recent failure is not waited for again",
              "not waiting for it again" in out and took is not None and int(took.group(1)) < 4, True)
        os.remove(os.path.join(root, "registry", ".docker-failed"))
        # A limit that is not a number falls back to the default rather than
        # breaking the arithmetic and waiting for ever; checked in the source,
        # since the default is two minutes.
        with open(os.path.join(LIB, "tree", "featuredb.sh")) as fh:
            src = fh.read()
        check("a bad limit falls back", '[[ "$limit" =~ ^[0-9]+$ ]] || limit=120' in src, True)
        check("the probe is bounded", "timeout 20 docker info" in src, True)
        # Off means nothing was tried, and the warning does not say otherwise.
        out = bash(root, 'docker() { return 1; }; ensure_db "%s"' % b, {"SCLAUDE_DOCKER_START": "off"})
        check("off does not claim a failed start", "could not start it" in out, False)

        # Removing the tree removes the stack, data and all — after the
        # project's teardown, which is told when the stack was filled, and is
        # never handed a list of the stack's rows: what a row is, sclaude does
        # not know.
        torn = os.path.join(root, "torn")
        with open(os.path.join(b, ".sclaude/config.json")) as fh:
            cfg = json.load(fh)
        cfg["database"]["local"]["teardown"] = (
            'echo "${SCLAUDE_DB_COPIED_USERS:-}|$SCLAUDE_DB_FILLED|$NEXT_PUBLIC_SUPABASE_URL" > %s'
            % torn)
        with open(_cfg(os.path.join(b, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)
        bash(root, 'state_set "%s/.sclaude/local/feature/state.json" db.filled 2026-09-23T10:00:00Z; ensure_db "%s"'
             % (b, b))
        bash(root, 'state_set "%s/.sclaude/local/feature/state.json" db.copied true; ensure_db "%s"' % (b, b))
        before = len(calls(root))
        bash(root, 'db_remove "%s"' % b)
        seen = open(torn).read().strip() if os.path.exists(torn) else ""
        check("teardown runs with the time and the feature's env, and no list of rows",
              seen.startswith("|2026-09-23T10:00:00Z|http://127.0.0.1:"), True)
        check("removal stops without a backup, after the teardown",
              any(c.startswith("stop --no-backup") for c in calls(root)[before:]), True)

        # The sweep: the project's command, in the main checkout, only with no
        # feature in progress; a refusal is said and changes nothing.
        repo = os.path.join(root, "repo")
        os.makedirs(os.path.join(repo, ".sclaude", "local"), exist_ok=True)
        swept = os.path.join(root, "swept")
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"sweep": 'pwd > %s; echo "  removed 3 of 5"' % swept}}}, fh)
        out = bash(root, 'list_features() { :; }; db_sweep')
        check("the sweep runs in the main checkout with no feature in progress, its last line shown",
              (open(swept).read().strip() if os.path.exists(swept) else "", "INFO   database: removed 3 of 5" in out),
              (repo, True))
        os.remove(swept)
        out = bash(root, 'list_features() { printf "x\\t/t\\tcode\\n"; }; db_sweep')
        check("no sweep while a feature is in progress", (os.path.exists(swept), out.strip()), (False, ""))
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"sweep": 'echo "  REFUSE  no answer" >&2; exit 1'}}}, fh)
        out = bash(root, 'list_features() { :; }; db_sweep; echo "RC=$?"')
        check("a sweep that refuses is said, and is not fatal",
              ("left things as they were — REFUSE  no answer" in out, "RC=0" in out), (True, True))
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({}, fh)
        check("no sweep named, nothing said", bash(root, 'list_features() { :; }; db_sweep').strip(), "")
        # `sclaude done` sweeps once the feature's tree is gone, so the last
        # feature removed does not wait for the next start.
        with open(os.path.join(LIB, "commands", "done.sh")) as fh:
            done_src = fh.read()
        check("done sweeps last, after the tree and the branches are gone",
              0 < done_src.find('remove_worktree "$wt"') < done_src.find("cleaned up.")
              < done_src.find("\n  db_sweep\n"), True)
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"sweep": 'touch %s' % swept}}}, fh)
        out = bash(root, 'list_features() { :; }; db_sweep')
        check("a silent sweep is said to have said nothing, not shown its log's header",
              ("database: the sweep said nothing" in out, os.path.exists(swept)), (True, True))
        os.remove(swept)
        # A feature's stack the removal left behind, written down by db_left:
        # no sweep until the person removes it and its line.
        left = os.path.join(repo, ".sclaude", "local", "stacks-left")
        with open(left, "w") as fh:
            fh.write("prod-left\n")
        out = bash(root, 'list_features() { :; }; db_sweep')
        check("a removed feature's stack written down: no sweep, and it is named",
              ("no sweep" in out and "prod-left" in out, os.path.exists(swept)), (True, False))
        os.remove(left)
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"sweep": "exit 124"}}}, fh)
        out = bash(root, 'list_features() { :; }; db_sweep')
        check("a sweep's own 124, not the limit, is a refusal like any other",
              ("perhaps part done" in out, "left things as they were" in out), (False, True))

        # Docker down at the removal: the stack is left behind, and written
        # down in the main checkout for the sweep to wait on.
        out = bash(root, 'docker_ensure() { return 1; }; db_remove "%s"' % b)
        with open(left) as fh:
            recorded = fh.read().split()
        check("a stack left behind by its removal is written down, by its project_id",
              ("left behind" in out, recorded == [state(b)["db"]["project_id"]]), (True, True))
        os.remove(left)

        # The regression's local stage sources the file; a deployed one does not.
        write_config(a, cli, "")
        with open(envf, "w") as fh:
            fh.write("X=1\n")
        with open(os.path.join(a, ".sclaude/config.json")) as fh:
            cfg = json.load(fh)
        cfg["commands"] = {"e2e": "npm run test:e2e"}
        with open(_cfg(os.path.join(a, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)
        local = bash(root, 'source "$LIB/core/developer.sh"; source "$LIB/ship/regression.sh"; '
                           'regression_command e2e "" "%s"' % a)
        deployed = bash(root, 'source "$LIB/core/developer.sh"; source "$LIB/ship/regression.sh"; '
                              'regression_command e2e https://x.example "%s"' % a)
        check("the local stage sources the feature's db", ". %s" % envf in local, True)
        check("a deployed stage does not", "db.env" in deployed, False)
        # With the proxy down (a port nothing listens on) the address is the
        # feature's own port, which the state already records as 3100.
        check("the local stage names the feature's server",
              "export E2E_LOCAL_URL=http://localhost:3100 PORT=3100 "
              "SCLAUDE_DEV_URL=http://localhost:3100 SCLAUDE_FEATURE=a;" in local, True)
        check("a deployed stage names no local server", "E2E_LOCAL_URL=" in deployed, False)
        check("a deployed stage drops a local server it inherits",
              "unset E2E_LOCAL_URL PORT SCLAUDE_DEV_URL SCLAUDE_FEATURE;" in deployed, True)
        # A step's session gets the same address in its environment, so a
        # browser suite it runs does not fall back to the proxy's list.
        session = bash(root, 'unset PORT; dev_env_load "%s"; '
                             'echo "env=$E2E_LOCAL_URL|${PORT-none}|$SCLAUDE_DEV_URL|$SCLAUDE_FEATURE"' % a)
        check("a session started in the feature has its server in its environment, not PORT",
              "env=http://localhost:3100|none|http://localhost:3100|a" in session, True)
        bare = tempfile.mkdtemp()
        os.makedirs(os.path.join(bare, ".sclaude/local/feature"))
        with open(os.path.join(bare, ".sclaude/local/feature/state.json"), "w") as fh:
            json.dump({}, fh)
        unset = bash(root, 'unset PORT E2E_LOCAL_URL; dev_env_load "%s"; '
                           'echo "env=${E2E_LOCAL_URL-none}|${PORT-none}"' % bare)
        check("a feature with no port yet exports no address and claims none",
              ("env=none|none" in unset, "port" in open(os.path.join(
                  bare, ".sclaude/local/feature/state.json")).read()), (True, False))

        # The preview stage runs with the credentials the deployment reads, not
        # with .env.local, which is localdb for the dev server's sake.
        # The file is the one of the environment the product marks `deployed`,
        # whatever it is called.
        pvf = os.path.join(a, ".env.preview")
        with open(pvf, "w") as fh:
            fh.write("Y=1\n")
        with open(os.path.join(a, ".sclaude/config.json")) as fh:
            cfg = json.load(fh)
        cfg["environments"]["preview"] = {"env": ".env.preview", "deployed": True}
        with open(os.path.join(a, ".sclaude/config.json"), "w") as fh:
            json.dump(cfg, fh)
        preview = bash(root, 'source "$LIB/core/developer.sh"; source "$LIB/ship/regression.sh"; '
                             'regression_command e2e https://x.example "%s" preview' % a)
        prod = bash(root, 'source "$LIB/core/developer.sh"; source "$LIB/ship/regression.sh"; '
                          'regression_command e2e https://x.example "%s" prod' % a)
        local = bash(root, 'source "$LIB/core/developer.sh"; source "$LIB/ship/regression.sh"; '
                           'regression_command e2e "" "%s" local' % a)
        check("the preview stage sources .env.preview", ". %s" % pvf in preview, True)
        check("production does not", ".env.preview" in prod, False)
        check("the local stage does not", ".env.preview" in local, False)
        check("the local stage still sources its db", ". %s" % envf in local, True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def copy_cases():
    """Filling from the main database, and falling back when that fails."""
    root = tempfile.mkdtemp(prefix="sclaude-copy-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        os.makedirs(os.path.join(root, "registry"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)
        seeded = os.path.join(root, "seeded")
        docker = r"""
docker() {
  case "$1" in
    info) return 0 ;;
    inspect) echo true ;;
    exec)
      if [[ "$*" == *pg_dump* ]]; then
        [[ -f "$DUMP_FAILS" ]] && { echo "pg_dump: connection lost" >&2; return 1; }
        echo "INSERT INTO auth.users VALUES (1) ON CONFLICT DO NOTHING;"
      else
        cat >/dev/null
      fi ;;
  esac
}
"""
        for name, fails in (("ok", False), ("broken", True)):
            wt = feature_tree(root, name)
            write_config(wt, cli, "echo run >> %s" % seeded)
            with open(os.path.join(wt, ".sclaude/config.json")) as fh:
                cfg = json.load(fh)
            cfg["database"]["local"]["copyFromMain"] = True
            with open(_cfg(os.path.join(wt, ".sclaude/config.json")), "w") as fh:
                json.dump(cfg, fh)
            os.symlink(wt, os.path.join(root, "registry", name))
            flag = os.path.join(root, "dump-fails")
            if fails:
                open(flag, "w").close()
            elif os.path.exists(flag):
                os.remove(flag)
            bash(root, docker + 'ensure_db "%s"' % wt, {"DUMP_FAILS": flag})
        ok, broken = os.path.join(root, "ok"), os.path.join(root, "broken")
        check("a good copy is recorded", state(ok).get("db", {}).get("copied"), True)
        check("a good copy reads none of the product's tables",
              os.path.exists(os.path.join(ok, ".sclaude/local/feature", "db-copied-users")), False)
        check("a failed dump is not recorded as a copy",
              state(broken).get("db", {}).get("copied"), None)
        check("a failed dump falls back to the seed",
              os.path.exists(seeded) and open(seeded).read().count("run") == 1, True)
        check("and the database is ready from the seed",
              state(broken).get("db", {}).get("ready"), True)
        # Rows that do not fit: the warning names their tables and says the
        # main database is behind, when it is.
        unfit = r"""
docker() {
  case "$*" in
    *schema_migrations*)
      echo 0001; echo 0002
      [[ "$*" == *supabase_db_myapp\ * ]] || { echo 0003; echo 0004; } ;;
  esac
}
"""
        log = "\n".join(
            ['psql:<stdin>:1: ERROR:  null value in column "origin" of relation "activities" violates not-null constraint'] * 2
            + ['psql:<stdin>:9: ERROR:  new row for relation "tiers" violates check constraint "tiers_limits_shape"'])
        out = bash(root, unfit + 'db_error_tables <<<%s; echo; db_warn_main_behind supabase_db_myapp supabase_db_feature'
                   % shlex.quote(log))
        check("rows that did not fit are counted by table",
              out.splitlines()[0], "2 in public.activities, 1 in public.tiers")
        check("a main database behind the feature is named",
              "2 migration(s) behind this feature's (it stops at 0002)" in out, True)
        same = bash(root, 'docker() { echo 0001; }; db_warn_main_behind a b')
        check("a main database up to date is not warned about", same.strip(), "")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main_container_cases():
    """The main stack is named by the main checkout's project_id, not by a
    branch's: a branch that renamed it would look for main under its new name."""
    root = tempfile.mkdtemp(prefix="sclaude-main-name-")
    try:
        for name, pid in (("repo", "first"), ("wt", "renamed")):
            os.makedirs(os.path.join(root, name, "supabase"))
            with open(os.path.join(root, name, "supabase", "config.toml"), "w") as fh:
                fh.write('project_id = "%s"\n' % pid)
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude",
                           "lib", "tree", "featuredb.sh")
        body = open(src).read()
        start = body.index("db_container() {")
        end = body.index("\n}\n", body.index("db_main_container() {")) + 3
        line = re.search(r'main="\$\(db_main_container "\$\{REPO[^\n]*', body).group(0)
        line = line.replace(" || return 1", "")
        head = body[start:end] + '\nwt="%s"\n' % os.path.join(root, "wt")
        for repo, want, name in ((os.path.join(root, "repo"), "supabase_db_first",
                                  "the main stack is named from the main checkout"),
                                 ("", "supabase_db_renamed", "with no main checkout, from the tree")):
            script = head + 'REPO="%s"\n%s\necho "$main"' % (repo, line)
            out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout
            check(name, out.strip(), want)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def same_schema_cases():
    """A copy loads into main's schema, emptied, and the feature's migrations
    come after: reference rows with generated ids differ between two stacks,
    and kept, main's rows pointed at the feature's absent ones."""
    root = tempfile.mkdtemp(prefix="sclaude-schema-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        os.makedirs(os.path.join(root, "registry"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)
        dlog = os.path.join(root, "docker.log")
        docker = r"""
docker() {
  echo "$*" >> "$DOCKER_LOG"
  case "$*" in
    info*) return 0 ;;
    inspect*) echo true ;;
    *pg_dump*) echo "INSERT INTO public.t VALUES (1) ON CONFLICT DO NOTHING;" ;;
    *schema_migrations*)
      if [[ "$*" == *supabase_db_myapp\ * ]]; then printf '%s\n' $MAIN_HAS
      else echo 0001; echo 0002; fi ;;
    *string_agg*) echo "public.a, public.b" ;;
    *"select id from auth.users"*) echo 11111111-1111-1111-1111-111111111111 ;;
    *) cat >/dev/null ;;
  esac
}
"""
        for name, main_has in (("behind", "0001"), ("foreign", "0001 0009")):
            wt = feature_tree(root, name)
            for f in ("0001_a.sql", "0002_b.sql"):
                open(os.path.join(wt, "supabase", "migrations", f), "w").close()
            write_config(wt, cli, "true")
            with open(os.path.join(wt, ".sclaude/config.json")) as fh:
                cfg = json.load(fh)
            cfg["database"]["local"]["copyFromMain"] = True
            with open(os.path.join(wt, ".sclaude/config.json"), "w") as fh:
                json.dump(cfg, fh)
            os.symlink(wt, os.path.join(root, "registry", name))
            for f in (dlog, os.path.join(root, "cli.log")):
                if os.path.exists(f):
                    os.remove(f)
            bash(root, docker + 'ensure_db "%s"' % wt, {"DOCKER_LOG": dlog, "MAIN_HAS": main_has})
            ran = [c for c in calls(root) if not c.startswith("has ")]
            loaded = open(dlog).read()
            if name == "behind":
                reset = [c for c in ran if c.startswith("db reset")]
                check("a feature ahead of main is set back to main's last migration",
                      len(reset) == 1 and "--version 0001 --no-seed" in reset[0], True)
                trunc = loaded.find("-c TRUNCATE public.a, public.b;")
                check("public's tables are emptied, stopping at an error, before main's rows go in",
                      trunc >= 0 and "ON_ERROR_STOP=1" in loaded[:trunc + 40]
                      and trunc < loaded.find("-f -"), True)
                after = ran[ran.index(reset[0]) + 1:] if reset else []
                check("the feature's migrations apply after the load",
                      any(c.startswith("migration up") for c in after), True)
                check("and the copy is recorded", state(wt).get("db", {}).get("copied"), True)
            else:
                check("a main database with a migration the tree lacks is not reset to",
                      [c for c in ran if c.startswith("db reset")], [])
                check("nor its rows loaded over an emptied schema", "TRUNCATE" in loaded, False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main_up_cases():
    """The main local stack takes main's migrations — what is on main, not
    what the main checkout has checked out."""
    root = tempfile.mkdtemp(prefix="sclaude-mainup-")
    try:
        repo = os.path.join(root, "repo")
        os.makedirs(os.path.join(repo, "supabase", "migrations"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)
        with open(os.path.join(repo, "supabase", "config.toml"), "w") as fh:
            fh.write(CONFIG)
        for f in ("0001_a.sql", "0002_b.sql"):
            open(os.path.join(repo, "supabase", "migrations", f), "w").close()
        with open(_cfg(os.path.join(repo, ".sclaude/config.json")), "w") as fh:
            json.dump({"database": {"local": {"environment": "localdb", "cli": cli}}}, fh)
        git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.email=t@t",
                                         "-c", "user.name=t"] + list(a), capture_output=True)
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-qm", "base")
        # The main tree on a branch with a migration main does not have.
        git("checkout", "-qb", "other")
        open(os.path.join(repo, "supabase", "migrations", "0003_c.sql"), "w").close()
        git("add", "-A")
        git("commit", "-qm", "other")
        docker = r"""
docker() {
  case "$*" in
    inspect*) echo "$RUNNING" ;;
    *schema_migrations*) printf '%s\n' $MAIN_HAS ;;
  esac
}
"""
        out = bash(root, docker + "db_main_up", {"RUNNING": "true", "MAIN_HAS": "0001"})
        ran = calls(root)
        check("main's new migration is applied to the main stack, out of order too",
              any(c.startswith("migration up --include-all --workdir") for c in ran), True)
        check("it is said, with the count", "applying main's 1 new migration(s)" in out, True)
        check("the workdir holds main's migrations, not the checked-out branch's",
              [c for c in ran if c.startswith("has ")], ["has 0001_a.sql", "has 0002_b.sql"])
        os.remove(os.path.join(root, "cli.log"))
        bash(root, docker + "db_main_up", {"RUNNING": "true", "MAIN_HAS": "0001 0002"})
        check("a main stack up to date is left alone", calls(root), [])
        bash(root, docker + "db_main_up", {"RUNNING": "false", "MAIN_HAS": "0001"})
        check("a main stack that is not running is left alone", calls(root), [])
        out = bash(root, docker + "db_main_up", {"RUNNING": "true", "MAIN_HAS": "0001 0007"})
        check("a main stack with a migration main lacks is said, not tried",
              (calls(root), "migrations main does not (0007)" in out), ([], True))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def shared_cases():
    """The warning for schema work on a shared cloud project."""
    root = tempfile.mkdtemp(prefix="sclaude-shared-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        wt = feature_tree(root, "s", env="dev")
        with open(_cfg(os.path.join(wt, ".sclaude/config.json")), "w") as fh:
            json.dump({"environments": ENVIRONMENTS,
                       "database": {"migrations": "supabase/migrations",
                                    "local": {"environment": "localdb"}}}, fh)
        git = lambda *a: subprocess.run(["git", "-C", wt] + list(a), capture_output=True)
        git("init", "-q", "-b", "main")
        git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        out = bash(root, 'db_shared_warning "%s"' % wt)
        check("no migration, no warning", out.strip(), "")
        with open(os.path.join(wt, "supabase", "migrations", "0062_x.sql"), "w") as fh:
            fh.write("select 1;\n")
        out = bash(root, 'db_shared_warning "%s"' % wt)
        check("a migration on the shared project is warned about",
              'against "dev"' in out and "SCLAUDE_ENV=localdb" in out, True)
        on_env(wt, "localdb")
        out = bash(root, 'db_shared_warning "%s"' % wt)
        check("the same migration on localdb is fine", out.strip(), "")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def failed_start_cases():
    """A start that exits non-zero, with the stack up a moment later or never."""
    root = tempfile.mkdtemp(prefix="sclaude-featuredb-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        os.makedirs(os.path.join(root, "registry"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)

        late = feature_tree(root, "late")
        write_config(late, cli, "true")
        os.symlink(late, os.path.join(root, "registry", "late"))
        running = "docker() { [[ \"$1\" == inspect ]] && echo true; return 0; }\n"
        out = bash(root, running + 'ensure_db "%s"' % late,
                   {"STUB_START": "late", "SCLAUDE_DB_WAIT": "4"})
        envf = os.path.join(late, ".sclaude/local/feature", "db.env")
        check("a stack up after a failed start is the feature's own", os.path.isfile(envf), True)
        check("no fall-back to the shared database is announced",
              "sharing the main local database" in out, False)
        check("the wait is announced before it starts", "waiting up to 4s" in out, True)
        check("waiting for it is said", "came up after all" in out, True)

        dead = feature_tree(root, "dead")
        write_config(dead, cli, "true")
        os.symlink(dead, os.path.join(root, "registry", "dead"))
        out = bash(root, running + 'ensure_db "%s"' % dead,
                   {"STUB_START": "dead", "SCLAUDE_DB_WAIT": "2"})
        check("a stack that never comes up falls back, and says so",
              "supabase start failed" in out and "sharing the main local database" in out, True)

        # No container running: the start failed for real, and nothing waits.
        gone = feature_tree(root, "gone")
        write_config(gone, cli, "true")
        os.symlink(gone, os.path.join(root, "registry", "gone"))
        import time as _time
        began = _time.time()
        out = bash(root, 'ensure_db "%s"' % gone, {"STUB_START": "late", "SCLAUDE_DB_WAIT": "30"})
        check("with no container running the fall-back is at once",
              _time.time() - began < 10 and "sharing the main local database" in out, True)
        check("...and nothing is said about waiting", "waiting up to" in out, False)
        for tree in (dead, gone):
            check("a fall-back leaves no environment file (%s)" % os.path.basename(tree),
                  os.path.exists(os.path.join(tree, ".sclaude/local/feature", "db.env")), False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def stale_cases():
    """A migration edited or removed after the stack applied it: `migration
    up` would skip it in silence, so the stack is reset and filled again."""
    rows = [{"v": "0001", "s": ["create table a (id int)"]},
            {"v": "0002", "s": ["create table b (id int)", "comment on table b is 'b'"]}]
    files = {"0001": "create table a (id int);\n", "0002": "create table b (id int);\n\ncomment on table b is 'b';\n"}
    check("stale: the same SQL, spaced otherwise, is current", feature_db.stale_migrations(rows, files), [])
    check("stale: an edited file is changed",
          feature_db.stale_migrations(rows, dict(files, **{"0002": "create table b (id bigint);"})), ["0002 changed"])
    check("stale: a file gone is gone",
          feature_db.stale_migrations(rows, {"0001": files["0001"]}), ["0002 gone"])
    check("stale: a space taken out of a literal counts",
          feature_db.stale_migrations([{"v": "0001", "s": ["select 'a b'"]}], {"0001": "select 'ab';"}),
          ["0001 changed"])
    check("stale: statements without space between them match",
          feature_db.stale_migrations(rows, {"0001": files["0001"], "0002": "create table b (id int);comment on table b is 'b'"}), [])
    check("stale: a file not applied yet is not stale",
          feature_db.stale_migrations(rows[:1], files), [])

    root = tempfile.mkdtemp(prefix="sclaude-featuredb-stale-")
    try:
        os.makedirs(os.path.join(root, "repo"))
        os.makedirs(os.path.join(root, "registry"))
        cli = os.path.join(root, "stub-supabase")
        with open(cli, "w") as fh:
            fh.write(STUB_CLI)
        os.chmod(cli, 0o755)
        seeded = os.path.join(root, "seeded")
        a = feature_tree(root, "a")
        write_config(a, cli, "echo run >> %s" % seeded)
        with open(os.path.join(a, "supabase", "migrations", "0001_a.sql"), "w") as fh:
            fh.write(files["0001"])
        answer = os.path.join(root, "applied.json")
        with open(answer, "w") as fh:
            json.dump(rows[:1], fh)
        # The stack's answer to the one query db_stale asks.
        docker = 'docker() { [[ "$1" == exec ]] && cat "%s"; return 0; }\n' % answer
        bash(root, docker + 'ensure_db "%s"' % a)
        check("stale: a current stack is migrated, not reset",
              [c.split(" ")[0] + " " + c.split(" ")[1] for c in calls(root)
               if c.startswith(("migration up", "db reset"))], ["migration up"])
        check("stale: and filled once", open(seeded).read().count("run"), 1)

        with open(os.path.join(a, "supabase", "migrations", "0001_a.sql"), "w") as fh:
            fh.write("create table a (id bigint);\n")
        before = len(calls(root))
        out = bash(root, docker + 'ensure_db "%s"' % a)
        ran = calls(root)[before:]
        check("stale: an edited migration resets the stack",
              any(c.startswith("db reset --workdir") for c in ran)
              and not any(c.startswith("migration up") for c in ran), True)
        check("stale: and says which", "0001 changed" in out, True)
        check("stale: the reset stack is filled again", open(seeded).read().count("run"), 2)
        check("stale: and ends ready", state(a).get("db", {}).get("ready"), True)

        before = len(calls(root))
        bash(root, docker + 'db_rebuild "%s"' % a)
        check("stale: a rebuild resets once, not twice",
              len([c for c in calls(root)[before:] if c.startswith("db reset")]), 1)

        # Two starts at once on a migration edited since: one reset, and the
        # other finds the stack current. The reset takes a while and leaves the
        # stack holding the file it applied, as a real one does.
        slow = os.path.join(root, "slow-reset")
        with open(slow, "w") as fh:
            fh.write('#!/usr/bin/env bash\nif [[ "$1" == db ]]; then sleep 1; '
                     'printf \'[{"v": "0001", "s": ["%%s"]}]\' "$(cat %s)" > %s; fi\nexec "%s" "$@"\n'
                     % (os.path.join(a, "supabase", "migrations", "0001_a.sql"), answer, cli))
        os.chmod(slow, 0o755)
        write_config(a, slow, "echo run >> %s" % seeded)
        with open(os.path.join(a, "supabase", "migrations", "0001_a.sql"), "w") as fh:
            fh.write("create table a (id text)")
        before = len(calls(root))
        fills = open(seeded).read().count("run")
        bash(root, docker + 'ensure_db "%s" & ensure_db "%s" & wait' % (a, a))
        check("stale: two starts at once reset the stack once",
              len([c for c in calls(root)[before:] if c.startswith("db reset")]), 1)
        check("stale: and fill it once", open(seeded).read().count("run") - fills, 1)

        # A rebuild beside a start: the start waits, says so, and neither
        # migrates nor fills the stack under the rebuild.
        fills = open(seeded).read().count("run")
        out = bash(root, docker + 'db_rebuild "%s" & sleep 0.5; ensure_db "%s"; wait' % (a, a))
        check("stale: a start beside a rebuild waits for it", "waiting for it" in out, True)
        check("stale: and the stack is filled once", open(seeded).read().count("run") - fills, 1)

        # A holder that never lets go: given up with a warning, not waited on.
        out = bash(root, docker + 'exec 8>"%s"; flock 8; ( ensure_db "%s" )'
                   % (os.path.join(a, ".sclaude/local/feature", "db.lock"), a),
                   {"SCLAUDE_DB_LOCK_WAIT": "1"})
        check("stale: a lock never released is given up with a warning",
              "going on without waiting" in out, True)
        write_config(a, cli, "echo run >> %s" % seeded)

        before = len(calls(root))
        bash(root, 'docker() { [[ "$1" == exec ]] && return 1; return 0; }\nensure_db "%s"' % a)
        check("stale: a stack that cannot be asked is not reset",
              any(c.startswith("db reset") for c in calls(root)[before:]), False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    config_cases()
    env_cases()
    ensure_cases()
    stale_cases()
    failed_start_cases()
    copy_cases()
    same_schema_cases()
    main_container_cases()
    main_up_cases()
    shared_cases()
    finish()


if __name__ == "__main__":
    sys.exit(main())
