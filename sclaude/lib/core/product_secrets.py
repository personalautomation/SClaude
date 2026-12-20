#!/usr/bin/env python3
# A product's own keys for its hosting and its databases: `secrets` in its
# .sclaude/config.json, read from the main checkout.
#
#   product_secrets.py orchestrator <repo>
#   product_secrets.py mask <repo>     stdin to stdout, the file's values as ***
#   product_secrets.py file <repo>     the secrets file's path, or nothing
#   product_secrets.py digest          stdin's hash, as prompt-secrets.py knows sclaude's own prompt
#   product_secrets.py with-key-stop <hook> <claude args…>   the args with the key stop, NUL-separated
#
# Prints what the orchestrator's hosting and database commands get
# (secrets_export in project.sh): NAME=VALUE, each NUL-terminated, so that a
# value may hold anything but a NUL. Nothing, exit 0, when the product names
# no secrets; exit 1 with a line on stderr when its file cannot be read.
#
# `secrets` takes two forms:
#
#   "secrets": ".secrets/env"
#       Every variable of the file goes to the orchestrator's commands as it
#       is. VERCEL_TOKEN and SUPABASE_ACCESS_TOKEN in it are keys with every
#       right (KEY_VARS), which the key broker (key_broker.py) uses too.
#
#   "secrets": {"file": ".secrets/env", "keys": {
#       "vercel-read":  {"service": "vercel", "rights": "read", "var": "VERCEL_RO"},
#       "supabase-dev": {"service": "supabase", "rights": "write", "scope": "dev",
#                        "var": "SUPABASE_DEV"}}}
#       Several keys for one service, each with its rights. `var` is its
#       variable in the file, `as` the one its CLI reads (KEY_VARS when
#       absent). `scope` names the environment a key reaches: a key whose
#       scope is a protected environment, or "prod", is the orchestrator's
#       alone. `"broker": false` takes a key out of the key broker's rules
#       (key_broker.py): a session's call through the broker runs with it as
#       asked, and a session that runs the CLI past the broker is not noted.
#       The orchestrator gets, for each CLI variable, the strongest key
#       (the first listed among equals), and every variable of the file that
#       is no key's.
#
# The file is read as a dotenv file, never run: `KEY=value` lines, an
# optional `export ` before the name, single or double quotes around the
# value, `#` lines and blank lines skipped. A line that is none of these is
# skipped too, and its number is said on stderr, never its value.

import hashlib
import json
import os
import re
import shlex
import sys

import envs  # the product's .sclaude/config.json, read as envs.config does

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
# The variable each service's CLI reads its key from.
KEY_VARS = {"vercel": "VERCEL_TOKEN", "supabase": "SUPABASE_ACCESS_TOKEN"}
RIGHTS = ("read", "write")


class Unreadable(Exception):
    pass


def value_of(raw):
    """A dotenv value: inside its quotes when it opens with one, whatever
    follows the closing quote (a comment) left out; in double quotes only
    `\\\\`, `\\"` and `\\n` are escapes, any other backslash stays."""
    if raw[:1] in ("'", '"'):
        quote, out, i = raw[0], [], 1
        while i < len(raw):
            c = raw[i]
            if quote == '"' and c == "\\" and i + 1 < len(raw) and raw[i + 1] in '\\"n':
                out.append("\n" if raw[i + 1] == "n" else raw[i + 1])
                i += 2
                continue
            if c == quote:
                return "".join(out)
            out.append(c)
            i += 1
        # No closing quote: the value as written.
        return raw
    # An unquoted value ends at a comment that follows whitespace.
    return re.sub(r"\s+#.*$", "", raw)


def parse(text):
    out = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        found = LINE.match(line)
        if not found:
            print("product_secrets.py: line %d is not NAME=value, skipped" % n, file=sys.stderr)
            continue
        value = value_of(found.group(2))
        if "\0" not in value:
            out[found.group(1)] = value
    return out


def protected_scopes(config):
    environments = config.get("environments") or {}
    names = {"prod", "production"}
    if isinstance(environments, dict):
        names |= {n for n, e in environments.items() if isinstance(e, dict) and e.get("protected")}
    return names


def file_of(spec):
    """The secrets file `secrets` names, as written: either form, or None."""
    return spec if isinstance(spec, str) else (spec.get("file") if isinstance(spec, dict) else None)


def load(repo):
    """(file, variables, keys) of the product's secrets; (None, {}, []) when it
    names none. Each key is a dict: name, service, rights, scope, var, as,
    value, sessions (whether a session may use it). Raises Unreadable."""
    config = envs.config(repo)
    spec = config.get("secrets")
    if not spec:
        return None, {}, []
    rel = file_of(spec)
    if not rel:
        raise Unreadable("the key secrets in .sclaude/config.json names no file")
    path = rel if os.path.isabs(rel) else os.path.join(repo, rel)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            variables = parse(fh.read())
    except OSError as e:
        raise Unreadable("%s (the key secrets in .sclaude/config.json): %s" % (rel, e.strerror))
    closed = protected_scopes(config)
    keys = []
    if isinstance(spec, str):
        for service, var in KEY_VARS.items():
            if var in variables:
                keys.append({"name": var, "service": service, "rights": "write", "scope": None,
                             "var": var, "as": var, "value": variables[var], "sessions": True,
                             "broker": True})
        return rel, variables, keys
    named = spec.get("keys")
    for name, k in (named if isinstance(named, dict) else {}).items():
        if not isinstance(k, dict) or k.get("service") not in KEY_VARS:
            print("product_secrets.py: key %s names no known service, skipped" % name, file=sys.stderr)
            continue
        var = k.get("var") or ""
        if var not in variables:
            print("product_secrets.py: key %s: %s is not in %s, skipped" % (name, var or "(no var)", rel),
                  file=sys.stderr)
            continue
        rights = k.get("rights") if k.get("rights") in RIGHTS else "write"
        scope = k.get("scope") or None
        keys.append({"name": name, "service": k["service"], "rights": rights, "scope": scope,
                     "var": var, "as": k.get("as") or KEY_VARS[k["service"]],
                     "value": variables[var], "sessions": scope not in closed,
                     "broker": k.get("broker", True) is not False})
    return rel, variables, keys


def strength(key):
    return RIGHTS.index(key["rights"])


def orchestrator_env(repo):
    # The string form's keys are its own variables under their own names, so
    # this gives every variable of the file as it is.
    rel, variables, keys = load(repo)
    if rel is None:
        return {}
    used = {k["var"] for k in keys}
    out = {n: v for n, v in variables.items() if n not in used}
    best = {}
    for k in keys:
        if k["as"] not in best or strength(k) > strength(best[k["as"]]):
            best[k["as"]] = k
    out.update({name: k["value"] for name, k in best.items()})
    return out


# Every value of the file is masked but these, whose names say they are
# settings rather than secrets: masked, "production" or a region would turn
# the log's every other line into ***.
PLAIN_NAME = re.compile(r"^(NODE_ENV|APP_ENV|(\w+_)?REGION|LOG_LEVEL)$", re.I)


def masked(repo, text):
    """`text` with the file's values replaced by ***: a deploy's output, shown
    to a session, carries none of them. Raises Unreadable."""
    _rel, variables, keys = load(repo)
    values = {k["value"] for k in keys} | {v for n, v in variables.items() if not PLAIN_NAME.search(n)}
    for v in sorted((v for v in values if len(v) >= 6), key=len, reverse=True):
        text = text.replace(v, "***")
    return text


def key_values(repo):
    """{value: variable} of the product's keys (`load`), 8 characters and
    more, for prompt-secrets.py. Raises Unreadable."""
    _rel, _variables, keys = load(repo)
    return {k["value"]: k["var"] for k in keys if len(k["value"]) >= 8}


def digest(text):
    """The hash sclaude's opening prompt is known by, the same in
    claude_launch (pane.sh) and in prompt-secrets.py: line ends and the space
    around it as claude may change them, a character cut in half replaced."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return hashlib.sha256(text.replace("\r\n", "\n").strip().encode("utf-8", "replace")).hexdigest()


def with_key_stop(hook, args):
    """claude's arguments with the key stop (`hook`, prompt-secrets.py) among
    its UserPromptSubmit hooks: put into the session's --settings, or given in
    a --settings of its own ahead of the rest, so the opening prompt stays the
    last argument. None when the session's own --settings cannot take it: a
    second --settings could cost the session its own."""
    entry = {"hooks": [{"type": "command", "command": "python3 " + shlex.quote(hook), "timeout": 10}]}
    args = list(args)
    if any(a.startswith("--settings=") for a in args):
        return None
    if "--settings" not in args[:-1]:
        return ["--settings", json.dumps({"hooks": {"UserPromptSubmit": [entry]}})] + args
    i = args.index("--settings")
    try:
        if os.path.isfile(args[i + 1]):
            with open(args[i + 1], encoding="utf-8") as fh:
                settings = json.load(fh)
        else:
            settings = json.loads(args[i + 1])
        stops = settings.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
        # A launch replayed (a workshop reopened) has it already.
        if not any(str(h.get("command", "")).rstrip("'").endswith("/prompt-secrets.py")
                   for s in stops for h in s.get("hooks", [])):
            stops.append(entry)
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    args[i + 1] = json.dumps(settings, ensure_ascii=False)
    return args


def main():
    if sys.argv[1:] == ["digest"]:
        print(digest(sys.stdin.buffer.read()))
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "with-key-stop":
        # Nothing printed: claude_launch warns and launches as it was.
        sys.stdout.write("".join(a + "\0" for a in with_key_stop(sys.argv[2], sys.argv[3:]) or []))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "file":
        rel = file_of(envs.config(sys.argv[2]).get("secrets"))
        if rel:
            print(rel if os.path.isabs(rel) else os.path.join(sys.argv[2], rel))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "mask":
        try:
            sys.stdout.write(masked(sys.argv[2], sys.stdin.read()))
        except Unreadable as e:
            print("product_secrets.py: unreadable: %s" % e, file=sys.stderr)
            sys.exit(1)
        return
    if len(sys.argv) != 3 or sys.argv[1] != "orchestrator":
        sys.exit("usage: product_secrets.py orchestrator|mask|file <repo> | digest | with-key-stop <hook> <args…>")
    try:
        env = orchestrator_env(sys.argv[2])
    except Unreadable as e:
        print("product_secrets.py: unreadable: %s" % e, file=sys.stderr)
        sys.exit(1)
    out = sys.stdout.buffer
    for name, value in env.items():
        out.write(("%s=%s" % (name, value)).encode() + b"\0")


if __name__ == "__main__":
    main()
