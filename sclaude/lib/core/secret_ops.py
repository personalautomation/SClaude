#!/usr/bin/env python3
#
# The secrets seam (vault/PLAN.md, "Shape"): where sclaude, for a product
# whose keys live outside this machine's user, asks for an operation of the
# one table (vault/operations.json) instead of running a hosting or database
# command with keys of its own.
#
#   secret_ops.py <repo> <operation> [arguments]     (a tree, when one is sent, on stdin)
#       runs it the way the product's config names; the operation's output
#       passes through, the last line of stdout is the `sclaude-result:` line,
#       and the exit is the protocol's: 0 done, 3 refused, 4 not known there
#   secret_ops.py --via <repo>          exit 0 when the product names secrets.via
#   secret_ops.py --way <repo> <operation> [arguments]
#       sudo, ssh or actions: the way that operation would take
#   secret_ops.py --url                 the result line's url, read from stdin
#   secret_ops.py --doctor <repo>       what `sclaude doctor` says: "<level>\t<text>\t<what to do>"
#   secret_ops.py --policy <repo>       a starting policy for `vault-admin add`
#
# **Off is the default, and off costs nothing.** Every change on the user's
# side is behind one test, `has_via` here: a product whose config does not
# name `secrets.via` runs exactly as before — secrets_export, the key broker
# and doctor take the paths they took (tests/secret-ops.py holds it).
#
# `secrets` with `via` names where the keys live:
#
#   "secrets": {"vault": "<product id>", "via": "sudo"}          the vault on this machine
#   "secrets": {"vault": "<product id>", "via": "ssh sclaude-vault@host"} a vault host
#   "secrets": {"via": "actions"}                                  the product's GitHub Actions
#   "secrets": {"vault": "<product id>", "via": {"default": "ssh sclaude-vault@host", "protected": "actions"}}
#
# The config is a file a session can edit, and that is harmless: pointing
# `via` elsewhere sends the request to a place that holds no keys. Nothing
# here decides what a key may do; the vault's policy and the workflow on the
# protected branch do.
#
# A missing vault, an older one or a host that does not answer is refused in
# a sentence with its `what to do:` line — never a fall back to a readable
# file.
#
# SCLAUDE_VAULT_SUDO, SCLAUDE_VAULT_SSH and SCLAUDE_VAULT_GH replace the
# commands run, for the benches: this is the user's side, where an
# environment switch decides nothing that matters.

import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import envs  # noqa: E402
import product_secrets  # noqa: E402

PROTOCOL = 1
RESULT_PREFIX = "sclaude-result: "
DONE, REFUSED, UNKNOWN = 0, 3, 4
INSTRUMENTS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TABLE_FILE = os.path.join(INSTRUMENTS, "vault", "operations.json")
# **Coupled** with the sudoers rule `vault-admin init` writes (sudoers_text in
# vault/vault_admin.py): sudo matches a rule's command exactly.
VAULT_BIN = "/opt/sclaude-vault/current/bin/vault"
VAULT_ADMIN = "/opt/sclaude-vault/current/bin/vault-admin"
VAULT_USER = "sclaude-vault"
SUDO = ["sudo", "-n", "-u", VAULT_USER, VAULT_BIN]
SSH_OPTIONS = ["-T", "-o", "BatchMode=yes"]  # no terminal, and never a password asked
# Each message's `what to do:` line: an entry of docs/troubleshooting.md.
HELP_CONFIG = "https://sclaude.dev/help/#vault-config"
HELP_MISSING = "https://sclaude.dev/help/#vault-missing"
HELP_UNREACHABLE = "https://sclaude.dev/help/#vault-unreachable"
HELP_OLD = "https://sclaude.dev/help/#vault-old"
HELP_UNSAFE = "https://sclaude.dev/help/#vault-unsafe"
HELP_SEALED = "https://sclaude.dev/help/#vault-sealed"
WAYS = ("sudo", "ssh", "actions")


class Refused(Exception):
    """The seam's own refusal: a sentence, its help code, its exit."""

    def __init__(self, text, help=HELP_CONFIG, exit_code=REFUSED):
        super().__init__(text)
        self.help, self.exit = help, exit_code


def secrets_spec(repo):
    """The product's `secrets` object when it names `via`, else None."""
    spec = envs.config(repo).get("secrets")
    return spec if isinstance(spec, dict) and "via" in spec else None


def has_via(repo):
    """The one test every change of the user's side sits behind."""
    return secrets_spec(repo) is not None


def load_table(path=TABLE_FILE):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def parse_way(text):
    """(way, host) of one `via` value; Refused for anything else."""
    words = text.split() if isinstance(text, str) else []
    if words == ["sudo"]:
        return "sudo", None
    if words == ["actions"]:
        return "actions", None
    if len(words) == 2 and words[0] == "ssh" and not words[1].startswith("-"):
        return "ssh", words[1]
    raise Refused("secrets.via is %s, which is none of sudo, ssh <user@host> or actions"
                  % json.dumps(text))


def protected_op(table, config, operation, arguments):
    """Whether the operation works on the protected scope: by its class in the
    table, or, for a scope it is told, by the product's protected
    environments."""
    entry = table["operations"].get(operation)
    if entry is None:
        return False
    if entry["scope"] == "protected":
        return True
    if entry["scope"] == "argument":
        scope = None
        for i, a in enumerate(arguments):
            if a == "--scope" and i + 1 < len(arguments):
                scope = arguments[i + 1]
            elif a.startswith("--scope="):
                scope = a.partition("=")[2]
        return scope in product_secrets.protected_scopes(config)
    return False


def way_for(spec, table, config, operation, arguments):
    """(way, host) the operation takes: `via` itself, or its `protected` or
    `default` entry by the operation's scope."""
    via = spec.get("via")
    if isinstance(via, dict):
        unknown = set(via) - {"default", "protected"}
        if unknown or "default" not in via:
            raise Refused("secrets.via as an object takes default and, optionally, protected")
        chosen = via.get("protected") if protected_op(table, config, operation, arguments) else None
        via = chosen or via["default"]
    return parse_way(via)


def product_id(spec):
    pid = spec.get("vault")
    if not isinstance(pid, str) or not re.match(r"^[a-z0-9][a-z0-9._-]{0,63}$", pid):
        raise Refused("secrets.vault names no product id of the vault's (lower case, digits, . _ -)")
    return pid


def github_repo(repo):
    """owner/name of the product's origin on GitHub, or Refused."""
    try:
        url = subprocess.run(["git", "-C", repo, "remote", "get-url", "origin"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        url = ""
    found = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)
    if not found:
        raise Refused("secrets.via is actions, and the product's origin is not a GitHub repository")
    return found.group(1)


def command_of(variable, default):
    named = os.environ.get(variable)
    return shlex.split(named) if named else list(default)


def vault_argv(way, host, product, operation, arguments):
    request = ["--protocol", str(PROTOCOL), product, operation] + list(arguments)
    if way == "sudo":
        if not os.environ.get("SCLAUDE_VAULT_SUDO") and not os.path.exists(VAULT_BIN):
            raise Refused("this product's keys are in the vault on this machine (secrets.via: sudo), "
                          "and no vault is installed here (%s)" % VAULT_BIN, HELP_MISSING)
        return command_of("SCLAUDE_VAULT_SUDO", SUDO) + request
    # The words go to the vault's forced command as one string, split there
    # with shlex and never given to a shell.
    return command_of("SCLAUDE_VAULT_SSH", ["ssh"]) + SSH_OPTIONS + ["--", host, shlex.join(request)]


def result_of(text):
    """The last `sclaude-result:` line of `text`, parsed, or None."""
    for line in reversed(text.splitlines()):
        if line.startswith(RESULT_PREFIX):
            try:
                found = json.loads(line[len(RESULT_PREFIX):])
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None


def say(text, help=None):
    sys.stderr.write("sclaude: %s\n" % text)
    if help:
        sys.stderr.write("  what to do: %s\n" % help)
    sys.stderr.flush()


def own_result(out, operation, exit_code, refused):
    row = {"protocol": PROTOCOL, "operation": operation, "ok": exit_code == DONE, "exit": exit_code}
    if refused:
        row["refused"] = refused
    out.write(("\n" + RESULT_PREFIX + json.dumps(row, ensure_ascii=False) + "\n").encode())
    out.flush()


def stream(argv, out, stdin, capture):
    """(exit code, the tail of stdout) of argv; stdout passes through to
    `out` unless captured."""
    try:
        proc = subprocess.Popen(argv, stdin=stdin, stdout=subprocess.PIPE)
    except OSError as e:
        return 127, b"", e.strerror
    tail = b""
    while True:
        chunk = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(65536)
        if not chunk:
            break
        if not capture:
            out.write(chunk)
            out.flush()
        tail = (tail + chunk) if capture else (tail + chunk)[-65536:]
    return proc.wait(), tail, None


def run(repo, operation, arguments, stdin=None, out=None, capture=False):
    """Runs one operation of the table for the product in `repo`; returns
    (exit code, the result as a dict, stdout when captured)."""
    out = out or sys.stdout.buffer
    stdin = sys.stdin if stdin is None else stdin
    try:
        spec = secrets_spec(repo)
        if spec is None:
            raise Refused("the product names no secrets.via, so nothing goes through the seam")
        table = load_table()
        if operation not in table["operations"]:
            raise Refused("the operation %s is not in sclaude's table" % operation, exit_code=UNKNOWN)
        way, host = way_for(spec, table, envs.config(repo), operation, arguments)
        if way == "actions":
            if "actions" not in table["operations"][operation]["where"]:
                raise Refused("%s is the vault's alone; a product on actions has no vault to ask" % operation,
                              exit_code=UNKNOWN)
            return run_actions(github_repo(repo), operation, arguments, out, capture)
        argv = vault_argv(way, host, product_id(spec), operation, arguments)
        # An operation that takes no tree gets none of the terminal either:
        # ssh would read what the person types and send it to the vault.
        takes = table["operations"][operation]["stdin"]
        if takes == "none" or (takes == "tar-unless-protected"
                               and protected_op(table, envs.config(repo), operation, arguments)):
            stdin = subprocess.DEVNULL
    except Refused as e:
        say("%s: refused — %s." % (operation, e), e.help)
        if not capture:
            own_result(out, operation, e.exit, str(e))
        return e.exit, {"operation": operation, "ok": False, "exit": e.exit, "refused": str(e)}, b""
    code, tail, failed = stream(argv, out, stdin, capture)
    found = result_of(tail.decode("utf-8", "replace"))
    where = "the vault on this machine" if way == "sudo" else "the vault at %s" % host
    if found is None:
        if failed:
            why = "could not run %s: %s" % (argv[0], failed)
        elif way == "ssh" and code == 255:
            why = "%s did not answer (ssh exited 255)" % where
        elif way == "sudo" and code == 1:
            why = "sudo would not run the vault without a password: the sudoers rule vault-admin init writes is missing"
        else:
            why = "%s answered without a result line (exit %d)" % (where, code)
        help_code = HELP_UNREACHABLE if way == "ssh" else HELP_MISSING
        say("%s: %s." % (operation, why), help_code)
        if not capture:
            own_result(out, operation, code or REFUSED, why)
        return code or REFUSED, {"operation": operation, "ok": False, "exit": code or REFUSED, "refused": why}, tail
    older = found.get("protocol") if isinstance(found.get("protocol"), int) else None
    if (code == UNKNOWN and "protocol" in str(found.get("refused", ""))) or (older is not None and older < PROTOCOL):
        say("%s: %s speaks an older protocol than this sclaude (%d): update the vault"
            % (operation, where, PROTOCOL), HELP_OLD)
    return code, found, tail


def run_actions(slug, operation, arguments, out, capture):
    import io
    import ship_actions

    class Text(io.StringIO):
        # Each line goes on as it is said, unless captured: a reviewer's
        # wait names its link while the run is still waiting.
        def write(self, s):
            if not capture:
                out.write(s.encode())
                out.flush()
            return super().write(s)
    text = Text()
    code = ship_actions.run(slug, operation, list(arguments), out=text)
    data = text.getvalue()
    return code, result_of(data) or {"operation": operation, "exit": code}, data.encode()


def handed_over(repo, key):
    """{variable: value} the vault hands over for `key`, or (None, why)."""
    code, found, data = run(repo, "hand-over", [key], stdin=subprocess.DEVNULL, capture=True)
    if code != DONE:
        return None, found.get("refused") or "the vault did not hand %s over (exit %d)" % (key, code)
    text = data.decode("utf-8", "replace")
    body = "\n".join(x for x in text.splitlines() if not x.startswith(RESULT_PREFIX))
    import io
    import contextlib
    with contextlib.redirect_stderr(io.StringIO()):
        values = product_secrets.parse(body)
    return (values, None) if values else (None, "the vault handed over no value for %s" % key)


# --- what doctor says -----------------------------------------------------------

def machine_logins(home):
    """The CLI logins in this user's home that reach past the vault."""
    found = []
    for path, cli in ((os.path.join(home, ".local", "share", "com.vercel.cli", "auth.json"), "vercel"),
                      (os.path.join(home, "Library", "Application Support", "com.vercel.cli", "auth.json"), "vercel"),
                      (os.path.join(home, ".supabase", "access-token"), "supabase")):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if text.strip() and (cli != "vercel" or '"token"' in text):
            found.append(cli)
    return sorted(set(found))


def integrity_line(checkout=INSTRUMENTS):
    """sclaude's checkout against origin/main, as information: what a local
    vault compares itself (vault/PLAN.md, "Turning it off")."""
    def git(*args):
        try:
            p = subprocess.run(["git", "-C", checkout] + list(args), capture_output=True, text=True, timeout=10)
            return p.returncode, p.stdout
        except (OSError, subprocess.SubprocessError):
            return 1, ""
    code, _ = git("rev-parse", "--verify", "-q", "origin/main")
    if code:
        return ("warn", "sclaude's checkout has no origin/main to compare with", "")
    _, changed = git("status", "--porcelain", "--", "bin", "sclaude", "keepawake", "skills")
    _, ahead = git("rev-list", "--count", "origin/main..HEAD")
    files = [x for x in changed.splitlines() if x.strip()]
    commits = int(ahead.strip() or 0) if ahead.strip().isdigit() else 0
    if not files and not commits:
        return ("ok", "sclaude's checkout is as published (origin/main, or behind it)", "")
    parts = (["%d file(s) changed or added" % len(files)] if files else []) + \
            (["%d commit(s) origin/main lacks" % commits] if commits else [])
    return ("warn", "sclaude's checkout differs from origin/main: %s — information only, "
            "the vault runs its own copy" % ", ".join(parts), "git -C %s status" % checkout)


def ask(argv):
    """(exit, stdout) of one short request to a vault, for doctor."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def doctor(repo, home=None, host=None, environ=None):
    """[(level, text, what to do)] for a product with `via`; [] without."""
    spec = secrets_spec(repo)
    if spec is None:
        return []
    environ = os.environ if environ is None else environ
    home = home or os.path.expanduser("~")
    found = [("warn", "secrets.via is a preview: run it beside a way back until a product has shipped on it", "")]
    try:
        table = load_table()
        config = envs.config(repo)
        ways = sorted({way_for(spec, table, config, op, ["--scope", scope])
                       for op, scope in (("version", ""), ("db-push", "production"), ("db-push", "prod"))})
    except Refused as e:
        return found + [("bad", str(e), e.help)]
    for way, host_name in ways:
        if way == "actions":
            try:
                slug = github_repo(repo)
            except Refused as e:
                found.append(("bad", str(e), e.help))
                continue
            import ship_actions
            found += [(lvl, "actions: " + text, todo) for lvl, text, todo in ship_actions.check(slug)]
            continue
        try:
            argv = vault_argv(way, host_name, product_id(spec), "version", [])
        except Refused as e:
            found.append(("bad", str(e), e.help))
            continue
        code, text = ask(argv)
        answer = result_of(text)
        where = "the vault on this machine" if way == "sudo" else "the vault at %s" % host_name
        if answer is None:
            found.append(("bad", "%s does not answer (exit %d)" % (where, code),
                          HELP_UNREACHABLE if way == "ssh" else HELP_MISSING))
        elif not isinstance(answer.get("protocol"), int) or answer["protocol"] < PROTOCOL:
            found.append(("bad", "%s speaks protocol %s, older than this sclaude's %d"
                          % (where, answer.get("protocol"), PROTOCOL), HELP_OLD))
        else:
            found.append(("ok", "%s answers: version %s, protocol %d"
                          % (where, answer.get("version", "?"), answer["protocol"]), ""))
            # `version` asks for no product; status says whether this one is
            # served — a store sealed and not opened, a caller not let in.
            status = result_of(ask(vault_argv(way, host_name, product_id(spec), "status", []))[1])
            if status and not status.get("ok") and status.get("refused"):
                found.append(("bad", "%s refuses the product: %s" % (where, status["refused"]),
                              HELP_SEALED if "sealed" in status["refused"] else ""))
        if way == "sudo":
            found += sudo_hazards(host, environ)
    for cli in machine_logins(home):
        found.append(("warn", "%s is logged in on this machine: an account-wide token past the vault" % cli,
                      "%s logout" % cli))
    found.append(integrity_line())
    return found


def sudo_hazards(host=None, environ=None):
    """The local vault's hazards (machine_hazards in vault/vault_admin.py):
    each a way this user becomes root unasked, and the vault protects nothing."""
    try:
        sys.path.insert(0, os.path.join(INSTRUMENTS, "vault"))
        import vault_admin
    except ImportError:
        return [("warn", "the vault's own checks are not here (vault/vault_admin.py)", "")]
    environ = os.environ if environ is None else environ
    user = environ.get("USER") or environ.get("LOGNAME") or ""
    try:
        hazards = vault_admin.machine_hazards(host or vault_admin.Host(), user, vault_admin.os_name(environ))
    except (OSError, ValueError) as e:
        return [("warn", "the local vault's hazards could not be checked: %s" % e, "")]
    if not hazards:
        return [("ok", "%s cannot become root unasked: the local vault holds" % user, "")]
    return [("bad", "the local vault protects nothing here: %s" % h, HELP_UNSAFE) for h in hazards]


def policy_skeleton(repo):
    """A starting policy for `vault-admin add`, from what the product's config
    and origin say; the targets' ids and the keys are the person's to fill."""
    spec = secrets_spec(repo) or {}
    try:
        slug = github_repo(repo)
        repository = "https://github.com/%s.git" % slug
    except Refused:
        repository = ""
    return {"id": spec.get("vault") or "", "repository": repository, "protected": "main",
            "targets": {"preview": {"vercel_org_id": "", "vercel_project_id": "", "supabase_project_ref": ""},
                        "production": {"vercel_org_id": "", "vercel_project_id": "", "supabase_project_ref": "",
                                       "protected": True}},
            "keys": {"vercel": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"}},
            "approve": "none"}


def main(argv):
    if argv[:1] == ["--via"] and len(argv) == 2:
        return 0 if has_via(argv[1]) else 1
    if argv[:1] == ["--url"]:
        found = result_of(sys.stdin.read()) or {}
        if found.get("url") and found.get("ok"):
            print(found["url"])
        return 0
    if argv[:1] == ["--way"] and len(argv) >= 3:
        spec = secrets_spec(argv[1])
        if spec is None:
            return 1
        try:
            print(way_for(spec, load_table(), envs.config(argv[1]), argv[2], argv[3:])[0])
        except Refused as e:
            say(str(e), e.help)
            return REFUSED
        return 0
    if argv[:1] == ["--doctor"] and len(argv) == 2:
        for level, text, todo in doctor(argv[1]):
            print("%s\t%s\t%s" % (level, text, todo))
        return 0
    if argv[:1] == ["--policy"] and len(argv) == 2:
        print(json.dumps(policy_skeleton(argv[1]), indent=2))
        return 0
    if len(argv) < 2 or argv[0].startswith("-"):
        sys.stderr.write("usage: secret_ops.py <repo> <operation> [arguments]\n"
                         "       secret_ops.py --via|--doctor|--policy <repo>\n"
                         "       secret_ops.py --way <repo> <operation> [arguments]\n"
                         "       secret_ops.py --url < output\n")
        return 2
    return run(argv[0], argv[1], argv[2:])[0]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
