#!/usr/bin/env python3
#
# The shared Chrome started for a step (ensure_chrome in
# sclaude/lib/tree/worktree.sh): when chrome-debug fails, the terminal says
# why — its own message from the log — rather than leaving the session to
# find "Chrome can't start" with the reason in a file nobody read.
#
# Run it with: python3 tests/chrome-start.py
import os
import subprocess
import sys
import tempfile

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sclaude", "lib")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402


def run(root, chrome_debug, ticks=24):
    stub = os.path.join(root, "bin")
    os.makedirs(stub, exist_ok=True)
    # No browser answers on the port: the start path is the one taken.
    with open(os.path.join(stub, "curl"), "w") as fh:
        fh.write("#!/bin/sh\nexit 7\n")
    with open(os.path.join(stub, "chrome-debug"), "w") as fh:
        fh.write("#!/bin/sh\n" + chrome_debug)
    for name in ("curl", "chrome-debug"):
        os.chmod(os.path.join(stub, name), 0o755)
    wt = os.path.join(root, "wt")
    os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"), exist_ok=True)
    script = """
set -uo pipefail
info() { echo "INFO $*"; }
warn() { echo "WARN $*"; }
source "%s/core/state.sh"
source "%s/tree/worktree.sh"
dev_address() { echo "http://f1.localhost"; }
CHROME_WAIT_TICKS=%d
ensure_chrome "%s"
""" % (LIB, LIB, ticks, wt)
    env = dict(os.environ)
    env["PATH"] = stub + os.pathsep + env.get("PATH", "")
    env["HOME"] = root
    env["CHROME_DEBUG_PORT"] = "1"
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=env, timeout=60)
    return done.stdout


with tempfile.TemporaryDirectory() as root:
    # A sandbox the kernel refuses: chrome-debug's own message, every line.
    out = run(os.path.join(root, "a"),
              'echo "chrome-debug: starting"\n'
              'echo "chrome-debug: Chrome has no usable sandbox — this kernel restricts" >&2\n'
              'echo "  user namespaces (AppArmor)" >&2\n'
              'echo "" >&2\n'
              'echo "  then: sudo apparmor_parser -r /etc/apparmor.d/chrome-debug" >&2\n'
              'exit 1\n')
    check_true("failed: said as a warning, with the exit code",
               "WARN   chrome: chrome-debug could not start the browser (exit 1)" in out)
    check("failed: the reason is chrome-debug's last message, its lines under it",
          [line for line in out.splitlines() if line.startswith("WARN     ")],
          ["WARN     chrome-debug: Chrome has no usable sandbox — this kernel restricts",
           "WARN       user namespaces (AppArmor)",
           "WARN       then: sudo apparmor_parser -r /etc/apparmor.d/chrome-debug"])
    check_true("failed: the log is named", "chrome.log" in out)
    check_true("failed: not said to be starting", "chrome: starting" not in out)

    # Nothing said, only an exit code.
    out = run(os.path.join(root, "b"), "exit 3\n")
    check_true("silent failure: its exit and that it said nothing",
               "(exit 3)" in out and "WARN     chrome-debug said nothing" in out)

    # Some other words, no message of chrome-debug's own: the last lines.
    out = run(os.path.join(root, "c"), 'echo "Segmentation fault" >&2\nexit 139\n')
    check_true("other failure: its last words", "WARN     Segmentation fault" in out)

    # Up within the wait.
    out = run(os.path.join(root, "d"), 'echo "chrome-debug: ready on port 1"\n')
    check("up: said once, no warning",
          ("INFO   chrome: up on port 1" in out, "WARN" in out), (True, False))

    # Still starting when the wait ends: no verdict yet, as before.
    out = run(os.path.join(root, "e"), "sleep 3\nexit 1\n", ticks=2)
    check("slow: said to be starting, no warning",
          ("chrome: starting on port 1" in out, "WARN" in out), (True, False))

finish()
