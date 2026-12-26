#!/usr/bin/env python3
"""The release a maintainer's session makes (.github/release.py), on a
repository of its own: no release while the commits since the last tag touch only the
site, docs or tests; a minor version for a feature, a patch otherwise; none
for a tagged head; a file moved out of sclaude counts; the notes are the
commits without their trailer block (a body line that looks like a trailer
stays), the features first; `pending` says what it would hold, `publish`
tags origin's main through `gh` and refuses a head not pushed; the vault's
archive is built from vault/ in the layout vault-admin install takes (checked
by installing it with vault_admin's own code in a temporary root, signed by a
temporary key), the same bytes for the same files at every commit, and goes
with every release, which stops before gh without a key, and while vault/
changed and its VERSION did not rise; `publish` then deploys the site and waits
for the release's page, and a failure there leaves the release made; and the
workflow has no `release` trigger and holds no token that may create a tag."""
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, ".github", "release.py")
# A maintainer's own key would sign the bench's archives, or ask its passphrase.
os.environ.pop("SCLAUDE_VAULT_SIGNING_KEY", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402
from tally import check, check_true, fail, finish  # noqa: E402

HAVE_KEYGEN = shutil.which("ssh-keygen") is not None


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def commit(cwd, path, message):
    full = os.path.join(cwd, path)
    os.makedirs(os.path.dirname(full) or cwd, exist_ok=True)
    with open(full, "a") as f:
        f.write("x\n")
    git(cwd, "add", path)
    git(cwd, "commit", "-q", "-m", message)
    return git(cwd, "rev-parse", "HEAD")


def release(cwd, *args):
    return subprocess.run([sys.executable, SCRIPT, *args], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


def fake_tools(cwd):
    """Stand-ins for gh and curl: the folder for PATH, and the file that keeps
    the call that made a release. `<file>.site` keeps the calls that deploy the
    site and ask for the page; the one that holds $SITE_FAILS fails."""
    fake, log = os.path.join(cwd, ".fakebin"), os.path.join(cwd, ".gh-call")
    os.makedirs(fake)
    site = (f'echo "$@" >> {log}.site\n[ "$2" = run ] && echo https://github.com/x/y/actions/runs/77\n'
            'case "$*" in *"${SITE_FAILS:-none}"*) exit 1;; esac\nexit 0\n')
    for name, text in (("gh", f'if [ "$1" != release ]; then\n{site}fi\n'
                              f'printf "%s\\n" "$@" > {log}\ncat >> {log}\n'),
                       ("curl", site)):
        with open(os.path.join(fake, name), "w") as f:
            f.write("#!/bin/sh\n" + text)
        os.chmod(os.path.join(fake, name), 0o755)
    return fake, log


with tempfile.TemporaryDirectory() as tmp:
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "config", "user.email", "t@example.com")
    git(tmp, "config", "user.name", "T")
    os.makedirs(os.path.join(tmp, "vault"))
    with open(os.path.join(tmp, "vault", "vault.py"), "w") as fh:
        fh.write('VERSION = "0.1.0"\n')
    git(tmp, "add", "vault")
    commit(tmp, "bin/tool", "feat: the first version")
    git(tmp, "tag", "v1.1")

    commit(tmp, "docs/index.html", "feat(site): a page")
    commit(tmp, "README.md", "docs: the front page")
    if release(tmp, "next").strip():
        fail("release.py next: a push of the site and docs alone made a release")

    commit(tmp, "sclaude/lib/x.sh", "fix(review): a thing\n\nWhy it was wrong,\nwrapped.\n\n"
                  "- a point\n  continued\n- another\n\nCo-Authored-By: A <a@b>\nClaude-Session: https://x")
    if release(tmp, "next").strip() != "v1.1.1":
        fail("release.py next: a fix makes a patch, whatever feat the site had (v1.1.1)")
    commit(tmp, "bin/z", "feat(cycle): a feature")
    if release(tmp, "next").strip() != "v1.2":
        fail("release.py next: a feat of sclaude must make the next minor version (v1.2)")
    git(tmp, "tag", "v1.2")
    if release(tmp, "next").strip():
        fail("release.py next: a head already tagged must make no release")

    commit(tmp, "keepawake/y.py", "fix(bot): a fix\n\nBecause.\n\nCo-Authored-By: A <a@b>")
    if release(tmp, "next").strip() != "v1.2.1":
        fail("release.py next: a push without a feat must make a patch (v1.2.1)")
    notes = release(tmp, "notes")
    if not notes.startswith("A fix\n\nBecause.") or "Co-Authored-By" in notes:
        fail("release.py notes: one commit gives its subject as the title and its body, trailers off:\n" + notes)

    git(tmp, "tag", "v1.2.1")
    os.makedirs(os.path.join(tmp, "tests"), exist_ok=True)
    git(tmp, "mv", "bin/tool", "tests/tool")
    git(tmp, "commit", "-q", "-m", "refactor: the tool moves to the tests\n\nAlso: kept as a fixture.\n\nCo-Authored-By: A <a@b>")
    if release(tmp, "next").strip() != "v1.2.2":
        fail("release.py next: a file moved out of sclaude must count as a change of sclaude")
    if "Also: kept as a fixture." not in release(tmp, "notes"):
        fail("release.py notes: a body line that looks like a trailer was dropped")
    git(tmp, "tag", "v1.2.2")
    commit(tmp, "bin/tool", "fix: squashed\n\nFirst commit.\n\nCo-Authored-By: A <a@b>\nClaude-Session: https://x/1\n\nSecond commit.\n\nNote: restart the bot.")
    notes = release(tmp, "notes")
    if "Claude-Session" in notes or "Co-Authored-By" in notes or "Note: restart the bot." not in notes:
        fail("release.py notes: trailers inside a squashed body must go, a closing `Note:` line must stay")
    git(tmp, "tag", "v1.2.3")
    commit(tmp, "bin/a", "fix: small\n\nSmall body.")
    commit(tmp, "bin/b", "feat(auto): auto mode\n\nA paragraph\nwrapped in two.\n\n- one\n  more\n- two")
    notes = release(tmp, "notes")
    title, _, body = notes.partition("\n\n")
    if title != "Auto mode":
        fail(f"release.py notes: the title is the feature's subject, not {title!r}")
    if body.index("## Auto mode") > body.index("## Small"):
        fail("release.py notes: the features come first")
    if "A paragraph wrapped in two." not in body or "- one more\n- two" not in body:
        fail("release.py notes: a paragraph and a list item are not unwrapped:\n" + body)

    # pending and publish, against an origin and a stand-in for gh that keeps its call
    pending = release(tmp, "pending")
    if not pending.startswith("v1.3 would hold, since v1.2.3:") or "  feat(auto): auto mode" not in pending:
        fail("release.py pending: the next tag and the subjects since the last tag:\n" + pending)
    origin = os.path.join(tmp, ".git", "origin.git")  # inside the bench's own directory
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    # origin named as GitHub, fetched from the bare repository: gh is told which repository
    git(tmp, "remote", "add", "origin", "git@github.com:x/y.git")
    git(tmp, "config", f"url.{origin}.insteadOf", "git@github.com:x/y.git")
    git(tmp, "push", "-q", "origin", "main", "--tags")
    fake, log = fake_tools(tmp)
    env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"])
    run = lambda: subprocess.run([sys.executable, SCRIPT, "publish"], cwd=tmp, env=env, capture_output=True, text=True)
    commit(tmp, "bin/c", "fix: not pushed yet")
    if run().returncode == 0 or os.path.exists(log):
        fail("release.py publish: a head that is not origin's main must be refused, before gh")
    git(tmp, "push", "-q", "origin", "main")
    r = run()
    check_true("publish: no signing key: stopped before gh, saying how to pass it",
               r.returncode != 0 and not os.path.exists(log) and "nothing was released" in r.stderr
               and "--vault-key" in r.stderr, r.stdout + r.stderr)
    if HAVE_KEYGEN:
        key = os.path.join(tmp, ".key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "release", "-f", key], check=True)
        env["SCLAUDE_VAULT_SIGNING_KEY"] = key
        r = run()
        call = open(log).read() if os.path.exists(log) else ""
        head = git(tmp, "rev-parse", "HEAD")
        if r.returncode or not call.startswith(f"release\ncreate\nv1.3\n--repo\nx/y\n--target\n{head}\n--title\nAuto mode\n") \
                or "## Auto mode" not in call:
            fail(f"release.py publish: gh release create v1.3 at origin's head with the title and notes:\n{r.stderr}{call}")
        check_true("publish: a release whose vault never changed carries its archive",
                   "sclaude-vault-0.1.0.tar.gz" in call and "sha256 " in call, call)
        page = "https://sclaude.dev/releases/v1.3.html"
        if benchlib.SITE_HERE:
            with open(os.path.join(ROOT, "site", "build.py"), encoding="utf-8") as f:
                check_true("publish: the page's address is the one site/build.py gives",
                           re.search(r'^BASE = "https://sclaude\.dev/"$', f.read(), re.M))
        site = open(log + ".site").read().splitlines() if os.path.exists(log + ".site") else []
        check("publish: the site is deployed, that run waited for, then the page asked for at the site's address",
              site[:2] + [line.split()[-1] for line in site[2:]],
              ["workflow run release.yml --repo x/y --ref main", "run watch 77 --repo x/y --exit-status", page])
        check_true("publish: the page is said to be up", "the page is up: " + page in r.stdout, r.stdout)
        for fails in ("workflow run", "run watch", page):
            env["SITE_FAILS"] = fails
            r = run()
            check_true(f"publish: `{fails}` fails: the release stands, and the way to deploy again is said",
                       r.returncode == 0 and "released v1.3" in r.stdout and "is up" not in r.stdout
                       and "x/y/actions/workflows/release.yml" in r.stderr
                       and "gh workflow run release.yml" in r.stderr, r.stdout + r.stderr)

    git(tmp, "tag", "v1.3")
    git(tmp, "push", "-q", "origin", "v1.3")
    if os.path.exists(log):
        os.remove(log)
    r = run()
    if r.returncode == 0 or "the tag v1.3 already" not in r.stderr or os.path.exists(log):
        fail(f"release.py publish: a head tagged already must say its tag, before gh:\n{r.stderr}")

# --- the vault's archive ------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "config", "user.email", "t@example.com")
    git(tmp, "config", "user.name", "T")
    shutil.copytree(os.path.join(ROOT, "vault"), os.path.join(tmp, "vault"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules"))
    for extra in ("vault/tests/bench.py", "vault/__pycache__/vault.cpython.pyc", "vault/tools/supabase",
                  "vault/tools/vercel/node_modules/vercel/index.js"):
        os.makedirs(os.path.dirname(os.path.join(tmp, extra)), exist_ok=True)
        with open(os.path.join(tmp, extra), "w") as fh:
            fh.write("x\n")
    git(tmp, "add", "-f", ".")
    git(tmp, "commit", "-q", "-m", "feat(vault): the vault")
    git(tmp, "tag", "v1.0")
    kept = sorted(p[len("vault/"):] for p in git(tmp, "ls-files", "vault").splitlines()
                  if not p.startswith(("vault/PLAN.md", "vault/tests/", "vault/tools/"))
                  and "__pycache__" not in p) + ["tools/vercel/package-lock.json", "tools/vercel/package.json"]
    kept.sort()
    out1, out2 = os.path.join(tmp, ".out1"), os.path.join(tmp, ".out2")
    said = release(tmp, "vault-archive", "--out", out1)
    release(tmp, "vault-archive", "--out", out2)
    names = sorted(os.listdir(out1))
    check("vault-archive: one archive, unsigned without a key", len(names), 1)
    check_true("vault-archive: says it is not signed", "no signing key" in said, said)
    if names:
        with open(os.path.join(out1, names[0]), "rb") as fh:
            data = fh.read()
        with open(os.path.join(out2, names[0]), "rb") as fh:
            check_true("vault-archive: the same bytes for the same commit", data == fh.read())
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tar:
            members = tar.getmembers()
        check("vault-archive: vault/'s files at the root, no plan, tests or caches, of tools/ only the pinned inputs",
              sorted(m.name for m in members), kept)
        check_true("vault-archive: sorted, root-owned, one time",
                   [m.name for m in members] == sorted(m.name for m in members)
                   and {(m.uid, m.gid, m.uname) for m in members} == {(0, 0, "root")}
                   and len({m.mtime for m in members}) == 1, [(m.name, m.uid, m.mtime) for m in members])
        check_true("vault-archive: the programs stay executable",
                   all(m.mode & 0o111 for m in members if m.name.startswith("bin/")))

    if not HAVE_KEYGEN:
        print("note: ssh-keygen is not installed; the signed archive, its install and publish with it are skipped")
    else:
        key = os.path.join(tmp, ".key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "release", "-f", key], check=True)
        signed_dir = os.path.join(tmp, ".signed")
        said = release(tmp, "vault-archive", "--out", signed_dir, "--vault-key", key)
        sigs = [n for n in os.listdir(signed_dir) if n.endswith(".sig")]
        check("vault-archive: a signature beside the archive", len(sigs), 1)
        check_true("vault-archive: says the signer's fingerprint", "signed by 256 SHA256:" in said, said)

        # The other side: vault_admin's own install, in a temporary root, with
        # the real ssh-keygen verifying against the pinned key.
        sys.path.insert(0, os.path.join(ROOT, "vault"))
        import vault  # noqa: E402
        import vault_admin  # noqa: E402

        class Host(vault_admin.Host):
            """The machine, but nothing fetched: the tools stay out of the bench."""
            def chown(self, path, user):
                pass

            def program(self, name):
                return "/usr/bin/" + name

            def run(self, argv, stdin=None, env=None):
                if argv[0] in ("curl", "/usr/bin/npm"):
                    return 1, "offline in the bench"
                return vault_admin.Host.run(self, argv, stdin, env)

        root = os.path.join(tmp, ".root")
        paths = vault.Paths(root)
        for d in (paths.etc, paths.opt):
            os.makedirs(d, exist_ok=True)
        with open(key + ".pub") as pub, open(paths.allowed_signers, "w") as fh:
            fh.write(vault_admin.allowed_signers_line(pub.read()))
        if sigs:
            version = ".".join(map(str, vault_admin.version_of(os.path.join(tmp, "vault"))))
            out = io.StringIO()
            code = vault_admin.main(["install", os.path.join(signed_dir, sigs[0][:-len(".sig")]),
                                     os.path.join(signed_dir, sigs[0])], root=root, host=Host(), environ={}, out=out)
            check("vault_admin install takes the release's archive",
                  (code, out.getvalue().splitlines()[0] if out.getvalue() else ""), (0, "Installed vault %s." % version))
            check_true("vault_admin install: the tools it could not fetch said, with the line to run",
                       "vault-admin tools" in out.getvalue(), out.getvalue())
            check_true("vault_admin install: current holds the programs",
                       os.path.isfile(os.path.join(paths.current, "vault.py"))
                       and os.path.isfile(os.path.join(paths.current, "bin", "vault-admin")), out.getvalue())

        # publish: the archive, its signature and the signer's key go with
        # every release, the same bytes while vault/ is unchanged; the
        # release names its commit.
        origin = os.path.join(tmp, ".git", "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        git(tmp, "remote", "add", "origin", "git@github.com:x/y.git")
        git(tmp, "config", f"url.{origin}.insteadOf", "git@github.com:x/y.git")
        fake, log = fake_tools(tmp)
        env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"], SCLAUDE_VAULT_SIGNING_KEY=key)

        def raise_vault(version):
            path = os.path.join(tmp, "vault", "vault.py")
            text = re.sub(r'^VERSION = "[0-9.]+"$', 'VERSION = "%s"' % version, open(path).read(), flags=re.M)
            with open(path, "w") as fh:
                fh.write(text)
            git(tmp, "add", "vault/vault.py")

        # The plan is not in the archive: an edit to it alone needs no new version.
        with open(os.path.join(tmp, "vault", "PLAN.md"), "a") as fh:
            fh.write("a word\n")
        git(tmp, "add", "vault/PLAN.md")
        git(tmp, "commit", "-q", "-m", "docs(vault): a word in the plan")
        r = subprocess.run([sys.executable, SCRIPT, "vault-archive",
                            "--out", os.path.join(tmp, ".plan")], cwd=tmp, capture_output=True, text=True)
        check_true("vault-archive: the plan alone changed, the same version stands", r.returncode == 0, r.stderr)
        # vault/ changed, VERSION not raised: no archive of a version already given out.
        with open(os.path.join(tmp, "vault", "operations.json"), "a") as fh:
            fh.write("\n")
        git(tmp, "commit", "-qam", "fix(vault): a change without a new version")
        git(tmp, "push", "-q", "origin", "main", "--tags")
        r = subprocess.run([sys.executable, SCRIPT, "publish"], cwd=tmp, env=env, capture_output=True, text=True)
        check_true("publish: vault/ changed without a higher VERSION: stopped before gh, naming the file",
                   r.returncode != 0 and "vault/vault.py" in r.stderr and "nothing was released" in r.stderr
                   and not os.path.exists(log), r.stdout + r.stderr)
        r = subprocess.run([sys.executable, SCRIPT, "vault-archive", "--out", os.path.join(tmp, ".none")], cwd=tmp,
                           env=env, capture_output=True, text=True)
        check_true("vault-archive: refused too, nothing built", r.returncode != 0 and "VERSION" in r.stderr
                   and not os.path.exists(os.path.join(tmp, ".none")), r.stderr)
        digests = []
        for n, (path, with_key) in enumerate((("vault/operations.json", True), ("vault/tools.lock", False),
                                              ("bin/tool", True))):
            os.makedirs(os.path.dirname(os.path.join(tmp, path)), exist_ok=True)
            with open(os.path.join(tmp, path), "a") as fh:
                fh.write("\n" if path.endswith(".json") else "# x\n")
            if path.startswith("vault/"):
                raise_vault("0.%d.0" % (n + 50))
            git(tmp, "add", path)
            # Months apart, so an archive dated by its commit would differ.
            when = "2026-0%d-01T12:00:00Z" % (n + 1)
            subprocess.run(["git", "commit", "-q", "-m", "fix: change %d" % n], cwd=tmp, check=True,
                           env=dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when))
            git(tmp, "push", "-q", "origin", "main", "--tags")
            env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"])
            if with_key:
                env["SCLAUDE_VAULT_SIGNING_KEY"] = key
            r = subprocess.run([sys.executable, SCRIPT, "publish"], cwd=tmp, env=env, capture_output=True, text=True)
            if n == 1:
                # vault/ changed and no key: stopped before tagging, saying
                # how to sign; with the key the same release goes out.
                check_true("publish: vault/ changed, no key: stopped before gh, saying what to do",
                           r.returncode != 0 and not os.path.exists(log) and "nothing was released" in r.stderr
                           and "--vault-key" in r.stderr, r.stdout + r.stderr)
                check_true("publish: no key said in one line", r.stdout.count("no signing key") == 1, r.stdout)
                env["SCLAUDE_VAULT_SIGNING_KEY"] = key
                r = subprocess.run([sys.executable, SCRIPT, "publish"], cwd=tmp, env=env, capture_output=True,
                                   text=True)
            call = open(log).read() if os.path.exists(log) else ""
            head = git(tmp, "rev-parse", "HEAD")
            argv = call.split("\n")
            files = [a for a in argv[argv.index("-") + 1:] if a.endswith((".tar.gz", ".tar.gz.sig", "-signer.pub"))] \
                if "-" in argv else []
            ref_line = f"SCLAUDE_REF for a product's sclaude-ship.yml: {head}"
            check("publish %d: released" % n, (r.returncode, r.stderr if r.returncode else ""), (0, ""))
            check_true("publish %d: names the commit for SCLAUDE_REF, said and on the page" % n,
                       ref_line in r.stdout and ref_line in call, r.stdout + call)
            check("publish %d: the archive, its signature and the signer's key go" % n,
                  sorted(os.path.basename(f).rsplit(".", 1)[-1] for f in files), ["gz", "pub", "sig"])
            check_true("publish %d: the page lists the archive's sha256 and signer" % n,
                       "sha256 " in call and "signed by" in call, call)
            found = re.search(r"sha256 ([0-9a-f]{64})", call)
            digests.append(found.group(1) if found else None)
            tag = r.stdout.split("released ", 1)[-1].split(":", 1)[0]
            git(tmp, "tag", tag)
            git(tmp, "push", "-q", "origin", tag)
            if os.path.exists(log):
                os.remove(log)
        check_true("publish: vault/ unchanged since the last release: the same archive, by its sha256",
                   len(digests) == 3 and digests[2] and digests[2] == digests[1] != digests[0], digests)

with open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8") as f:
    workflow = f.read()
for needed in ("site/build.py --releases", "workflow_dispatch:"):
    if needed not in workflow:
        fail(f".github/workflows/release.yml: lacks {needed}")
if re.search(r"^  release:", workflow, re.M):
    fail(".github/workflows/release.yml: a `release` trigger: Pages does not serve what it deploys")
if "secrets." in workflow or "contents: write" in workflow:
    fail(".github/workflows/release.yml: a secret or a write to contents, which a tag needs no more")

finish()
