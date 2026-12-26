#!/usr/bin/env python3
"""sclaude's releases, made by a maintainer's session after a push to main
(CLAUDE.md, "Releases", says when and why no workflow makes them).

    release.py pending   what a release would hold now: the next tag and the
                         subjects since the last tag, or nothing
    release.py publish [--vault-key <key>]
                         make it: tag origin's main with that version and the
                         notes, with the maintainer's own `gh`; the
                         vault's signed archive goes with it (below); then
                         deploy the site and wait for the release's page
    release.py vault-archive [--vault-key <key>] [--out <dir>] [--ref <commit>]
                         build (and sign, given a key) the vault's archive
                         without publishing anything: a dry run
    release.py next      the next tag alone, or nothing
    release.py notes     the title, a blank line, then the notes

No release when no commit since the last tag changed sclaude (only the site,
the docs, the tests or CI), or HEAD is tagged already. A `feat` commit among
them makes a minor version (v1.2 after v1.1), anything else a patch (v1.2.1).
The notes are the commits' messages without their trailers: one commit gives
its body, several give a section each. The site turns each release into a
page (`--releases` in site/build.py).

The vault's archive (vault/PLAN.md, "Installing and updating") is what
`vault-admin install` takes: the files of vault/ at the released commit, at
the archive's root, without the plan, tests or caches, and under tools/ only
the inputs tools.lock pins the tools by (the Vercel CLI's package.json and
lockfile; the install fetches the tools themselves on the machine);
sorted, with one fixed time and owner, so the same files give the same
bytes from one release to the next: an install tells two archives of one
version apart by their hash, and a person compares it with the page's.
It is signed with `ssh-keygen -Y sign -n sclaude-vault` by the key named with
--vault-key or SCLAUDE_VAULT_SIGNING_KEY; ssh-keygen asks the key's
passphrase at the terminal. Without a key (and its .pub beside it), or when the archive cannot be
built or signed, `publish` stops before tagging and says what to do:
every release carries the archive, so that the newest release is always
the one to install from.

One version, one archive: when what the archive holds changed since the last tag and
VERSION in vault/vault.py did not rise past that tag's, `publish` stops
before tagging and `vault-archive` builds nothing, since `vault-admin
install` tells two archives apart by their version alone (it refuses an
older one, and another of the installed version).

Each release also says the commit it tags, which is what a product's
sclaude-ship.yml takes as SCLAUDE_REF.
"""

import gzip
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile

# A push that touches only these paths changes nothing a user of sclaude runs.
NOT_SCLAUDE = ("docs/", "site/", "wiki/", "tests/", ".github/")
# **Coupled** with vault/vault_admin.py (`cmd_install`, `NAMESPACE`,
# `SIGNER`, `VERSION_LINE`, `check_tools`, `TOOL_INPUTS`); tests/release.py
# installs an archive built here with vault_admin's own code.
VAULT_DIR = "vault/"
# Every member's time: not the commit's, or an unchanged vault would give
# other bytes of the same version at each release.
VAULT_MTIME = 0
VAULT_TOOL_INPUTS = ("tools/vercel/package.json", "tools/vercel/package-lock.json")
VAULT_LEFT_OUT = ("PLAN.md", "tests/")
VAULT_NAMESPACE = "sclaude-vault"
VAULT_KEY_ENV = "SCLAUDE_VAULT_SIGNING_KEY"
VAULT_SIGNER_FILE = "sclaude-vault-signer.pub"
VAULT_VERSION = re.compile(r'^VERSION = "(\d+\.\d+\.\d+)"$', re.M)
SHA = re.compile(r"^[0-9a-f]{40}$")
# **Coupled** with .github/workflows/release.yml (its name, and that it runs
# by hand) and with `BASE` and the release pages' path in site/build.py.
SITE_WORKFLOW = "release.yml"
PAGE = "https://sclaude.dev/releases/%s.html"
TAG = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?$")
SUBJECT = re.compile(r"^(\w+)(?:\([^)]*\))?!?: (.*)$")
# A trailer's key has a hyphen (Co-Authored-By, Claude-Session, Signed-off-by)
# or is one git knows without: "Note: restart the bot" in a body is prose.
TRAILER = re.compile(r"^([A-Z][\w]*-[\w-]+|Fixes|Closes|Refs|Helped-by): \S")


def git(*args, strip=True):
    out = subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout
    return out.strip() if strip else out


def last_tag():
    tags = [t for t in git("tag", "-l", "v*", "--sort=-v:refname").splitlines() if TAG.match(t)]
    return tags[0] if tags else None


def sclaude_changed(paths):
    return any(not p.startswith(NOT_SCLAUDE) and not ("/" not in p and p.endswith(".md"))
               for p in paths)


def bump(tag, minor):
    major, mnr, patch = (int(x or 0) for x in TAG.match(tag).groups())
    return f"v{major}.{mnr + 1}" if minor else f"v{major}.{mnr}.{patch + 1}"


def commits(since):
    """(subject, body) of every commit after `since` that changed sclaude,
    newest first: a feature of the site alone makes no minor version."""
    out = git("log", "--format=%x1e%H%x1f%s%x1f%b", f"{since}..HEAD" if since else "HEAD", strip=False)
    found = []
    for c in out.split("\x1e"):
        if not c.strip():
            continue
        sha, subject, body = c.split("\x1f", 2)
        # --no-renames: a file moved out of sclaude counts by its old path too
        if sclaude_changed(git("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "--root", sha).splitlines()):
            found.append((subject, body))
    return found


def is_feat(subject):
    m = SUBJECT.match(subject)
    return bool(m) and m.group(1) == "feat"


def plan():
    """(the last tag, the next one or "", the commits since the last tag)."""
    tag = last_tag()
    if tag and git("rev-list", "-n1", tag) == git("rev-parse", "HEAD"):
        return tag, "", []
    found = commits(tag)
    if not found:
        return tag, "", []
    return tag, bump(tag, any(is_feat(s) for s, _ in found)) if tag else "v1.0", found


def title_of(subject):
    m = SUBJECT.match(subject)
    text = m.group(2) if m else subject
    return text[:1].upper() + text[1:]


def unwrap(body):
    """A commit body's paragraphs and lists, each on one line: GitHub's
    release page keeps a commit's line breaks."""
    # Trailer lines go wherever they stand: a squash merge stacks each
    # commit's message, trailers and all, in the middle of the body.
    lines = [ln for ln in body.strip().splitlines() if not TRAILER.match(ln)]
    blocks = re.split(r"\n\s*\n", "\n".join(lines).strip())
    out = []
    for block in blocks:
        items = []
        for ln in block.splitlines():
            if re.match(r"\s*[-*] ", ln) or not items:
                items.append(ln.strip())
            else:
                items[-1] += " " + ln.strip()
        out.append("\n".join(items))
    return "\n\n".join(b for b in out if b)


def notes_of(found):
    """(title, notes) of a release holding `found`."""
    lead = next((c for c in found if is_feat(c[0])), found[0])
    if len(found) == 1:
        return title_of(lead[0]), unwrap(lead[1]) or title_of(lead[0])
    ordered = sorted(found, key=lambda c: not is_feat(c[0]))  # the features first
    return title_of(lead[0]), "\n\n".join(f"## {title_of(s)}\n\n{unwrap(b)}".rstrip() for s, b in ordered)


def cmd_pending():
    last, tag, found = plan()
    if not tag:
        return ""
    return "\n".join([f"{tag} would hold, since {last or 'the start'}:"] + [f"  {s}" for s, _ in found]) + "\n"


def vault_changed(since, ref="HEAD"):
    """Whether what the archive holds differs between the last tag and `ref`
    (always, with no tag yet). The plan and the tests are left out of it, so
    an edit to them alone gives the same bytes and asks for no new version."""
    if not since:
        return bool(vault_members(ref))
    return vault_members(since) != vault_members(ref)


def vault_not_raised(since, ref):
    """Why no archive may be built at `ref`, or None: vault/ changed since
    the tag `since` but its VERSION did not rise past that tag's. Every tag
    counts, whether an archive went with it or not: a version skipped costs
    nothing, two archives of one version let an install take the older."""
    old, new = vault_version(since) if since else None, vault_version(ref)
    if not old or not new or not vault_changed(since, ref):
        return None
    if tuple(map(int, new.split("."))) > tuple(map(int, old.split("."))):
        return None
    return (f"vault/ changed since {since}, but VERSION in {VAULT_DIR}vault.py is {new}, as it was there ({old}):"
            " raise it there, commit and push, so that no two signed archives carry one version")


def vault_version(ref):
    try:
        found = VAULT_VERSION.search(git("show", f"{ref}:{VAULT_DIR}vault.py", strip=False))
    except subprocess.CalledProcessError:
        found = None
    return found.group(1) if found else None


def vault_members(ref):
    """(path in the archive, git mode, blob) of every file the archive holds."""
    out = []
    for line in git("ls-tree", "-r", "-z", ref, "--", VAULT_DIR, strip=False).split("\0"):
        if not line:
            continue
        meta, path = line.split("\t", 1)
        mode, kind, blob = meta.split()
        rel = path[len(VAULT_DIR):]
        parts = rel.split("/")
        if kind != "blob" or rel in VAULT_LEFT_OUT or rel.startswith(VAULT_LEFT_OUT) \
                or "__pycache__" in parts or rel.endswith(".pyc"):
            continue
        if parts[0] == "tools" and rel not in VAULT_TOOL_INPUTS:
            continue
        out.append((rel, mode, blob))
    return sorted(out)


def build_vault_archive(ref, out_dir):
    """(archive path, version) of the vault at `ref`: a gzipped tar, the same
    bytes for the same files."""
    version = vault_version(ref)
    if not version:
        raise SystemExit(f"release.py: {VAULT_DIR}vault.py at {ref} names no VERSION")
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel, mode, blob in vault_members(ref):
            data = subprocess.run(["git", "cat-file", "blob", blob], capture_output=True, check=True).stdout
            info = tarfile.TarInfo(rel)
            info.mtime, info.uid, info.gid, info.uname, info.gname = VAULT_MTIME, 0, 0, "root", "root"
            if mode == "120000":
                info.type, info.linkname, info.mode = tarfile.SYMTYPE, data.decode(), 0o777
                tar.addfile(info)
                continue
            info.mode = 0o755 if mode == "100755" else 0o644
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    path = os.path.join(out_dir, f"sclaude-vault-{version}.tar.gz")
    with open(path, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
        gz.write(raw.getvalue())
    return path, version


def sign_vault_archive(path, key):
    """(signature path, the key's fingerprint), or (None, why) — ssh-keygen
    asks the passphrase at the terminal itself."""
    sig = path + ".sig"
    if os.path.exists(sig):
        os.remove(sig)
    try:
        code = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", key, "-n", VAULT_NAMESPACE, path]).returncode
    except OSError as e:
        return None, f"ssh-keygen could not run: {e.strerror}"
    if code or not os.path.exists(sig):
        return None, f"ssh-keygen -Y sign failed (exit {code})"
    fp = subprocess.run(["ssh-keygen", "-lf", key], capture_output=True, text=True)
    return sig, fp.stdout.strip() or "unknown"


def vault_assets(ref, out_dir, key):
    """The archive and its signature, said line by line; ([], lines) when
    there is no key, signing failed or the key has no .pub beside it, for
    the caller to stop on."""
    archive, version = build_vault_archive(ref, out_dir)
    digest = hashlib.sha256(open(archive, "rb").read()).hexdigest()
    lines = [f"vault {version}: {os.path.basename(archive)}, sha256 {digest}"]
    if not key:
        lines.append(f"vault: no signing key (--vault-key or {VAULT_KEY_ENV}), so the archive is not signed")
        return [], lines, archive
    sig, said = sign_vault_archive(archive, key)
    if not sig:
        lines.append(f"vault: {said}, so the archive is not signed")
        return [], lines, archive
    lines.append(f"vault: signed by {said}")
    # The signer's public key goes beside them for a first install, which
    # pins it after the person compared its fingerprint with the page's:
    # without it the release could not be installed from.
    if not os.path.isfile(key + ".pub"):
        lines.append(f"vault: no {key}.pub beside the key, which a first install needs")
        return [], lines, archive
    pub = os.path.join(out_dir, VAULT_SIGNER_FILE)
    with open(key + ".pub", "rb") as src, open(pub, "wb") as dst:
        dst.write(src.read())
    return [archive, sig, pub], lines, archive


def option(argv, name):
    if name in argv and argv.index(name) + 1 < len(argv):
        return argv[argv.index(name) + 1]
    return None


def cmd_vault_archive(argv):
    ref = git("rev-parse", option(argv, "--ref") or "HEAD")
    why = vault_not_raised(last_tag(), ref)
    if why:
        sys.exit(f"release.py vault-archive: {why}")
    out_dir = option(argv, "--out") or tempfile.mkdtemp(prefix="sclaude-vault-")
    os.makedirs(out_dir, exist_ok=True)
    key = option(argv, "--vault-key") or os.environ.get(VAULT_KEY_ENV)
    files, lines, archive = vault_assets(ref, out_dir, key)
    for line in lines:
        print(line)
    print(f"archive: {archive}" + "".join(f"\n{n}: {f}" for n, f in zip(("signature", "signer"), files[1:])))


def deploy_page(repo, tag):
    """The site deployed, and whether the release's page is up. Why the
    workflow has no `release` trigger for it: release.yml says. The page is
    asked for only once the deploy is over, or the CDN would keep its 404 for
    ten minutes. The release stands whatever happens here."""
    page = PAGE % tag
    start = ["gh", "workflow", "run", SITE_WORKFLOW, "--repo", repo, "--ref", "main"]
    print("deploying the site, about a minute", flush=True)
    try:
        # gh prints the address of the run it started.
        run = subprocess.check_output(start, text=True).strip().rsplit("/", 1)[-1]
        subprocess.run(["gh", "run", "watch", run, "--repo", repo, "--exit-status"],
                       stdout=subprocess.DEVNULL, check=True, timeout=900)
        # A 404 is not asked for again: the CDN would answer it from its cache.
        subprocess.run(["curl", "-sf", "-m", "20", "--retry", "3", "-o", os.devnull, page], check=True)
        print(f"the page is up: {page}")
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as e:
        print(f"the release is made, but its page was not seen up: {page} ({str(e) or 'stopped'})\n"
              f"  the site's deploys: https://github.com/{repo}/actions/workflows/{SITE_WORKFLOW}\n"
              f"  one that went through, or a later one, may show the page within ten minutes; if none did,\n"
              f"  deploy the site again: {' '.join(start)}", file=sys.stderr)


def cmd_publish(argv=()):
    """Tag main's head as pushed: what is on GitHub is what is released."""
    if subprocess.run(["git", "fetch", "-q", "--tags", "origin", "main"]).returncode:
        sys.exit("release.py publish: could not fetch origin's main and tags (git's words above)")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "FETCH_HEAD"):
        sys.exit("release.py publish: HEAD is not origin's main; push first, or check main out")
    tagged = [t for t in git("tag", "--points-at", head).splitlines() if TAG.match(t)]
    if tagged:
        sys.exit(f"release.py publish: main's head carries the tag {tagged[0]} already")
    last, tag, found = plan()
    if not tag:
        sys.exit("release.py publish: nothing of sclaude changed since the last tag")
    why = vault_not_raised(last, head)
    if why:
        sys.exit(f"release.py publish: {why}; nothing was released")
    title, body = notes_of(found)
    # gh picks a repository by its own rules, and a checkout may have more than
    # one GitHub remote: the release goes where the check above looked.
    url = git("config", "--get", "remote.origin.url")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not m:
        sys.exit("release.py publish: origin is not a GitHub repository")
    with tempfile.TemporaryDirectory(prefix="sclaude-release-") as work:
        said = [f"SCLAUDE_REF for a product's sclaude-ship.yml: {head}"]
        key = option(list(argv), "--vault-key") or os.environ.get(VAULT_KEY_ENV)
        try:
            files, lines, _ = vault_assets(head, work, key)
        except (SystemExit, OSError, subprocess.CalledProcessError) as e:
            files, lines = [], [f"vault: the archive could not be built ({e})"]
        said += lines
        if not files:
            print("\n".join(said))
            sys.exit("release.py publish: every release carries the vault's signed archive, and it cannot go"
                     " with this one (above); nothing was released — run it again with"
                     f" --vault-key <key> (or {VAULT_KEY_ENV}), its .pub beside it, typing the key's"
                     " passphrase when asked")
        for line in said:
            print(line)
        # The page says what a person compares by hand: the commit a product's
        # workflow pins, and the vault's hash and signer.
        checks = [said[0]] + [x for x in said if x.startswith("vault ") or "signed by" in x]
        body += "\n\n## Checks\n\n" + "\n".join(f"- {line}" for line in checks)
        subprocess.run(["gh", "release", "create", tag, "--repo", m.group(1), "--target", head,
                        "--title", title, "--notes-file", "-", *files], input=body + "\n", text=True, check=True)
    print(f"released {tag}: {title}, with the vault's {len(files)} files")
    deploy_page(m.group(1), tag)


def main(argv):
    if argv == ["next"]:
        print(plan()[1])
    elif argv == ["pending"]:
        sys.stdout.write(cmd_pending())
    elif argv[:1] == ["publish"]:
        cmd_publish(argv[1:])
    elif argv[:1] == ["vault-archive"]:
        cmd_vault_archive(argv[1:])
    elif argv == ["notes"]:
        found = plan()[2]
        if found:
            title, body = notes_of(found)
            print(f"{title}\n\n{body}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
