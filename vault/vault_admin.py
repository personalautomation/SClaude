#!/usr/bin/python3 -I
# vault-admin: what root does to the vault (vault/PLAN.md, "A — the vault
# program"). Run through sudo, with the person's password every time
# (timestamp_timeout=0 in the sudoers file init writes).
#
#   vault-admin init --signer <public key file> [--sudo <user>] [--checkout <dir>]
#                    [--unsafe-machine]
#   vault-admin install <archive> <signature>
#   vault-admin install --unsigned <dir>
#   vault-admin tools                              the hosting CLIs tools.lock pins
#   vault-admin add <policy.json>                  then each key's value, typed
#   vault-admin add-caller <name> <public key file> [--products <id,id>]
#   vault-admin import <product> <secrets file>
#   vault-admin deploy-key <product>               a read-only key for a private repository
#   vault-admin set-key <product> <key>
#   vault-admin seal [--discard] | unseal
#
# A value is read from the terminal with getpass, never from the command line,
# where every process of the machine can read it.
#
# Every side effect goes through Host, so that the benches run all of it in a
# temporary root without privileges, with a Host that records what it was
# asked.

import argparse
import base64
import contextlib
import getpass
import glob
import hashlib
import io
import json
import os
import platform
import pwd
import re
import secrets
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vault  # noqa: E402

VAULT_USER = "sclaude-vault"
BIN = "/opt/sclaude-vault/current/bin"
SIGNER = "sclaude-release"
NAMESPACE = "sclaude-vault"
SCLAUDE_REPO = "https://github.com/personalautomation/SClaude.git"
UNSAFE_PHRASE = "this vault protects nothing here"
UNSIGNED_PHRASE = "install unsigned"
DISCARD_PHRASE = "discard the sealed keys"
CONFIRM = "yes"
ROOT_GROUPS = vault.ROOT_GROUPS
# The PCR the boot unit extends with the installed vault's measurement: 23,
# the application PCR, which nothing of the boot extends and which locality 0
# may reset ("the TPM seal" below).
MEASURE_PCR = 23
CREDENTIAL = "sclaude-vault-keys"
UNIT = "sclaude-vault-unseal.service"
USER_NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
PUBLIC_KEY = re.compile(r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)|sk-ssh-ed25519@openssh\.com|"
                        r"sk-ecdsa-sha2-nistp256@openssh\.com) ([A-Za-z0-9+/]+={0,3})(?: [^\n]*)?$")
VERSION_LINE = re.compile(r'^VERSION = "(\d+)\.(\d+)\.(\d+)"$', re.M)
# What a release carries for its tools: the inputs they are installed from,
# pinned by tools.lock, and nothing else under tools/. **Coupled** with
# VAULT_TOOL_INPUTS in .github/release.py.
TOOL_INPUTS = ("tools/vercel/package.json", "tools/vercel/package-lock.json")
NEEDED = ("vault.py", "vault_admin.py", "operations.json", "tools.lock", "bin/vault", "bin/vault-admin") + TOOL_INPUTS
SUPABASE_RELEASES = "https://github.com/supabase/cli/releases/download/"
ARCH = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}


class AdminError(Exception):
    pass


class NoTerminal(Exception):
    """No terminal to type a value at."""


class Host:
    """The machine: commands without a shell, owners, the terminal."""

    def run(self, argv, stdin=None, env=None):
        p = subprocess.run(argv, input=stdin, capture_output=True, env=env)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

    def chown(self, path, user, group=None):
        shutil.chown(path, user, group or user)

    def user_exists(self, name):
        try:
            pwd.getpwnam(name)
            return True
        except KeyError:
            return False

    def exists(self, path):
        return os.path.exists(path)

    def read(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""

    def getpass(self, prompt):
        """A value typed at the terminal; NoTerminal where there is none (an
        ssh command without -t, a pipe), rather than getpass reading stdin."""
        try:
            os.close(os.open("/dev/tty", os.O_RDWR))
            return getpass.getpass(prompt)
        except (OSError, EOFError):
            raise NoTerminal()

    def ask(self, prompt):
        try:
            return input(prompt)
        except EOFError:
            return ""

    def tpm(self, command):
        """One command to the TPM through the kernel's resource manager; its
        response."""
        fd = os.open(TPM_DEVICE, os.O_RDWR)
        try:
            os.write(fd, command)
            return os.read(fd, 4096)
        finally:
            os.close(fd)

    def remove(self, name, dir_fd):
        os.remove(name, dir_fd=dir_fd)

    def program(self, name):
        """A program root may run: on root's PATH, and root's all the way
        down, so that running it does not hand root to whoever could edit it."""
        path = shutil.which(name)
        if not path:
            raise AdminError("%s is not installed for root" % name)
        problems = vault.unsafe([path], "/")
        if problems:
            raise AdminError("%s is not root's alone: %s" % (path, problems[0]))
        return path


def os_name(environ):
    """linux or macos: SCLAUDE_OS overrides the system, as in install.sh."""
    named = environ.get("SCLAUDE_OS")
    if named in ("linux", "macos"):
        return named
    return "macos" if platform.system() == "Darwin" else "linux"


# --- the texts the way in is made of ------------------------------------------

def sudoers_text(user, bin_dir=BIN):
    """The sudoers file: the user runs the vault as its own user without a
    password, and vault-admin as root with one, asked every time."""
    if not USER_NAME.match(user):
        raise AdminError("%s is not a user name" % user)
    return ("# Written by vault-admin init; checked with visudo -cf before it was put in place.\n"
            "%(u)s ALL=(%(v)s) NOPASSWD: %(b)s/vault\n"
            "Defaults!%(b)s/vault-admin timestamp_timeout=0\n"
            "%(u)s ALL=(root) %(b)s/vault-admin\n" % {"u": user, "v": VAULT_USER, "b": bin_dir})


def authorized_keys_line(caller, public_key, bin_dir=BIN):
    """One caller's line: its key may ask for operations and nothing else —
    the forced command in place of whatever the client asks, no forwarding,
    no pty — and the forced command names it."""
    if not vault.CALLER.match(caller):
        raise AdminError("%s is not a caller's name" % caller)
    found = PUBLIC_KEY.match(public_key.strip())
    if not found or "\n" in public_key.strip():
        raise AdminError("not one OpenSSH public key on one line")
    return 'command="%s/vault --caller %s",restrict %s %s' % (bin_dir, caller, found.group(1), found.group(2))


def allowed_signers_line(public_key):
    found = PUBLIC_KEY.match(public_key.strip())
    if not found:
        raise AdminError("the signing key is not an OpenSSH public key")
    return '%s namespaces="%s" %s %s\n' % (SIGNER, NAMESPACE, found.group(1), found.group(2))


def user_commands(system, uid=None, home="/var/lib/sclaude-vault"):
    """The commands that make the vault's user: no login of its own — no
    password, and over ssh only the forced command. It has /bin/sh because
    sshd runs a forced command through the user's shell; `restrict` and the
    forced command replace whatever the client asks. The password is `*`,
    which matches nothing, rather than useradd's `!`, which sshd without PAM
    takes for a locked account and refuses. macOS through dscl, since
    sysadminctl wants a password on its command line; `uid` is a free id
    below 500, which hides it too."""
    if system == "linux":
        return [["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", home,
                 "--shell", "/bin/sh", "--password", "*", VAULT_USER]]
    if uid is None:
        raise AdminError("a free uid is needed on macOS")
    u, g = "/Users/" + VAULT_USER, "/Groups/" + VAULT_USER
    return [["dscl", ".", "-create", g], ["dscl", ".", "-create", g, "PrimaryGroupID", str(uid)],
            ["dscl", ".", "-create", u], ["dscl", ".", "-create", u, "UniqueID", str(uid)],
            ["dscl", ".", "-create", u, "PrimaryGroupID", str(uid)],
            ["dscl", ".", "-create", u, "UserShell", "/bin/sh"],
            ["dscl", ".", "-create", u, "NFSHomeDirectory", home],
            ["dscl", ".", "-create", u, "RealName", "sclaude vault"],
            ["dscl", ".", "-create", u, "Password", "*"],
            ["dscl", ".", "-create", u, "IsHidden", "1"]]


def free_uid(host):
    code, out = host.run(["dscl", ".", "-list", "/Users", "UniqueID"])
    used = {int(w) for w in out.split() if w.isdigit()}
    code2, out2 = host.run(["dscl", ".", "-list", "/Groups", "PrimaryGroupID"])
    used |= {int(w) for w in out2.split() if w.isdigit()}
    for uid in range(300, 500):
        if uid not in used:
            return uid
    raise AdminError("no free uid between 300 and 499")


def machine_hazards(host, user, system):
    """Why `user` could become root unasked on this machine — each a reason
    the local vault would protect nothing (vault/PLAN.md, "Where sudo is
    allowed")."""
    found = []
    code, out = host.run(["sudo", "-n", "-l", "-U", user])
    # Any command without a password but the vault's own rule: one such
    # command that writes a file or starts a shell is root.
    own = re.compile(r"^\s*\(%s\)\s+NOPASSWD:\s*%s/vault\s*$" % (VAULT_USER, re.escape(BIN)))
    free = [line.strip() for line in out.splitlines() if "NOPASSWD" in line and not own.match(line)]
    if code == 0 and (free or "!authenticate" in out):
        found.append("%s runs sudo without a password (%s)" % (user, (free or ["!authenticate"])[0][:120]))
    code, out = host.run(["id", "-nG", user])
    for group in ROOT_GROUPS if code == 0 else ():
        if group in out.split():
            found.append("%s is in the %s group, which is root by its own documentation" % (user, group))
    if system == "linux" and "microsoft" in host.read("/proc/sys/kernel/osrelease").lower():
        found.append("this is WSL, where wsl.exe -u root and the Windows drives reach root: "
                     "use a vault host over ssh, or actions")
    return found


# --- files root writes --------------------------------------------------------

def write_file(path, text, mode, host=None, owner=None):
    """Written beside, then moved into place: a reader sees the old file or
    the new one, never half."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%s.tmp" % (path, secrets.token_hex(4))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    if owner and host:
        host.chown(tmp, owner)
    os.replace(tmp, path)


def make_dir(path, mode, host=None, owner=None):
    os.makedirs(path, exist_ok=True)
    os.chmod(path, mode)
    if owner and host:
        host.chown(path, owner)


def fingerprint(public_key):
    """An OpenSSH public key's SHA256 fingerprint, as ssh-keygen -l says it."""
    blob = base64.b64decode(public_key.split()[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def shown(text):
    """User-written text, safe to print: a character a terminal would not
    print as itself (an escape sequence that redraws what was shown above a
    confirmation, a bidi override) goes out as its escape."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(text))


def confirm(host, phrase, why):
    typed = host.ask("%s\nType '%s' to go on: " % (why, phrase))
    if typed.strip() != phrase:
        raise AdminError("not confirmed; nothing was changed")


def record(path, update):
    data = vault.read_json(path, {}) or {}
    data.update(update)
    write_file(path, json.dumps(data, indent=2) + "\n", 0o644)


# --- init ---------------------------------------------------------------------

def cmd_init(a, paths, host, environ, out):
    system = os_name(environ)
    unsafe = []
    if a.sudo:
        unsafe = machine_hazards(host, a.sudo, system)
        if unsafe and not a.unsafe_machine:
            raise AdminError("the vault on this machine would protect nothing: %s. "
                             "Use a vault host over ssh, or actions." % "; ".join(unsafe))
        if unsafe:
            confirm(host, UNSAFE_PHRASE, "This machine: %s. The vault installed here holds the keys "
                    "where your user can still reach them." % "; ".join(unsafe))
    with open(a.signer, encoding="utf-8") as fh:
        public = fh.read()
    signer = allowed_signers_line(public)
    if not host.user_exists(VAULT_USER):
        for argv in user_commands(system, free_uid(host) if system == "macos" else None):
            code, text = host.run(argv)
            if code:
                raise AdminError("%s failed: %s" % (argv[0], text.strip()[:300]))
    make_dir(paths.etc, 0o755)
    make_dir(paths.products, 0o755)
    make_dir(paths.opt, 0o755)
    make_dir(paths.var, 0o700, host, VAULT_USER)
    make_dir(paths.store, 0o700, host, VAULT_USER)
    write_file(paths.allowed_signers, signer, 0o644)
    # The key's own fingerprint, as `ssh-keygen -lf <key>` and the release's
    # page say it (allowed_signers is not a key file ssh-keygen -l reads).
    print("The release signing key is pinned: %s %s" % (fingerprint(public), public.split()[0]), file=out)
    print("Compare this fingerprint with the one on the site, in a browser, before going on.", file=out)
    if a.sudo:
        sudoers = os.path.join(paths.root, "etc", "sudoers.d", "sclaude-vault")
        tmp = sudoers + ".new"
        write_file(tmp, sudoers_text(a.sudo), 0o440)
        code, text = host.run(["visudo", "-cf", tmp])
        if code:
            os.remove(tmp)
            raise AdminError("visudo refused the rule: %s" % text.strip()[:300])
        os.replace(tmp, sudoers)
        callers = vault.read_json(paths.callers, {}) or {}
        callers[a.sudo] = {"products": ["*"]}
        write_file(paths.callers, json.dumps(callers, indent=2) + "\n", 0o644)
        integ = {"mode": "warn", "repository": SCLAUDE_REPO, "branch": "main", "checkouts": {}}
        if a.checkout:
            integ["checkouts"][a.sudo] = os.path.abspath(a.checkout)
        if not os.path.exists(paths.integrity):
            write_file(paths.integrity, json.dumps(integ, indent=2) + "\n", 0o644)
    record(paths.machine, {"unsafe": unsafe, "os": system, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    print("The vault is set up. Install a release with vault-admin install.", file=out)


# --- install ------------------------------------------------------------------

def version_of(tree):
    try:
        with open(os.path.join(tree, "vault.py"), encoding="utf-8") as fh:
            found = VERSION_LINE.search(fh.read())
    except OSError:
        found = None
    if not found:
        raise AdminError("the release names no version in vault.py")
    return tuple(int(x) for x in found.groups())


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pinned(entry):
    return entry is not None and "PLACEHOLDER" not in (entry["version"], entry["sha256"])


def check_tools(tree, signed, out):
    """What the release carries for its tools against its tools.lock: the
    pinned inputs alone under tools/, every line pinned, the lockfile by its
    hash. The tools themselves come after, from `install_tools`."""
    problems = []
    for top, dirs, files in os.walk(os.path.join(tree, "tools")):
        for n in sorted(files + [d for d in dirs if os.path.islink(os.path.join(top, d))]):
            rel = os.path.relpath(os.path.join(top, n), tree)
            if rel not in TOOL_INPUTS:
                problems.append("%s is not one of the inputs tools.lock pins" % rel)
    lock = vault.read_lock(os.path.join(tree, "tools.lock"))
    problems += ["tools.lock does not pin %s yet" % n for n, e in sorted(lock.items()) if not pinned(e)]
    if not any(n.startswith("supabase-") for n in lock):
        problems.append("tools.lock names no Supabase CLI")
    if not pinned(lock.get("vercel")) or sha256_file(os.path.join(tree, TOOL_INPUTS[1])) != lock["vercel"]["sha256"]:
        problems.append("%s is not the one tools.lock pins" % TOOL_INPUTS[1])
    if problems and signed:
        raise AdminError(problems[0])
    for problem in problems:
        print("warning: %s (a signed release is refused for it)" % problem, file=out)


# --- tools --------------------------------------------------------------------
#
# Each tool lands in tools/bin/ of a version's tree (vault.Paths.tools, once
# that version is current) as the last step of its install, by a rename: a step that fails leaves
# nothing there that the vault's `tool()` would take.

@contextlib.contextmanager
def root_env(tree, *more_path):
    """The environment of a download root runs, from nothing: sudo keeps
    the caller's HOME on macOS, and their ~/.curlrc or ~/.npmrc would steer
    what root fetches and writes. HOME is an empty directory of root's,
    removed after; npm reads no user or global config: each is named as a
    file of its own that is not there (one path for both, /dev/null, npm
    refuses as "double-loading")."""
    home = os.path.join(tree, "tools", ".home-" + secrets.token_hex(4))
    os.mkdir(home, 0o700)
    try:
        yield {"PATH": ":".join(list(more_path) + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]), "HOME": home,
               "LANG": "C.UTF-8", "NPM_CONFIG_USERCONFIG": os.path.join(home, "user.npmrc"),
               "NPM_CONFIG_GLOBALCONFIG": os.path.join(home, "global.npmrc")}
    finally:
        shutil.rmtree(home, ignore_errors=True)


def install_supabase(tree, lock, host, environ):
    """The pinned release archive, its hash checked before anything in it is
    read, and only its `supabase` binary unpacked."""
    name = "supabase-%s-%s" % (os_name(environ), ARCH.get(platform.machine().lower(), platform.machine()))
    entry = lock.get(name)
    if not pinned(entry) or not entry["source"].startswith(SUPABASE_RELEASES):
        raise AdminError("tools.lock pins no Supabase CLI for this machine (%s)" % name)
    work = os.path.join(tree, "tools", ".supabase-" + secrets.token_hex(4))
    os.mkdir(work, 0o700)
    try:
        archive = os.path.join(work, "supabase.tar.gz")
        with root_env(tree) as env:
            # -q first: no .curlrc at all. A download that stalls ends by
            # itself: the install waits for it before it switches.
            code, text = host.run(["curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "30",
                                   "--speed-limit", "1000", "--speed-time", "60", "-o", archive, entry["source"]],
                                  env=env)
        if code or not os.path.isfile(archive):
            raise AdminError("the Supabase CLI could not be downloaded: %s" % text.strip()[:300])
        if sha256_file(archive) != entry["sha256"]:
            raise AdminError("the Supabase CLI downloaded is not the one tools.lock pins; nothing was unpacked")
        binary = os.path.join(work, "supabase")
        try:
            with tarfile.open(archive, "r:gz") as tar:
                member = tar.getmember("supabase")
                if not member.isreg():
                    raise KeyError("supabase")
                with tar.extractfile(member) as src, open(binary, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        except (KeyError, tarfile.TarError) as e:
            raise AdminError("the Supabase CLI's archive holds no supabase binary (%s)" % e)
        os.chmod(binary, 0o755)
        host.chown(binary, "root")
        os.replace(binary, os.path.join(tree, "tools", "bin", "supabase"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return entry["version"]


def install_vercel(tree, lock, host, environ):
    """`npm ci --ignore-scripts` from the release's lockfile, checked against
    tools.lock first; the tool is the native binary npm installs for this
    platform (vercel's own launcher would download one when it is missing,
    unpinned, so a missing one is a failure here)."""
    entry = lock.get("vercel")
    project = os.path.join(tree, "tools", "vercel")
    if not pinned(entry) or sha256_file(os.path.join(tree, TOOL_INPUTS[1])) != entry["sha256"]:
        raise AdminError("%s is not the one tools.lock pins" % TOOL_INPUTS[1])
    node = host.program("node")
    modules = os.path.join(project, "node_modules")
    with root_env(tree, os.path.dirname(node)) as env:
        code, text = host.run([host.program("npm"), "ci", "--prefix", project, "--ignore-scripts", "--no-audit",
                               "--no-fund"], env=env)
    natives = [p for p in glob.glob(os.path.join(modules, "@vercel", "vc-native-*", "bin", "vercel"))
               if os.access(p, os.X_OK)]
    if code or len(natives) != 1:
        shutil.rmtree(modules, ignore_errors=True)
        raise AdminError("npm ci did not install %s: %s" % (
            "the Vercel CLI" if code else "a Vercel CLI that runs on this platform", text.strip()[-300:]))
    # npm's own note of what it installed, worded by its version: the same
    # release would measure differently after an update of npm.
    with contextlib.suppress(FileNotFoundError):
        os.remove(os.path.join(modules, ".package-lock.json"))
    settle(modules, host)
    link = os.path.join(tree, "tools", "bin", ".vercel-" + secrets.token_hex(4))
    os.symlink(os.path.relpath(natives[0], os.path.dirname(link)), link)
    os.replace(link, os.path.join(tree, "tools", "bin", "vercel"))
    return entry["version"]


INSTALLERS = tuple(zip(vault.TOOLS, (install_supabase, install_vercel)))
TOOLS_AGAIN = "Run vault-admin tools again once that is fixed"


def install_tools(tree, paths, host, environ, out):
    """Each tool not yet in place, installed. A tool in place is kept: a
    version's tools.lock does not change under it. While a sealed store is
    shut, only the tools it is sealed with: one more, and it stays shut.
    Returns what could not be installed and why, empty when all is well."""
    wanted = vault.read_json(paths.sealed_mark)["tools"] if vault.shut(paths) else vault.TOOLS
    lock = vault.read_lock(os.path.join(tree, "tools.lock"))
    make_dir(os.path.join(tree, "tools", "bin"), 0o755, host, "root")
    failed = []
    for name, how in INSTALLERS:
        if name not in wanted:
            print("%s: left out, the store is sealed to a vault without it" % name, file=out)
            continue
        if vault.in_place(os.path.join(tree, "tools", "bin"), name):
            print("%s: in place" % name, file=out)
            continue
        try:
            print("%s %s: fetched" % (name, how(tree, lock, host, environ)), file=out)
        except (AdminError, OSError) as e:
            failed.append("%s: %s" % (name, e))
    return "; ".join(failed)


def reseal(paths, host, out):
    """A sealed store, sealed again to what is installed now. One that did
    not open on this boot is left as it is, since sealing what is not open
    would seal an empty store over the keys, and whether what is installed
    now opens it is said."""
    if not os.path.exists(paths.sealed_mark):
        return
    if vault.shut(paths):
        sealed = vault.read_json(paths.sealed_mark)
        if measurement(paths) == sealed["measurement"]:
            print("The store did not open at this boot and was left sealed as it was. This is the vault it is sealed "
                  "to: reboot, and it opens if the TPM is on and Secure Boot's state is what it was then.", file=out)
        else:
            print("warning: the store did not open at this boot and was left sealed as it was. This is not yet the "
                  "vault it is sealed to, and a reboot will not open it: that is vault %s with its tools (%s). Install "
                  "it again, then run vault-admin tools if one could not be fetched"
                  % (sealed["vault"], ", ".join(sealed["tools"]) or "none"), file=out)
        return
    try:
        mark_sealed(paths, seal_store(paths, host, read_store_all(paths, paths.opened)))
    except BaseException:
        print("warning: the keys may still be sealed to the vault as it was before. Do not reboot yet: run vault-admin "
              "tools, which seals them again", file=out)
        raise
    # The boot unit as this version writes it, for the next boot.
    write_file(os.path.join(paths.root, "etc", "systemd", "system", UNIT), UNIT_TEXT, 0o644)
    print("The store is sealed again, to the vault installed now.", file=out)


def cmd_tools(a, paths, host, environ, out):
    if not os.path.exists(paths.current):
        raise AdminError("install the vault first")
    try:
        failed = install_tools(os.path.realpath(paths.current), paths, host, environ, out)
    finally:
        reseal(paths, host, out)
    if failed:
        raise AdminError("%s. %s" % (failed, TOOLS_AGAIN))


def settle(tree, host):
    """Root's, and writable by root alone."""
    for top, dirs, files in os.walk(tree):
        os.chmod(top, 0o755)
        host.chown(top, "root")
        for n in files:
            full = os.path.join(top, n)
            if os.path.islink(full):
                continue
            executable = os.stat(full).st_mode & 0o111 or top == os.path.join(tree, "bin")
            os.chmod(full, 0o755 if executable else 0o644)
            host.chown(full, "root")


def cmd_install(a, paths, host, environ, out):
    installed = vault.read_json(paths.install, {}) or {}
    incoming = os.path.join(paths.opt, ".incoming-" + secrets.token_hex(4))
    signed = not a.unsigned
    digest = aside = None
    try:
        if signed:
            if not a.archive or not a.signature:
                raise AdminError("install takes an archive and its signature, or --unsigned <dir>")
            if not os.path.exists(paths.allowed_signers):
                raise AdminError("no signing key is pinned: run vault-admin init first")
            with open(a.archive, "rb") as fh:
                data = fh.read()
            digest = hashlib.sha256(data).hexdigest()
            code, text = host.run(["ssh-keygen", "-Y", "verify", "-f", paths.allowed_signers, "-I", SIGNER,
                                   "-n", NAMESPACE, "-s", a.signature], stdin=data)
            if code or "Good" not in text:
                raise AdminError("the signature does not verify: %s" % " ".join(text.split())[:300])
            try:
                vault.unpack(io.BytesIO(data), incoming)
            except vault.Refusal as e:
                raise AdminError("the release cannot be unpacked: %s" % e)
        else:
            confirm(host, UNSIGNED_PHRASE, "An unsigned install runs whatever is in %s as the vault; "
                    "status and doctor will say so while it stands." % a.unsigned)
            shutil.copytree(a.unsigned, incoming, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", "PLAN.md", "*.pyc", "node_modules",
                                                          ".gitignore"))
        missing = [n for n in NEEDED if not os.path.exists(os.path.join(incoming, n))]
        if missing:
            raise AdminError("the release lacks %s" % ", ".join(missing))
        version = version_of(incoming)
        have = installed.get("version")
        had = tuple(int(x) for x in re.findall(r"\d+", have or "")[:3])
        name = ".".join(map(str, version)) + ("" if signed else "-dev")
        # A sealed store that did not open: the version it is sealed to is
        # the way back to the keys, older than the one installed or not.
        repair = vault.shut(paths)
        if repair:
            if name != vault.read_json(paths.sealed_mark)["vault"]:
                raise AdminError("this is vault %s, and the store did not open on this boot; nothing was changed. %s"
                                 % (name, vault.reopen(paths)))
        elif signed and version < had:
            raise AdminError("%s is older than the installed %s" % (".".join(map(str, version)), have))
        # One version, one archive: another of the same version may be the
        # older build an update meant to replace.
        elif signed and version == had and not installed.get("unsigned") \
                and installed.get("sha256") not in (None, digest):
            raise AdminError("this archive of %s is not the one installed as %s; nothing was changed. A changed "
                             "vault carries a higher version: install the newest release" % (have, have))
        check_tools(incoming, signed, out)
        settle(incoming, host)
        # Before the switch, so that an update never drops a tool in use, a
        # rollback's included. A repair (the signed release in use, or the
        # version a shut store is sealed to) goes on without it: the clean
        # code matters more. Another unsigned install may be other code under
        # the same version, so it stops.
        unfetched = install_tools(incoming, paths, host, environ, out)
        lost = [n for n in vault.TOOLS
                if vault.in_place(paths.tools, n) and not vault.in_place(os.path.join(incoming, "tools", "bin"), n)]
        if lost and not repair and not (signed and os.readlink(paths.current) == name):
            raise AdminError("%s. Nothing was changed: the vault in use has %s, and this install would have left it "
                             "without. Run it again once that is fixed" % (unfetched, " and ".join(lost)))
        final = os.path.join(paths.opt, name)
        if os.path.exists(final):
            aside = final + ".old-" + secrets.token_hex(4)
            os.rename(final, aside)
        os.rename(incoming, final)
        link = os.path.join(paths.opt, ".current-" + secrets.token_hex(4))
        os.symlink(name, link)
        os.replace(link, paths.current)
        record(paths.install, {"version": name, "unsigned": not signed, "sha256": digest,
                               "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        print("Installed vault %s%s." % (name, "" if signed else ", UNSIGNED"), file=out)
        if unfetched:
            print("warning: the tools are not all in place — %s. %s" % (unfetched, TOOLS_AGAIN), file=out)
        reseal(paths, host, out)
    finally:
        # The replaced tree goes last, or back where it was when the new one
        # did not take its place.
        if aside and not os.path.exists(final):
            os.rename(aside, final)
        elif aside:
            shutil.rmtree(aside, ignore_errors=True)
        shutil.rmtree(incoming, ignore_errors=True)


# --- products, callers and keys -----------------------------------------------

def write_store(paths, host, product, values):
    """The product's keys, merged into its store file, the vault user's
    alone. A sealed store is sealed again with them; one that did not open
    is refused, since sealing what is open would drop every other key."""
    store_must_open(paths)
    where = vault.store_dir(paths)
    blob = read_store_all(paths, where)
    blob.setdefault(product, {}).update(values)
    # Sealed first: a key in use that the blob lacks would be gone at the
    # next boot.
    if os.path.exists(paths.sealed_mark):
        mark_sealed(paths, seal_store(paths, host, blob))
    make_dir(where, 0o700, host, VAULT_USER)
    write_product(where, product, blob[product], host)


def write_product(where, product, values, host):
    write_file(os.path.join(where, product + ".env"),
               "".join(vault.env_line(n, v) for n, v in sorted(values.items())), 0o600, host, VAULT_USER)


def store_must_open(paths):
    """Refused before anything is asked or written: a sealed store that did
    not open on this boot takes no key (write_store would refuse it last)."""
    if vault.shut(paths):
        raise AdminError(not_open(paths))


def policy_of(paths, product, table):
    if not vault.NAME.match(product):
        raise AdminError("%s is not a product's id" % shown(product))
    policy = vault.read_json(os.path.join(paths.products, product + ".json"))
    if policy is None:
        raise AdminError("no product %s: add it first" % product)
    return vault.validate_policy(policy, table, product)


def cmd_add(a, paths, host, environ, out):
    store_must_open(paths)
    table = vault.load_table()
    with open(a.policy, encoding="utf-8") as fh:
        try:
            policy = vault.validate_policy(json.load(fh), table)
        except ValueError as e:
            raise AdminError("the policy is not JSON: %s" % e)
    # The file may be the user's to write: root installs it only as shown.
    print("Product %s" % policy["id"], file=out)
    print("  repository: %s" % shown(policy["repository"]), file=out)
    print("  protected branch: %s" % policy["protected"], file=out)
    for name, t in policy["targets"].items():
        print("  target %s%s: %s" % (name, " (PROTECTED)" if t.get("protected") else "",
                                     ", ".join("%s %s" % (f, v) for f, v in t.items() if f != "protected")), file=out)
    # sclaude reads the production list and a rollback's status unscoped,
    # from the target reads go to (vault/PLAN.md, "One hosting project").
    if len({t["vercel_project_id"] for t in policy["targets"].values() if t.get("vercel_project_id")}) > 1:
        print("  NOTE: the targets name different Vercel projects; sclaude's rollback lists production and"
              " follows a rollback through the target reads go to, so preview and production should be"
              " one Vercel project", file=out)
    for name, k in policy["keys"].items():
        print("  key %s: %s, rights %s, scope %s, %s" % (
            name, k["service"], k["rights"], k.get("scope") or "every target",
            "HANDED OVER on request" if k.get("handover") else "never handed over"), file=out)
    print("  approve: %s, reads from: %s" % (policy.get("approve", "none"), policy.get("reads") or "the default"),
          file=out)
    confirm(host, CONFIRM, "Is this the policy to install?")
    write_file(os.path.join(paths.products, policy["id"] + ".json"), json.dumps(policy, indent=2) + "\n", 0o644)
    values, untyped, names = {}, [], list(policy["keys"])
    for i, (name, k) in enumerate(policy["keys"].items()):
        try:
            value = host.getpass("%s (%s %s, %s): " % (name, k["service"], k["rights"],
                                                        k.get("scope") or "every target"))
        except NoTerminal:
            untyped = names[i:]
            break
        if value:
            values[k["var"]] = value
    if values:
        write_store(paths, host, policy["id"], values)
    print("Added %s with %d key(s) typed." % (policy["id"], len(values)), file=out)
    if untyped:
        print("No terminal to type the keys at, so %s %s not typed. Enter each later at a terminal with "
              "sudo vault-admin set-key %s <key>, or take a secrets file in with sudo vault-admin import %s <file>."
              % (", ".join(untyped), "was" if len(untyped) == 1 else "were", policy["id"], policy["id"]), file=out)


def cmd_add_caller(a, paths, host, environ, out):
    with open(a.key, encoding="utf-8") as fh:
        public = fh.read()
    line = authorized_keys_line(a.name, public)
    products = [p for p in (a.products or "*").split(",") if p]
    for p in products:
        if p != "*" and not vault.NAME.match(p):
            raise AdminError("%s is not a product's id" % shown(p))
    print("Caller %s, key %s %s, products: %s" % (a.name, public.split()[0], fingerprint(public),
                                                  "every product" if "*" in products else ", ".join(products)),
          file=out)
    confirm(host, CONFIRM, "May this key ask the vault for these products?")
    ssh = os.path.join(paths.var, ".ssh")
    make_dir(ssh, 0o755)
    keys = os.path.join(ssh, "authorized_keys")
    lines = []
    if os.path.exists(keys):
        with open(keys, encoding="utf-8") as fh:
            mark = "--caller %s\"" % a.name
            lines = [x for x in fh.read().splitlines() if x.strip() and mark not in x]
    write_file(keys, "\n".join(lines + [line]) + "\n", 0o644)
    callers = vault.read_json(paths.callers, {}) or {}
    callers[a.name] = {"products": products}
    write_file(paths.callers, json.dumps(callers, indent=2) + "\n", 0o644)
    print("Caller %s may now ask for %s." % (a.name, ", ".join(callers[a.name]["products"])), file=out)


def cmd_import(a, paths, host, environ, out):
    """The file and its directory are opened once, before the question, and
    held open past it. The directory opened is the one the resolved path
    names at that moment (checked against an lstat of it after the open, so
    that directory itself swapped in between is refused; one above it is
    not looked at); what is read, and what is
    removed after the question, are that directory's entry still naming that
    file (held, its inode is not given to another), however the path is
    changed while the question waits."""
    store_must_open(paths)
    policy = policy_of(paths, a.product, vault.load_table())
    real = os.path.realpath(a.file)
    with contextlib.ExitStack() as held:
        folder = os.open(os.path.dirname(real), os.O_RDONLY | os.O_DIRECTORY)
        held.callback(os.close, folder)
        got, named = os.fstat(folder), os.lstat(os.path.dirname(real))
        if not stat.S_ISDIR(named.st_mode) or (got.st_dev, got.st_ino) != (named.st_dev, named.st_ino):
            raise AdminError("the directory of %s changed while it was opened; nothing was read or changed"
                             % shown(real))
        name = os.path.basename(real)
        fh = held.enter_context(os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder),
                                          encoding="utf-8", errors="replace"))
        opened = os.fstat(fh.fileno())
        found = vault.parse_env(fh.read())
        import_from(a, paths, host, out, policy, real, folder, name, opened, found)


def import_from(a, paths, host, out, policy, real, folder, name, opened, found):
    wanted = {k["var"] for k in policy["keys"].values()}
    taken = {n: v for n, v in found.items() if n in wanted}
    if not taken:
        raise AdminError("%s holds none of the variables the policy's keys name" % real)
    names = {k["var"]: n for n, k in policy["keys"].items()}
    print("Into %s, from %s:" % (a.product, shown(real)), file=out)
    for var in sorted(taken):
        print("  %s (the key %s)" % (var, names[var]), file=out)
    print("The file is removed afterwards.", file=out)
    confirm(host, CONFIRM, "Take these in?")
    write_store(paths, host, a.product, taken)
    now = os.lstat(name, dir_fd=folder)
    if (now.st_dev, now.st_ino) == (opened.st_dev, opened.st_ino):
        host.remove(name, folder)
        print("Took %d key(s) in and removed %s." % (len(taken), shown(real)), file=out)
    else:
        print("Took %d key(s) in; %s is another file now, so it was left: remove the one you meant by hand."
              % (len(taken), shown(real)), file=out)
    left = sorted(set(found) - set(taken))
    if left:
        print("Not taken, the policy names no key for them: %s" % ", ".join(left), file=out)
    print("Rotate every key that was in it — it was readable by your user until now: %s"
          % ", ".join(sorted(found)), file=out)


def cmd_set_key(a, paths, host, environ, out):
    store_must_open(paths)
    policy = policy_of(paths, a.product, vault.load_table())
    spec = policy["keys"].get(a.key)
    if spec is None:
        raise AdminError("the policy of %s has no key %s" % (a.product, a.key))
    try:
        value = host.getpass("%s: " % a.key)
    except NoTerminal:
        raise AdminError("no terminal to type the value at: run it at a terminal (ssh -t); nothing was changed")
    if not value:
        raise AdminError("no value typed; nothing was changed")
    write_store(paths, host, a.product, {spec["var"]: value})
    print("Set %s of %s." % (a.key, a.product), file=out)


def ssh_address(url):
    """(host, port) of an ssh repository address — ssh://[user@]host[:port]/…
    or user@host:path — else None."""
    found = re.match(r"^ssh://(?:[^@/]+@)?([A-Za-z0-9][A-Za-z0-9.-]*)(?::(\d+))?/", url) or \
        re.match(r"^(?:[^@/:]+@)?([A-Za-z0-9][A-Za-z0-9.-]*):(?!//)()", url)
    return (found.group(1), found.group(2) or None) if found else None


def cmd_deploy_key(a, paths, host, environ, out):
    """A read-only deploy key for a product's private repository: made here,
    root's and readable by the vault's group alone, with the host's key pinned
    now — first contact — and strictly checked at every fetch after."""
    policy = policy_of(paths, a.product, vault.load_table())
    where = ssh_address(policy["repository"])
    if not where:
        raise AdminError("a deploy key is for an ssh address: set the repository of %s to one "
                         "(git@host:owner/repo.git) with vault-admin add first" % a.product)
    key = os.path.join(paths.deploy_keys, a.product)
    make_dir(paths.deploy_keys, 0o750)
    host.chown(paths.deploy_keys, "root", VAULT_USER)
    if not os.path.exists(key):
        code, text = host.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "sclaude-vault " + a.product,
                               "-f", key])
        if code or not os.path.exists(key + ".pub"):
            raise AdminError("ssh-keygen could not make the key: %s" % text.strip()[:300])
    os.chmod(key, 0o640)
    host.chown(key, "root", VAULT_USER)
    hosts = key + ".known_hosts"
    if not os.path.exists(hosts):
        code, text = host.run(["ssh-keyscan"] + (["-p", where[1]] if where[1] else []) + [where[0]])
        lines = [x for x in text.splitlines() if x.strip() and not x.startswith("#") and len(x.split()) >= 3]
        if code or not lines:
            raise AdminError("%s did not answer with its host key: %s" % (where[0], text.strip()[:300]))
        write_file(hosts, "\n".join(lines) + "\n", 0o644)
    with open(hosts, encoding="utf-8") as fh:
        for x in fh.read().splitlines():
            print("Pinned host key of %s: %s %s" % (where[0], x.split()[1], fingerprint(" ".join(x.split()[1:]))),
                  file=out)
    print("Compare the host key with the fingerprints %s publishes, in a browser." % where[0], file=out)
    with open(key + ".pub", encoding="utf-8") as fh:
        print(fh.read().strip(), file=out)
    print("Add this key to the repository %s as a deploy key, read-only (on GitHub: Settings, Deploy keys, "
          "without write access). The vault fetches with it from now on." % policy["repository"], file=out)


# --- the TPM seal -------------------------------------------------------------
#
# What it is against, exactly. The keys are one blob that only this
# machine's TPM, with the host key beside it, decrypts, and only while PCR 7
# (Secure Boot's state) and PCR 23 hold what they held at the seal. So a
# disk read elsewhere — a copy, a backup, the disk in another machine — does
# not open. At boot the unit measures the vault's installed files into PCR 23
# before it decrypts, so the vault's files changed while the machine was off,
# or by a mistaken hand, do not open either — as long as the rest of the
# system (this measuring code, python, systemd) is as it was. It is not a
# lock against root: root may reset PCR 23 (locality 0 may, by the PC Client
# spec) and extend it with the old measurement, which anybody computes from
# the published release; and whoever can write the whole disk offline makes
# themselves root at the next boot. Root is trusted in this design.
#
# The PCR is spoken to directly — TPM2_PCR_Reset and TPM2_PCR_Extend written
# to the kernel's resource manager — rather than through systemd-pcrextend,
# which systemd 255 keeps off PATH and which extends nothing on a machine not
# booted from a UKI; and systemd-creds' predicted `--tpm2-pcrs=23:sha256=…`
# was not what it bound. So `seal` puts the measurement in the PCR now and
# binds the blob to the values the PCRs hold, which the boot unit makes again.
TPM_DEVICE = "/dev/tpmrm0"
TPM_RS_PW = 0x40000009  # the empty password session
TPM_ALG_SHA256 = 0x000B
TPM_CC_PCR_EXTEND = 0x00000182
TPM_CC_PCR_RESET = 0x0000013D
# Extended after each decrypt or encrypt, so that the PCR no longer opens the
# blob for the rest of the boot. Tidiness, not a boundary: root can reset
# PCR 23 and replay the measurement (above), and nobody but root reaches the
# TPM and the host key at all.
CLOSING_WORD = "sclaude-vault:closed"


def not_open(paths):
    return ("the store is sealed and did not open on this boot, so nothing can be sealed into it; nothing was "
            "changed. " + vault.reopen(paths))


def tpm_command(code, pcr, params=b""):
    """A TPM 2.0 command on one PCR with the empty password session, as
    PCR_Reset and PCR_Extend take it (TPM 2.0 Library, Part 3)."""
    auth = struct.pack(">IHBH", TPM_RS_PW, 0, 0, 0)
    body = struct.pack(">II", pcr, len(auth)) + auth + params
    return struct.pack(">HII", 0x8002, 10 + len(body), code) + body


def extend_command(pcr, word):
    """Extend the PCR's sha256 bank with the word's sha256."""
    return tpm_command(TPM_CC_PCR_EXTEND, pcr,
                       struct.pack(">IH", 1, TPM_ALG_SHA256) + hashlib.sha256(word.encode()).digest())


def pcr_do(host, command, what):
    try:
        answer = host.tpm(command)
    except OSError as e:
        raise AdminError("the TPM could not be reached at %s: %s" % (TPM_DEVICE, e.strerror or e))
    code = struct.unpack(">I", answer[6:10])[0] if len(answer) >= 10 else -1
    if code != 0:
        raise AdminError("the TPM refused to %s PCR %d (response code %#x)" % (what, MEASURE_PCR, code))


def pcr_set(host, word):
    """PCR 23 from zero, extended with `word`: the state the blob opens in."""
    pcr_do(host, tpm_command(TPM_CC_PCR_RESET, MEASURE_PCR), "reset")
    pcr_do(host, extend_command(MEASURE_PCR, word), "extend")


def pcr_close(host):
    pcr_do(host, extend_command(MEASURE_PCR, CLOSING_WORD), "extend")


def measurement(paths):
    """The word the boot unit extends the PCR with: the installed vault.
    Its tools are inside the measured tree, not measured by their pins in
    tools.lock: the pins say what should have been installed, the tree is
    what runs with the keys. So the store is sealed again after `tools`
    puts one in place, as after `install`; nothing writes into the tree
    after that (the vault's user cannot), so the measurement holds."""
    return "sclaude-vault:" + vault.tree_digest(os.path.realpath(paths.current))


def seal_commands(paths):
    cred = os.path.join(paths.var, "keys.cred")
    return {"encrypt": ["systemd-creds", "encrypt", "--name=" + CREDENTIAL, "--with-key=host+tpm2",
                        "--tpm2-pcrs=7+%d" % MEASURE_PCR, "-", cred],
            "decrypt": ["systemd-creds", "decrypt", "--name=" + CREDENTIAL, cred, "-"],
            "enable": ["systemctl", "enable", UNIT]}


# After the system's own start (the default dependencies: sysinit, the disk)
# and the TPM's device (tpm2.target is systemd 256's; 255 has only the
# device). Started earlier, with DefaultDependencies=no, systemd 255's
# decrypt failed at boot ("Invalid argument") where the same unit run later
# opened the store.
UNIT_TEXT = """[Unit]
Description=Open the sclaude vault's store sealed to this machine
Requires=dev-tpmrm0.device
After=dev-tpmrm0.device tpm2.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=%s/vault-admin unseal

[Install]
WantedBy=multi-user.target
""" % BIN


def seal_refusal(host, environ):
    if os_name(environ) != "linux":
        return "the TPM seal is Linux's (systemd-creds)"
    if "microsoft" in host.read("/proc/sys/kernel/osrelease").lower():
        return "WSL has no TPM"
    if not host.exists(TPM_DEVICE):
        return "this machine has no TPM 2.0"
    if host.run(["systemd-creds", "has-tpm2"])[0] not in (0,):
        return "systemd-creds finds no usable TPM 2.0"
    return None


def read_store_all(paths, where):
    blob = {}
    if os.path.isdir(where):
        for n in sorted(os.listdir(where)):
            if n.endswith(".env"):
                with open(os.path.join(where, n), encoding="utf-8") as fh:
                    blob[n[:-4]] = vault.parse_env(fh.read())
    return blob


def seal_store(paths, host, blob):
    """The keys, one blob encrypted with the TPM and the host key, bound to
    Secure Boot (PCR 7) and to the installed vault's measurement (PCR 23),
    which is returned for mark_sealed."""
    word = measurement(paths)
    pcr_set(host, word)
    try:
        code, text = host.run(seal_commands(paths)["encrypt"], stdin=json.dumps(blob).encode())
    finally:
        pcr_close(host)
    if code:
        raise AdminError("systemd-creds could not seal the store: %s" % text.strip()[:300])
    return word


def mark_sealed(paths, word):
    """What the store is sealed to now: the version, its tools and their
    measurement, for a boot at which it does not open. No secret: anyone can
    compute it from the published release."""
    write_file(paths.sealed_mark, json.dumps({
        "vault": os.path.basename(os.path.realpath(paths.current)),
        "tools": [n for n in vault.TOOLS if vault.in_place(paths.tools, n)],
        "measurement": word}) + "\n", 0o644)


def open_store(paths, host, blob, word):
    """The keys onto the tmpfs, for this boot: the vault user's alone. All
    of them or none: a part would pass for the store and be sealed over it.
    Then the mark, since a mark without an open store means shut, and the
    plain store goes last. `word`: the measurement they are sealed to."""
    make_dir(os.path.dirname(paths.opened), 0o755)
    new = paths.opened + ".new"
    shutil.rmtree(new, ignore_errors=True)
    make_dir(new, 0o700, host, VAULT_USER)
    for product, values in blob.items():
        write_product(new, product, values, host)
    shutil.rmtree(paths.opened, ignore_errors=True)
    os.rename(new, paths.opened)
    mark_sealed(paths, word)
    if os.path.isdir(paths.store):
        shutil.rmtree(paths.store)


def cmd_seal(a, paths, host, environ, out):
    closed = vault.shut(paths)
    why = seal_refusal(host, environ)
    if closed and not a.discard:
        raise AdminError(not_open(paths) + (". Now %s" % why if why else ""))
    if why and not closed:
        raise AdminError("the store cannot be sealed: %s" % why)
    if not os.path.exists(paths.current):
        raise AdminError("install the vault first: the seal measures the installed code")
    if closed:
        confirm(host, DISCARD_PHRASE, "The sealed store did not open on this boot%s. This discards every key in it "
                "for good and goes on with an empty store, %s. To keep the keys, install vault %s again (or put "
                "Secure Boot's state back, or switch the TPM on) and reboot." % (
                    ": " + why if why else "", "a plain file" if why else "sealed",
                    vault.read_json(paths.sealed_mark)["vault"]))
    # A TPM that is gone opens nothing and seals nothing: the vault goes on
    # with a plain store.
    if why:
        host.run(["systemctl", "disable", UNIT])
        # The mark last: until it is gone, this can be run again.
        if os.path.isdir(paths.store):
            shutil.rmtree(paths.store)
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(paths.var, "keys.cred"))
        os.remove(paths.sealed_mark)
        print("The sealed keys are discarded, and the store is a plain file now: it cannot be sealed here (%s). Enter "
              "each key again with set-key." % why, file=out)
        return
    blob = {} if closed else read_store_all(paths, vault.store_dir(paths))
    word = seal_store(paths, host, blob)
    write_file(os.path.join(paths.root, "etc", "systemd", "system", UNIT), UNIT_TEXT, 0o644)
    code, text = host.run(seal_commands(paths)["enable"])
    if code:
        raise AdminError("systemctl could not enable the unit: %s" % text.strip()[:300])
    # The keys stay open on the tmpfs for this boot, where the unit would
    # have put them, and leave the disk.
    open_store(paths, host, blob, word)
    print("The store is sealed to this machine's TPM (PCR 7 and %d)." % MEASURE_PCR, file=out)


def cmd_unseal(a, paths, host, environ, out):
    """At boot, once: measure the installed vault into the PCR, open the
    store onto the tmpfs, close the PCR. A vault changed without install
    measures differently, and the store does not open for it."""
    if not os.path.exists(paths.sealed_mark):
        raise AdminError("there is no sealed store to open: the vault uses its plain one. vault-admin seal seals it")
    word = measurement(paths)
    pcr_set(host, word)
    try:
        code, text = host.run(seal_commands(paths)["decrypt"])
    finally:
        pcr_close(host)
    if code:
        said = (text.strip().splitlines() or [""])[-1][:200]
        raise AdminError("the sealed store does not open on this boot (%s): the vault's installed files, or "
                         "Secure Boot's state, are not the ones it was sealed with. %s" % (said, vault.reopen(paths)))
    try:
        # What systemd-creds says on stderr comes after it.
        blob, _ = json.JSONDecoder().raw_decode(text)
    except ValueError:
        raise AdminError("the sealed store opened to something that is not the vault's")
    # It opened, so this is the vault it is sealed to, whatever is on record:
    # a seal stopped before its mark leaves an older one.
    open_store(paths, host, blob, word)
    print("The store is open for this boot.", file=out)


# --- the command line ---------------------------------------------------------

def parser():
    p = argparse.ArgumentParser(prog="vault-admin")
    sub = p.add_subparsers(dest="command", required=True)
    i = sub.add_parser("init")
    i.add_argument("--signer", required=True)
    i.add_argument("--sudo")
    i.add_argument("--checkout")
    i.add_argument("--unsafe-machine", action="store_true")
    s = sub.add_parser("install")
    s.add_argument("archive", nargs="?")
    s.add_argument("signature", nargs="?")
    s.add_argument("--unsigned")
    sub.add_parser("add").add_argument("policy")
    c = sub.add_parser("add-caller")
    c.add_argument("name")
    c.add_argument("key")
    c.add_argument("--products")
    m = sub.add_parser("import")
    m.add_argument("product")
    m.add_argument("file")
    sub.add_parser("deploy-key").add_argument("product")
    k = sub.add_parser("set-key")
    k.add_argument("product")
    k.add_argument("key")
    sub.add_parser("tools")
    sub.add_parser("seal").add_argument("--discard", action="store_true")
    sub.add_parser("unseal")
    return p


COMMANDS = {"init": cmd_init, "install": cmd_install, "add": cmd_add, "add-caller": cmd_add_caller,
            "import": cmd_import, "deploy-key": cmd_deploy_key, "set-key": cmd_set_key, "tools": cmd_tools, "seal": cmd_seal, "unseal": cmd_unseal}


def main(argv, root="/", host=None, environ=None, out=None):
    environ = dict(os.environ if environ is None else environ)
    out = out or sys.stdout
    host = host or Host()
    a = parser().parse_args(argv)
    if root == "/" and os.geteuid() != 0:
        print("vault-admin: run it as root, through sudo", file=sys.stderr)
        return vault.REFUSED
    os.umask(0o022)
    try:
        COMMANDS[a.command](a, vault.Paths(root), host, environ, out)
    except (AdminError, vault.Refusal) as e:
        print("vault-admin: %s" % shown(e), file=out)
        return vault.REFUSED
    except OSError as e:
        print("vault-admin: %s: %s" % (getattr(e, "filename", "") or "", e.strerror), file=out)
        return 1
    except KeyboardInterrupt:
        print("\nvault-admin: stopped", file=out)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
