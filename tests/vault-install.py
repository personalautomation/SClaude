#!/usr/bin/env python3
# vault-admin (vault/vault_admin.py) in a temporary root, with a Host that
# records what it was asked in place of the machine: the sudoers and
# authorized_keys texts against the path the vault runs under, the user made
# on Linux and on macOS (SCLAUDE_OS), sudo refused on WSL, with passwordless
# sudo and with the docker group, the unsafe-machine confirmation recorded
# and reported, a release verified with a real ssh-keygen signature (a bad
# one, an older version and another archive of the installed version
# refused), a development install, products, callers and keys (what they
# print escaped, an import's file swapped at the question), the TPM seal's
# commands, a sealed store that did not open never sealed over, and the
# tools fetched in an environment of root's own.

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAULT_DIR = os.path.join(ROOT_DIR, "vault")
sys.path.insert(0, VAULT_DIR)
import vault  # noqa: E402
import vault_admin as admin  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

UID = os.getuid()
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"


class FakeHost(admin.Host):
    """The machine, answered from rules; every command kept."""

    def __init__(self, rules=(), users=(), files=None, exists=(), typed=(), real=()):
        self.calls, self.rules = [], list(rules)
        self.users, self.files, self.present = set(users), dict(files or {}), set(exists)
        self.typed, self.real = list(typed), set(real)
        self.owners, self.envs = {}, []

    def run(self, argv, stdin=None, env=None):
        self.calls.append((argv, stdin))
        self.envs.append(env)
        if argv[0] in self.real:
            return admin.Host.run(self, argv, stdin, env)
        for test, answer in self.rules:
            if test(argv):
                return answer
        return 0, ""

    def chown(self, path, user, group=None):
        self.owners[path] = (user, group or user)

    def user_exists(self, name):
        return name in self.users

    def exists(self, path):
        return path in self.present

    def read(self, path):
        return self.files.get(path, "")

    def getpass(self, prompt):
        if not self.typed:
            raise admin.NoTerminal()
        return self.typed.pop(0)

    def tpm(self, command):
        self.calls.append((["tpm", command], None))
        return bytes.fromhex("80010000000a00000000")

    def ask(self, prompt):
        return self.typed.pop(0)

    def program(self, name):
        return "/usr/bin/" + name

    def argvs(self, name):
        return [a for a, _ in self.calls if a[0] in (name, "/usr/bin/" + name)]


ROOTS = []


def fresh():
    root = tempfile.mkdtemp(prefix="vault-admin-bench-")
    ROOTS.append(root)
    return root, vault.Paths(root)


def admin_run(argv, root, host, environ=None):
    out = io.StringIO()
    code = admin.main(argv, root=root, host=host, environ=environ or {"SCLAUDE_OS": "linux"}, out=out)
    return code, out.getvalue()


def vault_status(root, paths, caller="alice"):
    out = io.BytesIO()
    code = vault.main(["demo", "status"], root=root, environ={"SUDO_USER": caller}, stdin=io.BytesIO(b""),
                      stdout=out, stderr=io.BytesIO(), runner=lambda *a: 0, owner=UID, programs=[paths.current])
    return code, out.getvalue().decode()


TMP = tempfile.mkdtemp(prefix="vault-admin-files-")
SIGNER_PUB = os.path.join(TMP, "signer.pub")
with open(SIGNER_PUB, "w") as fh:
    fh.write(KEY + " maintainer\n")
WSL = {"/proc/sys/kernel/osrelease": "6.6.0-microsoft-standard-WSL2"}

# --- the texts ------------------------------------------------------------------
text = admin.sudoers_text("dev")
check("sudoers: the vault as its user, no password",
      "dev ALL=(sclaude-vault) NOPASSWD: /opt/sclaude-vault/current/bin/vault" in text.splitlines(), True)
check("sudoers: vault-admin as root, asked every time",
      ["Defaults!/opt/sclaude-vault/current/bin/vault-admin timestamp_timeout=0",
       "dev ALL=(root) /opt/sclaude-vault/current/bin/vault-admin"], text.splitlines()[2:])
check_true("sudoers: the path is the one the vault runs under", admin.BIN == os.path.join(
    "/opt/sclaude-vault/current", "bin") and vault.Paths("/").current == "/opt/sclaude-vault/current")
for bad in ("dev ALL", "root\nx", "Dev"):
    try:
        admin.sudoers_text(bad)
        check_true("sudoers: refused user %r" % bad, False)
    except admin.AdminError:
        check_true("sudoers: refused user %r" % bad, True)
check("authorized_keys: forced command, restrict, the comment dropped", admin.authorized_keys_line("laptop", KEY + " me@x"),
      'command="/opt/sclaude-vault/current/bin/vault --caller laptop",restrict ' + KEY)
for caller, key, why in [("laptop", 'command="sh" ' + KEY, "options in the key"),
                         ("laptop", KEY + "\n" + KEY, "two lines"),
                         ('a" b', KEY, "a quote in the name"), ("laptop", "not a key", "not a key")]:
    try:
        admin.authorized_keys_line(caller, key)
        check_true("authorized_keys refused: " + why, False)
    except admin.AdminError:
        check_true("authorized_keys refused: " + why, True)
linux = admin.user_commands("linux")
check_true("user on Linux: a system user with the shell sshd runs a forced command through, no password",
           linux[0][0] == "useradd" and "--system" in linux[0] and linux[0][linux[0].index("--shell") + 1] == "/bin/sh"
           and linux[0][linux[0].index("--password") + 1] == "*")
mac = admin.user_commands("macos", uid=321)
check_true("user on macOS: dscl, no password, hidden, /bin/sh for the forced command",
           all(a[0] == "dscl" for a in mac) and ["Password", "*"] == mac[8][-2:] and
           ["IsHidden", "1"] == mac[9][-2:] and mac[5][-2:] == ["UserShell", "/bin/sh"])
SUDO_L = "User dev may run the following commands on host:\n    (ALL : ALL) ALL\n"
OWN = "    (sclaude-vault) NOPASSWD: /opt/sclaude-vault/current/bin/vault\n"
for out, groups, want, why in [(SUDO_L + OWN, "dev adm sudo", 0, "the vault's own rule and a password"),
                               (SUDO_L + "    (root) NOPASSWD: /usr/bin/apt\n", "dev", 1, "one command without a password"),
                               (SUDO_L + OWN.replace("/vault\n", "/vault, /bin/sh\n"), "dev", 1, "a command beside the vault's"),
                               (SUDO_L + "    (ALL) NOPASSWD: ALL\n", "dev", 1, "NOPASSWD: ALL"),
                               ("Matching Defaults entries:\n    !authenticate\n" + SUDO_L, "dev", 1, "!authenticate"),
                               (SUDO_L, "dev lxd", 1, "the lxd group"), (SUDO_L, "dev incus-admin", 1, "the incus group"),
                               (SUDO_L, "dev libvirt", 1, "the libvirt group"), (SUDO_L, "dev disk", 1, "the disk group")]:
    found = admin.machine_hazards(FakeHost([(lambda a: a[:2] == ["sudo", "-n"], (0, out)),
                                            (lambda a: a[0] == "id", (0, groups))]), "dev", "linux")
    check("hazards: %s" % why, len(found), want)

# --- init ---------------------------------------------------------------------
root, P = fresh()
host = FakeHost(files=WSL)
code, out = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "dev"], root, host)
check_true("init on WSL: sudo refused", code == 3 and "WSL" in out, out)
check("init on WSL: nothing written", os.path.exists(P.etc), False)
for rules, why in [([(lambda a: a[:2] == ["sudo", "-n"], (0, "    (ALL : ALL) NOPASSWD: ALL"))], "passwordless sudo"),
                   ([(lambda a: a[0] == "id", (0, "dev adm docker"))], "the docker group")]:
    root, P = fresh()
    code, out = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "dev"], root, FakeHost(rules))
    check_true("init refused: " + why, code == 3 and not os.path.exists(P.etc), out)
root, P = fresh()
code, out = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "dev", "--unsafe-machine"], root,
                      FakeHost(files=WSL, typed=["yes"]))
check("init --unsafe-machine: a wrong phrase refused", (code, os.path.exists(P.etc)), (3, False))

root, P = fresh()
host = FakeHost(files=WSL, typed=[admin.UNSAFE_PHRASE])
code, out = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "dev", "--unsafe-machine",
                       "--checkout", "/home/dev/sclaude"], root, host)
check("init --unsafe-machine confirmed: done", code, 0)
# The signing key's own fingerprint, as ssh-keygen says it for the key file.
signer_fp = subprocess.run(["ssh-keygen", "-lf", SIGNER_PUB], capture_output=True, text=True).stdout.split()[1] \
    if shutil.which("ssh-keygen") else admin.fingerprint(KEY)
check_true("init: the signing key's fingerprint shown", "pinned: %s ssh-ed25519" % signer_fp in out, out)
check("init: the user made on Linux", host.argvs("useradd")[0][-1:], ["sclaude-vault"])
visudo = host.argvs("visudo")
sudoers = os.path.join(root, "etc", "sudoers.d", "sclaude-vault")
check_true("init: visudo -cf checked the rule before it was placed",
           visudo and visudo[0][1] == "-cf" and visudo[0][2].endswith(".new"))
with open(sudoers) as fh:
    check("init: the sudoers file is the text", fh.read(), admin.sudoers_text("dev"))
check("init: sudoers 0440", oct(os.stat(sudoers).st_mode & 0o777), "0o440")
check("init: the sudo user is a caller", vault.read_json(P.callers)["dev"], {"products": ["*"]})
with open(P.allowed_signers) as fh:
    check("init: the signer pinned", fh.read(), 'sclaude-release namespaces="sclaude-vault" %s\n' % KEY)
check("init: integrity warn with the checkout", vault.read_json(P.integrity)["checkouts"], {"dev": "/home/dev/sclaude"})
check_true("init: the unsafe machine recorded", vault.read_json(P.machine)["unsafe"])
check("init: the store the vault user's, 0700", oct(os.stat(P.var).st_mode & 0o777), "0o700")
UNSAFE_ROOT, UNSAFE_P = root, P

root, P = fresh()
host = FakeHost(rules=[(lambda a: a[0] == "visudo", (1, "parse error"))])
code, out = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "dev"], root, host)
check_true("init: visudo's refusal stops it, no rule left",
           code == 3 and not os.path.exists(os.path.join(root, "etc", "sudoers.d", "sclaude-vault")), out)
root, P = fresh()
host = FakeHost()
code, out = admin_run(["init", "--signer", SIGNER_PUB], root, host, environ={"SCLAUDE_OS": "macos"})
check("init on macOS (ssh only): done", code, 0)
check_true("init on macOS: the user made with dscl, no useradd",
           host.argvs("dscl") and not host.argvs("useradd") and not host.argvs("visudo"))

# --- install --------------------------------------------------------------------
def release(version="0.1.0", extra=None, drop=(), tree=VAULT_DIR):
    """A release archive of vault/ (or a copy of it), as a tar.gz; `extra` adds members."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name in admin.NEEDED:
            if name in drop:
                continue
            with open(os.path.join(tree, name), "rb") as fh:
                data = fh.read()
            if name == "vault.py":
                data = re.sub(rb'(?m)^VERSION = "[^"]*"', b'VERSION = "%s"' % version.encode(), data)
            i = tarfile.TarInfo(name)
            i.size, i.mode = len(data), 0o755 if name.startswith("bin/") else 0o644
            tf.addfile(i, io.BytesIO(data))
        for name, data in (extra or {}).items():
            i = tarfile.TarInfo(name)
            i.size = len(data)
            tf.addfile(i, io.BytesIO(data))
    path = os.path.join(TMP, "release-%s-%d.tar.gz" % (version, len(os.listdir(TMP))))
    with open(path, "wb") as fh:
        fh.write(buf.getvalue())
    return path


have_keygen = shutil.which("ssh-keygen") is not None
root, P = fresh()
code, _ = admin_run(["init", "--signer", SIGNER_PUB], root, FakeHost())
if have_keygen:
    key = os.path.join(TMP, "release_key")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "bench", "-f", key], check=True)
    with open(key + ".pub") as fh:
        signer = fh.read()
    with open(P.allowed_signers, "w") as fh:
        fh.write(admin.allowed_signers_line(signer))

    def signed(path, namespace=admin.NAMESPACE):
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", key, "-n", namespace, path], check=True,
                       capture_output=True)
        return path + ".sig"

    real = FakeHost(real={"ssh-keygen"})
    good = release("0.2.0")
    code, out = admin_run(["install", good, signed(good)], root, real)
    check("install: a signed release", code, 0)
    check("install: current moved", os.readlink(P.current), "0.2.0")
    rec = vault.read_json(P.install)
    check("install: recorded signed", (rec["version"], rec["unsigned"]), ("0.2.0", False))
    verify = [a for a, s in real.calls if a[:3] == ["ssh-keygen", "-Y", "verify"]][0]
    check("install: verified against the pinned key, the namespace and the signer",
          verify[3:9], ["-f", P.allowed_signers, "-I", admin.SIGNER, "-n", admin.NAMESPACE])
    check("install: the archive's sha256 recorded", rec.get("sha256"), hashlib.sha256(open(good, "rb").read()).hexdigest())
    code, out = admin_run(["install", good, good + ".sig"], root, real)
    check_true("install: the same archive again is taken (a sealed store is put back so)",
               code == 0 and os.readlink(P.current) == "0.2.0", out)
    rebuilt = release("0.2.0", extra={"NOTE": b"another build of the same version"})
    code, out = admin_run(["install", rebuilt, signed(rebuilt)], root, real)
    check_true("install: another archive of the installed version refused",
               code == 3 and "not the one installed" in out and not os.path.exists(os.path.join(P.current, "NOTE")), out)
    tampered = release("0.3.0")
    sig = signed(tampered)
    with open(tampered, "ab") as fh:
        fh.write(b"\0tampered")
    code, out = admin_run(["install", tampered, sig], root, real)
    check_true("install: a tampered archive refused", code == 3 and os.readlink(P.current) == "0.2.0", out)
    other_ns = release("0.3.0")
    code, out = admin_run(["install", other_ns, signed(other_ns, "file")], root, real)
    check("install: a signature in another namespace refused", code, 3)
    older = release("0.1.5")
    code, out = admin_run(["install", older, signed(older)], root, real)
    check_true("install: an older version refused", code == 3 and "older" in out and os.readlink(P.current) == "0.2.0", out)
    evil = release("0.4.0", extra={"../escape": b"x"})
    code, out = admin_run(["install", evil, signed(evil)], root, real)
    check_true("install: a release with a path out refused", code == 3 and not os.path.exists(os.path.join(P.opt, "..", "escape")))
    lacking = release("0.4.0", drop=("operations.json",))
    code, out = admin_run(["install", lacking, signed(lacking)], root, real)
    check_true("install: a release missing a file refused", code == 3 and "operations.json" in out, out)
    tooled = release("0.4.0", extra={"tools/supabase": b"binary"})
    code, out = admin_run(["install", tooled, signed(tooled)], root, real)
    check_true("install: a tool tools.lock does not pin refused", code == 3 and "supabase" in out, out)
    check("install: nothing left half-unpacked", [n for n in os.listdir(P.opt) if n.startswith(".")], [])
else:
    print("note: ssh-keygen is not installed; the real signature checks are skipped")
host = FakeHost(rules=[(lambda a: a[:2] == ["ssh-keygen", "-Y"], (255, "Could not verify signature."))])
before = os.path.realpath(P.current) if os.path.exists(P.current) else None
code, out = admin_run(["install", release("0.9.0"), os.path.join(TMP, "x.sig")], root, host)
check_true("install: a bad signature refused", code == 3 and "does not verify" in out, out)
check("install: a bad signature changes nothing",
      os.path.realpath(P.current) if os.path.exists(P.current) else None, before)
check("install: the archive goes to ssh-keygen on stdin", host.calls[-1][1][:2], b"\x1f\x8b")

root, P = fresh()
code, _ = admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "alice"], root, FakeHost())
code, out = admin_run(["install", "--unsigned", VAULT_DIR], root, FakeHost(typed=["no"]))
check("install --unsigned: a wrong phrase refused", (code, os.path.exists(P.current)), (3, False))
code, out = admin_run(["install", "--unsigned", VAULT_DIR], root, FakeHost(typed=[admin.UNSIGNED_PHRASE]))
check("install --unsigned: done", code, 0)
check("install --unsigned: a dev version", os.readlink(P.current), vault.VERSION + "-dev")
check("install --unsigned: recorded", vault.read_json(P.install)["unsigned"], True)
check_true("install --unsigned: the plan left out", not os.path.exists(os.path.join(P.current, "PLAN.md")))
check("install: the entry points executable", os.access(os.path.join(P.current, "bin", "vault"), os.X_OK), True)
copy = os.path.join(TMP, "tree")
shutil.copytree(VAULT_DIR, copy, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".gitignore"))
out = io.StringIO()
admin.check_tools(copy, True, out)
check("check_tools: the release's own inputs and pins taken", out.getvalue(), "")
with open(os.path.join(copy, admin.TOOL_INPUTS[1]), "a") as fh:
    fh.write("\n")
for signed in (True, False):
    out = io.StringIO()
    try:
        admin.check_tools(copy, signed, out)
        said = out.getvalue()
    except admin.AdminError as e:
        said = "refused: %s" % e
    check_true("check_tools: a lockfile tools.lock does not pin %s" % ("refused" if signed else "warned of"),
               said.startswith("refused" if signed else "warning") and "package-lock.json" in said, said)
shutil.rmtree(copy)

# --- products, callers, keys ------------------------------------------------------
policy = {"id": "demo", "repository": "https://example.invalid/demo.git", "protected": "main",
          "targets": {"preview": {"vercel_org_id": "o", "vercel_project_id": "p"},
                      "production": {"vercel_org_id": "o", "vercel_project_id": "p", "protected": True}},
          "keys": {"vercel": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"},
                   "supabase": {"service": "supabase", "rights": "read", "var": "SB"}}}
pfile = os.path.join(TMP, "policy.json")
with open(pfile, "w") as fh:
    json.dump(policy, fh)
code, out = admin_run(["add", pfile], root, FakeHost(typed=["no"]))
check_true("add: not confirmed, nothing installed",
           code == 3 and not os.path.exists(os.path.join(P.products, "demo.json")) and
           not os.path.exists(os.path.join(P.store, "demo.env")), out)
host = FakeHost(typed=[admin.CONFIRM, "typed-vercel-value-1", ""])
code, out = admin_run(["add", pfile], root, host)
check("add: done", code, 0)
check_true("add: the policy shown before it is installed",
           "repository: https://example.invalid/demo.git" in out and "protected branch: main" in out and
           "target production (PROTECTED)" in out and "target preview:" in out and
           "key vercel: vercel, rights write, scope every target, never handed over" in out and
           "key supabase: supabase, rights read" in out, out)
check_true("add: one Vercel project, no note of two", "different Vercel projects" not in out, out)
two = json.loads(json.dumps(policy))
two["targets"]["production"]["vercel_project_id"] = "q"
with open(os.path.join(TMP, "two.json"), "w") as fh:
    json.dump(two, fh)
code, out = admin_run(["add", os.path.join(TMP, "two.json")], root, FakeHost(typed=["no"]))
check_true("add: two Vercel projects said before the question", "different Vercel projects" in out, out)
store = os.path.join(P.store, "demo.env")
with open(store) as fh:
    check("add: the typed value in the store, the empty one left out", vault.parse_env(fh.read()),
          {"VERCEL_TOKEN": "typed-vercel-value-1"})
check("add: the store 0600", oct(os.stat(store).st_mode & 0o777), "0o600")
check_true("add: no value in any command", not any("typed-vercel" in " ".join(a) for a, _ in host.calls))
code, out = admin_run(["add", pfile], root, FakeHost(typed=[admin.CONFIRM]))
check_true("add without a terminal for the values: the policy installed, the keys named with the commands "
           "that enter them, no traceback", code == 0 and "vercel, supabase were not typed" in out and
           "vault-admin set-key demo <key>" in out and "vault-admin import demo" in out, out)
with open(store) as fh:
    check("add without a terminal: the keys already held are kept", vault.parse_env(fh.read()),
          {"VERCEL_TOKEN": "typed-vercel-value-1"})
code, out = admin_run(["set-key", "demo", "vercel"], root, FakeHost())
check_true("set-key without a terminal: refused in words", code == 3 and "no terminal" in out, out)
# The real getpass, in a process with no controlling terminal and stdin closed.
probe = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import vault_admin as a\n"
                        "try:\n    a.Host().getpass('v: ')\nexcept a.NoTerminal:\n    print('no terminal')" % VAULT_DIR],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, start_new_session=True)
check("getpass without a terminal: NoTerminal, not a traceback", (probe.stdout.strip(), probe.stderr), ("no terminal", ""))
with open(pfile, "w") as fh:
    json.dump({**policy, "approve": "always"}, fh)
code, out = admin_run(["add", pfile], root, FakeHost())
check("add: a bad policy refused", code, 3)
with open(pfile, "w") as fh:
    json.dump({**policy, "repository": "https://user:token@example.invalid/demo.git"}, fh)
code, out = admin_run(["add", pfile], root, FakeHost())
check_true("add: a repository with a token refused", code == 3 and "token" in out, out)
with open(pfile, "w") as fh:
    json.dump({**policy, "keys": {"vercel\x1b[1A\x1b[2Kkey supabase": {"service": "vercel", "rights": "read",
                                                                     "var": "VERCEL_TOKEN"}}}, fh)
code, out = admin_run(["add", pfile], root, FakeHost(typed=[admin.CONFIRM]))
check_true("add: a key name with an escape sequence refused, nothing raw reaches the terminal",
           code == 3 and "\x1b" not in out and "\x1b" not in open(os.path.join(P.products, "demo.json")).read(),
           repr(out))
check("shown: an escape goes out as its escape", admin.shown("a\x1b[2Kb\u202ec"), "a\\x1b[2Kb\\u202ec")
code, text = vault_status(root, P)
check_true("status after add: a development install said", code == 0 and "UNSIGNED" in text, text)
check_true("status after add: the key without a value said", "NO VALUE" in text and "typed-vercel" not in text, text)

kfile = os.path.join(TMP, "laptop.pub")
with open(kfile, "w") as fh:
    fh.write(KEY + " laptop\n")
code, out = admin_run(["add-caller", "laptop", kfile, "--products", "demo,\x1b[1Aevery product"], root,
                      FakeHost(typed=[admin.CONFIRM]))
check_true("add-caller: a product that is no id refused before anything is shown, escaped",
           code == 3 and "\x1b" not in out and "Caller" not in out, repr(out))
code, out = admin_run(["add-caller", "laptop", kfile, "--products", "demo"], root, FakeHost(typed=["n"]))
check_true("add-caller: not confirmed, no line written",
           code == 3 and not os.path.exists(os.path.join(P.var, ".ssh", "authorized_keys")), out)
code, out = admin_run(["add-caller", "laptop", kfile, "--products", "demo"], root, FakeHost(typed=[admin.CONFIRM]))
want_fp = subprocess.run(["ssh-keygen", "-lf", kfile], capture_output=True, text=True).stdout.split()[1] \
    if have_keygen else admin.fingerprint(KEY)
check_true("add-caller: the name, the key's fingerprint and the products shown",
           "Caller laptop" in out and want_fp in out and "products: demo" in out, out)
code, _ = admin_run(["add-caller", "laptop", kfile, "--products", "demo"], root, FakeHost(typed=[admin.CONFIRM]))
with open(os.path.join(P.var, ".ssh", "authorized_keys")) as fh:
    check("add-caller: one line per caller, written again", fh.read().splitlines(),
          [admin.authorized_keys_line("laptop", KEY)])
check("add-caller: its products", vault.read_json(P.callers)["laptop"], {"products": ["demo"]})

secrets_file = os.path.join(TMP, "old.env")
with open(secrets_file, "w") as fh:
    fh.write("SB=imported-sb-value\nOTHER=x\n")
code, out = admin_run(["import", "demo", secrets_file], root, FakeHost(typed=["no"]))
check_true("import: not confirmed, the file left and nothing taken",
           code == 3 and os.path.exists(secrets_file) and "SB" not in vault.parse_env(open(store).read()), out)
code, out = admin_run(["import", "demo", secrets_file], root, FakeHost(typed=[admin.CONFIRM]))
check("import: done", code, 0)
check_true("import: which variable goes to which product and key shown, never a value",
           "Into demo" in out and "SB (the key supabase)" in out and "imported-sb-value" not in out, out)
check("import: the file removed", os.path.exists(secrets_file), False)
check_true("import: rotate every key, the untaken said", "Rotate" in out and "OTHER" in out, out)
with open(store) as fh:
    check("import: merged into the store", vault.parse_env(fh.read()),
          {"VERCEL_TOKEN": "typed-vercel-value-1", "SB": "imported-sb-value"})
# The directory swapped for a link while the question waits: root removes
# nothing through the link, and reads only what it opened before.
inbox, decoy = os.path.join(TMP, "inbox"), os.path.join(TMP, "decoy")
os.makedirs(inbox)
os.makedirs(decoy)
with open(os.path.join(inbox, "keys.env"), "w") as fh:
    fh.write("SB=imported-sb-value\n")
with open(os.path.join(decoy, "keys.env"), "w") as fh:
    fh.write("not the file\n")


class SwapHost(FakeHost):
    def ask(self, prompt):
        os.rename(inbox, inbox + ".moved")
        os.symlink(decoy, inbox)
        return admin.CONFIRM


code, out = admin_run(["import", "demo", os.path.join(inbox, "keys.env")], root, SwapHost())
check_true("import: a directory swapped while the question waits: the file opened before it is the one read "
           "and removed, nothing through the link", code == 0 and os.path.exists(os.path.join(decoy, "keys.env"))
           and not os.path.exists(os.path.join(inbox + ".moved", "keys.env")), out)
os.remove(inbox)
os.rename(inbox + ".moved", inbox)
with open(os.path.join(inbox, "keys.env"), "w") as fh:
    fh.write("SB=imported-sb-value\n")


class ReplaceHost(FakeHost):
    def ask(self, prompt):
        os.remove(os.path.join(inbox, "keys.env"))
        with open(os.path.join(inbox, "keys.env"), "w") as fh:
            fh.write("another file\n")
        return admin.CONFIRM


code, out = admin_run(["import", "demo", os.path.join(inbox, "keys.env")], root, ReplaceHost())
check_true("import: the file replaced while the question waits is left, and said",
           code == 0 and open(os.path.join(inbox, "keys.env")).read() == "another file\n" and "left" in out, out)
# The directory swapped for a link between resolving the path and opening
# it: the open follows the link, and the check after it refuses.
with open(os.path.join(decoy, "keys.env"), "w") as fh:
    fh.write("SB=decoy-sb-value\n")
resolve = admin.os.path.realpath


def swapped_after_resolving(path):
    real = resolve(path)
    if os.path.isdir(inbox) and not os.path.islink(inbox):
        os.rename(inbox, inbox + ".moved")
        os.symlink(decoy, inbox)
    return real


admin.os.path.realpath = swapped_after_resolving
try:
    code, out = admin_run(["import", "demo", os.path.join(inbox, "keys.env")], root, FakeHost(typed=[admin.CONFIRM]))
finally:
    admin.os.path.realpath = resolve
check_true("import: a directory swapped between resolving and opening it: refused, nothing read or removed",
           code == 3 and "changed while it was opened" in out and os.path.exists(os.path.join(decoy, "keys.env"))
           and "decoy-sb-value" not in open(store).read(), out)
os.remove(inbox)
os.rename(inbox + ".moved", inbox)
code, out = admin_run(["set-key", "demo", "vercel"], root, FakeHost(typed=["new-vercel-value-22"]))
with open(store) as fh:
    check("set-key: the value replaced", (code, vault.parse_env(fh.read())["VERCEL_TOKEN"]), (0, "new-vercel-value-22"))
code, out = admin_run(["set-key", "demo", "nothing"], root, FakeHost(typed=["v"]))
check("set-key: an unknown key refused", code, 3)

# --- a deploy key for a private repository -----------------------------------------
for url, want in [("git@github.com:o/r.git", ("github.com", None)), ("ssh://git@git.example:2222/o/r.git",
                                                                     ("git.example", "2222")),
                  ("ssh://github.com/o/r.git", ("github.com", None)), ("https://github.com/o/r.git", None),
                  ("-oProxyCommand=x:y", None)]:
    check("ssh address of %s" % url, admin.ssh_address(url), want)
code, out = admin_run(["deploy-key", "demo"], root, FakeHost())
check_true("deploy-key: refused for an https repository", code == 3 and "ssh address" in out, out)
with open(pfile, "w") as fh:
    json.dump({**policy, "id": "priv", "repository": "ssh://git@git.example:2222/o/priv.git"}, fh)
code, out = admin_run(["add", pfile], root, FakeHost(typed=[admin.CONFIRM, "", ""]))
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
scan = (lambda a: a[0] == "ssh-keyscan", (0, "# git.example:2222 SSH-2.0\n[git.example]:2222 %s\n" % HOST_KEY))


def keygen(argv, stdin=None):
    with open(argv[-1], "w") as fh:
        fh.write("PRIVATE\n")
    with open(argv[-1] + ".pub", "w") as fh:
        fh.write(KEY + " sclaude-vault priv\n")
    return 0, ""


class KeyHost(FakeHost):
    def run(self, argv, stdin=None, env=None):
        if argv[0] == "ssh-keygen":
            self.calls.append((argv, stdin))
            return keygen(argv)
        return FakeHost.run(self, argv, stdin, env)


host = KeyHost(rules=[scan])
code, out = admin_run(["deploy-key", "priv"], root, host)
key = os.path.join(P.deploy_keys, "priv")
check("deploy-key: done", code, 0)
check("deploy-key: an ed25519 key without a passphrase, made where the vault reads it",
      host.argvs("ssh-keygen")[0][:6] + host.argvs("ssh-keygen")[0][-2:],
      ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key])
check("deploy-key: root's, readable by the vault's group alone",
      (oct(os.stat(key).st_mode & 0o777), oct(os.stat(P.deploy_keys).st_mode & 0o777), host.owners.get(key),
       host.owners.get(P.deploy_keys)),
      ("0o640", "0o750", ("root", admin.VAULT_USER), ("root", admin.VAULT_USER)))
check("deploy-key: the host key scanned on its port", host.argvs("ssh-keyscan"), [["ssh-keyscan", "-p", "2222", "git.example"]])
with open(key + ".known_hosts") as fh:
    check("deploy-key: the host key pinned, the comment left out", fh.read(), "[git.example]:2222 %s\n" % HOST_KEY)
check_true("deploy-key: the public key and what to do with it said, the host key's fingerprint shown",
           KEY in out and "read-only" in out and "deploy key" in out and admin.fingerprint(HOST_KEY) in out, out)
host = KeyHost(rules=[(lambda a: a[0] == "ssh-keyscan", (0, "[git.example]:2222 ssh-ed25519 OTHERKEY\n"))])
code, out = admin_run(["deploy-key", "priv"], root, host)
with open(key + ".known_hosts") as fh:
    check("deploy-key again: the key and the pin kept, nothing scanned",
          (code, host.argvs("ssh-keygen"), host.argvs("ssh-keyscan"), HOST_KEY in fh.read()), (0, [], [], True))

# --- the TPM seal ---------------------------------------------------------------
for env, host, why in [({"SCLAUDE_OS": "linux"}, FakeHost(files=WSL, exists={"/dev/tpmrm0"}), "WSL"),
                       ({"SCLAUDE_OS": "macos"}, FakeHost(exists={"/dev/tpmrm0"}), "macOS"),
                       ({"SCLAUDE_OS": "linux"}, FakeHost(), "no TPM")]:
    code, out = admin_run(["seal"], root, host, environ=env)
    check_true("seal refused: " + why, code == 3 and not host.argvs("systemd-creds")[1:], out)
host = FakeHost(exists={"/dev/tpmrm0"})
code, out = admin_run(["seal"], root, host)
check("seal: done", code, 0)
enc = [(a, s) for a, s in host.calls if a[:2] == ["systemd-creds", "encrypt"]][0]
word = admin.measurement(P)
pycache = os.path.join(os.path.realpath(P.current), "__pycache__")
os.makedirs(pycache)
with open(os.path.join(pycache, "vault.cpython-312.pyc"), "wb") as fh:
    fh.write(b"bytecode root wrote after the seal")
check("seal: the measurement does not change when Python writes its bytecode", admin.measurement(P), word)
shutil.rmtree(pycache)
check_true("seal: host key and TPM, bound to the values PCR 7 and 23 hold, no predicted value",
           "--with-key=host+tpm2" in enc[0] and "--tpm2-pcrs=7+23" in enc[0] and
           not any("sha256=" in w for w in enc[0]))


def tpm_steps(calls):
    """The TPM commands and the commands run, in order, read back from the bytes."""
    steps = []
    for argv, _ in calls:
        if argv[0] != "tpm":
            steps.append(" ".join(argv[:2]))
            continue
        cmd = argv[1]
        code, pcr = int.from_bytes(cmd[6:10], "big"), int.from_bytes(cmd[10:14], "big")
        if code == 0x13D:
            steps.append("reset %d" % pcr)
        else:
            digest = cmd[-32:].hex()
            named = {hashlib.sha256(word.encode()).hexdigest(): "measurement",
                     hashlib.sha256(admin.CLOSING_WORD.encode()).hexdigest(): "closing word"}
            steps.append("extend %d %s" % (pcr, named.get(digest, digest)))
    return steps


check("seal: reset PCR 23, extend it with the measurement, encrypt, close it",
      [x for x in tpm_steps(host.calls) if not x.startswith(("systemd-creds has", "systemctl"))],
      ["reset 23", "extend 23 measurement", "systemd-creds encrypt", "extend 23 closing word"])
check("seal: the store goes in on stdin", json.loads(enc[1])["demo"]["SB"], "imported-sb-value")
# TPM2_PCR_Extend and TPM2_PCR_Reset as the TPM 2.0 Library's Part 3 lays them
# out: tag TPM_ST_SESSIONS, size, command code, the PCR's handle, the empty
# password session TPM_RS_PW, then one sha256 digest.
pw = "00000009" + "40000009" + "0000" + "00" + "0000"
check("TPM: PCR_Extend's bytes", admin.extend_command(23, "w").hex(),
      "8002" + "00000041" + "00000182" + "00000017" + pw + "00000001" + "000b" + hashlib.sha256(b"w").hexdigest())
check("TPM: PCR_Reset's bytes", admin.tpm_command(admin.TPM_CC_PCR_RESET, 23).hex(),
      "8002" + "0000001b" + "0000013d" + "00000017" + pw)
check("seal: the plain store left the disk", os.path.exists(P.store), False)
check("seal: the unit enabled", host.argvs("systemctl"), [["systemctl", "enable", admin.UNIT]])
check_true("seal: the unit runs unseal", "vault-admin unseal" in open(os.path.join(root, "etc", "systemd", "system",
                                                                                 admin.UNIT)).read())
code, text = vault_status(root, P)
check_true("status: sealed, read from where the boot opened it", code == 0 and "sealed" in text and "held" in text, text)
code, out = admin_run(["set-key", "demo", "supabase"], root, FakeHost(typed=["sb-after-seal-1"]))
check_true("set-key on a sealed store: sealed again", code == 0, out)
shutil.rmtree(P.opened)
code, text = vault_status(root, P)
check_true("status: a sealed store not opened at boot is said", code == 3 and "sealed" in text, text)
check_true("status: a sealed store not opened says why and what to do",
           "did not open at boot" in text and "sealed to vault %s-dev" % vault.VERSION in text and "seal --discard" in text
           and "Secure Boot state changed" in text, text)
with open(os.path.join(TMP, "sealed.env"), "w") as fh:
    fh.write("SB=over-the-seal\n")


def policies_written():
    return {n: os.stat(os.path.join(P.products, n)).st_mtime_ns for n in os.listdir(P.products)}


installed_policies = policies_written()
for argv, typed in ((["set-key", "demo", "vercel"], ["v-over-the-seal"]), (["add", pfile], [admin.CONFIRM, "v", "w"]),
                    (["import", "demo", os.path.join(TMP, "sealed.env")], [admin.CONFIRM])):
    host = FakeHost(typed=typed, exists={"/dev/tpmrm0"})
    code, out = admin_run(argv, root, host)
    check_true("%s on a sealed store that did not open: refused, nothing sealed over the keys" % argv[0],
               code == 3 and "did not open" in out and "sealed to vault %s-dev" % vault.VERSION in out
               and not host.argvs("systemd-creds") and not os.path.isdir(P.opened), out)
    check_true("%s on a sealed store that did not open: refused before anything is asked or written" % argv[0],
               host.typed == typed and "Product " not in out and policies_written() == installed_policies, out)
    check_true("%s on a sealed store that did not open: both ways back said" % argv[0],
               "Secure Boot state changed" in out and "seal --discard" in out, out)
host = FakeHost(rules=[(lambda a: a[:2] == ["systemd-creds", "encrypt"], (0, ""))])
code, out = admin_run(["install", "--unsigned", VAULT_DIR], root, FakeHost(typed=[admin.UNSIGNED_PHRASE]))
check_true("install while the sealed store is not open: not sealed again over the keys, said",
           code == 0 and "did not open" in out and "The store is sealed again" not in out, out)
code, out = admin_run(["seal"], root, FakeHost(exists={"/dev/tpmrm0"}))
check_true("seal while the sealed store is not open: refused", code == 3 and "did not open" in out, out)
host = FakeHost(exists={"/dev/tpmrm0"}, typed=["yes"])
code, out = admin_run(["seal", "--discard"], root, host)
check_true("seal --discard: refused without the phrase typed", code == 3 and not host.argvs("systemd-creds")[1:], out)
host = FakeHost(exists={"/dev/tpmrm0"}, typed=[admin.DISCARD_PHRASE])
code, out = admin_run(["seal", "--discard"], root, host)
enc = [s for a, s in host.calls if a[:2] == ["systemd-creds", "encrypt"]]
check_true("seal --discard with the phrase: a new, empty store sealed and open",
           code == 0 and enc and json.loads(enc[0]) == {} and os.path.isdir(P.opened), out)
code, text = vault_status(root, P)
check_true("status: an open sealed store without a product's keys says they have no value",
           code == 0 and "NO VALUE in the store" in text, text)
word = admin.measurement(P)
host = FakeHost(rules=[(lambda a: a[:2] == ["systemd-creds", "decrypt"], (0, json.dumps({"demo": {"SB": "back"}})))])
code, out = admin_run(["unseal"], root, host)
check("unseal: reset, extend with the measurement, decrypt, close; no systemd-pcrextend",
      tpm_steps(host.calls), ["reset 23", "extend 23 measurement", "systemd-creds decrypt", "extend 23 closing word"])
check_true("unseal: opened onto the tmpfs", os.path.exists(os.path.join(P.opened, "demo.env")))
host = FakeHost(rules=[(lambda a: a[:2] == ["systemd-creds", "decrypt"],
                        (1, "Failed to unseal secret using TPM2: Operation not permitted"))])
code, out = admin_run(["unseal"], root, host)
check_true("unseal: a store that does not open is said, with what to do, and the PCR closed",
           code == 3 and "sealed to vault %s-dev" % vault.VERSION in out and "not permitted" in out and tpm_steps(host.calls)[-1] ==
           "extend 23 closing word", out)
host = FakeHost()
host.tpm = lambda command: bytes.fromhex("80010000000a00000907")
code, out = admin_run(["unseal"], root, host)
check_true("unseal: a TPM that refuses is said, nothing decrypted",
           code == 3 and "TPM refused" in out and not host.argvs("systemd-creds"), out)

# --- the unsafe machine, reported -----------------------------------------------
code, _ = admin_run(["install", "--unsigned", VAULT_DIR], UNSAFE_ROOT, FakeHost(typed=[admin.UNSIGNED_PHRASE]))
with open(pfile, "w") as fh:
    json.dump(policy, fh)
code, _ = admin_run(["add", pfile], UNSAFE_ROOT, FakeHost(typed=[admin.CONFIRM, "v1-value-xyz", "v2-value-xyz"]))
code, text = vault_status(UNSAFE_ROOT, UNSAFE_P, caller="dev")
check_true("status: an unsafe machine said", "protects nothing" in text, text)

# --- tools ------------------------------------------------------------------------
def tarball(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members.items():
            i = tarfile.TarInfo(name)
            i.size, i.mode = len(data), 0o4755
            tf.addfile(i, io.BytesIO(data))
    return buf.getvalue()


SUPA = tarball({"supabase": b"#!/bin/sh\necho supabase\n", "README.md": b"not unpacked"})
SUPA_NAME = "supabase-linux-%s" % admin.ARCH.get(admin.platform.machine().lower(), admin.platform.machine())


def curl_writes(data):
    def test(argv):
        if argv[0] != "curl":
            return False
        with open(argv[argv.index("-o") + 1], "wb") as fh:
            fh.write(data)
        return True
    return test, (0, "")


def npm_installs(native=True):
    def test(argv):
        if argv[:2] != ["/usr/bin/npm", "ci"]:
            return False
        modules = os.path.join(argv[argv.index("--prefix") + 1], "node_modules")
        os.makedirs(os.path.join(modules, "vercel"), exist_ok=True)
        if native:
            exe = os.path.join(modules, "@vercel", "vc-native-linux-x64", "bin", "vercel")
            os.makedirs(os.path.dirname(exe))
            with open(exe, "w") as fh:
                fh.write("#!/bin/sh\necho vercel\n")
            os.chmod(exe, 0o777)
        with open(os.path.join(modules, ".package-lock.json"), "w") as fh:
            fh.write("worded by npm's version")
        return True
    return test, (0, "added 2 packages")


def pin(tree, sha=hashlib.sha256(SUPA).hexdigest(), url=admin.SUPABASE_RELEASES + "v9.9.9/supabase.tar.gz"):
    """The installed tools.lock, with this machine's Supabase line pinning the bench's archive."""
    path = os.path.join(tree, "tools.lock")
    lines = [x for x in open(path).read().splitlines() if not x.startswith("supabase-")]
    with open(path, "w") as fh:
        fh.write("\n".join(lines + ["%s 9.9.9 %s %s" % (SUPA_NAME, sha, url)]) + "\n")


def in_place(name):
    return vault.in_place(P.tools, name)


root, P = fresh()
admin_run(["init", "--signer", SIGNER_PUB, "--sudo", "alice"], root, FakeHost())
admin_run(["add", pfile], root, FakeHost(typed=[admin.CONFIRM, "v1-value-xyz", "v2-value-xyz"]))
host = FakeHost(typed=[admin.UNSIGNED_PHRASE])
code, out = admin_run(["install", "--unsigned", VAULT_DIR], root, host)
check_true("install: the tools tried, a failure there a warning", code == 0 and host.argvs("curl")
           and host.argvs("npm") and "vault-admin tools" in out and not in_place("supabase"), out)
check("install: a release carries the tools' inputs, not the tools",
      sorted(os.path.relpath(os.path.join(t, n), P.current) for t, _, f in os.walk(os.path.join(P.current, "tools"))
             for n in f), sorted(admin.TOOL_INPUTS))
tree = os.path.realpath(P.current)
pin(tree, sha="0" * 64)
host = FakeHost(rules=[curl_writes(SUPA), npm_installs()])
code, out = admin_run(["tools"], root, host)
check_true("tools: an archive that is not the pinned one refused before unpacking",
           code == 3 and "not the one tools.lock pins" in out and not in_place("supabase"), out)
check_true("tools: the other tool goes on regardless", in_place("vercel"), out)
check("tools: nothing left of the download", [n for n in os.listdir(os.path.join(tree, "tools")) if n.startswith(".")], [])
pin(tree, url="https://example.invalid/supabase.tar.gz")
code, out = admin_run(["tools"], root, FakeHost(rules=[curl_writes(SUPA)]))
check_true("tools: a source other than the Supabase CLI's releases refused", code == 3 and "pins no Supabase" in out, out)
pin(tree)
host = FakeHost(rules=[curl_writes(SUPA)])
code, out = admin_run(["tools"], root, host)
check("tools: the pinned archive, curl reading no .curlrc", (code, host.argvs("curl")[0][:11], host.argvs("curl")[0][-1]),
      (0, ["curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "30", "--speed-limit", "1000", "--speed-time", "60"],
       admin.SUPABASE_RELEASES + "v9.9.9/supabase.tar.gz"))
curl_env = host.envs[[a[0] for a, _ in host.calls].index("curl")] or {}
check_true("tools: curl in an environment of its own, HOME an empty directory of root's, removed after",
           set(curl_env) >= {"PATH", "HOME"} and curl_env["HOME"].startswith(os.path.join(tree, "tools"))
           and not os.path.exists(curl_env["HOME"]) and "/usr/bin" in curl_env["PATH"].split(":")
           and os.environ.get("HOME") not in curl_env.values(), curl_env)
supa = os.path.join(P.tools, "supabase")
check("tools: only the supabase binary unpacked, root's, 0755, no setuid",
      (open(supa, "rb").read(), oct(os.stat(supa).st_mode & 0o7777),
       host.owners.get(os.path.join(os.path.dirname(host.argvs("curl")[0][-2]), "supabase"))),
      (b"#!/bin/sh\necho supabase\n", "0o755", ("root", "root")))
check_true("tools: the archive's other files nowhere", not any("README.md" in f for _, _, f in os.walk(tree)))
check_true("tools: vercel kept, not installed again", not host.argvs("npm") and "vercel: in place" in out, out)
check("tools: the vault's self-check takes what was installed", vault.unsafe([P.current], root, owner=UID), [])
code, text = vault_status(root, P)
check_true("status: each tool installed with its pinned version",
           "tool supabase 9.9.9: installed" in text and "tool vercel 68.9.0: installed" in text, text)

# The Vercel CLI: the lockfile checked, npm ci without scripts, the native binary as the tool.
os.remove(os.path.join(P.tools, "vercel"))
shutil.rmtree(os.path.join(tree, "tools", "vercel", "node_modules"))
host = FakeHost(rules=[npm_installs(native=False)])
code, out = admin_run(["tools"], root, host)
check_true("tools: npm without this platform's native binary is a failure, its node_modules gone",
           code == 3 and "runs on this platform" in out and not in_place("vercel")
           and not os.path.exists(os.path.join(tree, "tools", "vercel", "node_modules")), out)
lockfile = os.path.join(tree, admin.TOOL_INPUTS[1])
original = open(lockfile, "rb").read()
with open(lockfile, "ab") as fh:
    fh.write(b"\n")
host = FakeHost(rules=[npm_installs()])
code, out = admin_run(["tools"], root, host)
check_true("tools: a lockfile tools.lock does not pin refused before npm runs",
           code == 3 and not host.argvs("npm") and not in_place("vercel"), out)
with open(lockfile, "wb") as fh:
    fh.write(original)
code, out = admin_run(["tools"], root, host)
npm_env = host.envs[[a[0] for a, _ in host.calls].index("/usr/bin/npm")] or {}
check_true("tools: npm reads no user or global config, and not the caller's HOME",
           npm_env.get("NPM_CONFIG_USERCONFIG", "").startswith(npm_env["HOME"] + "/")
           and npm_env.get("NPM_CONFIG_GLOBALCONFIG", "").startswith(npm_env["HOME"] + "/")
           and npm_env["NPM_CONFIG_USERCONFIG"] != npm_env["NPM_CONFIG_GLOBALCONFIG"]
           and npm_env.get("HOME", "").startswith(os.path.join(tree, "tools")), npm_env)
check("tools: npm ci from the release's lockfile, no scripts", host.argvs("npm")[0],
      ["/usr/bin/npm", "ci", "--prefix", os.path.join(tree, "tools", "vercel"), "--ignore-scripts", "--no-audit",
       "--no-fund"])
link = os.path.join(P.tools, "vercel")
check_true("tools: vercel is the native binary, by a link inside the version",
           code == 0 and in_place("vercel") and os.path.islink(link) and not os.readlink(link).startswith("/")
           and os.path.realpath(link).endswith("vc-native-linux-x64/bin/vercel"), out)
check_true("tools: npm's own note, which differs by its version, is not left in what the seal measures",
           not os.path.exists(os.path.join(tree, "tools", "vercel", "node_modules", ".package-lock.json")))
check("tools: the native binary not writable by others", oct(os.stat(link).st_mode & 0o777), "0o755")
check("tools: the self-check still takes it", vault.unsafe([P.current], root, owner=UID), [])

# The seal measures the installed tools: sealed again once they are in place, and steady after.
admin.mark_sealed(P, admin.measurement(P))
os.makedirs(P.opened, exist_ok=True)
before = admin.measurement(P)
os.remove(os.path.join(P.tools, "vercel"))
shutil.rmtree(os.path.join(tree, "tools", "vercel", "node_modules"))
check_true("seal: the installed tools are inside the measured tree", admin.measurement(P) != before)
host = FakeHost(rules=[npm_installs()])
code, out = admin_run(["tools"], root, host)
after = word = admin.measurement(P)
enc = [a for a in host.argvs("systemd-creds") if a[1] == "encrypt"]
check_true("seal: the tools are measured, and the store sealed again to them",
           code == 0 and after == before and len(enc) == 1
           and "--tpm2-pcrs=7+23" in enc[0] and "extend 23 measurement" in tpm_steps(host.calls), (out, enc))
with open(os.path.join(root, "etc", "systemd", "system", admin.UNIT)) as fh:
    check("sealed again: the boot unit rewritten as this version has it", fh.read(), admin.UNIT_TEXT)
with open(supa, "ab") as fh:
    fh.write(b"# swapped")
check_true("seal: a tool swapped on the disk measures differently", admin.measurement(P) != after)
with open(supa, "wb") as fh:
    fh.write(b"#!/bin/sh\necho supabase\n")
host = FakeHost()
code, out = admin_run(["tools"], root, host)
check_true("tools again: nothing fetched, the measurement steady",
           code == 0 and not host.argvs("curl") and not host.argvs("npm") and admin.measurement(P) == after, out)

# An update fetches its tools before it takes over: one it cannot fetch leaves the version in use as it was.
def link_and_tools():
    return os.readlink(P.current), in_place("supabase"), in_place("vercel"), vault.read_json(P.install)["version"]


stood = link_and_tools()
update = os.path.join(TMP, "update")
with open(release("9.0.0"), "rb") as fh:
    vault.unpack(fh, update)
pin(update)
host = FakeHost(rules=[curl_writes(SUPA)], typed=[admin.UNSIGNED_PHRASE])
code, out = admin_run(["install", "--unsigned", update], root, host)
check_true("update: a tool in use that cannot be fetched stops it, and is named",
           code == 3 and "Nothing was changed" in out and "in use has vercel," in out, out)
check("update: the version in use, its tools and its record untouched", link_and_tools(), stood)
check("update: nothing left of the stopped one", [n for n in os.listdir(P.opt) if n not in (stood[0], "current")], [])
check_true("update: a stopped one seals nothing", not host.argvs("systemd-creds"))
host = FakeHost(rules=[curl_writes(SUPA), npm_installs()], typed=[admin.UNSIGNED_PHRASE])
code, out = admin_run(["install", "--unsigned", update], root, host)
check("update: the new version takes over with its tools in place", (code, link_and_tools()),
      (0, ("9.0.0-dev", True, True, "9.0.0-dev")))
check_true("update: no warning of missing tools", "not all in place" not in out, out)

# The signed release in use installed again is the repair of a changed vault: it goes in without a tool too.
releases = {v: release(v, tree=update) for v in ("9.0.0", "9.1.0")}
SUPABASE, VERCEL = curl_writes(SUPA), npm_installs()
VERIFIED = (lambda a: a[0] == "ssh-keygen", (0, "Good signature"))


def install(version, *rules):
    return admin_run(["install", releases[version], releases[version] + ".sig"], root,
                     FakeHost(rules=[VERIFIED, *rules]))


def leftovers():
    return [n for n in os.listdir(P.opt) if ".old-" in n or ".incoming-" in n]


code, out = install("9.0.0", SUPABASE, VERCEL)
check("repair: the release, with its tools", (code, link_and_tools()), (0, ("9.0.0", True, True, "9.0.0")))
with open(os.path.join(P.current, "vault.py"), "a") as fh:
    fh.write("# changed\n")
code, out = install("9.0.0", SUPABASE)
check_true("repair: goes on without a tool it cannot fetch, with a warning",
           code == 0 and "not all in place" in out and in_place("supabase") and not in_place("vercel"), out)
with open(os.path.join(P.current, "vault.py")) as fh:
    check_true("repair: the changed file is clean again", "# changed" not in fh.read())


@contextlib.contextmanager
def breaking(module, name, where, error):
    """`name` of `module` raising `error` when an argument holds `where`."""
    plain = getattr(module, name)

    def broken(*args, **kw):
        if any(where in str(x) for x in args):
            raise error
        return plain(*args, **kw)
    setattr(module, name, broken)
    try:
        yield
    finally:
        setattr(module, name, plain)


# Stopped on the way, the vault stands with its tools and nothing is left beside it.
with breaking(admin, "reseal", "", admin.AdminError("no TPM")):
    code, out = install("9.0.0", SUPABASE, VERCEL)
check("repair: a reseal that fails", (code, link_and_tools(), leftovers()), (3, ("9.0.0", True, True, "9.0.0"), []))
with breaking(admin.os, "rename", ".incoming-", KeyboardInterrupt()):
    code, out = install("9.0.0", SUPABASE, VERCEL)
check("repair: stopped before the new tree is in place", (code, link_and_tools(), leftovers()),
      (1, ("9.0.0", True, True, "9.0.0"), []))

# An unsigned install may be other code under the version it replaces, so it stops as an update does.
dev = ["install", "--unsigned", update]
admin_run(dev, root, FakeHost(rules=[curl_writes(SUPA), npm_installs()], typed=[admin.UNSIGNED_PHRASE]))
code, out = admin_run(dev, root, FakeHost(rules=[curl_writes(SUPA)], typed=[admin.UNSIGNED_PHRASE]))
check("update: an unsigned one of the same version stops too", (code, link_and_tools()),
      (3, ("9.0.0-dev", True, True, "9.0.0-dev")))

# A sealed store that does not open at boot opens again with the vault it was sealed to: that version, those tools.
NO_TPM = (lambda a: a[:2] == ["systemd-creds", "encrypt"], (1, "no TPM"))
root, P = fresh()
admin_run(["init", "--signer", SIGNER_PUB], root, FakeHost())


def sealed_vault():
    return admin.measurement(P) == vault.read_json(P.sealed_mark)["measurement"]


install("9.0.0", SUPABASE)
admin.write_store(P, FakeHost(), "demo", {"K": "v1"})
code, out = admin_run(["seal"], root, FakeHost(exists={"/dev/tpmrm0"}))
mark = vault.read_json(P.sealed_mark)
check("sealed: to which vault is on record", (code, mark["vault"], mark["tools"], sealed_vault()),
      (0, "9.0.0", ["supabase"], True))
code, out = install("9.1.0", SUPABASE, VERCEL, NO_TPM)
check_true("sealed: an update that cannot seal again says what to do before a reboot",
           code == 3 and os.readlink(P.current) == "9.1.0" and "Do not reboot yet: run vault-admin tools" in out, out)
check("sealed: the record keeps the vault the keys are sealed to", vault.read_json(P.sealed_mark), mark)
shutil.rmtree(P.opened)  # the reboot, at which the store does not open
code, out = install("9.1.0", SUPABASE, VERCEL)
check_true("shut: another version refused, the right one named",
           code == 3 and "nothing was changed" in out and "sealed to vault 9.0.0" in out, out)
code, out = install("9.0.0")
check_true("shut: the version it is sealed to goes in, older and without its tool, and a reboot is not advised",
           code == 0 and os.readlink(P.current) == "9.0.0" and "a reboot will not open it" in out
           and not sealed_vault(), out)
code, out = admin_run(["tools"], root, FakeHost(rules=[SUPABASE, VERCEL]))
check_true("shut: tools fetches the ones it is sealed with alone, and says a reboot opens it",
           code == 0 and in_place("supabase") and not in_place("vercel") and sealed_vault()
           and "This is the vault it is sealed to: reboot" in out, out)
opens = FakeHost(rules=[(lambda a: a[:2] == ["systemd-creds", "decrypt"],
                         (0, json.dumps({"demo": {"K": "v1"}, "other": {"K": "w"}}) + "\na warning on stderr\n"))])
with breaking(admin, "write_product", "other", OSError(28, "No space left on device")):
    code, out = admin_run(["unseal"], root, opens)
check("unseal: a store opened in part is not left open", (code != 0, os.path.exists(P.opened)), (True, False))
stale = dict(mark, vault="8.0.0")
with open(P.sealed_mark, "w") as fh:
    json.dump(stale, fh)
code, out = admin_run(["unseal"], root, opens)
check("shut: open again", (code, sorted(os.listdir(P.opened))), (0, ["demo.env", "other.env"]))
check("unseal: the vault that opened it goes on record", vault.read_json(P.sealed_mark), mark)
try:
    admin.write_store(P, FakeHost(rules=[NO_TPM]), "demo", {"K": "v2"})
except admin.AdminError:
    pass
with open(os.path.join(P.opened, "demo.env")) as fh:
    check_true("set-key: a key that could not be sealed is not in use either", "v1" in fh.read())
code, out = install("9.1.0", SUPABASE, VERCEL)
check("sealed: an update seals to the new vault", (code, vault.read_json(P.sealed_mark)["vault"], sealed_vault()),
      (0, "9.1.0", True))
code, out = install("9.0.0", SUPABASE, VERCEL)
check_true("sealed and open: an older version refused", code == 3 and "older than the installed" in out, out)
shutil.rmtree(P.opened)
code, out = admin_run(["seal"], root, FakeHost())
check_true("shut, the TPM gone: seal refused, the reason and the ways back said",
           code == 3 and "seal --discard" in out and "this machine has no TPM" in out, out)
with open(os.path.join(P.var, "keys.cred"), "w") as fh:
    fh.write("the blob")
code, out = admin_run(["seal", "--discard"], root, FakeHost(typed=[admin.DISCARD_PHRASE]))
admin.write_store(P, FakeHost(), "demo", {"K": "v3"})
check_true("shut, the TPM gone: --discard goes on with a plain store",
           code == 0 and "plain file now" in out and os.listdir(P.store) == ["demo.env"]
           and not os.path.exists(os.path.join(P.var, "keys.cred")), out)
code, out = admin_run(["unseal"], root, opens)
check_true("unseal: a store not sealed to the end stays the plain one",
           code == 3 and "vault uses its plain one" in out and not os.path.exists(P.opened), out)

for d in [TMP] + ROOTS:
    shutil.rmtree(d, ignore_errors=True)
finish()
