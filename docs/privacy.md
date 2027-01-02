# Privacy: what leaves your machine

sclaude has no telemetry. It sends nothing to its authors: no usage
statistics, no crash reports, no analytics. What it sends goes to services you
already use, under your own logins, with three exceptions that touch this
public repository, each a setting you choose when you install. Phone access,
which you turn on from the bot, adds the DNS lookups and the funnel that puts
the phone's gate on the internet, both described below.

**From this repository to you: updates** (`sclaude.update`). Code merged into
`main` here runs on your machine only as you choose: `notify` lists the new
commits at each start and waits for `sclaude update`, `auto` takes them at
each start, `off` never fetches.

**From you to this repository: fixes of sclaude** (`sclaude.contribute`).
The retrospective and the friction reviews may fix sclaude itself. Such a
fix is sent here as a commit on `main` (maintainers) or as a pull request from
a fork `gh` makes in your account. It carries the diff and its commit
messages, your git name and email, your developer name in the branch, and a
link to the Claude session that made it. All of it is public. `ask` shows
you the commits and the files and waits for your yes, `send` sends without
asking, and `off` keeps sessions from changing sclaude at all. `sclaude
propose` sends your own commits, only when you run it.

**Your product's details in such a fix** (`sclaude.leaks`). Before a fix is
sent, sclaude searches it for your product's name, issue and pull-request
numbers, and paths of its files. The search is a heuristic and will not
catch everything: a table name or business logic described in a commit
message can still get through. `ask` shows the matches with the question
"Send, reopen or drop?" and nothing goes out without your send; `auto` sends
with them; `off` asks as `ask` does — a send you give after seeing them is
yours. Nothing is decided for you: a question nobody answers is asked again
when the tree is next opened.

**To your own services**, as part of the cycle:
- Anthropic: everything a Claude Code session reads, as with any Claude Code
  use, and what you send it. A message to any session sclaude opens (not one you resume by hand with `claude --resume`; in a workshop or a review of friction, outside the product's tree, only the shapes of keys are known) that holds one of
  the keys sclaude holds for the product (its Vercel and Supabase keys), or a
  key that says what it is (a GitHub or
  Anthropic token, an AWS key, a private key), is stopped before it is sent,
  and you are told which key to take out. A key in what sclaude itself opens
  a step with, gathered from the issue or a log, is warned about instead.
- Your product's GitHub: issues, comments, pull requests, and demo videos
  attached to issues (`demo` in the product's config). While a feature ships, or
  runs its preview's tests, a ref in the repository (`refs/sclaude/turns/`) holds
  its name, your developer name, the time, a process number and a hash that
  stands for your machine, so that other developers' sclaude waits for it.
- Your deploy target: preview and production deploys (`ship`,
  `previewRegression` and `prodRegression`).
- Your team's metrics repository, if the product's config names one under
  `metrics`: your cycle records for that product.
- Telegram, only with `--extras` and a bot token you created: questions,
  their context, progress lines and demo videos go to your own bot's chat.
  With phone access turned on, the bot checks whether your machine's
  `ts.net` name is published yet: it asks Google's public DNS (`dns.google`)
  for the zone's nameserver and then that nameserver, which is Tailscale's,
  for your machine's name. When that one gives no answer it asks
  `dns.google` for the name itself, and when `dns.google` cannot be reached
  it asks the resolver of the network you are on. So the name reaches
  Tailscale, often Google, and sometimes your local network's resolver.

**A product's keys outside your user** (`secrets.via`, a preview). With it,
the product's hosting and database keys leave your machine's files: they are
kept by a vault under a user of its own — on this machine or on a vault host
you run — or in the product's GitHub environments. sclaude sends that vault
or workflow the name of an operation, its arguments and, for a preview, the
feature's tree; it gets back the output with every key masked. The vault keeps
an audit of who asked for what (never a value) on its own machine. Installing
and updating a vault downloads its signed archive from this repository's
releases, when you run the printed lines; nothing is sent back.

**From the site, sclaude.dev.** sclaude itself never calls it. Three things
there are fetched by you or your tools: the install script, when you install
with `curl … | bash`; the help page, when you open a `what to do:` link a
message ends with; and the config's schema, which an editor that reads JSON
Schema fetches when your product's `.sclaude/config.json` names it in
`"$schema"`. Each is a plain request for a public file, served by GitHub Pages;
the help page counts its visits as every page of the site does, with
Cloudflare's cookieless analytics. Delete the `"$schema"` line and the editor
asks for nothing.

**What stays on your machine.** Session transcripts, terminal recordings,
each feature's history and its DORA page, the journal of what went to a feature's Telegram topic and came back (`.sclaude/local/feature/telegram-log.jsonl`, with no token, address or key in it), and your cycle records
(`~/.claude/sclaude/`) when no `metrics` repository is set. The product's
`.sclaude/local/` is kept out of git and out of every Vercel upload; a
feature's friction log lives there and goes with its tree, and so does its
audit trail: of the prompts and transcripts it keeps only their hashes, of
your answers the question, the reply and who gave it (the name your git
config or your Telegram account gives), and only its last hash goes to the
issue. The proposals you declined at retrospectives are kept in the main checkout's `.sclaude/local/retro-declined.md`, written only on your word and read by every later retrospective of the product; a retrospective works on a copy in its feature's `.sclaude/local/feature/`, which goes with the tree. What the reviews
keep from it — the deferred friction and the rules sclaude learns — goes to
the product's `.sclaude/` and is committed to the product, never to this
repository.

**What listens.** The proxy on `:3000` answers only this machine and your
tailnet. The phone's gate is on `127.0.0.1:3001` and is reachable from the
internet only through `tailscale funnel`, which the bot turns on when you
turn on phone access, and off with it. Each feature's dev server, and the
build its regression runs against, listens on `127.0.0.1`: sclaude moves a
Node server that would take every interface (`next dev`, `next start`) there,
so the proxy is the way in.

**Where the settings are.**
- This machine: the git config of this checkout. `./install.sh
  --update=… --contribute=… --leaks=…` changes them; `sclaude doctor` shows
  them.
- A product: its `.sclaude/config.json`, and `sclaude config`.
- The Telegram bot: `~/.config/keepawake/env`.
