#!/usr/bin/env python3
"""docs/install, served as https://sclaude.dev/install for
`curl -fsSL https://sclaude.dev/install | bash`, run against a fake git:

- piped to bash, it clones the public repository over HTTPS into ~/sclaude
  and runs its install.sh with the arguments after `bash -s --`;
- SCLAUDE_DIR names another folder;
- a folder already holding the clone is not cloned again: its install.sh runs;
- a folder that holds something else is refused, and nothing runs;
- without git it says so and stops;
- a download cut short before its last line runs nothing.

Run it with: python3 tests/get-sclaude.py
"""
import os
import stat
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "docs", "install")
URL = "https://github.com/personalautomation/SClaude.git"
failures = []

FAKE_GIT = r"""#!/bin/sh
echo "git $*" >> "$LOG"
[ "$1" = clone ] || exit 0
eval "dir=\${$#}"
mkdir -p "$dir/.git"
mkdir -p "$dir/bin" && : > "$dir/bin/sclaude"
printf '#!/bin/sh\necho "install.sh $*" >> "$LOG"\n' > "$dir/install.sh"
chmod +x "$dir/install.sh"
"""


def check(name, ok, detail=""):
    if not ok:
        failures.append(f"{name}: {detail}")


def run(tmp, args=(), text=None, git=True, env=None):
    home = os.path.join(tmp, "home")
    os.makedirs(home, exist_ok=True)
    bindir = os.path.join(tmp, "bin")
    os.makedirs(bindir, exist_ok=True)
    fake = os.path.join(bindir, "git")
    if git:
        with open(fake, "w") as f:
            f.write(FAKE_GIT)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
    elif os.path.exists(fake):
        os.remove(fake)
    log = os.path.join(tmp, "log")
    open(log, "w").close()
    # Only the fake git and the basic tools: a real git must not be found.
    tools = os.path.join(tmp, "tools")
    os.makedirs(tools, exist_ok=True)
    for tool in ("bash", "sh", "mkdir", "chmod", "printf", "cat"):
        for d in ("/usr/bin", "/bin", "/opt/homebrew/bin", "/usr/local/bin"):
            src = os.path.join(d, tool)
            if os.path.exists(src) and not os.path.exists(os.path.join(tools, tool)):
                os.symlink(src, os.path.join(tools, tool))
    e = {"HOME": home, "PATH": bindir + ":" + tools, "LOG": log, **(env or {})}
    with open(SCRIPT) as f:
        body = f.read() if text is None else text
    # A session of its own: no terminal to ask at, as in a bench.
    out = subprocess.run(["bash", "-s", "--", *args], input=body, capture_output=True, text=True,
                         env=e, start_new_session=True, timeout=30)
    with open(log) as f:
        return out, f.read().splitlines(), home


with tempfile.TemporaryDirectory() as tmp:
    out, log, home = run(tmp, ["--extras", "--update=off"])
    check("fresh rc", out.returncode == 0, out.stderr)
    check("fresh clone", log[:1] == [f"git clone --quiet {URL} {home}/sclaude"], log)
    check("fresh install", log[1:] == ["install.sh --extras --update=off"], log)

    out, log, home = run(tmp)
    check("again rc", out.returncode == 0, out.stderr)
    check("again: no clone, install.sh runs", log == ["install.sh "] or log == ["install.sh"], log)

with tempfile.TemporaryDirectory() as tmp:
    out, log, home = run(tmp, env={"SCLAUDE_DIR": os.path.join(tmp, "elsewhere")})
    check("SCLAUDE_DIR", log[:1] == [f"git clone --quiet {URL} {tmp}/elsewhere"], log)

for occupied in (["notes"], [".git", "install.sh"]):  # a folder; a repository that is not sclaude
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "home", "sclaude")
        os.makedirs(os.path.join(folder, occupied[0]))
        for name in occupied[1:]:
            open(os.path.join(folder, name), "w").close()
        out, log, _ = run(tmp)
        check(f"{occupied} refused", out.returncode == 1 and log == [], (out.returncode, log))
        check(f"{occupied} said", "not a checkout of sclaude" in out.stderr, out.stderr)

with tempfile.TemporaryDirectory() as tmp:
    out, log, _ = run(tmp, git=False)
    check("no git", out.returncode == 1 and "git is needed first" in out.stderr, out.stderr)

with tempfile.TemporaryDirectory() as tmp:
    with open(SCRIPT) as f:
        whole = f.read()
    cut = whole[:whole.rindex('sclaude_get "$@"')]  # everything before the call
    for size in (len(cut) // 2, len(cut)):
        out, log, _ = run(tmp, text=whole[:size])
        check(f"cut at {size} runs nothing", log == [], log)

for f in failures:
    print("FAIL:", f)
print("get-sclaude: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
raise SystemExit(1 if failures else 0)
