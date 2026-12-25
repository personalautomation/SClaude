# The vault: a plan

A plan for issue 18 ("Secure Sentinel"), written to be built by another
session. It replaces the issue's phase 3 ("integrity of sclaude itself") with
a different mechanism and reorders the rest. This file goes away when the
last phase lands; what stays true moves to `docs/sclaude.md`.

## What is asked

1. Only sclaude reads the product's secrets. It decides who gets what.
2. A changed sclaude — edited on disk, or a tampered update — cannot get the
   secrets, however hard it tries. Some files are allowed to change.
3. Trusted: the OS kernel, root, what `sudo` does, classical cryptography.

## Why "hash sclaude, then let it read" cannot hold

The natural design — compare the checkout with the repository, and release
the secrets on a match (or encrypt them under a key derived from the code's
hash) — fails for reasons no hash fixes:

- **Who compares?** A check that runs as the developer's user is itself code
  the attacker can replace. A key derived from the code's hash can be derived
  by anybody: the code is public.
- **What is compared is not what runs.** sclaude is bash and Python. Between
  the check and the use there are `PATH`, `~/.local/bin`, `PYTHONPATH`,
  `LD_PRELOAD`, git's config and hooks, `~/.bashrc`, `node_modules`, and
  `ptrace` on a child the attacker started. All of them belong to the same
  user. A verified file is not a verified process.
- **After release the value sits in a process of that user**, where every
  other process of that user can reach it.

Operating systems and password managers that do bind a secret to unmodified
code all rely on a measurer the attacker cannot touch: the kernel checking a
code signature (macOS Keychain ACLs, Android Keystore), a TPM sealing to boot
measurements, or — on Linux, where scripts cannot be signed that way — plain
privilege separation: the trusted code is owned by root, runs as another
user, and its integrity is the file system's permissions (sudo itself,
ssh-agent's setgid bit, polkit helpers, 1Password's root-owned setgid
helper, systemd's credentials). See "Prior art" below.

With root trusted, the third is available and is enough. So:

**The part of sclaude that touches secret values leaves the developer's
user: it becomes either a small program owned by root and run as its own OS
user — the vault — or a workflow on the product's protected branch. Root
ownership, or the branch's protection, is what keeps it unmodified; a
signature checked by root at install time ties the vault to the repository.
Everything else in sclaude is "the files allowed to change": it never holds
a value, so its integrity is no longer a condition for the secrets'
safety.**

## What is guaranteed, and what is not

- **G1 — values.** No process of the developer's user — a session, a package's
  install script, an edited or tampered sclaude — can read a vaulted value.
  Held by: the keys living where that user is not root — a vault host, or
  GitHub's environment secrets — and trusted code the user cannot change.
- **G2 — operations.** What the developer's user can *cause* with the values
  is a closed table — the vault's code with its root-owned policy, or the
  workflow on the protected branch. Reads from a list; writes within dev and
  preview; production only for what the product's protected branch holds on
  GitHub, optionally behind the person's approval.
- **G3 — step rights** (a planning session reads, a coding one writes) are
  *not* a boundary yet. The vault cannot tell a session from the orchestrator:
  both are the same OS user. They stay where they are today, in
  `key_broker.py`, as protection against accidents, and become a boundary
  only when sessions run in a sandbox (the issue's phase 1), which reaches
  neither `sudo` nor the ssh key.

Not covered, and said so in the docs: what a product's own running code
needs (its dev `.env.local` — the answer there stays "make dev secrets
worthless": a local database per feature); a value a provider prints back
(masked on the way out, list kept to commands that print none); an attacker
who is root.

## Shape: one table of operations, two places that hold the keys

The orchestrator and the broker stop running hosting and database commands
with keys of their own. They ask for an **operation** by name — the same
names everywhere — through one seam on the user's side
(`sclaude/lib/core/secret_ops.py`, with a shell wrapper for the ship code):

```
secret_op <product> <operation> [arguments]   (a tree, when one is sent, on stdin)
  → exit code, the operation's output with every value masked, a JSON result line
```

Behind the seam a product picks where its keys live. Both are built from the
first phase on; a product may use one for everything or split by scope.

| | **A vault host** | **GitHub Actions** |
|---|---|---|
| Keys live | on a machine the laptop's user is not root on, under the user `sclaude-vault` | in the repository's environment secrets |
| The trusted code | the vault program, root-owned there, installed from a signed release | the workflow file on the protected branch |
| Reached by | `ssh` with a forced command — or `sudo` on a Linux or macOS machine whose own root is closed | `gh workflow run --ref <protected branch>`, then the run is watched |
| Production's rule | the vault fetches the protected branch itself | the environment deploys only from the protected branch |
| Approval | `approve: password` / `phone` (phase 4) | the environment's required reviewers, from GitHub's app |
| Cost of a call | tens of milliseconds | 20–60 s to start, Actions minutes |
| Good for | reads, previews, anything frequent; a team's shared vault | production, with nothing to run or patch |
| Main key left on the laptop | the ssh key that can only *ask* | the `gh` token — which must not be able to administer the repository |

The product's `.sclaude/config.json` names it:

```json
"secrets": {"vault": "<product id>", "via": "ssh sclaude-vault@host"}
"secrets": {"via": "actions"}
"secrets": {"vault": "<product id>", "via": {"default": "ssh sclaude-vault@host", "protected": "actions"}}
```

`via` is `sudo` (the vault on this machine — a Linux or macOS machine of
the developer's own), `ssh <user@host>` or `actions`. The config is a file a
session can edit, and that is harmless: pointing `via` elsewhere sends a
request to a place that holds no keys. What a key may do is never in it.

### The operation table (the same names on both)

| Operation | Scope | Rule |
|---|---|---|
| `vercel read <listed command>`, `supabase read <listed command>` | any | on the list; flags from an allowlist per command |
| `vercel deploy-preview` | preview | the tree is data: uploaded, never run |
| `db push` (typed: the migrations applied by the vault's or the workflow's own CLI) | dev, preview | the migrations are data |
| `vercel deploy-prod` | protected | the tree of the protected branch, taken by the trusted side itself; the caller names the commit it expects and is refused when they differ |
| `vercel promote <deployment>` | protected | a deployment the hosting itself reports as a production one of this project — a preview, built from any tree, is refused; the action is handed the id of the record that was read, never the name that was sent |
| `vercel rollback <deployment>` | protected | an earlier production deployment of this project, checked the same way |
| `db push` | protected | migrations of the protected branch |
| `run <name>` — a product's own command with keys (phase 3) | per policy | see phase 3 |
| `hand-over <key>` | dev only | vault only, and only a key the policy marks `"handover": true` |

Two rules hold on both sides and are what a review of either checks first:

- **Targets come from the trusted side.** The Vercel org and project, each
  environment's database project: from the vault's policy, or from the
  environment's variables. A `.vercel/project.json` in a tree is not read for
  them.
- **A step that holds a key above its scope runs no product code.** A
  preview deploy uploads a feature's tree; it does not run its scripts with a
  token that could also deploy production. (Vercel's token is per project,
  not per environment, so this is the rule that keeps a preview from being a
  way to production.)

**One hosting project.** Under `via`, preview and production are one
Vercel project, with a database project each. sclaude's rollback lists
production's deployments and follows a rollback's status through a read
that is not scoped to production: a read on production's scope would, on
Actions, wait for production's reviewer at every poll. With two projects it
would list the wrong one; `vault-admin add` and doctor's Actions check say so
when the targets name two.

A key that is handed over leaves G1 by definition; the person marks it so in
the policy. Today's `"broker": false` becomes "this key is in neither place":
the legacy file, labelled unprotected by doctor.

### The protocol (number 1), as every side spells it

Written once here so that the pieces can be built apart; each spelling
becomes a "coupled strings" entry in `docs/couplings.md` with a bench.

**Operations** (the names the seam sends, the vault's table and the
workflow's `operation` input):

| Name | Arguments | stdin |
|---|---|---|
| `version` | — | — |
| `vercel-read`, `supabase-read` | the CLI's words and flags, after `--` | — |
| `deploy-preview` | `--sha <commit>` | a `git archive` tar (vault); the workflow checks the commit out |
| `deploy-prod` | `--sha <commit>` (the head the caller expects) | — |
| `promote`, `rollback` | `<deployment id, or its url without a path>` | — |
| `db-push` | `--scope <environment>` `--sha <commit>` | the tar, for a scope that is not protected (vault) |
| `hand-over` | `<key name>` (vault only) | — |
| `status`, `audit` | vault only | — |

**The vault's command line:** `vault [--caller <name>] <product> <operation>
[arguments]`. Under ssh the forced command supplies `--caller` and the rest
is read from `SSH_ORIGINAL_COMMAND`, split with `shlex`, never run by a
shell.

**The result line.** The operation's own output goes to stdout and stderr,
masked. The last line of stdout is

```
sclaude-result: {"protocol": 1, "operation": "…", "ok": true, "exit": 0, "url": "…", "refused": "…"}
```

`url` where the operation made or named a deployment, `refused` (the reason,
a sentence) instead of running. The workflow prints the same line, writes
it to the job's summary and uploads it as the artifact `sclaude-result`.

**Exit codes:** 0 done; 3 refused (as `REFUSED` in `key_broker.py`); 4 the
operation or the protocol is not known to this side; anything else is the
tool's own.

**`version`** answers `sclaude-result: {"protocol": 1, "version": "<vault
version>", "operations": [...]}`; the seam refuses to go on when the
protocol it speaks is newer.

**The workflow:** `sclaude-ship.yml`, `workflow_dispatch` with the inputs
`operation`, `sha`, `argument` (a JSON array of strings), `request`;
`run-name: sclaude <operation> <request>`; environments named `preview` and
`production`; secrets `VERCEL_TOKEN`, `SUPABASE_ACCESS_TOKEN`,
`SUPABASE_DB_PASSWORD`; variables `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`,
`SUPABASE_PROJECT_REF`.

**The seam:** `secret_ops.py <repo> <operation> [arguments]`, the tar on its
stdin when there is one; it reads `secrets.via` (and `secrets.vault`) from
the product's config in the main checkout, as `envs.config` does, picks the
way by the operation's scope, passes output through and exits as above.
For tests it takes the commands it runs from `SCLAUDE_VAULT_SSH`,
`SCLAUDE_VAULT_SUDO` and `SCLAUDE_VAULT_GH` when set (this is the user's
side, where an environment switch decides nothing that matters).

### A — the vault program

One program serves `sudo` and `ssh`; only the way in differs.

- **Files.** A system user `sclaude-vault` with no login of its own: no
  password, and over ssh only the forced command (it has `/bin/sh`, which
  sshd needs to run that command).
  `/opt/sclaude-vault/<version>/` and the link `current` — code and tools,
  root-owned. `/etc/sclaude-vault/` — root-owned: `allowed_signers`,
  `callers`, `products/<id>.json` (policy). `/var/lib/sclaude-vault/` — the
  vault user's, 0700: keys, `clones/<id>.git`, `audit.jsonl`.
- **The way in, ssh.** A line per caller in the vault user's
  `authorized_keys`, written by `vault-admin add-caller`:
  `command="/opt/sclaude-vault/current/bin/vault --caller <name>",restrict <key>`.
  The laptop's key can ask for operations and nothing else: whatever it
  asks for, the forced command runs instead, and nothing is forwarded.
  The laptop names its key for the vault's host in `~/.ssh/config` and
  accepts the host's key once by hand: the client never answers that
  question itself. The caller's name goes into the audit; a team is several lines.
- **The way in, sudo.** One sudoers file, written the way `lid_add` in
  `install.sh` writes its rule (through `visudo -cf`):
  `<user> ALL=(sclaude-vault) NOPASSWD: /opt/sclaude-vault/current/bin/vault`,
  and `<user> ALL=(root) /opt/sclaude-vault/current/bin/vault-admin` with
  `Defaults!…/vault-admin timestamp_timeout=0`.
- **The program.** Python, standard library only, `#!/usr/bin/python3 -I`.
  On start it checks that every directory from `/` to its own files, its
  interpreter and its tools is root-owned and not group- or world-writable,
  and refuses otherwise. It takes nothing from the caller's environment or
  working directory and builds its children's environment from scratch.
- **Tools.** Its own copies under `/opt/sclaude-vault/<version>/tools/`,
  pinned by hash in the release: the Supabase CLI (one binary, published
  checksums); the Vercel CLI installed by root with `npm ci --ignore-scripts`
  from a lockfile in the release. The release carries the pins and the
  lockfile, not the tools: `install` fetches them before it moves `current`,
  and stops there if the version in use has a tool it could not fetch
  (the signed release in use installed again, the repair of a changed vault,
  goes on without);
  `vault-admin tools` fetches what is still missing. Each hash is checked
  before anything is unpacked or run.
  The Vercel CLI is a native binary since its version 68, so node is
  needed for npm at install time alone (a system one, root-owned), and
  nothing an operation runs is interpreted by it.
- **Input is data.** A tree for a preview arrives as a `git archive` stream
  on stdin, unpacked with path, link and size checks into a directory of the
  vault's own. A tree holds no `.git` at any depth and names its commit, or it
  is refused: the hosting CLI runs git where it stands, and a repository's
  own config runs commands. As a second layer every tool run in a sent tree
  gets a `GIT_DIR` that is an empty directory of the vault's.
- **Production's input is fetched.** From the vault's own clone of the
  product's repository, at the head of the protected branch. A private
  repository is read with a deploy key of the vault's own, read-only and
  one per product (`vault-admin deploy-key <id>`), against a host key
  pinned when the key was made.
- **What root installs is shown first.** `vault-admin add`, `import` and
  `add-caller` print what they are about to install — targets, keys by
  name and rights, a caller's fingerprint, never a value — and wait for a
  typed yes: the file they read was written by the user's side. A policy's
  strings must print as themselves and what is shown is escaped, so the
  screen cannot be redrawn under the question; `import` removes only the
  file it opened. A sealed store that did not open is never written over
  (`set-key`, `add` and `import` refuse; `seal --discard` is the stated
  way to start again).
- **Output** is streamed back through a filter that replaces every key of
  the product with `***`.
- **Audit.** Caller, product, operation, arguments, verdict, exit code —
  never a value — appended to `audit.jsonl`; `vault audit` prints it. The
  feature's history rows (`key.<service>`) are still written on the user's
  side.

**Installing and updating.** `vault-admin init` makes the user, the
directories and the way in, and pins the maintainers' signing key, showing
its fingerprint. A vault release is an archive and a detached signature
(`ssh-keygen -Y sign -n sclaude-vault`) attached to the GitHub release by
`.github/release.py publish` to every release, the same bytes while
`vault/` is unchanged — without the signing key it stops before tagging, so
that the newest release is always one to install from; `vault-admin install`
verifies it as root before unpacking a new version and moving `current`, and
refuses a version older than the installed one, and another archive of the
installed version (its hash is kept); `release.py` refuses to build one for
a changed vault whose version did not rise. Root never runs git in a
user's repository. The rest of sclaude keeps auto-syncing from `main`; it
speaks to the vault through a numbered protocol, and when it needs a newer
vault it says so and refuses the operation — never a fall back to a readable
file. A development install (`--unsigned <dir>`, a typed confirmation)
exists for working on the vault, and doctor reports it while it is in place.

Two honest limits:

- **The first install is trust on first use.** Nothing installed can check
  the first installer. The guide has the person compare the archive's hash
  and the key's fingerprint with the ones on the release's page, from a
  browser.
- **A password typed on a compromised account can be captured** (an alias
  for `sudo` in a shell's start-up file). Where the vault is on the laptop
  itself (`sudo`), the guide recommends a touch instead of a password
  (`pam_u2f`). On a vault host the person's admin login is a key of its own,
  not the laptop's asking key.

**Registering a product.** `vault-admin add`: its id, repository and
protected branch, its hosting targets, its keys — typed at the terminal,
read with `getpass`, never an argument — each with `service`, `rights`,
`scope`, the fields `product_secrets.py` has today. `import` takes an
existing secrets file in, removes it, and tells the person to rotate every
key in it: it was readable until now.

**Where `sudo` is allowed.** Only on a machine where the user cannot become
root unasked. doctor checks, and `init` refuses on a hit:

1. passwordless sudo (`sudo -n true` succeeds);
2. the `docker` group — root-equivalent by Docker's own documentation, with
   Docker Desktop's WSL integration as much as with the engine;
3. WSL at all: `wsl.exe -u root` from inside the distribution, and a Windows
   drive mounted writable (a file left in Windows' start-up folder runs the
   same later). Closing both costs every Windows program sclaude starts
   (`wt.exe`, `powershell.exe`, the Windows side of keepawake). So **on WSL
   the answer is `ssh` or `actions`, and `via: sudo` is refused there.**

### B — GitHub Actions

- **The workflow.** `sclaude/templates/sclaude-ship.yml`, copied into the
  product like `claude-code-review.yml`: `workflow_dispatch` with the inputs
  `operation`, `sha`, `argument` and `request` (a nonce sclaude makes, put
  into `run-name` so the run can be found). One job per scope, each bound to
  an environment (`preview`, `production`); the keys are that environment's
  secrets, the targets its variables.
- **Always run from the protected branch.** sclaude dispatches with
  `--ref <protected branch>`, and every environment is restricted to that
  branch. So the workflow's own text is always reviewed, merged code; a
  feature's tree is checked out as data, at the commit `sha` names. For a
  protected scope the job refuses a `sha` that is not the branch's head.
  A feature's commit may not be on GitHub yet (the preview gate redeploys a
  fix before it is pushed), so before a tree operation sclaude pushes it to
  a hidden ref of the product's repository, `refs/sclaude/preview/<branch>`
  (`PREVIEW_REF`, `secret_op_tree`), force-updated: it runs no workflow and
  publishes no branch, and it is deleted when the feature's tree is removed
  (`preview_ref_drop`, from `remove_worktree`). A push that fails is said in
  words, and nothing is dispatched.
- **Every piece of code it runs is named by a full commit sha.** sclaude's
  own at a release's commit (`SCLAUDE_REF`, which `release.py publish`
  prints; the job refuses to start on anything but a sha), each action,
  and the hosting CLI from the lockfile in sclaude's checkout at that
  commit. A tag can be moved to other code by whoever holds the
  repository it lives in; a sha cannot.
- **The result.** The job writes one JSON line (`{"operation", "ok",
  "url"…}`) to its summary and as an artifact; sclaude reads it and the log,
  which GitHub masks itself. The run is polled (`gh run view`) up to an
  hour; a run waiting for a reviewer is said as such, with its link.
- **The contract is coupled text.** The inputs, the `run-name` shape, the
  environment names and the result line are written out for products in
  `docs/setup.md` ("What sclaude reads from your ship workflow") beside the
  review workflow's; a bench fails when a coupled string is missing from the
  template or the reader, as `tests/review-contract.py` does.
- **The `gh` token is the key that matters.** A token that can administer
  the repository can lift an environment's branch rule and run a workflow
  that prints its secrets. doctor checks that the machine's token cannot
  (a fine-grained token with Actions, contents and pull requests, without
  Administration and Environments), that each environment is restricted to
  the protected branch, and that it holds the secrets the template names;
  the protection itself is changed in a browser, with the second factor.
- **Reads work, slowly.** `vercel read …` through a workflow takes half a
  minute. The broker says so once and runs it; a product with frequent reads
  puts `default` on a vault host.
- **Previews without a key.** Where the product's hosting builds previews
  from pushed branches by itself, `deploy-preview` is "find the deployment
  of this commit" — a read. An integration's setting, not a new backend.

### The machine's own logins

`vercel login`, `supabase login` and an administering `gh auth` leave
account-wide tokens in the developer's home, past either place. doctor names
each for a product with `via`, with the logout.

### Turning it off, and checking that sclaude is unchanged

**Off is the default, and off costs nothing.** A product without `via` in
its config runs as today: the string form `"secrets": "<file>"` and the
object form with `keys` keep their meaning, `secrets_export` and
`key_broker.py` take the paths they take now, nothing asks for a vault, a
workflow, a password or a new tool, and doctor says nothing about any of
it. Every change on the user's side is behind one test — "does this
product's config name `via`" — made in one place (`secret_ops.py`), and a
bench (`tests/secret-ops.py`) runs today's two forms through the broker and
`secrets_export` and fails on any difference in what is run, exported or
printed. The existing benches (`tests/key-broker.py`,
`tests/product-secrets.py`) pass unedited.

A product without `via` in its config runs as today.
Turning the protection on is moving the keys; turning it off is moving them
back, by the person. A config key cannot switch it off for keys that are in
a vault or an environment, and that is the point: the config is a file a
session can edit.

**"Run the request only when sclaude is unchanged."** The vault cannot make
that a barrier, on either side:

- Whoever wants the keys does not need to change sclaude. They call the
  vault themselves (`sudo -u sclaude-vault vault …`, the ssh key, `gh
  workflow run`) and leave every file as published.
- A remote vault and a workflow do not see the laptop at all; a hash the
  caller sends about itself is the caller's word.
- A local vault can read the checkout, but files on disk are not the process
  that asked.

What is asked for is delivered the other way round: the request is not
*checked* against the published code, it is *executed by* the published
code — the vault's own root-owned copy, or the workflow on the protected
branch. The caller's code decides nothing that matters.

What a check of the checkout does give is **evidence**: a session or an
install script that edited a hook or a module is noticed at the next
operation, instead of never. So it is built as that, and named as that:

- `integrity` in the vault's policy for the machine (`/etc/sclaude-vault/`,
  so changed with the password, never in a product's config): `off`, `warn`
  (the default where the vault is local), `refuse`.
- On an operation the local vault compares the checkout it was called from
  with the tree of `origin/main` it fetches itself into a clone of its own:
  every tracked file's hash, and no untracked file under `bin/`, `sclaude/`,
  `keepawake/`, `skills/`. A checkout behind `main` by published commits
  passes. `warn` says what differs, on the terminal and in the audit;
  `refuse` also refuses operations on a protected scope.
- A maintainer working on sclaude sets `warn` or `off`; a workshop's
  worktree is never the checkout that calls.
- With `ssh` and `actions` the same comparison is a line of `sclaude
  doctor`, on the user's side, and is information only.
- `warn` comes with phase 1; `refuse` with phase 2, when there are
  operations on a protected scope to refuse.

### A simpler design that was weighed: the keys file encrypted

"The file is encrypted under the code's hash and the person's password;
anything changed, it does not decrypt."

- The code's hash adds nothing to the key: the published files are public,
  so anybody computes the hash of the unchanged code while running changed
  code.
- The sudo password cannot be a key: its hash is in a file only root reads,
  and a key derived from the typed password has to be typed — at every ship,
  or once into an agent that then answers every process of the user.
- Whoever decrypts holds the values as the developer's user, which is where
  this plan started.
- "Does not decrypt when something changed" is sealing to a measurement. It
  needs a measurer the attacker cannot touch — a TPM and a measured boot
  chain — which measures the boot, not a script, and which WSL does not
  have.

What encryption does give is protection at rest — a backup, a copied disk, a
session that only reads files while no ship is running. The vault's store
may be encrypted with a root-only key (`systemd-creds`) for the first two;
it is not a substitute for the separate user.

### Sealed to the machine: the TPM (local vault, Linux)

Where the machine has a TPM 2.0 and systemd, the local vault's store can be
sealed to it. Optional, with `vault-admin seal` once the vault is
installed; WSL has no TPM and the option is not offered there.

- **At rest.** The keys are kept as one `systemd-creds` blob encrypted with
  the TPM and the host key (`--with-key=host+tpm2`), bound to the Secure
  Boot state (`--tpm2-pcrs=7`). A copied disk, a backup, the same disk in
  another machine: the blob does not decrypt.
- **Sealed to the vault's own code.** A root-owned unit that runs once at
  boot measures the installed vault — every file under
  `/opt/sclaude-vault/current/`, its tools included — into PCR 23, and the
  blob is bound to that PCR too (`--tpm2-pcrs=7+23`, the values of the
  moment). The vault resets and extends the PCR itself, with the TPM's own
  commands written to `/dev/tpmrm0`: settled on a real machine, where
  `systemd-pcrextend` measures nothing unless the machine booted a unified
  kernel image, and a value predicted on the command line was not what
  `systemd-creds` bound. A vault whose files changed without
  `vault-admin install` measures differently at the next boot, and the keys
  do not decrypt for it. `install` and `tools` seal again for what they put
  in place, and `var/lib/sclaude-vault/sealed` keeps what the store is
  sealed to: the version, its tools, the measurement. A store that did not
  open is never sealed over. Until it opens, `install` takes that version
  alone, older than the installed one or not, with those tools alone, and
  says whether the measurement is back.
  npm's own `node_modules/.package-lock.json` is removed after an install,
  since npm 10 and 11 word it differently.
- What it holds against: a disk read on another machine — a copy, a backup,
  the disk moved — and the vault's files changed while the machine was off,
  as long as what measures them (the interpreter, systemd) is as it was.
  What it does not: root can reset PCR 23 and replay the measurement, which
  anyone can compute from the published release, and whoever can rewrite
  the whole disk offline is root at the next boot. It measures the vault,
  not the rest of sclaude, for the reasons above.
- The status says whether the store is sealed and to which vault; a blob that does not
  decrypt is said with its own `what to do:` line (re-enter the keys, or
  boot the configuration it was sealed in).

## Phases

Each phase lands on every way out, is pushed on its own and leaves the
cycle working. A product without `via` runs exactly as today throughout.

The feature ships as a **preview**: the guides, the config's README and the
vault's own `status` say so until a product has run on it for a while. Phases
1 and 2 are the preview — three ways out (`sudo`, `ssh`, `actions`), reads,
preview and production deploys, rollback, the typed `db push`, the integrity
line, the TPM seal. Breadth first: each way does the same short table, and
what a way cannot do yet it refuses in words rather than half-does. Phases 3
and 4 follow only when a product asks for them.

### Phase 1 — the seam, and reads

- `sclaude/lib/core/secret_ops.py` and its shell wrapper: the operation
  names, the three ways out, one result shape.
- `vault/` at the repository's top: `vault.py` (operations, policy, masking,
  audit, the self-check), `vault_admin.py` (init, install, add, add-caller,
  import, set-key), `tools.lock`. `main(argv, root)` takes the root
  directory as an argument so the benches run it unprivileged in a temporary
  tree — no environment switch in the installed entry point. Both ways in,
  `ssh` and `sudo`; the signature check from the first version.
- `sclaude/templates/sclaude-ship.yml` with the `read` operations; the
  dispatch, the wait and the result reader.
- `key_broker.py`: for a product with `via`, a listed command goes through
  the seam; an off-list command is refused and noted in the friction log,
  unless the vault's policy hands a key over. `LISTED` and a per-command
  flag allowlist move to one table both sides read (the vault ships its own
  copy; the template's is generated from it and checked by a bench), and
  `tests/key-broker.py`'s agreement with `VERCEL_READS` in
  `forbidden-commands.py` follows.
- `sclaude vault status|audit|update` (on the process map's `COMMANDS`) and
  the doctor checks of both sides.
- The integrity comparison, as `warn` (it needs only the vault's own clone
  of sclaude's repository), and the TPM seal where the machine has one.
- Benches, counting through `tests/lib/tally.py`: `tests/vault.py` (policy,
  flags, masking, tar unpacking, the self-check refusing a writable path,
  audit), `tests/vault-install.py` (the sudoers and `authorized_keys` text,
  both systems through `SCLAUDE_OS`, a bad signature and an older version
  refused, `sudo` refused on WSL), `tests/secret-ops.py` (the seam against a
  fake `ssh` and a fake `gh`), `tests/ship-contract.py` (template against
  reader).

### Phase 2 — the orchestrator ships through the seam

- `secrets_export` in `project.sh` exports nothing for a product with `via`;
  its callers (`run_vercel` and the block in `vercel.sh`, `rollback.sh`,
  doctor's `whoami`) ask for typed operations.
- Vault: its clone and the fetched-tree rule; `deploy-preview`,
  `deploy-prod`, `promote`, `rollback`, typed `db push`.
- Actions: the same operations as jobs; the reviewer's wait carried to the
  phone.
- The deploy log a fix session is shown arrives masked from either side;
  `product_secrets.py mask` stays for products without `via`.
- The key by scope rather than the strongest (the issue's open item) falls
  out: the scope is the operation's.

### Phase 3 — a product's own commands, and protected env files

`database.promote`, `applyPreview` and `schemaDump` are the product's
scripts and run with credentials. A script is the product's code, so for it
G1 can only mean "code that reached the protected branch".

- Vault: `run <name>` — the command line copied into the policy when the
  person approves it; for a protected scope run from the fetched tree; as a
  second system user, `sclaude-run`, that cannot read the vault's store, in a
  directory made for the run, with only the variables the policy lists.
- Actions: a job of its own per scope, holding only that scope's database
  keys and never the hosting token; for a protected scope the tree is the
  branch's head.
- Protected environments' files (`.env.prod`) become that run's variables,
  and leave the checkout.
- `docs/config.md` says the typed `db push` is the better choice where a
  product can use it.

### Phase 4 — approval

Vault: `approve: password`, then `phone` — a second bot token, held by the
vault and unknown to the keepawake bot; the chat it accepts is in the
policy. Actions: required reviewers are GitHub's; the guide says how to set
them, and what `ship: auto` means with them on.

### Later, outside this plan

- The session sandbox (the issue's phase 1), now mostly settings: with it
  sessions lose `sudo` and ssh keys, the orchestrator gives each a socket of
  its own, and G3 becomes real. Dev keys are masked there.
- GitHub and Telegram tokens, used on almost every call: a
  credential-injecting proxy, which only makes sense with the sandbox's
  network allowlist.
- The issue's "sclaude runs only as published" check is dropped as a
  condition for secrets. A doctor line that the checkout differs from
  `origin/main` may stay as information.

## What each phase also owes the repository

From `CLAUDE.md`, so the builder does not rediscover it:

- English everywhere; commit messages too.
- "Coupled strings" entries: the operation names (the seam, the vault's
  table, the template's jobs); the sudoers and `authorized_keys` lines
  against the path the vault runs under; the protocol number on both sides;
  the workflow's inputs, `run-name` and result line against their reader;
  the policy's key fields against `product_secrets.py`.
- `sclaude/config.example.json`, its README section and a shape in `SHAPES`
  (`config_schema.py`) for `secrets.via` and `secrets.vault`;
  `docs/config.md`.
- New messages with a `what to do:` line get an entry in
  `docs/troubleshooting.md` (`tests/help-links.py`).
- `docs/setup.md` (a vault host, the ship workflow and its contract, the
  token's rights), `docs/privacy.md`, `docs/cycle.md` (who ships),
  `docs/sclaude.md` (how it works); the README and the wiki's concept page —
  this changes what sclaude offers a team.
- New commands and the reviewer's wait on the process map; new history
  words in `process_history.py`.
- macOS: the same sudoers shape; the user is made with `sysadminctl`;
  `/usr/bin/python3` there needs the command line tools, and Homebrew's
  Python is user-writable, so it is never the vault's interpreter.
- Nothing here knows one product: targets, commands and scopes are the
  policy's or the environment's.

## Prior art

Checked on 2026-12-10; each line is what the project's own pages say.

- **1Password, Linux.** The `op` binary is setgid to a group the user is not
  in; the desktop app accepts a connection only from a peer with that group.
  Only root can make such a file, so the group proves a root-installed
  binary. On macOS and Windows the same check is the peer's code signature.
  Its stated limits: root, and anything that runs `op` in the terminal the
  person authorised — the binary is authenticated, not the caller's intent.
  That is G1 without G2, and why the vault has an operation table.
  <https://www.1password.dev/cli/app-integration-security>
- **macOS Keychain.** An item's ACL names the applications trusted by their
  code signature. For a script the code is the interpreter, so trusting it
  trusts every script. No help for bash and Python.
  <https://developer.apple.com/documentation/security/access-control-lists>
- **gnome-keyring.** No separation between programs of one user, by design;
  its own pages call per-application separation within a session theatre.
  <https://wiki.gnome.org/Projects/GnomeKeyring/SecurityPhilosophy>
- **ssh-agent, gpg-agent.** The key cannot be read (not dumpable, no
  ptrace), but any process of the user can ask the agent to sign. Again the
  value is safe and its use is not.
- **systemd credentials.** `LoadCredentialEncrypted=` releases a secret to
  one unit; without a TPM (WSL2 has none) the key is a root-only file. It
  binds to the unit, which is root-owned, not to a hash of what it runs —
  the same foundation as here. Usable later for encryption at rest.
  <https://systemd.io/CREDENTIALS/>
- **IMA, fs-verity, dm-verity, TPM-sealed secrets, SPIRE's unix attestor,
  enclave key release.** They gate on a measurement taken by the kernel or
  hardware. Scripts are a known gap (the measured file is the interpreter),
  and none is practical on a laptop under WSL2.
- **Agent secret brokers** (Infisical Agent Vault, Fly's tokenizer, Docker
  Sandboxes, Claude's Managed Agents vaults): the agent holds a placeholder
  and a proxy swaps the real value on the way to an allowed host. Every one
  puts the broker outside the agent's boundary — the host against a sandbox,
  or another machine. None protects a broker that shares a user with the
  agent; Infisical's answer is "run it on a separate host".
- **Claude Code's own sandbox** now has what the issue's phase 2 wanted:
  `sandbox.failIfUnavailable`, `sandbox.allowUnsandboxedCommands: false`,
  `sandbox.filesystem.denyRead`, and `sandbox.credentials` entries with
  `mode: "mask"` and `injectHosts` (a per-session placeholder swapped by the
  sandbox's proxy; needs `network.tlsTerminate`; honoured only from user or
  `--settings`, never a repository's). It covers Bash commands and their
  children, not the Read tool or hooks. bubblewrap sets `no_new_privs`, so
  `sudo` does not elevate inside it. The masked value is read by Claude Code
  as the developer's user, so masking and the vault are two tiers: masked
  keys are hidden from a session, vaulted keys from the user.
  <https://code.claude.com/docs/en/sandboxing>
- **Signed updates.** `ssh-keygen -Y sign` / `-Y verify` against an
  allowed-signers file with a fixed namespace is the lightest fit; an
  `ed25519-sk` key needs a touch, so an agent on the machine cannot sign.
  The updater refuses a version older than the installed one.
- **Providers.** Vercel now issues project-scoped tokens (`vercel tokens
  create <name> --project <id>`), still none read-only; Supabase has scoped
  tokens with read-only capabilities. The vault's keys should be these.
  Vercel documents OIDC for its CLI from GitHub Actions, while another of its
  pages says it is unsupported — untested.
- **The industry's usual answer** to production credentials on a laptop is
  not to keep them there: CI with an environment that needs a reviewer. Side
  B of this plan is that.

## Decisions

Taken on 2026-12-10, by the person or left to the planner:

- Keys are held outside the developer's user in one of two places, a vault
  host or GitHub Actions; both are built from the first phase.
- The local vault (`sudo`) is a full choice for a developer on Linux or
  macOS; on WSL it is refused, and `ssh` or `actions` is used.
- The local vault's store can be sealed to the machine's TPM, and to the
  vault's own code.
- The protection is off until a product moves its keys; the integrity check
  is evidence, set in the vault's own policy.
- **The first vault host.** None is bought for this. The maintainer's
  products start on `actions`; the vault program is built and benched
  against a fake `ssh`, and tried for real on a Linux machine with `sudo` or
  on the first host a team offers. For developing it under WSL,
  `vault-admin init --unsafe-machine` installs it locally behind a typed
  confirmation, and doctor says for as long as it stands that it protects
  nothing there.
- **Production's default gate**: the protected branch's head alone, so that
  `ship: auto` and auto mode keep working; a reviewer or `approve` is the
  product's choice.
- **Product scripts with production credentials**: the typed `db push`
  first; phase 3 for products that cannot move to it.
- **The signing key**: an ed25519 key with a passphrase typed at each vault
  release, kept out of any agent; `allowed_signers` takes several keys, so a
  FIDO2 key is added later without a new install.
- **Previews on Actions**: the hosting's own builds from pushed branches
  where a product has them, a job otherwise.
- **When GitHub is down** there is no rollback from the laptop on
  `actions`; the person uses the hosting's dashboard. No second path is
  built.

Asked of the person, not blocking phase 1: whether merging to the protected
branch stays possible with the laptop's token (it bounds what "production
only from the protected branch" is worth); how previews are built today;
what reads the protected env file on the laptop; whether a team will share
a vault soon.
