#!/usr/bin/env python3
#
# A step's session outlives the code that started it.
#
# bash keeps the functions it sourced, and a session runs for hours: the fix
# for step 4's rounds was pushed while a review session ran, and that
# session's /exit would have been handled by the old code — which closes the
# step with new findings open. code_reload, between claude's exit and anything
# done about it, replaces the process with the sclaude now on disk.
#
# Guarded here, with a stand-in for bin/sclaude:
#
#   * unchanged code carries on in the same process;
#   * a changed module hands the session's end to the new sclaude, with the
#     feature, the step and the session;
#   * SCLAUDE_NO_RELOAD keeps the old process;
#   * run_step calls it after claude, before session_ended, and the command it
#     names is dispatched to session_ended.
#
# The regression gate goes round in-process after a fixing session, and the
# friction review after that session may publish a fix to sclaude: the next
# run used to keep the old code and fail the same way. regression_reload,
# before every run, restarts sclaude on a changed fingerprint — for local and
# preview, not prod — carrying the gate's locals and attempt counts across
# the exec for regression_carried to take back; unchanged code and
# SCLAUDE_NO_RELOAD carry on.
#
# Run it with: python3 tests/reload.py
import os
import shutil
import subprocess
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402 — shell functions found by name

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")

failures = []


def check(name, got, want):
    if got != want:
        failures.append((name, want, got))


def functions(names):
    """The named shell functions, found by name in the whole library."""
    return benchlib.functions(names, missing=lambda name: failures.append(("function-present-" + name, True, False)))



with open(os.path.join(LIB, "cycle", "run.sh")) as fh:
    RUN = fh.read()
BIN = "".join(open(os.path.join(ROOT, _p)).read()
    for _p in ("bin/sclaude", "sclaude/lib/commands/start.sh", "sclaude/lib/commands/menu.sh", "sclaude/lib/commands/step_commands.sh", "sclaude/lib/commands/done.sh", "sclaude/lib/commands/feature_commands.sh"))
BODY = functions(["code_fingerprint", "code_reload"])
GATE_BODY = functions(["code_fingerprint", "regression_reload", "regression_restart", "regression_carry_for", "regression_carried"])
with open(os.path.join(LIB, "ship", "regression_gate.sh")) as fh:
    GATE = fh.read()
# The list of what is carried is a declaration, not a function.
_c = GATE.index("\nGATE_CARRIED=(") + 1
GATE_BODY = GATE[_c:GATE.index(")\n", _c) + 2] + GATE_BODY

tmp = tempfile.mkdtemp()
try:
    inst = os.path.join(tmp, "inst")
    lib = os.path.join(inst, "sclaude", "lib")
    os.makedirs(os.path.join(lib, "cycle"))
    os.makedirs(os.path.join(inst, "bin"))
    with open(os.path.join(lib, "cycle", "run.sh"), "w") as fh:
        fh.write("old() { :; }\n")
    with open(os.path.join(inst, "bin", "sclaude"), "w") as fh:
        fh.write('#!/usr/bin/env bash\necho "NEW SCLAUDE $*"\n')
    os.chmod(os.path.join(inst, "bin", "sclaude"), 0o755)

    def run(edit_between, env_extra=""):
        script = ('info() { echo "$*"; }\nINSTRUMENTS=%s; LIB=%s\n%s\n'
                  'SCLAUDE_CODE="$(code_fingerprint)"\n%s\n%s'
                  'code_reload demo review S1\necho "OLD CARRIES ON"\n'
                  % (inst, lib, BODY, edit_between, env_extra))
        return subprocess.run(["bash", "-c", script], capture_output=True,
                              text=True, timeout=30).stdout

    out = run("")
    check("unchanged-carries-on", "OLD CARRIES ON" in out and "NEW SCLAUDE" not in out, True)

    out = run('echo "new() { :; }" >> %s/cycle/run.sh' % lib)
    check("changed-hands-over", "NEW SCLAUDE _session-ended demo review S1" in out, True)
    check("changed-does-not-return", "OLD CARRIES ON" in out, False)

    out = run('echo "newer() { :; }" >> %s/cycle/run.sh' % lib, "SCLAUDE_NO_RELOAD=1\n")
    check("opt-out-carries-on", "OLD CARRIES ON" in out and "NEW SCLAUDE" not in out, True)

    # --- the regression gate ------------------------------------------------------
    wt = os.path.join(tmp, "wt")
    feat = os.path.join(wt, ".sclaude", "local", "feature")
    os.makedirs(feat)
    git = ["git", "-C", wt, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "one"], check=True)
    head = subprocess.run(git[:3] + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    note = os.path.join(feat, "regression.blocked")
    gbin = os.path.join(inst, "bin", "sclaude")
    # The stand-in prints what the gate carried across the exec.
    with open(gbin, "w") as fh:
        fh.write('#!/usr/bin/env bash\necho "NEW SCLAUDE $*"\n'
                 'echo "CARRY=$SCLAUDE_GATE_CARRY reran=$SCLAUDE_GATE_reran fixed=$SCLAUDE_GATE_fixed_here '
                 'blocked=$SCLAUDE_GATE_blocked_reruns only=$SCLAUDE_GATE_only '
                 'attempts=$SCLAUDE_GATE_attempts ofixes=$SCLAUDE_GATE_ofixes head=$SCLAUDE_GATE_head"\n')
    def sh(script):
        return subprocess.run(["bash", "-c", script], capture_output=True,
                              text=True, timeout=30).stdout

    def carries_on(out):
        return "OLD CARRIES ON" in out and "NEW SCLAUDE" not in out

    def dropped(out):
        return ("TOOK" not in out and "reran=0 fixed=0 only=" in out
                and "SET " not in out and out.rstrip().endswith("\n0"))

    STUBS = ('info() { echo "$*"; }\n'
             'state_get() { case "$2" in *.attempts) echo 1 ;; *.orchestrator_fixes) echo 1 ;; esac; }\n'
             'state_set() { echo "SET $2=$3"; }\n')

    def gate(edit_between, stage="local", env_extra=""):
        with open(note, "w") as fh:
            fh.write("cause outside\n")
        script = ('%sINSTRUMENTS=%s; LIB=%s\n%s\n'
                  'SCLAUDE_CODE="$(code_fingerprint)"\n%s\n%s'
                  'reran=1 blocked_reruns=1 fixed_here=1 only="lint e2e" rerun_part=e2e\n'
                  'regression_reload %s demo %s\necho "OLD CARRIES ON"\n'
                  % (STUBS, inst, lib, GATE_BODY, edit_between, env_extra, wt, stage))
        return sh(script)

    out = gate("")
    check("gate-unchanged-carries-on", carries_on(out), True)

    for stage in ("local", "preview"):
        out = gate('echo "g%s() { :; }" >> %s/cycle/run.sh' % (stage, lib), stage)
        check("gate-changed-restarts-" + stage, "NEW SCLAUDE _gate-reload demo" in out, True)
        check("gate-changed-does-not-return-" + stage, "OLD CARRIES ON" in out, False)
        check("gate-changed-carries-" + stage,
              "CARRY=demo/%s reran=1 fixed=1 blocked=1 only=lint e2e attempts=1 ofixes=1 head=%s"
              % (stage, head) in out, True)
        check("gate-changed-keeps-note-" + stage, os.path.exists(note), True)

    out = gate('echo "gprod() { :; }" >> %s/cycle/run.sh' % lib, "prod")
    check("gate-prod-carries-on", carries_on(out), True)

    out = gate('echo "gopt() { :; }" >> %s/cycle/run.sh' % lib, "local", "SCLAUDE_NO_RELOAD=1\n")
    check("gate-opt-out-carries-on", carries_on(out), True)

    # Taken back by the gate it reaches: its own into its locals and the
    # state, another gate's dropped; the environment is cleared either way.
    def carried(carry, at=None):
        script = ('%s%s\n'
                  'export SCLAUDE_GATE_CARRY=%s SCLAUDE_GATE_reran=1 SCLAUDE_GATE_fixed_here=1 '
                  'SCLAUDE_GATE_only="lint e2e" SCLAUDE_GATE_attempts=2 SCLAUDE_GATE_ofixes=1 '
                  'SCLAUDE_GATE_head=%s\n'
                  'f() { local reran=0 fixed_here=0 only="" blocked_reruns=0 rerun_part="" ran_only="" '
                  'ran_tree="" ran_built="" REGRESSION_TESTS="" REGRESSION_BUILT=""\n'
                  '  regression_carried %s demo local && echo TOOK\n'
                  '  echo "reran=$reran fixed=$fixed_here only=$only"; }\n'
                  'f\nenv | grep -c "^SCLAUDE_GATE_" || true\n'
                  % (STUBS, GATE_BODY, carry, at or head, wt))
        return sh(script)

    out = carried("demo/local")
    check("carried-taken", "TOOK" in out and "reran=1 fixed=1 only=lint e2e" in out, True)
    check("carried-counts-restored",
          "SET regression.local.attempts=2" in out and "SET regression.local.orchestrator_fixes=1" in out, True)
    check("carried-cleared", out.rstrip().endswith("\n0"), True)
    out = carried("other/local")
    check("carried-other-dropped", dropped(out), True)
    # A session committed on the way: the carry was about the tree before.
    out = carried("demo/local", "0" * 40)
    check("carried-moved-tree-dropped", dropped(out), True)

    # One answer for the gate and for step 4's way back: this feature and
    # stage, at the HEAD the carry was made from; anything else is no carry.
    def carry_for(carry, at, slug="demo", stage="local"):
        script = ('%s%s\nSCLAUDE_GATE_CARRY=%s SCLAUDE_GATE_head=%s\n'
                  'regression_carry_for %s %s %s && echo YES || echo NO\n'
                  % (STUBS, GATE_BODY, carry, at, wt, slug, stage))
        return sh(script).strip()

    check("carry-for-ours", carry_for("demo/local", head), "YES")
    check("carry-for-other-feature", carry_for("other/local", head), "NO")
    check("carry-for-other-stage", carry_for("demo/preview", head), "NO")
    check("carry-for-moved-head", carry_for("demo/local", "0" * 40), "NO")
    check("carry-for-none", carry_for("''", "''"), "NO")

    gate_fn = GATE[GATE.index("\nregression_gate() {"):]
    loop = gate_fn[gate_fn.index("  while :; do\n"):]
    check("gate-reload-before-each-run",
          -1 < loop.find('regression_reload "$wt" "$slug" "$stage"') < loop.find("regression_run "), True)
    check("gate-takes-carry-before-note",
          -1 < gate_fn.find('regression_carried "$wt" "$slug" "$stage"')
          < gate_fn.find('if [[ "$carried" -eq 0 && -s "$note" ]]'), True)
    check("gate-preview-fix-restarts-with-carry",
          'exec "$INSTRUMENTS/bin/sclaude" "$slug"' not in gate_fn
          and 'regression_restart "$wt" "$slug" "$stage"' in gate_fn, True)
    check("gate-reload-dispatched", '_gate-reload)  shift; cmd_gate_reload' in BIN, True)
    reload_cmd = BIN[BIN.index("cmd_gate_reload() {"):]
    reload_cmd = reload_cmd[:reload_cmd.index("\n}\n")]
    check("gate-reload-auto-goes-on", "auto_here" in reload_cmd and "auto_loop" in reload_cmd
          and 'cmd_resume "$slug"' in reload_cmd, True)
    check("gate-reload-keeps-carry-from-children", 'export -n "$v"' in reload_cmd, True)
    check("gate-restart-skips-review-close",
          '! regression_carry_for "$wt" "$slug" local && ! review_close_gate' in RUN, True)
    check("gate-restart-no-early-push",
          '[[ "$step" == "review" ]] && ! regression_carry_for "$wt" "$slug" local \\\n'
          '      && { regression_push_fix' in RUN, True)
    check("gate-carry-only-through-predicate", "SCLAUDE_GATE_CARRY" in RUN, False)
    check("gate-no-sync-under-carry",
          '&& ! regression_carry_for "$wt" "$slug" "$stage" && sync_unpublished "$wt"' in GATE, True)

    # --- wiring -----------------------------------------------------------------
    tail = RUN[RUN.index("\nrun_step() {"):]
    tail = tail[:tail.index("\n}\n")]
    check("reload-before-session-ended",
          tail.rstrip().endswith('code_reload "$slug" "$step" "$session"\n'
                                 '  session_ended "$wt" "$slug" "$step" "$session"'), True)
    check("fingerprint-at-load", 'SCLAUDE_CODE="$(code_fingerprint)"' in BIN, True)
    check("dispatched", '_session-ended) shift; cmd_session_ended "$@" ;;' in BIN, True)
    cmd = BIN[BIN.index("cmd_session_ended() {"):]
    cmd = cmd[:cmd.index("\n}\n")]
    check("dispatch-ends-the-session", 'session_ended "$wt" "$slug" "$step" "$session"' in cmd, True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

if failures:
    for name, want, got in failures:
        print("FAIL %s: want %r, got %r" % (name, want, got))
    sys.exit(1)
print("ok")
