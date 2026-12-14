#!/usr/bin/env python3
"""bin/wsl-update, the parts that run without a network:

- --help is not a run: it prints the usage from the header while the timer's
  run holds the lock, and leaves no log behind, wherever it stands among the
  arguments; a step name it does not know, or two names in one argument, is
  refused before the lock;
- the projects of the dependency report are the list file's, sclaude's
  products (home-folder repositories with .sclaude/, the main checkouts of the
  trees in sclaude's registry) and the current one, each once, a feature's
  worktree standing for its product;
- a major a project's dependabot.yml ignores, in an npm entry for the
  project's root, is shown as held, plain, and not counted as waiting;
- a project's nested packages with a lockfile of their own (not workspaces of
  the root, not in node_modules or hidden folders, at most three levels down)
  are reported each as <project>/<sub>, held by the dependabot entry for their
  folder; in a git checkout only those git tracks; one without node_modules
  is said as not installed and not counted;
- npm's own error under --json is said as a failed report, not read as a
  package;
- free_disk skips the tools that are not there, and never asks sudo for a
  password; it loads nvm for npm and pnpm, hands apt DEBIAN_FRONTEND through
  sudo, and skips a uv cache another uv holds instead of waiting for it.
- its default for sclaude's dev registry is DEV_REGISTRY's in
  sclaude/lib/tree/worktree.sh.

Run it with: python3 tests/wsl-update.py
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "wsl-update")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
ORANGE = "\x1b[38;5;208m"

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main",
                    *args], cwd=cwd, check=True, capture_output=True)


def world(tmp):
    """A home folder with a fake npm, sudo, docker, pnpm and uv out of reach;
    the environment to run the script in."""
    home = os.path.join(tmp, "home")
    fake = os.path.join(tmp, "fakebin")
    os.makedirs(home)
    # npm: `outdated --json` prints the project's outdated.json (exit 1 when
    # something is outdated, as npm does), `cache verify` and `audit` succeed.
    write(os.path.join(fake, "npm"), """#!/bin/sh
case "$1" in
  outdated) if [ -f outdated.json ]; then cat outdated.json; exit 1; fi; echo '{}' ;;
  cache) echo "Cache verified and compressed" ;;
esac
exit 0
""", 0o755)
    # node, for the node check of the steps that need it.
    write(os.path.join(fake, "node"), "#!/bin/sh\necho v1.0.0\n", 0o755)
    # sudo that would ask for a password; docker that is not running.
    write(os.path.join(fake, "sudo"), "#!/bin/sh\nexit 1\n", 0o755)
    write(os.path.join(fake, "docker"), "#!/bin/sh\nexit 1\n", 0o755)
    # The PATH holds the fakes and the tools the script needs, linked one by one,
    # so a pnpm or uv installed on this machine stays out of reach.
    # The free space stays put: the benches beside this one delete their own
    # files, which read as space a clean-up freed.
    write(os.path.join(fake, "df"), "#!/bin/sh\necho Avail\necho 50000000000\n", 0o755)
    for tool in ("bash", "sh", "git", "python3", "numfmt", "sed", "awk", "grep", "tail", "head",
                 "tr", "cut", "wc", "sort", "readlink", "date", "hostname", "mkdir", "tee", "flock",
                 "cat", "ls", "xargs", "rm", "timeout", "dirname", "paste", "env", "du", "find",
                 "apt-get", "mapfile"):
        found = subprocess.run(["bash", "-c", "type -P " + tool], capture_output=True, text=True).stdout.strip()
        if found and not os.path.exists(os.path.join(fake, tool)):
            os.symlink(found, os.path.join(fake, tool))
    env = {"HOME": home, "PATH": fake, "XDG_STATE_HOME": os.path.join(tmp, "state"),
           "XDG_CONFIG_HOME": os.path.join(tmp, "config"), "NVM_DIR": os.path.join(tmp, "nvm"),
           "SCLAUDE_DEV_REGISTRY": os.path.join(tmp, "registry"), "LANG": "C.UTF-8",
           "WSL_DISTRO_NAME": "TestDistro"}
    return home, env


def run(env, *steps, cwd):
    out = subprocess.run(["bash", SCRIPT, *steps], capture_output=True, text=True, env=env,
                         cwd=cwd, timeout=120, stdin=subprocess.DEVNULL)
    return out.returncode, out.stdout + out.stderr


def up_to_date(out):
    """The names of the blocks reported all up to date, in order."""
    return [ln.split()[0] for ln in ANSI.sub("", out).splitlines() if "all up to date" in ln]


def row(out, name):
    """The line of the table about the package <name>, colours kept."""
    return next((ln for ln in out.splitlines() if ANSI.sub("", ln).split()[:1] == [name]), "")


def project(path, outdated=None, dependabot=None):
    write(os.path.join(path, "package.json"), "{}\n")
    if outdated is not None:
        write(os.path.join(path, "outdated.json"), json.dumps(outdated))
    if dependabot is not None:
        write(os.path.join(path, ".github", "dependabot.yml"), dependabot)


# --help and a wrong step name.
with tempfile.TemporaryDirectory() as tmp:
    state = os.path.join(tmp, "wsl-update")
    os.makedirs(state)
    env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp, HOME=tmp)
    with open(os.path.join(state, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def call(*args):
            return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True,
                                  env=env, timeout=30, stdin=subprocess.DEVNULL)
        out, bad, pair, late = (call("--help"), call("no_such_step"), call("free_disk report_projects"),
                                call("report_projects", "--help"))
    check("help answers while a run holds the lock", out.returncode, 0)
    check("help prints the usage", "wsl-update --help" in out.stdout, True)
    check("help ends at the header's end", out.stdout.rstrip().endswith("failed."), True)
    check("help writes no log", [f for f in os.listdir(state) if f.endswith(".log")], [])
    check("an unknown step is refused before the lock", bad.returncode, 64)
    check_true("the refusal names the steps", "free_disk" in bad.stderr)
    check("two step names in one argument are refused", pair.returncode, 64)
    check("--help after a step prints the help", (late.returncode, "wsl-update --help" in late.stdout),
          (0, True))


# The projects: the union, each once.
with tempfile.TemporaryDirectory() as tmp:
    home, env = world(tmp)
    listed = os.path.join(home, "listed")
    project(listed)
    os.symlink(listed, os.path.join(home, "listed-link"))
    write(os.path.join(tmp, "config", "sclaude", "projects"),
          "# mine\n~/listed\n%s  # the same, by a link\n~/no-such\n" % os.path.join(home, "listed-link"))
    # A product in the home folder, and a feature's worktree of it in the
    # registry and in the home folder.
    product = os.path.join(home, "product")
    project(product)
    os.makedirs(os.path.join(product, ".sclaude"))
    git("init", cwd=product)
    git("add", "-A", cwd=product)
    git("commit", "-m", "init", cwd=product)
    feature = os.path.join(home, "product-7-feature")
    git("worktree", "add", "-b", "feat/7", feature, cwd=product)
    os.makedirs(os.path.join(tmp, "registry"))
    os.symlink(feature, os.path.join(tmp, "registry", "7-feature"))
    # A product outside the home folder, known through the registry alone.
    away = os.path.join(tmp, "away", "other")
    project(away)
    git("init", cwd=away)
    os.symlink(away, os.path.join(tmp, "registry", "main"))
    # A home repository without .sclaude/ is not a product.
    plain = os.path.join(home, "plain")
    project(plain)
    git("init", cwd=plain)
    # The folder it is run from.
    here = os.path.join(tmp, "here")
    project(here)

    rc, out = run(env, "report_projects", cwd=here)
    text = ANSI.sub("", out)
    check("report_projects ends well", rc, 0)
    check("the projects: the list, the products, the current one, each once",
          up_to_date(out), ["~/listed", "~/product", away, here])
    check("a feature's worktree is not reported", "product-7-feature" in text, False)
    check("a repository without .sclaude/ is not a product", "~/plain" in text, False)

    # Run from inside the feature's worktree: its product, once.
    rc, out = run(env, "report_projects", cwd=feature)
    check("from a feature's worktree, its product stands for it",
          up_to_date(out), ["~/listed", "~/product", away])

    # Nothing anywhere: said, not failed.
    empty = os.path.join(tmp, "empty")
    os.makedirs(empty)
    empty_home, empty_env = world(empty)
    rc, out = run(empty_env, "report_projects", cwd=empty_home)
    check("no projects ends well", rc, 0)
    check_true("no projects is said", "no projects found" in out)


# Majors held back on purpose.
if HAVE_YAML:
    with tempfile.TemporaryDirectory() as tmp:
        home, env = world(tmp)
        dependabot = """version: 2
updates:
  - package-ecosystem: npm
    directory: /
    schedule: {interval: weekly}
    ignore:
      - dependency-name: "@types/*"
        update-types: ["version-update:semver-major"]
      - dependency-name: left-pad
      - dependency-name: eslint
        versions: ["10.x"]
      - dependency-name: react
        versions: [">= 19"]
  - package-ecosystem: npm
    directory: /web/
    schedule: {interval: weekly}
    ignore:
      - dependency-name: chalk
  - package-ecosystem: github-actions
    directory: /
    schedule: {interval: weekly}
    ignore:
      - dependency-name: lodash
"""
        mixed = os.path.join(home, "mixed")
        project(mixed, {
            "@types/node": {"current": "20.1.0", "wanted": "20.1.0", "latest": "22.0.0"},
            "left-pad": {"current": "1.0.0", "wanted": "1.0.0", "latest": "1.3.0"},
            "eslint": {"current": "9.39.5", "wanted": "9.39.5", "latest": "10.16.0"},
            "react": {"current": "18.2.0", "wanted": "18.2.0", "latest": "19.0.0"},
            # The major is ignored, but the wanted version still moves: waits.
            "@types/react": {"current": "18.0.0", "wanted": "18.3.0", "latest": "19.0.0"},
            # Ignored only for github-actions: waits.
            "lodash": {"current": "4.17.0", "wanted": "4.17.21", "latest": "4.17.21"},
            # Ignored only in another folder's npm entry: waits.
            "chalk": {"current": "4.0.0", "wanted": "4.0.0", "latest": "5.0.0"},
        }, dependabot)
        allheld = os.path.join(home, "allheld")
        project(allheld, {"eslint": {"current": "9.0.0", "wanted": "9.0.0", "latest": "10.1.0"}}, dependabot)
        write(os.path.join(tmp, "config", "sclaude", "projects"), "~/mixed\n~/allheld\n")

        rc, out = run(env, "report_projects", cwd=home)
        text = ANSI.sub("", out)
        for name in ("@types/node", "left-pad", "eslint", "react"):
            line = row(out, name)
            check_true(name + " is held", "held (dependabot ignore)" in line)
            check(name + " is printed plain", ORANGE in line, False)
        for name in ("@types/react", "lodash", "chalk"):
            line = row(out, name)
            check(name + " waits", "held" in line, False)
            check_true(name + " is printed orange", ORANGE in line)
        check_true("only the waiting rows count", "~/mixed: 3 outdated package(s)" in text)
        check_true("a project with every row held reads as up to date",
                   re.search(r"~/allheld\s+all up to date \(1 held by dependabot ignore\)", text) is not None)
        check("held rows are not pending", "~/allheld:" in text, False)
else:
    print("PyYAML is not installed: the dependabot checks are skipped")


# npm failing under --json answers with an error object, not packages.
with tempfile.TemporaryDirectory() as tmp:
    home, env = world(tmp)
    project(os.path.join(home, "broken"),
            {"error": {"code": "ENOLOCK", "summary": "This command requires an existing lockfile.",
                       "detail": "Try creating one first."}})
    # A package that is named "error" is still a package.
    project(os.path.join(home, "named"), {"error": {"current": "1.0.0", "wanted": "1.0.0", "latest": "2.0.0"}})
    write(os.path.join(tmp, "config", "sclaude", "projects"), "~/broken\n~/named\n")
    rc, out = run(env, "report_projects", cwd=home)
    text = ANSI.sub("", out)
    check("a failing npm ends the report well", rc, 0)
    check_true("npm's error is said with its summary",
               "npm outdated failed: This command requires an existing lockfile." in text)
    check("npm's error is not an outdated package", "~/broken:" in text, False)
    check_true("a package named error still waits", "~/named: 1 outdated package(s)" in text)


# Nested packages: each its own block, the workspaces and the generated left out;
# in a git checkout only the tracked ones; one never installed is said plainly.
for in_git in (False, True):
    with tempfile.TemporaryDirectory() as tmp:
        home, env = world(tmp)
        nested = os.path.join(home, "nested")
        how = " (git)" if in_git else " (walked)"
        write(os.path.join(nested, "package.json"), json.dumps({"workspaces": ["packages/*"]}))
        outdated = {"chalk": {"current": "4.0.0", "wanted": "4.0.0", "latest": "5.0.0"},
                    "left-pad": {"current": "1.0.0", "wanted": "1.0.0", "latest": "2.0.0"}}
        for sub in ("extension", "companion", "scratch/app", "packages/core", "node_modules/dep",
                    ".cache/pkg", "docs", "a/b/c/d"):
            project(os.path.join(nested, sub), outdated)
            if sub != "docs":
                write(os.path.join(nested, sub, "package-lock.json"), "{}\n")
            if sub != "companion":
                write(os.path.join(nested, sub, "node_modules", ".keep"), "")
        write(os.path.join(nested, ".github", "dependabot.yml"), """version: 2
updates:
  - package-ecosystem: npm
    directory: /extension
    schedule: {interval: weekly}
    ignore:
      - dependency-name: left-pad
""")
        if in_git:
            write(os.path.join(nested, ".gitignore"), "scratch/\n")
            git("init", cwd=nested)
            git("add", "-A", "-f", ".", ":!scratch", cwd=nested)
            git("commit", "-m", "init", cwd=nested)
        write(os.path.join(tmp, "config", "sclaude", "projects"), "~/nested\n")
        rc, out = run(env, "report_projects", cwd=home)
        text = ANSI.sub("", out)
        check("nested packages end the report well" + how, rc, 0)
        check_true("the root is reported" + how, re.search(r"~/nested\s+all up to date", text) is not None)
        check_true("a nested package is a block of its own" + how, "~/nested/extension" in text)
        hidden = ["packages/core", "node_modules", ".cache", "docs", "a/b/c/d"] + (["scratch"] if in_git else [])
        for sub in hidden:
            check(sub + " is not reported" + how, "~/nested/" + sub in text, False)
        check_true("a package never installed is said plainly" + how,
                   re.search(r"~/nested/companion\s+not installed — npm install there to compare", text)
                   is not None)
        check("a package never installed is not counted" + how, "~/nested/companion:" in text, False)
        if HAVE_YAML:
            check_true("the dependabot entry for its folder holds" + how,
                       "~/nested/extension: 1 outdated package(s)" in text)


# free_disk: the tools that are not there are skipped, sudo is not asked.
with tempfile.TemporaryDirectory() as tmp:
    home, env = world(tmp)
    rc, out = run(env, "free_disk", cwd=home)
    text = ANSI.sub("", out)
    check("free_disk ends well", rc, 0)
    check_true("free_disk says the free space", text.count("free on /:") == 2)
    check_true("docker not running is skipped", "docker: not running — skipped" in text)
    check_true("pnpm absent is skipped", "pnpm: not installed — skipped" in text)
    check_true("uv absent is skipped", "uv: not installed — skipped" in text)
    check_true("the npm cache is looked at", "npm cache:" in text)
    if os.path.exists(os.path.join(tmp, "fakebin", "apt-get")):
        check_true("apt waits for a sudo without a password", "apt: sudo asks for a password" in text)
    check("nothing failed", "failed:" in text, False)
    check("nothing freed, no note on the Windows disk", "set-sparse" in text, False)

# free_disk with the tools there: pnpm from nvm, a sudo without a password,
# and a uv that waits for another uv.
with tempfile.TemporaryDirectory() as tmp:
    home, env = world(tmp)
    nvmbin = os.path.join(tmp, "nvmbin")
    write(os.path.join(nvmbin, "pnpm"), "#!/bin/sh\necho pruned\n", 0o755)
    write(os.path.join(tmp, "nvm", "nvm.sh"), 'PATH="%s:$PATH"\n' % nvmbin)
    calls = os.path.join(tmp, "sudo.log")
    write(os.path.join(tmp, "fakebin", "sudo"),
          '#!/bin/sh\n[ "$2" = true ] && exit 0\nprintf "%%s\\n" "$*" >> %s\n' % calls, 0o755)
    if os.path.islink(os.path.join(tmp, "fakebin", "apt-get")):
        os.unlink(os.path.join(tmp, "fakebin", "apt-get"))
    write(os.path.join(tmp, "fakebin", "apt-get"), "#!/bin/sh\nexit 0\n", 0o755)
    write(os.path.join(tmp, "fakebin", "uv"), "#!/bin/sh\nexec sleep 30\n", 0o755)
    found = subprocess.run(["bash", "-c", "type -P sleep"], capture_output=True, text=True).stdout.strip()
    os.symlink(found, os.path.join(tmp, "fakebin", "sleep"))
    env["WSL_UPDATE_UV_TIMEOUT"] = "1"
    rc, out = run(env, "free_disk", cwd=home)
    text = ANSI.sub("", out)
    check("free_disk with a busy uv ends well", rc, 0)
    check_true("pnpm from nvm is pruned", "pnpm store: nothing to free" in text)
    check_true("a uv another uv holds is skipped",
               "skipped: free disk: uv cache — did not finish within 1s — a running uv may hold the cache" in text)
    check("a busy uv is not a failure", "failed:" in text, False)
    with open(calls) as fh:
        said = fh.read()
    check_true("apt gets DEBIAN_FRONTEND through sudo",
               "-n env DEBIAN_FRONTEND=noninteractive apt-get autoremove -y" in said)

# The dev registry's default, written twice.
def registry_default(path, name):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        m = re.search(r'^%s="\$\{SCLAUDE_DEV_REGISTRY:-(.+)\}"$' % name, fh.read(), re.M)
    return m and m.group(1)


ours = registry_default("bin/wsl-update", "SCLAUDE_DEV_REGISTRY")
check_true("wsl-update names a default for the dev registry", ours)
check("wsl-update's dev registry is sclaude's", ours,
      registry_default("sclaude/lib/tree/worktree.sh", "DEV_REGISTRY"))

finish()
