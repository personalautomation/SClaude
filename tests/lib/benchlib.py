# What the benches share: sclaude's shell functions found by name.
#
# Many benches run a few of sclaude's shell functions on their own, cut out of
# the module that holds them. Each used to cut them out of a list of files it
# named, so a function moved from one module to another failed every bench
# that named the old one. Here a function is found by its name in the whole
# library (bin/sclaude and sclaude/lib/*/*.sh) — the names are unique there,
# and tests/paths.py fails the day two modules share one.
#
# Not a bench: tests/run runs tests/*.py, and this folder is not among them.
# A bench still names the modules it sources (`source "$LIB/core/state.sh"`),
# which is what `tests/run --changed` matches a change against.
#
#   sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
#   import benchlib
#   script = benchlib.functions(["session_watch_start", "session_watch_stop"])
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "sclaude", "lib")

# Whether the site is here: a copy installed by sclaude.dev/install leaves it
# out (the sparse-checkout of docs/install), and its workshops with it. A bench
# that reads the site checks it only where this is true, or a contributor's
# change goes red on a file their copy never had.
SITE_HERE = os.path.exists(os.path.join(ROOT, "site", "build.py"))

# A function starts at `name() {` at the start of a line and ends at the first
# `}` at the start of a line outside a heredoc — a `}` in a heredoc's text is
# the text's — or is a whole function on its own line.
_START = re.compile(r"^([a-z_][a-z_0-9]*)\(\)\s*\{(.*)$")
# `<<word`, `<<-word`, `<<'word'`, never a here-string's `<<<`.
_HEREDOC = re.compile(r"(?<!<)<<-?(?!<)\s*(['\"]?)([A-Za-z_][A-Za-z_0-9]*)\1")
_index = None


def sources():
    """Every file the library's shell functions live in."""
    return [os.path.join(ROOT, "bin", "sclaude")] + sorted(glob.glob(os.path.join(LIB, "*", "*.sh")))


def definitions(text):
    """(name, text) for every function in a shell file's text."""
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = _START.match(lines[i])
        if not m:
            i += 1
            continue
        if m.group(2).strip().endswith("}"):
            yield m.group(1), lines[i] + "\n"
            i += 1
            continue
        body, waiting, j = [lines[i]], [], i + 1
        while j < len(lines):
            line = lines[j]
            body.append(line)
            if waiting:
                if line.strip() == waiting[0]:
                    waiting.pop(0)
            elif line == "}":
                break
            elif not line.lstrip().startswith("#"):
                # A comment that quotes `<<PY` opens no heredoc.
                waiting = [h[1] for h in _HEREDOC.findall(line)]
            j += 1
        yield m.group(1), "\n".join(body) + "\n"
        i = j + 1


def index():
    """{name: [(file, text)]} for every shell function in the library."""
    global _index
    if _index is None:
        found = {}
        for path in sources():
            with open(path, encoding="utf-8") as fh:
                for name, text in definitions(fh.read()):
                    found.setdefault(name, []).append((path, text))
        _index = found
    return _index


def duplicates():
    """Names defined in more than one place: a lookup by name would be a guess."""
    return sorted(n for n, defs in index().items() if len(defs) > 1)


def function(name):
    """The function's text, or None when the library has no such function."""
    defs = index().get(name)
    return defs[0][1] if defs else None


def where(name):
    defs = index().get(name)
    return defs[0][0] if defs else None


def functions(names, missing=None, script=None):
    """The named functions, one after another, ready to paste into a script.

    `script`: a file outside the library to cut them from instead — a script
    of its own such as bin/sclaude-watch, whose names nothing keeps unique.
    A name not found is passed to `missing(name)` — the bench's way of
    failing a check — and left out; without one, it raises."""
    found = None
    if script is not None:
        with open(script, encoding="utf-8") as fh:
            found = dict(definitions(fh.read()))
    out = []
    for name in names:
        text = function(name) if found is None else found.get(name)
        if text is None:
            if missing is None:
                raise KeyError("no shell function %s() in %s" % (name, script or "sclaude"))
            missing(name)
            continue
        out.append(text)
    return "\n".join(out)


def on_terminal(command, input=None, env=None, timeout=60):
    """Runs a shell command on a pseudo-terminal of its own and returns what
    it printed, as `script` would show it.

    `input` is typed once the command has printed something — its prompt —
    rather than all at once at the start: BSD's script, macOS's, hands the
    terminal its whole stdin and an end of file before the program reads, and
    a `read -s` that flushes the terminal's input then reads nothing."""
    import pty
    import select
    import time
    pid, fd = pty.fork()
    if pid == 0:
        try:
            if env is not None:
                os.execvpe("sh", ["sh", "-c", command], env)
            os.execvp("sh", ["sh", "-c", command])
        finally:
            os._exit(127)
    out = b""
    typed = input is None
    end = time.time() + timeout
    try:
        while time.time() < end:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            if not typed:
                typed = True
                try:
                    os.write(fd, input.encode())
                except OSError:
                    pass         # it ended without reading: nothing to type into
    finally:
        os.close(fd)
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass
    return out.decode(errors="replace")


def under_terminal(command):
    """argv that runs a shell command under `script`, on a terminal of its
    own: util-linux's script on Linux takes the command in -c, macOS's (BSD's)
    after the file. -e passes the command's exit status on either way."""
    import sys
    if sys.platform == "darwin":
        return ["script", "-q", "-e", "/dev/null", "sh", "-c", command]
    return ["script", "-qec", command, "/dev/null"]


# A key of the product's config the shell reads: `project_get key`, with or
# without a config file before it, `project_value` and `project_tree_first`.
_CONFIG_READ = re.compile(r"""project_(?:get|value|tree_first)\s+(?:"[^"]*config\.json"\s+)?["']?([A-Za-z_][\w.:-]*)["']?""")


def config_reads():
    """Every config key (dotted) a shell file of sclaude, its skills or bin/
    reads, comments left out; tests/user-docs.py and tests/config-schema.py
    check them against the guide and the schema."""
    seen = set()
    for top in ("sclaude", "bin", "skills"):
        for base, _dirs, files in os.walk(os.path.join(ROOT, top)):
            for name in files:
                try:
                    with open(os.path.join(base, name), encoding="utf-8") as fh:
                        text = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                if not (name.endswith(".sh") or text.startswith("#!/usr/bin/env bash")):
                    continue
                for line in text.splitlines():
                    code = "" if line.lstrip().startswith("#") else line.split("#", 1)[0]
                    # "deps.$key" counts as `deps`, its name built from a variable.
                    seen.update(k.rstrip(".") for k in _CONFIG_READ.findall(code)
                                if not k.startswith(("$", "-")) and k not in ("path", "key"))
    return seen
