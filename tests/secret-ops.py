#!/usr/bin/env python3
#
# The secrets seam (sclaude/lib/core/secret_ops.py) and what sits behind its
# one test, "does this product's config name secrets.via":
#
#   * without `via` nothing changes: today's two forms of `secrets` (a file,
#     and an object with keys) give secrets_export the same variables and
#     no word more, the key broker runs the CLI itself with the file's key,
#     doctor's seam says nothing, and none of the fake sudo, ssh or gh is
#     started;
#   * with `via`: the vault's command line under a fake sudo (which plays the
#     real vault.main for `version`) and a fake ssh, the words quoted for the
#     remote side, a tree sent on stdin as a git archive; GitHub Actions under
#     a fake gh, a tree's commit pushed first to its hidden ref (a failed
#     push dispatches nothing; the ref dropped with the tree), and what the
#     person is told to do by hand; a `via` object sending production elsewhere; the result line
#     last and the protocol's exit codes; the refusals in words with their
#     help lines — no vault, a host that does not answer, an older vault, a
#     config sclaude does not read — never a fall back to a file;
#   * the key broker through the seam: a listed read sent as the table's
#     read, an off-list command refused and noted, a key the vault hands
#     over, shipping refused;
#   * secrets_export exports nothing with `via`, and a block's line keeps the
#     deployment the result line names; doctor's lines for a product with it.
#
# Run it with: python3 tests/secret-ops.py
import json
import os
import shlex
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib")
CORE = os.path.join(LIB, "core")
SEAM = os.path.join(CORE, "secret_ops.py")
BROKER = os.path.join(CORE, "key_broker.py")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401
import key_broker  # noqa: E402
import secret_ops  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "vault"))
import vault  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402

SHA_LEN = 40
TMP = tempfile.mkdtemp(prefix="secret-ops-")
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
LOG = os.path.join(TMP, "calls.jsonl")
SCENARIO = os.path.join(TMP, "scenario.json")

# The fake vault's way in, sudo or ssh alike: records its argv and how many
# bytes came on stdin, then answers from the scenario — the real vault.main
# for `version`, else the scenario's output, result and exit.
FAKE_WAY = r'''#!/usr/bin/env python3
import io, json, os, shlex, sys
argv = sys.argv[1:]
data = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""
kind = os.path.basename(sys.argv[0])
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({"way": kind, "argv": argv, "stdin": len(data)}) + "\n")
words = shlex.split(argv[-1]) if kind == "ssh" and argv else argv
sc = json.load(open(os.environ["FAKE_SCENARIO"]))
op = words[3] if len(words) > 3 else "?"
if op == "version" and sc.get("real_version"):
    sys.path.insert(0, os.environ["FAKE_VAULT_DIR"])
    import vault
    out = io.BytesIO()
    code = vault.main(words, root=os.environ["FAKE_ROOT"], environ={}, stdout=out, stderr=io.BytesIO(),
                      owner=os.getuid(), programs=[])
    sys.stdout.write(out.getvalue().decode())
    sys.exit(code)
sys.stdout.write(sc.get("out", ""))
if sc.get("result") is not None:
    sys.stdout.write("\nsclaude-result: " + json.dumps(dict({"protocol": 1, "operation": op}, **sc["result"])) + "\n")
sys.exit(sc.get("exit", 0))
'''

# The fake gh, as tests/ship-actions.py has it: the run shows up by the
# request word of its dispatch, completes at once, and its artifact holds
# the scenario's result line.
FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
st_path = os.environ["FAKE_GH_STATE"]
st = json.load(open(st_path)) if os.path.exists(st_path) else {}
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({"way": "gh", "argv": a}) + "\n")
sc = json.load(open(os.environ["FAKE_SCENARIO"]))
def done(out="", code=0):
    json.dump(st, open(st_path, "w"))
    sys.stdout.write(out)
    sys.exit(code)
if a[:1] == ["api"]:
    done("main\n") if a[-1] == ".default_branch" else done("", 1)
if a[:2] == ["workflow", "run"]:
    f = dict(a[i + 1].split("=", 1) for i in range(len(a)) if a[i] == "-f")
    st["title"] = "sclaude %s %s" % (f["operation"], f["request"])
    done()
if a[:2] == ["run", "list"]:
    done(json.dumps([{"databaseId": 42, "displayTitle": st.get("title"), "status": "completed",
                      "url": "https://github.com/acme/app/actions/runs/42"}]))
if a[:2] == ["run", "view"] and "--log" in a:
    done("job\tRun the operation\t2026-12-10T10:00:01.0000000Z deploying\n")
if a[:2] == ["run", "view"]:
    done(json.dumps({"status": "completed", "conclusion": "success", "url": "https://github.com/acme/app/actions/runs/42"}))
if a[:2] == ["run", "download"]:
    d = a[a.index("--dir") + 1]
    open(os.path.join(d, "r.txt"), "w").write("sclaude-result: " + json.dumps(dict({"protocol": 1}, **sc["result"])) + "\n")
    done()
done("", 1)
'''

# The CLIs a product without `via` runs itself: they print what they were
# given and the key they hold.
FAKE_CLI = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps({"way": os.path.basename(sys.argv[0]), "argv": sys.argv[1:],
                         "key": os.environ.get("VERCEL_TOKEN") or os.environ.get("SUPABASE_ACCESS_TOKEN")}) + "\n")
print("cli ran")
'''

for name, text in (("sudo", FAKE_WAY), ("ssh", FAKE_WAY), ("gh", FAKE_GH), ("vercel", FAKE_CLI), ("supabase", FAKE_CLI)):
    with open(os.path.join(BIN, name), "w") as fh:
        fh.write(text)
    os.chmod(os.path.join(BIN, name), 0o755)

ENV = dict(os.environ, FAKE_LOG=LOG, FAKE_SCENARIO=SCENARIO, FAKE_GH_STATE=os.path.join(TMP, "gh.json"),
           FAKE_VAULT_DIR=os.path.join(ROOT, "vault"), FAKE_ROOT=os.path.join(TMP, "vault-root"),
           SCLAUDE_VAULT_SUDO=os.path.join(BIN, "sudo"), SCLAUDE_VAULT_SSH=os.path.join(BIN, "ssh"),
           SCLAUDE_VAULT_GH=os.path.join(BIN, "gh"), PATH=BIN + os.pathsep + os.environ["PATH"])
# The person's own tokens, if their shell holds any, stay out of the bench.
for k in ("SCLAUDE_SESSION", "SCLAUDE_STEP_KIND", "CLAUDE_PROJECT_DIR", "REPO", "VERCEL_TOKEN", "VERCEL_RO", "OTHER",
          "SUPABASE_ACCESS_TOKEN", "VERCEL_ORG_ID", "VERCEL_PROJECT_ID"):
    ENV.pop(k, None)
os.environ.update({k: v for k, v in ENV.items() if k.startswith(("FAKE_", "SCLAUDE_VAULT_"))})


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True,
                          env=dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@t")).stdout.strip()


def product(secrets, name):
    repo = os.path.join(TMP, name)
    os.makedirs(os.path.join(repo, ".sclaude", "local", "feature"))
    os.makedirs(os.path.join(repo, ".secrets"))
    with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
        json.dump({"secrets": secrets, "environments": {"prod": {"env": ".env.prod", "protected": True}}}, fh)
    with open(os.path.join(repo, ".secrets", "env"), "w") as fh:
        fh.write('VERCEL_TOKEN="vtok_file_123456"\nVERCEL_RO="vro_file_123456"\nOTHER=plain_value\n')
    with open(os.path.join(repo, "app.txt"), "w") as fh:
        fh.write("the feature's tree\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "first")
    git(repo, "remote", "add", "origin", "git@github.com:acme/app.git")
    return repo


def scenario(**sc):
    with open(SCENARIO, "w") as fh:
        json.dump(sc, fh)
    for p in (LOG, ENV["FAKE_GH_STATE"]):
        if os.path.exists(p):
            os.remove(p)


def calls():
    return [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []


def seam(repo, *args, stdin=None, env=None):
    p = subprocess.run([sys.executable, SEAM, repo] + list(args), input=stdin, capture_output=True,
                       env=dict(ENV, **(env or {})), timeout=60)
    out = p.stdout.decode()
    lines = out.strip().splitlines()
    last = lines[-1] if lines else ""
    res = json.loads(last[len("sclaude-result: "):]) if last.startswith("sclaude-result: ") else None
    return p.returncode, out, p.stderr.decode(), res


def shell(repo, body, env=None):
    script = ('REPO="$1"; LIB="$2"; source "$2/core/project.sh"; source "$2/ship/vercel.sh"\n' + body)
    p = subprocess.run(["bash", "-c", script, "x", repo, LIB], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=dict(ENV, **(env or {})), timeout=60)
    return p.returncode, p.stdout, p.stderr


EXPORT = ('( secrets_export; printf "%s|%s|%s\\n" "${VERCEL_TOKEN:-}" "${VERCEL_RO:-}" "${OTHER:-}" )')

# --- without `via`: exactly as before ------------------------------------------
string_form = product(".secrets/env", "string-form")
object_form = product({"file": ".secrets/env", "keys": {
    "vercel-ro": {"service": "vercel", "rights": "read", "var": "VERCEL_RO"},
    "vercel-rw": {"service": "vercel", "rights": "write", "var": "VERCEL_TOKEN"}}}, "object-form")
for repo, exported in ((string_form, "vtok_file_123456|vro_file_123456|plain_value"),
                       (object_form, "vtok_file_123456||plain_value")):
    form = os.path.basename(repo)
    scenario()
    code, out, err = shell(repo, EXPORT)
    check("%s: secrets_export exports as before" % form, out.strip(), exported)
    check("%s: secrets_export says nothing" % form, err, "")
    check("%s: no via" % form, secret_ops.has_via(repo), False)
    code, _, _ = shell(repo, "secrets_via")
    check("%s: secrets_via is false" % form, code, 1)
    check("%s: doctor's seam says nothing" % form, secret_ops.doctor(repo), [])
    p = subprocess.run([sys.executable, BROKER, "vercel", "ls"], capture_output=True, text=True,
                       env=dict(ENV, REPO=repo), cwd=repo, stdin=subprocess.DEVNULL, timeout=60)
    ran = calls()
    check("%s: the broker runs the CLI itself" % form, [(c["way"], c["argv"]) for c in ran], [("vercel", ["ls"])])
    check("%s: with the file's key" % form, ran[0]["key"] if ran else None,
          "vtok_file_123456" if form == "string-form" else "vro_file_123456")
    check("%s: and its output" % form, (p.returncode, p.stdout, p.stderr), (0, "cli ran\n", ""))
    scenario()
    p = subprocess.run([sys.executable, BROKER, "vercel", "deploy"], capture_output=True, text=True,
                       env=dict(ENV, REPO=repo, SCLAUDE_SESSION="1"), cwd=repo, stdin=subprocess.DEVNULL, timeout=60)
    check("%s: a session's deploy refused as before" % form,
          (p.returncode, p.stderr.strip()), (3, "sclaude vercel: refused — " + key_broker.VERCEL_REFUSAL + "."))
    check("%s: no fake way started" % form, [c["way"] for c in calls()], [])

# --- the vault under sudo ------------------------------------------------------
sudo_repo = product({"vault": "demo", "via": "sudo"}, "via-sudo")
scenario(real_version=True)
code, out, err, res = seam(sudo_repo, "version")
c = calls()
check("sudo: the vault's command line", c[0]["argv"] if c else None, ["--protocol", "1", "demo", "version"])
check("sudo: the real vault answers", (code, (res or {}).get("protocol"), (res or {}).get("version")), (0, 1, vault.VERSION))
check("sudo: nothing on stdin for version", c[0]["stdin"] if c else None, 0)

scenario(out="Uploading\nReady\n", result={"ok": True, "exit": 0, "url": "https://app-1.vercel.app"})
code, out, err = shell(sudo_repo, "secret_op_tree \"$REPO\" deploy-preview")
c = calls()
head = git(sudo_repo, "rev-parse", "HEAD")
check("sudo: a tree goes up with its commit", c[0]["argv"] if c else None,
      ["--protocol", "1", "demo", "deploy-preview", "--sha", head])
check_true("sudo: the tree arrives as a git archive on stdin", (c[0]["stdin"] if c else 0) > 1000, c)
check("sudo: the output passes through, the result line last",
      (code, out.strip().splitlines()[0], out.strip().splitlines()[-1][:16]), (0, "Uploading", "sclaude-result: "))

scenario(out="", result={"ok": False, "exit": 3, "refused": "the protected branch's head is not abc"}, exit=3)
code, out, err, res = seam(sudo_repo, "deploy-prod", "--sha", "a" * SHA_LEN)
check("sudo: a refusal's exit and line", (code, (res or {}).get("refused")), (3, "the protected branch's head is not abc"))

scenario(result={"ok": False, "exit": 4, "refused": "protocol 1 is newer than this vault's 0: update the vault",
                 "protocol": 0}, exit=4)
code, out, err, res = seam(sudo_repo, "vercel-read", "--", "ls")
check("sudo: an older vault refused, exit 4", code, 4)
check_true("sudo: said, with its help line", "older protocol" in err and "help/#vault-old" in err, err)

scenario(exit=1)
code, out, err, res = seam(sudo_repo, "vercel-read", "--", "ls")
check("sudo: no rule for sudo — refused", (code, (res or {}).get("ok")), (1, False))
check_true("sudo: said in words with a help line", "without a password" in err and "help/#vault-missing" in err, err)

scenario()
code, out, err, res = seam(sudo_repo, "vercel-read", "--", "ls", env={"SCLAUDE_VAULT_SUDO": ""})
if not os.path.exists(secret_ops.VAULT_BIN):
    check("sudo: no vault installed — refused", (code, (res or {}).get("ok")), (3, False))
    check_true("sudo: no vault, said with its help line", "no vault is installed" in err and "help/#vault-missing" in err, err)
check("sudo: never a fall back to the file", [c["way"] for c in calls()], [])

# --- a vault host over ssh -----------------------------------------------------
ssh_repo = product({"vault": "demo", "via": "ssh vault@vault.example"}, "via-ssh")
scenario(out="deployments\n", result={"ok": True, "exit": 0})
code, out, err, res = seam(ssh_repo, "vercel-read", "--", "ls", "--meta", "a b'c")
c = calls()
check("ssh: the options, then the host after --", c[0]["argv"][:5] if c else None,
      ["-T", "-o", "BatchMode=yes", "--", "vault@vault.example"])
check("ssh: the words quoted for the forced command", shlex.split(c[0]["argv"][5]) if c else None,
      ["--protocol", "1", "demo", "vercel-read", "--", "ls", "--meta", "a b'c"])
check("ssh: one string for the remote side", len(c[0]["argv"]) if c else None, 6)
check("ssh: done", (code, (res or {}).get("ok")), (0, True))

# What the person types at the terminal stays theirs: an operation that takes
# no tree — a protected db-push among them — gives ssh nothing on stdin.
for args, sent in ((["--scope", "prod", "--sha", "d" * SHA_LEN], 0), (["--scope", "preview"], 19)):
    scenario(result={"ok": True, "exit": 0})
    seam(ssh_repo, "db-push", *args, stdin=b"typed by the person")
    c = calls()
    check("ssh: db-push %s gets %d bytes of stdin" % (args[1], sent), c[0]["stdin"] if c else None, sent)
scenario(result={"ok": True, "exit": 0})
seam(ssh_repo, "vercel-read", "--", "ls", stdin=b"typed by the person")
check("ssh: a read gets nothing of stdin", [x["stdin"] for x in calls()][:1], [0])

scenario(exit=255)
code, out, err, res = seam(ssh_repo, "vercel-read", "--", "ls")
check("ssh: a host that does not answer", (code, (res or {}).get("ok")), (255, False))
check_true("ssh: said with its help line", "did not answer" in err and "help/#vault-unreachable" in err, err)

# --- GitHub Actions ------------------------------------------------------------
act_repo = product({"via": "actions"}, "via-actions")
scenario(result={"operation": "deploy-prod", "ok": True, "exit": 0, "url": "https://app.example"})
code, out, err, res = seam(act_repo, "deploy-prod", "--sha", "b" * SHA_LEN)
dispatch = [c["argv"] for c in calls() if c["argv"][:2] == ["workflow", "run"]]
check("actions: dispatched to the product's repository", dispatch[0][3:5] if dispatch else None, ["--repo", "acme/app"])
fields = dict(dispatch[0][i + 1].split("=", 1) for i in range(len(dispatch[0])) if dispatch[0][i] == "-f") if dispatch else {}
check("actions: the operation and the commit", (fields.get("operation"), fields.get("sha")), ("deploy-prod", "b" * SHA_LEN))
check("actions: the result line last", (code, (res or {}).get("url")), (0, "https://app.example"))

# A tree operation through Actions: the commit goes up to a hidden ref of the
# product's repository first (a bare repository stands in for GitHub, reached
# by pushInsteadOf so that origin still reads as GitHub), then the run is
# dispatched for it; a push that fails dispatches nothing; the ref goes with
# the tree.
bare = os.path.join(TMP, "github-app.git")
subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
git(act_repo, "config", "url.%s.pushInsteadOf" % bare, "git@github.com:acme/app.git")
scenario(result={"operation": "deploy-preview", "ok": True, "exit": 0, "url": "https://app-3.example"})
code, out, err = shell(act_repo, 'secret_op_tree "$REPO" deploy-preview')
head = git(act_repo, "rev-parse", "HEAD")
check("actions tree: the commit on the hidden ref", git(bare, "rev-parse", "refs/sclaude/preview/main"), head)
check("actions tree: no branch published", git(bare, "for-each-ref", "--format=%(refname)", "refs/heads"), "")
dispatch = [c["argv"] for c in calls() if c["argv"][:2] == ["workflow", "run"]]
fields = dict(dispatch[0][i + 1].split("=", 1) for i in range(len(dispatch[0])) if dispatch[0][i] == "-f") if dispatch else {}
check("actions tree: dispatched for that commit", (code, fields.get("operation"), fields.get("sha")),
      (0, "deploy-preview", head))
git(act_repo, "config", "url.%s.pushInsteadOf" % os.path.join(TMP, "nowhere.git"), "git@github.com:acme/app.git")
git(act_repo, "config", "--unset", "url.%s.pushInsteadOf" % bare)
scenario(result={"ok": True, "exit": 0})
code, out, err = shell(act_repo, 'secret_op_tree "$REPO" deploy-preview')
check_true("actions tree: a failed push said in words", code == 3 and "could not go up" in err
           and "nothing was dispatched" in err, err)
check("actions tree: and nothing dispatched", [c for c in calls() if c["way"] == "gh"], [])
git(act_repo, "config", "--unset", "url.%s.pushInsteadOf" % os.path.join(TMP, "nowhere.git"))
git(act_repo, "config", "url.%s.pushInsteadOf" % bare, "git@github.com:acme/app.git")
code, out, err = shell(act_repo, "preview_ref_drop main")
check("actions tree: the ref dropped with the tree", git(bare, "for-each-ref", "--format=%(refname)"), "")
code, out, err = shell(ssh_repo, "preview_ref_drop main")
check("a vault host: no ref to drop, nothing pushed", (code, out, err), (0, "", ""))

scenario()
code, out, err, res = seam(act_repo, "hand-over", "supabase")
check("actions: a vault-only operation is not known there", (code, (res or {}).get("exit")), (4, 4))
check("actions: nothing dispatched for it", calls(), [])

# --- a `via` object: production elsewhere ----------------------------------------
split_repo = product({"vault": "demo", "via": {"default": "ssh vault@vault.example", "protected": "actions"}},
                     "via-split")
table = secret_ops.load_table()
spec = secret_ops.secrets_spec(split_repo)
config = json.load(open(os.path.join(split_repo, ".sclaude", "config.json")))
for op, args, way in (("vercel-read", ["--", "ls"], "ssh"), ("deploy-preview", ["--sha", "x"], "ssh"),
                      ("deploy-prod", ["--sha", "x"], "actions"), ("rollback", ["dpl_1"], "actions"),
                      ("db-push", ["--scope", "preview"], "ssh"), ("db-push", ["--scope", "prod"], "actions"),
                      ("db-push", ["--scope=production"], "actions"), ("hand-over", ["k"], "ssh")):
    check("split: %s %s goes by %s" % (op, " ".join(args), way),
          secret_ops.way_for(spec, table, config, op, args)[0], way)
scenario(result={"ok": True, "exit": 0})
code, _, _, _ = seam(split_repo, "rollback", "dpl_abc")
check("split: a rollback dispatched to the workflow", [c["way"] for c in calls()][:1], ["gh"])
code, out, err = shell(split_repo, 'python3 "$LIB/core/secret_ops.py" --way "$REPO" deploy-prod')
check("split: --way for the shell", out.strip(), "actions")

# --- a config sclaude does not read: refused, never a fall back ------------------
for n, (secrets, words) in enumerate((({"vault": "demo", "via": "ftp x"}, "none of sudo"),
                       ({"via": "sudo"}, "names no product id"),
                       ({"vault": "Demo Product", "via": "ssh v@h"}, "names no product id"),
                       ({"vault": "demo", "via": {"protected": "actions"}}, "takes default"),
                       ({"vault": "demo", "via": "ssh -oProxyCommand=x"}, "none of sudo"))):
    repo = product(secrets, "bad-%d" % n)
    scenario()
    code, out, err, res = seam(repo, "vercel-read", "--", "ls")
    check("refused config %s: exit 3" % json.dumps(secrets["via"]), (code, (res or {}).get("ok")), (3, False))
    check_true("refused config %s: in words, with its help line" % json.dumps(secrets["via"]),
               words in err and "help/#vault-config" in err, err)
    check("refused config %s: nothing run" % json.dumps(secrets["via"]), calls(), [])
nogh = product({"via": "actions"}, "no-github")
git(nogh, "remote", "set-url", "origin", "https://git.example/acme/app.git")
code, out, err, res = seam(nogh, "deploy-prod", "--sha", "c" * SHA_LEN)
check_true("actions without GitHub: refused in words", code == 3 and "not a GitHub repository" in err, err)
code, out, err, res = seam(sudo_repo, "deploy-everything")
check("an operation outside the table: exit 4", code, 4)

# --- secrets_export and a block's line with `via` ----------------------------------
scenario()
code, out, err = shell(sudo_repo, EXPORT)
check("via: secrets_export exports nothing", (out.strip(), err), ("||", ""))
code, _, _ = shell(sudo_repo, "secrets_via")
check("via: secrets_via is true", code, 0)
# What the person is told to do by hand: the line as before without via,
# never the hosting's CLI with it.
for kind in ("ship", "rollback", "list"):
    code, out, err = shell(string_form, 'hosting_by_hand %s "Ship it: vercel --prod"' % kind)
    check("no via: the %s line as given" % kind, out, "Ship it: vercel --prod\n")
    code, out, err = shell(sudo_repo, 'hosting_by_hand %s "Ship it: vercel --prod"' % kind)
    check_true("via: the %s line names no CLI" % kind, "vercel" not in out and "dashboard" in out, out)
    check_true("via: the %s line says the keys are not on this machine, a vault or Actions alike" % kind,
               "not on this machine" in out, out)
url_file = os.path.join(TMP, "url")
scenario(out="building\n", result={"ok": True, "exit": 0, "url": "https://app-2.vercel.app"})
code, out, err = shell(sudo_repo, 'SCLAUDE_DEPLOY_LOG="%s" SCLAUDE_VERCEL_URL_FILE="%s" '
                                  'secret_op_block \'secret_op deploy-prod --sha "$(git -C "$REPO" rev-parse HEAD)"\''
                       % (os.path.join(TMP, "deploy.log"), url_file))
check("block: the line ran through the seam", [c["argv"][:4] for c in calls()], [["--protocol", "1", "demo", "deploy-prod"]])
check("block: the deployment kept for the caller", open(url_file).read().strip() if os.path.exists(url_file) else None,
      "https://app-2.vercel.app")
check_true("block: the whole output in the deploy log", "building" in open(os.path.join(TMP, "deploy.log")).read())
scenario(result={"ok": False, "exit": 3, "refused": "no"}, exit=3)
code, out, err = shell(sudo_repo, "secret_op_block 'secret_op deploy-prod --sha x'")
check("block: a refusal fails the line", code, 3)

# --- the key broker through the seam -------------------------------------------------
scenario(out="deployments\n", result={"ok": True, "exit": 0})
p = subprocess.run([sys.executable, BROKER, "vercel", "ls", "--prod"], capture_output=True, text=True,
                   env=dict(ENV, REPO=sudo_repo), cwd=sudo_repo, stdin=subprocess.DEVNULL, timeout=60)
c = calls()
check("broker: a listed read as the table's read", [x["argv"] for x in c],
      [["--protocol", "1", "demo", "vercel-read", "--", "ls", "--prod"]])
check("broker: the CLI never runs here", [x["way"] for x in c], ["sudo"])
check_true("broker: the read's output", p.returncode == 0 and "deployments" in p.stdout, p.stdout + p.stderr)

ran = []
real_exec = os.execvpe
os.execvpe = lambda f, a, e: ran.append((f, a, e.get("SUPABASE_ACCESS_TOKEN"), e.get("SCLAUDE_STEP_KIND")))
os.environ["CLAUDE_PROJECT_DIR"] = sudo_repo
key_broker.tree.cache_clear()
os.environ["SCLAUDE_STEP_KIND"] = "code"
history = os.path.join(sudo_repo, ".sclaude", "local", "feature", "history.jsonl")
friction = os.path.join(sudo_repo, ".sclaude", "local", "feature", "friction.log")


def rows():
    return [json.loads(x) for x in open(history)] if os.path.exists(history) else []


for service, args, step in (("vercel", ["deploy", "--prod"], "code"), ("supabase", ["db", "push", "--linked"], "code"),
                            ("vercel", ["ls", "--token", "x"], "plan"), ("supabase", ["storage", "ls"], "plan")):
    scenario()
    before = len(rows())
    code = key_broker.through_vault(sudo_repo, service, args, step)
    check("broker: %s %s refused to %s" % (service, " ".join(args), step), code, 3)
    check("broker: %s %s noted in the history" % (service, " ".join(args)),
          [(r["what"], r["op"]) for r in rows()[before:]], [("key.%s" % service, "refused")])
    check("broker: %s %s asks no vault" % (service, " ".join(args)), calls(), [])
check_true("broker: the refusals in the friction log", os.path.exists(friction) and "key-broker" in open(friction).read())

scenario(out='SUPABASE_ACCESS_TOKEN="sbp_handed_123456"\n', result={"ok": True, "exit": 0})
ran.clear()
code = key_broker.through_vault(sudo_repo, "supabase", ["storage", "ls"], "code")
check("broker: hand-over asked by the service's name", [x["argv"] for x in calls()],
      [["--protocol", "1", "demo", "hand-over", "supabase"]])
check("broker: the command runs with the handed key, the step's mark gone", ran,
      [("supabase", ["supabase", "storage", "ls"], "sbp_handed_123456", None)])
check("broker: the hand-over noted", [(r["op"], r.get("key")) for r in rows()[-1:]], [("handed", "supabase")])

scenario(result={"ok": False, "exit": 3, "refused": "the policy does not mark supabase to be handed over"}, exit=3)
ran.clear()
code = key_broker.through_vault(sudo_repo, "supabase", ["storage", "ls"], "code")
check("broker: no key handed over — refused", (code, ran), (3, []))
check_true("broker: says the vault's reason", "does not mark supabase" in rows()[-1].get("why", ""), rows()[-1:])

scenario(result={"ok": False, "exit": 3, "refused": "--debug is not a flag the vault lets a read carry"}, exit=3)
code = key_broker.through_vault(sudo_repo, "vercel", ["ls", "--debug"], "plan")
check("broker: a read the vault refuses", code, 3)
check_true("broker: noted with the vault's reason", "vault refused" in rows()[-1].get("why", ""), rows()[-1:])

scenario()
ran.clear()
code = key_broker.through_vault(sudo_repo, "supabase", ["db", "reset"], "code")
check("broker: a local supabase call runs as it is, no vault", (ran[:1] and ran[0][:3], calls()),
      (("supabase", ["supabase", "db", "reset"], None), []))
os.execvpe = real_exec
os.environ.pop("SCLAUDE_STEP_KIND", None)

# --- doctor for a product with `via` -------------------------------------------------


class Host:
    def __init__(self, groups=""):
        self.groups = groups

    def run(self, argv, stdin=None):
        return (0, "alice : " + self.groups) if argv[:1] == ["id"] else (1, "")

    def read(self, path):
        return ""


home = os.path.join(TMP, "home")
os.makedirs(os.path.join(home, ".supabase"))
with open(os.path.join(home, ".supabase", "access-token"), "w") as fh:
    fh.write("sbp_login\n")
scenario(real_version=True)
lines = secret_ops.doctor(sudo_repo, home=home, host=Host("alice"), environ={"USER": "alice", "SCLAUDE_OS": "linux"})
texts = [(lvl, t) for lvl, t, _ in lines]
check_true("doctor: the vault's version and protocol",
           ("ok", "the vault on this machine answers: version %s, protocol 1" % vault.VERSION) in texts, texts)
check_true("doctor: the local vault holds", any(lvl == "ok" and "cannot become root" in t for lvl, t in texts), texts)
check_true("doctor: a login past the vault", any(lvl == "warn" and t.startswith("supabase is logged in") for lvl, t in texts),
           texts)
check_true("doctor: the integrity line", any("sclaude's checkout" in t for _, t in texts), texts)
check_true("doctor: says it is a preview", "preview" in texts[0][1], texts)
lines = secret_ops.doctor(sudo_repo, home=home, host=Host("alice docker"), environ={"USER": "alice", "SCLAUDE_OS": "linux"})
bad = [(t, todo) for lvl, t, todo in lines if lvl == "bad"]
check_true("doctor: the docker group makes the local vault worthless",
           any("docker group" in t and todo.endswith("#vault-unsafe") for t, todo in bad), bad)
scenario(real_version=True, exit=3, result={"ok": False, "exit": 3, "refused": "the store is sealed to this machine "
                                             "and did not open at boot: put that vault back and reboot"})
lines = secret_ops.doctor(ssh_repo, home=TMP)
check_true("doctor: a vault that answers and refuses the product, its store sealed and not opened, said",
           any(lvl == "bad" and "refuses the product: the store is sealed" in t and todo.endswith("#vault-sealed")
               for lvl, t, todo in lines), lines)
check_true("doctor: the product asked for its status", any(
    json.loads(x).get("argv", [""])[-1].endswith("demo status") for x in open(LOG)), open(LOG).read())
scenario(exit=255)
lines = secret_ops.doctor(ssh_repo, home=TMP)
check_true("doctor: a host that does not answer",
           any(lvl == "bad" and "does not answer" in t and todo.endswith("#vault-unreachable") for lvl, t, todo in lines), lines)

# doctor_vault: a product with `via` whose tree shows no Vercel (its link lives
# beside the keys) is told sclaude will not deploy it, and how to name it.
DOCTOR = ('source "$2/commands/vault.sh"; doctor_ok() { echo "ok $1"; }; doctor_warn() { echo "warn $1 | $2"; }; '
          'doctor_bad() { echo "bad $1 | $2"; }; doctor_vault "$REPO"')
scenario(real_version=True)
code, out, err = shell(sudo_repo, DOCTOR)
check_true("doctor_vault: no Vercel seen, said as a warning (a product not on Vercel is valid) with the integrations to name",
           any(line.startswith("warn sclaude sees no Vercel") and ".sclaude/team/policy.json" in line
               for line in out.splitlines()), out + err)
os.makedirs(os.path.join(sudo_repo, ".sclaude", "team"), exist_ok=True)
with open(os.path.join(sudo_repo, ".sclaude", "team", "policy.json"), "w") as fh:
    json.dump({"integrations": ["vercel"]}, fh)
scenario(real_version=True)
code, out, err = shell(sudo_repo, DOCTOR)
check_true("doctor_vault: Vercel named in the integrations, nothing said about it",
           "sees no Vercel" not in out, out + err)
os.remove(os.path.join(sudo_repo, ".sclaude", "team", "policy.json"))

# --- the coupled strings ---------------------------------------------------------------
import vault_admin  # noqa: E402
import ship_actions  # noqa: E402
check("coupled: the protocol on every side", (secret_ops.PROTOCOL, vault.PROTOCOL, ship_actions.PROTOCOL), (1, 1, 1))
check("coupled: the result line's prefix", {secret_ops.RESULT_PREFIX, vault.RESULT, ship_actions.RESULT_PREFIX},
      {"sclaude-result: "})
check_true("coupled: the sudoers rule names the path the seam runs",
           ("(%s) NOPASSWD: %s\n" % (secret_ops.VAULT_USER, secret_ops.VAULT_BIN)) in vault_admin.sudoers_text("alice"),
           vault_admin.sudoers_text("alice"))
check("coupled: the vault's user", secret_ops.VAULT_USER, vault_admin.VAULT_USER)
check("coupled: the seam reads the vault's own table", secret_ops.load_table(), vault.load_table())

# --- the ship code takes the seam at its call sites -----------------------------------


def read(rel):
    with open(os.path.join(LIB, rel), encoding="utf-8") as fh:
        return fh.read()


VERCEL, DEPLOY, ROLLBACK = read("ship/vercel.sh"), read("ship/deploy.sh"), read("ship/rollback.sh")
check_true("vercel.sh: a block's seam line", 'elif [[ "$cmd" == secret_op* ]]; then' in VERCEL)
check_true("vercel.sh: the preview through the seam", '"secret_op_tree $(printf \'%q\' "$wt") deploy-preview"' in VERCEL)
check_true("vercel.sh: the preview's migrations typed", "secret_op_tree \"$wt\" db-push --scope preview" in VERCEL)
check_true("deploy.sh: production through the seam", "secret_op deploy-prod --sha" in DEPLOY
           and "secret_op db-push --scope production" in DEPLOY)
check_true("rollback.sh: the rollback, its status and the listing", "secret_op rollback \"$url\"" in ROLLBACK
           and "secret_op vercel-read -- rollback status" in ROLLBACK and "vercel-read -- \\" in ROLLBACK)
check_true("rollback.sh: schemaDump refused in words with via", "database.schemaDump runs with the product's keys" in ROLLBACK)

finish()
