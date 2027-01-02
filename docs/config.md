# The product's config, key by key

Everything sclaude knows about a product is in one file in the product's
repository, `.sclaude/config.json`, committed with the code. This page explains
every key in it: what it does, the values it takes and what happens when it is
left out. The same explanations come with the example file,
[`sclaude/config.example.json`](../sclaude/config.example.json), and
`sclaude config` shows them beside your values.

## How the file works

**Writing it.** `sclaude new` in a repository without the file offers to write
one: it reads the tests from `package.json`, the manuals and migrations from the
layout, the environments from the `.env` files and the board from the
repository's GitHub project, and shows everything before it writes. What it
could not work out you add by hand, with this page beside you.

**Every key is optional, and nothing is guessed.** What the file leaves out is
not done: without `regression` there is no test gate, without `manuals` step 1
gets no table of contents, without a way to deploy production is never offered.
sclaude says so where it would have acted. A default that fits one product
would be a wrong guess about the next, so the only defaults are the ones named
below for each key.

**The team's file and your own choices.** The committed file is what the team
recommends. The keys with a fixed set of values — those in
[Choices](#choices-you-can-make-for-your-machine) — can also be set from
`sclaude config` or the bot's 🧩 menu, and such a choice is yours alone: it is
kept in `.sclaude/local/config.json` beside the committed file, outside git, and
wins over the committed value key by key. Setting a choice back to the team's
value removes it from there. So your `ship: auto` is not everybody's, and the
committed file in the main checkout stays what origin holds. Do not edit the
committed file by hand without committing: production stops until the main
checkout's copy is what origin holds, and says where the two differ.

**Which copy is read.** The main checkout's file is read for every feature, so
a choice made today applies to features begun before it. A key the main
checkout lacks is taken from the feature's own copy, so a feature whose branch
adds a key can use it before the branch merges. The commands under `commands`
and `database.local.cli` are read from the feature's copy first when its branch
changed them, since they describe the branch's code. `maintainers`,
`environments` and `devLogin` are read as `origin/main` has them, never as a
feature's branch does: a branch cannot make itself a maintainer or point itself
at production.

**Unknown keys.** `sclaude config` lists a key sclaude does not read as such,
so a misspelt key is visible rather than silently ignored.

**Help from your editor.** A first line of
`"$schema": "https://sclaude.dev/schema/config.json"` lets VS Code, JetBrains
IDEs and any editor that reads JSON Schema complete the keys, show what each
one is for and the values a choice takes, and mark a misspelt key or a value
sclaude does not know as you type. `sclaude new` writes that line into the file
it offers; add it by hand to a file written before. The schema is built from
the same explanations as this page.

## Choices you can make for your machine

Each of these takes one word from a fixed list. Any other word, or none, means
the default.

| key | values | default |
|---|---|---|
| `review` | `github`, `github-local`, `local`, `off` | `github` |
| `qa` | `github`, `both`, `auto`, `auto-own` | `github` |
| `merge` | `github`, `both`, `auto` | `both` |
| `ship` | `ask`, `auto`, `off` | `ask` |
| `previewRegression` | `full`, `smoke`, `none` | `full` |
| `prodRegression` | `full`, `smoke`, `none` | `full` |
| `demo` | `on`, `off` | `on` |
| `demoVoice` | `on`, `off` | `on` |
| `simplify` | `on`, `off` | `on` |
| `acceptanceReword` | `ask`, `write` | `ask` |
| `partAccept` | `whole`, `each` | `whole` |
| `sleep_mode` | `auto`, `on`, `off` | `auto` |
| `metricsTeam` | `real`, `demo` | `real` |

### review

Where the pull request's review runs at step 4.

- `github` — the review workflow in GitHub Actions, on the repository's runner
  minutes and its Claude token. When its Claude job cannot run (the
  subscription's limit, no Actions minutes, a runner without network), step 4
  stops and says why.
  A repository with no review workflow at all — no review check on any commit
  of the pull request, and no active workflow with a review word in its name
  or its file's name (a workflow answering @claude mentions is not one) — is
  not reviewed: step 4 closes with no session, saying the pull request was NOT
  reviewed and how to have it reviewed. That holds with no checks at all too;
  just after a push sclaude waits for the review's check before deciding.
- `github-local` — the same, and when the workflow cannot run the feature moves
  to the review on this machine for the rest of its life, and other features
  for a while after.
- `local` — sclaude runs the same review on this machine, under the Claude
  account logged in here, and posts its findings as threads on the pull
  request, as the workflow would. It costs your Claude usage and no Actions
  minutes. Nothing on Actions counts in this mode: what the project's CI
  checked must be in the `local` stage of `regression`, which runs on this
  machine before steps 2 and 4 close. Set from `sclaude config`, `local` also
  switches the repository's Actions workflows off (they would fail on every
  push and mail about it), and going back to `github` switches on again the
  ones it switched off.
- `off` — no review; step 4 waits only for the checks and people's comments.

With `local` and `off` the pull request is opened with the `no-review` label,
the workflow's own switch, so the workflow skips itself at no cost. What the
review workflow has to write for sclaude to read it is in
[Setting up](setup.md#what-sclaude-reads-from-your-review-workflow).

### qa

Who accepts the feature once the preview's regression is green.

- `github` — a person checks the preview against the acceptance criteria and
  moves the issue to the board's Done column; sclaude waits.
- `both` — the same, or `a` pressed in sclaude's wait: sclaude ticks every
  acceptance criterion in the issue and moves it to Done itself.
- `auto` — sclaude does that at once and waits for nobody: the preview's
  regression is the only check.
- `auto-own` — `auto` when the issue was opened by the person working on it
  (the GitHub account sclaude runs as), `github` for anybody else's issue, so
  its author checks what they asked for. When GitHub does not say who opened
  it, sclaude waits for a person.

An issue sclaude accepted gets a comment saying so, so the board's history does
not read as a person's look. QA is waited for only when `board.columns.done` is
set. With no board to carry QA's word — no `board` section, the issue on no
board or on one with no Status set, or no issue — `auto` (and `auto-own` on your own issue) accepts in the
issue alone: every criterion ticked and the comment, and `merge: auto` merges
on it. Under `github` and `both` the merge question then says nobody signed
off.

### merge

Who merges the pull request once QA passed.

- `github` — somebody merges it on GitHub; sclaude waits.
- `both` — the same, or sclaude asks, and `m` pressed in its wait merges from
  here.
- `auto` — sclaude merges as soon as QA passed and GitHub allows it, and carries
  on.

Never before QA: with `qa: github`, `merge: auto` still waits for the board —
unless there is no preview for QA to look at (no `deploy.preview` and not on
Vercel, below). With no board, `merge: auto` asks, unless `qa: auto` accepted
the feature.

### ship

Whether the merge goes on to production.

- `ask` — after the merge sclaude asks "Ship to production?".
- `auto` — shipped without the question. It is still asked when QA or a check
  was passed over on the way, or when other features' code merged since the
  last ship would go out with it — or might: on Vercel, what production serves
  is asked at production's `siteUrl` (below), and without one, or with no
  answer, sclaude cannot tell and asks. A product with no preview has no QA to pass
  over: its features ship after the merge unasked. And it is asked when the
  release it waited for did not end green, and when the line for production
  cannot be reached ([One release at a time](cycle.md#one-release-to-production-at-a-time)).
- `off` — sclaude never deploys production; the issue closes as merged and
  accepted, and shipping is done by hand.

### previewRegression and prodRegression

What the regression against the preview (before QA) and against production
(after the ship) runs.

- `full` — the stage's whole list in `regression.preview` or `regression.prod`.
- `smoke` — only `regression.smoke`, the product's few vital paths; the whole
  list where the product declares no smoke list.
- `none` — no regression at that stage, and no gate.

### demo

Whether the feature is shown as video (the `/sdemo` skill).

- `on` — step 2 records a demo before its Accept question. When the code
  changed since, it is recorded again: before QA where a person does QA, or
  before the last epilogue with `qa: auto` (or `auto-own` on your own issue).
- `off` — no demo videos anywhere in the cycle; the report and the criteria are
  the check.

### simplify

Whether Claude Code's `/simplify` cleans the feature's code: reuse, simpler
code, efficiency. The review in step 4 looks for bugs, not for this.

- `on` — step 2 runs `/simplify` before its Accept question; a feature built in
  parts runs it in each part's session, over that part. Step 4 runs it once
  more in a polish round once the review has nothing left open, over what was
  changed since step 2's `/simplify` (the whole pull request when that point
  is not known); with nothing changed since, there is no polish round.
- `off` — no `/simplify`, and no polish round.

### acceptanceReword

What becomes of an acceptance criterion the review reworded in the plan: QA
ticks the issue's wording, so a criterion left worded the old way there is
ticked as it was.

- `ask` — as the review closes, the plan's wording is shown beside the
  issue's, and written into the issue at your yes, its box emptied; a no is
  kept for that difference, so it is not asked again.
- `write` — written into the issue without a question as a step 4 session
  ends on its own (its done marker; one you stop with /exit leaves it to the
  close), and once more as the review closes. A criterion someone reworded in
  GitHub alone, the plan left as it was, is overwritten by the plan's wording
  too.

### demoVoice

Whether a recorded demo is spoken.

- `on` — each step's caption is read aloud on the video, in English, by a speech
  model that runs on this machine's processor; it is fetched once, about
  350 MB.
- `off` — silent videos.

### partAccept

For a big feature built in parts
([Big features in parts](sclaude-guide.md#a-feature-start-to-finish)).

- `whole` — you see it once, when every part is built, and accept it then.
- `each` — every part's session also ends on its demo and the Accept question,
  and the whole is accepted again at the end.

Either way the accepted parts become one pull request.

### sleep_mode

When step 4's review goes on by itself, as `[g]` does: no question after a
review pass, a failed pass runs again, the fixes are checked, open findings go
back to a session.

- `auto` — while your `/isleep` night over every session is on (not an
  `/isleep here` one), and asking again once you are back.
- `on` — always.
- `off` — only where `[g]` is ticked by hand.

A `[g]` set by hand on a feature, on or off, wins over this.

### metricsTeam

Who the metrics page compares.

- `real` — the people whose work is in the records.
- `demo` — three generated teammates beside you, drawn from your real figures,
  for showing the page with a team. Generated data: never present it as
  anybody's real work.

## Tests: commands, regression, testRunner

### commands

The command behind each part of the regression, by a name you choose:

```json
"commands": {
  "typecheck": "npm run typecheck",
  "lint": "npm run lint",
  "build": "npm run build",
  "e2e": "npm run test:e2e",
  "smoke": "npm run test:e2e -- --grep @smoke",
  "dev": "npm run dev"
}
```

The names appear beside durations in the summary and in "failed on …". Three
names mean something to sclaude:

- `e2e` and `smoke` are browser suites: against a deployed stage they run with
  `E2E_BASE_URL` set to the deployment's address, so one command serves the
  local stage and the deployed ones.
- `dev` is not a regression part: it starts a feature's dev server, told its
  port in `PORT`. Absent, `npm run dev`.
- `e2e:server` (written `"e2e:server": "…"`) serves the built app on the
  feature's port during the local e2e, in place of the dev server, when the
  same run built it (`build` is in the `local` list). It is read from the
  feature's own copy only, since whether a build can stand in for the dev
  server is a fact about the branch's code. Absent, e2e runs against the dev
  server.

Every part runs with `SCLAUDE_DEV` set to the developer's name, so a suite that
creates test data on a shared database can mark it and clean up only its own.

### regression

Which parts each stage runs, in order:

```json
"regression": {
  "local": ["typecheck", "lint", "build", "e2e"],
  "manual": ["typecheck", "lint"],
  "preview": ["e2e"],
  "prod": ["smoke"],
  "smoke": ["smoke"]
}
```

- `local` closes step 2 and step 4 against this machine's dev server.
- `manual` is what the end of the review runs instead of `local` when nothing
  but the manuals changed since the last green local run — checks that read the
  code, without the dev server and the database. A browser test that opens the
  manuals is left out too, so a manual that builds and then fails to render
  passes: keep such a test in what the preview really runs, the smoke suite
  where `previewRegression` is `smoke`. Absent or empty, the full
  `local` list runs. The check that main still builds with a pull request
  merged into it runs `manual` too — absent, the `local` list without `e2e`
  and `smoke`.
- `preview` runs against the preview deployment before QA, `prod` against
  production after the ship; they usually hold only what a browser can see.
- `smoke` is what a deployed stage runs instead of its own list where
  `previewRegression` or `prodRegression` says `smoke`.

A stage with no list has no gate. A part named here with no command in
`commands` stops the run instead of being skipped: a suite that quietly drops a
check reports green on work it never did. A feature's branch may add parts to a
stage's list; it cannot drop one the main checkout's list has.

### testRunner

The browser suite's runner, which tells the sessions how to drive a touch swipe
in tests. Absent, `playwright`.

## Dependencies: deps

How the product's dependencies install:

```json
"deps": {
  "dir": "node_modules",
  "lockfile": "package-lock.json",
  "install": "npm install",
  "ci": "npm ci",
  "cache": ".next/dev"
}
```

- `dir` — the folder they go to. A new feature hard-links the main checkout's
  folder, so it starts in seconds.
- `lockfile` — the file that pins them. When it changed, sclaude installs.
- `install` — the command that installs in place; `ci` — the one that installs
  from scratch.
- `cache` — a folder their old versions leave behind, removed with them; `""`
  for none.

Absent, npm's values above. `dir` or `lockfile` set to `""` means sclaude
handles no dependencies.

## Hosting: deploy

How the product is put on hosting:

```json
"deploy": {
  "preview": "vercel deploy",
  "prod": "vercel deploy --prod"
}
```

- `preview` runs in the feature's tree; the last address it prints is the
  preview's.
- `prod` runs in the main checkout once it is up to date with main.

Absent, Vercel's commands where the product uses Vercel (named in the team's
`integrations`, below, or a `.vercel` link in the repository), and none
otherwise: with no preview there is no preview stage and no QA on one — the
pull request goes to the merge after the review — and with no production
deploy production is never offered, as with `ship: off`. A product built
only on this machine needs neither. A rollback of production is
known for Vercel alone.

### secrets

```json
"secrets": ".secrets/env"
```

A file of the product's own tokens, `KEY=value` lines, relative to the main
checkout. Keep it out of git. Its variables are given to the commands sclaude
runs on your hosting and databases — the preview and production deploys, the
migrations, a rollback. A session is not handed them, but until sessions run
in a sandbox it can still read the file itself, so keep production's keys out
of it where you can.

Use it when the machine's `vercel` or `supabase` is logged into another
account than the product's: `VERCEL_TOKEN` and `SUPABASE_ACCESS_TOKEN` in the
file are what those CLIs use first. Absent, the machine's own logins are used.

Sessions reach Vercel and Supabase with these keys through sclaude:
`sclaude vercel …` and `sclaude supabase …` (with `--write` for a command that
changes something). Each step may do what it needs and no more. Planning and
the pull request only read; development and review may also write. Deploys,
rollbacks and migrations stay sclaude's own; on Vercel that is every command
but the reads (`ls`, `inspect`, `env ls`, `logs` and the like), as for a
session's plain `vercel`. Supabase commands on the local stack (`db reset`,
`migration up` without `--linked`) need no key and run as they are. A step that only reads never
receives a key that can write. sclaude runs the reads it knows to be safe
itself, and gives such a step a read-only key for anything else. A refusal,
and a key with more rights than a command asked for, go to the friction log.
So does a session's plain `vercel` or `supabase` call, which still runs, under
the machine's login.

When a service has keys with different rights, name each one:

```json
"secrets": {
  "file": ".secrets/env",
  "keys": {
    "vercel":       { "service": "vercel",   "rights": "write", "var": "VERCEL_TOKEN" },
    "supabase-ro":  { "service": "supabase", "rights": "read",  "var": "SUPABASE_RO" },
    "supabase-dev": { "service": "supabase", "rights": "write", "var": "SUPABASE_DEV", "scope": "dev" },
    "supabase-prod":{ "service": "supabase", "rights": "write", "var": "SUPABASE_PROD", "scope": "prod" }
  }
}
```

- `var` is the key's variable in the file. `as` is the variable its CLI reads,
  `VERCEL_TOKEN` or `SUPABASE_ACCESS_TOKEN` when left out.
- `rights` is `read` or `write`.
- `scope` is the environment the key reaches. A key for `prod`, or for an
  environment marked `protected`, is used by sclaude's own deploys alone, never
  by a session.
- `"broker": false` turns the per-step rules off for that key: a session's
  `sclaude supabase` runs with it as asked, and its plain CLI calls are not
  logged. Deploys and migrations are still refused, and on Vercel a session
  still only reads.

Supabase can issue read-only tokens: start from "No access" and switch on what
is needed, since its "Read-only" preset includes API keys. Vercel cannot: its
tokens can be limited to a team or a project, never to reading.

#### Keys outside this machine: `via` and `vault` (a preview)

A file on this machine can be read by anything that runs as you. To keep the
keys away from your user altogether, put them in a vault or in the product's
GitHub Actions and name where:

```json
"secrets": { "vault": "<product id>", "via": "ssh sclaude-vault@host" }
"secrets": { "via": "actions" }
"secrets": { "vault": "<product id>", "via": { "default": "ssh sclaude-vault@host", "protected": "actions" } }
```

- `via` is `sudo` (a vault on this machine — Linux or macOS, never WSL),
  `ssh <user@host>` (a vault on another machine) or `actions` (the product's
  ship workflow on GitHub). As an object, `protected` names the way for
  production's operations and `default` the way for the rest.
- `vault` is the product's id in the vault (`sclaude vault add`); `actions`
  needs none.

With `via` set, nothing is exported to sclaude's commands: the preview and
production deploys, a rollback, the deployments listed for it and doctor's
check ask the vault or the workflow instead, and a session's `sclaude
vercel|supabase` sends its listed reads there. Anything else is refused and
logged in the friction log. A session's other commands get a key only where
the vault hands one over: a key the vault's policy names after the service
(`supabase`) and marks to be handed over. Migrations go through the vault's
own `db push` when they are in `supabase/migrations`; a product's own
`applyPreview`, `promote` and `schemaDump` need keys and are not run, said so
each time. A product's own `deploy.preview` and `deploy.prod` still run, but
with no key of the product's, under this machine's own login if it has one —
said each time; the vault deploys only Vercel's own way, with them unset.
`sclaude vault status` shows the vault, and `sclaude doctor` checks
it, the workflow and the logins on this machine that go past them. Without
`via`, nothing of this applies and nothing changes.

## Environments: environments, envLink, envKeys, buildCache

### environments

The product's databases, each the `.env` file that holds its settings, relative
to the repository's root (`~` allowed):

```json
"environments": {
  "localdb": {"env": ".env.localdb"},
  "dev": {"env": ".env.dev"},
  "preview": {"env": ".env.preview", "deployed": true},
  "prod": {"env": ".env.prod", "protected": true, "siteUrl": "https://example.com"}
}
```

The names are yours. Each developer's machine is asked once which environment
it works against, and remembers the answer
([Environments and databases](sclaude-guide.md#environments-and-databases)).
Credentials stay in the `.env` files, never in this one.

- `env` — the file. An entry without one is ignored.
- `protected` — real data: no feature is pointed there and no session may
  switch a tree to it. The protected one is production.
- `siteUrl` — where production answers; the production regression runs
  against it, and on Vercel sclaude asks the hosting which deployment serves
  it — the one a rollback goes back to and the one a ship is measured from. Production without one has no production regression, and a
  feature goes on to its end after the ship as with `prodRegression: none`. An environment whose `siteUrl` is not on localhost is never run
  against locally. With several protected entries, the one on `https` is
  production.
- `deployed` — one with no fixed address, such as previews, which a local dev
  server does not run against.

### envLink

The file in a tree that your code loads its settings from, and that sclaude
points at the chosen environment's `.env` file. A plain file name. Absent,
`.env.local`.

### envKeys

The names of the keys sclaude reads from the `.env` files, where yours differ:

```json
"envKeys": {
  "supabaseUrl": "NEXT_PUBLIC_SUPABASE_URL",
  "database": "POSTGRES_URL_NON_POOLING",
  "secretKey": "SUPABASE_SECRET_KEY"
}
```

- `supabaseUrl` — the Supabase project's address, by which sclaude links the
  Supabase command line to the environment's project.
- `database` — the database's address, for a production rollback and for
  signing in (`devLogin`). A rollback never prints it.
- `secretKey` — the service key `devLogin` uses.

Absent, the names above.

### buildCache

The folders in which a build keeps the settings it was made with, removed when a
tree moves to another environment so the next build does not use the old
database's settings. Absent, `[".next"]`; `[]` for none.

## Database: database

Everything about migrations; leave it out if the product has none.

```json
"database": {
  "migrations": "db/migrations",
  "schemaFile": "db/schema.sql",
  "historyTable": "schema_migrations",
  "promote": "npm run db:promote",
  "applyPreview": "npm run db:preview",
  "schemaDump": "npm run db:schema"
}
```

- `migrations` — the folder of migration files. Without it, nothing is promoted
  or reverted.
- `schemaFile` — the schema snapshot kept in the repository.
- `historyTable` — where the migration tool records what it has applied. A
  reverted migration's row is deleted from it, or the next promote refuses.
  Name it only if you know it: a guessed table that a rollback deletes from is
  worse than a row left behind.
- `promote` — applies the migrations to production after the ship. Sessions
  are never allowed to run it themselves.
- `applyPreview` — applies the branch's migrations to the preview's database
  before its regression. Without it the preview runs on the schema it has.
- `schemaDump` — writes the schema file again after a rollback.

### database.local

Gives every feature on the local environment a Supabase stack of its own in
Docker, removed with the feature:

```json
"local": {
  "environment": "localdb",
  "exclude": ["studio", "imgproxy"],
  "setup": "npm run seed",
  "env": {
    "NEXT_PUBLIC_SUPABASE_URL": "API_URL",
    "DATABASE_URL": "DB_URL"
  }
}
```

- `environment` — the name, in `environments`, of the local one. Without it
  features share the local database.
- `exclude` — the containers a feature does not need.
- `setup` — the command that fills a new stack. Without it the stack starts
  empty.
- `env` — each of your variables, mapped to the key of
  `supabase status -o env` that fills it in the feature's settings.
- `cli` — how the Supabase command line is run. Absent, `npx --yes supabase`.
- `copyFromMain` — `true` fills a new stack with a copy of the main local
  database's data instead of running `setup`, when that database is up.
- `teardown` — a command run before a removed feature's stack goes, with its
  settings loaded and `SCLAUDE_DB_FILLED` set to when it was filled: for what
  the database owned outside itself.
- `sweep` — a command run in the main checkout when no feature is in progress
  and no removed feature's stack is left on the machine, for five minutes at
  most: for what the local databases left outside themselves that a teardown
  could not tell was its own. Its last line is shown; a sweep with nothing to
  say prints nothing, and nothing is shown.

`sclaude dev --rebuild-db` resets a feature's stack and fills it the same way
again.

## Signing in: devLogin

Opens a feature's browser signed in, with one click, from the list at
`localhost:3000`, the bot's Mini App and `/sdemo`'s links:

```json
"devLogin": {"path": "/auth/confirm"}
```

`path` is the product's route for email sign-in links, the one that takes
`token_hash`, `type` and `next` and verifies them. Without it there is no
one-click sign-in. Who you are signed in as is each developer's own and never
committed: the first line of `~/.claude/sclaude/dev-login`, else your git
`user.email`. Never on a protected environment.

## The board: board

The repository's GitHub project board:

```json
"board": {
  "columns": {"backlog": "Backlog", "progress": "In progress", "qa": "In QA", "done": "Done"},
  "dates": {"start": "Start date", "end": "Target date"},
  "issue": {"label": "Dev", "type": "Feature"}
}
```

- `columns` — the column a started feature leaves (`backlog`) and enters
  (`progress`), where it goes once the preview is green (`qa`) and where QA
  passes it (`done`). Names are compared ignoring case and spaces. Without
  `done`, QA is not waited for on the board. In progress and Backlog are also
  how QA hands a feature back.
- `dates` — the issue's date fields filled when the feature starts and ends.
- `issue` — the label and the type a new issue gets.

Every key is optional: a column not named is a move not made.

You rarely write it by hand. When the repository has no board with these
columns, `sclaude new` offers, once, to make one from sclaude's reference board
(`sclaude/templates/board.json`: Backlog, In progress, In QA, Done), linked to
the repository — or to add the missing columns to the board that is linked,
keeping the ones it has — and writes `columns` here; commit it. It is offered
only once the config exists, and a board the config names that is not linked
to the repository is left alone. A no is kept on
your machine (`git config sclaude.boardOffer declined`); `git config --unset
sclaude.boardOffer` has it asked again. An issue that is on no board is put on
the repository's board, in `backlog`, when its feature starts.

## Review in blocks: reviewBlocks

A pull request too big for one review is read in blocks, each a group of
behaviours with the files that carry them:

```json
"reviewBlocks": {"from": 5000, "size": 3000}
```

- `from` — the changed lines (generated files left out) past which it is cut.
  Absent, 5000.
- `size` — the lines a block holds at most; a block that grew past it by its
  next whole read is split first. Absent, 3000.

## People, records and the machine

### manuals

The pages that describe the product as a person sees it:

```json
"manuals": [{"path": "docs/manual/billing.md", "what": "plans, invoices and refunds"}]
```

Step 1 gets their table of contents before it guesses at a feature's scope;
step 3 updates them in the same pull request as the feature. Without it, there
is neither, and no `manual` short regression.

### maintainers

The git addresses of the people who keep the product's shared sclaude rules in
`.sclaude/team/`:

```json
"maintainers": ["lead@example.com"]
```

Everybody else's sessions put their rules in `.sclaude/people/<name>/`, and a
maintainer lifts a rule from there into `team/`. Absent or empty, everybody is
a maintainer, which is what a product with one developer wants.

### metrics

A git repository of the team's own where each developer's cycle records of this
product are published, one `<developer>.jsonl` per person, for the metrics
page:

```json
"metrics": "git@github.com:your-team/sclaude-metrics.git"
```

Only this product's records go there. Absent, the records stay on the
developer's machine.

### doctor

What the product asks of a developer's machine beyond what sclaude checks:

```json
"doctor": [{"what": "Stripe CLI", "check": "stripe --version", "fix": "brew install stripe/stripe-cli/stripe"}]
```

Each `check` runs in the product's root; `sclaude doctor` shows ✓ when it
succeeds, or ! with its last line and the `fix` to run. These are warnings
only.

## Beyond config.json

A few settings live elsewhere, because they are not the product's description.

**The team's rules**, `.sclaude/team/policy.json`, committed and kept by the
maintainers ([For a team](team.md)):

- `integrations` — the services the product uses, such as `["vercel",
  "supabase"]`. Each turns on sclaude's preset rules for that service and what
  sclaude does with it, such as deploying through Vercel. Absent, they are
  recognised from the repository.
- `deny` and `allow` — commands a session may not run, or may run although an
  integration's preset forbids them, each with its reason
  (`{"command": "npm run db:promote", "why": "…"}`); `steps` holds the same per
  step. sclaude's own rules cannot be lifted.

**One developer's rules**, `.sclaude/people/<name>/policy.json`, the same
shape: they add bans and permissions of their own and lift nothing the team
bans.

**Extra instructions for a step**, `.sclaude/team/prompts/<step>.md` and
`.sclaude/people/<name>/prompts/<step>.md`, appended after sclaude's own prompt
for that step.

**Your machine's settings**, in the git config of sclaude's checkout, asked by
the installer ([Installation](setup.md#installation)) and shown by
`sclaude doctor`:

| setting | values | what it decides |
|---|---|---|
| `sclaude.developer` | your name | who you are to sclaude: your branches, your rules folder, your records. Absent, the part of your git email before the `@` |
| `sclaude.update` | `auto`, `notify`, `off` | whether sclaude takes its latest version at every start, says what is new for `sclaude update`, or never looks. Unset, it asks at the next start |
| `sclaude.contribute` | `send`, `ask`, `off` | whether a fix a session made to sclaude goes out unasked, on your yes, or no session changes sclaude here at all. Unset, `ask` |
| `sclaude.leaks` | `ask`, `auto`, `off` | whether such a fix that may name your product goes out only on your send after you see the lines, or without the question (`auto`). `off` asks, as `ask` does. Unset, `ask` |

Environment variables that change one run are listed in
[Switches](sclaude-guide.md#switches).
