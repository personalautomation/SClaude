#!/usr/bin/env python3
"""docs/install, served as https://sclaude.dev/install for
`curl -fsSL https://sclaude.dev/install | bash`, run against a fake git:

- piped to bash, it clones the public repository over HTTPS into ~/sclaude
  and runs its install.sh with the arguments after `bash -s --`;
- a download cut short at the checkout takes the folder away again;
- the clone leaves the site out: no file content fetched until checked out,
  and a sparse-checkout whose patterns, applied by a real git, keep sclaude
  and its guides and leave site/ and the site's part of docs/ out;
- SCLAUDE_DIR names another folder;
- a folder already holding the clone is not cloned again: its install.sh runs;
- a folder that holds something else is refused, and nothing runs;
- without git it says so and stops;
- a download cut short before its last line runs nothing.

Run it with: python3 tests/get-sclaude.py
"""
import os
import re
import shlex
import stat
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "docs", "install")
URL = "https://github.com/personalautomation/SClaude.git"
failures = []

FAKE_GIT = r"""#!/bin/sh
echo "git $*" >> "$LOG"
[ "$3" = checkout ] && [ -n "$CUT" ] && exit 1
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
    for tool in ("bash", "sh", "mkdir", "chmod", "printf", "cat", "rm"):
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
    d = f"{home}/sclaude"
    check("fresh clone", log[:1] == [f"git clone --quiet --filter=blob:none --no-checkout {URL} {d}"], log)
    check("fresh sparse", log[1:2] and log[1].startswith(f"git -C {d} sparse-checkout set --no-cone "), log)
    check("fresh checkout", log[2:3] == [f"git -C {d} checkout --quiet"], log)
    check("fresh install", log[3:] == ["install.sh --extras --update=off"], log)

    out, log, home = run(tmp)
    check("again rc", out.returncode == 0, out.stderr)
    check("again: no clone, install.sh runs", log == ["install.sh "] or log == ["install.sh"], log)

# A download cut short at the checkout takes the folder away, so that the
# next run clones again rather than refusing it.
with tempfile.TemporaryDirectory() as tmp:
    out, log, home = run(tmp, env={"CUT": "1"})
    check("cut rc", out.returncode == 1, out.returncode)
    check("cut said", "cut short" in out.stderr, out.stderr)
    check("cut folder gone", not os.path.exists(os.path.join(home, "sclaude")), log)
    check("cut no install", not any(line.startswith("install.sh") for line in log), log)
    out, log, home = run(tmp)
    check("cut then again clones", log[:1] and log[0].startswith("git clone"), log)

with tempfile.TemporaryDirectory() as tmp:
    out, log, home = run(tmp, env={"SCLAUDE_DIR": os.path.join(tmp, "elsewhere")})
    check("SCLAUDE_DIR", log[:1] == [f"git clone --quiet --filter=blob:none --no-checkout {URL} {tmp}/elsewhere"], log)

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

# The patterns themselves, applied by a real git to a repository with a file
# of each kind: what sclaude runs and its guides stay, the site goes.
with open(SCRIPT) as f:
    found = re.search(r"sparse-checkout set --no-cone \\\n(.*?) 2>/dev/null", f.read(), re.S)
check("patterns found", found, "no `sparse-checkout set --no-cone` in docs/install")
if found:
    patterns = shlex.split(found.group(1).replace("\\\n", " "))
    KEPT = ["bin/sclaude", "install.sh", "sclaude/lib/core/x.sh", "tests/run", "wiki/build.py",
            "docs/setup.md", "docs/troubleshooting.md", "docs/schema/config.json", "docs/install",
            "docs/presentations/README.md"]
    LEFT = ["site/build.py", "site/materials/a.html", "docs/index.html", "docs/pages.css", "docs/CNAME",
            "docs/media/a.mp4", "docs/presentations/deck.html", "docs/presentations/build.py",
            "docs/materials/a.html", "docs/help/index.html", "docs/.well-known/security.txt"]
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = os.path.join(tmp, "src"), os.path.join(tmp, "dst")
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args, cwd=tmp):
            return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@t", *args], cwd=cwd,
                                  env=env, capture_output=True, text=True)
        git("init", "-q", src)
        # Only a git without the flag is passed over: patterns it refuses fail.
        usage = git("sparse-checkout", "set", "-h", cwd=src)
        modern = re.search(r"--(\[no-\]|no-)cone", usage.stdout + usage.stderr) is not None
        if not modern:
            print("get-sclaude: patterns not checked — this git has no `sparse-checkout --no-cone`")
        else:
            for name in KEPT + LEFT:
                os.makedirs(os.path.dirname(os.path.join(src, name)) or src, exist_ok=True)
                with open(os.path.join(src, name), "w") as f:
                    f.write(name)
            git("add", "-A", cwd=src)
            git("commit", "-qm", "all", cwd=src)
            git("clone", "-q", "--no-checkout", src, dst)
            applied = git("sparse-checkout", "set", "--no-cone", *patterns, cwd=dst)
            git("checkout", "-q", cwd=dst)
            check("patterns taken", applied.returncode == 0, applied.stderr)
            for name in KEPT:
                check(f"kept {name}", os.path.exists(os.path.join(dst, name)), patterns)
            for name in LEFT:
                check(f"left out {name}", not os.path.exists(os.path.join(dst, name)), patterns)

for f in failures:
    print("FAIL:", f)
print("get-sclaude: %s" % ("ok" if not failures else f"{len(failures)} failure(s)"))
raise SystemExit(1 if failures else 0)
