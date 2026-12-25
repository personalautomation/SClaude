#!/usr/bin/env python3
# The vault program (vault/vault.py), run unprivileged in a temporary root
# with a fake runner in place of its tools: the protocol's command line and
# ssh's, callers and policy, the list of reads and their flags, masking
# (a value split across chunks too), trees that arrive as data and the
# attacks on unpacking them (a .git anywhere, no commit named, a real git
# kept from a tree's own repository), the fetched tree of the protected branch, the
# self-check, the audit holding no value, hand-over, the integrity line, and
# --actions as the ship workflow runs it, and refused off a runner and
# through the installed entry point.

import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAULT_DIR = os.path.join(ROOT_DIR, "vault")
sys.path.insert(0, os.path.join(ROOT_DIR, "vault"))
import vault  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

UID = os.getuid()
# The vault refuses to run from files its group may write, rightly; the bench's
# world is made under the usual 022 whatever the machine's umask (002 on many
# Linux desktops would turn every check red).
os.umask(0o022)
SHA = "a" * 40
OTHER = "b" * 40
VALUES = {"VERCEL_RO": "vercel-read-0123456789", "VERCEL_RW": "vercel-write-ABCDEFGHIJ",
          "VERCEL_PREVIEW": "vercel-preview-KLMNOPQR", "SB_TOKEN": "supabase-token-STUVWX",
          "SB_PW_PREVIEW": "db-password-preview-1", "SB_DEV": "supabase-dev-YZ987654"}
POLICY = {
    "id": "demo", "repository": "https://example.invalid/demo.git", "protected": "main",
    "targets": {"preview": {"vercel_org_id": "org_1", "vercel_project_id": "prj_1", "supabase_project_ref": "refpreview"},
                "production": {"vercel_org_id": "org_1", "vercel_project_id": "prj_1",
                               "supabase_project_ref": "refprod", "protected": True},
                "dev": {"supabase_project_ref": "refdev"}},
    "keys": {"vercel-ro": {"service": "vercel", "rights": "read", "var": "VERCEL_RO"},
             "vercel-rw": {"service": "vercel", "rights": "write", "scope": "production", "var": "VERCEL_RW"},
             "vercel-preview": {"service": "vercel", "rights": "write", "scope": "preview", "var": "VERCEL_PREVIEW"},
             "supabase": {"service": "supabase", "rights": "write", "var": "SB_TOKEN"},
             "db-preview": {"service": "supabase", "rights": "write", "scope": "preview", "var": "SB_PW_PREVIEW",
                            "as": "SUPABASE_DB_PASSWORD"},
             "supabase-dev": {"service": "supabase", "rights": "write", "scope": "dev", "var": "SB_DEV",
                              "handover": True}},
    "approve": "none",
}


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    os.chmod(path, mode)


def make_root():
    root = tempfile.mkdtemp(prefix="vault-bench-")
    p = vault.Paths(root)
    version = os.path.join(p.opt, "0.1.0")
    for tool in ("vercel", "supabase", "git"):
        write(os.path.join(version, "tools", "bin", tool), "#!/bin/sh\nexit 0\n", 0o755)
    os.symlink("0.1.0", p.current)
    write(os.path.join(p.products, "demo.json"), json.dumps(POLICY))
    write(p.callers, json.dumps({"alice": {"products": ["demo"]}, "bob": {"products": ["*"]},
                                 "carol": {"products": ["other"]}}))
    write(os.path.join(p.store, "demo.env"), "".join(vault.env_line(k, v) for k, v in VALUES.items()), 0o600)
    return root, p


ROOT, P = make_root()


class Fake:
    """The runner: records each child it was asked to start, and answers by
    the first rule whose test takes the argv."""

    def __init__(self, rules=()):
        self.calls, self.rules = [], list(rules)

    def __call__(self, argv, env, cwd, on_out, on_err, stdin):
        seen = sorted(os.listdir(cwd)) if cwd and os.path.isdir(cwd) else []
        self.calls.append({"argv": argv, "env": env, "cwd": cwd, "stdin": stdin, "files": seen})
        answer = (b"", b"", 0)
        for test, reply in self.rules:
            if test(argv):
                answer = reply(argv, cwd) if callable(reply) else reply
                break
        out, err, code = answer
        for chunk in out if isinstance(out, list) else [out]:
            on_out(chunk)
        for chunk in err if isinstance(err, list) else [err]:
            on_err(chunk)
        return code

    def tools(self):
        return [c for c in self.calls if not c["argv"][0].endswith("/git")]


def run(argv, environ=None, stdin=b"", runner=None, programs=None):
    out, err = io.BytesIO(), io.BytesIO()
    runner = runner if runner is not None else Fake()
    code = vault.main(argv, root=ROOT, environ={"SUDO_USER": "alice"} if environ is None else environ,
                      stdin=io.BytesIO(stdin), stdout=out, stderr=err, runner=runner, owner=UID,
                      programs=programs or [P.current])
    text = out.getvalue().decode()
    last = text.rstrip("\n").splitlines()[-1] if text.strip() else ""
    res = json.loads(last[len(vault.RESULT):]) if last.startswith(vault.RESULT) else None
    return code, text, err.getvalue().decode(), res, runner


def tar_of(files, sha=None, extra=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT,
                      pax_headers={"comment": sha} if sha else None) as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
        for info in extra or []:
            tf.addfile(info, io.BytesIO(b"x" * info.size) if info.isreg() else None)
    return buf.getvalue()


def inspected(target="production", project="prj_1", raw=None):
    """A rule answering `vercel api /v13/deployments/<deployment>`, in the
    shape the hosting gave a real run: the project as an object."""
    reply = raw if raw is not None else json.dumps({"id": "dpl_1", "target": target,
                                                    "project": {"id": project, "name": "demo"}}).encode()
    return (lambda a: a[1:2] == ["api"] and a[2].startswith("/v13/deployments/"), (reply, b"", 0))


def info(name, kind, link="", size=0, mode=0o644):
    i = tarfile.TarInfo(name)
    i.type, i.linkname, i.size, i.mode = kind, link, size, mode
    return i


# --- version, unknowns, callers, policy ---------------------------------------
code, text, err, res, _ = run(["version"])
check("version: exit 0", code, 0)
check("version: protocol", res and res["protocol"], 1)
check_true("version: names its operations", res and "deploy-prod" in res["operations"] and "hand-over" in res["operations"])
code, _, _, res, _ = run(["demo", "launch-rockets"])
check("unknown operation: exit 4", code, 4)
check_true("unknown operation: said", res and "not known" in res.get("refused", ""))
code, _, _, res, _ = run(["--protocol", "2", "demo", "status"])
check("newer protocol: exit 4", code, 4)
code, _, _, res, _ = run(["demo", "status"], environ={"SUDO_USER": "mallory"})
check("unlisted caller: refused", (code, "not a caller" in res["refused"]), (3, True))
code, _, _, res, _ = run(["demo", "status"], environ={"SUDO_USER": "carol"})
check("caller of another product: refused", code, 3)
code, _, _, res, _ = run(["nothing", "status"], environ={"SUDO_USER": "bob"})
check("unknown product: refused", (code, "no product" in res["refused"]), (3, True))
code, text, _, res, _ = run(["demo", "status"])
check("status: done", code, 0)
check_true("status: names keys, no value", "vercel-ro" in text and not any(v in text for v in VALUES.values()))
check_true("status: says it is a preview", "preview" in text)
check_true("status: each tool with its pinned version", "tool supabase ?: installed" in text, text)
check_true("status: no root group said for a caller in none", "root by its own documentation" not in text, text)
looked = []
real_groups, vault.root_groups = vault.root_groups, lambda user: looked.append(user) or ["lxd"]
code, text, _, res, _ = run(["demo", "status"])
check_true("status: a sudo caller's root group, looked up now, said",
           looked == ["alice"] and "alice is in the lxd group" in text and "protects nothing" in text, text)
code, text, _, res, _ = run(["--caller", "bob"], environ={"SSH_ORIGINAL_COMMAND": "demo status"})
check_true("status over ssh: the caller is no user of this machine, no group looked up",
           looked == ["alice"] and "lxd" not in text, text)
vault.root_groups = real_groups
check("root groups of a user that does not exist", vault.root_groups("no-such-user-here"), [])
shutil.copyfile(os.path.join(VAULT_DIR, "tools.lock"), os.path.join(P.current, "tools.lock"))
os.rename(os.path.join(P.tools, "supabase"), os.path.join(P.tools, "supabase.away"))
code, text, _, res, _ = run(["demo", "status"])
lock = vault.read_lock(os.path.join(VAULT_DIR, "tools.lock"))
check_true("status: a tool missing, with the line that installs it",
           "tool supabase %s: MISSING — run: sudo vault-admin tools" % lock["supabase-linux-amd64"]["version"] in text
           and "tool vercel %s: installed" % lock["vercel"]["version"] in text, text)
os.rename(os.path.join(P.tools, "supabase.away"), os.path.join(P.tools, "supabase"))
os.remove(os.path.join(P.current, "tools.lock"))
table = vault.load_table()
check("table: the protocol's operations",
      sorted(table["operations"]), sorted(["version", "vercel-read", "supabase-read", "deploy-preview", "deploy-prod",
                                           "promote", "rollback", "db-push", "hand-over", "status", "audit"]))
for bad, why in [({**POLICY, "approve": "maybe"}, "approve"),
                 ({**POLICY, "repository": "-uupload-pack=evil"}, "repository"),
                 ({**POLICY, "keys": {"x": {"service": "ftp", "rights": "read", "var": "X"}}}, "service"),
                 ({**POLICY, "keys": {"x": {"service": "vercel", "rights": "read", "var": "X", "scope": "mars"}}}, "scope"),
                 ({**POLICY, "targets": {**POLICY["targets"], "dev": {"vercel_org_id": "a b"}}}, "target value"),
                 ({**POLICY, "repository": "https://example.invalid/r.git\x1b[2K\x1b[1A"}, "an escape in the repository"),
                 ({**POLICY, "repository": "https://example.invalid/\u202egit.r"}, "a bidi override in the repository"),
                 ({**POLICY, "keys": {"k\x1b[31m": {"service": "vercel", "rights": "read", "var": "X"}}}, "an escape in a key name"),
                 ({**POLICY, "keys": {"Key One": {"service": "vercel", "rights": "read", "var": "X"}}}, "a key name not a name"),
                 ({**POLICY, "keys": {"k": {"service": "vercel", "rights": "read", "var": "X", "as": "A\rB"}}}, "an as not a variable"),
                 ({**POLICY, "keys": {"k": {"service": "vercel", "rights": "read", "var": "X", "note": "\x07"}}}, "a bell anywhere"),
                 ({**POLICY, "targets": {**POLICY["targets"], "dev\x1b": {}}}, "an escape in a target name"),
                 ({**POLICY, "repository": "https://example.invalid/r.git\u2800\u2800"}, "a blank braille sign in the repository"),
                 ({**POLICY, "repository": "https://example.invalid/\u3164r.git"}, "a Hangul filler in the repository"),
                 ({**POLICY, "repository": "https://example.invalid/" + "r" * 300}, "a repository past 300 characters"),
                 ({**POLICY, "protected": "main\u2800"}, "a blank sign in the protected branch"),
                 ({**POLICY, "keys": {"k": {"service": "vercel", "rights": "read", "var": "X", "note": "n" * 201}}},
                  "a string past 200 characters")]:
    try:
        vault.validate_policy(bad, table)
        check_true("policy refused: " + why, False)
    except vault.Refusal:
        check_true("policy refused: " + why, True)

# --- reads, the list and its flags --------------------------------------------
code, text, err, res, fake = run(["demo", "vercel-read", "--", "env", "ls"], environ={"SUDO_USER": "alice", "LEAK": "1"})
call = fake.tools()[0] if fake.tools() else {"argv": [], "env": {}}
check("read: done", code, 0)
check("read: the vault's own tool", call["argv"], [os.path.join(P.current, "tools", "bin", "vercel"), "env", "ls"])
check("read: weakest key that reaches preview", call["env"].get("VERCEL_TOKEN"), VALUES["VERCEL_RO"])
check("read: preview's project by default", call["env"].get("VERCEL_PROJECT_ID"), "prj_1")
check_true("read: nothing of the caller's environment", "LEAK" not in call["env"] and "SUDO_USER" not in call["env"])
check("read: PATH is the tools'", call["env"]["PATH"].split(":")[0], P.tools)
code, _, _, _, fake = run(["demo", "vercel-read", "--scope", "production", "--", "ls", "--prod"])
check("read --scope production: done", code, 0)
check("read --scope production: read key", fake.tools()[0]["env"]["VERCEL_TOKEN"], VALUES["VERCEL_RO"])
code, _, _, res, _ = run(["demo", "vercel-read", "--scope", "mars", "--", "ls"])
check("read --scope unknown: refused", code, 3)

refused = [["--", "ls", "--token", "x"], ["--", "ls", "--token=x"], ["--", "ls", "--debug"], ["--", "--scope", "team", "ls"],
           ["--", "deploy"], ["--", "env", "pull"], ["--", "project", "inspect"], ["--", "ls", "--environment", "staging"],
           ["--", "ls", "a", "b"], ["--", "ls", "--", "x"], ["--", "inspect"], ["--", "env", "ls", "--cwd", "/tmp"],
           ["--", "logs", "--follow"]]
for args in refused:
    code, _, _, res, fake = run(["demo", "vercel-read"] + args)
    check("refused read: %s" % " ".join(args), (code, fake.tools()), (3, []))
for args in (["--", "ls", "--environment", "production"], ["--", "ls", "--environment=preview"],
             ["--", "inspect", "https://x.vercel.app", "--logs"], ["--", "--no-color", "whoami"],
             ["--", "project", "inspect", "app"], ["env", "ls"]):
    code, _, _, _, _ = run(["demo", "vercel-read"] + args)
    check("allowed read: %s" % " ".join(args), code, 0)
code, _, _, _, fake = run(["demo", "supabase-read", "--", "branches", "list", "-o", "json"])
check("supabase project-ref read: the ref appended", fake.tools()[0]["argv"][-2:], ["--project-ref", "refpreview"])
code, _, _, _, fake = run(["demo", "supabase-read", "--", "migration", "list"])
check("supabase linked read: link first, then --linked",
      [c["argv"][1:] for c in fake.tools()], [["link", "--project-ref", "refpreview"], ["migration", "list", "--linked"]])
check("supabase linked read: the db password of the target",
      fake.tools()[0]["env"].get("SUPABASE_DB_PASSWORD"), VALUES["SB_PW_PREVIEW"])
code, _, _, _, fake = run(["demo", "supabase-read", "--", "migration", "list", "--linked"])
check("supabase linked read: the caller's own --linked taken, once",
      (code, fake.tools()[-1]["argv"][1:] if fake.tools() else None), (0, ["migration", "list", "--linked"]))
code, _, _, _, _ = run(["demo", "supabase-read", "--", "projects", "list", "-o", "env"])
check("supabase -o env: refused", code, 3)
code, _, _, _, _ = run(["demo", "supabase-read", "--", "db", "push"])
check("supabase db push as a read: refused", code, 3)
code, _, _, _, _ = run(["demo", "supabase-read", "--", "functions", "list", "--project-ref", "other"])
check("supabase --project-ref from the caller: refused", code, 3)

# --- masking, the result line and exit codes ----------------------------------
v = VALUES["VERCEL_RO"]
split = Fake([(lambda a: True, ([b"token " + v[:7].encode(), v[7:].encode() + b" and more\nlast " + v.encode()],
                                 [v[:3].encode(), v[3:].encode() + b"\n"], 7))])
code, text, err, res, _ = run(["demo", "vercel-read", "--", "whoami"], runner=split)
check_true("mask: a value split across chunks is masked", v not in text and "token ***" in text, text)
check_true("mask: the last line without a newline is masked", "last ***" in text, text)
check_true("mask: stderr too", v not in err and "***" in err, err)
check("exit: the tool's own", code, 7)
check("result: ok false, exit 7", (res["ok"], res["exit"]), (False, 7))
check_true("result: the last line of stdout", text.rstrip("\n").splitlines()[-1].startswith(vault.RESULT))
lines = []
m = vault.Masker(["SECRETVALUE123"], lines.append)
m.feed(b"x" * (vault.Masker.LIMIT + 10) + b"SECRET")
m.feed(b"VALUE123 tail")
m.close()
check_true("mask: a long line without line ends, the value across the cut", b"SECRETVALUE" not in b"".join(lines)
           and b"***" in b"".join(lines))
lines = []
m = vault.Masker(["line1-secret\nline2-secret"], lines.append)
m.feed(b"x line1-secret\n")
m.feed(b"line2-secret y\n")
m.close()
check("mask: a value with a line end in it, in two chunks", b"".join(lines), b"x *** y\n")
m = vault.Masker(["abc", "abcdefgh", "abcdefghijkl"], lines.append)
check("mask: longest first, short values left", m.mask(b"abcdefghijkl abcdefgh abc"), b"*** *** abc")

# --- the audit ----------------------------------------------------------------
code, _, _, res, _ = run(["demo", "vercel-read", "--", "inspect", VALUES["VERCEL_RW"]])
with open(P.audit) as fh:
    audit_text = fh.read()
rows = [json.loads(r) for r in audit_text.splitlines()]
check_true("audit: no value, even one the caller sent", not any(x in audit_text for x in VALUES.values()))
check_true("audit: caller, product, operation, verdict, exit",
           all(k in rows[-1] for k in ("caller", "product", "operation", "verdict", "exit", "arguments")))
check("audit: refusals too", any(r.get("verdict") == "refused" for r in rows), True)
code, text, _, _, _ = run(["demo", "audit", "--last", "2"])
check("audit op: the product's last rows", len([x for x in text.splitlines() if x.startswith("{")]), 2)

# --- trees that arrive as data ------------------------------------------------
def unpacked(data, **kw):
    dest = tempfile.mkdtemp(dir=ROOT)
    try:
        vault.unpack(io.BytesIO(data), dest, **kw)
        return None, dest
    except vault.Refusal as e:
        return str(e), dest


attacks = {
    "absolute path": tar_of({"/etc/x": b"x"}),
    "dot-dot": tar_of({"a/../../x": b"x"}),
    "absolute link": tar_of({}, extra=[info("l", tarfile.SYMTYPE, "/etc/passwd")]),
    "link out": tar_of({}, extra=[info("d/l", tarfile.SYMTYPE, "../../x")]),
    "link moved out later": tar_of({}, extra=[info("a", tarfile.SYMTYPE, "sub/../outside"), info("sub", tarfile.SYMTYPE, ".")]),
    "write through a link": tar_of({}, extra=[info("l", tarfile.SYMTYPE, "."), info("l/x", tarfile.REGTYPE, size=1)]),
    "device": tar_of({}, extra=[info("dev", tarfile.CHRTYPE)]),
    "fifo": tar_of({}, extra=[info("fifo", tarfile.FIFOTYPE)]),
    "hard link out": tar_of({}, extra=[info("h", tarfile.LNKTYPE, "/etc/passwd")]),
    "hard link in": tar_of({}, extra=[info("a", tarfile.REGTYPE, size=1), info("h", tarfile.LNKTYPE, "a")]),
    "write through a link in another case": tar_of({}, extra=[info("l", tarfile.SYMTYPE, "."),
                                                            info("L/x", tarfile.REGTYPE, size=1)]),
    "twice": tar_of({}, extra=[info("a", tarfile.REGTYPE, size=1), info("a", tarfile.REGTYPE, size=1)]),
    "not a tar": b"plain text, not an archive" * 40,
}
for name, data in attacks.items():
    why, _ = unpacked(data)
    check_true("tar refused: " + name, why is not None, "unpacked")
for name, data in {
        ".git directory": tar_of({".git/config": b"[core]\n\tfsmonitor = touch /tmp/x\n", "a": b"x"}),
        ".git in a subdirectory": tar_of({"sub/.git/hooks/post-checkout": b"x"}),
        "a .git file (gitfile)": tar_of({"sub/.git": b"gitdir: ../evil\n"}),
        "a .git link": tar_of({}, extra=[info(".git", tarfile.SYMTYPE, "evil")]),
        "a .git directory entry": tar_of({}, extra=[info("deep/er/.git", tarfile.DIRTYPE)]),
        ".GIT, as a Mac's disk takes it": tar_of({".GIT/config": b"x"})}.items():
    why, _ = unpacked(data)
    check_true("tar refused: " + name, why is not None and ".git" in why, why)
why, _ = unpacked(tar_of({".gitignore": b"x", "a/.github/w.yml": b"x", ".gitmodules": b""}))
check("tar: .gitignore, .github, .gitmodules are files like any", why, None)
why, _ = unpacked(tar_of({"a": b"x"}), expect_sha=SHA)
check_true("tar refused: no commit named when one is expected", why is not None and "names no commit" in why, why)
why, _ = unpacked(tar_of({"big": b"x" * 2000}), limit=1000)
check_true("tar refused: oversize", why is not None and "larger" in why, why)
why, _ = unpacked(tar_of({"a": b"x"}, sha=OTHER), expect_sha=SHA)
check_true("tar refused: another commit's", why is not None and "commit" in why, why)
why, _ = unpacked(tar_of({}), expect_sha=SHA)
check_true("tar refused: an empty stream names no commit", why is not None and "names no commit" in why, why)
why, dest = unpacked(tar_of({"src/app.txt": b"hello"}, sha=SHA,
                            extra=[info("bin/tool", tarfile.REGTYPE, size=3, mode=0o4755),
                                   info("src/link", tarfile.SYMTYPE, "app.txt")]), expect_sha=SHA)
check("tar: a good tree unpacks", why, None)
check("tar: setuid dropped", stat.S_IMODE(os.stat(os.path.join(dest, "bin", "tool")).st_mode) & 0o7000, 0)
check("tar: a link inside kept", os.readlink(os.path.join(dest, "src", "link")), "app.txt")

GIT = shutil.which("git")
if GIT:
    hostile = tempfile.mkdtemp(dir=ROOT)
    mark = os.path.join(ROOT, "fsmonitor-ran")
    plain = {"PATH": os.path.dirname(GIT), "HOME": hostile, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    subprocess.run([GIT, "init", "-q"], cwd=hostile, env=plain, check=True)
    subprocess.run([GIT, "config", "core.fsmonitor", "touch %s; false" % mark], cwd=hostile, env=plain, check=True)
    probe = vault.Call(vault.load_table(), io.BytesIO(), io.BytesIO(), None, {}, None, False, P)
    for argv in (["status"], ["rev-parse", "--show-toplevel"]):
        env = dict(probe.env({}), PATH=os.path.dirname(GIT))
        subprocess.run([GIT] + argv, cwd=hostile, env=env, capture_output=True)
    probe.cleanup()
    check("a real git in a tree with its own .git and the vault's environment: its config never runs",
          os.path.exists(mark), False)
    subprocess.run([GIT, "status"], cwd=hostile, env=plain, capture_output=True)
    check("a real git: the same tree runs it without that environment (the check has teeth)", os.path.exists(mark), True)
    shutil.rmtree(hostile)

# --- deploy-preview: the tree is data -----------------------------------------
tree = tar_of({"index.html": b"<p>hi</p>", ".vercel/project.json": b'{"projectId":"elsewhere"}'}, sha=SHA)
code, text, _, res, fake = run(["demo", "deploy-preview", "--sha", SHA], stdin=tree,
                               runner=Fake([(lambda a: a[1:2] == ["deploy"],
                                             (b"https://demo-abc.vercel.app\n", b"", 0))]))
d = fake.tools()[0] if fake.tools() else {"argv": [], "env": {}, "files": []}
check("deploy-preview: done", code, 0)
check("deploy-preview: vercel deploy, not --prod", d["argv"][1:3] + ["--prod" in d["argv"]], ["deploy", "--yes", False])
check("deploy-preview: the preview key", d["env"].get("VERCEL_TOKEN"), VALUES["VERCEL_PREVIEW"])
check("deploy-preview: the tree's own link is not read", d["files"], ["index.html"])
gitdir = d["env"].get("GIT_DIR", "")
check_true("deploy-preview: git finds no repository in the tree: GIT_DIR an empty directory of the vault's, "
           "outside the tree", gitdir.startswith(P.work + os.sep) and not gitdir.startswith(d["cwd"]), (gitdir, d["cwd"]))
check("deploy-preview: url in the result", res.get("url"), "https://demo-abc.vercel.app")
code, _, _, _, _ = run(["demo", "deploy-preview", "--sha", "nope"], stdin=tree)
check("deploy-preview: a short sha refused", code, 3)
check("deploy-preview: the work directory removed", os.listdir(P.work), [])
linked = tar_of({"index.html": b"x", "conf/project.json": b'{"projectId":"elsewhere"}', "supabase/x.sql": b"1"}, sha=SHA,
                extra=[info(".vercel", tarfile.SYMTYPE, "conf"), info("supabase/.temp", tarfile.SYMTYPE, "../conf")])
temp_left = []
code, _, _, _, fake = run(["demo", "deploy-preview", "--sha", SHA], stdin=linked,
                          runner=Fake([(lambda a: True, lambda a, cwd: temp_left.append(
                              os.path.lexists(os.path.join(cwd, "supabase", ".temp"))) or (b"", b"", 0))]))
d = fake.tools()[0] if fake.tools() else {"files": []}
check("deploy-preview: a linked .vercel is removed, its target kept", (code, d["files"]), (0, ["conf", "index.html", "supabase"]))
check("deploy-preview: a linked supabase/.temp is removed", temp_left, [False])
envs_left = []
code, _, _, _, fake = run(["demo", "deploy-preview", "--sha", SHA],
                          stdin=tar_of({"index.html": b"x", "supabase/.env": b"SUPABASE_X=1",
                                        "supabase/.env.local": b"SUPABASE_X=2", "supabase/x.sql": b"1"}, sha=SHA),
                          runner=Fake([(lambda a: True, lambda a, cwd: envs_left.append(
                              sorted(os.listdir(os.path.join(cwd, "supabase")))) or (b"", b"", 0))]))
check("deploy-preview: the tree's supabase/.env files are removed", (code, envs_left), (0, [["x.sql"]]))


# --- deploy-prod: the fetched tree --------------------------------------------
def git_fake(head=SHA, log=b"", tree_bytes=None, extra=()):
    def is_git(sub):
        return lambda a: a[0].endswith("/git") and sub in a
    return Fake(list(extra) + [
        (is_git("rev-parse"), (head.encode() + b"\n", b"", 0)),
        (is_git("archive"), (tree_bytes if tree_bytes is not None else tar_of({"app.js": b"1"}, sha=head), b"", 0)),
        (is_git("log"), (log, b"", 0)),
        inspected(),
        (lambda a: a[1:2] == ["deploy"], (b"https://demo-prod.vercel.app\n", b"", 0)),
    ])


code, _, _, res, fake = run(["demo", "deploy-prod", "--sha", OTHER], runner=git_fake())
check("deploy-prod: another head refused", (code, "not the" in res["refused"]), (3, True))
check("deploy-prod: nothing deployed then", fake.tools(), [])
code, _, _, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake())
d = fake.tools()[0] if fake.tools() else {"argv": [], "env": {}, "files": []}
check("deploy-prod: done", code, 0)
check("deploy-prod: --prod from the fetched tree", ("--prod" in d["argv"], d["files"]), (True, ["app.js"]))
check("deploy-prod: the production key", d["env"].get("VERCEL_TOKEN"), VALUES["VERCEL_RW"])
check("deploy-prod: no alias line from the deploy (production domains not assigned, as after a rollback): "
      "the new deployment promoted", [c["argv"][1:] for c in fake.tools()][1:],
      [["promote", "demo-prod.vercel.app", "--yes"]])
pathed = (lambda a: a[1:2] == ["deploy"], (b"https://demo-prod.vercel.app//other.vercel.app\n", b"", 0))
code, _, err, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake(extra=[pathed]))
check_true("deploy-prod: a printed url with a path is not promoted, said",
           code == 1 and [c["argv"][1] for c in fake.tools()] == ["deploy"] and "promote it by hand" in err, err)
deployed = (lambda a: a[1:2] == ["deploy"], (b"https://demo-prod.vercel.app\n", b"Aliased: https://demo.example [1s]\n", 0))
code, _, _, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake(extra=[deployed]))
check("deploy-prod: aliased by the deploy itself: no promote", (code, [c["argv"][1] for c in fake.tools()]), (0, ["deploy"]))
for answer, want, why in [((b"", b"Error: deployment is already the current production deployment\n", 1), 0, "already current"),
                          ((b"", b"Error: forbidden\n", 1), 1, "refused")]:
    promote = (lambda a: a[1:2] == ["promote"], answer)
    code, _, err, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake(extra=[promote]))
    check_true("deploy-prod: a promote after it %s: exit %d%s" % (why, want, ", said" if want else ""),
               code == want and (not want or "not live" in err), err)
gits = [c["argv"] for c in fake.calls if c["argv"][0].endswith("/git")]
check_true("deploy-prod: fetched into the vault's own clone",
           any("fetch" in a and POLICY["repository"] in a for a in gits)
           and all(os.path.join(P.clones, "demo.git") in a for a in gits if "fetch" in a))
check_true("deploy-prod: the vault's own git runs without GIT_DIR, the tool with it",
           not any("GIT_DIR" in c["env"] for c in fake.calls if c["argv"][0].endswith("/git"))
           and all("GIT_DIR" in c["env"] for c in fake.tools()), fake.calls)
check_true("deploy-prod: no deploy key, no ssh command",
           not any("GIT_SSH_COMMAND" in c["env"] for c in fake.calls))
deploy_key = os.path.join(P.deploy_keys, "demo")
write(deploy_key, "private key\n", 0o640)
code, _, _, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake())
fetch = [c for c in fake.calls if "fetch" in c["argv"]]
ssh = fetch[0]["env"].get("GIT_SSH_COMMAND", "") if fetch else ""
check_true("deploy-prod: the fetch uses the product's deploy key alone, the pinned host key, strictly",
           code == 0 and "-i %s " % deploy_key in ssh and "IdentitiesOnly=yes" in ssh and
           "UserKnownHostsFile=%s.known_hosts" % deploy_key in ssh and "StrictHostKeyChecking=yes" in ssh, ssh)
refused_fetch = (lambda a: a[0].endswith("/git") and "fetch" in a,
                 (b"", b"git@github.com: Permission denied (publickey).\r\nfatal: Could not read from remote "
                  b"repository.\n", 128))
code, _, _, res, fake = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake(extra=[refused_fetch]))
check_true("deploy-prod: a fetch the host refuses says the host's reason, nothing deployed",
           code == 3 and res["refused"].endswith("Permission denied (publickey).") and not fake.tools(), res)
check_true("deploy-prod: the key's ssh command is not used past the fetch",
           not any("GIT_SSH_COMMAND" in c["env"] for c in fake.calls if "fetch" not in c["argv"]))
os.remove(deploy_key)
for url, ok in [("https://example.invalid/" + "r" * 270, True), ("https://ghp_token123@github.com/o/r.git", False), ("https://user:pw@example.invalid/r.git", False),
                ("ssh://git:pw@github.com/o/r.git", False), ("git@github.com:o/r.git", True),
                ("ssh://git@github.com/o/r.git", True), ("https://github.com/o/r.git", True)]:
    try:
        vault.validate_policy({**POLICY, "repository": url}, table)
        check("repository %s" % url, True, ok)
    except vault.Refusal:
        check("repository %s" % url, False, ok)
check("status: userinfo stripped from an address", vault.without_userinfo("https://tok@host/r.git"), "https://host/r.git")
write(os.path.join(P.products, "demo.json"), json.dumps({**POLICY, "repository": "ssh://git@github.com/o/r.git"}))
code, text, _, _, _ = run(["demo", "status"])
check_true("status: the address shown without its user", "repository ssh://github.com/o/r.git" in text, text)
write(os.path.join(P.products, "demo.json"), json.dumps({**POLICY, "approve": "password"}))
code, _, _, res, _ = run(["demo", "deploy-prod", "--sha", SHA], runner=git_fake())
check_true("approve: password is refused in words", code == 3 and "phase 4" in res["refused"])
write(os.path.join(P.products, "demo.json"), json.dumps(POLICY))
code, _, _, res, fake = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=Fake([inspected()]))
check("promote: hosting asked first, with the production key",
      [(c["argv"][1:], c["env"].get("VERCEL_TOKEN"), c["env"].get("VERCEL_PROJECT_ID")) for c in fake.tools()][:1],
      [(["api", "/v13/deployments/demo-abc.vercel.app"], VALUES["VERCEL_RW"], "prj_1")])
check("promote: argv, the id of the deployment the hosting was asked about", fake.tools()[-1]["argv"][1:],
      ["promote", "dpl_1", "--yes"])
code, _, _, res, fake = run(["demo", "promote", "dpl_abc"], runner=Fake([inspected()]))
check("promote: the action takes the id of the record read, not the name sent", [c["argv"][1:3] for c in fake.tools()],
      [["api", "/v13/deployments/dpl_abc"], ["promote", "dpl_1"]])
for bad in ("https://preview-evil.vercel.app//prod-good.vercel.app", "https://demo-abc.vercel.app/x",
            "https://demo-abc.vercel.app/", "https://demo-abc.vercel.app?x=1", "https://demo-abc.vercel.app#x",
            "https://demo-abc.vercel.app/../x", "demo..vercel.app", "https://u@demo-abc.vercel.app",
            "http://demo-abc.vercel.app", "dpl_"):
    for verb in ("promote", "rollback"):
        code, _, _, res, fake = run(["demo", verb, bad], runner=Fake([inspected()]))
        check("%s %s refused before any tool runs" % (verb, bad), (code, fake.tools()), (3, []))
code, _, _, res, fake = run(["demo", "rollback", "dpl_abc"], runner=Fake([inspected()]))
check("rollback: argv as the orchestrator's own", fake.tools()[-1]["argv"][1:],
      ["rollback", "dpl_1", "--yes", "--timeout", "3m"])
for rule, why in [(inspected(None), "a preview"), (inspected("preview"), "a preview, named"),
                  (inspected(project="prj_other"), "another project's"), (inspected(raw=b"Error: not found"), "no JSON"),
                  (inspected(raw=b'{"target": "production"}'), "no project"), (inspected(raw=b"[1]"), "not an object")]:
    for verb in ("promote", "rollback"):
        code, _, _, res, fake = run(["demo", verb, "https://demo-abc.vercel.app"], runner=Fake([rule]))
        check("%s of %s refused" % (verb, why), (code, [c["argv"][1] for c in fake.tools()]), (3, ["api"]))
code, _, _, res, fake = run(["demo", "rollback", "--prod"])
check("rollback: a flag as the deployment refused", (code, fake.tools()), (3, []))

# --- a tool that cannot run ---------------------------------------------------
os.rename(os.path.join(P.tools, "vercel"), os.path.join(P.tools, "vercel.away"))
os.mkdir(os.path.join(P.tools, "vercel"))
code, _, _, res, fake = run(["demo", "vercel-read", "--", "whoami"])
check_true("tool: a directory is no tool", code == 3 and "no vercel" in res["refused"] and not fake.tools(), res)
os.rmdir(os.path.join(P.tools, "vercel"))
os.rename(os.path.join(P.tools, "vercel.away"), os.path.join(P.tools, "vercel"))


def unstartable(argv, env, cwd, on_out, on_err, stdin):
    raise PermissionError(13, "Permission denied")


code, text, _, res, _ = run(["demo", "vercel-read", "--", "whoami"], runner=unstartable)
check_true("tool: one that cannot start is a refusal with its result line",
           code == 3 and res and "could not be started" in res["refused"], text)
with open(P.audit) as fh:
    check("tool: one that cannot start is audited", json.loads(fh.read().splitlines()[-1]).get("verdict"), "refused")

# --- db-push ------------------------------------------------------------------
code, _, _, _, fake = run(["demo", "db-push", "--scope", "preview", "--sha", SHA],
                          stdin=tar_of({"supabase/migrations/1.sql": b"select 1;"}, sha=SHA))
check("db-push preview: link, then push",
      [c["argv"][1:] for c in fake.tools()], [["link", "--project-ref", "refpreview"], ["db", "push", "--linked", "--yes"]])
check("db-push preview: token and db password of preview",
      (fake.tools()[1]["env"].get("SUPABASE_ACCESS_TOKEN"), fake.tools()[1]["env"].get("SUPABASE_DB_PASSWORD")),
      (VALUES["SB_TOKEN"], VALUES["SB_PW_PREVIEW"]))
check_true("db-push preview: link and push run with git kept out of the tree",
           all(c["env"].get("GIT_DIR", "").startswith(P.work) for c in fake.tools()), fake.tools())
seen_files = []
code, _, _, _, fake = run(["demo", "db-push", "--scope", "preview", "--sha", SHA],
                          stdin=tar_of({"supabase/migrations/1.sql": b"select 1;", ".env": b"HTTPS_PROXY=x",
                                        ".ENV.local": b"x", "supabase/.Env": b"x", "envoy.txt": b"x"}, sha=SHA),
                          runner=Fake([(lambda a: True, lambda a, cwd: seen_files.append(
                              sorted(os.listdir(cwd)) + sorted(os.listdir(os.path.join(cwd, "supabase")))) or (b"", b"", 0))]))
check("db-push preview: the tree's .env files, root and supabase/, in any case, gone before the CLI runs",
      (code, seen_files[:1]), (0, [["envoy.txt", "supabase", "migrations"]]))
code, _, _, res, _ = run(["demo", "db-push", "--scope", "preview", "--sha", SHA],
                         stdin=tar_of({"supabase/.git/config": b"x"}, sha=SHA))
check_true("db-push preview: a tree with a .git refused", code == 3 and ".git" in res["refused"], res)
code, _, _, res, fake = run(["demo", "db-push", "--scope", "production", "--sha", OTHER], runner=git_fake())
check("db-push production: the head rule holds", (code, fake.tools()), (3, []))
code, _, _, res, _ = run(["demo", "db-push", "--scope", "mars", "--sha", SHA])
check("db-push: an unknown scope refused", code, 3)

# --- hand-over ----------------------------------------------------------------
code, text, _, res, _ = run(["demo", "hand-over", "supabase-dev"])
check("hand-over: a marked dev key", (code, 'SUPABASE_ACCESS_TOKEN="%s"' % VALUES["SB_DEV"] in text), (0, True))
code, text, _, res, _ = run(["demo", "hand-over", "vercel-rw"])
check_true("hand-over: an unmarked key refused", code == 3 and VALUES["VERCEL_RW"] not in text)
for k, why in [({"service": "vercel", "rights": "write", "scope": "dev", "var": "X", "handover": True}, "vercel write"),
               ({"service": "supabase", "rights": "write", "scope": "production", "var": "X", "handover": True}, "protected"),
               ({"service": "supabase", "rights": "write", "var": "X", "handover": True}, "no scope")]:
    try:
        vault.validate_policy({**POLICY, "keys": {"k": k}}, table)
        check_true("hand-over refused in the policy: " + why, False)
    except vault.Refusal:
        check_true("hand-over refused in the policy: " + why, True)
with open(P.audit) as fh:
    check_true("hand-over: the audit holds no value", VALUES["SB_DEV"] not in fh.read())

# --- ssh: the forced command and SSH_ORIGINAL_COMMAND -------------------------
code, _, _, res, fake = run(["--caller", "bob"], environ={"SSH_ORIGINAL_COMMAND": "demo vercel-read -- env ls"})
check("ssh: the request from the ssh command line", (code, fake.tools()[0]["argv"][1:]), (0, ["env", "ls"]))
code, _, _, _, _ = run(["--caller", "bob"], environ={"SSH_ORIGINAL_COMMAND": "vault demo status"})
check("ssh: a leading vault word taken", code, 0)
with open(P.audit) as fh:
    check("ssh: the caller in the audit", json.loads(fh.read().splitlines()[-1])["caller"], "bob")
for env, argv, why in [({}, ["--caller", "bob", "demo", "status"], "--caller without ssh"),
                       ({"SSH_ORIGINAL_COMMAND": "demo status"}, ["--caller", "bob", "demo", "status"], "words beside"),
                       ({"SSH_ORIGINAL_COMMAND": "--caller alice demo status"}, ["--caller", "bob"], "naming itself"),
                       ({"SSH_ORIGINAL_COMMAND": "demo vercel-read -- env ls; cat /etc/shadow"}, ["--caller", "bob"],
                        "a shell's words are words"),
                       ({"SSH_ORIGINAL_COMMAND": "demo 'status"}, ["--caller", "bob"], "unbalanced quote"),
                       ({"SSH_ORIGINAL_COMMAND": "demo status", "SUDO_USER": "alice"}, ["demo", "status"],
                        "ssh without the forced command")]:
    code, _, _, res, fake = run(argv, environ=env)
    check("ssh refused: " + why, (code, fake.tools()), (3, []))

# --- the self-check -----------------------------------------------------------
os.chmod(os.path.join(P.opt, "0.1.0"), 0o775)
code, _, _, res, fake = run(["demo", "status"])
check_true("self-check: a group-writable directory refused", code == 3 and "writable" in res["refused"], res)
os.chmod(os.path.join(P.opt, "0.1.0"), 0o755)
os.chmod(os.path.join(P.tools, "vercel"), 0o757)
code, _, _, res, _ = run(["demo", "status"])
check("self-check: a world-writable tool refused", code, 3)
os.chmod(os.path.join(P.tools, "vercel"), 0o755)
os.symlink("/etc", os.path.join(P.tools, "outside"))
code, _, _, res, _ = run(["demo", "status"])
check_true("self-check: a link out of the root refused", code == 3 and "outside" in res["refused"], res)
os.remove(os.path.join(P.tools, "outside"))
code, _, _, res, _ = run(["demo", "status"], programs=[P.current, sys.executable])
check("self-check: a program outside the root refused", code, 3)
check("self-check: wrong owner", bool(vault.unsafe([P.current], ROOT, owner=UID + 12345)) == (UID != 0), True)
code, _, _, _, _ = run(["demo", "status"])
check("self-check: clean again", code, 0)

# --- integrity ------------------------------------------------------------------
checkout = os.path.join(ROOT, "checkout")
write(os.path.join(checkout, "sclaude", "a.sh"), "old\n")
write(os.path.join(checkout, "sclaude", "b.sh"), "changed\n")
write(os.path.join(checkout, "sclaude", "c.sh"), "never published\n")
write(os.path.join(checkout, "docs", "x.md"), "notes\n")
write(os.path.join(checkout, "sclaude", "__pycache__", "a.pyc"), "bytes\n")
bh = vault.blob_hash
log = "".join([":000000 100644 %s %s A\0sclaude/a.sh\0" % ("0" * 40, bh(b"old\n")),
               ":100644 100644 %s %s M\0sclaude/a.sh\0" % (bh(b"old\n"), bh(b"new\n")),
               ":000000 100644 %s %s A\0sclaude/b.sh\0" % ("0" * 40, bh(b"published\n")),
               ":000000 100644 %s %s A\0docs/x.md\0" % ("0" * 40, bh(b"notes\n"))]).encode()
write(P.integrity, json.dumps({"mode": "warn", "repository": "https://example.invalid/sclaude.git",
                               "checkouts": {"alice": checkout}}))
code, _, err, res, fake = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
check("integrity warn: the operation runs", code, 0)
check_true("integrity warn: names what differs", "sclaude/b.sh" in err and "sclaude/c.sh (never published)" in err, err)
check_true("integrity warn: a file behind main passes, pycache is not compared",
           "sclaude/a.sh" not in err and "pyc" not in err and "docs/x.md" not in err, err)
check_true("integrity: compared in the vault's own clone",
           any(os.path.join(P.clones, "_sclaude.git") in c["argv"] for c in fake.calls))
with open(P.audit) as fh:
    check_true("integrity warn: in the audit", "integrity" in json.loads(fh.read().splitlines()[-1]))
write(P.integrity, json.dumps({"mode": "refuse", "repository": "https://example.invalid/sclaude.git",
                               "checkouts": {"alice": checkout}}))
code, _, _, res, fake = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
check("integrity refuse: a protected operation refused", (code, fake.tools()), (3, []))
code, _, err, _, _ = run(["demo", "vercel-read", "--", "whoami"], runner=git_fake(log=log))
check_true("integrity refuse: a read runs, with the warning", code == 0 and "integrity" in err)
code, _, _, _, _ = run(["--caller", "bob"], environ={"SSH_ORIGINAL_COMMAND": "demo promote https://d.vercel.app"},
                       runner=git_fake(log=log))
check("integrity: not compared over ssh", code, 0)
os.remove(os.path.join(checkout, "sclaude", "c.sh"))
write(os.path.join(checkout, "sclaude", "b.sh"), "published\n")
code, _, err, _, _ = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
check_true("integrity refuse: an unchanged checkout passes", code == 0 and "integrity" not in err, err)
if UID != 0:
    os.chmod(checkout, 0o000)
    code, _, err, res, _ = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
    check_true("integrity refuse: a checkout the vault cannot read is not a pass", code == 3 and "cannot read" in res["refused"], res)
    os.chmod(checkout, 0o755)
private = os.path.join(ROOT, "private-of-the-vault")
write(os.path.join(private, "secret-name.env"), "x\n")
os.symlink(private, os.path.join(checkout, "sclaude", "linked"))
os.symlink(private, os.path.join(checkout, "keepawake"))
code, _, err, res, _ = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
check_true("integrity: a linked directory is a difference, never walked into",
           code == 3 and "sclaude/linked (never published)" in err and "keepawake (a link)" in err
           and "secret-name" not in err, err)
os.remove(os.path.join(checkout, "sclaude", "linked"))
os.remove(os.path.join(checkout, "keepawake"))
shutil.rmtree(os.path.join(checkout, "sclaude"))
os.symlink(private, os.path.join(checkout, "sclaude"))
code, _, err, res, _ = run(["demo", "promote", "https://demo-abc.vercel.app"], runner=git_fake(log=log))
check_true("integrity: a published path through a link out is not read",
           code == 3 and "sclaude/a.sh (through a link out of the checkout)" in err and "secret-name" not in err, err)
os.remove(P.integrity)

# --- --actions, as the workflow runs it ---------------------------------------
work = tempfile.mkdtemp(dir=ROOT)
bindir = os.path.join(work, "bin")
for tool in ("vercel", "supabase"):
    write(os.path.join(bindir, tool), "#!/bin/sh\n", 0o755)
product = os.path.join(work, "product")
write(os.path.join(product, "index.html"), "hi")
write(os.path.join(product, ".vercel", "project.json"), "{}")
summary, rfile = os.path.join(work, "summary.md"), os.path.join(work, "result.txt")
AENV = {"PATH": bindir, "VERCEL_TOKEN": "actions-vercel-token-1", "SUPABASE_ACCESS_TOKEN": "actions-sb-token-22",
        "SUPABASE_DB_PASSWORD": "actions-db-password", "VERCEL_ORG_ID": "org_a", "VERCEL_PROJECT_ID": "prj_a",
        "SUPABASE_PROJECT_REF": "refa", "GITHUB_STEP_SUMMARY": summary, "RUNNER_TEMP": work, "GITHUB_ACTIONS": "true"}


def actions(op, sha, head, *args, runner=None):
    argv = ["--actions", op, "--tree", product, "--sha", sha, "--protected-head", head,
            "--result-file", rfile, "--"] + list(args)
    return run(argv, environ=AENV, runner=runner if runner is not None else
               Fake([(lambda a: a[1:2] == ["deploy"], (b"https://p.vercel.app\n", b"", 0))]))


code, text, _, res, fake = actions("deploy-prod", SHA, SHA)
d = fake.tools()[0] if fake.tools() else {"argv": [], "env": {}, "files": []}
check("actions deploy-prod: done", code, 0)
check("actions deploy-prod: the tool from PATH, --prod, in the tree",
      (d["argv"][0], "--prod" in d["argv"], d["cwd"]), (os.path.join(bindir, "vercel"), True, product))
check("actions: targets from the environment", (d["env"].get("VERCEL_ORG_ID"), d["env"].get("VERCEL_TOKEN")),
      ("org_a", "actions-vercel-token-1"))
check("actions: the tree's own link removed", d["files"], ["index.html"])
check("actions: the checkout's own git left to it, no GIT_DIR", "GIT_DIR" in d["env"], False)
with open(rfile) as fh:
    check_true("actions: the result file holds the line", fh.read().strip().startswith(vault.RESULT))
check("actions: the job's summary is the workflow's to write, from the result file", os.path.exists(summary), False)
check("actions: the url", res.get("url"), "https://p.vercel.app")
check("actions deploy-prod: not aliased by the deploy, promoted", [c["argv"][1:] for c in fake.tools()][1:],
      [["promote", "p.vercel.app", "--yes"]])
code, _, _, res, fake = actions("deploy-prod", SHA, OTHER)
check("actions: --sha not the protected head refused", (code, fake.tools()), (3, []))
code, _, _, res, fake = actions("deploy-prod", "", SHA, "--sha", SHA)
check("actions: the sha in the operation's arguments", code, 0)
code, _, _, res, fake = actions("deploy-prod", OTHER, SHA, "--sha", SHA)
check("actions: two shas that differ refused", code, 3)
code, _, _, res, fake = actions("deploy-preview", SHA, OTHER)
check("actions deploy-preview: any commit", (code, "--prod" in fake.tools()[0]["argv"]), (0, False))
check("actions deploy-preview: never promoted", [c["argv"][1] for c in fake.tools()], ["deploy"])
code, text, _, res, fake = actions("vercel-read", "", SHA, "--scope", "production", "--", "env", "ls",
                                   runner=Fake([(lambda a: True, (b"VERCEL actions-vercel-token-1\n", b"", 0))]))
check("actions read with --scope and an empty sha: done", (code, fake.tools()[0]["argv"][1:]), (0, ["env", "ls"]))
check_true("actions: the job's keys masked", "actions-vercel-token-1" not in text and "***" in text)
code, _, _, _, _ = actions("vercel-read", "", SHA, "--", "env", "ls")
check("actions read without --scope", code, 0)
code, _, _, _, _ = actions("vercel-read", "", SHA, "--scope", "staging", "--", "env", "ls")
check("actions read with an unknown scope refused", code, 3)
code, _, _, _, fake = actions("db-push", SHA, SHA, "--scope", "production")
check("actions db-push production at the head: link, push",
      (code, [c["argv"][1:3] for c in fake.tools()]), (0, [["link", "--project-ref"], ["db", "push"]]))
code, _, _, _, _ = actions("db-push", SHA, SHA, "--scope", "staging")
check("actions db-push: scope is preview or production", code, 3)
code, _, _, res, fake = actions("promote", "", SHA, "https://p.vercel.app", runner=Fake([inspected(project="prj_a")]))
check("actions promote with an empty sha", (code, fake.tools()[-1]["argv"][1:2]), (0, ["promote"]))
code, _, _, res, fake = actions("promote", "", SHA, "https://p.vercel.app", runner=Fake([inspected("preview", "prj_a")]))
check("actions promote of a preview refused", (code, [c["argv"][1] for c in fake.tools()]), (3, ["api"]))
code, _, _, res, fake = actions("rollback", "", SHA, "https://p.vercel.app", runner=Fake([inspected(project="prj_x")]))
check("actions rollback to another project's refused", code, 3)
os.symlink(work, os.path.join(product, "supabase"))
code, _, _, res, fake = actions("db-push", SHA, SHA, "--scope", "production")
check_true("actions: a tree whose supabase leads out refused", code == 3 and "leads out" in res["refused"], res)
os.remove(os.path.join(product, "supabase"))
write(os.path.join(product, ".vercel"), "a file")
code, _, _, _, fake = actions("deploy-prod", SHA, SHA)
check("actions: a .vercel file removed too", (code, fake.tools()[0]["files"]), (0, ["index.html"]))
code, _, _, res, _ = actions("hand-over", "", SHA, "x")
check("actions hand-over: the vault's alone, exit 4", code, 4)
code, _, _, res, _ = actions("version", "", SHA)
check_true("actions version", code == 0 and "hand-over" not in res["operations"] and "db-push" in res["operations"])
code, _, _, res, _ = run(["--actions", "vercel-read", "--bogus", "x", "--", "env", "ls"], environ=AENV)
check("actions: an unknown option refused", code, 3)
target_file = os.path.join(work, "a-file-of-the-vault-users")
write(target_file, "kept\n")
code, _, _, res, fake = run(["--actions", "version", "--result-file", target_file],
                            environ={k: v for k, v in AENV.items() if k not in ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY")})
check_true("actions: refused off a runner, no result line appended to the file named",
           code == 3 and "runner" in res["refused"] and open(target_file).read() == "kept\n" and not fake.calls, res)
entry = subprocess.run([sys.executable, os.path.join(VAULT_DIR, "bin", "vault"), "--actions", "version",
                        "--result-file", target_file], env=dict(os.environ, GITHUB_ACTIONS="true"),
                       capture_output=True, text=True)
last = (entry.stdout.strip().splitlines() or [""])[-1]
check_true("bin/vault: --actions never reaches actions_main, exit 4 with a result line, the file untouched",
           entry.returncode == 4 and last.startswith(vault.RESULT) and '"exit": 4' in last
           and open(target_file).read() == "kept\n", entry.stdout + entry.stderr)

# --- the TPM measurement and bytecode ---------------------------------------------
measured = tempfile.mkdtemp(dir=ROOT)
write(os.path.join(measured, "vault.py"), "x = 1\n")
before = vault.tree_digest(measured)
write(os.path.join(measured, "__pycache__", "vault.cpython-312.pyc"), "bytes")
write(os.path.join(measured, "stray.pyc"), "bytes")
check("measurement: bytecode is not measured", vault.tree_digest(measured), before)
for entry in ("vault", "vault-admin"):
    with open(os.path.join(ROOT_DIR, "vault", "bin", entry)) as fh:
        src = fh.read()
    check_true("bin/%s: no bytecode written, set before any import of the vault" % entry,
               "sys.dont_write_bytecode = True" in src and
               src.index("sys.dont_write_bytecode = True") < src.index("import vault"))

# --- tools.lock ---------------------------------------------------------------
lock = vault.read_lock(os.path.join(ROOT_DIR, "vault", "tools.lock"))
check_true("tools.lock: every line pinned by a sha256",
           lock and all(len(e["sha256"]) == 64 and int(e["sha256"], 16) >= 0 for e in lock.values()), lock)
check("tools.lock: a Supabase CLI for Linux and macOS on both architectures, one version",
      (sorted(n for n in lock if n.startswith("supabase-")), len({e["version"] for n, e in lock.items() if n != "vercel"})),
      (["supabase-linux-amd64", "supabase-linux-arm64", "supabase-macos-amd64", "supabase-macos-arm64"], 1))
check_true("tools.lock: each Supabase archive from its release, for its platform",
           all(e["source"] == "https://github.com/supabase/cli/releases/download/v%s/supabase_%s_%s.tar.gz"
               % (e["version"], e["version"], n[len("supabase-"):].replace("macos", "darwin").replace("-", "_"))
               for n, e in lock.items() if n.startswith("supabase-")), lock)
with open(os.path.join(VAULT_DIR, "tools", "vercel", "package-lock.json"), "rb") as fh:
    check("tools.lock: vercel pinned by its lockfile's sha256", lock["vercel"]["sha256"], hashlib.sha256(fh.read()).hexdigest())
with open(os.path.join(VAULT_DIR, "tools", "vercel", "package.json")) as fh:
    package = json.load(fh)
check("tools.lock: vercel's version is package.json's", lock["vercel"]["version"], package["dependencies"]["vercel"])
check("package.json: cli-support's stand-in is a native package of vercel's version", package.get("overrides"),
      {"@vercel/cli-support": "npm:@vercel/vc-native-win32-arm64@" + lock["vercel"]["version"]})
with open(os.path.join(VAULT_DIR, "tools", "vercel", "package-lock.json")) as fh:
    locked = {k: (v.get("name"), v["version"]) for k, v in json.load(fh)["packages"].items() if k}
check("package-lock.json: vercel, its native binaries and cli-support's stand-in, nothing else, of one version", locked,
      {"node_modules/" + n: ("@vercel/vc-native-win32-arm64" if n == "@vercel/cli-support" else None, lock["vercel"]["version"])
       for n in ["vercel", "@vercel/cli-support"] + ["@vercel/vc-native-" + p for p in (
           "darwin-arm64", "darwin-x64", "linux-arm64", "linux-arm64-musl", "linux-x64", "linux-x64-musl",
           "win32-arm64", "win32-x64")]})
placeholder = os.path.join(ROOT, "placeholder.lock")
write(placeholder, "# x\ntool PLACEHOLDER PLACEHOLDER somewhere\n")
check("tools.lock: a placeholder kept for the installer to refuse", vault.read_lock(placeholder)["tool"]["sha256"],
      "PLACEHOLDER")

shutil.rmtree(ROOT, ignore_errors=True)
finish()
