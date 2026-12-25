#!/usr/bin/python3 -I
# The vault: the one program that holds a product's hosting and database keys
# and runs, with them, the operations of one closed table (operations.json;
# vault/PLAN.md, "The protocol"). It is owned by root and runs as its own OS
# user, sclaude-vault, reached by `sudo -u sclaude-vault` on the machine or by
# ssh with a forced command; root's ownership of its files is what keeps it
# unmodified, so it refuses to run from files anybody else could change.
#
#   vault [--caller <name>] [--protocol <n>] <product> <operation> [arguments]
#   vault version
#   vault --actions <operation> [arguments] [--tree <dir>] [--protected-head <sha>]
#         [--result-file <file>]
#
# Under ssh the forced command supplies --caller and the request is read from
# SSH_ORIGINAL_COMMAND, split with shlex and never given to a shell. Under
# sudo the caller is the user sudo names.
#
# The operation's own output is streamed back with every key of the product
# replaced by ***, and the last line of stdout is the result line:
#
#   sclaude-result: {"protocol": 1, "operation": "...", "ok": true, "exit": 0, ...}
#
# Exit codes: 0 done; 3 refused; 4 the operation or the protocol is not known
# here; anything else is the tool's own.
#
# --actions runs the same table on a GitHub Actions runner, for the ship
# workflow on the product's protected branch: keys and targets come from the
# job's environment, the tree is the workflow's checkout, the tools are on
# PATH, and there is no self-check, policy, store or audit — the branch's
# protection is what keeps that code unmodified.
#
# Python's standard library only: nothing of sclaude's is imported, since
# sclaude's files belong to the user the vault protects the keys from.

import fcntl
import grp
import hashlib
import io
import json
import os
import pwd
import re
import secrets
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import threading
import time

VERSION = "0.1.1"
PROTOCOL = 1
PREVIEW_NOTE = "the vault is a preview: run it beside a way back until a product has shipped on it for a while"
DONE, REFUSED, UNKNOWN = 0, 3, 4
RESULT = "sclaude-result: "

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE_FILE = os.path.join(HERE, "operations.json")

# Limits on a tree that arrives as data: a feature's tree is far below them,
# and a stream past them is refused rather than unpacked.
MAX_TREE_BYTES = 1 << 30
MAX_TREE_MEMBERS = 200000
MAX_MASK = 6  # a value shorter than this is not masked: it would mask half the log
SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
CALLER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
SHOWN = re.compile(r"^[!-~]{1,300}$")  # a repository's address: printable ASCII, no space
# A deployment is named by its id or its host, with no path, query or
# fragment: the check and the action are both handed the one name it leaves.
DEPLOYMENT = re.compile(r"^(?:https://)?([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)$|^(dpl_[A-Za-z0-9]+)$")
URL = re.compile(rb"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~/?=&%-]*)?")
RIGHTS = ("read", "write")
APPROVE = ("none", "password", "phone")
INTEGRITY = ("off", "warn", "refuse")
# The directories of sclaude's checkout where a file that was never published
# is a difference: the code that runs. The rest (docs, tests) is information.
CODE_DIRS = ("bin", "sclaude", "keepawake", "skills")
# Groups whose members are root by the tool's own documentation
# (machine_hazards in vault_admin.py, and the status of a sudo caller).
ROOT_GROUPS = ("docker", "lxd", "incus", "incus-admin", "libvirt", "disk")


class Refusal(Exception):
    """An operation the vault will not run, said in a sentence."""
    code = REFUSED


class Unknown(Refusal):
    """An operation or a protocol this side does not know."""
    code = UNKNOWN


def load_table(path=TABLE_FILE):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class Paths:
    """The vault's three places, under `root` so that the benches run it in a
    temporary tree; the installed entry point passes "/"."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.etc = os.path.join(self.root, "etc", "sclaude-vault")
        self.var = os.path.join(self.root, "var", "lib", "sclaude-vault")
        self.opt = os.path.join(self.root, "opt", "sclaude-vault")
        self.current = os.path.join(self.opt, "current")
        # What vault-admin's install_tools puts in place, one executable a tool, beside
        # the inputs it is installed from under tools/ (tools.lock).
        self.tools = os.path.join(self.current, "tools", "bin")
        self.products = os.path.join(self.etc, "products")
        self.callers = os.path.join(self.etc, "callers")
        self.integrity = os.path.join(self.etc, "integrity.json")
        self.machine = os.path.join(self.etc, "machine.json")
        self.install = os.path.join(self.etc, "install.json")
        self.allowed_signers = os.path.join(self.etc, "allowed_signers")
        # A product's read-only deploy key and the host key pinned with it
        # (vault-admin deploy-key): root's, readable by the vault's group.
        self.deploy_keys = os.path.join(self.etc, "deploy-keys")
        self.store = os.path.join(self.var, "keys")
        # Where the boot unit opens a store sealed to the TPM (vault-admin
        # seal): a tmpfs the vault user alone reads, never the disk.
        # What it is sealed to, as JSON (mark_sealed in vault_admin.py).
        self.sealed_mark = os.path.join(self.var, "sealed")
        self.opened = os.path.join(self.root, "run", "sclaude-vault", "keys")
        self.clones = os.path.join(self.var, "clones")
        self.work = os.path.join(self.var, "work")
        self.audit = os.path.join(self.var, "audit.jsonl")


# --- the store: a dotenv file per product, read as product_secrets.py reads one

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def value_of(raw):
    """A dotenv value, as product_secrets.value_of reads it."""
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
        return raw
    return re.sub(r"\s+#.*$", "", raw)


def parse_env(text):
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        found = LINE.match(line)
        if found:
            value = value_of(found.group(2))
            if "\0" not in value:
                out[found.group(1)] = value
    return out


def env_line(name, value):
    """A dotenv line parse_env reads back as the same value."""
    return '%s="%s"\n' % (name, value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n"))


# --- masking ------------------------------------------------------------------

class Masker:
    """Replaces every value with *** in a stream that arrives in chunks. Text
    is let out up to the last line end only, and never cut inside a value, so
    a value split across two chunks is still masked."""

    LIMIT = 1 << 16  # a line longer than this is let out in parts

    def __init__(self, values, write):
        self.values = sorted({v.encode() for v in values if len(v) >= MAX_MASK}, key=len, reverse=True)
        self.longest = len(self.values[0]) if self.values else 0
        self.write = write
        self.buf = b""

    def mask(self, data):
        for v in self.values:
            data = data.replace(v, b"***")
        return data

    def cut_at(self, cut):
        """`cut` moved back to before any value that spans it, whole or only
        begun: the buffer's end may be the first part of a value still on
        its way (a value with a line end in it, or a long line cut)."""
        for v in self.values:
            start = self.buf.find(v, max(0, cut - len(v) + 1))
            while start != -1 and start < cut:
                if start + len(v) > cut:
                    cut = start
                    break
                start = self.buf.find(v, start + 1)
            for s in range(max(0, len(self.buf) - len(v) + 1), min(cut, len(self.buf))):
                if v.startswith(self.buf[s:]):
                    cut = s
                    break
        return cut

    def feed(self, data):
        self.buf += data
        end = max(self.buf.rfind(b"\n"), self.buf.rfind(b"\r")) + 1
        if end == 0 and len(self.buf) > self.LIMIT:
            end = len(self.buf) - max(self.longest - 1, 0)
        end = self.cut_at(end) if end else 0
        if end:
            self.write(self.mask(self.buf[:end]))
            self.buf = self.buf[end:]

    def close(self):
        if self.buf:
            self.write(self.mask(self.buf))
            self.buf = b""


# --- running a child ----------------------------------------------------------

def run_child(argv, env, cwd, on_out, on_err, stdin=None):
    """The default runner: argv run without a shell, in a process group of its
    own that is killed when the call ends, however it ends — a tool's helper
    left running would hold a key past the operation."""
    proc = subprocess.Popen(argv, env=env, cwd=cwd, close_fds=True, start_new_session=True,
                            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def pump(pipe, sink):
        for chunk in iter(lambda: os.read(pipe.fileno(), 65536), b""):
            sink(chunk)

    threads = [threading.Thread(target=pump, args=(proc.stdout, on_out), daemon=True),
               threading.Thread(target=pump, args=(proc.stderr, on_err), daemon=True)]
    for t in threads:
        t.start()
    try:
        if stdin is not None:
            try:
                proc.stdin.write(stdin)
            except BrokenPipeError:
                pass
            proc.stdin.close()
        code = proc.wait()
        for t in threads:
            t.join()
        return code
    finally:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                break
            if sig == signal.SIGTERM:
                time.sleep(0.2)


def stop_on_signal():
    """A hangup (the ssh connection gone) or a termination unwinds main, so the
    child's group is killed and the work directory removed."""
    def handler(signum, frame):
        raise SystemExit(128 + signum)
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, handler)


# --- the self-check -----------------------------------------------------------

def unsafe(paths, root, owner=0):
    """What makes these paths unsafe to run from: every directory from `root`
    down to each, and every file below it, must be owned by root (or `owner`,
    which the benches set to themselves) and writable by nobody else. A
    symbolic link is followed and its target checked the same way."""
    root = os.path.realpath(root)
    problems = []
    seen = set()

    def bad(p, st):
        if st.st_uid not in (0, owner):
            problems.append("%s is owned by uid %d" % (p, st.st_uid))
        elif st.st_mode & 0o022:
            problems.append("%s is writable by its group or by others" % p)

    def chain(path):
        real = os.path.realpath(path)
        if real in seen:
            return real
        seen.add(real)
        if os.path.commonpath([root, real]) != root:
            problems.append("%s lies outside %s" % (real, root))
            return None
        here = root
        for part in [""] + os.path.relpath(real, root).split(os.sep):
            here = os.path.join(here, part) if part not in ("", ".") else here
            try:
                bad(here, os.stat(here))
            except OSError as e:
                problems.append("%s: %s" % (here, e.strerror))
                return None
        return real

    for p in paths:
        real = chain(p)
        if real and os.path.isdir(real):
            for top, dirs, files in os.walk(real):
                for n in dirs + files:
                    full = os.path.join(top, n)
                    st = os.lstat(full)
                    if stat.S_ISLNK(st.st_mode):
                        chain(full)
                    else:
                        bad(full, st)
    return problems


# --- policy -------------------------------------------------------------------

def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise Refusal("%s cannot be read: %s" % (path, getattr(e, "strerror", None) or e))


def unprintable(text):
    """A character a terminal does not print as itself: a control character
    (an escape sequence that redraws what was shown), a bidi override, a line
    separator."""
    return any(not c.isprintable() for c in text)


def strings_of(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from strings_of(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings_of(v)


def validate_policy(policy, table, product=None):
    """The product's policy, checked field by field; a Refusal names the first
    field that is wrong. The same check runs when vault-admin writes it, and
    root installs the file only as it showed it: so no string in it may hold
    what a terminal would not print as itself."""
    if not isinstance(policy, dict):
        raise Refusal("the policy is not a JSON object")
    if any(unprintable(x) for x in strings_of(policy)):
        raise Refusal("the policy holds a control character or another that does not print as itself")
    pid = policy.get("id")
    if not isinstance(pid, str) or not NAME.match(pid) or (product and pid != product):
        raise Refusal("the policy's id is missing or is not the product's")
    # Printable is not enough for what the question shows: blank-looking
    # characters, or a string long enough, scroll the real lines away.
    rest = {k: v for k, v in policy.items() if k not in ("repository", "protected")}
    if any(len(x) > 200 for x in strings_of(rest)):
        raise Refusal("the policy holds a string longer than 200 characters")
    repo = policy.get("repository")
    if not isinstance(repo, str) or not SHOWN.match(repo) or repo.startswith("-"):
        raise Refusal("the policy names no repository (ASCII without spaces, at most 300 characters)")
    if carries_credentials(repo):
        raise Refusal("the policy's repository carries a password or a token: name it without one, "
                      "and give a private repository a deploy key (vault-admin deploy-key)")
    if not isinstance(policy.get("protected"), str) or not BRANCH.match(policy["protected"]):
        raise Refusal("the policy names no protected branch")
    targets = policy.get("targets")
    if not isinstance(targets, dict) or not targets:
        raise Refusal("the policy names no targets")
    fields = {"vercel_org_id", "vercel_project_id", "supabase_project_ref", "protected"}
    for name, t in targets.items():
        if not NAME.match(name) or not isinstance(t, dict) or set(t) - fields:
            raise Refusal("the target %s is not one the vault reads" % name)
        if any(not isinstance(t[f], str) or not re.match(r"^[A-Za-z0-9_-]+$", t[f])
               for f in t if f != "protected"):
            raise Refusal("a value of the target %s is not an id" % name)
    if len([t for t in targets.values() if t.get("protected")]) > 1:
        raise Refusal("the policy marks more than one target protected")
    keys = policy.get("keys")
    if not isinstance(keys, dict):
        raise Refusal("the policy has no keys")
    for name, k in keys.items():
        if not NAME.match(name):
            raise Refusal("the key name %r is not a name (lower case, digits, . _ -)" % name)
        if not isinstance(k, dict) or k.get("service") not in table["services"]:
            raise Refusal("the key %s names no service of the vault's" % name)
        if k.get("rights") not in RIGHTS:
            raise Refusal("the key %s has no rights (read or write)" % name)
        if k.get("scope") is not None and k["scope"] not in targets:
            raise Refusal("the key %s is scoped to %s, which is no target" % (name, k["scope"]))
        if not isinstance(k.get("var"), str) or not LINE.match(k["var"] + "="):
            raise Refusal("the key %s names no variable of the store" % name)
        if k.get("as") is not None and (not isinstance(k["as"], str) or not LINE.match(k["as"] + "=")):
            raise Refusal("the key %s names no variable as its as" % name)
        if k.get("handover") and not handover_allowed(k, targets, table):
            raise Refusal("the key %s may not be handed over: %s" % (name, handover_allowed(k, targets, table, why=True)))
    if policy.get("approve", "none") not in APPROVE:
        raise Refusal("approve is none, password or phone")
    if policy.get("reads") is not None and policy["reads"] not in targets:
        raise Refusal("reads names no target")
    return policy


def userinfo(url):
    """What stands before the host's @ in a repository's address, or None."""
    rest = url.split("://", 1)[1] if "://" in url else url
    head = rest.split("/", 1)[0]
    return head.rpartition("@")[0] if "@" in head else None


def carries_credentials(url):
    """A password (user:password@), or any user in an http address, where it
    can only be a token. An ssh login name (git@) is not a credential."""
    user = userinfo(url)
    return user is not None and (":" in user or url.lower().startswith(("http://", "https://")))


def without_userinfo(url):
    return re.sub(r"^([A-Za-z][A-Za-z0-9+.-]*://)[^/@]*@", r"\1", url)


def handover_allowed(key, targets, table, why=False):
    """A key leaves the vault only for development: scoped to a target that is
    not protected, and not a write key of a service whose tokens reach a whole
    project (a Vercel token deploys production whatever its scope says)."""
    scope = key.get("scope")
    reason = None
    if scope is None:
        reason = "it is not scoped to a target"
    elif (targets.get(scope) or {}).get("protected") or scope == "preview":
        reason = "its scope %s is protected or the preview's" % scope
    elif table["services"][key["service"]].get("project_tokens_only") and key.get("rights") != "read":
        reason = "a %s token reaches the whole project, production included" % key["service"]
    return reason if why else reason is None


def protected_target(policy):
    for name, t in policy["targets"].items():
        if t.get("protected"):
            return name
    raise Refusal("the policy marks no target protected")


def store_dir(paths):
    return paths.opened if os.path.exists(paths.sealed_mark) else paths.store


def shut(paths):
    """The store is sealed and did not open on this boot."""
    return os.path.exists(paths.sealed_mark) and not os.path.isdir(paths.opened)


def reopen(paths):
    """The ways back from a store that is shut."""
    to = read_json(paths.sealed_mark)["vault"]
    return ("The store is sealed to vault %s. If the vault's files changed, install that version again (sclaude vault "
            "update <version>, where sclaude is, prints its download) and reboot. If the TPM was switched off in the "
            "firmware, switch it on again and reboot. If the machine's Secure Boot state changed (a firmware or "
            "boot-loader update, Secure Boot switched), put that state back and reboot; reinstalling "
            "cannot help there. Or start over, which discards every key in it: vault-admin seal --discard, then each "
            "key again with set-key" % to)


def load_keys(paths, policy, table):
    """The product's keys: each policy key with its value from the store. A
    store sealed to the TPM is read where the boot unit opened it."""
    if shut(paths):
        raise Refusal("the store is sealed to this machine and did not open at boot (journalctl -u "
                      "sclaude-vault-unseal). " + reopen(paths))
    where = os.path.join(store_dir(paths), policy["id"] + ".env")
    try:
        with open(where, encoding="utf-8") as fh:
            values = parse_env(fh.read())
    except FileNotFoundError:
        values = {}
    except OSError as e:
        raise Refusal("the store cannot be read: %s" % e.strerror)
    keys = []
    for name, k in policy["keys"].items():
        if k["var"] in values:
            keys.append({"name": name, "service": k["service"], "rights": k["rights"],
                         "scope": k.get("scope"), "var": k["var"],
                         "as": k.get("as") or table["services"][k["service"]]["key_var"],
                         "handover": bool(k.get("handover")), "value": values[k["var"]]})
    return keys, values


def pick(keys, service, scope, need):
    """{CLI variable: key}: for each variable the service's keys are read
    from, the weakest key that has `need` rights and reaches `scope` (a key
    with no scope reaches every target)."""
    chosen = {}
    for k in keys:
        if k["service"] != service or RIGHTS.index(k["rights"]) < RIGHTS.index(need):
            continue
        if k["scope"] not in (None, scope):
            continue
        cur = chosen.get(k["as"])
        if cur is None or RIGHTS.index(k["rights"]) < RIGHTS.index(cur["rights"]):
            chosen[k["as"]] = k
    return chosen


# --- reads: the list and its flags --------------------------------------------

def parse_with(entry, common, args):
    """(words, None) when `args` parse under the read's flags, else (None, why)."""
    flags = dict(common)
    flags.update(entry["flags"])
    words, i = [], 0
    while i < len(args):
        a = args[i]
        if not a.startswith("-") or a == "-":
            words.append(a)
            i += 1
            continue
        if a == "--":
            return None, "-- inside a read's words"
        name, eq, value = a.partition("=")
        spec = flags.get(name)
        if spec is None:
            return None, "%s is not on the vault's list for this command" % name
        if spec is True:
            if eq:
                return None, "%s takes no value" % name
        else:
            if not eq:
                if i + 1 >= len(args):
                    return None, "%s needs a value" % name
                i += 1
                value = args[i]
            if value.startswith("-") or not value:
                return None, "%s needs a value" % name
            if isinstance(spec, list) and value not in spec:
                return None, "%s takes only %s" % (name, ", ".join(spec))
        i += 1
    return words, None


def check_read(table, service, args):
    """The read `args` are, from the service's list, or a Refusal saying why
    not. Each read is tried with its own flags; the longest that fits wins."""
    svc = table["services"][service]
    best, why = None, None
    plain = [a for a in args if not a.startswith("-")]
    for entry in svc["reads"]:
        words, problem = parse_with(entry, svc.get("flags", {}), args)
        n = len(entry["words"])
        if words is None or words[:n] != entry["words"]:
            # The reason worth saying is the one of the read the words name.
            if words is None and plain[:n] == entry["words"]:
                why = why or problem
            continue
        extra = len(words) - n
        if not entry.get("required", 0) <= extra <= entry.get("positional", 0):
            why = "%s takes %s word(s) after it" % (" ".join(entry["words"]), entry.get("positional", 0))
            continue
        if best is None or n > len(best["words"]):
            best = entry
    if best is None:
        raise Refusal(why or "%s %s is not on the vault's list of reads" % (service, " ".join(args[:2])))
    return best


# --- trees that arrive as data ------------------------------------------------

def unpack(stream, dest, limit=MAX_TREE_BYTES, members=MAX_TREE_MEMBERS, expect_sha=None):
    """A tar stream unpacked into `dest`, refused whole on the first member
    that would land outside it: an absolute path, a `..`, a link out, a hard
    link, a device or a fifo, a path through a link the archive made, a
    repeat, or more data than `limit`. Files lose their setuid bits; nothing is overwritten.
    Nothing named .git, at any depth and of any kind: a repository's config
    runs commands (core.fsmonitor, hooks) when a tool runs git in the tree
    with a key in its environment, and git never puts one in an archive.
    A `git archive` names its commit in the stream; given `expect_sha`, a
    stream that names another commit, or none, is refused."""
    os.makedirs(dest, exist_ok=True)
    dest = os.path.realpath(dest)
    # The links made, by their path in lower case (a Mac's disk takes D/x
    # for d/x), each to the path it was made at.
    links, seen, total, count = {}, set(), 0, 0
    try:
        tf = tarfile.open(fileobj=stream, mode="r|*")
    except (tarfile.TarError, OSError) as e:
        raise Refusal("the tree is not a tar stream: %s" % e)

    def of_commit():
        named = tf.pax_headers.get("comment")
        if expect_sha and named != expect_sha:
            raise Refusal("the tree is of commit %s, not %s" % (named, expect_sha) if named else
                          "the tree names no commit: send it as git archive <commit> writes it")
    with tf:
        try:
            for m in tf:
                count += 1
                if count > members:
                    raise Refusal("the tree has more than %d entries" % members)
                of_commit()
                name = m.name
                parts = [p for p in name.split("/") if p not in ("", ".")]
                if name.startswith("/") or ".." in parts or "\\" in name or "\0" in name:
                    raise Refusal("the tree holds a path outside itself: %s" % name)
                if not parts:
                    continue
                # Lower case too: a Mac's disk takes .GIT for .git.
                if any(p.lower() == ".git" for p in parts):
                    raise Refusal("the tree holds a .git, which git never archives: %s" % name)
                rel = "/".join(parts)
                if rel in seen:
                    raise Refusal("the tree holds %s twice" % rel)
                seen.add(rel)
                if any("/".join(parts[:i]).lower() in links for i in range(1, len(parts))):
                    raise Refusal("the tree writes through a link it made: %s" % rel)
                target = os.path.join(dest, *parts)
                if m.isdir():
                    os.makedirs(target, mode=0o755, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), mode=0o755, exist_ok=True)
                if m.issym():
                    land = os.path.normpath(os.path.join(os.path.dirname(target), m.linkname))
                    if m.linkname.startswith("/") or os.path.commonpath([dest, land]) != dest:
                        raise Refusal("the tree holds a link out of itself: %s -> %s" % (rel, m.linkname))
                    os.symlink(m.linkname, target)
                    links[rel.lower()] = rel
                    continue
                if not m.isreg():
                    # git archive writes no hard link either.
                    raise Refusal("the tree holds a hard link, a device, a fifo or a socket: %s" % rel)
                total += m.size
                if total > limit:
                    raise Refusal("the tree is larger than %d bytes" % limit)
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o755 if m.mode & 0o111 else 0o644)
                with os.fdopen(fd, "wb") as out, tf.extractfile(m) as src:
                    shutil.copyfileobj(src, out)
            of_commit()  # an empty stream too
        except (tarfile.TarError, EOFError) as e:
            raise Refusal("the tree is not a whole tar stream: %s" % e)
        except OSError as e:
            raise Refusal("the tree could not be unpacked: %s" % e)
    # Each link was checked as written, but a link made later can move where
    # an earlier one lands (`a -> sub/..`, then `sub -> .`): every link is
    # resolved again now that all of them are there.
    for rel in links.values():
        land = os.path.realpath(os.path.join(dest, rel))
        if os.path.commonpath([dest, land]) != dest:
            raise Refusal("the tree holds a link out of itself: %s" % rel)
    return dest


def tree_digest(path):
    """One sha256 over every file under `path`, by relative path, kind and
    content: what the TPM seal measures the installed vault by, its tools
    included (`measurement` in vault_admin.py). Python's own bytecode is left out: it is
    written beside the code after the measurement, and a store sealed to the
    tree with it would not open at the next boot."""
    h = hashlib.sha256()
    for top, dirs, files in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        files = [n for n in files if not n.endswith(".pyc")]
        for n in sorted(files + [d for d in dirs if os.path.islink(os.path.join(top, d))]):
            full = os.path.join(top, n)
            rel = os.path.relpath(full, path)
            if os.path.islink(full):
                h.update(b"L\0%s\0%s\0" % (rel.encode(), os.readlink(full).encode()))
            else:
                f = hashlib.sha256()
                with open(full, "rb") as fh:
                    for block in iter(lambda: fh.read(1 << 20), b""):
                        f.update(block)
                h.update(b"F\0%s\0%s\0" % (rel.encode(), f.hexdigest().encode()))
    return h.hexdigest()


def read_lock(path):
    """tools.lock: {name: {"version", "sha256", "source"}}. A placeholder
    stays in the entry as written, for the installer to refuse."""
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 3)
            if len(parts) < 3:
                raise ValueError("tools.lock: %r has no version and hash" % line)
            out[parts[0]] = {"version": parts[1], "sha256": parts[2], "source": parts[3] if len(parts) > 3 else ""}
    return out


# --- one call -----------------------------------------------------------------

class Call:
    """What one operation runs with: where its tools and keys come from, the
    maskers on its output, and what it found (its url, its integrity line)."""

    def __init__(self, table, out, err, runner, environ, stdin, actions, paths=None):
        self.table, self.out, self.err = table, out, err
        self.runner = runner or run_child
        self.environ, self.stdin, self.actions, self.paths = environ, stdin, actions, paths
        self.values = []
        self.url = None
        self.notes = {}
        self.workdirs = []
        self.caller = self.way = None
        self.said = ""  # the stderr of the last captured run
        self.heard = b""  # the tail of both streams of the last shown run

    def say(self, text):
        self.err.write(self.mask_now(("sclaude-vault: %s\n" % text).encode()))
        self.err.flush()

    def mask_now(self, data):
        return Masker(self.values, None).mask(data)

    def tool(self, name):
        if self.actions:
            found = shutil.which(name, path=self.environ.get("PATH", ""))
            if not found:
                raise Refusal("%s is not on the runner's PATH" % name)
            return found
        path = os.path.join(self.paths.tools, name)
        if name == "git" and not os.path.exists(path):
            path = "/usr/bin/git"
        if not os.path.isfile(path) or not os.access(path, os.X_OK):
            raise Refusal("the vault has no %s among its tools: run sudo vault-admin tools" % name)
        return path

    def workdir(self):
        base = os.path.join(self.environ.get("RUNNER_TEMP") or "/tmp", "sclaude-vault") if self.actions \
            else self.paths.work
        os.makedirs(base, mode=0o700, exist_ok=True)
        d = os.path.join(base, secrets.token_hex(8))
        os.mkdir(d, 0o700)
        self.workdirs.append(d)
        return d

    def env(self, extra, home=None):
        """A child's environment, built from nothing: the caller's never
        reaches the tools."""
        tools = self.environ.get("PATH", "/usr/bin:/bin") if self.actions else \
            "%s:/usr/bin:/bin" % self.paths.tools
        home = home or self.workdir()
        env = {"PATH": tools, "HOME": home, "TMPDIR": home, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
               "CI": "1", "NO_COLOR": "1", "DO_NOT_TRACK": "1", "VERCEL_TELEMETRY_DISABLED": "1",
               "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        if not self.actions:
            # A hosting CLI runs git in the tree it deploys (status,
            # rev-parse), with a key in its environment. GIT_DIR naming an
            # empty directory of the vault's own is what keeps git from
            # finding a repository there at all — one the tree carries, or
            # the tree itself laid out as a bare one — and so from reading
            # its config, which runs commands (core.fsmonitor). The two
            # GIT_CONFIG_ above leave a repository's own config read, and
            # GIT_CEILING_DIRECTORIES stops only the walk above the tree.
            # The vault's own git drops it (`git`). Not under --actions,
            # whose checkout is the workflow's own.
            env["GIT_DIR"] = os.path.join(home, ".no-repository")
            os.makedirs(env["GIT_DIR"], mode=0o700, exist_ok=True)
        env.update(extra)
        return {k: v for k, v in env.items() if v is not None}

    def start(self, argv, env, cwd, on_out, on_err, stdin):
        """The runner, with a tool that cannot be started said as a refusal,
        so that the call still ends with its result line and audit row."""
        try:
            return self.runner(argv, env, cwd, on_out, on_err, stdin)
        except OSError as e:
            raise Refusal("%s could not be started: %s" % (os.path.basename(argv[0]), e.strerror or e))

    def run(self, argv, extra=None, cwd=None, stdin=None, capture=False):
        """Run a tool; its output masked onto ours, or kept when `capture` —
        answers no caller sees (git's, an inspect's)."""
        env = self.env(extra or {})
        cwd = cwd or env["HOME"]
        if capture:
            got, said = [], []
            code = self.start(argv, env, cwd, got.append, said.append, stdin)
            self.said = Masker(self.values, None).mask(b"".join(said)[-4096:]).decode("utf-8", "replace")
            return code, b"".join(got)
        seen, both = [], []

        def to_out(b):
            seen.append(b)
            both.append(b)
            del seen[:-64], both[:-128]
            self.out.write(b)
            self.out.flush()

        def to_err(b):
            both.append(b)
            del both[:-128]
            self.err.write(b)
            self.err.flush()
        mo, me = Masker(self.values, to_out), Masker(self.values, to_err)
        code = self.start(argv, env, cwd, mo.feed, me.feed, stdin)
        mo.close()
        me.close()
        self.heard = b"".join(both)
        urls = URL.findall(b"".join(seen))
        if urls:
            self.url = urls[-1].decode()
        return code, None

    def git(self, *args, extra=None, raw=False):
        """The vault's own git, in its own clones: no GIT_DIR of `env`."""
        code, out = self.run([self.tool("git")] + list(args), dict(extra or {}, GIT_DIR=None), capture=True)
        if raw:
            return code, out
        return code, out.decode("utf-8", "replace")

    def cleanup(self):
        for d in self.workdirs:
            shutil.rmtree(d, ignore_errors=True)


def ssh_command(key):
    """git's ssh for a product's deploy key: that key alone, the host key
    pinned when the key was made, no config and no question."""
    return " ".join(shlex.quote(w) for w in [
        "/usr/bin/ssh", "-F", "/dev/null", "-i", key, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + key + ".known_hosts", "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no", "-o", "BatchMode=yes"])


def fetch_head(call, clone, repo, branch, key=None):
    """The head of `branch` in the vault's own clone of `repo`, fetched now,
    with the product's deploy key when it has one. Root never runs git in a
    user's repository, and neither does the vault: a repository's config can
    run commands."""
    os.makedirs(os.path.dirname(clone), mode=0o700, exist_ok=True)
    with open(clone + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not os.path.isdir(clone):
            code, out = call.git("init", "--bare", "-q", clone)
            if code:
                raise Refusal("the vault could not make its clone: %s" % out.strip()[:200])
        ref = "refs/heads/%s" % branch
        code, out = call.git("-C", clone, "fetch", "-q", "--no-tags", "--", repo, "+%s:%s" % (ref, ref),
                             extra={"GIT_SSH_COMMAND": ssh_command(key)} if key else None)
        if code:
            said = [x.strip() for x in call.said.splitlines()
                    if x.strip() and not x.startswith("fatal: Could not read")]
            raise Refusal("the vault could not fetch %s of the product's repository%s" % (
                branch, ": " + said[0][:200] if said else ""))
        code, out = call.git("-C", clone, "rev-parse", "--verify", "-q", ref + "^{commit}")
        if code or not SHA.match(out.strip()):
            raise Refusal("the vault's clone has no %s" % branch)
        return out.strip()


def fetched_tree(call, policy, sha):
    """The tree of the protected branch, taken by the vault itself; refused
    when its head is not the commit the caller expects."""
    clone = os.path.join(call.paths.clones, policy["id"] + ".git")
    key = os.path.join(call.paths.deploy_keys, policy["id"])
    head = fetch_head(call, clone, policy["repository"], policy["protected"], key if os.path.isfile(key) else None)
    if head != sha:
        raise Refusal("the head of %s is %s, not the %s the caller expects" % (policy["protected"], head, sha))
    code, data = call.git("-C", clone, "archive", "--format=tar", head, raw=True)
    if code:
        raise Refusal("the vault could not take the tree of %s" % head)
    return unpack(io.BytesIO(data), call.workdir(), expect_sha=head)


def file_bytes(path):
    """What git would hash for this path: a link's target, a file's content;
    None where there is nothing, False where it cannot be read."""
    try:
        if os.path.islink(path):
            return os.readlink(path).encode()
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                return fh.read()
    except OSError:
        return False
    return None


def blob_hash(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def integrity(call, caller, protected):
    """The checkout this caller runs sclaude from, against every version of
    each file ever published on sclaude's main (a checkout behind main
    passes). Evidence, not a barrier (vault/PLAN.md): `warn` says what
    differs; `refuse` also refuses a protected scope. Returns the line said,
    or None."""
    conf = read_json(call.paths.integrity, {}) or {}
    mode = conf.get("mode", "warn")
    checkout = (conf.get("checkouts") or {}).get(caller)
    if mode not in INTEGRITY or mode == "off" or not checkout or not conf.get("repository"):
        return None
    branch = conf.get("branch", "main")
    try:
        clone = os.path.join(call.paths.clones, "_sclaude.git")
        fetch_head(call, clone, conf["repository"], branch)
        code, log = call.git("-C", clone, "log", "--raw", "--no-abbrev", "--no-renames", "-m", "--root",
                             "--format=", "-z", "refs/heads/%s" % branch)
        if code:
            raise Refusal("git log failed")
    except Refusal as e:
        line = "integrity: sclaude's published main could not be read (%s)" % e
        if mode == "refuse" and protected:
            raise Refusal(line)
        return line
    published, paths = set(), set()
    tokens = log.split("\0")
    for i, meta in enumerate(tokens[:-1]):
        fields = meta.strip().split()
        # ":<old mode> <new mode> <old blob> <new blob> <status>", then the path.
        if meta.strip().startswith(":") and len(fields) >= 5 and not set(fields[3]) <= {"0"}:
            published.add((tokens[i + 1], fields[3]))
            paths.add(tokens[i + 1])
    differ = []
    if not os.access(checkout, os.R_OK | os.X_OK):
        differ.append("%s itself (the vault's user cannot read it)" % checkout)
    base = os.path.realpath(checkout)

    def inside(full):
        """`full`'s directory, links resolved, is still the checkout's: a
        linked directory would lead the vault's own reads elsewhere."""
        return os.path.commonpath([base, os.path.realpath(os.path.dirname(full))]) == base
    for path in sorted(paths):
        full = os.path.join(checkout, path)
        if not inside(full):
            differ.append(path + " (through a link out of the checkout)")
            continue
        data = file_bytes(full)
        if data is False:
            differ.append(path + " (unreadable)")
        elif data is not None and (path, blob_hash(data)) not in published:
            differ.append(path)
    for top in CODE_DIRS:
        start = os.path.join(checkout, top)
        if os.path.islink(start):
            differ.append(top + " (a link)")
            continue
        for dirpath, dirs, files in os.walk(start):
            # Python writes these itself; a changed source is what is compared.
            # A linked directory is an entry of its own, never walked into.
            links = [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]
            dirs[:] = [d for d in dirs if d != "__pycache__" and d not in links]
            for n in files + links:
                rel = os.path.relpath(os.path.join(dirpath, n), checkout)
                if rel not in paths:
                    differ.append(rel + " (never published)")
    if not differ:
        return None
    line = "integrity: %d file(s) of %s differ from sclaude's published %s: %s" % (
        len(differ), checkout, branch, ", ".join(differ[:10]) + (" …" if len(differ) > 10 else ""))
    if mode == "refuse" and protected:
        raise Refusal(line)
    return line


# --- the operations -----------------------------------------------------------

def opts(args, *names):
    """{name: value} for `--name value` pairs, and the words left."""
    got, rest, i = {}, [], 0
    while i < len(args):
        a = args[i]
        key, eq, value = a.partition("=")
        if key in names:
            if not eq:
                if i + 1 >= len(args):
                    raise Refusal("%s needs a value" % key)
                i += 1
                value = args[i]
            got[key] = value
        else:
            rest.append(a)
        i += 1
    return got, rest


def want_sha(got):
    sha = got.get("--sha", "")
    if not SHA.match(sha):
        raise Refusal("--sha names no full commit")
    return sha


def target_env(policy, target):
    t = policy["targets"].get(target)
    if t is None:
        raise Refusal("the policy has no target %s" % target)
    return t


def vercel_env(t, target):
    if not t.get("vercel_org_id") or not t.get("vercel_project_id"):
        raise Refusal("the target %s names no Vercel org and project" % target)
    return {"VERCEL_ORG_ID": t["vercel_org_id"], "VERCEL_PROJECT_ID": t["vercel_project_id"]}


def key_env(call, service, scope, need):
    chosen = pick(call.keys, service, scope, need)
    if not chosen or call.table["services"][service]["key_var"] not in chosen:
        raise Refusal("the vault holds no %s key with %s rights that reaches %s" % (service, need, scope))
    return {var: k["value"] for var, k in chosen.items()}


def no_link(tree, env_in=("supabase",)):
    """Targets come from the trusted side: a tree's own link to a project is
    not read for them, nor the .env files the Supabase CLI loads into its own
    environment beside the vault's key — supabase/'s, and, where the CLI runs
    from the tree's root (db-push), the root's too. Names in any case: a
    Mac's disk opens .ENV as .env. Whatever stands there goes — a link or a
    file unlinked, only a real directory removed whole — and a path that
    leads out of the tree through a link refuses the tree."""
    base = os.path.realpath(tree)
    envs = []
    for d in env_in:
        if os.path.isdir(os.path.join(tree, d)):
            envs += [os.path.join(d, n) for n in sorted(os.listdir(os.path.join(tree, d)))
                     if n.lower().startswith(".env")]
    for rel in [".vercel", os.path.join("supabase", ".temp")] + envs:
        path = os.path.join(tree, rel)
        if os.path.commonpath([base, os.path.realpath(os.path.dirname(path))]) != base:
            raise Refusal("the tree's %s leads out of it through a link" % rel)
        if os.path.islink(path) or os.path.isfile(path):
            os.unlink(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
        if os.path.lexists(path):
            raise Refusal("the tree's own %s could not be removed" % rel)
    return tree


def supabase_link(call, env, ref, cwd):
    code, _ = call.run([call.tool("supabase"), "link", "--project-ref", ref], env, cwd)
    if code:
        raise Refusal("the vault could not link to the database project (supabase link exited %d)" % code)


def read_target(policy, args):
    """(target, the CLI's words) of a read: `[--scope <environment>] -- <words>`.
    The scope is the read's own option, before its own `--`, since Vercel's
    --scope names a team. Without one, the target the policy names for reads,
    else the preview's or another that is not protected, so the weakest key
    that is not production's answers."""
    scope = None
    if args[:1] == ["--scope"] or (args and args[0].startswith("--scope=")):
        if args[0] == "--scope":
            if len(args) < 2:
                raise Refusal("--scope needs an environment")
            scope, args = args[1], args[2:]
        else:
            scope, args = args[0].partition("=")[2], args[1:]
        target_env(policy, scope)
    if args[:1] == ["--"]:
        args = args[1:]
    if scope:
        return scope, args
    if policy.get("reads"):
        return policy["reads"], args
    open_ = [n for n, t in policy["targets"].items() if not t.get("protected")]
    return ("preview" if "preview" in open_ else open_[0] if open_ else protected_target(policy)), args


def op_read(call, policy, service, args):
    target, args = read_target(policy, args)
    entry = check_read(call.table, service, args)
    t = target_env(policy, target)
    env = key_env(call, service, target, "read")
    argv = [call.tool(service)] + args
    cwd = None
    if entry["target"] == "env":
        env.update(vercel_env(t, target))
    elif entry["target"] in ("project-ref", "linked"):
        if not t.get("supabase_project_ref"):
            raise Refusal("the target %s names no database project" % target)
        if entry["target"] == "project-ref":
            argv += ["--project-ref", t["supabase_project_ref"]]
        else:
            cwd = call.workdir()
            supabase_link(call, env, t["supabase_project_ref"], cwd)
            argv += [] if "--linked" in args else ["--linked"]
    return call.run(argv, env, cwd)[0]


def tree_for(call, policy, sha, protected):
    """The tree an operation works on. Protected: the protected branch's, at
    the commit the caller expects — fetched by the vault, or checked out by
    the workflow from the branch whose head it was told. Otherwise the tree
    the caller sent, as data."""
    if call.actions:
        tree = call.extra.get("--tree")
        if not tree or not os.path.isdir(tree):
            raise Refusal("--tree names no directory")
        if protected and call.extra.get("--protected-head") != sha:
            raise Refusal("the protected branch's head is %s, not the %s asked for"
                          % (call.extra.get("--protected-head") or "not given", sha))
        return no_link(tree)
    if protected:
        return no_link(fetched_tree(call, policy, sha))
    return no_link(unpack(call.stdin, call.workdir(), expect_sha=sha))


def approved(policy):
    if policy.get("approve", "none") != "none":
        raise Refusal("approve: %s is not built yet (vault/PLAN.md, phase 4); set approve to none, "
                      "or ship this product's production through actions" % policy["approve"])


def op_deploy(call, policy, args, prod):
    got, rest = opts(args, "--sha")
    if rest:
        raise Refusal("%s takes --sha alone" % ("deploy-prod" if prod else "deploy-preview"))
    sha = want_sha(got)
    target = protected_target(policy) if prod else "preview"
    if prod:
        approved(policy)
    env = key_env(call, "vercel", target, "write")
    env.update(vercel_env(target_env(policy, target), target))
    tree = tree_for(call, policy, sha, prod)
    argv = [call.tool("vercel"), "deploy", "--yes", "--meta", "sclaudeCommit=%s" % sha] + (["--prod"] if prod else [])
    code = call.run(argv, env, tree)[0]
    if prod and code == DONE and call.url and not ALIASED.search(call.heard):
        code = make_live(call, env, call.url)
    return code


# How the Vercel CLI says a production deploy took the production domains.
# After a rollback the hosting stops assigning them by itself, and a
# production deploy is built but not live until it is promoted.
ALIASED = re.compile(rb"\bAliased\b")
ALREADY = re.compile(rb"already the current production deployment", re.I)


def deployment_name(arg):
    """The deployment an argument names, as the one name every call takes:
    its `dpl_` id, or its host without `https://`. None for anything else."""
    found = DEPLOYMENT.match(arg or "")
    return (found.group(1) or found.group(2)) if found else None


def make_live(call, env, url):
    """The deployment promoted, since the deploy did not say it went live.
    A promote the hosting refuses because the deployment is current already
    is no failure of the deploy; any other refusal is, said in words."""
    name = deployment_name(url)
    if not name:
        call.say("the deployment %s is built but not live, and its address is not one the vault promotes: "
                 "promote it by hand" % url)
        return 1
    code, out = call.run([call.tool("vercel"), "promote", name, "--yes"], env, capture=True)
    if code and not ALREADY.search(out + call.said.encode()):
        call.say("the deployment %s is built but not live, and promoting it failed (vercel promote exited %d): "
                 "promote it by hand" % (url, code))
        return code
    call.say("the hosting did not make %s live by itself (as after a rollback), so it was promoted" % url)
    return DONE


def production_deployment(call, env, deployment, project):
    """Refused unless hosting says `deployment` is a production deployment of
    `project`: a preview is built from any tree a caller sent, so it reaches
    production neither by a promote nor by a rollback. The hosting's own
    record of the deployment is read through the CLI (`vercel api`) for its
    `target` and its project: `vercel inspect --json` names no project, as
    a real run showed. Anything else, or nothing, is a refusal. `deployment`
    is a name deployment_name gave. Returned is the record's own `dpl_` id,
    which is what the action is handed: a host is looked up anew at every
    call, and an alias moved between the check and the action would name
    another deployment."""
    name = deployment
    team = env.get("VERCEL_ORG_ID", "")
    path = "/v13/deployments/" + name + ("?teamId=" + team if team.startswith("team_") else "")
    code, out = call.run([call.tool("vercel"), "api", path], env, capture=True)
    try:
        data = json.loads(out[out.index(b"{"):out.rindex(b"}") + 1])
    except ValueError:
        data = None
    if code or not isinstance(data, dict):
        raise Refusal("the hosting could not say what %s is (vercel api exited %d)" % (deployment, code))
    project_of = data.get("project")
    owner = data.get("projectId") or (project_of.get("id") if isinstance(project_of, dict) else None)
    if data.get("target") != "production" or owner != project:
        raise Refusal("%s is not a production deployment of this product's project: promote and rollback "
                      "take only those" % deployment)
    ident = data.get("id")
    if not isinstance(ident, str) or deployment_name(ident) != ident or not ident.startswith("dpl_"):
        raise Refusal("the hosting's record of %s names no deployment id" % deployment)
    return ident


def op_promote(call, policy, args, verb):
    name = deployment_name(args[0]) if len(args) == 1 else None
    if not name:
        raise Refusal("%s takes one deployment, its id or its url without a path" % verb)
    approved(policy)
    target = protected_target(policy)
    env = key_env(call, "vercel", target, "write")
    env.update(vercel_env(target_env(policy, target), target))
    ident = production_deployment(call, env, name, env["VERCEL_PROJECT_ID"])
    # The orchestrator's own rollback passes the same (rollback.sh).
    tail = ["--yes"] if verb == "promote" else ["--yes", "--timeout", "3m"]
    code = call.run([call.tool("vercel"), verb, ident] + tail, env)[0]
    call.url = call.url or args[0]
    return code


def op_db_push(call, policy, args):
    got, rest = opts(args, "--sha", "--scope")
    if rest:
        raise Refusal("db-push takes --scope and --sha alone")
    sha, target = want_sha(got), got.get("--scope", "")
    t = target_env(policy, target)
    protected = bool(t.get("protected"))
    if protected:
        approved(policy)
    if not t.get("supabase_project_ref"):
        raise Refusal("the target %s names no database project" % target)
    env = key_env(call, "supabase", target, "write")
    tree = no_link(tree_for(call, policy, sha, protected), ("supabase", ""))
    supabase_link(call, env, t["supabase_project_ref"], tree)
    return call.run([call.tool("supabase"), "db", "push", "--linked", "--yes"], env, tree)[0]


def op_hand_over(call, policy, args):
    if len(args) != 1:
        raise Refusal("hand-over takes one key's name")
    spec = policy["keys"].get(args[0])
    if not spec or not spec.get("handover"):
        raise Refusal("the policy does not mark %s to be handed over" % args[0])
    why = handover_allowed(spec, policy["targets"], call.table, why=True)
    if why:
        raise Refusal("%s may not be handed over: %s" % (args[0], why))
    key = next((k for k in call.keys if k["name"] == args[0]), None)
    if key is None:
        raise Refusal("the store holds no value for %s" % args[0])
    # The one operation whose output is a value, and the one place it leaves
    # the vault: the person marked the key so (vault/PLAN.md, G1).
    call.out.write(env_line(key["as"], key["value"]).encode())
    return DONE


TOOLS = ("supabase", "vercel")


def in_place(tools, name):
    target = os.path.join(tools, name)
    return os.path.isfile(target) and os.access(target, os.X_OK)


def tool_lines(paths):
    """Each tool: installed, with the version tools.lock pins, or missing
    with the line that installs it."""
    try:
        lock = read_lock(os.path.join(paths.current, "tools.lock"))
    except (OSError, ValueError):
        lock = {}
    lines = []
    for name in TOOLS:
        version = next((e["version"] for n, e in sorted(lock.items()) if n.split("-")[0] == name), "?")
        lines.append("tool %s %s: %s" % (name, version, "installed" if in_place(paths.tools, name)
                                         else "MISSING — run: sudo vault-admin tools"))
    return lines


def root_groups(user):
    """The groups of `user` that are root by their own documentation."""
    try:
        names = {grp.getgrgid(g).gr_name for g in os.getgrouplist(user, pwd.getpwnam(user).pw_gid)}
    except (KeyError, OSError):
        return []
    return sorted(names & set(ROOT_GROUPS))


def op_status(call, policy, args):
    p = call.paths
    install = read_json(p.install, {}) or {}
    machine = read_json(p.machine, {}) or {}
    integ = read_json(p.integrity, {}) or {}
    held = {k["name"] for k in call.keys}
    lines = ["vault %s, protocol %d — %s" % (VERSION, PROTOCOL, PREVIEW_NOTE),
             "installed: %s%s" % (install.get("version", "?"),
                                  " — an UNSIGNED development install" if install.get("unsigned") else ""),
             "product: %s, repository %s, protected branch %s, approve %s" % (
                 policy["id"], without_userinfo(policy["repository"]), policy["protected"],
                 policy.get("approve", "none")),
             "targets: " + ", ".join("%s%s" % (n, " (protected)" if t.get("protected") else "")
                                     for n, t in policy["targets"].items()),
             "store: %s" % ("sealed to the TPM and to vault %s" % read_json(p.sealed_mark)["vault"]
                            if os.path.exists(p.sealed_mark) else "a file of the vault user's"),
             "integrity: %s" % integ.get("mode", "warn" if integ else "not set up")] + tool_lines(p)
    for name, k in policy["keys"].items():
        lines.append("key %s: %s %s, scope %s%s — %s" % (
            name, k["service"], k["rights"], k.get("scope") or "every target",
            ", handed over" if k.get("handover") else "", "held" if name in held else "NO VALUE in the store"))
    # What init found is recorded; a group joined since is looked up now.
    for group in root_groups(call.caller) if call.way == "sudo" else ():
        lines.append("%s is in the %s group, which is root by its own documentation: the vault on this machine "
                     "protects nothing from it" % (call.caller, group))
    if machine.get("unsafe"):
        lines.append("this machine was installed with --unsafe-machine (%s): the vault protects nothing here"
                     % "; ".join(machine["unsafe"]))
    call.out.write(Masker(call.values, None).mask(("\n".join(lines) + "\n").encode()))
    return DONE


def op_audit(call, policy, args):
    got, rest = opts(args, "--last")
    if rest or not re.match(r"^\d{1,6}$", got.get("--last", "50")):
        raise Refusal("audit takes --last <n> alone")
    want = int(got.get("--last", "50"))
    try:
        with open(call.paths.audit, encoding="utf-8") as fh:
            rows = [r for r in fh if json.loads(r).get("product") == policy["id"]]
    except FileNotFoundError:
        rows = []
    for r in rows[-want:] if want else []:
        call.out.write(r.encode())
    return DONE


def run_operation(call, policy, op, args):
    if op == "vercel-read":
        return op_read(call, policy, "vercel", args)
    if op == "supabase-read":
        return op_read(call, policy, "supabase", args)
    if op in ("deploy-preview", "deploy-prod"):
        return op_deploy(call, policy, args, op == "deploy-prod")
    if op in ("promote", "rollback"):
        return op_promote(call, policy, args, op)
    if op == "db-push":
        return op_db_push(call, policy, args)
    if op == "hand-over":
        return op_hand_over(call, policy, args)
    if op == "status":
        return op_status(call, policy, args)
    if op == "audit":
        return op_audit(call, policy, args)
    raise Unknown("the operation %s is not known here" % op)


def is_protected(table, policy, op, args):
    scope = table["operations"][op]["scope"]
    if scope == "protected":
        return True
    if scope == "argument":
        got, _ = opts(args, "--scope", "--sha")
        return bool((policy["targets"].get(got.get("--scope")) or {}).get("protected"))
    return False


# --- the command line ---------------------------------------------------------

def parse_request(argv, environ):
    """(caller, way, words of the request). Under ssh the forced command gives
    --caller and nothing else; the request is the client's command line."""
    argv = list(argv)
    if argv[:1] == ["--caller"]:
        if len(argv) < 2 or not CALLER.match(argv[1]):
            raise Refusal("--caller names no caller")
        caller, argv = argv[1], argv[2:]
        if "SSH_ORIGINAL_COMMAND" not in environ:
            raise Refusal("--caller is given by the forced command of an ssh login, and only there; an ssh "
                          "login asks for an operation: ssh <host> '<product> <operation>'")
        if argv:
            raise Refusal("under ssh the request comes from the ssh command line alone")
        try:
            argv = shlex.split(environ["SSH_ORIGINAL_COMMAND"])
        except ValueError as e:
            raise Refusal("the ssh command line cannot be split: %s" % e)
        if argv[:1] == ["vault"] or (argv and argv[0].endswith("/bin/vault")):
            argv = argv[1:]
        if "--caller" in argv:
            raise Refusal("an ssh caller cannot name itself")
        return caller, "ssh", argv
    if "SSH_ORIGINAL_COMMAND" in environ:
        raise Refusal("an ssh login reaches the vault only through its forced command, which names the caller")
    caller = environ.get("SUDO_USER") or "uid-%d" % os.getuid()
    if not CALLER.match(caller):
        raise Refusal("the caller's name is not one the vault reads")
    return caller, "sudo", argv


def split_request(argv, table):
    """(product, operation, arguments); a --protocol newer than this side's is
    an Unknown."""
    if argv[:1] == ["--protocol"]:
        if len(argv) < 2 or not argv[1].isdigit():
            raise Refusal("--protocol takes a number")
        if int(argv[1]) > PROTOCOL:
            raise Unknown("protocol %s is newer than this vault's %d: update the vault" % (argv[1], PROTOCOL))
        argv = argv[2:]
    if argv[:1] == ["version"]:
        return None, "version", argv[1:]
    if len(argv) < 2:
        raise Refusal("usage: vault <product> <operation> [arguments]")
    product, op = argv[0], argv[1]
    if op not in table["operations"]:
        raise Unknown("the operation %s is not known here" % op)
    if not NAME.match(product):
        raise Refusal("%s is not a product's id" % product)
    return product, op, argv[2:]


def result(out, op, code, url=None, refused=None, extra=None):
    row = {"protocol": PROTOCOL, "operation": op, "ok": code == DONE, "exit": code}
    if url:
        row["url"] = url
    if refused:
        row["refused"] = refused
    row.update(extra or {})
    line = RESULT + json.dumps(row, ensure_ascii=False)
    out.write(b"\n" + line.encode() + b"\n")
    out.flush()
    return line


def version_extra(table, where):
    return {"version": VERSION, "operations": sorted(n for n, o in table["operations"].items() if where in o["where"])}


def audit(paths, row):
    os.makedirs(os.path.dirname(paths.audit), mode=0o700, exist_ok=True)
    fd = os.open(paths.audit, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def callers_allow(paths, caller, product):
    callers = read_json(paths.callers, {}) or {}
    entry = callers.get(caller)
    if not isinstance(entry, dict):
        raise Refusal("%s is not a caller of this vault (vault-admin add-caller for an ssh key, "
                      "vault-admin init --sudo for a user of this machine)" % caller)
    products = entry.get("products") or []
    if product not in products and "*" not in products:
        raise Refusal("%s may not ask for %s" % (caller, product))


def main(argv, root="/", environ=None, stdin=None, stdout=None, stderr=None, runner=None,
         owner=0, programs=None):
    environ = dict(os.environ if environ is None else environ)
    out = stdout or sys.stdout.buffer
    err = stderr or sys.stderr.buffer
    stdin = stdin or sys.stdin.buffer
    table = load_table()
    if runner is None:
        stop_on_signal()
    if argv[:1] == ["--actions"]:
        return actions_main(argv[1:], table, environ, stdin, out, err, runner)
    paths = Paths(root)
    if programs is None:
        programs = [HERE, os.path.realpath(sys.executable), paths.tools]
    problems = unsafe([p for p in programs if os.path.exists(p) or p != paths.tools], paths.root, owner)
    if problems:
        refusal = "the vault's own files are not safe to run from: " + "; ".join(problems[:5])
        result(out, "?", REFUSED, refused=refusal)
        return REFUSED
    call = Call(table, out, err, runner, environ, stdin, False, paths)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "caller": None, "way": None, "product": None,
           "operation": None, "arguments": []}
    code, refused = REFUSED, None
    try:
        caller, way, words = parse_request(argv, environ)
        row.update(caller=caller, way=way)
        call.caller, call.way = caller, way
        product, op, args = split_request(words, table)
        row.update(product=product, operation=op, arguments=args[:40])
        if op == "version":
            result(out, op, DONE, extra=version_extra(table, "vault"))
            return DONE
        callers_allow(paths, caller, product)
        policy = read_json(os.path.join(paths.products, product + ".json"))
        if policy is None:
            raise Refusal("this vault holds no product %s" % product)
        policy = validate_policy(policy, table, product)
        call.keys, store = load_keys(paths, policy, table)
        call.values = list(store.values())
        if way == "sudo" and op not in ("status", "audit"):
            line = integrity(call, caller, is_protected(table, policy, op, args))
            if line:
                call.say(line)
                row["integrity"] = line
        code = run_operation(call, policy, op, args)
    except Refusal as e:
        code, refused = e.code, str(e)
    except Exception as e:
        # Audited and answered all the same: without a result line the
        # caller would blame its sudoers rule.
        code, refused = REFUSED, "the vault failed: %s: %s" % (type(e).__name__, e)
    finally:
        call.cleanup()
    masked = Masker(call.values, None).mask
    if refused:
        refused = masked(refused.encode()).decode()
        call.say("refused — %s" % refused)
    row["arguments"] = [masked(a.encode()).decode() for a in row["arguments"]]
    row.update(verdict="refused" if refused else ("done" if code == DONE else "failed"), exit=code)
    if refused:
        row["refused"] = refused
    if call.url:
        row["url"] = masked(call.url.encode()).decode()
    try:
        audit(paths, row)
    except OSError as e:
        call.say("the audit could not be written: %s" % e.strerror)
    result(out, row["operation"] or "?", code, url=row.get("url"), refused=refused)
    return code


# --- the GitHub Actions side --------------------------------------------------

# The environment's secrets and variables (sclaude-ship.yml): which service
# each key serves, under its own name.
ACTION_KEYS = {"VERCEL_TOKEN": "vercel", "SUPABASE_ACCESS_TOKEN": "supabase", "SUPABASE_DB_PASSWORD": "supabase"}
ACTION_SCOPES = ("preview", "production")


def actions_main(argv, table, environ, stdin, out, err, runner):
    """`--actions <operation> [--tree <dir>] [--sha <commit>] [--protected-head
    <sha>] [--result-file <file>] -- <the operation's arguments>`, as the
    workflow writes it; --sha may be empty, --protected-head is the protected
    branch's head. Only on a runner (GITHUB_ACTIONS), and never through the
    installed entry point (bin/vault): there the vault's user would append
    the result line to a file the caller names."""
    op, rest = (argv[0], argv[1:]) if argv else ("?", [])
    if not environ.get("GITHUB_ACTIONS"):
        result(out, "?", REFUSED, refused="--actions runs on a GitHub Actions runner alone")
        return REFUSED
    head, args = (rest[:rest.index("--")], rest[rest.index("--") + 1:]) if "--" in rest else (rest, [])
    early = None
    try:
        extra, left = opts(head, "--tree", "--sha", "--protected-head", "--result-file")
        if left:
            raise Refusal("%s is not an option of the workflow's command line" % left[0])
    except Refusal as e:
        extra, early = {}, e
    call = Call(table, out, err, runner, environ, stdin, True)
    call.extra = extra
    call.keys = [{"name": var, "service": svc, "rights": "write", "scope": None, "var": var, "as": var,
                  "handover": False, "value": environ[var]}
                 for var, svc in ACTION_KEYS.items() if environ.get(var)]
    call.values = [k["value"] for k in call.keys]
    target = {"vercel_org_id": environ.get("VERCEL_ORG_ID", ""),
              "vercel_project_id": environ.get("VERCEL_PROJECT_ID", ""),
              "supabase_project_ref": environ.get("SUPABASE_PROJECT_REF", "")}
    target = {k: v for k, v in target.items() if v}
    # The job's environment is the target; its name says which scope it is.
    policy = {"id": "actions", "targets": {"preview": dict(target), "production": dict(target, protected=True)},
              "keys": {}, "approve": "none"}
    code, refused, more = REFUSED, None, None
    try:
        if early:
            raise early
        if op == "version":
            code, more = DONE, version_extra(table, "actions")
        elif op not in table["operations"]:
            raise Unknown("the operation %s is not known here" % op)
        elif "actions" not in table["operations"][op]["where"]:
            raise Unknown("%s is the vault's alone; the workflow does not do it" % op)
        else:
            scope = opts(args, "--scope")[0].get("--scope")
            if op == "db-push" and scope not in ACTION_SCOPES:
                raise Refusal("db-push in the workflow takes --scope preview or production")
            if op.endswith("-read") and scope is not None and scope not in ACTION_SCOPES:
                raise Refusal("a read in the workflow takes --scope preview or production")
            # The commit may come as the workflow's --sha or in the
            # operation's own arguments; both given, they must agree.
            if table["operations"][op]["args"] in ("sha", "scope-sha"):
                own = opts(args, "--sha")[0].get("--sha")
                if own is None and extra.get("--sha"):
                    args = args + ["--sha", extra["--sha"]]
                elif own and extra.get("--sha") and own != extra["--sha"]:
                    raise Refusal("the workflow's --sha %s and the operation's %s differ" % (extra["--sha"], own))
            code = run_operation(call, policy, op, args)
    except Refusal as e:
        code, refused = e.code, str(e)
    except Exception as e:
        # As in main: the result file still says why.
        code, refused = REFUSED, "the vault failed: %s: %s" % (type(e).__name__, e)
    finally:
        call.cleanup()
    if refused:
        refused = Masker(call.values, None).mask(refused.encode()).decode()
        call.say("refused — %s" % refused)
    line = result(out, op, code, url=call.url, refused=refused, extra=more)
    # The job's summary takes the line from this file (sclaude-ship.yml).
    if extra.get("--result-file"):
        with open(extra["--result-file"], "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
