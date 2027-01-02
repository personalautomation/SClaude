# Setting up

What a machine needs, and how sclaude is installed on it.

## The environment it is built for

sclaude was built and is used every day on one stack: a Next.js app on Supabase,
shipped through Vercel, developed on Windows under WSL2. Nothing in it names a
particular product, but this is the stack where every part of it works, and the
further a product is from it, the more of sclaude it simply goes without.

**Required.** sclaude does not run without these:

| what | why |
|---|---|
| Linux or WSL2 with systemd, or macOS with Homebrew | the commands are bash; the QA watch and the per-feature proxy are systemd user units, or launchd agents on macOS. On WSL, systemd has to be switched on (`systemd=true` in `/etc/wsl.conf`); `install.sh` says how if it is not. On macOS, see [below](#on-macos) |
| git, python3 | everything sclaude does goes through them |
| the `claude` CLI, with auto mode and Bash allowed | every step is a Claude Code session; without those settings steps 2–4 stop on permission prompts |
| a GitHub repository and `gh` 2.48 or newer, logged in with the `project` scope | issues, pull requests, the board and QA's verdicts all live on GitHub |

**Recommended.** Each one turns on part of the cycle; without it that part is
skipped, and sclaude says so where it would have acted:

| what | what it gives you | without it |
|---|---|---|
| a dev server that listens on `PORT` — `npm run dev` unless the product names its own in `.sclaude/config.json` (`commands.dev`); for a Node app on WSL, Node through nvm, which `wsl-update` keeps current | a dev server per feature at its own address, Claude checking its work in a browser | no dev server or browser check; the cycle still runs |
| a test suite the product names in `.sclaude/config.json` | the local, preview and production test gates | no test gates |
| an automatic Claude review on the product's pull requests (a `claude-code-review.yml` workflow — start from [sclaude's reference one](#what-sclaude-reads-from-your-review-workflow)) | the findings step 4 works through | step 4 has no findings to work from |
| a GitHub project board (`sclaude new` offers to make it) | the issue moving through `In progress`, `In QA`, `Done`; QA's hand-back | QA's verdict cannot be read from the board; `qa: auto` accepts in the issue alone |
| Vercel (`vercel` CLI, logged in) | previews and production from sclaude, production rollback | no preview, QA on a deployment or production step |
| Supabase | per-environment databases, migrations promoted and rolled back with care | no database handling |
| Docker (on WSL, Docker Desktop: sclaude starts it itself when it is not running) | a Supabase database of its own for every feature | features share the local database |
| Chrome from Playwright (`chrome-debug`); on WSL its window comes up on the Windows desktop through WSLg | Claude sees the feature in a real browser | Claude cannot look at what it built |
| the chrome-devtools MCP server, attached to `chrome-debug` (below) | the tools Claude drives that Chrome with; sclaude allows them in every step, and step 2 checks its work through them | Claude cannot look at what it built |
| `script` and `tmux` | the terminal recording the retrospective reads | the retrospective works without it |

The browser suite (`e2e`, `smoke`) is told where to look by two variables,
and its config (`playwright.config.ts` or its like) should read both:
`E2E_BASE_URL`, set against a preview or production, and otherwise
`E2E_LOCAL_URL`, the address of the feature's own dev server, which sclaude
sets for the local regression and in every step's session. A step's session
has no `PORT`, so a suite that builds its address from `PORT` alone falls back
to its own default there — usually `localhost:3000`, which is the list of
features, not this one:

```ts
baseURL: process.env.E2E_BASE_URL ?? process.env.E2E_LOCAL_URL ?? "http://localhost:3000",
```

`/sdemo` records with Playwright: the global install (`npm install -g
playwright && playwright install chromium`), or the product's own when it has
none. On Ubuntu 23.10 and later, Chrome may need the kernel's restriction on
user namespaces lifted for it before `chrome-debug` can start it; `chrome-debug`
says so and how ([tools](tools.md#binchrome-debug)).

The MCP server is connected once, for every project, and attaches to the
browser `chrome-debug` opens rather than starting one of its own:

```bash
claude mcp add --scope user chrome-devtools -- npx -y chrome-devtools-mcp@latest --browserUrl http://127.0.0.1:9222
```

**Optional.** For working away from the laptop:

| where | what | what it gives you |
|---|---|---|
| the machine | [Tailscale](https://tailscale.com); on WSL, installed inside WSL, not on Windows | features, SSH and code-server reachable from the phone over your tailnet |
| the machine | a Telegram bot of your own | sclaude's questions and keepawake on the phone |
| the machine | code-server | an editor in the phone's browser |
| the phone | the Tailscale app, signed in to the same account | the phone in the tailnet: features at their addresses, SSH, code-server |
| the phone | [Termius](https://termius.com) | SSH into the machine, to run sclaude and Claude from the phone |
| the phone | Telegram | the bot: questions, status, the feature cards |

With Tailscale Funnel the bot's menu, a feature and code-server open as a
Telegram Mini App on a phone without Tailscale (see
[below](tools.md#the-bot-as-an-app-in-telegram-with-no-tailscale-on-the-phone)). On WSL,
keepawake keeps Windows from sleeping while you work from the phone.
`./install.sh --extras` sets up the machine's side of the bot, keepawake and
code-server; Tailscale, code-server itself and the phone's apps you install
yourself ([keepawake, Configuration](tools.md#configuration)).

Claude Code plugins are your own choice; sclaude needs none of them. The
Vercel plugin is handy in sessions, while sclaude itself deploys and rolls back
through the `vercel` CLI. The Supabase plugin may be installed too: sclaude's
Supabase rules (`sclaude/policy/supabase.json`) deny its tools that apply
migrations, deploy edge functions or create, pause, restore and delete
projects and branches: a schema change goes as a migration file, through the
cycle.

`sclaude doctor` checks the required part, and inside a product the parts that
product uses.

## What sclaude reads from your review workflow

Step 4 is driven by what the automatic review on GitHub leaves on a pull
request, and sclaude reads it by fixed names and phrases. Start from the
reference workflow, `sclaude/templates/claude-code-review.yml`: copy it to
`.github/workflows/claude-code-review.yml`, give the repository the
`CLAUDE_CODE_OAUTH_TOKEN` secret, and adapt the prompt, the model and the effort
to taste. Whatever you change, keep what this section lists; the strings in
quotes are matched verbatim, and the reference workflow marks each one
**Coupled**. A workflow that writes none of it still works with sclaude, only
blindly: step 4 then opens a session on every pull request, whatever the
review found.

**The review job.** Its check name contains the word "review", and its own name
or its workflow's contains "claude". That is how sclaude tells the review from
the build, and from Vercel's "Preview Comments". Skip the job by its condition
when the pull request carries the `no-review` label: sclaude puts that label on
for a project reviewed on this machine. Run it again on a `/review` comment, the
way to ask for a review by hand.

**The findings check**, written after every review run, under exactly this name:

    Counts Green/Red sign based on open review comments — whole PR (no AI)

Write it twice under that name: once as a check run, which is the record, and
once as a commit status, which is the signal (a check run may land in a suite
that GitHub hides). On the check run:

| field | what sclaude reads in it |
|---|---|
| `conclusion` | `success`: nothing of the review is open on the whole pull request. `failure`: findings are open, or the review did not finish |
| `external_id` | `reviewed` only on a head the review actually read; the next run reads from there. `not-reviewed` otherwise: green when the review skipped on purpose (step 4 then closes, saying the pull request was not reviewed), red when it did not finish |
| title, findings open | "N unresolved review finding(s)…", with one link per finding in the summary, to its thread (`…#discussion_r<id>`) or its comment (`…#issuecomment-<id>`). Once every listed finding is resolved, by the review or by hand, sclaude knows the red is stale and asks for no session |
| title, findings lost | contains "reached neither a thread nor a comment": findings the review reported that stand nowhere on the pull request in a form the check can read. Always work for a session, and sclaude digs them out of the job log for it |
| title, review not finished | contains "review did not finish": the review handed back before the code-review skill and every agent it started had finished, failed, was cancelled, or ran without the list of earlier findings, or GitHub did not answer when the open findings were counted. sclaude runs the review again on that head once by itself, then asks whether to go on with the head unreviewed. It opens no session, since there is nothing to fix. That is when this check is the only red one: a review job that failed on the pull request itself is read by its own log first, and one cancelled there is a red check like any other, with no rerun by sclaude. When findings were lost too, write this title: the review that runs again brings them |

**Findings are review threads.** Each finding is an inline review comment
posted by a Bot account, on its file and line. sclaude counts the open threads,
hands them to the review session, and reads replies that begin with two marks:
"Resolved automatically: " (the review closed the thread as fixed) and
"Left as it is" from anyone but a Bot (the author declined the finding). A
review run on this machine may also reply "Still open: " on a thread it finds
fixed only in part; that reply decides nothing. 

**A finding outside the diff is a comment of its own.** GitHub takes a thread
only on a line of the diff, so a finding about any other line goes into an
ordinary comment by the login `claude`, one finding each, whose first line is
"`<path>:<line>` (not in this pull request's diff) — **<title>**", with
"(nit) " or "(pre-existing) " before the title of a minor one. A run that can
open no thread at all writes "(posted without a thread)" instead. sclaude
counts it with the open threads and hands it to the session. A comment has no
Resolve button, so it stays open until a later comment ends on its link and
begins with one of the two marks above: "Resolved automatically: " from the
workflow, or "Left as it is" from a person who belongs to the repository. A
later review that does not mention it again closes nothing.

**Minor findings are marked.** A nit, or a bug that was there before the
change, is posted like any finding but opens with the line
"**Minor: nit**" or "**Minor: pre-existing**", in plain sight: the action
strips HTML comments from what it posts. It is
open work like any other; the mark tells step 4's session how much it weighs.
A workflow that marks nothing has every finding treated as important.
The template asks `/code-review` for them with `--include-nits
--include-pre-existing`: without the two flags the skill leaves its nits and
pre-existing bugs out of what it hands back, and they are never posted. It
asks for every finding with `--max-findings all` too, so one run posts the
whole list rather than the skill's first ten.

**The job log.** Keep the action's full output in the log (`show_full_output:
true`). sclaude reads it to tell why a review did not run: Claude's usage limit
and when it resets, Actions minutes or billing, a runner that could not reach
the network. Each of those reruns the review once the limit resets, stops step 4, or moves
the review to this machine — never to a fixing session. It also reads the code-review skill's own result line,
for findings that reached no thread.

Once a run has answered, sclaude keeps the review's conversation from its job's
log: it shows on the review map which files the run opened, and the files the
commits since the last review changed that the run never opened are read by
one short pass on this machine. Nothing more is needed for it than the full
output. The run's answer comes from its last result's structured output:
`found`, `resolved` (a list), `unthreaded`, `full_rerun` and `complete`, as the reference
workflow's JSON schema names them; where its delta began, from the
`base_sha` of the `.claude-review/open-findings.json` it hands the review
(the journal's previous head when there is none).

## Keeping a product's keys outside your user (a preview)

Out of the box a product's hosting and database keys sit in a file on your
machine ([secrets](config.md#secrets)). sclaude's broker keeps them away from
a session's commands, but anything that runs as you — a package's install
script, a changed copy of sclaude — can still read that file. Moving the keys
out of your user closes that: they then live where your user is not root,
and the code that uses them is code your user cannot change. sclaude asks for
an operation by name (deploy a preview, deploy production, promote, roll
back, push the migrations, a listed read) and gets back the output, with every
key masked.

It is a preview, off until a product turns it on: a product whose config does
not name `secrets.via` runs exactly as before, and nothing asks for a vault, a
workflow or a password.

**Choose where the keys go.**

| | A vault on this machine | A vault host | GitHub Actions |
|---|---|---|---|
| `via` | `sudo` | `ssh <user@host>` | `actions` |
| Where the keys live | under a user of their own on this machine | under that user on another machine | in the repository's environment secrets |
| Fits | Linux or macOS of your own, where your user cannot become root unasked | a team, or any machine where the first column is refused | production, with nothing to install or patch |
| A call takes | well under a second | a network round trip | half a minute to start, and Actions minutes |

The vault on this machine is refused where your user can become root without
asking, because there it would protect nothing: passwordless `sudo`, the
`docker` group (root-equivalent, Docker Desktop's WSL integration included),
and WSL at all (`wsl.exe -u root` and the Windows drives reach past it). On
WSL use a vault host or GitHub Actions. Where you use `sudo`, prefer a
touch (a security key through `pam_u2f`) to a typed password: a password
typed on a compromised account can be captured.

One product can split: `"via": {"default": "ssh sclaude-vault@vault.example",
"protected": "actions"}` sends production's operations to GitHub Actions and
the rest to a vault host ([secrets](config.md#secrets)).

### A vault, on this machine or a host

Everything below runs at a terminal on the vault's machine, as a person:
root's commands ask the password (or the touch) every time, and sclaude only
prints them.

1. **Install it.** `sclaude vault init` prints the lines for the newest
   release that carries the vault: download its archive, signature and
   signing key with `gh release download`, then compare the archive's sha256
   and the key's fingerprint with the ones under "Checks" on that release's
   page at [sclaude.dev](https://sclaude.dev/releases/), in a browser. Go on
   only if both match: nothing installed yet can check the first install for
   you. Then `init` (with `--sudo <you>` for a vault on this machine) and
   `install`, as printed. `init` shows the pinned key's fingerprint once more.
   `install` then fetches the Supabase and Vercel command-line tools the
   release pins, each checked against its pinned hash (the Vercel one needs
   Node.js 20 or newer with npm 9.6.7 or newer, installed system-wide, not
   through nvm); when one could not be fetched, `sclaude vault status` says
   so, and `sudo vault-admin tools` fetches it again. An update that cannot
   fetch a tool the vault already has changes nothing and says why: fix
   that, then run it again.
2. **Register the product.** `sclaude vault add` writes a starting policy
   into your own config folder and prints the path. Fill in its targets (the
   Vercel project — one for preview and production alike, since a rollback
   lists and follows production through the target reads go to; `add` says
   so when they differ — each environment's Supabase project) and its keys, each
   with its service, rights and scope, then run the printed `sudo vault-admin
   add <policy>`. It shows the policy it is about to install and asks you to
   type a confirmation, then each key's value at the terminal — never on the
   command line.
3. **A private repository**: `sudo vault-admin deploy-key <id>` prints a
   public key. Add it to the repository's deploy keys, read-only: the vault
   fetches production's tree itself, from the protected branch.
4. **A vault host**: on the host, `sudo vault-admin add-caller <name>
   <public key file> --products <id>` lets that key ask for operations and
   nothing else — no shell, no forwarding. Use a key of its own for it on
   your machine, not your admin login to the host. `add-caller` shows what it
   installs and asks for the same typed confirmation. sclaude calls plain
   `ssh`, which never asks anything on its behalf, so name that key for the
   host in your `~/.ssh/config` (`Host <host>`, `User sclaude-vault`,
   `IdentityFile <the key>`, `IdentitiesOnly yes`), then connect once by hand,
   `ssh <host> '<id> status'`, to compare and accept the host's key.
5. **Keys you already have**: `sudo vault-admin import <id> <secrets file>`
   takes the file in and removes it. Then rotate every key that was in it at
   its provider and enter the new value with `sudo vault-admin set-key <id>
   <key>`: the old ones were readable until now.
6. **Name it in the product's config**: `"secrets": {"vault": "<id>", "via":
   "sudo"}`, or `"via": "ssh sclaude-vault@<host>"`. `sclaude vault status`
   then asks the vault, and `sclaude doctor` checks it, the machine's own
   `vercel` and `supabase` logins that go past it (with the logout), and
   whether this machine may hold a vault at all.

`sclaude vault audit` lists who asked for what. To update the vault,
`sclaude vault update` prints the download and the `install` line; the
install checks the signature against the key pinned at the first install and
refuses an older version. sclaude says when an operation needs a newer vault,
and refuses it until then — it never falls back to a file of keys.

**Sealed to the machine (Linux with a TPM 2.0).** `sudo vault-admin seal`,
once the vault is installed, keeps the vault's keys sealed to this machine's
TPM and to the vault's own installed code: a copied disk or a backup does not
open, and neither does a vault whose files changed without `vault-admin
install` — checked at each boot, before the keys open. When the keys do not
open after such a change, the refusal names the version they are sealed to:
install that one again (`sclaude vault update <version>` prints its download)
and reboot. Until they open, `install` takes no other
version, and says whether a reboot will open them; `vault-admin seal
--discard` starts over instead, without the keys (and, on a machine whose TPM
is gone, with a store that is not sealed). It guards the keys at rest, and
the vault's own files against a change made while the machine is off; it is
not a lock against root on the vault's machine, nor against someone who can
rewrite the rest of its disk too. WSL has no TPM, and the option is not offered there.

### GitHub Actions

1. Copy `sclaude/templates/sclaude-ship.yml` to the product as
   `.github/workflows/sclaude-ship.yml`.
2. Set its `SCLAUDE_REF` to the commit of the sclaude release you took it
   from: each release names it under "Checks" on its page, as
   `SCLAUDE_REF for a product's sclaude-ship.yml: <sha>`. Only a full commit
   sha is accepted; a branch or a tag is refused before any key is used. To
   take a newer sclaude, change it through a pull request like any code.
3. In the repository's Settings → Environments, create `preview` and
   `production`. On each, "Deployment branches and tags" → "Selected
   branches", with only the default branch: the keys then go only to the
   workflow as it is on that branch, reviewed and merged.
4. On each, the secrets `VERCEL_TOKEN`, `SUPABASE_ACCESS_TOKEN` and
   `SUPABASE_DB_PASSWORD`, and the variables `VERCEL_ORG_ID`,
   `VERCEL_PROJECT_ID` and `SUPABASE_PROJECT_REF` — the ones the product uses.
   The targets come from here, never from a file in the product's tree.
   Give each environment a database project of its own: with one behind
   both, a branch's migration pushed for a preview is already in
   production's database, and the next production push stops on a
   migration the default branch does not have. The hosting project, on the
   other hand, is one: the same `VERCEL_ORG_ID` and `VERCEL_PROJECT_ID` on
   both. A rollback lists production's deployments and follows the rollback
   through `preview`, since a read on `production` would wait for its
   reviewer at every look; with two projects it would read the wrong one.
   `sclaude doctor` says so when the two differ.
5. Optionally, on `production`, "Required reviewers": every production
   operation then waits for a person's yes in GitHub's app, and sclaude says
   so with the run's link.
6. Merge the workflow into the default branch and set `"secrets": {"via":
   "actions"}` in the product's config. With the hosting's link in the
   environments rather than in the tree (no `.vercel` folder, no
   `vercel.json`), name what the product uses in `.sclaude/team/policy.json`,
   `"integrations": ["vercel", "supabase"]` (the ones it uses), and commit it:
   without it sclaude does not see Vercel and offers no preview, production
   or rollback. `sclaude doctor` says so.
7. On your machine, give `gh` a token that cannot administer the repository:
   a fine-grained token with Actions, Contents and Pull requests, without
   Administration and Environments. A token that can administer it can lift
   the branch rule of step 3. `sclaude doctor` checks the token, the two
   environments' branch rules and their secrets.

Production then deploys only the default branch's head, the one sclaude
expects; a branch that moved since is refused, not shipped. When GitHub is
down there is no rollback from your machine on `actions`: use the hosting's
dashboard.

### Turning it off, and what it does not cover

Turning it off is moving the keys back, by you: put them in the product's
secrets file again and remove `via`. A config key alone cannot switch it off
for keys that are in a vault or an environment, and that is the point: the
config is a file a session can edit.

Not covered: what the product's own running code needs on your machine (its
dev `.env.local` — keep those keys worthless, a local database per feature);
a value a provider prints back that was never a key; and anyone who is root
where the keys are. Which step may read and which may ship is still enforced
by sclaude's broker, on your user: that guards against mistakes, not against
code that runs as you.

## What sclaude reads from your ship workflow

With `"via": "actions"` sclaude dispatches the product's ship workflow and
reads its result by fixed names. Start from
`sclaude/templates/sclaude-ship.yml`, which marks each of them **Coupled**;
whatever else you change, keep these:

- **The file** is `.github/workflows/sclaude-ship.yml`, run by
  `workflow_dispatch` from the default branch.
- **The inputs** `operation`, `sha`, `argument` (a JSON array of strings) and
  `request` (a one-off word). Check the tree out by `sha`: a feature's commit
  may be on no branch yet, so sclaude pushes it first to the hidden ref
  `refs/sclaude/preview/<branch>` of the repository — no workflow runs on it,
  and it is deleted when the feature's tree is removed.
- **The run's name**, `run-name: sclaude <operation> <request>`: sclaude
  finds its own run by it.
- **The environments** `preview` and `production`, with the secrets
  `VERCEL_TOKEN`, `SUPABASE_ACCESS_TOKEN`, `SUPABASE_DB_PASSWORD` and the
  variables `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`, `SUPABASE_PROJECT_REF`.
- **The step** named `Run the operation`, whose log sclaude prints.
- **The artifact** `sclaude-result`, whose last line is the result:
  `sclaude-result: {"protocol": 1, "operation": …, "ok": …, "exit": …}`, with
  `url` where a deployment was made or named and `refused` (a sentence) where
  the workflow would not run it. Exit 0 is done, 3 refused, 4 an operation
  the workflow does not know.
- **`SCLAUDE_REF`**, a full commit sha of a sclaude release.

## Installation

```bash
curl -fsSL https://sclaude.dev/install | bash
```

That clones this repository into `~/sclaude` over HTTPS — no SSH key to GitHub
needed — and runs its `install.sh`, its questions asked at your terminal.
The clone leaves out what sclaude does not run, the files of its website
(sclaude.dev's pages, pictures, videos and decks): nothing of them is
downloaded or put on disk. The guides in `docs/` are there. To have the site's
files too, run `git sparse-checkout disable` in the clone.
Arguments for the installer go after `bash -s --`
(`curl -fsSL https://sclaude.dev/install | bash -s -- --extras`), and
`SCLAUDE_DIR` names another folder. Run again over an existing clone, it runs
that clone's `install.sh` again and changes nothing else. A fix of sclaude
goes out by a push (`sclaude.contribute`): over HTTPS to this clone's origin,
or to your fork over the protocol of gh's `git_protocol`. If `gh auth login`
did not set up git's credentials for GitHub, run `gh auth setup-git` once.
The same by hand, the site's files included:

```bash
git clone https://github.com/personalautomation/SClaude.git ~/sclaude
cd ~/sclaude && ./install.sh
```

The checkout may live under any name. `install.sh` can be run as often as you
like: it links sclaude's commands into `~/.local/bin`, the skills into
`~/.claude/skills` and the status line into `~/.claude`, installs and enables
sclaude's systemd units (launchd agents on macOS), and wires up this
repository's git hooks. A unit an update of sclaude changes is rewritten by the
next sclaude command by itself.
`~/.local/bin` has to be in `PATH` (it usually is). Without a working systemd
on Linux it lays out the links, enables nothing, says what to do, and exits
with an error.

By default that is sclaude alone. The machine tools that grew up next to it —
[keepawake](tools.md#binkeepawake) and its Telegram bot, code-server,
[wsl-update](tools.md#binwsl-update) — come with `./install.sh --extras`. A machine
that already has them keeps them on a plain re-run. A Mac takes all of them but
wsl-update and the Windows side, which are WSL's.

### On macOS

sclaude is written for bash 4 and the GNU tools, and a Mac has bash 3.2 and
BSD's. So on macOS it runs with Homebrew's builds ahead of the system's:
`install.sh` checks for them first and, at your yes, installs what is missing:

```bash
brew install bash coreutils gnu-sed grep gawk findutils util-linux
```

Homebrew itself has to be there already ([brew.sh](https://brew.sh)). The
`sclaude` commands put those builds first on `PATH` by themselves, for
everything they start, so your shell's `PATH` and its own `bash` stay as you
have them; only the GNU directories go first, never Homebrew's `bin` as a
whole, so a Node from nvm still wins over Homebrew's.

In place of the systemd units, launchd agents in your login session, written
into `~/Library/LaunchAgents` and loaded by `install.sh`:

| agent | what it does | Linux's |
|---|---|---|
| `sclaude.watch` | asks GitHub what QA has done, every five minutes | `sclaude-watch.timer` |
| `sclaude.proxy` | every feature's dev server at `<feature>.localhost:3000` | `sclaude-proxy.socket` |
| `sclaude.gate` | the phone's entry behind `tailscale funnel`: launchd listens on `127.0.0.1:3001` and starts the gate on the first connection | `sclaude-gate.socket` |

Their logs are in `~/Library/Logs/sclaude/`. `sclaude doctor` says whether
each is loaded and whether a formula is missing; `./install.sh` again loads
an agent that is not and reloads one whose file changed since it was loaded
(by itself, or by an update of sclaude), and leaves the rest running. An agent it keeps off — the proxy or the gate while another process
holds its port — is not left in `~/Library/LaunchAgents`, where launchd would
load it at the next login: the note says what holds the port, and
`./install.sh` once it is free installs the agent.

With `--extras`, more of them:

| agent | what it does | Linux's |
|---|---|---|
| `keepawake` | counts what holds the Mac awake, once a minute | `keepawake.timer` |
| `keepawake.hold` | holds it with a power assertion while there is work ([keepawake on macOS](tools.md#keepawake-on-macos)) | `keepawake-linux.service` |
| `keepawake.telegram` | the Telegram bot; written only once `~/.config/keepawake/env` has its token and your chat id ([Configuration](tools.md#configuration)) | `keepawake-telegram.service` |
| `keepawake.code-server` | code-server on the repository chosen in the bot; loaded, and started only by the bot's button | `code-server.service` |

A closed lid is held only with a sudoers rule for `pmset`, which `install.sh`
offers, shows the undo for, and adds at your yes (`--lid` without asking).

code-server comes from Homebrew (`brew install code-server`) or its standalone
install in `~/.local`, run by keepawake's own agent, which the bot starts and
stops — not with `brew services`, which neither the bot nor keepawake sees —
and configured in `~/.config/code-server/config.yaml` as on
Linux. A Mac has no `localhost:8080` forward: that one is for a Windows
browser outside the tailnet, and a Mac's browser opens code-server at its own
address. The bot's links and the funnel need the `tailscale` command on
`PATH`, which the Tailscale app installs from its settings (or
`brew install tailscale`). Docker Desktop is started when a feature's database
needs it, as on WSL.

It asks three questions about this machine, once (a re-run keeps the answers):

- **Updates of sclaude.** `notify` (recommended): each start lists what is new
  on this repository's `main`, and `sclaude update` takes it once you have read
  it. `auto`: each start takes it by itself; when your own commits or edits
  in the checkout stand in the way, the start says a newer version is there
  and the command that takes it, and goes on. Commits of yours that `main`
  already has — a pull request of yours taken in — no longer hold it back,
  unless you work through a fork. `off`: sclaude never fetches itself.
- **Sending fixes of sclaude back.** The retrospective and the friction reviews
  can fix sclaude itself and send the fix to this public repository (see "When
  a session finds a bug in sclaude"). `ask`: you see the commits and the files,
  and nothing goes out without your send ("Send, reopen or drop?"). `send`: it
  goes out by itself. `off`: no session changes sclaude on your machine.

- **When a fix may name your product.** Before a fix of sclaude is sent it is
  searched for your product's name, numbers and paths. `ask`: the matching
  lines are shown with "Send, reopen or drop?", and nothing goes out without
  your send. `auto`: they are shown, and it goes out without the question.
  `off`: the same as `ask` — your send, given after seeing them, is yours.

`./install.sh --update=notify|auto|off --contribute=ask|send|off
--leaks=ask|auto|off` answers them without asking. Run without a terminal, the installer leaves them unset, and
unset means "ask": the first start asks about updates, and every send asks.
The answers live in this checkout's git config (`sclaude.update`,
`sclaude.contribute`, `sclaude.leaks`). Apart from these, what sclaude sends goes to your own
services: your product's GitHub and deploys, and Telegram if you set the bot up.

Then run `sclaude doctor`. It lists what the machine still lacks and the command
that fixes each gap. Run inside a product, it also runs the checks the product
asks for in `.sclaude/config.json`.

## Updating and removing

### Where updates come from

sclaude updates itself from the `main` branch of **the repository your checkout
was cloned from** (its `origin`), by the rule you chose at installation
(`sclaude.update`: each start takes it, or says what is new for
`sclaude update`, or never looks).

> **Installed from a fork, sclaude takes nothing from this repository.** Your
> checkout's `origin` is then the fork, so every update comes from the fork's
> `main`: a fix or a new feature published here reaches you only once
> somebody brings it into the fork (GitHub's "Sync fork", or
> `git pull https://github.com/personalautomation/SClaude.git main` and a push
> to the fork). The fixes your sessions make to sclaude go to the fork too,
> not here. To stay on this repository's updates, clone this repository
> itself; `sclaude propose` makes a fork for your pull requests by itself when
> you cannot push here, and leaves `origin` where it is.

A unit or agent the update changed is rewritten by the next sclaude command by
itself.

### Removing sclaude from a machine

There is no uninstaller; these steps undo what `install.sh` did.

1. **Finish or drop the features in progress** — `sclaude done <name>` after a
   merge, `sclaude drop <name>` otherwise. Each removes the feature's worktree
   (beside the product, `<product>-<feature>`) and its own database stack in
   Docker.
2. **Stop the background units.** On Linux and WSL:

   ```bash
   systemctl --user disable --now sclaude-watch.timer sclaude-proxy.socket sclaude-gate.socket
   # with --extras, also:
   systemctl --user disable --now keepawake.timer keepawake-linux.service \
     keepawake-windows.service keepawake-telegram.service wsl-update.timer \
     code-server-local.socket code-server.service
   rm ~/.config/systemd/user/{sclaude,keepawake,wsl-update,code-server}*
   systemctl --user daemon-reload
   ```

   On macOS, for each agent in `~/Library/LaunchAgents` whose name starts with
   `sclaude.` or `keepawake`:

   ```bash
   launchctl bootout gui/$(id -u)/sclaude.watch   # and the others, by name
   rm ~/Library/LaunchAgents/sclaude.*.plist ~/Library/LaunchAgents/keepawake*.plist
   ```

3. **Remove the links.** The commands in `~/.local/bin` that point into the
   checkout (`sclaude`, `sclaude-notify`, `sclaude-watch`, `sclaude-proxy`,
   `chrome-debug`, and with the extras `keepawake*`, `code-server-*`,
   `wsl-update`), the skills in `~/.claude/skills` (`pr`, `sreview`,
   `scontrib`, `sdemo`, `isleep`) and `~/.claude/statusline.py`.
4. **Take sclaude out of Claude Code's settings.** In `~/.claude/settings.json`,
   remove the hooks that run `skills/isleep/night.py`, and the status line if
   you pointed it at `statusline.py`.
5. **Remove the lid rule, if you added one**: `sudo rm
   /etc/polkit-1/rules.d/49-keepawake.rules` on Linux, `sudo rm
   /etc/sudoers.d/keepawake` on macOS. On WSL with the extras, delete
   `C:\Users\<you>\.keepawake`.
6. **Delete what it kept**: `~/.claude/sclaude/` (your cycle records),
   `~/.config/sclaude/`, `~/.config/keepawake/` (the bot's token), and the
   checkout itself.

### Removing sclaude from a product

What sclaude left in a product's repository:

- the `.sclaude/` folder — `config.json`, `team/` and `people/` are committed,
  `local/` never is;
- `.vercelignore`, when sclaude wrote it;
- a few lines in `.git/info/exclude` marked "Written by sclaude";
- the refs `refs/sclaude/demo/*`, `refs/sclaude/dropped/*` and, on origin,
  `refs/sclaude/turns/*` and `refs/sclaude/preview/*`;
- `.git/sclaude-machine` in each clone;
- on GitHub, the labels it added (`no-review`, `deployed-preview`,
  `deployed-prod`) and the review workflow, if you added it from sclaude's
  template.

Commit the removal of the committed ones. The comments, board moves and commit
trailers it wrote stay in the product's history as its record.
