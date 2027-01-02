# How sclaude works, and why

The README says what sclaude does, and the guides it lists under
"Documentation" how to use it. This is the other half:
how each part works, the decisions behind it, and what went wrong before them.
It is written for whoever changes sclaude, or wants to know why it behaves the
way it does.

## The command hook

The hook guards against accidents, not against a session set on getting
round it. It reads the command line it is shown. Subshells, brace groups,
`bash -c '…'`, `eval`, a merge through `gh api` (REST or GraphQL) and a push
whose destination is a variable, a substitution or `refs/heads/main` are all
read and refused; a code review found each of them going through, and
`tests/hooks.py` now holds them. What it cannot see is a command written to
a file and run from there (`python x.py`, `bash x.sh`), or a git alias. No
hook can.

## The key broker

A product's own keys for its hosting (`secrets` in its config) reach
sclaude's deploys, migrations and rollbacks through `secrets_export`
(`core/project.sh`), each in its own subshell, and a session through
`sclaude vercel|supabase` (`core/key_broker.py`). The broker reads the
session's step from the environment sclaude started its claude with
(`SCLAUDE_STEP_KIND`, set by `claude_launch` from the step's hook arguments).
Nothing the session runs can change that environment. The step decides what
the broker does with the call:

- a read on its list runs with any key, and the session gets the output alone;
- shipping is refused, and on Vercel so is every command but a read;
- a Supabase command on the local stack runs as it is, without a key;
- anything else runs with a key handed over: a read-only one for a step that
  only reads, never a stronger one; for a step that writes, the weakest key
  that covers the call.

A sclaude session whose step cannot be read (step 1 has no step hook, or the
broker cannot find its claude) only reads.

A refusal, a key stronger than the call asked for, and a session's plain
`vercel` or `supabase` call past the broker (noted by the command hook, not
refused) go to the friction log, whose review learns from them what the list
lacks. Like the hook, the broker guards against accidents: until a sandbox
keeps the secrets file from sessions, a session set on it can read the file.

## Keys outside the developer's user (a preview)

A product whose config names `secrets.via` keeps its keys in a vault or in
its GitHub Actions ([setup](setup.md#keeping-a-products-keys-outside-your-user-a-preview)).
sclaude then asks for an operation of one table (`vault/operations.json`) by
name, through one seam, `core/secret_ops.py`, and never holds a value. Every
change on the user's side sits behind its one test, `has_via`: without `via`
the broker, `secrets_export` and doctor take the paths they always took.

**Why "check sclaude's hash, then let it read" cannot hold.** The design that
comes to mind first — compare the checkout with the repository and release
the keys on a match, or encrypt them under a key derived from the code's
hash — fails for reasons no hash fixes:

- *Who compares?* A check that runs as the developer's user is itself code
  the attacker can replace, and a key derived from the hash of public code
  can be derived by anybody.
- *What is compared is not what runs.* sclaude is bash and Python; between
  the check and the use stand `PATH`, `PYTHONPATH`, `LD_PRELOAD`, git's
  config and hooks, the shell's start-up files and `ptrace` — all the same
  user's. A verified file is not a verified process.
- *After release the value sits in a process of that user*, where every
  other process of that user can reach it.

Systems that do bind a secret to unmodified code rely on a measurer the
attacker cannot touch: the kernel checking a code signature, a TPM measuring
the boot, or plain privilege separation — the trusted code owned by root and
run as another user. With root trusted, the last is enough, so the part of
sclaude that touches values leaves the developer's user: a small program
owned by root and run as `sclaude-vault` (on this machine through `sudo`, on
a vault host through an ssh forced command), or the workflow on the
product's protected branch. Root's ownership, or the branch's protection,
keeps it unmodified; a signature that root checks at install time ties the
vault to this repository's releases (`.github/release.py` signs the archive,
`vault-admin install` verifies it and refuses an older version); a product's
workflow takes sclaude's code by a full commit sha (`SCLAUDE_REF`), every
action by its sha, and the Vercel CLI from the lockfile in
`vault/tools/vercel/` with no install script run. The rest of sclaude never
holds a value, so its integrity is no longer a condition of the keys' safety.
A local vault may still compare the checkout with `origin/main` and say what
differs — as evidence, never as the gate.

**What it guarantees.**

- *Values.* No process of the developer's user — a session, a package's
  install script, an edited sclaude — can read a key in the vault or in a
  GitHub environment.
- *Operations.* What that user can cause with the keys is a closed table:
  listed reads; writes within dev and preview; production only for what the
  protected branch holds, optionally behind a person's approval.

**What is not a boundary yet.** Which step may read and which may ship: a
session and the orchestrator are the same OS user, and the vault cannot tell
them apart. Those rights stay in the key broker, as protection against
accidents, until sessions run in a sandbox that reaches neither `sudo` nor
the ssh key. Also outside it: the product's own dev `.env.local`, a value a
provider prints back, and root.

**The two rules** both sides keep, and a review of either checks first:

- *Targets come from the trusted side* — the Vercel project and each
  environment's database come from the vault's policy or the environment's
  variables, never from a file in the tree (`.vercel/project.json` is not
  read for them).
- *A step that holds a key above its scope runs no product code.* A preview
  deploy uploads the feature's tree as data and runs none of its scripts:
  Vercel's token is per project, not per environment, so this rule is what
  keeps a preview from being a way to production.

## The project's config

**What it knows about a particular project lives in that project.** The
regression's parts and the commands behind them, the manuals' paths, the
production host, the migrations directory and how they are promoted — all of it
used to be written into the library, so the promise above was not true: a second
repository would have needed the orchestrator edited rather than a file of its
own.

It is now `.sclaude/config.json` in whichever repository sclaude is run
from, and `sclaude new` offers to write one. Most of the answers are already in
the repository — package.json's scripts, the directory layout, whatever the
project keeps about its environments — so the wizard proposes and the human
corrects, in prose rather than as JSON: what is being agreed to is "these
commands will run against production one day", and a wall of braces is not a
thing anybody reads before saying yes.

Every feature reads the main checkout's copy, key by key (`project_config`,
`project_get`), not the one its worktree's branch carries: a key set by hand
in the main checkout — `merge: auto`, committed or not — reaches each feature
at once. A worktree's copy answers only a key the main checkout has none of,
a feature adding it; the readers that take a whole section (the feature's
database, the board) take it from there too when the main checkout has none
of it (`project_config_with`). A regression stage's list is main's, with each
part the worktree's list adds to it run too, in its place there, and named
above the list when a whole stage starts (`project_regression_parts`,
`project_regression_added`): a branch that added a check otherwise went
through its own regression without it. A part the branch drops still runs
until the merge. A command, or the local database's tool (`database.local.cli`),
that the branch itself changed is the worktree's (`project_tree_first`): its
code depends on it, and main's made the branch's session redo by hand what
sclaude had started; one the branch left alone stays main's. One key is
always the other way round: `commands["e2e:server"]`, how the local e2e serves the run's build, comes from
the worktree's copy alone (`regression_serve_command`), because whether a
build can stand in for the dev server depends on the branch's code. A change
to that file left uncommitted in the main tree stops production
(`prod_main_unready`) until it is what origin's main holds: the settings
production goes out with are the ones everybody has. The stop lists the keys
where the two copies differ (`config_diff.py`); the person commits and pushes
the edit, or takes origin's copy.

Every section is optional and **nothing is defaulted**. A repository with no
config still gets the cycle — seven steps, a worktree, an issue, a pull request —
and loses only what the config would have described: there is no regression to
gate on, no manuals in front of step 1, no production to ship to, and each of
those says so where it would have acted. A default would be one product's answer
applied silently to another's repository, which is the failure this removes
rather than a convenience it gives up. `sclaude/config.example.json` is the
shape, with every key explained.

That includes the team's GitHub board: which column a started feature moves to,
which one means ready for QA and which one QA ends in, the date fields the Gantt
chart reads, the label and type of a new issue. They were one team's names
written into the library; now they are `board` in `.sclaude/config.json`, the wizard
reads them off the repository's project board and shows them for confirmation,
and a column that is not named is a move that is not made.

A repository whose linked board lacks the columns — or that has no board —
is offered one as a feature starts (`board_offer` in `board.sh`, with
`sclaude/lib/github/board_setup.py`): a board made from
`sclaude/templates/board.json`, the reference one, and linked to the
repository; the missing columns added to the linked board, every option there
kept by its id; or only the `board` section written for columns already
there. Only in a repository whose config is there and reads, checked
before anything is made on GitHub; a board the config names that is not
linked to the repository is left alone. Once a repository: a no is
`sclaude.boardOffer declined` in its git config, and no answer at all is
asked again next time. An issue on no board is put on the linked board with the backlog
column as its feature starts (`board_setup.py adopt`), since sclaude never
added issues to a board and a new board's auto-add workflow is off until
switched on by hand.

The script itself holds the environment and `main`'s dispatch; the body — the
commands included — is spread across `sclaude/lib/<folder>/*.sh` and pulled in
with `source`. That
is not only about readability: the friction review session edits `bin/sclaude`
while it is executing, and bash reads a script lazily, by offset — an edit in
place shifts everything the process has not read yet. A module pulled in with
`source` is read whole at that moment, and editing it is no longer dangerous to a
running process.

## Staying current, and the code's layout

**Keeping the orchestrator current, and whose branch it is on.** Every command
that is about to act (everything but `status`, `dev`, `news` and help) first
asks the machine's `sclaude.update` (`update_mode` in `developer.sh`, a git
config key of the checkout that `install.sh` asks): `off` fetches nothing;
`notify` fetches and lists what `main` has (`instruments_notify`, the commits
in full once per new head of main, a line after that), and `sclaude update`
(`cmd_update`) takes it; `auto` fetches `main` and brings it in
(`instruments_take`): a fast-forward on `main`, a merge on a
developer's branch. Unset, or set to an unknown word, the start asks the
install question once at the terminal and saves the answer; with no terminal
it acts as `notify` and asks again next time. A dirty tree or a conflict leaves the code as it was and
says so, with the command that takes the update (`instruments_offer`, a note
the run goes past); commits main already has under other names — a pull
request squashed in — are dropped by moving to `origin/main` (`git reset
--keep`, or switching a branch that is not sclaude's back to `main`) when
merging the two gives main's own tree and the checkout has commits of its
own (`instruments_taken_in`; a branch only behind is left alone), and only
where the branch follows origin and origin is not a fork
(`instruments_follows_upstream`, asked of `gh`; not known is no); no network is silent; afterwards the process re-executes itself so it
does not run old code over new files. `SCLAUDE_NO_SYNC=1` turns it off.
The same holds at the end of a step's session, which may have run for hours:
if `bin/sclaude` or a module changed on disk meanwhile, the process hands what
follows claude's exit to the current sclaude (`code_reload`), so an `/exit`
is handled by the new code. The regression gate asks the same before every
run of the local or preview stage (`regression_reload`): a fixing session's
friction review may publish a fix to sclaude, and the gate then restarts
sclaude (`_gate-reload`), which resumes the feature — in auto mode, the queue
— and comes back to the same gate, instead of running the stage again on the
old code. What the gate held between runs goes along in the environment
(`regression_restart`, `regression_carried`): its one-time reruns, whether a
fixing session made the fix, the attempt counts step 4's entry would clear,
and step 4's fix stays unpushed until the gate is green, with the review's
closing check, which passed before the gate began, not asked again. All of
it holds only for this feature and stage at the HEAD it was carried from
(`regression_carry_for`): a gate that finds the HEAD moved takes none of it,
and step 4's way back then pushes and checks as usual. While its carry waits,
step 2's gate does not move an unpushed branch onto main at its entry, which
would change the HEAD. `SCLAUDE_NO_RELOAD=1` turns both off.
After the update the start says, in a line it goes past, when a branch of the
checkout holds work found nowhere else (`instruments_local_note`,
`local_branches.py`): not on any remote, not checked out in a worktree, and
with few of the lines it adds among those `origin/main` added to the same files
since the two parted — a squash leaves none of a branch's commits on main, so
the lines, not the commits, tell a squashed branch from a lost one; a branch
with no line to judge by (only deletions, binary files or short lines) counts
as lost; one whose tree is its base's cannot be judged by lines (main taken in
after its squash, or work reverted) and is named at the start too, while
doctor asks to read it rather than offering to delete it. `sclaude doctor` lists every
such branch, a squashed one with the command that deletes it. The same line
names a worktree of the checkout left behind (`local_branches.py trees`): its
branch's work on main, nothing changed or new in it, no `.sclaude/local` and
no process working there — a tree a session opened by hand for a change and
never removed; sclaude's own workshops are not judged. Doctor gives the
command that removes it and its local branch; a copy on origin stays.
`MAINTAINERS` names who may commit the orchestrator straight to `main`. The
update leaves everybody on `main`; a branch of one's own, `dev/<name>` (the
name comes from `developer.sh`), is for proposing a change to sclaude, and a
non-maintainer's commits there go out as a pull request (see "Who changes the
orchestrator"). No session sclaude runs changes the live checkout: what a
session changes in sclaude it makes in its tree's workshop, and sclaude
publishes it (see "The workshop" below) — save the workshop the person opens
by hand (`sclaude workshop`), whose session publishes from a worktree of its
own on their word.

`sclaude/lib` keeps its modules, shell and Python side by side, in folders by
what they do:

| Folder | What lives there |
| --- | --- |
| `core/` | what everything else stands on: the question channel, the terminal, state, steps, the project's config, the environments, who is running it |
| `cycle/` | launching a step and its session: the prompt, the watcher, the session's end, the plan, the acceptance criteria |
| `commands/` | the `sclaude` commands: new, resume, the menu, status, the moves between steps, done, the action list, doctor |
| `review/` | step 4: the rounds, the closing gate, the local review, the pull request's context, the reports |
| `github/` | issues and pull requests: the issue's sync, the board, the outcome, the issue's context and blockers |
| `ship/` | after step 4: the epilogue, deploys, QA, the merge, the regression and its gate, rollback, the demo's refresh |
| `tree/` | a feature's tree: the worktree, its branch, its database, its dev server's sign-in, the sync with main |
| `improve/` | sclaude improving itself: the friction review, deferred friction, the retrospective, the workshop, policy |
| `metrics/` | the DORA page and the cycle's metrics |
| `flow/` | the process map |

Modules import one another by bare name: `sclaude/lib/_path.py`, imported by
every entry point, puts every folder on `sys.path`. A name is one module's
alone, and none takes a standard module's name; `tests/paths.py` checks both.

| File | What is in it |
| --- | --- |
| `bin/sclaude` | the environment, the modules it sources, `main` and its dispatch |
| `sclaude/lib/commands/start.sh` | `sclaude new` and its options, `sclaude <feature>`, `sclaude issue` |
| `sclaude/lib/commands/menu.sh` | `sclaude status` and the menu `sclaude` opens with no arguments |
| `sclaude/lib/commands/step_commands.sh` | moving a feature between steps by hand: replan, return, reset, the friction review, the regression, the epilogue |
| `sclaude/lib/commands/done.sh` | `sclaude done`: closing a merged feature |
| `sclaude/lib/commands/feature_commands.sh` | `sync`, `news`, `preview`, `rollback`, `dev` on a feature in work |
| `sclaude/lib/core/ui.sh` | questions to the human, answers, colours |
| `sclaude/lib/core/io.sh` | the question-answer channel: the same question in the terminal and in Telegram |
| `sclaude/lib/core/steps.sh` | the table of steps and each one's permissions |
| `sclaude/lib/core/project.sh` | what the project says about itself, and the wizard that writes it |
| `sclaude/lib/core/environment.sh` | which database this machine's features work against |
| `sclaude/lib/core/developer.sh` | who is running it, and whether they maintain the orchestrator (`MAINTAINERS`) |
| `sclaude/lib/core/procinfo.sh`, `procinfo.py` | what sclaude and keepawake's scripts ask about other processes, the ports they hold and the machine — a process's directory, name, parent, command line, environment, the bytes it put out (Linux only), which ports listen and by whom, the load, the keyboard's idle time — from `/proc` and `ss` on Linux, from `ps`, `lsof` and the HID system on macOS; every caller asks here rather than reading `/proc` itself |
| `sclaude/lib/core/macos.sh` | what each bash entry point does first on macOS: Homebrew's bash 5 in place of the system's 3.2, and the GNU tools ahead of BSD's on `PATH`, for sclaude and everything it starts |
| `sclaude/lib/core/launchd.sh` | sclaude's launchd agents on macOS (`launchd/*.plist`), which take the systemd units' place: `sclaude.*` on every Mac (the watcher, the proxy, and the phone's gate, which launchd starts on a connection to `127.0.0.1:3001` and hands its socket to by `launch_activate_socket`), `keepawake*` with the extras (the count, the hold, the bot, code-server); written and loaded by `install.sh`, brought up to date by `units_refresh` |
| `sclaude/lib/commands/doctor.sh` | `sclaude doctor`: what this machine lacks, with the fix for each gap |
| `sclaude/lib/core/page_asset.py` | reads a page's script or style kept as a file beside the module that draws it (`process_*.js`, `dora_*.css`…) |
| `sclaude/lib/core/cycle_steps.py` | the cycle's steps once: their order, each one's launch (model, effort, mode, title), the icons the lines open with, the sessions numbered after them; `cycle_steps.sh` is written from it for the shell (`python3 cycle_steps.py sh > cycle_steps.sh`), and the bot and the process map read it directly |
| `sclaude/lib/core/state.sh` | the repository, `.sclaude/local/feature/state.json` and the cycle's record |
| `sclaude/lib/core/feature_files.py` | every file kept beside a feature's state in `.sclaude/local/feature/`, with what it is for; `python3 feature_files.py [name]` lists them or explains one. `tests/feature-files.py` fails on a name the code writes out in full that is not listed, and on a listed one nothing names |
| `sclaude/lib/core/state_schema.py` | every field of the feature's state, the epilogue's record and the QA watch, with what it means; `python3 state_schema.py` lists them, `python3 state_schema.py <path>` explains one. `tests/state-file.py` fails on a path the shell reads or writes that is not listed, and on a listed one nothing names |
| `sclaude/lib/core/state_file.py` | how every writer changes `state.json`: under a lock (`state.json.lock`), written whole through a rename, so two writers never lose each other's change and a reader never finds it half written; `write` is also how the workshop's record, the review blocks' cut and the DORA page's cache are written |
| `sclaude/lib/tree/branches.sh` | sorting out branches with nothing left to hold; the feature's branch put on main's tip after its merge and epilogue (`branch_align_merged`, `aligned` in the state, which `retro_changed_code` counts from, and `aligned_off`, the merged head it was moved off, which `done` deletes a split feature's parts' branches against) |
| `sclaude/lib/tree/worktree.sh` | preparing a feature's tree and the dev server |
| `sclaude/lib/tree/dev_loopback.cjs` | loaded into a feature's server: a listen on every interface goes to 127.0.0.1 |
| `sclaude/lib/cycle/run.sh` | launching a step and the transitions: the session, its end, the checks before the feature goes on |
| `sclaude/lib/cycle/prompt.sh` | a step's prompt with its gathered blocks, and what the product and the person add to it |
| `sclaude/lib/cycle/session_watch.sh` | the markers a session writes when it is done, and the watcher that closes claude on them |
| `sclaude/lib/cycle/acceptance.sh` | the issue's acceptance criteria as a step leaves them |
| `sclaude/lib/review/review_round.sh` | step 4's rounds: news since the session looked, the same conversation or a fresh one |
| `sclaude/lib/review/review_gate.sh` | closing step 4: the gate on the pull request, the threads the person kept, the reports |
| `sclaude/lib/improve/friction.sh` | the friction review between steps |
| `sclaude/lib/improve/instruments.sh` | sclaude's own checkout: taking main, proposing a change, refreshing the units |
| `sclaude/lib/github/github.sh` | issues and pull requests through `gh`: the pull request, the issue's link, close and blockers |
| `sclaude/lib/github/issue_sync.sh` | the issue's summary, kept in step with the feature |
| `sclaude/lib/github/board.sh` | an issue's place on the project board, its dates, the handoff to QA |
| `sclaude/lib/github/board_setup.py` | the board checked against the reference one, made or completed, an issue put on it |
| `sclaude/lib/github/outcome.sh` | a feature's outcome: its labels, its line in `sclaude status`, the epilogues offered |
| `sclaude/lib/cycle/plan.sh` | step 1's plan from its session's transcript |
| `sclaude/lib/ship/deploy.sh` | the cycle's epilogue, step by step, and what is said when shipping failed |
| `sclaude/lib/ship/after_deploy.py` | the plan's `## After the deploy` section, which `remind_prod` says as its pass ends — after production went live, or for a ship made by hand |
| `sclaude/lib/ship/shipped.sh` | what has already been shipped: deploys per head, production's marks, what rides along |
| `sclaude/lib/ship/vercel.sh` | running a deploy: vercel or the project's command, a preview with its migrations |
| `sclaude/lib/ship/turns.sh` | one release to production at a time, and the preview database to one feature while it applies migrations |
| `sclaude/lib/ship/turn_ref.py` | the line both wait in, a git ref in the product's repository, and the process that keeps a feature's place in it |
| `sclaude/lib/ship/qa.sh` | QA on the preview: accepted, missed, a retest, the wait for its verdict |
| `sclaude/lib/ship/merge.sh` | the merge: what stands in its way, how it is made, the offer and the wait |
| `sclaude/lib/ship/demo.sh` | the demo recorded again once the preview is green, and a part's demo between two parts |
| `sclaude/lib/ship/demo_progress.py` | what that refresh is doing, said as it goes: a bold line per change and a status line, from the session's events and the recording's `demo_progress` |
| `sclaude/lib/ship/regression.sh` | the regression run: the suite's parts, the run, its timings and its line |
| `sclaude/lib/ship/regression_gate.sh` | the gate that closes a step only on a green run |
| `sclaude/lib/ship/regression_fix.sh` | the session that fixes a red regression |
| `sclaude/lib/ship/rollback.sh` | putting production back: the deployment, the down blocks, the incident |
| `sclaude/lib/core/picker.sh` | choosing with arrow keys: issues, menus, actions |
| `sclaude/lib/commands/abandon.sh` | abandoning a feature: the traces here and on GitHub |
| `sclaude/lib/commands/actions.sh` | the list of actions on a single feature |
| `sclaude/lib/core/terminal.sh` | recording sclaude's terminal — what it printed, what the person typed — for reading back |
| `sclaude/lib/improve/retro.sh` | the retrospective over a merged feature, right before `sclaude done` removes it |
| `sclaude/lib/improve/workshop.sh`, `workshop.py` | the tree's workshop, where a session changes sclaude, and the publishing of what it made there |
| `sclaude/lib/improve/workbench.sh` | `sclaude workshop`: sclaude's workshop opened by hand, a worktree and a session that does the rest |
| `sclaude/lib/*/*.py` | gathering an issue's context, chain and acceptance criteria, reading migrations' `-- down:` blocks, the cycle's record, and assembling prompts |
| `sclaude/lib/core/audit.py` | a feature's audit trail, beside its history: one hash-chained line per history row (`history_add`, `session_runs`), hook refusal (`_friction.note`) and working session launched and ended (`audit_session` in `pane.sh`, with the launch's sha256 and the transcript's sha256 and size: every session `claude_launch` starts in the tree (the steps', the fixes', the retrospective, the friction reviews, the sync, the outcome), the local review's passes and the demo's session around their own `claude -p`; the blocks' cut, auto mode's ordering, the deferred review and the workshop, which run elsewhere or decide no code, are left out); the issue's summary publishes the head (`summary`), and keeps the last good one, saying the trail is broken, once it is no longer a line of the trail or the chain breaks, and a broken verdict with no head to keep stays broken (`BROKEN`); `sclaude audit` checks the chain and looks for the head the summary published (`issue_audit_head` in `issue_sync.sh`, parsed by `audit.py head`) in it; `write-guard.py` and `forbidden-commands.py` refuse a session's write |
| `sclaude/hooks/*.py` | the steps' bans and the friction log; `prompt-secrets.py` stops a message to any session sclaude opens (`with_key_stop` in `claude_launch`) that holds a key |
| `sclaude/prompts/*.md` | the steps' prompts and the shared includes (`_*.md`) |
| `tests/*.py` | benches for the hooks, the prompts, the project's config, the acceptance criteria, the down blocks, the cycle's record, QA's hand-back, the choice of database, the functions whose failures are silent, choosing with arrow keys and the question channel |
| `tests/lib/` | what the benches share: `benchlib.py` (shell functions found by name, a terminal to run them under) and `tally.py` (each check counted as it runs, the failed ones printed at the end, the exit code) |
| `tests/run` | runs the benches side by side, longest first, each with a TMPDIR of its own; `--changed` for the ones a change touches |

## The menu and the action list

**The menu is driven with arrow keys, and a checkbox stands below the feature
list.** Cleared, Enter on a feature continues its current step, as it always
did. Set (with the space bar), Enter opens the list of everything that can be
done with that feature: the same commands as above, but without having to
remember their names.

That is how "drop the feature" left the top list. An action among features was
doubly out of place: first, it is not a feature; second, every subsequent action
would have to be added there too, and the menu would drown. The top list is now
features only, and everything else lives behind the checkbox.

The action list shows only what applies: "what is new in the PR" does not appear
while there is no PR, nor does "clean up after the merge" until the review has
been through. The hints next to the items carry gathered facts — how far the
branch has fallen behind `main`, how many entries are in the friction log, which
tree the dev server was started from — so the list answers questions rather than
asking them.

With no terminal there are no arrow keys either: from a phone the same list
arrives as buttons, one per item. The items' labels go into the question's
channel along with the form, and the bot draws them labelled rather than as the
digits "1 2 3": among the items there is sometimes "drop the feature", and there
is nothing to press blindly there. The numbered list above labelled buttons is
removed in doing so — it would repeat them — while the lines that explain the
question stay.

Started by a press on the phone, `sclaude` runs in a tab on the laptop (the
bot's `start_sclaude`) with `SCLAUDE_FROM_PHONE=1`: the tab is a terminal, but
the person is on the phone, so the lists and the branch name's edited line give
way to the numbered `ask` as they do with no terminal (`person_at_terminal`); a
question meant for the terminal alone (`ask` with no channel: a workshop list
too long for the phone) is unanswered there, as with no terminal, and the
machine's update question waits for a start typed at one. The tab does not
make the person present to the bot: a question from it always rings
(`from_phone` in keepawake/asks.py reads `SCLAUDE_FROM_PHONE` in the asker's
environment — a new tab's `atime` would read as typing), and `sclaude new`'s
questions go to the feature's new topic as from no terminal.

A question answered in words — "What is not working?" — waits on the channel
and the terminal at once, by turns of `ASK_POLL`, and a read with a time limit
has no line editing: readline drops what was typed when its time runs out.
So the wait takes only the first key, and the line is then read with readline,
that key already in it and no limit: the arrows move the cursor, and the
answer from the phone is no longer taken once somebody has begun to type at
the laptop. An arrow pressed before any text is dropped whole. The feature's
end is still watched while the line is typed, by a subshell beside readline:
a key pressed by someone who then left does not hold the process once the
feature is ended from the bot.

**The checkbox does not carry over into the chat: an inline keyboard has neither
a space bar nor a state that would survive a press.** What it does have is the
row's width, and the two purposes lay themselves out along it side by side with
no mode at all: in the feature list a feature's row is two buttons — the wide one
drives the step, the narrow one (⚙️) opens the list of actions on the same
feature.

```
┌───────────────────────┬───────────────────┐
│ 12-sample-one-and-…   │        ⚙️         │
└───────────────────────┴───────────────────┘
   └─ drives the step        └─ the action list
```

Buttons in a row always share its width evenly: the Bot API has no notion of a
button's width at all, and there is no making the cog narrow. Three cells instead
of two would give 2/3 and 1/3, but the feature's name would have to be cut in
half between two identical buttons — which would read as two different ones
leading to the same place. So it is split in half, and the name is trimmed to
forty characters so that half a row holds it.

Above the buttons is one line: the repository's name and the number of features.
There is deliberately no `sclaude status` table below it: a feature's name and
step stand on the buttons themselves, there is nothing on a phone to open a
worktree path with, and the branch breakdown is about branches without features,
that is about exactly what is not in this list.

The feature's card stopped being a stop along the way after that — but it has not
gone anywhere: both handlers end with it, showing the outcome, and it also stands
above the action list when that is opened with the cog. A link to the issue and
the PR, the step, the worktree, the session's state — all of it is needed exactly
where one chooses what to do with the feature.

The orchestrator cannot assemble the card: half of it — whether the step's
session is alive — is known to the bot rather than to it. So it does not assemble
but names: a `feature` field with the feature's name is put into the question,
and the bot builds the card from it. The mark lives until the next question and
is cleared with it — the following questions ("remove the worktree?", "merge main
in?") are not about the feature as a whole but about what the human is confirming
right now, and a card above them would be out of place.

In the terminal a line with the issue's and the PR's numbers is printed above the
same list: there is no card there, and half the list's items are about precisely
those.

## The process map

**One model of the cycle draws every picture of it.** `sclaude/lib/flow/process.py`
and its parts — `process_model.py` (the maps), `process_config.py` (what a
project's config draws), `process_position.py` (where a feature stands),
`process_history.py` and `process_costs.py` (how it went, what it took),
`process_diagram.py`, `process_doc.py` and `process_page.py` (the drawing and
the pages); `process.X` reads any of them — hold the lanes, the nodes, the edges forward and back, and the commands with
the node each leads to. From it come the printed map,
`docs/presentations/bpmn_diagrams.html` (rebuilt by
`docs/presentations/build.py`), and a feature's own map on the proxy,
`/__sclaude/flow?f=<label>`, and the maps of the site's config emulator,
`docs/presentations/process_configs.json` (built with the printed map by
`process_configs.py`, one map per choice of settings); the proxy also serves the printed page itself,
drawn from the model on each request, at `/__sclaude/bpmn` — main's line in
its list of features. The proxy runs for days while sclaude's update pulls
new code under it, so it reads the model again whenever one of its files changed
(`process_map`): the map it serves is the checkout's, with no restart. A drawing kept by hand beside the code would go
stale the first time a step moved; `tests/process.py` instead fails when the
model and the code part: a command dispatched in `bin/sclaude` and missing
from `COMMANDS` or the other way round, an action verb in `actions.sh` with no
command, a step number that is not `cycle_number`'s, a place `position` can
answer that the page cannot light, a built page that is not what the model
draws now.

**A feature's way through it is kept and played back.** Every thing that
begins or ends — a session's sitting (`session_runs`), a regression, a fix, a
deploy, QA's verdict, the hand-off, the merge, a rollback, a friction review
and how a workshop change was published (`history_add`) — is a line of JSON
in `.sclaude/local/feature/history.jsonl`, in the tree and out of git, gone
with the tree at the clean-up. state.json keeps where each stands now and a
conversation's first start and last end; the history keeps every time a
place was entered. `history` in `process_history.py` turns it into the places in
order: the ones named, those between filled in along the map's shortest way
when it is short (a long way round would be a guess; none between a plan's
or a pr's session and the next of its own, which took up one broken off),
the time between two places given to the first check or person on that way
(what it waited on), a conversation resumed with nothing between counted as
one stay of several sittings, and the friction reviews and workshop passes as
ways of their own — each friction review a pass of its own, labelled with its own verdict,
also when several follow one step session resumed round after round and so
share its key. A status session says in its row what it is about
(`about`, set by `run_status`): before the merge it is the preview's, red or
written again green, and plays on the epilogue's copy beside the preview: a
step aside from wherever the run or the menu wrote it, never a deviation,
the way on going from the place before it; the player reads the mark rather
than guessing it from the places around. Where the feature left the map — a jump the map has no way
for, a map of its own reached from no block carrying its letter
(`deviations`) — the place is marked: the History tab counts them, and the
play stops there, rings the places, draws the way it took as a ghost and
says what happened, since there the map or the code is wrong. The
retrospective is given the same places as lines (`process.py off`, one per
cause with the passes' times, `run_retro` in `retro.sh`), to find which side is
wrong and propose the fix. `sclaude _flow` sends it with the position, and the page
plays it.

**The ways taken are written too, where the code takes them.** A row
`{"what": "edge", "op": "<from> <to>"}` (`history_edge` in `state.sh`) is one
arrow of a map, with who took it — `by`: the person, a setting (a machine's
or a project's), sclaude's own check, the session's report, QA, GitHub, or
nobody (no answer) — how (`how`: the terminal or the phone, as `ask` leaves
it in `ASKED_HOW`; the setting and its value; what was checked) and what was
known then (`note`: the lines found, the tests that were red…). Where they
are, the played way follows them and fills in along the map only where two
do not meet; the History says by each place who took the way into it. A
feature older than them plays as before. Every map is written whole
(`RECORDED` in `process_history.py`); a gate a later pass only passes again on
paper (the merge before the ship question, QA's yes and the hand-off while
the merge waits, the way into `sclaude done`) is written once per pass
(`once_edge`): again only after an edge back into `review`, `pr` or
`preview` (a hand-back, a rollback, the retrospective's code, main moving
under QA or the merge wait) — a way back to another place goes into its
pattern in `state.sh`: `tests/process.py` fails on a pair
the code writes that no map draws, and on an arrow of such a map that no code
writes and `UNWRITTEN` does not explain. `process.py history` and the
feature's page take the history from one function, `played`, on the map the
project draws.

What each place took goes with it (`metrics`), shown inside the blocks, in
their corners, by checkboxes, and never in the History; each map's heading
says its own whole of the checked ones, zeros included. The person's input — the times they
stepped in during a conversation (claude_usage's `human`: a message after
Claude's turn, an answer to its question), answers to sclaude's questions
(`ask_log` writes `ask answered`) and commands run on the feature at a
terminal (`history_command`, once per process) — counted on the place the
feature stood on then; and each conversation's cost from Claude Code's own
account, followed into the conversations it was carried on in, on the place
it ran; the time each stay took (`s`), on its own map — a detailed stay gives up the
minutes a regression, a sync or a friction review ran inside it, which count
on theirs — with how many stays the place had beside it. A workshop's work happens in the conversation that opened it and
counts there. Each stay carries its own share too (`m`): a moment goes to the
stay it falls in, else the last one at that place begun before it, and a
conversation's cost to the stays of its launches by each one's share where
sclaude recorded them (`costs` and `cost_at` beside a run, `run_cost` in
`steps.sh`; Claude Code keeps one running total for a resumed conversation),
else to the stay it was last opened in; a sync's counts on the
glance under the block its pass began ahead of. The player adds the shares
up as it goes, so a map playing shows what was played so far, the place
playing now as "before+its own" (its time on the player's clock, after what
the stays before took); the maps outside the play, and every map once it has
played, keep the totals, the stay going on said the same way after the
stays before it on its own map (not on the glance, whose one stay
may be several here); ×k, the times a place was entered, is not shown on the
glance either. A detailed stay's time is its sittings', less what a pass's
map timed in them (`_spans`, kept on the stays while they are counted). A
stay left with no end row counts up to now only when sclaude's state says
it is going on: a step's conversation while that step is the state's step
and its run is open however long ago it began (`_open`, as the position
takes it), the retrospective's and the epilogue's the same, a friction
review's while its run is open, a sync while it is going (`_going`, as its
badge takes it), a regression while it is running (`_running`), and a wait
with no conversation the feature stands in — the merge's, QA's look
(`WAITS_HERE`): its position, with nothing after it. A deploy or a local pass
the position names is the next thing to do, not one going on. A stay going on
is `live`, has no end yet, and it — not the "here" mark, which after a pass
stands on a stay of its own — is the one said as "before+its own". The
merge's wait or QA's look the next place began after ended there. Anything
else ended unseen (a Ctrl-C, a terminal that died): at the earliest of the
next place begun after it — a pass run inside a stay (a friction review, a
workshop) is not the feature leaving it — and the last line its run wrote
(any line, when its rows name no run; a pass whose rows name none took no
time; a `command` row is another process's and never counts) —
`_unseen_end` — and its time is a guess:
`unsure`, ⚠ beside the block's time, the map's and the feature's, and on the
player's clock. The history alone cannot tell a sitting going on from one
that died, which is why the state decides. The page lays the numbers out inside the block:
input and wait at the bottom left, cost at the bottom right, time at the top
left up to the badges; a block whose own words fill four lines hides its last
line of description while it carries them. The transcripts are read through a cache beside
the history (`transcripts.json`), so a poll reads only what grew, and a
conversation still going at most once a minute.

**The review's map** (`sclaude/lib/review/review_map.py`, drawn by
`process_review.js` under a review step, served at `/__sclaude/flow/review`)
logs nothing of its own: the rounds are the review report's rows
(`journal_runs`, the one grouping of the journal's passes on the pull
request, in order of time; a round on a head the tree no longer has is not
drawn and keeps its number),
the fixes the hunks of `git diff` from one round's head to the next one's
(the last to the tree's HEAD) in the files the branch's own commits changed
— a merge of main between rounds is no fix —, placed by their line in the
newer version; a fix takes the outcome of the nearest thread of its round on
its file, within 15 lines of the fix's line in the round's head (where the
thread was posted; one posted on a commit between round heads is carried to
the head first), and failing that
the thread a subagent of the fixing session was given, when it edited the
fix's file: the subagent's transcript beside the session's names the files
it edited, and its brief the finding's file and line (`path:12`, `line 12`;
a file named without a line is not a finding), matched to the nearest
thread of its round within ten lines. A fix the session made itself, with no
thread near, is "no thread". Every file gets a projected axis (`project`): every line that was ever in
it keeps a place — a deleted line keeps its slot, the lines a fix wrote are
put right after the ones it replaced — so a fix's place (`p0`/`p1`, the
lines it removed and wrote) and a thread's (`p`) are the same place in every
round, and an icicle grows from the lines it changed. A file whose fixes do
not add up to its next version (a rename) is placed by line numbers instead.
The panel draws by fix (files joined by thread or subagent), by file (one
icicle a file, never joined) or by thread, a choice kept in the browser. In
the two icicle views a file's column is as wide as the root of the lines in
it, never under a minimum: a column held at the minimum leaves the sharing
and the rest divide what is left, so the map scrolls sideways only when
every column is at it. The
title's summary opens with the pull request against main now (`total`, from
the fork point with main today) and the development's share of it. By
thread (`drawTree` in process_review.js) draws the same JSON as descent: a
node a thread, or a round's changes in one file that no thread asked for;
a thread's parent is the owner of the fix its `of` names, such a change's
the owners of its `from`, the one it rewrote most first. A fix is a pie at
the head of its round's column, a thread the line from its parent's pie (or
the PR's) to its own, the pies lying over it as knots — a tick on it only
where a check missed. The person's asks no earlier fix explains grow not
from the PR but from a ✋ of their round (`treeHandRoots`), at the left of
that round's column, their trees below the review's under a dashed rule;
the round header's ✋ moves there. Each branch takes a band of rows, the node in
the middle of its children, so the ribbons turn in the gap before the next
round and never cross. With chains on one row (`treeChains`, kept in the
browser) a node's trunk — its only child, or the one with the largest
`desc` — takes its row (`chain`), the others above and below, the earlier
node's farther out, so lines still never cross; `rows` holds each row's
first node, `placed` every node drawn. The row is labelled by its first
node and titled by its last thread, with ×N threads and → the last other
file the chain reached; same-row repeats and second parents arch over it. The polish round is `polish` on its round, the one
that read `polish_head` (`polish_round` in review_map.py). Folded branches are kept in the browser
per feature, each drawn as a summary pie a round. A line's thickness is the
root of all its branch changed (`tot`, Leonardo's rule), its first fifth
out of the circle it leaves cut along and darkened by its branch's findings'
`severity` (review_map.py's `severities`: a mark's kind, else important in a
round that marked any, else unmarked); the label's ✓ or ring counts its
branch's ends resolved. A finding outside the diff, which GitHub takes no
thread for, is a comment of its own in one shape (`COMMENT_FINDING` in
`pr_context.py`), and every reader of threads gets it as one, with `conv`
(`comment_findings`): open until a later comment that ends on its link begins
`Resolved automatically:` or `Left as it is`, written by the workflow or a
person who belongs to the repository, since anybody may comment on a public
pull request. The workflow reads the same (`COMMENT_FINDINGS`), so its check
stays red when a later run does not mention the finding again. Any other
comment of findings by the GitHub review (`loose`) is a row with no file. The view (`rvm`) and a note
clicked open (`rvi`) are kept in the page's address (process_url.js). A thread's `cites` — the earlier threads its replies name, by
review_report.py's `CITED` (`cites` in review_map.py) — are dotted arcs,
repeats rather than parents. Read in review blocks, the columns are grouped by block (the cut's
`blocks`, FEATURE_BLOCKS), each block's name over its files, a line between
two, and the files the cut does not name last. On the page the
development's diff up to the first round is the block on top (its height
the log of the time from the branch's first commit), a file's column as
wide as the root of what it wrote; a round's fixes close together in one
file are one place, and places in two files join when they are one fix —
the same thread, or the work of one subagent given at most two findings — the files ordered so that linked ones sit side by side; a place hangs from the places of the fixes it grows from
(several: a merge), wherever above — `lineage`: the axis is also a blame
(`writer` in `project`), so a thread knows the fix that wrote its line
(`of`) and a fix the fixes whose lines it rewrote; a fix grows from its
thread's `of`, or with no thread from what it rewrote (`from`), until the
chain closes — a round after its last fix or thread that read it whole
(not `stopped`, not `more`, its files in `seen`), with every thread of it
settled and none of its own there; a fix of that same round landing on it
keeps it going. After that a fix there starts a new icicle; a thread on the
closed chain's own lines reopens it and, when it was a problem (fixed, open
or with the person — not declined, not a reversal), keeps `missed`, the
round that passed it, drawn purple (`rv-missed`, a ring on the dot) — only
for a chain that fixed a thread, as a closed chain of fixes answering none
is code the review wrote unasked. The person's asks write no lines of the
review's. A "Fixed in <sha>" reply counts in the thread's own file, named
or not, for the fixes that commit itself changed (deletions included). A file with no axis falls
back to the places of the nearest round above whose code overlaps; a place's bottom is shared among those hanging from it
in proportion to their widths (a split); each is a trapezoid, its bottom as
wide as the lines the round changed there on one scale for the map (the one
at which four places in five fit their columns, the rest held to theirs),
its top the slices of the places above (a parent always shares a file with
it), its own width under the development's code in the first round, or
its own width, flat, where nothing is above it (a close is never wider than
what it closes: the place's bottom, or the stem); a place no later round came back to
is cut flat, and closes to a point mid-way down the next row only once its
chain is done — every thread of it and of the places it grew from fixed,
declined or declined as undoing a fix, the first round after its fix that
opened its files read all of it (its last pass not stopped at the cap, the
journal's `more`) and posted no thread there, and the round after that one
has begun, so that round's fixes are all in. What a round opened (`seen`,
`seen_files`) is read from its passes' transcripts — a file read, named in a
command, or shown as a diff header in a command's output; a round that never
opened a place's files is drawn, until one does, as a dashed outline of
its width faintly filled, and once a later round read it as a thin stem
(`STEM`, reached through a short `neck`) — as are the rows a place bridges
to the place above it, in that place's colour. A GitHub run's
conversation is read from its job's log, which sclaude keeps once the run
has answered (`review_log.py`, the journal's `log`); a run whose log
GitHub no longer gives counts as having read everything. A
file a round's head does not have is in its `absent` (`absent_files`, the
end's in `absentEnd`): a removed file's hunk keeps its path (`+++ /dev/null`
in `hunks`), a chain needs only its files still there opened to close, and
a place whose files are gone by the round after its last fix ends in its
row with a ✕ (`rv-gone`), over (`gone` in `why`) once its threads settled. Code
moved between files is found by content (`moves`): a hunk whose telling
lines (`MOVE_LINE` characters or more) are mostly, and at least `MOVE_MIN`
of them, lines another file's hunk of the same round removed — a removed
line standing for as many added copies as it was removed, and only the
branch's own files, not a merge's — keeps `movedFrom`, a removal half of
whose lines went on so `movedTo`; with no reply or brief tying them to a
thread (a nearness tie gives way only to a hunk `MOVE_ALL` moved) their
outcome is `moved`, the target's `_blame` takes the removal's, so it grows
from the fixes that wrote the code there (`moveUps` on the page, a stream
or a jump), and the header counts moved lines apart. A place tied to its
thread only by nearness (`via: near` on all its threaded hunks) is drawn
`rv-guess`; a place's tone is its hunks' depth weighted by their `own`
lines. What is left of the development (`alive`) is a blame of every
block's file at the end (every file of the pull request where it is not
read in blocks): each line the development's (a commit before the
first round), the review's time (a branch commit after it, fixes and asks
alike: the branch's first parents, so not one of main's a sync merged in)
or main's; blame runs from the
merge-base only, follows a block file the review renamed, keeps re-indented
code's writer (`-w`) and, in a file the map found code moved into, code
moved from another file (`-C`, there alone for its cost) — the title's
table (opened by hover, tap or focus) and each block's hover read it. A
block file removed without a rename leaves its development's lines gone. The
places are drawn in three layers — the outlines owed a reading,
the bodies widest first, then every thin line — so no fill hides a stem.
A thread whose reply names a commit of a round's range and, among
the commit's files, the one the fix landed in (by its name, a stem that is
no plain word, or a stem's first part with a digit that no other file of the
commit shares — `replied`) gives that round's unthreaded fixes in the file
to the thread and is kept as `fixedIn`: the file is put beside the thread's
in both ways of drawing, and the round's place there hangs from the
thread's place — a stream when the two columns are side by side or one
(a merge is drawn as one stream a parent), a jump further away: a mark
where it leaves and one where it lands, links to each other
(`#rvj-<n>-out`/`-in`). A file the review created that the fixes of
another file moved into for good — nothing in the first from the round the
second starts, nothing in the second before, the second in the first's
block or in none (the cut was made before the review wrote it) — goes on under the
first in its column; threads a later round posted at a place where none of
its fixes landed (fixed elsewhere) stay in the place's chain, and the round after the last of them is the one
that checks it (a small point in its row, no line drawn down to it); the touched files are
ordered so that each next one shares the most rounds with the last; the
heights are scaled to fit the panel, which can also cover the whole page.
Behind the rows' names one icicle sums every file, and a folded block's
icicle sums its own (`summed`): left of a dotted axis the development's
code, right the review's own — the development's lines on top, then each
round's touched lines (a fix's larger side), left those the development
wrote or the person asked for, right those earlier rounds had already
written (a hunk's `own`, the share of its span on the axis that earlier
rounds' hunks covered; a hunk off the axis counts as the development's),
each side on a square-root scale and split by outcome outward from the
axis. A line on the same scale gives each round's added minus deleted
lines (asks left out), right grown, left shrunk, its tone by how many
threads review posted in the round, to the moment shown. A hunk whose
added lines are mostly from a commit the person asked for (`asked_lines`: a
`feat` subject or a `Requirement:` trailer, by a blame of the round's range),
or that only removes lines in a file no other commit of the range touched
(its `None` key), is `asked`, drawn as the development's — unless it is a
thread's fix for sure (`unask`: a reply's "Fixed in <sha>" whose commit
wrote its lines, or a subagent briefed on the thread editing the thread's
own file), which a Requirement: footer the person's answer put on it does
not make theirs; a place's lightness is how many
earlier rounds' other hunks overlap its own (its `depth`, 3 and more alike),
its fill split by the share of `asked` lines; solid when a line of code in
an ordinary file or a migration changed, hollow otherwise; a solid place's only pattern is
a migration's, a hollow one's each kind of file it touched instead
(`kindOf`, by path) and comments alone. A thread
left as it is gets no `fixedIn`: the commits its reply names are reasons.
A place hangs from the nearest round above that changed its code, bridged
through the rounds between; a kid in its parent's file takes the part of
the parent's bottom above its own code, so a narrow fix under a wide one
starts narrow; a place with no parent starts at its own width, a point
only in a file that did not exist yet. Each block carries `lines` and
`generated` (its files' changed lines now, as `outgrown` counts them) and
the map `blockSize` (`reviewBlocks.size`). A thread's
outcome is read from review-reversals (a reversal for good, however its
thread was resolved later — whether it was applied cannot be told; the
commits its replies name are reasons, never its fix), review-yours (the night's mark), `decline_of` and
GitHub's resolved flag, in that order; a file's change counts as read
(`diff`) only where a diff of it was shown; its round is the
one whose head its first comment was posted on. The person's hands are the
AskUserQuestion calls answered in the tree's transcripts (the wait, the
option marked "(Recommended)", a `discussion_r` link in the question), the
answers to sclaude in the history, and the threads a person opened. A
round's cost is the report's (`review_report.py`): its passes by their
sessions, stopped ones too, and each fix launch on the last round begun
before it (`fixes_per_round`). A pass stopped or not taken (`spent`) on a
head of its own is a round, `stopped`, as the report counts it, reading
nothing (`seen` empty); `how` says per file how far a round read it —
`whole` (a Read of all of it), `diff` (its change shown: all of it in a
`read: first` pass, the last fixes' in a delta) or `part` — and the page
draws a strip at the row's foot where it read and posted nothing; the
outcome `reversal` stays, since `review_context_log` marks what it counted
with a `#` line rather than emptying the file; the state says the block read now (`blockNow`) and
whether step 4 is over (`closed`), when the last round closes too. Comment lines are told
by how they start, and a file of prose is all comment — nothing knows a
product's language.

Besides the cycle at a glance and the whole process, two
maps take apart what the whole one marks on its sessions: W, a session
changing sclaude in its workshop and the publishing after it, and F, the
friction review after it — each a block on the whole map leading in, and
its own lanes for the rest.

The maps are BPMN with vertical lanes and the flow running down, so the width
is a page's and the length is what splits. An edge running down bends in the
gap above its target; one that would cross a node in its way takes a channel
on the left — on the right, inside the ways back, when both its lanes are
right of the middle — and the ways running back up take a channel on the
right. Ways round by a channel into one block share it, one channel per
block and side: each runs along its row into that trunk, a small arrow where
it joins and a chevron on the trunk past it, and the trunk goes in with the
arrow — no line crosses a node, and every way back is the same dashed red.
Each gap between rows is as tall as what turns in it, and no taller; where
nothing turns in it — the ways leave the upper row from its blocks' middles,
none comes in by a channel — the lower row rises into the upper one's height,
a block in the same lane kept 30 px under the one above, every run clear of
the line the feature's page writes under a start or an end. Printed (A4
landscape), the large map is cut into sheets between lanes, never through
one, each sheet a window on the same drawing that overlaps its neighbours, so
they glue. The page cuts the sheets again in the browser for the paper and
scale chosen above the map (`PRINT_SCRIPT`), and sets `@page` to that paper:
a browser's own Scale shrinks each sheet without making fewer, and its
dialog hides Layout and Paper size once a page names its paper.

The pages' scripts and styles are files of their own beside the modules that
draw them — `flow/process_*.js` and `.css`, `metrics/dora_*.js` and `.css` —
read into the constants named here as the modules are imported; a value the
page fills in is a marker such as `/*MODEL*/`. The proxy reads the map again
when one of them changes (`process.files()`).

**Every block, arrow and command can be pointed at** (`INTERACT_SCRIPT`,
shared by both pages). Each carries a `data-key` — `n:<node>`, `e:<map>:<n>`,
`c:<command>` — and the script lights what is hovered and what is selected
as a union: a block with its arrows and their other ends and the commands
open there (`WHEN` maps a command's "When" to the blocks), an arrow with its
two ends, a command with the place it leads to; the rest fades. A click
selects, Ctrl-click adds or takes away, Esc and a floating button clear. The
note under the pointer is built from the model: a block's lane and kind, the
session's model, effort and permission mode (`SPEC`, checked against
`STEP_SPEC`, `SYNC_MODEL` and the launches — kept off the block itself), what
it does at more length than fits on it (`DETAILS`), and which commands lead
to it; an arrow's two ends and why it is taken.

**A project's map is the cycle its config runs.** The model holds every way
sclaude can run a cycle; `for_config` in `process_config.py` draws one config's:
`NEEDS` names the blocks and arrows a setting decides (the review or none,
the gates of the regression parts a project has, QA where the
board has its columns, the merge offer, the preview and production where the
product has somewhere to deploy them), `PASS` carries an arrow past a block
taken out, and `VARIANTS` gives the words a setting changes (who merges, who
accepts). `setting` reads each one as sclaude does (`project_review_mode`,
`project_flow_mode`, `project_regression_parts`), and `config_of` finds the
config as `project_get` does: the main checkout's, a key it lacks taken from
the tree's copy, and what the product is hosted on from its integrations
(`policy.py`, as `product_uses` reads them). The proxy draws a feature's map and main's whole map by it,
`_flow` plays the history on the same map, and the printed page is drawn for
`config.example.json`. `tests/process.py` draws every combination of
`review`, `qa` and `merge`, and a config with none of the sections: every
arrow between drawn blocks, every block reached, at most one reviewer.

**R and S are maps of their own.** A stage's regression — the run, its
fixing sessions, the stop after two, production's rollback and hold — and
the check of main with the sync session leave the whole process for maps of
their own (`REGRESSION_*`, `SYNC_*` in `process.py`); the blocks keep their
ids, so `position`, the commands and the lighting reach them there, and the
whole process marks where each runs with an R or an S. A run or a sync is
played as a pass on its map (`_regression_way`, `_sync_way`), each place
with its own time, so what it took — your input, Claude's cost, the wait for
your answers, the caches written again, the minutes
— counts on that map, summed over every pass, and the step it came from
keeps only its own.

**Where a conversation's transcript is.** The map reads each conversation's
summary from Claude Code's transcripts (`transcripts_of`), under the
feature's tree first, then under the main checkout and sclaude's own
checkout, where a friction review or an epilogue of an earlier sclaude ran;
the local review's passes come from its journal. A cache written again is a
request, past the first of a conversation, that wrote more of its context to
the prompt cache than it read and more than `CACHE_REBUILT_MIN` tokens
(`expired` in `claude_usage.py`): what an expired cache costs.

**F and W turn while they are at work.** A badge carries a ring that the
feature's page turns (`busy` in `process_position.py`, handed over by `_flow`): F on
the block of the session a friction review left open follows — its key is
the step and a number, `review-3`, `fix-local-1` — R on the block a suite
runs from while it runs or a fixing session is open, S where a sync with main
is going, and W on the block of a
session the workshop's record (`.sclaude/local/instruments.json`) lets write
sclaude, while that session's run is open. With reduced motion the ring
stands still, thick.

**Where a feature stands is the state's, not the map's.** `position` in
`process_position.py` reads `state.json` — the step, an open fixing session, a running
regression, a sync left open (during a step, only one going — a sync left
unfinished has an end, and the step opens past it), the local review's
passes running
(`review.local.running`), QA's mark (`qa.sha`, `qa.accepted`), the
hand-off, the ship under way (`prod_pass.shipping`), the production hold as
`prod_red_hold` sees it, the retrospective's runs, open or ended; an open
friction review is said in the line under the place, since it has none on
this map. A start mark older than three hours is a run that was killed, and
not believed — except the ship's, whose question may wait a night: the next
pass of `remind_prod` takes it off — plus GitHub's word on the pull request and the epilogue's own record,
which `cmd_flow` (`sclaude _flow <name>`) passes it. `_flow` is a report: no
update of sclaude, no question channel, one line of JSON on stdout with the
node, the menu's words for the step, and the action list from
`feature_action_items` — the same computation the terminal's list and the
phone's use, so the map never offers what the menu would not. The proxy runs
it in the feature's tree, one run at a time per feature — killed with
everything it started when it takes over a minute — an answer kept fourteen
seconds (`SCLAUDE_FLOW_FRESH`), and the page asks again every fifteen while
it is in view, every minute while it is not. Asked that often, `_flow` does
not fetch (`FLOW_NO_FETCH`: the menu's "behind" is as fresh as the last
fetch) and asks GitHub only past step 4, where the pull request's state is
the place. Opened from the Mini App (`map_button` in
`keepawake/phone_access.py`, `start=1`), the map starts the feature's dev server
as opening the feature would; a feature that never had one has no label yet,
and its button runs `sclaude dev --no-browser` first.

## Starting from an issue

**The cycle starts from a choice rather than from a name thought up on the
spot.** The list's top item is to type a name by hand, and below it are the
repository's open issues: first those assigned to whoever `gh` is authenticated
as, then all the rest. The arrow keys move through the list, Enter chooses, `q`
cancels. The chosen issue suggests a branch name
(`34-sample-site-and-multiple`) — the suggestion is edited right in the input
line, and a title in a non-Latin script, of which nothing survives `slugify`,
comes down to `issue-27`.

The issue's number lives in `.sclaude/local/feature/state.json` until the cycle ends: step 1
gets the issue itself — the body, the comments, the parent and the links — in the
prompt already, and step 3 ends the pull request's body with a `Closes #N` line,
by which GitHub closes the issue on the merge. No network, no `gh`, no open
issues — there simply will be no list, and the old question about a name
remains; a failed fetch says so first ("Could not fetch the issue list"), an
empty repository does not. With no feature in progress the list opens
anyway, with the name and `config`, the project's settings, which the menu
would otherwise offer: there they are a key away rather than a command.

The list and the suggestion are `sclaude/lib/github/issue_list.py`'s, which the bot's
Mini App uses too: it offers the same choice on a phone and starts
`sclaude new` with the answers as options — `--issue <n>` with the branch name,
`--blocked-ok` once the blockers were shown, `--create-issue` or `--no-issue`
for a name — so `cmd_new` asks none of it again (`new_from_args`).

## Auto mode

`sclaude auto` (`sclaude/lib/commands/auto_run.sh`) runs the issues one after
another in the process it was started in: each feature goes through `cmd_new`
and the whole cycle as if typed, and the loop takes the next issue when the
cycle returns. Its record, `.git/sclaude/auto.json`, holds the assignees asked
for at the start (`assignees`, applied by `take` to every later read of the
list), the queue, the
feature at work, the features finished and waiting for the clean-up, and the
stop asked for; it names the process by its pid and start time, so a sclaude
run inside one of the sessions — another process — is not the run, and a code
reload (`exec`, same pid) still is.

**The queue** (`sclaude/lib/github/auto_queue.py`): the formal links are law —
`blockedBy` orders, open sub-issues make an epic that is not taken, an issue a
feature in progress works on or one blocked by an issue nobody here takes is
left out. A headless `claude -p` session reads the rest and answers
`{"order": [...], "skip": [...]}`; the answer is mended against the links
(`mend`: at each place the first wanted issue whose blockers are placed), a
skip takes its dependants with it, and with no answer the order is one's own
first, then the oldest. Before each issue the queue is read against GitHub
again: a closed issue or one still blocked is passed.

**The gates** answer themselves while `auto_gates` is true — this process is
the run and a feature is at work, not while the clean-up runs:
`project_ship_mode` (`ask` → `auto`), `project_flow_mode` (`qa`, `merge` →
`auto`), `review_go_on`, `friction_hold` at every step. Step 1's plan is taken
by the session's watcher (`session_watch_start`): `session_end.py plan-open`
says a plan put up since the launch waits in its dialog, and the watcher writes
`next-auto`, the word [n] writes as `next`; `session_ended` reads it as auto
mode's approval and `capture_plan` takes the open call. Claude Code gives no
hook that answers the plan dialog — a `PermissionRequest` or `PreToolUse`
`allow` on `ExitPlanMode` still shows it — so the plan is taken as the key
takes it. Step 2's prompt gets `<if:auto-run>` with `<if:asks-accept>` off and
ends on its marker; `session_ended` marks the work taken by sclaude ("auto
mode") and `after_step` goes on to the regression.

**The end of a cycle** goes through `cycle_end_done`: `cmd_done` outside auto
mode, and inside it `auto_finished` — the feature into the record, its server
and database stopped, the tree kept. On the run's real end — the queue done,
or the run ended (`ending`) — `auto_end` takes them through `auto_cleanup`
once: each one's retrospective, then its removal, asked. It reads that end
from the record — no feature at work, nothing `pending` in the queue — not
from the words of why it stopped. A stop with the queue not done leaves them
in the record for that end, and says so.

**The stops**: `feature` and `rebuild` are read by the loop between features;
`step` by `stop_asked`, the same place [N] stops, which marks it `stepped` so
the run ends saying so; [a] in sclaude's tab asks `feature` when no stop is
asked, and takes back any stop asked, its own or another terminal's. A read
and a write of the stop that another writer must not come between go through
`aq rec … cas`.

**A stopped run, offered back.** `cmd_menu` asks `auto_stopped` — a record no
live process owns, with something left (`auto_queue.py left`: how it ended,
the line, the slug at work) — and shows `auto mode` (`auto_carry_on`) and
`end auto mode` (`auto_forget`) under `new feature`, or `stop auto mode`
(`auto_stop_cmd feature`) while a run lives in another sclaude. `auto_end`
records how a run ended (`ended`: `asked`, `blocked`, `other`, told by its
callers), and the cursor goes to carrying on only for `other`. `auto_forget`
sets the record's `ending` and carries the run on: the loop stops after the
feature at work (`auto_ending`), and `auto_end`, with no feature left at work,
runs each finished feature's retrospective, asks its removal, and removes the
record. Being in the record, the end
survives a code reload; a plain carry-on takes it back.

## Acceptance criteria

**Step 1 agrees the acceptance criteria, and the rest of the cycle is measured
against them.** The plan says how the feature will be built; it is rewritten
whenever development deviates from it, and by the end it describes what was done
rather than what was asked for. The criteria are the other half: a numbered list
of statements about observable behaviour, each one checkable on a deployment by
somebody who has not read the code.

They are written before the implementation is worked out and they do not move
with it. That is the whole point — a definition of done that development can
edit is a definition of nothing.

The list lives in a comment of its own on the issue, between
`<!-- sclaude:ac -->` and `<!-- /sclaude:ac -->`, posted by the orchestrator once
the plan is approved. The pair of markers rather than one: the list has a heading
above it and a note below, and QA may add a line of their own under it. QA ticks
the boxes in that comment.

**sclaude never edits an issue's description.** It used to: step 1 kept a
`## User request` section in it, the approved criteria were appended to it, and
the epilogue appended a `Current status` block — to descriptions a human wrote
as well. A developer who opens such an issue cannot tell the task they were
given from what a tool made of it, and so cannot trust that it has not changed
under them. The request, the criteria and the status are three comments now,
each found again by its marker and rewritten in place rather than repeated; a
new issue gets a one-line body saying so. The markers are declared once, in
`issue_comments.py`. Issues from before the change keep their sections: the
criteria are still read from an old body, and nothing is written back to it.

Not a fifth artefact in `.sclaude/local/feature/`: the criteria have to outlive the worktree.
`sclaude done` removes the tree the moment the PR merges, and the question the
criteria answer — did this feature do what it was supposed to — is asked after
that. The plan carries a copy, at its head, so that a step with no network still
has the list; the issue is where a correction lands.

What the person decides after planning reaches the issue from the step it was
decided in: step 2 and step 4 both add it to the `User request` comment
(`### Added during development`, `### Added during review`) and note it in the
plan. A criterion that has to change is the person's decision: the session
proposes the wording, and on their yes rewords it in the plan, under the same
identifier. Step 2 asks it in the question that settles the change and, on the
yes, rewrites that line in the issue's criteria comment itself — the person is
there, so nothing waits for a later question. Once a review decision changed a criterion and only the code knew:
the automatic QA ticked the old wording. Then the change was noted in the plan
and left to the person to carry into the issue, and nobody did, with the same
result. So as the review closes, before QA, sclaude adds a criterion new in the
plan to the issue (`extend_acceptance`), shows each one the plan words
otherwise beside the issue's text, and writes the plan's wording there at the
person's yes, its box emptied (`reword_acceptance`, `acceptance.py --reword`).
Asked, not written: a criterion the person reworded in GitHub differs from the
plan too, and there the issue is right; a no is kept for that same difference.
`acceptanceReword: write` writes the plan's wording without the question, one
line naming the criteria, as each step 4 session ends, right under its "Plan
changed" — asked only at the close, the question waited behind the close's
regression with nobody at the screen — and once more as the review closes; a
criterion reworded in GitHub alone is then overwritten, an earlier no too. The
question of `ask` stays at the close, after its regression, a wait accepted:
asked at a session's end, it would hold the review rounds that go on by
themselves. Only a session that ended on its done marker writes there; one
the person stopped may leave its plan half written.

Each criterion is identified `AC1`, `AC2`, and the identifier is what the rest
of the cycle points at:

| Step | What it does with them |
| --- | --- |
| 1. plan | Agrees them with the human, writes them into the issue and puts them at the head of the plan |
| 2. code | Gets them in the prompt; commits name one in a `Requirement:` footer (`Requirement: AC2. <the criterion's text>`); the step's closing report goes through the list criterion by criterion |
| 3. pr | Copies them into the pull request's "Requested by the customer (for QA)" section as a plain list, without boxes (QA ticks them in the issue), and uses the footers to find criteria nothing was committed for |
| 4. review, epilogue | Read them; neither writes to the section, and neither ticks a box |

The footer carries the identifier **and** the text. The `pr` skill's convention
is that a `Requirement:` line reads on its own — it is collected into a pull
request people read — and a bare `AC2` would send a reader off to find out what
it meant. The identifier is a prefix to it, not a replacement.

A friction review's commit carries no footer (`_friction-body.md`), whatever
the product's commit rules ask: it rides on the feature's branch, and a footer
there would join the criteria QA tests the feature against — a change to the
tooling the customer never asked for, and one the feature's review may reword
after the list was written.

Nothing ticks a box except a person. A tick is the claim that somebody looked at
a deployment and it was right, and that is the one thing in this cycle no part
of it can establish for itself — the same reason `In QA` → `Done` is a human's
move. A step that could tick its own criteria would be marking its own homework.
The one exception is a product's own choice: with `qa` set to `both` or `auto`
(or `auto-own` on an issue its worker opened, `qa_settle` in `qa.sh`)
sclaude ticks every box when it accepts the issue, and comments that it did.

A feature planned before any of this existed has no section and no criteria.
Every reader handles that by saying so rather than by inventing them: the block
is empty, its line drops out of the prompt, and the step is told to work from
the plan alone. The same holds when there is no issue at all — the criteria then
live only in the plan, and step 3 takes them from there.

## The board and its dates

**An issue taken into work leaves Backlog and gets a start date.** The board is
the only place that shows what a person is busy with right now and since which
day, and an issue lying untouched all that time while a feature runs on it lies
about exactly that. At the cycle's start sclaude moves it to `In progress` — on
every board it lies on, and only out of `Backlog`: `In review` is set by whoever
sent it for review, `Done` by whoever closed it, and out-arguing them would take
the board's meaning away. An issue in any other column stays where it is, and
that is said out loud. An empty `Start date` field gets today's date; a filled
one is never touched.

Once, at the start, rather than at every step transition: "the work has started"
is one moment of the cycle, and repeating the move would put back into progress
an issue the human had meanwhile moved on themselves.

**A merged pull request closes the bar on the chart.** In the cycle's epilogue,
in the same place where sclaude re-reads the PR's state and sees the merge, an
empty `Target date` field gets today's date. The moment is not chosen at random:
GitHub closes the issue itself by `Closes #N` while sclaude is not running, and
the epilogue is the first place the merge is visible from at all. Today's date is
set rather than the issue's `closedAt`: the bar must end when the work ended, and
those two dates diverge only if the human came back to a postponed epilogue the
next day.

`Target date` specifically, even though by its name it is a planned deadline.
Roadmap — GitHub's Gantt chart — draws a bar from a pair of DATE fields, and
there are exactly two in the repository: `Start date` and `Target date`. The
computed `Closed` that GitHub maintains itself does not enter that choice, so an
issue's closing date is not visible to the chart at all. That is how the field
was filled in by hand: on one issue `Target date` coincides with the day it was
closed. The price of the decision is that the field stops being a plan, and
"we overran" can no longer be seen from it.

The column and the dates are edited differently, although on the board they stand
side by side. `Status` is a project's field, while both dates are fields of the
issue itself (`repository.issueFields`, a mechanism newer than projects), and to
a write in the old way GitHub answers with a plain refusal: "Issue field values
cannot be updated using the updateProjectV2ItemFieldValue mutation". Hence the
different requests: the column on every board item, the dates once on the issue —
which means they will be set even on an issue that is on no board at all. The
`gh` token needs the `project` scope for all this
(`gh auth refresh -s project`); without it there is a warning with that same
line, and the cycle goes on, as it does with any other refusal from GitHub.

## What a step's session is given

**The orchestrator assembles a step's context, not the session.** What can be
gathered deterministically is gathered before the launch and embedded in the
prompt ready-made: for step 1 the issue and the manuals' tables of contents (a few dozen
headings instead of reading thousands of lines), for
step 3 a check on whether `.sclaude/local/feature/` got into the branch's commits, for step 4
the PR's checks and both streams of comments. The session pays tokens for
judgement rather than for gathering.

Step 4 also gets what it could not have worked out itself: a green
Claude review check does not mean the review happened. When the workflow file
diverges from the default branch the action exits with zero in seconds having
checked nothing — and the step once took such a tick for work done. The
orchestrator computes this from the duration and the number of comments and says
so outright.

All of it is a snapshot at the moment of launch, and the prompt says so while
leaving the commands for re-reading: changing the PR's state is exactly what step
4 is busy with. If the gathering did not work, the block is empty and the prompt
keeps its previous instruction inside itself.

The prompt goes to claude as one argument, which Linux holds to 128 KiB, and
it is read at every turn; a long feature's gathered text outgrows both. So the
instructions stay in the prompt and the bulk goes to files in the feature's
tree. The blocks reach `render_prompt.py` as files, and a block over 32 KB
(`BLOCK_INLINE_MAX`) is written to `.sclaude/local/feature/prompt-<block>.md`
with only its place and size in the prompt. The pull request's snapshot lays
itself out: every open thread whole in `pr/threads.md`, every resolved one by
file in `pr/resolved.md`, the conversation in `pr/discussion.md`, and the
threads the person left as they are in `pr/left.md` when they are many; the
prompt shows each part inline while it stays under its budget, then an index
(the discussion's latest entries), then a count per file — with the lines of a
file's section in `resolved.md`, which the session reads before it changes
that file. The threads a night left for the person to confirm come first, in
whatever layout, since they are asked about before anything else. What the session must read
before its first edit — the plan, every open thread whole, the resolved
threads of each file it changes, the request comment — is a checklist at the
head of step 1 in `review.md`, whose lines name the files only where the
snapshot put something there (keys `render_prompt.py` derives in `placed`). The local review's prompt puts
its settled findings in `pr/settled.md` the same way. Should the prompt still
be over the limit, `claude_launch` (`prompt_overflow`) sends its tail to a
file the head points at.

**Context is not carried between steps.** Every step is a new session, and
`.sclaude/local/feature/plan.md` serves as the bridge, written at step 1 specifically to be
handed over: compacting a long session costs more and preserves worse than a plan
written for that purpose. Returning to an unfinished step goes through
`--resume`, so an interrupted conversation inside a step is not lost — sessions
are named with a UUID generated in advance (`--session-id`) rather than fished
out after the fact.

The review meanwhile goes on at its own pace while the session is closed: a
reviewer adds a comment, a check turns red from somebody else's merge into
`main`. So the return to step 4 is the only one that does not stay silent: the
orchestrator looks at what has appeared on the PR since the step last worked and
passes it as a prompt to `--resume`. If there is nothing, the return goes
silently, as with the other steps.

The count runs from the transcript's last entry rather than from the step's
start. The difference is not cosmetic: step 4's session lives for hours and reads
the PR all that time, so a comment that arrived mid-work has already been dealt
with — from the start it would look new, and the session would be handed its own
context to work through.

A step is closed by a result sclaude checks after the session ends, not by the
session saying it is done (`after_step` in `run.sh`). Step 1 closes on an
approved plan whose text could be read back from the transcript; step 2 on the
person's "yes, it works" **and** a green local regression — the yes given in
the session's own dialog (`Accept work`, read back by `code_accepted`), or at
sclaude's question after a session left with /exit; step 3 on a pull
request that exists and carries every commit; step 4 on an automatic review
with nothing left open **and** a green local regression. While the result is
missing the step stays current. A session that ended by itself is sent back
into the same conversation, told what is missing, up to `AUTO_RETURNS` (two)
times; after that, or after a session the person left, the next launch returns
to the same step. One more exception: **a merged PR closes steps 3 and 4
itself** — the work is in `main`, the review took place, there is nothing left
to check a preview on, and there is nothing to ask about. The next step starts
at once, with no question. So every prompt tells the session what it ends with:
say that it is done and stop — without offering the next step, because agreeing
to it inside the session is impossible anyway, as it begins when the session is
left.

## The workshop

sclaude's live checkout is read-only to every session it runs —
`sclaude_guard_args` in `steps.sh` hands `write-guard.py` `--readonly
$INSTRUMENTS` for the steps, the reviews and the epilogue alike — and no
session pushes it or a worktree of it (`OWN_CHECKOUT` in
`forbidden-commands.py`). Every other session runs from that checkout, and a
hook edited there changes all of them on their next call; the repository is
public, and a session works from a private product. Steps used to commit and
push its `main` themselves, and the review sessions could not touch it at all,
so a clear bug in a hook waited a month in a deferred file.

A program written in the line itself — a heredoc fed to `python3 -`, a
`node -e` — names no target the way `cp` does, so the guard reads the
program: one that holds a write (`PROGRAM_WRITES`) and runs in a read-only
place is refused, since a relative path there lands in it. One that only
reads passes, and so does one run elsewhere. A step's session once rewrote a file in the closed
workshop that way, while the Edit that would have put it back was refused.
A script in a file is still out of sight.

What the guard cannot name — rsync, patch, an unpacked archive — is caught
after a review session by the checkout's own state (`instruments_unchanged`):
commits alone over a clean tree are said quietly, anything else loudly. A
fast-forward to what origin/main has — sclaude's own, or a person's pull —
counts as commits; one to a branch of its own does not. A
maintainer's squash before a push counts as commits once it is on origin/main
and holds everything the reset dropped; a reset that threw unpublished
commits away stays loud. When
Claude processes have their working directory in the checkout itself
(`instruments_workers`), the loud warning lists them, by pid and directory,
after the session watched: a session that ran its own review loop there, committing and then
rebasing, was once blamed on the review watched, which cannot commit.

A session changes sclaude in its tree's workshop instead (`workshop.sh`): a
worktree of the checkout at `<tree>/.sclaude/local/instruments`, made from
`origin/main` by the first `sclaude core-open` and shared by every session of
the tree — a feature's, or a monthly review's. Inside the product's tree,
since the session may already write there without a prompt, and under
`.sclaude/local`, which git, the product's tools and every upload leave
alone. A maintainer's workshop is on a branch nobody sees (`workshop/<time>`),
since what reaches `main` is one squashed commit; anybody else's is the branch
its pull request comes from, `dev/<name>-<time>` — never named after the
feature, since the repository is public. Once that pull request is merged or
closed, the next `core-open` or send (`workshop_renew`) moves the workshop to
a fresh `dev/<name>-<time>` from `origin/main`, carrying only the commits the
pull request did not hold (by their change, as `git cherry` compares them), so
the next pull request shows the new change alone; a merged branch is deleted,
a closed one kept.

**Who may write there.** `.sclaude/local/instruments.json`, the record beside
it (`workshop.py`), lists the sessions in `approved`. `write-guard.py
--workshop DIR` treats the workshop as read-only for any other session, and
the record as read-only for all; a refusal there names the workshop, not
the live checkout (`CLOSED_REASON`). `sclaude core-open` adds the session that
runs it, which it knows by `SCLAUDE_SESSION` (`claude_launch` exports it).
`forbidden-commands.py` lets that call through only under `--step friction`
(the retrospective, the friction review, the monthly review), which all
start in plan mode, so the plan the person approved is the yes. A step's
session is refused it: what in sclaude got in its way goes to the friction
log — the refusal itself lands there — and the friction review after the
session changes sclaude. Only those sessions' prompts carry the workshop's
paragraph (`workshop_rules`, `prompts/_workshop.md`), and the process map
marks them W.

Every session's write guard reads leniently (`--lenient`): a target it cannot
tell — a loop's `"$f"`, a `$( … )`, a directory in a variable — is refused
only when the command names the checkout or the workshop at all, and the
refusal says that the target could not be told. Steps write through
variables all day, and a review now runs the workshop's tests in loops; the
strict reading refused those for naming nothing. A plain `git fetch` in the
checkout is allowed — no refspec, and only the flags that read
(`FETCH_READS`) — since it only reads origin into the remote-tracking refs. sreview's state in the
checkout's git directory stays writable (`--allow`), since reviewing a
workshop's change writes it.

**Finished, and reviewed.** The session commits in the workshop, reviews its
change and runs `sclaude core-ready`, which refuses uncommitted work and
records the head as ready. For a maintainer of sclaude the review is sreview:
`core-ready` wants sreview's mark of a finished run at that head
(`$S/branches/<branch>.reviewed`, `workshop_sreview_mark`). For anybody else
it is whatever review they choose, named with `--review`, and the
maintainer's review of the pull request is the gate.

**One question for every stop.** Whatever stops a change on its way out is
the person's question, `workshop_decide`: "Send, reopen or drop?", with what
stopped it shown — what is missing from a change not finished, the red tests
and their log, the lines that may name the product with the commits, the
files and where they go, or why main or the push could not be reached. Send
publishes it as it is: after red tests, a refused push or a preparation that
failed it checks it again from the start — a maintainer's on the main it goes
onto — and pushes it; and given after the lines and the commits were
shown it overrides `sclaude.leaks` and `sclaude.contribute` (`off` asks as
`ask` does: the person who sends after seeing them takes the risk knowingly).
Reopen sends the session that made the change back into the same
conversation, told what stopped it (`WORKSHOP_RESUME` for a change not
finished, `WORKSHOP_REOPEN_WORD` otherwise; the session's launch is kept in
the record's `reopen`). Drop empties the workshop and keeps what it held,
committed as it was left, under `refs/sclaude/dropped/<time>` in sclaude's
checkout (`workshop_drop`). A change not finished offers reopen and drop only;
one whose session cannot be reopened (where it ran is gone), drop only.
Nothing is decided for the person: unanswered, or while they are away
(`review_go_on`: `[g]` ticked by hand or by `sleep_mode`, a night), the
question is asked again whenever the tree is opened (`workshop_pending`, at a
start, at the `done` step and for a monthly review's kept trees; a ready
change goes through its checks again first, since main or the tests may have
moved), and `sclaude done` will not clear the tree while the workshop holds
anything. `sclaude core-send` is a send typed by hand: the checks run again
as at an opening without showing the commits, and lines that may name the
product, red tests, a failed preparation or a failed push still stop it with
the question. A context too long for
the phone is asked at the terminal alone, so that a send from the phone never
covers lines it did not show. In the feature's history these are `red`,
`asked`, `reopened` and `dropped`, beside `sent-back`, `main` and `pr`.

**Publishing**, from `claude_launch` once the session exits
(`workshop_after_session`) — unless it ended on `R`, which stops sclaude
there: the change then waits for the tree's next opening
(`workshop_pending`), which checks it again or asks about it, and reopens
that session, kept in the record, if the checks or the person decide so.
With the head ready, `workshop_publish` fetches
`origin/main`; for a maintainer it rebases onto it and squashes it into one
commit (`squash-message`: the first commit that is not a review round leads,
the rest are listed, the trailers merged) — main out of reach or a conflict
is the question. Only the workshop's own commits go: one the live checkout's
main holds (work not pushed yet, brought in by a rebase onto it, whatever
that checkout stands on) or a branch checked out in another worktree holds
(`workshop_own_commits`) is left out
(`workshop_drop_foreign`), named under "left out" in the list, and stays
unpublished where it was; a commit of the workshop's own that needs it is
the question, the workshop as it was, and so is any such commit on the way
to a pull request, whose branch is not rebuilt — but for one the branch on
origin or the fork already carries (`workshop_pushed_refs`), public already. It checks the change for the product's details
(`workshop.py leaks`: the product's repository and folder names, the
feature's slug and branch, the package's name, `#12`-like numbers and
pull-request or issue references, and paths of the product's own files, in
the added lines and the commit messages); the check asks nothing itself —
`sclaude.leaks` `auto` shows the lines and lets them go, anything else hands
them to the question after the tests, and a send is kept for the lines it was
shown (`leaks_ok`), so a retry does not ask about them and a line not shown
then does. It runs the tests the change touches in a clean environment, a
line on the terminal for each as it runs, each in a session of its own with
no terminal (Ctrl-C and a closed tab are passed on to it, `workshop_tests`;
the output goes to `.sclaude/local/instruments-tests.log` beside the
workshop, one file per tree). Red right after the session that made the
change reopens that session, unasked (`WORKSHOP_RED_WORD`, with the red files
and the log): it still has the change in mind, and a flaky test or one red on
the base is as much its to fix. Twice at most; then it is the question. A
session reopened so — or by the question's reopen — is watched as its first
launch was (`workshop_relaunch`): the watcher that closed it on its marker
has ended, so one is started with the first one's arguments, the session is
told its marker is gone (`marker_gone`), a usage limit or `r` reopens it as
any launch's does (`claude_launch_resumes`), and a key's word (`N`, `R`) is
left for the caller's `session_watch_stop`. Without it the reopened session
wrote its marker and waited for `/exit`. Green,
it is asked when there is something to ask — a hit, or `sclaude.contribute`
other than `send` — and otherwise goes on unasked. A maintainer's goes to
`HEAD:main`; where `sclaude.update` is `auto`, the live checkout is
fast-forwarded to it when nothing else runs from it (`workshop_live_update`),
so the next session runs the fix (elsewhere it says `sclaude update`); the
next sclaude start does it otherwise, and a checkout holding commits of its
own that origin lacks is told to bring them on top (`pull --rebase`). Anybody
else's goes unsquashed to its branch and its one pull request
(`instruments_propose` from the workshop; a push that failed is not taken for
sent, and is the question, which says why, `PROPOSE_WHY`). A pull request's
branch that moved on the remote since the last push is fetched first
(`PROPOSE_REBASE`): the workshop's own commits past main that it lacks, by
`git cherry`, are picked onto it — one that comes out empty left out — and
the head that leaves stays the ready one; a clash, uncommitted or untracked
files in the workshop, commits that could not be listed or a refused reset
stop it with the branch put back where it was, and the question. For a
clash `PROPOSE_WHY` says there which commits go on top of which ref and
that a plain rebase would carry main's newer commits in, so a reopened
session is told it; for files in the way, which it names, to move them out of
the workshop's folder or delete them, undo the edits, and send again — not
a commit, which no review read, nor a stash, which lands on the live
checkout's shared list. When `sclaude done`'s retrospective publishes and
moves sclaude's code, the clean-up goes on in a fresh run, which sclaude
starts itself (`done_fresh`), and does not ask about the retrospective again.
A feature on `done` whose pass through production got to the clean-up for
its pull request and the release production still carries
(`prod_pass.ended`) goes straight to the clean-up when opened, without
production and the epilogue again. The live checkout's state, which the
reviews compare before and after, leaves out what sending a workshop's change
records in the shared config: the `fork` remote and the `dev/` and
`workshop/` branches.

**Unfinished.** A change uncommitted, or not marked ready at its head, is not
published: the question offers reopen — the same conversation, with
`WORKSHOP_RESUME` in place of its prompt (`claude_again_args`), naming what
is missing (`workshop_missing`): uncommitted work, sreview's mark at the head,
or `core-ready` not run (a sreview the person stopped with "stop" marks the
head too) — or drop. Under `sclaude.contribute` `off` no session should have
made a change: `core-open` refuses, and `workshop_rules` gives the sessions
`_workshop-closed.md` in place of `_workshop.md`.
When the tree goes, `workshop_remove` takes the workshop with it; by then
the question has been answered (`sclaude done` waits for it), and anything a
removal elsewhere finds unpublished is committed as it was left, kept on its
branch in the checkout, and named.

The reviews' own refusals no longer reach the step's friction log
(`_friction.py` skips `--step friction`): a retrospective's refused push sat
there until the next step's review read it as that step's friction.
Nor do hooks run by hand: a payload without the `hook_event_name` Claude
Code always sends (`heard` in `_friction.py`) is a probe — a review checking
its fix — and is refused as before but not logged; it had reached the log as
a step's friction, with a step name of the probe's own.

**The workshop opened by hand.** `sclaude workshop` (`improve/workbench.sh`),
which the bot's 🛠 button runs in a tab on the laptop, belongs to no tree and
no product: the person wants something of sclaude and a session does it with
them, answered over Remote Control. The script only makes the place — a
worktree of the checkout from origin's `main`, beside it as
`sclaude-workshop-<time>` (not under a name that begins with the checkout's
path, which write-guard would read as naming the checkout), on
`workshop/<time>` — and starts the session in plan mode, with the live
checkout read-only and sreview's folder allowed (`sclaude_guard_args`),
leniently, as a step's guard. A machine with `sclaude.contribute` off gets
none.
Everything else is the session's, by its prompt (`prompts/workbench.md`):
asking what to change, following `CLAUDE.md`, the tests, `/sreview` for a
maintainer, and publishing on the person's word — squashed onto `main`, or a
pull request from `dev/<name>-…` for anybody else. None of the tree
workshop's machinery (`core-open`, `core-ready`, the publication when the
session ends) is involved. When the session ends the worktree goes if what it
holds is proven on `main`: nothing uncommitted, and both its head and the
branch it was made on either there themselves or such that a merge into main
would change nothing (after a rebase or squash merge, committed and reverted,
a merge's own edits counted). Otherwise — or while git cannot tell — it
stays, with `claude --resume` on the conversation the session went on in
(`session_latest`; `workbench_published`, `workbench_close`). Never by
patch-id, which once took a change differing only in indentation for the
workshop's: a pull request whose lines main has edited since no longer
merges cleanly, and is kept for the person to remove. Each press also removes the
earlier workshops that are on `main` by now and that no session still works
in (`workbench_busy`).

## The worktree

**The script creates the worktree, not `claude --worktree`.** The built-in flag
does not carry untracked files across, and without them the worktree does not
work: `.env.local` and `node_modules` are both in `.gitignore`. `sclaude`
branches from a fresh `origin/main`, names the branch `feat/<slug>` (as the `pr`
skill requires) and lays out the environment as symlinks to the main repository —
editing a key reaches every feature at once. `node_modules` is not a symlink but
hard links (`cp -al`): Turbopack refuses to work with a symlink that leads
outside the project, and `next dev` dies at start-up. Links to the same inodes do
not duplicate the data — some ten seconds and almost no space. The directory is
correct while the branch has not touched the dependencies; the script notices a
lockfile that differs from the main repository's and offers the product's
install. The folder, the lockfile and the two installs are the product's
(`deps` in its config: `node_modules`, `package-lock.json`, `npm install` and
`npm ci` when it names none). A finished install leaves the hash of the lockfile it installed in
`<dir>/.sclaude-lock` (`check_deps` in `worktree.sh`), and a tree whose
lockfile still has that hash is not asked again — the main checkout lagging behind
origin is enough to make the two differ.

The main checkout is the source of those links, so it is brought up to date first
(`refresh_main` in `worktree.sh`, called before the worktree is added): on `main`
it is fast-forwarded to `origin/main` (never over an edit, never with a stash),
and a lockfile that moved since its last install gets the clean install there
(`deps.ci`, `npm ci` by default, which removes the folder first, so the files
other trees link stay as they were) — unasked for npm's folder unless a Node
process works in the checkout. Another tool's folder cannot be told in use, so
its reinstall is asked about, after the lock is let go; a yes takes the lock
again and installs unless another start already did. Both run under a lock that
linking a tree from that folder takes too. A lockfile comparison alone could not see a main
checkout whose lockfile had moved without an install: the tree's lockfile and
the main one agreed, and every new feature started on the old packages.

### Logs

**Every run writes a log of its own, and nothing prunes them: they go with the
worktree.** The regression, the merge build check, the server the e2e suite
runs against and the dev server each keep a folder in
`.sclaude/local/feature/logs/` — `regression/`, `merge-check/`, `e2e-server/`,
`dev/` — of files named
`<kind>_<date>_<time>.log` (the regression's kind is its stage: `local`,
`preview`, `prod`, `rollback`), so a listing reads in the order they ran. The
old name in `.sclaude/local/feature/` (`regression.log`, `dev.log`…) is a link
to the latest, so whatever read or appended to it meets the current run alone
(`log_new` in `worktree.sh`). One file rewritten by every run used to lose the
run a fixing session needed most: the gate reruns a red stage before opening
one, and the dev server is restarted before every local run.

Where a run has an outcome — the regression and the merge build check — its
folder also keeps `runs.tsv`, a line per run: the file, `passed` or what else
it ended as, and the set it ran (a stage and its parts). The file a failure
began with is read from it, not stored: the first run after the last that
passed on the same set (`log_red_since`), so a green run on that set closes
the failure by being entered, and a run of another set leaves it open.

## Environments

**Which database a feature works against is the machine's answer, not the
script's.** It used to be the literal `dev`, written into `force_dev` three
times over, and that was right while everybody shared one database. It stopped
being right when a product could offer a Supabase stack running locally: a
developer applying migrations wants a database nobody else is reading, and a
developer working on the interface has no reason to install Docker for one.

So `environment.sh` asks, in order: `$SCLAUDE_ENV`, then the answer this machine
gave before (`~/.claude/sclaude/environment`), and only then the human — once,
with the project's own environment names as the choices. There is deliberately
**no default**: a guess would put somebody on a shared database believing they
were isolated, or on an empty local one believing they were looking at real
data, and both mistakes are quiet ones. A project that declares no environments
simply does not get asked, and keeps whatever its worktree had.

**An environment is a `.env` file.** The product names each one in
`.sclaude/config.json` — `"dev": {"env": ".env.dev"}`, `"prod": {"env":
".env.prod", "protected": true, "siteUrl": "https://…"}` — and that is all
sclaude needs to know (`sclaude/lib/core/envs.py`). A tree is on the environment
whose file its `.env.local` points at. sclaude switches it itself: `.env.local`
to the file, and on Supabase the CLI linked to the project that file's URL
names, or unlinked for a local stack, since `supabase db push` obeys the link
and not `.env.local`. A build made on the old file is removed with it,
because `NEXT_PUBLIC_*` is inlined. The credentials stay in those files: a
rollback reads production's database URL from production's file, and
whatever sclaude needs and no file holds it asks for at the terminal, every
time, saying that naming the file once spares the question.

**Not every environment is a choice.** A `protected` one is production. A
`deployed` one names deployments rather than a machine — a preview, perfectly
safe to write to, but not somewhere a local dev server and a local browser
suite belong; offered as a choice, it sent the cycle into a regression whose
e2e stage refuses to start. Nor is one whose `siteUrl` is not a loopback
address.

Two things survive from the old behaviour unchanged. A feature is still never
left pointed at production — that is why the function acts rather than reporting,
and protected environments are excluded from the choices, refused from
`$SCLAUDE_ENV`, and refused from a saved answer somebody edited by hand. And an
environment we cannot identify is still treated as protected: the hook that
governs `supabase db push` allows it only on an environment the project does
not protect, and only when `.env.local` and the CLI's link agree — silence is
not permission. A push that names its own target is judged by it instead:
a database URL (`--db-url`, or CLI 3's `--remote <url>`, with or without `=`)
passes only when it is local — written out, since a variable or a
substitution cannot be read: that refusal says to write a local address out
and carry on rather than stop, and that a remote one is refused either way,
so a variable holding one is not to be expanded — a project named by ref or branch (`--remote
<ref>`) is refused, and
`--local` passes; `migration up`, `migration down` and `db reset` that name a target are held
to the same rules, and without one they work on the local stack. A push that names nothing is read as CLI 2 reads it, aimed
at the link: CLI 3 would aim it at the local stack, but the command does not
say which CLI runs. A session may not point `.env.local` at production's file
either; a product's own switch script is banned in its policy.

## A dev server and a database per feature

**The orchestrator runs the dev server, not the session.** A `next dev` started
from a claude session stays in its process group and will not let it exit — and
exiting is what a step ends with. `setsid` takes the server into a session of its
own, where it outlives both claude and sclaude itself; it is shut down by
`sclaude done` or by hand through `sclaude dev --stop <feature>`. Chrome, by comparison,
detaches itself — `chrome-debug` leaves it with `PPID=1`, and it holds no
session.

**Every feature has a dev server of its own**, and opens at
`http://<feature>.localhost:3000`. The first start claims a port from
3100–3199 and records it in `.sclaude/local/feature/state.json`, so a feature keeps its port
and its address between runs; a lock keeps two features started together from
claiming the same one. Nobody needs to know the ports: `sclaude-proxy` holds
:3000 and hands each request to the server its host names (see
[bin/sclaude-proxy](tools.md#binsclaude-proxy)). The host rather than only the port is
what keeps two features apart in one browser — cookies ignore the port, so on
bare ports a sign-in on one feature would sign the other one out.

The server is started with `PORT` (where to listen) and `SCLAUDE_DEV_URL` (where
it is reached from). The second is for the app: it cannot see the proxy's name
from where it stands, and an app that builds its sign-in redirects and email
links from its own address would otherwise send them to `localhost:3000`, the
list of features. What the project does with it is its own business — a Next.js
app might turn it into `NEXT_PUBLIC_SITE_URL` in its dev script.

**It listens on this machine alone.** The proxy answers loopback and the
tailnet, and reaches a feature on `127.0.0.1:<port>`; a feature's own port
open on every interface would let anybody on the same network past that
filter. `next dev` and `next start` take every interface when nothing names
an address, and which command a product runs is its own business, so sclaude
sets the address under it: `dev_net_env` (`worktree.sh`) puts
`--require=sclaude/lib/tree/dev_loopback.cjs` into `NODE_OPTIONS` for the dev
server and for the build the regression serves, and that file moves every
`listen` on a wildcard address — none, `0.0.0.0`, `::` — to `127.0.0.1`. An
address the product names on purpose, a unix socket or a handle is left
alone, and a `NODE_OPTIONS` already in the environment is kept after it. A
step's session is told to start the server with `sclaude dev`, which goes the
same way. The regression's parts and a session's own test runs are left
without it: a test listening on `::` and connecting over `::1`, or a
container calling back through `host.docker.internal` on a Linux Docker,
would go red for no fault of the feature, and a suite's `webServer` reuses
the server already running. A product script that sets `NODE_OPTIONS` itself
(`NODE_OPTIONS=… next dev`) replaces sclaude's, and another runtime never
reads it: `dev_exposed` reads the port's listeners when `ensure_dev` sees
the server listening, at its start or on a later call that finds it up, and
says so once per process, in the terminal and the feature's topic. By
`SCLAUDE_DEV_LOOPBACK` in the environment of the process or its parents it
tells how it got there: one started without the shim — before it existed,
or by hand — is to be started again through `sclaude dev <feature>`; for one
that lost it on the way, the product's command names the address, gives the
server an environment of its own or drops `$NODE_OPTIONS`, or runs no Node. Next.js still prints a `Network:` line with the
machine's address; nothing answers there.

The local regression hands the suite the same address in `E2E_LOCAL_URL`,
with `PORT` and `SCLAUDE_DEV_URL` in case the suite has to start the server
itself, and the feature's name in `SCLAUDE_FEATURE`. A step's session has the
same in its environment but `PORT` (`feature_test_env`, exported by
`dev_env_load`), so a suite it runs reaches this feature's server and not the
proxy's list of features at `localhost:3000`; `PORT` stays out, as the
feature's server already listens there. A deployed stage's command unsets all
four, so it runs the same wherever it is run again. One thing to know when a
project's suite talks to that address from Node rather than from the browser:
Chrome resolves `*.localhost` by itself, but Node asks the system resolver,
and a stock WSL Ubuntu answers ENOTFOUND. The suite then has to answer those
names itself, in a test fixture.

Every step starts by printing the address under the step's banner, once
a step in a run of sclaude (`STEP_ANNOUNCED`, read by `run_step`): the
review's next round in the same conversation (`REVIEW_KEPT_SAID`), a fresh
session for its next findings and its polish round leave the banner and the
lines under it out. A step gone back to (`step_rewind_to`, a QA hand-back
among them), the next part (`parts_built`) and the next review block are
announced again. The
database's line and Chrome's "already up" are said once a process, on any
round, unless something was started. Where
the proxy's page can list the feature's users — through the proxy, with
`devLogin` in the project's config and a local database of the feature's own
(`dev_users_address`) — it is that page, each user a sign-in without a
password (`Sign in as any user: http://<feature>.localhost:3000/__sclaude/users`);
otherwise `Open it at` the feature's address (`http://<feature>.localhost:3000`
through the proxy, `http://localhost:<port>` without it). The feature's menu
shows it beside the dev server's state.

A port found held by a process from another directory is not ours to take back:
the feature moves to another port and says so, rather than offering to kill
somebody else's server. "Another directory" is one outside the tree: a server
working in a directory below it (a monorepo's dev command runs it from a
package, `pnpm --filter`, `npm --prefix`) is the tree's own, kept, stopped and
restarted like one started at the root — except below the tree's `.sclaude/`,
which holds sclaude's files, not the product, and inside another checkout
nested in the tree, such as an agent's worktree or a repository with its
own git directory; a submodule is the tree's own, as git itself answers
(`dev_in_tree`, `dev_other_checkout`). keepawake finds such a server's log in the nearest
directory above it that holds one, with the same two exceptions.

A server sclaude started for the tree that still listens on a port the tree no
longer records — the feature moved while it ran — is stopped before the next
start (`ensure_dev`): a framework with one dev server a directory refuses
every start while it runs, and the proxy answers 503 at the recorded port. It
is known by the `SCLAUDE_DEV_TREE` the start gave it, so a server a session runs
in the tree for its own tests is left alone, and so is one started for the port
recorded now (its `PORT`): a part of a start still compiling.

**Every feature on the local database has a Supabase of its own.** Two features
on one local stack see each other's schema — a migration written in one lands
under the other — and a `db reset` in one wipes the other's data. So when a
feature's environment is the project's local one, `ensure_dev` first starts a
stack for it alone: its own `project_id` (Docker names containers and volumes
after it — the project's id and the feature's label, kept to the 40
characters the Supabase CLI keeps, a longer one cut short and ending in a hash,
and recorded in the state as `db.project_id`), its own block of ten ports from 55000, only the containers the
project needs. On WSL a block is also clear of the ranges Windows keeps
(`netsh int ipv4 show excludedportrange protocol=tcp`): Docker Desktop cannot
publish a port there, though nothing listens on it, and WinNAT can reserve most
of 55000-55990 at boot. A recorded block that Windows has come to keep since is
given up for another — a stack still running on the old block is stopped, its
data kept, and started on the new one, or the feature would be pointed at ports
nobody listens on; one the stop cannot move falls back to the shared database
with a warning — and a start Docker refuses for its ports says so, rather
than failing the same way at every step. For a typical web app that is a handful of containers and a
few hundred MB, up in under a minute the first time. It is filled once: with a copy of the main local
database's data when the project sets `copyFromMain` and the main stack is up —
the same rows under the same ids, so whatever the project keeps outside the
database under those ids is already there — and with the project's seed
otherwise (a reset of it goes through `sclaude dev --rebuild-db`, which fills it
again the same way).

The copy goes into main's schema, not the feature's. A migration that inserts
reference rows with generated ids gives them different ids in every stack, so
main's rows that point at them, loaded over the feature's own, pointed at
nothing — and a later migration that put a foreign key back failed on them.
So the feature's stack is set back to the main database's last migration
(`db reset --version`), public's tables are emptied, main's rows go in, and
the feature's own migrations then apply over them, as they will over
production's. Where the two cannot be made one schema — the main database has
a migration the tree lacks — the copy goes over the feature's schema as
before (`db_copy_main`).

The main local database is the source, so it is kept on main's migrations:
`db_main_up` applies the ones on `origin/main` that it lacks, from a workdir of
main's own (whatever the main checkout has checked out), at the end of every
cycle and before every copy. It is quiet when nothing is pending, leaves a
stopped stack stopped, and only warns when the migrations do not apply — the
main stack is the developer's, and sclaude does not rebuild it. Its log is
`.sclaude/local/db-main.log` in the main checkout.

The stack runs from `.sclaude/local/feature/supabase/`: a rewritten copy of the tree's
`supabase/config.toml` — the tracked one is never touched, or the ports would
ride into a commit — and symlinks for everything else, so the migrations the
feature writes are the ones its stack applies. Pending migrations, the
feature's and main's after a sync, are applied on every start. One applied
already and changed since — edited in a review's fix, or gone, folded into
another — is one `migration up` never runs again, so before applying them
sclaude compares the SQL the stack keeps for each applied migration
(`supabase_migrations.schema_migrations`, spacing and semicolons aside) with
its file (`db_stale`). A stack that differs is reset and filled again, as by
`sclaude dev --rebuild-db`, and the line says which migrations it was for.

`.sclaude/local/feature/db.env` points the feature at it, and every process sclaude starts
there sources it — the dev server, the local regression, the claude session
of a step, and the friction review and the retrospective, which may fix the
product on its branch and check the fix.
It carries `SUPABASE_WORKDIR`, so the database CLI typed in the session
reaches this feature's database and no other. A plain `db reset` of it is
refused (`supabase-own-reset`): it would empty the database for good, since
the fill runs once, and the refusal sends the session to `sclaude dev
--rebuild-db`, the same reset followed by the same fill. A hook refuses
`--workdir` pointing anywhere else — in a call, or a heredoc a shell may run,
not in one that `cat` or `tee` only writes to a file. The project decides the rest in
`.sclaude/config.json` under `database.local` (see `sclaude/config.example.json`), and
its own dotenv loading must let an exported value win over its environment
link (`envLink`, `.env.local` unless named).

**Nothing runs that nobody uses.** `sclaude-proxy` starts a stopped feature on
the first request for it — a page says it is starting and reloads until the
feature answers, under a minute with its database — and stops one nobody has
opened for half an hour (`SCLAUDE_DEV_IDLE`), its database with it, data
kept. It never stops a feature while anything is working in its tree: a claude
session, a regression, a shell. The start goes through `sclaude dev
--no-browser` and the stop through `sclaude dev --stop`, so the proxy decides
only when; the PATH they need — nvm's node among it, which systemd does not
have — is the one sclaude last ran with, left in the registry; with a plain
dev command (one program, no shell syntax), only a PATH that command is found
on is left there, so a start from a process without it keeps the last good
one. A start that
fails shows its log and waits for "Try again" rather than looping. The local
regression brings the feature up itself before its parts run.

The stack is removed with its data when the feature is merged or abandoned,
after the project's `teardown` — for example, deleting from object storage
what the feature's people uploaded and the main database does not reference; it is told
when the stack was filled (`SCLAUDE_DB_FILLED`), and asks the main database
itself which of the stack's rows are its own — sclaude knows nothing of what a
row is. What a teardown cannot tell is the feature's own — anything older than
the stack's last fill — is left for the project's `sweep`, which sclaude runs
in the main checkout when it starts with no feature in progress, and when
`sclaude done` has just removed the last one: the main
database is then the only one left, so what it does not use is nobody's. A
removal that could not take a feature's stack away (Docker down, a stop that
failed) writes its project_id down in `.sclaude/local/stacks-left`, and the
sweep holds off while a line is there, naming it, until the person removes
the stack and the line. It runs five minutes at most. Its last line is shown,
everything goes to `.sclaude/local/sweep.log`, and one that refuses leaves
things as they were.
The main repository keeps its own stack, and a feature on the shared cloud
project has none. With Docker down sclaude starts it — Docker Desktop from WSL,
or `docker.service` where sudo needs no password — and waits up to
`SCLAUDE_DOCKER_WAIT` seconds (120); `SCLAUDE_DOCKER_DESKTOP` names the
launcher when it is somewhere unusual. A start that fails is not retried for
ten minutes. A stack whose start exits with an error — as it does when started
again while its containers are still coming up — is given up to
`SCLAUDE_DB_WAIT` seconds (120) to answer `status` before it counts as down:
the shared database it would fall back to lacks the feature's own migrations.
Only when Docker or the stack stays down does the feature fall back to the
shared local database, and it says so. `SCLAUDE_DOCKER_START=off` starts
nothing.

## Branches

**The branches are sorted out at every launch** — in the menu and in
`sclaude status`, before choosing what to do. Deletion is offered only for what
has nothing left to hold: a branch with a merged PR, a branch whose remote
copy is gone (GitHub removes it after the merge), and a branch whose tip has
the very content of a commit on main — a squash-merged pull request opened
from a branch of another name, such as a contributor's fork fetched here
under a name of its own, which the branch's name alone does not find. Everything else is shown as a
list with no offer — unpushed commits, a PR closed without a merge, a feature
with a live worktree, and every branch of one built in parts, its own included
while the worktree is on a part's. While any worktree is missing (deleted, or
on a drive not mounted), an empty branch with no pull request is kept too: its
feature's state, which would say whose it is, cannot be read. A worktree opened by hand (no `.sclaude/local` in it)
is the exception: once main holds everything its branch carries through a
merged PR, a clean one is offered for deletion with its branch, the worktree
removed first, its ignored files (build caches, copied `.env` files) with it;
one with uncommitted changes, or one a process works in, is listed as such.
A worktree that is not there (deleted by hand, or on a drive not mounted) is
listed and never offered, since it may only be unmounted; once it is gone
for good, `git worktree remove <path>` drops it and the branch is offered. A `fetch --prune` is done before the sorting, otherwise the
local `origin/*` outlives branches that have long been gone and the check lies.

## A feature built in parts

A feature too big to build and show in one go is split at step 1, at the
person's word, into parts built one by one, and stays one issue, one plan,
one pull request and one QA (`sclaude/lib/tree/parts.sh`,
`sclaude/lib/cycle/plan_parts.py`). The parts are for building and showing:
each is shown as soon as it is built, and the person accepts the whole once.
The review reads the finished feature, cut into blocks of its own (below,
"Review blocks"): the parts' lines were drawn before the code, and the same
central files run through all of them. (Until 2026-11 each part had a pull
request of its own into the feature's branch, reviewed and merged there one
by one — a part's review then saw its neighbours as they were before the
later parts, and the later parts lagged behind what its review decided;
before that, each part was built, reviewed and merged in turn inside step 2;
before that, the later parts were filed as issues.)

**The plan is the record.** `## Parts` with a `### Part <n> — <title>` per part,
numbered from 1, and `[part <n>]` after a criterion's identifier
(`plan_parts.py list`, `criterion_part`). One part alone, parts out of order,
or the section inside a fence is no split. `parts_capture` puts the count, the
titles and the common branch into the state (`parts.*`) when `run_step`
enters step 2 of a feature with no pull request yet — so a plan split after
step 2 began is taken up too, and a feature further on is never split under
it — and again on a replan while part 1 is being built. Such a replan that no
longer splits the feature undoes it (`parts_uncapture`): part 1's branch is
fast-forwarded back into the feature's branch. A conversation opened for part
1 (`parts.1.session`, `parts_opened`) gives way to a new one for the whole
feature; one that was the whole feature's before the split carries on. The
gate comes off either way: a part's marker is no word on the whole. While
step 2's session is open elsewhere, nothing is undone.

**Three phases, told apart by the state.** `parts_building` — `parts.built`
not yet true: step 2, one part at a time (`parts.current`). `parts_whole` —
built, `parts.accepted` not yet true: step 2 once more, over the whole.
`parts_joining` — accepted, `parts.done` not yet true: the parts become one
branch (`parts_join`). `parts.done`: the feature is one like any other. The
sessions and gates are the ones every feature has; `step_label` and
`position` name the part while it is built (`2/7 development · part 2/3`,
the `p_*` places of the map's "A feature built in parts"). `branch` names the
branch at work — the part's, `<umbrella>-<n>` — and `parts.umbrella` the
feature's.

**Building** (`parts_enter`, before a part's session): the part's branch made
off the part before it (part 1 off the common branch, which stays where it
left main), or switched to. Work made on the common branch before the split
becomes part 1, and the common branch goes back to where it left main — only
while GitHub does not have it past that point. Never over uncommitted work or
a merge under way. Main is not merged into a part (`sync_branch` is skipped)
until the parts are joined: main there would read as the part's work in its
demo and in the review's cut. A part's step 2 (`<if:in-parts>` in `code.md`) has
its diff read by a fresh subagent before it closes — design the next parts
build on, bugs the tests miss, a criterion not met — and fixes what it agrees
with, up to three rounds; a request the person makes goes where the session
puts it, now or into a later part of the plan. It asks nobody whether it
works and ends on its marker (`<if:part-alone>`), unless `partAccept` is
`each` (`project_part_accept`): then its demo and the Accept question, as any
step 2 (`<if:asks-accept>`). The marker sets `steps.code.gate` as the session
ends, with who took the work in `accept_by` (`code_taken`), once the part has a commit of its own (`parts_committed`); without it —
`/exit`, or nothing committed — `after_step` asks whether to take the part as
built. A marker is no Accept: a gate it set is asked about too once
`partAccept` has become `each`, and a no, or a remark typed after no answer,
takes the gate off. Its no-change end is skipped. When its
regression is green, `after_step` hands over to `parts_built`: the step's
record kept under `parts.<n>.steps`, step 2 afresh for the next part — or,
after the last, `parts.built` and step 2 on the last part's branch.

**The part's demo** (`demo_part` in `ship/demo.sh`), between a part and the
next, in the same tree so that it plays the part's own code — once the state
has moved on to the next part, so that a recording cut off leaves that part
to start, its run named as part N's by `SCLAUDE_ABOUT_PART` (`session_runs`)
and in the issue's sessions table and on the map as `part demo · part N`
(its run's `about`, `demo_name` in `core/state_file.py`): a headless
session with the sdemo skill, as `demo_refresh` starts one (`demo_session`),
records what the part added — a delta with `SCLAUDE_DEMO_PART` and
`SCLAUDE_DEMO_BASE` (where the part began), which `demo.py` keeps in the
history as the entry's `part` — held, then published to the feature's topic
(`🧩 Part N`) and printed with the feature's demo page — said to be in the
topic only when its messages came back (`demo_refresh.py sent`, from the
history's `messages`; otherwise the reason publish kept there, `unsent`), its progress said
as it records (`demo_progress`, which names it by the part); the history gets
a `parts demo` row. On the map it is told in the gate's words (`p_built`), as
the other recordings are in the blocks they happen in. Not after the last
part, with `demo: off`, or with `partAccept: each`, whose part sessions show
their own. The next part's session is told remarks on it may come
(`<if:part-alone>`), and the whole's (`<if:parts-built>`, `<if:demo>`) writes
the full demo from `demo.py parts`, the parts' scripts.

**The whole** (`<if:parts-built>`): the feature checked as one, the demo,
Accept; its fixes are commits on the last part's branch. On Accept,
`after_step` sets `parts.accepted` and joins the parts.

**Joining** (`parts_join`): the parts are stacked, so the last part's branch
carries them all, and the feature's branch is moved to it — the tree with
it — and step 3 opens the feature's one pull request (`<if:parts-done>` in
`pr.md`, listing the parts). Each part's commits are kept first as
`parts.<n>.range`, `<from>..<tip>`: the review's cut reads which part changed
what. Where the feature's branch took commits since the parts left it — main
synced there — it is merged into the last part (`parts_merge_in`: a plain
merge, else the sync session with `SYNC_FROM` the feature's branch). A run cut off
half-way finds `parts_joining` true and comes back (`run_step`). `sclaude
done` deletes the parts' branches with the feature's (`parts_branches`).

**Ending early** (`cmd_parts <slug> stop`, `sclaude parts <name> stop`): only
while the parts are built, with at least one part built. `parts.dropped` names
the first part left out (the count stays the plan's; `parts_last` is the one
before it, and the join takes it as the last); the tree goes onto
the last part kept, and step 2 checks the whole there; its session
(`<if:parts-dropped>` in `code.md`) strikes the left-out criteria, files them
as an issue and takes them off the issue's list. Once the whole is accepted,
leaving a part out is a replan's.

**The history names the part.** For a feature built in parts every row
`history_add` and `session_runs` write carries `part` — the part's number
while it is built, `whole` while the whole is checked and after the parts
are joined — with `part_branch` while a part is at work (`parts_about`,
`state_file.part_about`), and each new entry of `steps.<step>.runs` its
`part`; the played history (`_part_of`, `_parts_way`) and the costs place a
row by it: each part one pass of the parts map, the whole and the join on the
last part's pass; the feature's pull request and review on the detailed map.

## Review blocks

A pull request too big for one review is read in blocks
(`sclaude/lib/review/review_blocks.sh`, `review_blocks.py`). Past a few
thousand changed lines a review pass reads part of the diff and calls the rest
clean — one of ~9,700 lines was covered a third — so step 4 cuts such a pull
request once, as it starts, and reads the blocks one after another. It is
about size, not parts: a big feature built in one go is cut too, and a split
one whose diff is small is read whole.

**The cut** (`blocks_ensure`, from the review gate before the mode is
decided): nothing while `blocks.total` is set (0 when the pull request is
read whole) or the project has no review; read whole at or under
`reviewBlocks.from` changed lines (5000; `size` in `review_blocks.py`, which
leaves generated files out — lock files, snapshots, files marked
`@generated`). Past it a headless, read-only session (`blocks_cut_session`,
the review's model) is handed the changed files, their sizes, whether a tool
wrote them and which parts changed them, and the plan, and answers with the
cut's JSON (`take` reads it from around a fence): each block a group of the
plan's criteria with the files that carry them — by behaviour, not by layer,
since a rule's bugs are where the database, the server and the screen meet;
tests with their code; manuals last; `rules` for criteria every behaviour
follows (permissions, errors, notifications); the foundation — the data
model and its rules, the shared files, the files that build the `rules`, the
most important behaviour — leaning into the first blocks, with the behaviour
that rests most directly on it rather than as a block of one layer; a
leaning, not a law, since a fix there reaches every block and the later ones then read on
code already reviewed. `validate` checks every changed
file in exactly one block, every criterion in one block or rule, no block
past `reviewBlocks.size` changed lines (3000) unless it is one file; a second
try is told what the first got wrong. Two refusals fall back to `draft`, the
parts as blocks — each file owned by the part whose range changed most of it,
each criterion by its tag — and, for a feature not built in parts, to a single
read. Fewer than two blocks is a single read. The cut is
`review-blocks.json`; the state keeps `blocks.total` (the blocks and the
seams) and `blocks.current`. The person is told the blocks in
the topic and the terminal, and the review does not wait for them. The pull
request takes the `no-review` label (`blocks.label_before` keeps whether
GitHub said it carried one already: the seams leave on only a label that
plainly was there — one nobody could tell about comes off, a review too many
being better than none): while `review-blocks.json` is there
`project_review_mode` and `review_mode` in `pr_context.py` answer `local` over
a GitHub answer, as a review in Actions reads the whole and cannot be held
to a block — and, under `github` or under `github-local` with no move here
(a move for Actions minutes or a runner keeps its own rule), `in_blocks` and
`project_review_in_blocks` keep the project's CI in the verdict, as for a
review moved here for Claude's limit. `blocks.pr` names the first pull request
seen since the node was emptied, decided or not: it owns the cut, and another one — after a merged one was reopened — empties
the node, the cut on disk with it, and is decided afresh.

**A block's first read** (`local_review_run`, `blocks_scope`): its criteria
quoted from the plan, the rules, its own files to read whole at HEAD with
`git diff <base>..<head> -- <files>`, its contracts, and the other blocks by
name — opened only to follow its criteria end to end or check a contract. A
changed file no block owns (a fix of an earlier block added it) goes to the
block read now. The journal tags every run with `block` and `read`
(`SCLAUDE_REVIEW_BLOCK`, `SCLAUDE_REVIEW_READ`, `tag` in `local_review.py`):
`first` asks whether the block's first read is still to come, `round` and
`cached` count the block's runs, and `since` stays the pull request's last
head. **Its rounds** read the new commits across the whole pull request, with
the closed blocks' files they touched and the criteria each answers for
(`blocks_touched`): a fix made for one block may break another's rule, and
the diff alone does not say which. A block whose own files, with those no
block owns, changed by `reviewBlocks.size` lines or more since its last whole
read (`whole` in `local_review.py` names that head, `stale` in
`review_blocks.py` counts, generated files left out) — a rework at the
person's word, a large fix — is read whole again on the next pass, so that no
line of it is left to a diff too long to read well.

**A block outgrows its cut**: its fixes add files, which its whole read takes,
or a rework adds code, until a pass cannot read it whole in earnest. Before a
whole read — a block's first, or a stale block's again, not a capped first
read followed up on its head — a block past `reviewBlocks.size` changed lines,
with the files no block owns, and more than one file (`outgrown`) is split
(`blocks_split`, from `local_review_run`): a session like the cut's, given the
block alone (`brief`: its criteria, its files now, its contracts), answers
with its parts in the cut's shape, and `split` checks them — every file and
criterion of the block in exactly one part, two parts or more, none past the
size but a single file — a second try told the faults, and failing that the
block is read as it is, and — once an answer was judged and did not hold —
not split again on that head (`tried`: a pass retried by itself would pay
for the sessions each time); a session that failed, or a crash of the check
(said as such, its trace in the log), judged nothing and marks nothing — a
passing failure does not leave the block unsplit for the head, at the price
of a retry paying again. A part may not own only files no longer changed. Its files the pull request no longer changes are offered too, each
to go with its behaviour. The prompt names a block by its id; the menu, the
close question and the topic by its place of the total, with its id before
it once a split moved the places (`blocks_label`: "block 2/5", "block 3 (4/5)",
and the last place "the seams (5/5)"). The seams have no id: the journal
names their pass by its place, `blocks.total`, and `journal_runs` in
`review_report.py` — the one grouping the report and the review map read —
calls it `seams` there ("seams.1", "Seams · round 1"). The parts take its place, `blocks.total` grows, and
the read goes to the first part. A block keeps its `id` for good (its place
until a split first moved the places), and the journal and the history name
it by that, so old rounds stay the old block's: the parts of `1` are `1a`,
`1b`, of `1a` `1a1`, `1a2`, and the blocks after keep theirs. The cut as it
stood is kept in `earlier`, which the review's map plays: played back, the
columns are grouped by the cut of that moment, and a dashed line across the
map at the first round after a split names the block and its parts; a click
on it opens a card of what happened — when, the block as it was, and each
part with its files and criteria (`earlier` keeps the criteria too). A split costs what a cut does,
under a dollar; the whole read it comes before was to be paid anyway.

**Closing a block** (`blocks_next`, from `after_step`): a block changed past
`reviewBlocks.size` lines since its last whole read (`blocks_stale`, the
branch's own commits only, merges left out) is not closed before it is read
whole: its next pass reads it whole (`local_review_run`, past the cache of a
head already read as a diff), and the gate runs a pass before every close
of a review read here; `local_review_done` answers "not done" meanwhile, so
that pass is reported like any. With the search ended the pass only checks
the fixes, and a block closing still stale — the search ended, or the head
let go unreviewed — says in the terminal and the topic that its change was
not read whole. A review step that
closed with nothing open closes the block instead while it is not the last —
the head kept in the cut's `closed`, step 4's record begun again with its
conversations kept and the old one under `blocks.<k>`, so the block's rounds,
its `[s]` and the `[g]` ceiling count afresh — and step 4 runs again on the
next block. The last block is **the seams** (`seams` in `review_blocks.py`):
the behaviours together, what changed in each closed block's files since it
closed, the rules across the feature, the criteria against the whole. After
it the cut is taken off — the review goes back to where the project runs it,
for a return from QA, the `no-review` label off again where that is GitHub —
and step 4 closes as any other.
`step_label` says `4/7 review · block 2/5`; `review.md` tells the fixing
session which block it is in (`<if:in-blocks>`, `<block>`, `<blocks>`,
`<block-title>`).

## Preview and production

Once step 4 has closed, sclaude goes on by itself (`remind_prod` in
`deploy.sh`), in the order "The end of the cycle" explains.

**The preview is not asked about.** It is what QA looks at, and nothing after it
can happen without one, so sclaude deploys it (`preview_ship`), up to
`PREVIEW_TRIES` (three) times on a failure, and runs the preview regression
against it. What a deployed stage's regression runs is the project's
`previewRegression` and `prodRegression` (`project_stage_regression`):
`project_regression_parts` gives the stage's own list for `full`, the
`regression.smoke` list for `smoke` — the full list where the product declares
none (`project_smoke_declared`), said in the run's heading — and nothing for
`none`, which is the path a stage with no list already takes: no gate, and the
map drops the suite (`setting` in `process_config.py` reads the same). A part named
`smoke` gets what `e2e` gets against a deployment in `regression_command`. A deploy that still fails is the stage's red in the regression
gate: the fixing session a red run gets, told which command failed
(`SCLAUDE_BLOCK_AT`, since the block's output stays in the terminal), the
migrations and the deploy again on its fix, the same two attempts and the
question after them. A tree already deployed and green is not deployed again; `sclaude
preview <name>` and the menu's "Deploy a preview" still do it on purpose.
Such a skipped preview still records the demo for QA again (`demo_refresh`)
when the last try failed or the code moved past it; a demo that is current
costs one `demo.py stale`.

The preview is deployed **from the main repository with a path to the
worktree**, the equivalent of:

```bash
cd ~/myapp
vercel ~/myapp-<feature> --project <name>
```

The link to the Vercel project lives in the main repository's `.vercel/`, and
the worktree has none — a `vercel` launched from there would create a **new
project** instead of deploying to the existing one (verified; the spare project
had to be deleted by hand).

**Production is asked about** ("Ship to production?"), after the merge, unless
the project's `ship` says otherwise (`project_ship_mode` in `project.sh`):
`auto` runs the block with an empty prompt, as the preview's, but only in
place of the plain question — "Ship to production anyway?", where QA or a
check was passed over, is still asked (a merge after QA accepted the very
preview still deployed is not passed over, even where the preview runs no
suite: `qa_accepted_now` in `qa.sh`), and so is "Ship to production, with
what rides along?" where `prod_riders` finds other features' code between
production and main, and "Ship to production? What rides along cannot be
told." where what production serves cannot be told, the plain question after
waiting for a release that did not end green, and "Ship without it?" where the
line for production cannot be reached; `off` reaches no block, records no
rollback, and closes the issue with `issue_close_done … shipoff` before the
epilogue and the clean-up, as after a "no". No answer at all is not a "no":
nothing is closed or cleaned up, the issue hears of the merge, the feature
stays on the question (`prod_pass.shipping`), and the next run asks it again.
On a
"yes" sclaude runs it itself: the product's production deploy (`deploy.prod`,
`vercel --prod` where the product is on Vercel; with neither, production is
never offered, as with `off`) from the main repository, and if
the branch added migrations, the project's promote command first — whether one
is needed sclaude determines by whether the branch touches the migrations
directory, asked after the merge of the branch and of the merged pull request's
files on GitHub: a merge commit leaves the branch nothing to compare with main.
GitHub silent, it promotes: what is applied already is not applied again. The chain breaks off at the first error, so that a promote that did
not go through does not drag a deploy along with it. Each command but a `cd`
is shown short — its first lines, every line that says something failed, and
its last — and written whole to `.sclaude/local/feature/logs/ship/`, whose path
the screen names (`block_quiet.py`): a pull's diffstat and a push hook's checks
once filled the screen around the one line that mattered. With a terminal
here the command runs on a terminal of its own, which the keys typed reach, so
one that asks only on a terminal still asks; with none it is piped, as before,
and reads the input sclaude was given. A line it leaves without its newline,
a question, is shown at once. The production
regression follows, and a red one rolls production back (see "Production rollback").
Before it, a deploy that worked is checked to be what production serves: after
a rollback Vercel moves the domain to no new deployment until a promote, and
the suite would test the old release (`prod_not_live` in `rollback.sh`). The
CLI's `Aliased` line in the ship's log settles it without a call; without it
production's host is asked and its commit compared with main's head. Serving
another, the pass stops before the suite, records nothing as shipped and
prints the `vercel promote` line; the next run offers the ship again. What
cannot be told goes on, and a product with `secrets.via` is not checked: its
vault's `deploy-prod` promotes when the line is missing.
A ship that fails is looked into at once, time being dear there: production
keeps the release it had — a deploy switches it whole — but when the
promote began, the old code may stand on the new migrations, so production's
suite runs against it first. Then a fixing session opens, told which command
failed and, when it is red, what production's suite says. A fix in the code
goes the way a red production's does: step 4 reopened, a new pull request from
the same branch, the whole way round. A cause outside the code — Vercel's
login, the network — it writes down, and the next run offers the ship again.

## Step 5: the sync with main

A reviewed branch whose pull request conflicted with main used to go on to the
preview, to QA and to the merge as if nothing were wrong, and then wait: the
merge offer said "it conflicts with main — resolve them and push", and the
merge wait asked GitHub every half minute, for hours, about a merge nobody
could make. The conflict is known long before that, and for nothing:
`git merge-tree --write-tree` merges in memory and names the files, with no
session and no GitHub call (`merge_conflicts` in `sclaude/lib/tree/sync.sh`).

So `remind_prod` asks it at three points:

- **before the preview** — QA should look at the code that will merge, not at
  the branch alone;
- **after QA's yes, before the pull request is handed over** — main moves
  while QA works, and a hand-off taken back a moment later would flip the
  board, the pull request and its summary for nothing;
- **while the merge is waited for**, every `SYNC_POLL` seconds (two minutes),
  since the wait is a fetch — of an open pull request only: a merged one has
  its branch deleted on GitHub, and the stale ref left here could conflict
  with the main its merge moved.

The branch asked about is origin's tip, which is what the pull request
merges, and also the tree's own commits when origin lacks them: whoever
merges main here merges those too. A merge under way in the tree — a sync
broken off mid-way, or one by hand — is never clean, whatever origin's tip
says: its files may hold conflict markers, and the preview would deploy them.
Its unmerged files are the conflict, and the session finishes it.

A conflict opens the sync session, `5-sync/<slug>` (`5-sync(2)` for a second
one): the review step's rules, sonnet at medium effort (`SYNC_MODEL` in
`sync.sh`, a narrower job than a review round's), the prompt
`sclaude/prompts/sync.md`.
It merges `origin/main` into the branch — a merge, never a rebase: the branch is
under review, and a force push is refused anyway — resolves each conflict
keeping both sides' intent, checks the result as the project's `CLAUDE.md`
says, and pushes. sclaude then checks for itself that no merge is under way,
the tree is clean, the branch merges cleanly with main and is pushed. Only then
does the run go on: from before the preview it simply continues, and the
changed tree is deployed; from after QA, or from the wait, it starts over, so
the preview, its regression and QA (`qa_retest`) see the new code. QA is not
asked again when the branch's own product is what they passed
(`qa_product_same`): each commit's change against the main it stands on, less
the paths that are not the product (`NO_DEPLOY`: `.sclaude`, `docs`, `.github`,
`.githooks`, `*.md`), compared as text — bytes, whitespace and binaries
included, renames found, only line numbers and blob ids dropped. Main's edits
to lines the branch does not touch leave the yes standing; a change of the
function header above the branch's lines does not, nor anything that cannot be
read: in doubt, QA looks again. A session
that ends otherwise stops the run, and the feature shows `5/7 sync` in the menu
until `sclaude <feature>` finishes it; its conversation is resumed then. On
the maps such a sync stands still on the block it ran ahead of: its S drawn
in the colour of a wait on you (`stalled` in `process_position.py`), the command in its
note — while the pull request is open; merged or closed, there is nothing left
to sync.

Like a step's session, the sync writes what got in its way into the friction
log (`<include:friction>` in `sync.md`), and once its end is recorded a
friction review follows, keyed by its run (`sync-2`), its row in the issue
naming it. Not finished, that review holds the run as a step's does.

A pull request already handed over for the merge goes back to a draft
whenever origin's branch moved during a sync (`sync_gate`), even one that
stopped short after its push: origin then has code no preview and no QA has
seen. The hand-off is taken back the same way `qa_retest` takes it back
(`pr_unhandoff` in `qa.sh`), from the run, from the menu's sync and from a
step's start.

One kind of conflict needs no session. The deferred logs
(`.sclaude/*/deferred/*.tsv`) are rows that both sides append to — a feature's
friction reviews on its branch, `deferred_to_main` on main — and their merge
is the rows of both. When they are the only files in conflict, sclaude merges
main in itself, with main's rows first and then the rows the branch added
since the two parted (against the merge base), less those main added since
then, and pushes (`sync_deferred`). Against the base, not the branch's whole
copy: rows the branch took from main at an earlier merge and main has since
removed — the monthly review removes what it decided — would otherwise come
back. Less main's additions, not all of main's copy: `deferred_to_main` sends
a branch's rows to main, and they come once, but a row the branch repeats on
purpose stays repeated. `deferred_to_main` works against `<from>` the same
way: it applies to main's copy what the range did since — the rows added
appended, the rows taken out (a review settling them, a file deleted)
removed — so main can lose rows to a branch as well as gain them. The menu's line about such a merge says so, rather
than naming a session.

The sync runs the same way at a step's start and from the menu
(`sync_offer`), and neither asks, even when a session resolves the
conflicts: the branch has to merge with main before its preview and its merge
whatever is answered, so a "no" only put the same session off. `sync_gate` holds origin's branch against the head the
hand-off was made on (`handoff` in the state): commits it lacks — the sync's,
or ones that came by other hands, a push from another machine, GitHub's
"Update branch" — are unchecked code, and the hand-off goes back for them,
said in those words. A ref here that only lags behind that head is not.

The menu's own "Sync with main" (`cmd_sync`), there at every step, uses the
same check: its line says how many files would conflict, and choosing it for a
merge that would conflict goes to the sync rather than leaving the tree
half-merged for the person to untangle — from a phone they could not. A plain
merge from either that stops anyway is backed out (`sync_plain_merge`). The merge with main
a step makes at its start (`sync_branch`) goes the same way, and asks
nothing: it once asked, a "no" was remembered for that state of main, and all
it bought was the same merge later, before the preview, after step 3 and the
review had worked on a branch that was not what merges; a plain merge there
that was backed out leaves the step to open on the branch as it stood. Before step 3 the
branch may not be on origin yet; the session then leaves it local, and the
prompt says nothing of a pull request or of QA.

A branch origin has never seen is put on top of main before every local
regression, with no question (`sync_unpublished`): rebased when it rebases
cleanly over a clean tree, left as it is otherwise. Main moving during step 2
once made the suite fail on the branch's older copy of a file main had changed,
and a fixing session was opened only to rebase. A pushed branch is not
rewritten; its merge with main stays the question above.

**Production is taken in turns** (`turns.sh`, `turn_ref.py`), by every
developer's sclaude. The line is one ref of the product's repository,
`refs/sclaude/turns/production`: a commit with no parent and no files whose
message is the line as JSON. Every change is a push that names the commit it
replaces (`--force-with-lease`), so of two at once one is refused and reads
again. It is no branch: no workflow of GitHub Actions ran for such a ref when
tried on 2027-01-02, and a clone does not fetch it. A lock in the database would
have needed production's keys on every machine.

A process of its own keeps the entry (`turn_ref.py keep`) and is the only one
that pushes for it. It raises a count every minute; an entry that stood still
for ten, by the clock of whoever watches, is taken out, so no two clocks are
compared. When its sclaude is gone it takes the entry out itself; were it killed
too, another sclaude of the same clone does so after about a minute.

`prod_turn_see` notes how many releases the line has counted and where main
stands, before anything a ship rests on is read. `run_block` takes the turn
right after the yes (`SCLAUDE_BLOCK_READY`, `prod_block_ready`), so a question
never holds it. Either of them moved since — during the wait, or overnight while
the question stood — gives the turn back and ends the block with 4 before its
first command, and `remind_prod` runs again, holding nothing. So a turn held
means the facts are fresh. The yes goes along (as arguments, for the next pass
alone, with the riders it was given for) and stands when the release before
ended green and no new rider is found; a feature just rolled back is on main and
would ride along. Where riders are not looked at (production not on Vercel) it is
asked again. The turn is given up at each way out: a green suite, or a product
that declares none, is the only end counted as green; then a rollback confirmed,
a failed ship before its fixing session. `sclaude rollback` and `sclaude
regression <name> prod` take the turn too, before they read anything. Only a turn put to use
(`prod_turn_used`: a ship's, and a rollback's once it begins) counts as a
release; a suite by hand or a rollback cancelled, with Ctrl-C too, does not. A machine that lost its turn (`prod_turn_lost`)
stops before the block's next command, does not roll back, and runs no down SQL;
a deploy already
under way when it fell asleep is not stopped. Before all that, a main
tree that holds something while another feature of this clone is in the line may
be its promote: the turn is waited for and main looked at while it is held, so
what is there then is somebody's leftovers. An automatic rollback refuses
when production serves a later release, and one by hand names it.

Whether the turn is still held is asked of the repository. With no answer it
counts as held while the last sign of life is younger than eight minutes, since
nobody is taken out before ten, and as lost after that. The promote's record
(`SCLAUDE_BLOCK_RECORD`) goes to main all the same, whoever ships next; no other
command of the block runs. A machine is known by an id kept in its clone's
`.git/sclaude-machine`.

Only time spent looking counts towards the ten minutes: after an outage of the
repository everybody starts to look again, and nobody alive is taken out.

The preview database has a line of its own, `preview-database`:
`preview_apply_migrations` takes it alone, `regression_run` shared for a preview
suite that applies none, in a product that has migrations, and gives it up after
the suite. It is served in the
order of coming, so suites that overlap cannot keep a migration waiting. It is
taken before the machine's regression queue, never after, so the two cannot wait
for each other; a turn lost to a long sleep is taken again before the suite.
`regression_restart` gives it up before its `exec`, since the
new process has the same pid and knows nothing of it.

## Production rollback

**A red production regression rolls production back, before anything is fixed.**
Until now prod went through the same gate as local and preview, and that gate's
loop is run → fix → run: up to two sessions, minutes each, against a live broken
production. The label said production was broken and nothing did anything about
it.

So prod does not use the gate. It runs the suite itself, and on red the order is
reversed: `vercel rollback` first, to the deployment this feature displaced, then
the database as far as it honestly goes, then a check, then the record — and only
then does the cycle return to step 4, where the fixing session now runs against a
production that works.

Which deployment to go back to is **recorded before the ship**, not worked out
after. Afterwards the question is ambiguous and the answer would be a row's
position in a list; before, it is exactly whatever is serving production at that
moment — asked of the production address (`vercel inspect` on the protected
environment's `siteUrl`, `vercel_prod_current`), not read off the newest
production deployment, which after a rollback or a promote of an older one is
not what production serves. Where that cannot be told — no `siteUrl`, no
answer — nothing is recorded, and an earlier record goes. If the record is missing the rollback says so and names
`vercel ls --environment production` rather than guessing. It also says what else
leaves production with us — main takes several merges a day, so a rollback
routinely carries somebody else's work back out, and that is a thing to be told
before rather than discovered after.

**The schema is the half that cannot be made exact, and it is not pretended
otherwise.** Migrations are forward-only, a product may have no point-in-time recovery,
and the way back is a commented `-- down:` block: comments, not a mechanism —
nothing runs them, somebody reads them. Many migrations have no block at all.

`sclaude/lib/ship/down_blocks.py` reads those blocks and sorts them into four
verdicts, and the two interesting ones are what the file exists for:

| verdict | what it means |
|---|---|
| `runnable` | statements that can be executed as they stand |
| `destructive` | runnable, and it deletes rows somebody will miss |
| `prose` | it looks like SQL and is a note to a human |
| `absent` | no block at all — the loudest of the four |

`prose` is the one that matters. A real block read `drop view if exists
public.v;`, then — inside a comment — "...recreate from the previous schema
snapshot...", then two `grant` lines. Strip the
comments and what is left parses, runs, and leaves production without the view.
An ellipsis where statements should be, a function body in `$$` this reader
cannot split, an English sentence among the statements: any of them refuses the
whole block. The classifier is a heuristic over prose and is written to fail
towards refusing.

The table names every migration, `absent` included — a migration skipped in
silence is how a schema reaches a state nobody can describe. Only the fully
runnable set is offered, all of it or none, with the SQL shown first and the
default **N**: the code half's default is yes because a deploy is undone by
deploying again, and this half's is no because a `delete from` is undone by
nothing. Each reversed migration takes its row out of
`supabase_migrations.schema_migrations` with it — `supabase db push` put it
there, and a row left behind makes every future `db:promote` refuse. The
environment goes back to wherever the tree was whatever happens, including
halfway through a failure: a tree left pointing at production is a machine
whose next `npm run dev` talks to it.

Which migrations are ahead of the code is told by the two commits: those in the
release that shipped and not in the one production goes back to, so that a
rollback of a feature's second release leaves the first one its tables. Of them
only the feature's own are offered, by the record its ships keep; another
feature's that rode along stays applied and is named, in the incident too. With
a commit not known, the schema is left alone and that is said. Where the blocks cannot be run
the schema stays ahead of the code, and that is said in those words. One case overrides the "no question asked" rule: a migration
that *took something away* and will stay applied — another feature's, or the
feature's own when one of its blocks is prose or absent, since they are reversed
all or none. Then the previous build would meet a schema it was never written
for, and the rollback asks first.

**The check afterwards is a stage of its own, and deliberately not a green
light.** It runs the same suite against the same host, asking whether the release
we went back to is serving properly — never whether the feature is good. That
separation is structural rather than a convention: `regression.prod.status` goes
on describing the feature, so the gate's short-circuit cannot be tripped by it,
`regression_clear_mark` leaves `prod-regression-red` alone, and
`regression_red_label` mints nothing for it. Those three needed no editing when
the stage was added — each already ignores a stage it does not know — and all
three are pinned by tests, because widening any one would quietly turn
"production works again" into "the feature works".

**The incident goes on the feature's own issue, as a comment.** Not a new Bug
issue: `state.json` holds one `issue`, read in nine places, and the labels and
the status section go on the whole chain of parents that number walks — a second
issue has no parents, so the epic above would never learn production broke, and
the fix would be split across two `Closes #N` targets. A new comment each time
rather than an edit, unlike the rolling summary beside it: a rollback is an event
with a time, and a feature rolled back twice has two of them.

The comment says what failed, which deployment is serving now, what became of
each migration, whether the check passed — and that main still holds the commit
that broke this, so the next production deploy ships it again unless the fix
lands first.

**The fixing session is told all of it.** It gets the log of the run that caused
the rollback, which is not the one at the usual path: the check after the
rollback is a `regression_run`, which points `.sclaude/local/feature/regression.log` at
its own file, so by then that name describes the *previous release passing* —
plausible enough that nobody would question it. The failing run's file is
recorded first and the prompt points there; only production's fixing prompt
reads that record, which nothing clears. It is also told that the local suite is the check that
matters (production is not serving this branch, so a run against it says nothing
about the fix), that the fix goes the whole way round again — local suite, merge,
preview and its suite, then production — and to close the incident with a second
comment once production is green on the feature again.

By hand the same thing is `sclaude rollback <name>`, and it stands in the action
list once the feature has actually reached production. From `done`, with
production's suite red, it puts the cycle back on the review too
(`regression_rewind`), as the automatic one does: left on `done`, the next pass
asked to ship the same main again, and a "no" led to the clean-up of the tree
the fix was to be made in. With the suite green it sends nothing back and names
`sclaude return`; in development it leaves the round as it is.

**A production that carries the feature with its last regression not green holds
the cycle** (`prod_red_hold`, at the top of `remind_prod`): a rollback that
failed or was refused, a red with another release on top, a run that could not
start (`regression.prod.unrunnable`), a red run by hand. It once went by as
"unchanged, skipping" to the issue closed as shipped, the epilogue and the
clean-up. The hold ships, closes and rolls back nothing — what serves production
now, and whose it is, is not known to the pass — and names the way out that
fits: `sclaude regression <name> prod`, which runs production's suite (only of
a production that carries the feature) and on green clears the red and lifts
the hold — so does it when the project has no production suite
(`prodRegression: none`, or no list in a config that reads;
`project_prod_suite_declined`); the rollback, offered only where it is the person's to choose; or
`sclaude return <name>`, the fix forward from the review where a rollback
cannot happen, sent back as production's red sends it (`regression_rewind`), so
the review is handed the failure. A red production GitHub cannot attribute
(`prod_carries_feature` answers 2 when `gh` does not) stops the pass the same
way, and `return` with it, until GitHub answers: neither ships past it nor
takes it for a QA hand-back. Only a broken environment is recorded as one
that could not run: a project with no production suite or address has nothing
to hold on, and is not held after its ship; a red held from before the
suite was given up is lifted by `sclaude regression <name> prod`. The process map draws the hold where the cycle
first reaches it, off `Production tests passed?` beside the rollback, though every
later pass checks it first; the menu names it `steps done, production held`, and a
production regression still running `steps done, production regression running` (both
read through `position`). Sessions cannot do it:
`VERCEL_READS` in the hook is an allowlist and `rollback` is not in it, so it was
already refused — `rollback status` was added beside the other reads, because a
session looking at a red production has a reason to ask whether one is in flight.

`project inspect` is a read too, for a deploy that failed before any deployment
existed, but only with a project's name: with none it inspects the directory's
linked project, and in a tree with no link the CLI offers to link it.
`--help`, `-h` and `--version` print and stop before any subcommand runs, so
a call carrying one is let through whatever else it names.

## Hand-backs from QA

**Returning a feature to development is a transition, not a message.** Once the
preview regression is green the issue goes to `In QA` and a systemd timer takes
over: `sclaude-watch` polls the column every few minutes and changes nothing
itself — it looks and it tells, in the feature's topic (the watch keeps the
worktree for `sclaude-notify --in`). When the column leaves `In QA`, it collects what
was written since the watch began — on the issue, on the pull request, and on
the pull request's lines — and saves it **verbatim** beside the watch file.
Verbatim rather than summarised, because the session is answering a person, and
a paraphrase of a complaint is a poor thing to answer.

Acting on it is `sclaude`'s when the human comes back, and this is where the
mechanism used to stop half-finished. The finding was delivered and ignored:
the watch is armed from `remind_prod`, so a feature waiting on QA always sits at
`step: done` — and `cmd_resume` returned for a done feature *before* it read the
verdict. The one state the block existed for was the one state it could not be
reached in. The comments sat in their file, no session was opened to hand them
to, and the human was shown the production reminder as though nothing had been
said.

Now the verdict is read first, and `returned` puts the cycle back on step 4 in
the same worktree, with the complaint as the session's opening prompt. No
question is asked: QA moving an issue out of that column is a judgement already
made, and "back to the review?" would be asking whether they meant it — the same
reason a rolled-back production is not put to a vote.

The preview's verdict goes back with it, and only the preview's. Entering the
review step already clears the local stage and deliberately spares the deployed
ones, because "a preview verdict that is still true" is worth keeping — after a
hand-back that reasoning inverts, since the preview is exactly what QA looked at
and rejected. Left `passed`, the gate short-circuits on it and the fix returns
to QA without the deployment ever being checked again. Production's verdict is
left alone: if it shipped, that run was about a deployment the comment did not
concern.

Nothing moves the column back. It returns to `In QA` the ordinary way, when the
fix's own preview regression goes green — doing it "helpfully" here would be
fighting the board with the person who just moved it.

**The watch ends when QA's yes has been used.** Once QA accepted the preview
and the pull request is merged, `remind_prod` stops it (`watch_stop`), before
the issue is held open for the rest of the cycle. Left armed, the timer read
sclaude's own moves as QA's: the issue reopened after the merge — which a
board puts in its backlog — as a hand-back, "returned to development", and
its close at production as an acceptance still waiting for the merge. A
feature merged before QA answered keeps its watch: handing a merged feature
back is still QA's to do.

## Step 4: review rounds

**A regression's fix reaches the pull request before the review.** A fixing
session commits and is not told to push, and the review reads only what the
pull request carries: its threads hang on the pull request's lines. So
`run_step` pushes such commits (`regression_push_fix`) before the local
review of step 4's next session, as the step's close already did; four of
them once left the review saying it had not run, for a person to push.

**Who reviews is the project's choice** (`review` in `.sclaude/config.json`,
`project_review_setting`; where a feature's review runs now is
`project_review_mode`): the review workflow on GitHub (`github`), the same
with this machine as the backup when it cannot run (`github-local`), a review
on this machine (`local`: read-only `claude -p` passes, `local_review.sh`, before each
of step 4's sessions, posting their findings on the pull request), or none
(`off`). When the review left nothing — no finding, no comment, every check
green — step 4 opens no session at all and closes at once, saying which of
the three it was.

**A local pass's answer is taken only whole.** It is text — findings as
`### <path>:<line> — <title>` sections, a `RESOLVED: <id> — <how>` line for
each open thread the code no longer has and an `OPEN: <id> — <what is still
missing>` line for one fixed only in part — posted on that thread as a
`Still open:` reply, and handed to the next pass beside the thread with the
word to leave `OPEN` out while it still holds — then `FINDINGS: <n>` and the line
`REVIEW: complete` (`DONE`), written once the code-review skill and every
agent it started have finished; not `--json-schema` structured output, which
the forked skill takes for itself, its findings never reaching the session.
`record` refuses an answer with no count, a count its headings do not add up
to, no end line, or none of its findings taken by GitHub, each reason
starting `refused: ` (`REFUSED`). A refused pass — the first or a later one,
which runs because the one before found the cap — leaves the review not
done: its reason goes to the terminal, the feature's topic and the journal's
`spent` row (`refused`), which the review's report counts ("Answers
refused", by the reason's words, which carry no number), and the log, which
keeps every pass's stderr; every refused answer is kept in
`local-review-refused.md`. One rule for every refusal: the pass runs once
more at once, on the same head — a refused answer is most often an interim
one. Refused again, or its second try unable to start,
the head is not taken as reviewed: the capped pass before it keeps its
`more`, so a run on this head reads that range again (`since`, `first`;
a session that pushes first moves the head, and the rest of that range is
not read again), and the gate asks the person, or under `[g]` tries again
by itself.

**A pass over the commits since the last review reads every file they
changed.** It picks what it opens, and a fix's change to a file it passed
over would be read by no pass after it: the blocks after this one read
their own files. Once it answers, `local_review.py unread` lists the files
the branch's own commits changed in its range, still there at the head,
that none of its passes' conversations opened — read from their
transcripts, as the review map tells a file read (`seen_files`). When there
are any, the run is marked `more` (`owed`), as a capped one is, and one
short pass reads those files' changes alone, once per head; a run that
never gets to it reads the range again. A pass whose transcript is not on
this machine claims nothing.

**A review that cannot run on GitHub stops, or moves here.** When the gate
reads a red Claude review job, `pr_context.py --fallback` (`review_fallback`)
asks why: Claude's limit (a 429 with the reset it names, claude's own words
for a spent limit) or an API key's credit in the job's log, or a job GitHub
never started for the account's spending limit, said only in the check run's
annotations, or a runner that could not reach the network while the job set
itself up (`RUNNER`: apt stopping, `E:`, on packages it could not fetch). Under `review: github` the gate stops step 4 there
(`review_github_stopped` in `review_round.sh`) and says why; no session is
opened, since none can fix it. Under `github-local` the feature moves to the
local review (`review_fallback_switch`): the mark
`.sclaude/local/feature/review-fallback` (`<why>\t<when>\t<seen|inherited>`)
makes `github-local` read as `local` for that tree on both sides
(`project_review_mode`, `review_mode`), the pull request is labelled
`no-review`, and the pass runs at once. Moved for the minutes, every Actions
check leaves the verdict, as under `local` — and so for a runner without
network, whose CI ran in the same outage; moved for Claude's limit alone,
only what that subscription runs on Actions does — the review workflow's
jobs, @claude's, the findings check (`without_review`) — since the CI still
runs. A limit whose named reset has passed neither stops nor moves anything:
the gate runs the job again on GitHub two minutes past the reset and waits
for it (`review_reset_rerun`); only a rerun
GitHub refuses goes on to the stop or the move.
The feature stays local to its end — switched back,
its review would read the pull request from the start again. The main
checkout's `.sclaude/local/review-fallback` (`<until>\t<why>`) keeps the
machine local for new `github-local` features too
(`review_fallback_inherit`, at step 3's prompt and step 4's start): until
Claude's limit resets, or five hours, its window, when the log did not say,
none when the reset has passed; a day for the minutes, after which the next
feature tries GitHub again — a job GitHub does not start costs nothing. A
longer window is never shortened by a later one. The report keeps GitHub's
rounds before the move and adds the passes here after them.

**Step 4 opens on its own gate.** The gate every session of step 4 ends on,
`review_close_gate`, also opens the step (`entry`): the local review's pass,
the wait for the review in Actions, the move to the local review when the
one in Actions could not run, the report and the history's ways are one code for both. Only the
question differs, and on purpose: on the way in it is `pr_context.py
--state` (`review_state`), which counts a person's comment anywhere and opens
a session on a pull request it cannot read, since a wrong "clean" there skips
the only look at what people wrote; on the way out it is `--close`
(`close_state`), which reads threads and checks only, and lets the step close
on what it cannot read, so that a network fault does not hold it shut — answering
`unknown` for it and `gone: merged|closed` for a pull request no longer open, so
that the step closes saying why rather than as a clean review (on `unknown` a
polish round still owed goes first). On
the way in the gate asks nothing and opens no session itself: a session is
run_step's to open, and the questions after a session ([g]'s ceiling, "Close
step 4 anyway?") have no session before them yet. A step with a session of
its own already, or a review sent back (`review_skippable`), is not closed
there and the pull request is not asked at all — nothing waited for, no
move after a review that could not run — only the local pass runs for its count, or,
once the person ended the search, the open threads are counted. On
the way in the local pass comes before any wait, and threads it left open
once the person ended the search are open whatever `--state` says, since
that word does not count the review's own threads; run_step reads that the
search ended and counts them once, for the way in and for the gate
(`REVIEW_KNOWN_COUNT`), and a count it could not read opens the session.
The ways written follow where the feature stands by its history
(`review_entry_place`). Before step 4 (the pull request just opened, the
feature standing in the Review block step 3's check led to), they start
there. Left in the gate by an earlier entry, they go on from the
gate's place. At the session already (resumed, a fresh session for the
next round, sent back to it by the gate), or past step 4 (a hand-back, a
rollback, a return from a held production), none are written (`quiet`).
On the map this is one block, "Anything left open?", which Review leads to
(with review off, "PR ready?" itself).

**The local review's keys are boxes the person can see.** While a pass runs
(`local_review_wait`), `s` ends the search for new findings
(`steps.review.enough`) and `g` lets the review go on by itself
(`steps.review.go_on`, `review_go_on`); `s` is pressed again to take it back,
`g` goes round auto → on → off (below), and the status line draws both as
boxes until they apply — a word given twenty
minutes into a pass is otherwise forgotten by the time the pass ends. With `g`
ticked `review_close_gate` asks nothing: a pass that did not run runs again
(`REVIEW_GO_ON_RETRIES`, ten in a row, then the question: one that keeps
failing has a reason the person must see), the 1-3 choice after the search
ended is "check the fixes", and what is open goes back to a review session
— `REVIEW_GO_ON_ROUNDS` (30) times a step 4 (`steps.review.go_on_rounds`,
`review_go_on_round`, counted afresh each step 4 and on a press of `g`), then
it is off for that step 4 and the person is asked "Back to a review session
for it?", a session sclaude closed included: rounds that never
converge would otherwise go on paying all night. Before each retry of a failed
pass it waits `REVIEW_GO_ON_PAUSE` (60s) times the retry's number, so a
failure that lasts — a usage limit, the network — does not spend the retries
in a minute; the wait shows the box, and `g` takes it off and asks at once.
The friction review after each session of step 4 — a review session's, a
sync's with main, a regression fix's — would stop them all the same
— a plan-mode session waiting for its plan's approval — so under `g` it is
held (`friction_hold`, `steps.review.friction_held`): the log stays, each
later session's refusals added to it, and step 4 goes on to its next steps. A friction review asked
for by a command typed at a terminal — `sclaude friction`, `sclaude sync` —
is never held: the person is there — and so is one from the phone's menu,
which opens it in a tab on the laptop and answers its session over Remote
Control. Started with no terminal (a timer, the bot off WSL), it may be, and
a review it cannot hold — a re-read, one cut off and resumed — waits for the
terminal.
The first friction review after the box comes off reads all of it — the next
session's — and at the latest `friction_before_retro`, which `sclaude done`
runs before the retrospective, whatever `g` was: every review still owed, one
held, one cut off and never finished, or a log no review read (keyed
`unread-N`). The retrospective reads the logs and the clean-up removes them,
so this is their last reader; with nobody at the terminal the retrospective
and the clean-up wait for it, the topic told (`friction_owed` puts the feature
there on the map). It runs one review at a time until nothing is owed — a
review resumed reads only its own batch, so the log can still be owed after it
— in the fresh run after a retrospective (`done_fresh`) too, whose log is the
retrospective's own and would go with the tree; the map draws that pass as the
F on "Code changed by the retro?", the question it comes before. It holds nothing it runs,
whatever `g` says (`FRICTION_NO_HOLD`), and leaves the box alone. Any friction
review that reads the log reads what was held, and clears the held key. Not
approved for the person: that plan is their yes to loosening a rule.

Without `g`, a pass that did not run asks whether to go on unreviewed, and a
"no" runs the review again instead of leaving: the person was there and wants
the review, and leaving made them type `sclaude` to get it. The question's
context is only why (`local-review-why`, written by `local_review` from its
subshell; `ask_forget` drops the lines before it). A pass whose answer is
Claude's usage limit is neither refused nor retried at once: `record` writes
`limit: <reset>` (`LIMIT`, read with `quota_reset`), the journal gets a
`spent` row without a refused reason, the reset goes to `local-review-limit`,
and the gate, instead of the question and `g`'s counted retries, waits
(`review_limit_wait`) until `LIMIT_MARGIN` past the reset, or `LIMIT_RETRY`
from now when it is unknown or already past, telling the terminal and the topic, then runs
the pass again. `s` is cleared
when step 4 closes or the cycle is sent back; `g` is not. It has three states
in `steps.review.go_on`: `true` and `false`, the person's own, which outlast
step 4 closing and a hand-back — to them it is all one review, the sessions
only rotate to save context — and `null`, where the project's `sleep_mode`
decides (`project_sleep_mode`): `on` always, `off` never, `auto` while an
/isleep night over every session is on (`night.py active`) — not an
`/isleep here` one. `g` goes
round the three — auto → on → off → auto (`review_go_on_toggle`) — by the
state kept, not by what the night makes of auto, so a press means the same
however the box was drawn; the box shows `☑`, `☐`, or for auto `auto ☐`,
`auto ☑ (night)`, `auto ☑ (sleep_mode)`. The 30-round ceiling turns it off
for that step 4 only (`steps.review.go_on_ceiling`, drawn `☐ (30 rounds)`),
cleared with the rounds' count when step 4 closes or the cycle is sent back,
or by a press of `g`. A press at the ceiling always turns `[g]` on — the box
was drawn off, so on is what the press asks for — and that on is the person's
from then on. `g` during the retry wait is a press like any other and writes
`false`.

While a review session works in its own tab (the tab wait in `claude_launch_once`), the terminal
sclaude waits in takes the same boxes: the launch hands it `PANE_KEYS` in its own subshell (`pane_keys_for`), so no friction review after it inherits them, and
`review_pane_keys` draws `[s]` and `[g]` and takes their keys once a second,
reading the state when a key is pressed and every ten seconds. `[s]` said there ends the search as in a pass: after the session sclaude asks whether to check its fixes, or checks them with `[g]` ticked.

**A session closed, reopened or kept on the person's word.** Every session
sclaude starts in a tab gives sclaude's own tab keys of its own (`session_keys`
in `pane.sh`, called by the same tab wait before the caller's `PANE_KEYS`, which
get any key it does not take). They change nothing in what follows a session:
forward is the session's own end, again is the person's `/exit`. The letter
says which, the case says when. The word is a file named by the session,
`$TMPDIR/sclaude-ctl-<session>` (`session_ctl_file`), because the ones that act
on it are other processes, or come after a code reload:

- `n` writes `next`. The watcher (`session_watch_start`) writes the done
  marker itself, drops a review round's marker, and ends the process. For the
  retrospective it writes none, since its marker means "nothing to act on".
  In `session_ended` the session counts as one sclaude closed, and
  `session_take_as_done` gives the answers that end steps 1 and 2 in the
  session. For step 2 it marks the gate, the yes that `after_step` reads.
  For step 1 it marks the gate, so `capture_plan` takes the `ExitPlanMode`
  call left unanswered when the session was closed. A call the hook refused
  has its answer, so it is never taken. An answer written after the press
  (`steps.plan.taken_at`, the time of the watcher's marker, to the fraction
  of a second) does not count,
  because Claude Code may record the call as interrupted as it goes. The point is the turn this saves: an
  approval given in the dialog is read with the whole conversation behind it.
- `N` writes `next-later`. It is closed and ended exactly as `n`, and
  `session_watch_stop` also leaves `$TMPDIR/sclaude-stop-<pid>-<start>`
  (`stop_file`). The pid and start time are sclaude's own, which its
  subshells share and a code reload's `exec` keeps; a mark left by a run
  that never reached a stop is not taken by a later sclaude given the same
  pid. It is a file rather than an exported variable, because the
  sessions launched before the stop copy the environment, and a sclaude run
  inside one of them would stop too. `stop_asked` stops the run at the entry
  of the next `run_step` or of `remind_prod`. An `auto_return` reaches `run_step` too, and stops
  there, so its caller says what to do by hand.
- `r` writes `restart`: the step goes again at once, as `R` and the next
  `sclaude <feature>` would make it go later. The watcher treats the
  reopened conversation as a resumed session's watcher does: it takes off
  any marker, and counts nothing written before the reopening, an approval
  included. It then writes `restarting` and ends the claude process. Left to
  `claude_launch` alone, the watcher would still hold the old "its work is
  done" and close the reopened conversation within a poll. As after any
  resume, a session that does not write its marker again ends as one a
  person left. Without a watcher, the key writes
  `restarting` and ends the process itself. `claude_launch` then opens the
  same conversation again with `--resume` and no prompt, in the same loop
  that brings a session back after a usage limit. A restart word left over
  from an earlier launch is dropped as a launch begins.
- `R` writes `later` and ends the process as `/exit` would. For a step's
  session, `session_ended` drops any marker, runs what follows an `/exit` up
  to and including the friction review, and returns before `after_step`. The
  next start resumes the recorded session. For any other kind,
  `session_watch_stop` exits sclaude at once, as a closed terminal would.
  Each of those kinds is opened again where it was by the next run, which
  finds its record unfinished.
- `k` is a state rather than a word about the end, so it has a file of its
  own, `$TMPDIR/sclaude-keep-<session>` (`session_keep_file`), and `r` leaves
  it standing. The watcher closes nothing while it stands. Its marker stays,
  so an `/exit` then reads as a session that finished — unless `r` reopened
  it meanwhile, which takes the marker off as any resume does.

Every key is pressed twice within five seconds, and `n` and `N` are two
different keys. The first press is said in yellow on the status line
(`session_keys_tail`), not as a line of its own, and another key takes it
off; so is `k`'s box, which turns green when ticked. `n`, `N`, `R` and `k` need a live watcher.
`session_watch_start` marks one with `$TMPDIR/sclaude-watch-<session>`
(`session_watched_file`), which holds its kind and its pid. The watcher takes
the mark off when it closes the session itself, and a mark whose pid is gone
offers nothing: a launch after a sclaude that was killed is not offered keys
that nothing would carry out. The workshop's reopening has a watcher of its
own (`workshop_relaunch`), and its keys with it.
A watcher whose sclaude is gone goes too (`kill -0` on it each pass), and the
phone hears of a usage limit once whichever watcher saw it: the first one to
make `$TMPDIR/sclaude-limit-told-<entry>` sends it.
`session_watch_stop` tells a step's session from the rest by the kind it was
given.

**A session's context is bounded per round, not per session.** On one pull
request five rounds of fixes ran in one conversation, and every file each fix
read stayed in its context. The session now gives a subagent a finding whose
fix takes much reading, or a sweep of the pull request for its class. It fixes
in place one of a line or two or a handful of tool calls, and a round whose findings all sit in a few dozen lines it has already read: a
subagent would read them again, and the context limit below bounds the
conversation anyway — sessions that fixed such a round themselves reported it
as a deviation every time. Step 4's sessions are named `4-fix-review` (`session_label`), in the shape of the regression's fixing sessions (`4-fix-preview`): they fix what the review found, and the step itself is `review`, the phase of checks they work inside. The session never waits for the review, wherever it runs: it pushes, waits
for the other checks with `sclaude checks` (which leaves the review's own
checks out, `without_review`), and ends on its done marker. A watcher
started beside every review session sees the marker and ends the `claude`
process (found by `--session-id`/`--resume` and its id). Claude Code may
carry a running conversation on under a new id, in a new transcript that
holds all of it, and end the old one on a `continued-in` entry; the process
keeps the id it was launched with. Everything that reads a session's
transcript follows that chain to its last file (`chain` in
`session_end.py`, `session_transcript` in `state.sh`), the watcher on every
growth of it, a `--resume` opens the last id, and the workshop's write guard
takes the launched id from `SCLAUDE_SESSION` as well as the one Claude Code
reports. Step 4's gate then waits for the review of the last push in
Actions, or runs it here, and `review_reopen` decides who takes what is
open: threads from before the session go back to it; only new ones go to
the same conversation while `review_keep` holds — its context is under
`REVIEW_CONTEXT_MAX_TOKENS` (250k), read from the transcript, and under
`REVIEW_CONTEXT_MAX_PCT` (65%) of the auto-compact window, read from the status
line's file (`review_context`), and its last request (`requested` in `session_end.py`)
is younger than `REVIEW_CACHE_TTL` less `REVIEW_CACHE_MARGIN` (an hour less
five minutes). The prompt cache lives from the last request, not with the
process: a conversation resumed within the hour reads its context from the
cache as one that waited inside it would have, and one resumed after that
sends it all again uncached, which costs more than a fresh session.
Otherwise, or when any of these cannot be read, a fresh session opens; the
session's end goes to `review-context.log` (`done` or `exit`, with the rounds it closed). Before, a session under
GitHub's review waited for it inside `sclaude checks` and ended its round on
a marker of its own: two ways for one round, which the map drew twice.
Its snapshot of the pull request lists only the review threads still
open — the resolved ones are counted, not repeated — so the new round starts
with the new findings and nothing else.

**Rounds fed by their own fixes are said, once.** The report after each round
ends on a verdict — the share acted on below its floor, the fixes feeding the
review, nothing open — and on no trend of the findings per round: the person
reads that off the table's column, and a rule for it (a moving average) said
"climbing" over 1, 2, 1. The fixes feeding the review are said only while
something is open — a thread, or a pass still running: with neither there is
no round left to stop, and no stuck verdict is written. When the fixes feed
the review two rounds running, over four rounds or more (`stuck` and
`feeding_streak` in `review_report.py`), the next fresh session is preceded by a warning in the feature's topic that names the keys
ending the search — `s` while a review pass runs, ⏭ on the topic
(`review_stuck_say`); the terminal has the verdict in red under the report and
`[s]` on every status line of the review, and is not told again. Said,
not asked: what is open goes back to a review session unasked once the last
one closed itself, or with `[g]` ticked (`review_close_gate`; a session the
orchestrator closed by `review_reopen`), and the person ends the rounds with
the review's keys — `s` or ⏭ for the search, `n`/`r` in sclaude's tab at
once. A session the person left (`/exit`, Ctrl-C in sclaude's tab;
`SESSION_EXITED`) with `[g]` off holds the rounds there: the step stays
open until the next `sclaude <feature>`. Sent back unasked, it reopened the
same conversation within seconds when it had committed nothing. A question here
("Back to a review session for it?") once held the rounds until somebody
came to answer it, though the keys already said everything it asked; it is
left only at `[g]`'s ceiling below. Before the keys, one two-line change took
fifteen rounds unasked through a morning, the box unticked and its line
promising a question; the status line now says what each key does. The
count can fall and the rounds
still go on, each on the last one's fixes — four fresh sessions in a row once
rewrote comments the one before had written. Not on one round: a last finding
that happens to sit on an earlier fix says it too.

**A round opens with its findings and goes on with their fix.** Each row of
the report is one review run, read in the cycle's order: `find` (when the
run started, how long it took, what it cost, what it found and how much of
that sat on earlier fixes or repeated a decline), `fix` (the session that
answered those findings, its time and cost, and what it declined — the
fix is where that is decided) and `result` (fixed, waiting). A pull request
read in review blocks adds `block` after the round's number: the block the
run read (the journal's `block`) and its count among that block's runs,
`<block>.<n>` — what the map calls "Block <block> · round <n>"
(`block_rounds`); the column is left out when no run read a block. The
runs are grouped once, by `journal_runs` — the pull request's rows from its
opening on; the passes over one range, one after another in the journal, are
one run, a block's first read on the head the last block left is a run of
its own, and the runs go in order of time — and the
map's rounds are these runs (`rounds_of` in `review_map.py`), so "Block 3 ·
round 7 (131)" there is row 131, `3.7`, here. The session that answered a run is the one with a launch after
the run began and before the next one did — its start, each launch that gave
its cost and the launch taken up again (`resumed`) — every round begins a
launch, since the session ends on its marker and the gate brings it back —
never the one merely going when the run began (`fixers` in
`review_report.py`); one that answered several runs
labels them `N.1`, `N.2`. The fix's time runs from that launch to the next
run, or to the session's end (`fix_window`). The report once
paired each fix with the run after it, so the findings of the pull request's
first run stood alone in a row `before` and the session that fixed them came
next, with a cost and no findings.

**The polish round's row.** When the gate owes the polish round it records
the head the clean pass read (`polish_head`, `review_polish_owe`); the
round that read it — the last one, if several did — is the polish round's
(`polish_round`, in review_report.py and review_map.py alike, read by
`polish_of` only once the polish was taken or while it is under way; none
for a feature from before the record, nor for a polish owed and dropped). Its row names its session `simplify`;
when sessions before /simplify's fixed that round's own findings, /simplify's
session gets a row of its own under the
round's, which keeps its own sessions, time and cost (`polish_apart`) — known
as /simplify's by being the first of the round's sessions begun after the
moment the polish was owed (`polish_owed_at`, written beside `polish_head`);
until it has begun, the round is an ordinary one, with no `simplify` label and
no places; the brief
sent to the topic still takes the round whole, its places in. The `simplify` row's
`fixed` counts the places its commits changed up to the next run's head
— each hunk, a deletion or a binary file too, the person's asks
(`asked_commit`: a `feat` commit or a `Requirement:` trailer) left out
(`own_places`). Each place counts as a finding found and fixed, like the
review's own: in the row's `found` and `fixed`, in the totals, in the brief
sent to the topic and in "Fixed X of Y" — once the polish session has ended;
while it goes on the row waits (`w`) and the places are not counted yet.
The review's map draws that round as a line across the icicles and a
tinted column of the tree.

**A finding on the fixes is one on lines they wrote.** `on fixes` counts the
threads of a run that sit within `NEAR_LINES` of an earlier round's fixed
thread, or of a line the feature's own commits since the run before wrote —
first-parent and without merges, so main merged in is no fix (`fixed_lines`,
by the runs' `headSha`). By the threads alone, a round whose findings were
all on a new function, the guide or a migration a fix had added read as
none on the fixes. A run's `took` is timed from its last attempt's start
(`startedAt`): re-run after a usage limit, it once counted the hours of the
wait. The share acted on is taken over the settled
findings, a run's open threads left out only while its fix goes on or no
later run has finished — what a later run left open was left to somebody
else.

**The report is printed as each round ends, not only with the session.**
sclaude prints it before a review session opens on findings, and whenever
`sclaude checks` returns on a review run in the session's tab: it writes
`review-checked` (its exit code, the head, the time), and the review's
status line in sclaude's tab (`review_pane_keys`) prints the report by it
when a round finished since the last table — the session's own commits
and resolved threads are not one, and printed the same rows again with the
fix still under way. A session that took up its next rounds itself once left
the terminal without a table for three rounds. The topic hears a round's
numbers once, as its fix session closes: the table printed after a pass that
left findings stays in the terminal, since the session's start says them
there already.

**What a round cost is in two parts.** `find cost` is the review run's own
cost: each pass on this machine is a headless session sclaude names, and
Claude Code's account in its transcript, subagents included, is read by the
journal's `session` (`pass_cost` in `review_report.py`, `read` in
`claude_usage.py`); a pass the person stopped, or whose answer was not
taken, is journaled as `spent` for its cost alone (`spent` in
`local_review.py`), never as a reviewed head. The workflow's review runs on
GitHub and shows `—`, which is what will never be known. `fix cost` is the
fixing launches that began after the run and before the next one
(`cost_at`, `run_cost` in `steps.sh`; `fixes_per_round` — on GitHub a launch
waits for the run of its own push and ends after it, but began on the run
before), so a launch that pushed nothing adds to its run instead of
shifting the rest. That a launch has ended is `costed`, which only
`run_cost` writes. A value that will come and has not yet is `w`: the
run still going, findings no session has begun to fix, the launch running
now, whose cost is taken when it ends. A round's `result` is `w` until its
fix has ended. The total is where the review stands now: the sums of what is
known, a `w` left out until it comes, and where every thread stands. The process map prices the passes from the same journal, on their
own block. The report once showed the fixes alone under `cost`, the reviews
left out, and put a session's whole spend on its first round after every
session.

**A second pull request starts its own report.** A feature reopened after
its merge — a retrospective's fixes, a rollback — goes on under a new pull
request, in the same state and journal. The report counts only the review
sessions still going when that pull request opened, and the review runs of
that pull request after it (`pr_created` in `review_report.py`, less two
minutes for this machine's clock; a journal row names its pull request, one
written before rows did is told by the time alone); when that time cannot be
read, no verdict is written. The review's map reads the runs the same way. The verdict and
its warning are kept per pull request (`steps.review.stuck_pr`, `stuck_said`).
A rollback or QA's hand-back reopens the feature at step 4, whose session
opens the new pull request, so step 4 records it on its way in and before it
closes (`capture_reopened_pr` in `github.sh`). Counted with the new
one, the merged one's rounds, whose threads the report no longer reads, showed
as rounds that found nothing, and the new pull request's first findings were
judged with the merged one's rounds.

**Leaving step 4's session does not close it on its own.** After the session exits, the step closes only once the automatic review has finished with the pushed head and left nothing open: no check running or red (the findings check among them), no unresolved review thread and no unanswered finding in a comment (`pr_context.py --close`). Otherwise sclaude waits for a running review and sends what is open back to a review session, unasked; a session the person left themselves with `[g]` off holds the step open instead, and the question — back to a session, then closing anyway — is left only at `[g]`'s ceiling. A findings check red only because the review on GitHub handed back before it finished, failed, was cancelled, ran without the list of earlier findings, or could not read what is open ("review did not finish", `UNFINISHED_TITLE`, with no thread open and nothing else red) is no work for a session: both questions answer `unfinished`, the gate reruns the review job's run (`gh run rerun`, `review_unfinished_rerun`) once on that head by itself (`.sclaude/local/feature/review-unfinished.head`), and if it does not finish again asks "Go on with this head unreviewed?" — `n` runs it again, `[g]` does so for `REVIEW_GO_ON_RETRIES`, and a yes closes the step saying the pull request was not reviewed. Under `review: github` a pull request nothing in Actions reviews at all — no review check on any of its commits, no active workflow with a review word in its name or file, no pass here in the journal — answers `unreviewed: no workflow` to both questions (`no_review_workflow`; `pending` within the grace after a push), and the step closes with no session and no polish round, saying it was NOT reviewed and how to have it reviewed. Any other red is dealt with first, and on the way out so are threads the person kept (on the way in they are reported as the step closes, as on a clean entry); each rerun is waited for with a fresh `REVIEW_WAIT_MAX`; left open on the way in (no answer, or a rerun that would not start) the step stops, telling the terminal and the topic, rather than open a session. Two questions of the review on this machine stay: the 1-3 choice once the person ended the search (check the fixes, close, leave it), and "Go on with this head unreviewed?" after a pass that did not run. `[g]` answers the first itself, and takes the second's place for `REVIEW_GO_ON_RETRIES` (ten) retries with growing pauses, then asks it.

**Minor findings and the polish round.** `/code-review` marks each finding important, pre-existing or nit (Claude Code 2.1.328). The local review, the workflow's prompt and sreview call it with `--max-findings all --include-nits --include-pre-existing`: without the last two the skill leaves nits and pre-existing bugs out of the result it hands back, and without the first it stops at its own cap and leaves the rest of the change for later passes. The cap's catch stays for a run where the flag was not taken: a local pass that found exactly `LOCAL_REVIEW_CAP` findings is read again for the rest, and the workflow leaves a run that reported exactly `REVIEW_CAP` with its commit unmarked — both ten, the cap of the skill's recipe for Opus at `medium`; more than that is a whole list, and a whole list of exactly ten costs one pass that finds nothing new. sreview has its own rule for a round that may have stopped early. The local review asks for the mark in each heading (`### <path>:<line> — [<severity>] <title>`, `SEVERITY` in `local_review.py`) and the GitHub workflow's prompt posts every finding itself; a nit or a pre-existing one opens with `MINOR_MARK` (`**Minor: nit**`, `pr_context.py`; the HTML comment it was before is still read). It is counted open like any finding; the mark is for weighing: `review.md` makes a minor one the readiest to propose leaving, has a pre-existing bug too big for the change filed as a sub-issue and resolved with `Left as it is, filed as #<n>:` by day and fixed on the spot at night (`/isleep`), logged and listed under **Old bugs fixed at night** in the report, unless it has to wait for the morning (the prompt names when: the plan's promises, a settled thread, a step by hand on production, the workflow file, a deferred file) and can then be filed as an issue; with `[g]` on by day a thread the session would leave, minor or not, waits in `review-yours`, at night the night rule decides, and `brief` says how many of the open findings are minor. Where the gate would close the step on `ok` (or on `unknown`, GitHub not answering), `review_polish_due` (`review_gate.sh`) asks whether the polish round is owed: once a feature (`polished`, the feature's own mark, which nothing clears), with `simplify: on` (`project_simplify_mode`), on a head the review read (not under `review: off`, not after the person let a head go unreviewed, not on a pull request merged or closed, which `--close` answers `gone: merged|closed`), at the last review block only, and none once the person ended the search — nor when nothing changed since step 2's own `/simplify` (the trees compared, not the commits). That point is `steps.code.head`, the head a step 2 session ended on with its own done marker and no key of sclaude's tab said (`review_polish_mark`, from `session_ended`; cleared on any other end — /exit, [n]/[N], [R] — which may follow commits no `/simplify` read: a longer polish, never a commit left unread; unset for a part's session, which simplifies its part alone, and under `simplify: off`); `review_polish_base` answers it only while it is still under HEAD with no merge commit between, so a rebase or main merged in falls back to the whole change. `review_polish_due` leaves it in `REVIEW_POLISH_BASE` for the gate's line, which says which reach the round has; the round's prompt asks `review_polish_base` again when its session opens (`<polish-base>` and `<if:polish-since>` in `render_prompt`). `review_polish_owe` marks the round `due` (`steps.review.polish`, a field of the round like the others, cleared by a rewind, a block's close and "Close step 4 anyway", after which a later step 4 owes the round again) and clears the session, and the gate sends it back as open work (`open: a polish round is owed…`) the ordinary way — held when the person left the last session with `[g]` off, counted against `[g]`'s ceiling; `review_skippable` does not skip a review whose polish is due, and `render_prompt` turns `due` into `<if:polish>` in `review.md`: `/simplify` over `git diff <polish-base>...HEAD`. The first gate after that session sets `polished` and clears `due` (`review_polish_taken`), so the rounds its push may start are ordinary ones. Step 2 runs `/simplify` too, before its demo (`<if:simplify>` in `code.md`), a part's session over `git diff <part-base>...HEAD`.

**Every commit a step's session makes names it.** sclaude launches claude with `core.hooksPath` pointed at `sclaude/githooks` through `GIT_CONFIG_*` in that process's environment only; its `commit-msg` adds `Sclaude-Session: <id>` — the id the issue's table and `claude --resume` use — at the end of the trailer block, and every hook there then runs the project's own hook of the same name. A row in the issue finds its commits with `git log --grep=<id>`. Commits made by hand are untouched.

## Returning a feature by hand

**QA is one reason to return a feature, not the only one.** One pull request
reached `done` on an automatic review that had read a third of it; the ten real
findings a second review found could only be sent back by moving the card as
though QA had. `sclaude return <name> [reason]` is that same return under its
own name: it saves the notes (the reason first), moves the card from `In QA` to
`In progress` so the board does not claim QA has a feature being fixed, records
that column so the timer does not announce the move, and leaves the `returned`
verdict for `cmd_resume` to act on — the board path and this one meet there.
Either way the state says `reopened_by: returned` and `reopened_since`, and the
session is told to read the issue and the pull request for itself from that
moment: the notes are a copy, and a reply added since is part of what it has to
answer. Only a finished feature can be returned; one still on a step is told to
say what is wrong where its session reads it.

The four lines that put a step back — clear its `done`, clear its `finished`,
name the new current step — are now `step_rewind_to` in `steps.sh`, shared by
this, by the regression's rewind after a red deployed stage, and by
`sclaude replan`. They differ only in which steps they name: one, one, and all
four. A replan keeps step 2's conversation, and `run_step` tells it to read the
new plan as it next opens (`steps.code.replanned`).

## The end of the cycle

The order is **preview → QA → merge → prod → the outcome into the issue →
retrospective → clean-up**, with the check against main (step 5) before the
preview, after QA's yes and during the merge wait, and none of it is arbitrary. The preview and its regression come
first because they are what make the branch worth merging at all; offering the
merge before them would be offering to merge something nobody has checked. QA
comes next and before the merge, because a verdict given after the merge can no
longer hold anything back. The merge is the human's step, so it is offered
rather than taken, and only once QA has passed the issue and GitHub says the way
is clear. Production follows the merge because its deploy ships what is in
main.

Step 4 used to close only on a merged pull request, and that ran this order
backwards: the preview and "In QA" live after step 4, so the branch was merged
first and QA looked at main afterwards. Step 4 now closes on a green local
regression with the pull request open — the preview and its regression come
after it, and a red preview puts the cycle back on step 4 — and sclaude waits in two stages, each saying which
event it is waiting for:

- **Waiting for QA** (`qa_wait`, every `QA_POLL` seconds). QA checks the
  acceptance criteria in the issue and moves it to `Done`. `Done` moves on to
  the merge. `In progress` or `Backlog` is a hand-back: QA's comments are
  collected and the review session opens with them, in the same run. Any other
  column is unexpected, and sclaude asks for the status to be set properly and
  keeps waiting. Unticked criteria do not block `Done` (GitHub Projects cannot
  refuse a status change); sclaude names them, and the merge question names
  them again.
- **Waiting for the merge** (`merge_wait`, every `MERGE_POLL` seconds), after
  the merge question was declined or GitHub named something in the way.

## The pull request on the board

**The pull request carries the same story on the board.** Step 3 opens it as a
draft, and sclaude assigns it to its author and puts it in the milestone of the
issues it closes. An issue with no milestone has no say. If two issues are in
different milestones, sclaude asks which one to use (`pr_setup`, `pr_milestone`).
It stays a draft until QA has moved *every* issue it closes to `Done`. Then
`pr_qa_handoff` marks it ready, moves it to `Backlog`, clears its assignees and
posts a `<!-- sclaude:merge-ready -->` summary. The summary holds what the merger
needs without opening the issue: the preview, QA's verdict, how often the work
came back, the acceptance criteria, how many review findings were found and how
many are still open, whether the review finished on this head (zero findings
mean nothing if it did not), the checks and the regressions. This happens once
per head; a later accepted head rewrites the summary in place. After the merge
the pull request goes to `Done` (`pr_board_set`). With `merge` set to `auto`
there is no merger to hand it to: the PR is marked ready and summarised, but
stays in its column and assigned to its author, because sclaude merges it next.
Where that merge does not go through, the PR is the author's to finish. The
line `remind_prod` opens with says who makes the merge by the same setting.
Where no column will ever carry QA's word — no issue, an issue on no board
or with no Status on it,
a board with no `Done` column — there is nothing to hand over: the draft is
marked ready as soon as the preview is green (`remind_prod`), and the merge
question says that nobody signed off. Where `qa` lets sclaude accept
(`auto`, `auto-own` on the worker's issue, auto mode), `qa_accept_unboarded`
accepts instead: the criteria ticked and the comment in the issue, the
acceptance recorded on the preview (`qa_accepted`, once a preview), and
`merge_offer` takes that record as QA passed (`qa_checked=2`), so `merge` auto
merges without the question. Both rest on GitHub's answer:
`issue_status_now` exits 1 when it was silent (asked twice), and then nothing is accepted,
an earlier acceptance does not count for the merge (`board_silent`), and the
question says GitHub did not answer; a column it finds on that second look
is waited on like any board's. With no QA column, or the issue found on no
board, the terminal promises no column move (`watch_armed_said`); with no QA
column the history records no move into QA, and
the process map's replay adds neither QA place for the hand-off.

The hand-off does not need anybody at a terminal. sclaude runs it while it
waits for QA. The QA timer runs it too, through `sclaude _handoff <feature>` in
the project, whenever it finds the issue in `Done`. It keeps trying on every
sweep until the hand-off succeeds, because a PR that closes two issues becomes
ready when the second issue reaches `Done`, and that issue is not the one the
timer watches. It stops trying once the PR is merged, closed or gone. A
lock on the feature keeps the two from handing over the same PR twice. The
timer acts on the hand-off's exit code, not on its wording. Telegram reports the
outcome: the PR is ready, it is still waiting on a named issue, or a step
failed and will be retried. A hand-off that fails partway records nothing, so
the next try repeats every step; each step is safe to repeat. This is the one thing the timer changes; everything
else it only reports. An issue that a running sclaude moved to `Done` itself —
`qa` auto accepts it in the run, which goes on to the hand-off and the merge —
is told by that run: it records its pid in the watch (`watch_run_mark`), and
while that sclaude lives the timer does not announce the move — no merge "on
the next run" the same run makes a minute later. It still records it and tries
the hand-off on every sweep, which the run, waiting for the merge, does not ask
for again, and tells what that hand-off comes to — half done at once, ready
when it finishes on a later sweep — naming the running sclaude, not a
next run, as the one that takes it from here, and asking nobody to start it. A refused acceptance and a re-armed watch take the mark off. Under `qa` auto the line about arming the watch is printed only where a
person's wait for QA on the board begins: the automatic acceptance refused, or
never tried.

Ctrl-C leaves either wait and loses nothing: `sclaude <feature>` comes back to
the same place, and the QA watch keeps looking in the meantime.

The clean-up is last, and it moved there deliberately: it removes the worktree,
and everything above it may still need one. A red production regression opens a
fixing session in that tree; a rollback records the failing log inside it; the
section written into the issue is assembled from `state.json`, which lives
there. So the tree survives until there is nothing left that could want it — and
even then the script does not advise the clean-up but asks, because the worktree
and the branches disappear irreversibly.

## The epilogue: the outcome in the issue

**The last thing the cycle does is write the outcome into the issue — and into
all of its parents.** A closed sub-issue changes an epic's state, but the epic
says nothing about it: to understand where it stands, the children had to be
opened one by one. Now every level of the chain has a `Current status` comment
headed by `<!-- sclaude:status -->`, and a separate session writes it — "where this epic stands now" is a judgement, not a
substitution. The chain is walked upwards up to ten levels, with protection
against a loop: `parent` comes from GitHub rather than from our own state.

The same comment may carry a second section, `Current behaviour`: how the
product actually behaves where that is no longer what the description says.
`Current status` is the management view, `Current behaviour` the product one,
and a description is never edited, so this section is the only place its drift
is recorded. On the feature itself it is written when the build left the
description behind — through the `User request` comment, a QA hand-back, a
review decision — and for that the feature's discussion goes into the session
along with the chain, and so do the findings the review fixed, one line each
(`pr_context.py --fixed`, the `review-fixed` block): a session told only to
read the pull request for itself did not, and what the review changed went
unsaid. On a parent it is written when the feature is a change
request to it: a child that renames or regroups the fields the parent
describes. A child that only adds — more detail, a field more — leaves the
parent without one, and the rewrite climbs the chain only as far as the
contradiction reaches. An existing section is read and rewritten, never
started over, so what earlier children established in it stays; and it
describes what is on `main`, which the session checks with `git grep` and
`git show` against `origin/main` rather than by touching the working tree.

The `deployed-preview` and `deployed-prod` labels appear alongside — the script
sets them itself, by how the preview and prod blocks ended, and sets them on the
whole chain. By how they *ended*, which means the regression and not the upload.

The two stages are not symmetrical, and the asymmetry is the point. A preview
that deployed and then failed its suite gets **no** `deployed-preview`: it would
be read as "it is there and it works", and the fixing session that follows a red
run pushes again, so the label would name a commit that is already leaving. A
production that failed its suite keeps `deployed-prod`, because that label claims
only that the code reached production — and it did, which stays true whatever the
suite then found.

What says a stage is broken is a mark of its own: `preview-regression-red` and
`prod-regression-red`. These are the only labels here that come off again — the
regression gate removes the stage's mark the next time that stage passes, from
the whole chain it went on to. They can, where `deployed-*` cannot, because
nobody writes them by hand: the script sets them from a suite result and clears
them from a suite result. A mark saying "broken" that could never be cleared
would be sitting on the epic a year after the fix shipped.

`deployed-preview` follows what is true rather than what happened today: a
preview already on hosting from an earlier run, with a suite that has passed,
carries the label even though nothing was deployed this time. It used to be read
off "did we deploy in this run", which cost the label outright whenever a red run
was followed by a redeploy by hand.

The section says the rest in words, which is the one place a qualifier fits — and
it names the deployed commit, so that a claim outlives the worktree that recorded
it. The labels are created on demand if the repository does not have
them yet. If prod is postponed there will be no `deployed-prod` label, and the
section will say the feature is not in production: a section that cannot be
trusted is worse than none. While the merge is waited for, or after a pull
request closed without one, no session writes it — the pull request's own
state says that — and sclaude puts the labels on by itself (`STATUS_LABELS_ONLY`). A red preview's status is
not left standing that long, though: when the preview goes green after it,
the status is written again (`status.preview_red`, set by every red run that
got to its session and cleared only by a green session that said its words are
written), tried on each green pass until it is. `deployed-locally` is deliberately absent: it would
be true of every issue while `next dev` is alive and false the moment the laptop
is closed — and besides, nobody but the machine's owner can open such a
deployment.

## The summary table in the issue

Every comment of its own that sclaude writes on an issue, and the summary it
writes on a pull request, opens with a heading that names its kind and
nothing of the feature — `## Sessions and
progress`, `## User request`, `## Acceptance criteria`, `## Current status`,
`## Ready to merge`, `## QA Accepted`, `## Production rolled back`, and the
`## Handed over` a pull-request step writes for another issue — so a reader,
or a tool, finds the same kind of comment the same way on every issue. What
belongs to the feature (its name and step, a time, the issue a hand-over comes
from) goes on the lines below. The summary's own marker,
`<!-- sclaude:<feature> -->`, stays above the heading: it is how sclaude finds
its comment to rewrite it. The local review's findings on a pull request
are another kind: each is about a line, titled by the finding, and found by
its thread rather than by a heading.

The table lists every Claude session of the feature, in the order they
began, whatever their kind — a step not reached yet goes last: the steps'
own, the friction reviews, the fixing sessions, the sync, the epilogue, the
demo refresh (`claude -p`, `demo_refresh` in `demo.sh`, which rewrites the
table itself once it ends, and shows `exit <n>` when claude failed after
the conversation began — one that died before its first answer was no
session and has no row), the
retrospective, and each pass of the local review (`claude -p`) that the
journal recorded. A friction log of proposals alone is put off with no
session (`friction_defer_proposals`): its row has no id and is timed by the
put-off's commit; the `claude -p` call that may match the proposals to the
rules put off before runs just before it, keeps no conversation and has no
row of its own. In a feature built in parts the rows of the steps, the
friction reviews, the syncs, the status updates, the retrospective and the
demo refresh say the part their session worked on, or `the whole`. The local review's passes are read from
`review-rounds.jsonl` beside the state — the review's one journal, which
also holds the workflow's runs in Actions (`source: github`, added by
`github_runs` as the report is made, and left out here) — with the findings it posted and
its times in the machine's own clock. A pass is started with a session id of
its own, which the journal keeps; a pass journaled before that has a dash for
its id. A pass in which no model ran — a head with nothing open to check — is
no session and has no row; one stopped half-way, or whose answer could not
be recorded, ran all the same and has its row, `stopped, not recorded`. The summary is written
again as the retrospective starts, which `run_retro` marks as running, so the
friction review before it and the retrospective itself are on it while it
runs, rather than only after the clean-up. It is written once more as the
retrospective ends, once its run is closed: the clean-up that would rewrite it
may not follow — declined, or cut short — and the "in progress" of the start
would stand.

The summary's **Friction** column says what became of the review for each step
and each fixing session. Several answers, because one dash used to stand for four
different things and a reader could not tell them apart — a step nobody had
reached yet looked exactly like a step that ran into nothing. Each value is
written by the orchestrator at the moment it happens; none is inferred when the
comment is assembled:

| Value | What it means |
|---|---|
| `queued` | The cycle has not reached this step. Nobody has looked yet — not "there was no friction". |
| `nothing` | The log was empty, so no session was launched. The ordinary case: most steps run into no ban worth reporting. |
| `` `id` open `` | Interrupted, with a conversation to return to. It holds the cycle until `sclaude friction` or `sclaude reset` closes it. |
| `` `id` stalled `` | `claude` exited at the door. The id names a transcript with nothing in it, so there is nothing to resume — clear it rather than return to it. |
| `` `id` fixed `` | The review ran and committed a rule change to the product, on the feature's branch: the tree's `HEAD` moved while it was open. |
| `` `id` reviewed `` | The review ran and changed nothing — it read the entries and found every ban deliberate. |
| `` `id` unread `` | Closed by hand through `sclaude reset`. The entries stayed in `.reviewed` with nobody reading them. |
| `held` | Held while `[g]` ran step 4 by itself (`friction_hold`): the entries stay in the log for a later review. |
| `read in <key>` | Held, then read by the review of `<key>`, whose cell says what it came to. |

The **Status** column says how each fixing session ended. It was a dash for
every one of them until it became clear what that cost: a stage with four
sessions showed four identical cells, and one of those four was the one that
made it green. A fixing session has no step status — it is not a step — but it
does have an outcome, and the orchestrator knows it exactly:

| Value | What it means |
|---|---|
| `green` | The re-run passed after this session. It is the one that fixed the stage. |
| `red` | The session finished and the stage failed again. The attempt was counted. |
| `blocked` | The cause was outside the branch. Nothing was changed and the attempt was given back — deliberately not `red`, or the row numbers would disagree with `attempts`. The gate runs the stage once more by itself, and a green run then keeps `blocked` here: the session did not fix it. The note itself is appended to `regression.notes` whenever it is taken off (`blocked_note_keep`), and the retrospective reads it: what it says would have to change is not done by a green run. |
| `stalled` | `claude` exited at the door, leaving no assistant record. Nothing ran, so the stage was not left red by it. |
| `open` | Interrupted, with a conversation to return to. |
| `—` | No record: the feature predates the field. Nothing is guessed backwards from how the stage ended. |

A stage that went green on the rerun the gate makes before its first fixing
session has no row here: no session ran. The gate runs a red stage once more
by itself before spending a session on it (a deploy that failed aside, since
`preview_ship` retried it already), because the commonest red is a test that
flaked on a loaded machine; one session spent half an hour to conclude just
that. The flake stays on record as a line in `regression.notes`, so a stage
green by itself is not taken for one that never went red.

The rerun starts at the part that went red, with the parts after it, which
never ran (`regression_rerun_from`): the parts before it went green on the
same tree a minute earlier, and a full run red on e2e alone used to cost the
whole stage again — lint, build, typecheck — to ask two specs once more. A red
e2e (Playwright the `testRunner`) asks only its failed specs: the run keeps
every one, path and line, in `regression.<stage>.failed_tests`
(`regression_failed_specs … all`, not from a run cut off at its cap of
failures), and the rerun hands them to the suite's command after `--`. A rerun
after `build` serves the build the red run made rather than building again,
and still queues and restarts the server as a whole run does. A green rerun
records the tree green: no session ran between. The rerun after a session
that ended blocked starts at the red part the same way, while the tree is the
one that went red; moved, the stage runs whole.

Every run keeps its own log, so the rerun leaves the red run before it in
place (see "Logs" under the worktree). The fixing prompt names the folders and
the file the failing set went red with (`log_red_since`), so the session
compares the runs from then on — a spec red in every one is no flake — and
skips the older ones.

The outcomes live in `regression.<stage>.fix_status`, space-joined and aligned
with `fixes` position for position — `state_set` writes scalars, which is what
made `fixes` a string too. Writer and reader derive the row from the same place.

The id is the review's own session, kept under `was` once the review closes, and
`claude --resume <id>` in sclaude's checkout opens it again. It is a separate field
from `session` on purpose: `run_friction` reads `session` to decide whether to
resume, and an id left there would send the next review into the closed
conversation instead of starting a new one.

A line under the table appears when a step ran in the background. By design that
cannot happen — a step with no terminal is refused — so it only shows on
features started by an earlier `sclaude`, and it explains why the cycle stopped
there: a backgrounded step never reaches `after_step`, so it got no next step
and no friction review.

**Underneath stands a second table: what the friction reviews actually changed.**
The column above says *that* a review changed something; it cannot say what,
and a reader was left to work out which commits fell between two steps of a
feature. So `run_friction` keeps the feature tree's `HEAD` from either side of
a review that committed (`ranges`, one for each review of the key) — it already compares
the two to decide whether to push — and the summary turns that range into
commit subjects with `git log`. A review no longer commits to sclaude itself:
what it would change there goes through the workshop (see "The workshop").

A row is one commit, and the step is named once per review, so a review with
four commits reads as one piece of work rather than four unrelated ones.

| Verdict | What it means |
|---|---|
| `lifted` | A restriction was loosened or removed. |
| `deliberate` | Nothing changed, on purpose: every entry was a ban working as intended. |
| `mixed` | Both happened in the same review. |

The verdict is the one thing no amount of reading the commits recovers. `git
log` describes a lift and is silent about the opposite — a review that read
every entry, found each ban correct and changed nothing leaves no commit at
all, and so had no row here. The review therefore says it in words: the two
prompts ask for a last line, `sclaude-verdict: <kind> — <clause>`, and
`friction_verdict` reads it back out of the review's transcript once the
session exits.

Only the kinds in the table are accepted, so a model quoting the instruction
back cannot land a word in the issue as though it were a decision; the last
line wins, so a review interrupted and resumed reports what it finally left
behind. A review that printed no line keeps its commits and shows a dash — the
table behaves as it did before the verdict existed.

The section is absent entirely when no review has committed or left a verdict,
which is what every feature already in flight will show: their reviews recorded
neither. That is accepted rather than repaired, for the same reason the
`queued` back-fill was: inferring the values now would put back exactly the
guessing this removes.

The status is a comment, not a part of the description, on every issue in the
chain — whoever wrote it. There used to be one concession to the rule "we do not
touch somebody else's body": this section was appended to it. It is gone; a
`Current status` a human wrote into a description stays there, and the session
takes what is still true from it into its comment.

It is deliberately not one of the four steps the state tracks, although the
menu numbers it 6 (`cycle_number` in `steps.sh`: the sync with main is 5, the
retrospective 7). It runs before the clean-up, while the worktree is still
there, but by then the feature is already `done`, and an epilogue that broke
off may be finished later with `sclaude epilogue` — after `sclaude done` has
removed the worktree and its `state.json`. So it keeps its own record outside
every repository, in `~/.claude/sclaude/epilogue/<feature>.json`. The
session runs in the feature's worktree, as every step does, so that its
transcript is where the process map reads the feature's conversations; only
when the tree is already gone does it run from the main repository, and then
it starts afresh rather than resume a conversation kept under the other
directory. In its construction this is closest to
the friction review — a session outside `STEPS`, with a prompt of its own.

**A friction review reads its own entries.** Before it starts, the fresh log is
appended to `friction.log.reviewed` and kept apart as
`friction-<key>.log`, which is what the review is handed: `.reviewed` holds
every review's entries, and a review handed all of it read the earlier steps'
again and put the same refusal off twice. `sclaude friction`, a re-read, still
reads everything. A log of nothing but proposed `CLAUDE.md` rules needs no
session: sclaude puts them off to the monthly review itself. When a step of
that fails once the rows are on the screen — the deferred file, the append,
the commit — it says which, git's first line included, before the log goes to
a session after all: on one feature the screen said "put off", a session
opened, and nothing said why. It no longer
asks by default: the question held the cycle between a fix session and the
review of its fixes until it was answered, and the answer was nearly always
"put off". `SCLAUDE_FRICTION_ASK=on` asks again, for a rule a decision of the
same cycle rests on that should not wait a month; a "no" hands the log to a
review told to write them in now.

**Before they are put off, they are matched** (`friction_classify.py`). Each
step's session names its proposal's class itself, and on one feature four
sessions proposed one rule under four classes, one of them a rule the
project's `CLAUDE.md` already stated: the monthly review, which decides by
how often a class comes back, would have read one rule seen four times as
four rules seen once. So one call of a small model (`SCLAUDE_CLASSIFY_MODEL`,
haiku) reads the proposals, the classes already put off and `CLAUDE.md`, and
says of each: the same rule as a class already there (it takes that class),
a rule `CLAUDE.md` states (put off under `claude-md-already-stated`, the line
quoted, for the monthly review to read as a rule sessions do not follow,
or a match that was wrong), or new. The answer is checked, not
trusted — a class must exist, a quote must be `CLAUDE.md`'s word for word
and share at least two words with the proposal, so that a real line about
something else does not put a new rule off as stated —
no row is dropped, and any failure leaves the rows as they came. The call is
capped at a minute: it stands between a fix session and the review of its
fixes.

Each class is counted as it goes in: "2nd time since the last monthly
review, in 2 features". The count is worked out from the rows, one per
occurrence, rather than kept in a field: each feature has a file of its own
so that two branches never edit the same lines, and a counter two branches
raised would conflict at every merge. `SCLAUDE_FRICTION_CLASSIFY=off` skips
the matching. Each such put-off is
a review of the key's own, numbered in its commit and kept in the key's runs.

## sclaude's own files in a product

The state lives in `.sclaude/local/feature/state.json` in the feature's worktree. Vercel's CLI
never reads `.gitignore`, so before every deploy (a preview from the worktree,
production from the main repository) sclaude makes sure that tree's
`.vercelignore` names `.env`, `.env.*` and everything sclaude writes into the
project: `.sclaude/local/feature`, `.vercelignore` itself, and `.sclaude`, where the terminal
recordings are kept. It only appends what is missing, and a `.vercelignore`
the project tracks itself is left to the project, with a warning for what it
lacks; `sclaude doctor` checks the same in advance. One list in
`sclaude/lib/core/scratch.sh` serves git and Vercel both, and there is nothing to
configure. These are the script's internal files: they do not outlive the
feature and have no business in the repository — the script hides them through
`.git/info/exclude`, which is machine-local and shared by every worktree, rather
than through a rule in `.gitignore` that would have to go through a PR. They are
not shown in the clean-up: the question "there are uncommitted changes in the
worktree" must mean you are losing work rather than that the script left its own
rubbish.

The directory goes away with the worktree on `sclaude done`, which checks the
fact of the merge with GitHub and asks before every deletion.

## The cycle's record

**One line survives it: the cycle's own record.** Everything the cycle measures
about itself is in that `state.json` — when each step started and finished, how
many fixing sessions a red regression needed, which friction reviews committed
and which found every ban deliberate — and all of it used to die with the tree.
So the questions the record answers could not be asked at all: is the cycle
getting faster, which step actually holds it up, are two fixing attempts enough
or generous.

Just before the clean-up, and before the worktree in `sclaude drop` too, the
state is flattened into one record and appended to
`~/.claude/sclaude/cycles.jsonl`. Outside every repository, for the reason the
epilogue's state and the QA watch are: `$REPO` is the product's tree, where
steps 2-4 work and `git add -A` is an everyday thing, and a service file with
timings would ride into somebody else's commit.

Append-only, JSON Lines. A finished feature is a fact, and in a format where the
last line is the only writable one a machine dying mid-write cannot corrupt the
nineteen above it. Each line parses on its own, so the file is read with `jq`
without loading all of it:

```bash
jq -s '[.[] | select(.outcome == "done") | .steps.code.seconds] | add / length' \
  ~/.claude/sclaude/cycles.jsonl
```

Deliberately not aggregated by sclaude and deliberately not a database. Twenty
lines of JSON answer a question in one command; a schema would have to be
decided now, before anybody has looked at the data, and that is the wrong order.

Each record names who ran the cycle (`developer`, from `developer.sh`; `null`
where nobody could be named) and the product (`repo`, its main checkout). A
product whose team wants its cycles in one place names a git repository of its
own under `metrics` in its `.sclaude/config.json`; each developer's records of
that product — only that product's — are then published there as
`<developer>.jsonl` after every record. One file per person, so publishing never
conflicts, and a second machine of the same person adds its lines rather than
replacing the first's. A clone per remote is kept under `~/.cache/sclaude/metrics/`.

The remote used to be one file per person (`~/.config/sclaude/metrics-remote`),
and somebody working on two products published both into one team's
repository, where one team saw the other's feature names and paths. Now each
product's records go only where that product says. Not this repository, on
purpose: the records carry the team's feature names and paths, and instruments
is shared by everybody who installs it. No key, no publishing.

`outcome` is what keeps a finished feature and an abandoned one apart — `done`
against `dropped` — and they must never be averaged together: an abandoned
feature's timings describe a decision to stop, not a cycle that ran its course.
It is recorded rather than inferred, because a feature dropped at step 4 looks
exactly like one that finished.

Throughout, a value that is not known is `null` rather than zero. A step nobody
reached and a step that took no time are different facts, and the second is what
a zero would average in as. The whole call is best-effort down to the `|| true`:
a record that cannot be written is one measurement lost, and losing it must not
stand in the way of cleaning up a merged feature.

## The metrics page

The page shows the four DORA metrics first, then delivery, development
quality, Claude's work and token efficiency. Every figure is drawn from what
already exists rather than from anything recorded for it. `sclaude/lib/metrics/dora.py`
builds it from its parts: `dora_sources.py` reads Vercel, GitHub and the cycle's
record, `dora_numbers.py` counts, `dora_charts.py`, `dora_team.py` and
`dora_page.py` draw, and `dora_store.py` keeps the page and its cache. DORA's:

- **deploys** are Vercel's READY production deployments, with their commit —
  the one list of what actually reached production, a rollback's redeploys
  included;
- **changes** are the commits each deploy put on production for the first
  time: the deploy's commit against every earlier deploy's, not only the
  previous one's, so a deploy after a rollback does not ship the rolled-back
  commits a second time. A squashed pull request's clock starts at its first
  commit (GitHub), a commit made on main at its own author date;
- **failures** are production rollbacks: the incident comment
  `rollback_incident` writes on the feature's issue, found by its heading and
  confirmed by its marker, and a rollback in a cycle record where no comment
  lies within the hour. The record alone undercounts — a fresh ship clears the
  rollback from the state — which is why the comment comes first. Restore time
  runs from the deploy that was serving to the rollback;
- **where the time went** is the cycle records of this product: by `repo`, or,
  for a record from before it was written, by a pull request of ours opened
  from the feature's branch.

The rest:

- **Claude's sessions** (`sclaude/lib/metrics/claude_usage.py`) are Claude Code's
  transcripts of the product's main checkout and of every worktree,
  `<repo>-<feature>`, which names the feature. Dollars, tokens by kind and
  model, lines edited and time in the model come from the `cost-state` record
  Claude Code keeps — its own account, not a price list; it is cumulative, so
  each run's last one counts. The step comes from the name sclaude gave the
  session (`session_label`, with its icon); tool calls, refusals,
  compactions and API errors from the lines themselves. A subagent's
  transcript has no account of its own, its cost being in its session's. Each
  transcript's summary is kept beside the page with the size and mtime it was
  read at, so a refresh reads only what grew.
- **development quality** (`sclaude/lib/metrics/dev_quality.py`): a regression stage
  is green first time when it passed with no fixing session; review rounds and
  the threads they were handed are `review-context.log`'s rows; acceptance
  criteria are the ticks in the issue's `<!-- sclaude:ac -->` block, kept per
  issue once read; reverts, lines, tests (by path) and migrations from main's
  history; a commit is Claude's when a session signed it (`Sclaude-Session:`,
  `Claude-Session:` or a Claude co-author).
- **delivery**: pull requests per feature by their branch, sizes and review
  threads from GitHub, builds and their time from Vercel's every environment.
- **past the four keys** (`sclaude/lib/metrics/metrics_extra.py`), from the same data:
  rework is a deploy that only shipped fixes to what was out — a feature's
  later pull request, a fix branch, a fix committed to main — while a `fix:`
  commit inside a new feature's own pull request is that feature's work; a
  pull request merged with a merge commit owns every commit of its branch, so
  they all start at its first commit. A pull request's way takes its first
  answer from a review, a thread or a comment, a bot's included, and its
  maturity from its commits' sizes, asked of GitHub ten at a time and only
  once: a commit's size is what makes GitHub's API slow. Issues come with
  their type, parent and reopenings; autonomy is tool calls over what a person
  put in — what they typed, less the prompt sclaude opens its own sessions
  with, plus the questions Claude asked and the actions they turned down.
- **the review per feature** (`gh_review_rounds` in `dora_sources.py`) reuses
  `review_report.py`, the report printed at the close of every round: a round
  is a run of the automatic review on the feature's branch — not a session,
  which can carry several — and a thread's fate is fixed, closed without a fix
  (the author's decline) or still open, over every pull request the feature
  took. A finished feature's figures are kept once read, until a pull request
  of it is added.

- **requirements** (`requirements` in `dev_quality.py`): development begins
  when the plan is approved, which is when the acceptance criteria are posted;
  the description, the User request comment and the criteria as they stood
  then are laid against how they ended — GitHub keeps every version of an
  edited body whole — with QA's ticks read as no change. A fifth of the text
  rewritten, a criterion added or dropped, or two requirements under the
  request's "Added during development" (which the code step writes) is a
  significant change. A feature started unclear when its plan sessions asked
  at least as many clarifying questions — each question of an AskUserQuestion
  call, from the transcripts — as it has acceptance criteria: relative to
  size, because the questions grow with the feature.

- **the person and Claude** (`human_ai` in `metrics_extra.py`): every time a
  person stepped in — a message typed after Claude's turn, an answer to its
  question — is in the transcript with the time they took, from Claude's last
  line, capped at half an hour (longer, they were away), and the tool calls
  Claude made since the time before. Claude's own time is its cost record's
  time in the model and in tools. The opening prompt sclaude gives a session is
  not the person's.
- **health at a glance**: each figure is scored 0–100 by its own bands
  (`Band.score` in `metrics_guide.py`: 100 at the good mark, 50 at the watch
  mark, 0 one more step beyond), a direction is the mean of its figures, the
  index the mean of the directions, and the imbalance the best direction less
  the worst. Spend has no band of its own, so the cost direction reads the cache
  hit rate and the last week's spend per standard feature against the weeks
  before.

- **the team** (`team_section` in `dora_team.py`, its script `TEAM_JS`) is drawn
  only for `metricsTeam: demo` in the product's config. The real developer's
  figures are the product's; three generated teammates are drawn from them in
  the browser by `PROFILES` — a multiplier, or a value of its own, per figure
  and person — and the draw is kept in the browser's storage
  (`sclaude-team-factors-v1`), so the page does not change on every load.
  Clearing that key draws them again. `metricsTeam` in the product's
  `.sclaude/local/config.json` — outside git — wins over the committed one,
  as it does for every setting with choices (`overrides` in
  `config_menu.py`, `project_get`), so one machine can show the demo while
  the team's page stays real.
  Each person also gets a card of their strong sides with Claude and what to
  work on: the adoption and effectiveness figures scored by their bands, the
  best three and the weakest three, each weak one with a habit to try
  (`TEAM_TIPS`).
  Each figure of the team part has its note too (`TEAM_GUIDE` in
  `metrics_guide.py`), its "How" written for real teammates: every developer's
  sclaude publishing its cycle records and transcript summaries to the team's
  metrics repository, one file per person; commits by git author, pull
  requests by GitHub author. It is generated data, for showing the
  page with a team; nothing real is attributed to them.

Features differ in size, so the figures per feature can be read per standard
feature instead (`complexity` in `metrics_extra.py`; the switch at the top of
the page, kept per browser). A feature's size is the acceptance criteria the
plan wrote into its issue — the scope as asked, before any code, which the
implementation cannot inflate; a feature with none is sized by the lines its
pull requests changed, at the median rate of lines per criterion. The unit is
the median finished feature, so a normalised figure keeps its usual units.
The weekly charts are weighted the same way: what a week shipped or had in
work is summed in standard features, and its spend is divided by what it
shipped. Both versions are drawn into the page and the switch shows one.

Each figure carries a note, shown on hover over its tile or on a tap — why
it matters, what to aim for, how it is counted — and a colour, from `sclaude/lib/metrics/metrics_guide.py`. The bands are
the published ones where a source exists (DORA's levels, the usual pull
request and flow benchmarks) and a stated judgement where none does; a figure
whose good direction depends on the team, such as spend or session counts, is
explained and left uncoloured.

The page is the product's and lives in it, at
`.sclaude/local/dora/index.html` beside what Vercel, GitHub and the
transcripts last answered.
The answers are merged run by run, so history outlives Vercel's retention and a
run with no network draws the last known picture — the page names the source it
could not reach. Not the committed part of `.sclaude/`: a file that changes by
itself every few hours would dirty the main checkout, where "uncommitted
changes" must mean somebody's work.

`dora_refresh` (`state.sh`) starts it in the background on every
conversational `sclaude`, under `setsid`; it does nothing while the page is
younger than `SCLAUDE_DORA_EVERY` seconds (six hours), and two sclaudes
starting together build it once — the second finds the lock taken.
`metrics_append` forces it: a finished feature is when the numbers move. Only
a product with a Vercel link or a GitHub remote is asked, and never under
`SCLAUDE_NO_SYNC`, so a bench's repository leaves nothing running.
`sclaude-proxy` serves the file as it stands at `/__sclaude/dora`, under main.

## Abandoning a feature

**Work that was decided against is cleared away by `sclaude drop`.** `done` is
the clean-up after success: the PR is merged, the code is in main, all that is
left is sweeping. Here it is the opposite, and an abandoned feature has five
traces: the worktree, the local branch, the branch in `origin`, the pull request,
the issue. Forgetting any of them means leaving rubbish that will be remembered
in a month and not understood.

One command for all five — but not one question for all five, as in `done`. There
the human agrees to a clean-up after the merge, where there is nothing to lose;
here every "yes" destroys something nobody asked to have destroyed, and their
costs differ: a worktree with uncommitted work cannot be recovered by anything,
whereas a closed issue can be reopened. So each action is asked about separately,
and refusing one does not cancel the rest: sometimes the branches need tearing
down while the issue stays. Every question comes first and the work after it, in
order from the irreversible to the reversible: the feature's questions go to its
Telegram topic, which goes with the worktree, and a person who changes their mind
halfway stops with everything still in place. The pull request is asked about
before the branch in `origin`, and closed before it is deleted: deleting a pull
request's head branch closes it on GitHub, so a pull request kept open keeps its
branch.

What exactly the feature has, the script works out before the first question and
shows as a table: asking "remove the worktree?" without showing that a branch, a
PR and an issue stand behind it means leading the person blind. It asks GitHub
about the PR's and the issue's state rather than trusting `state.json`: they may
have been closed by hand, and offering to close what is closed is noise people
learn to answer without looking. The PR and the issue are not deleted but closed:
deleting a PR through the API is not possible at all, and a closed pair remains
the history of the decision not to do this work. The issue is closed as "not
planned" — in a milestone's report what was abandoned must not look like what was
done.

In the menu it is an item of the feature's action list ("Drop the feature",
behind the checkbox in the terminal, behind ⚙️ in Telegram), not of the top
list: adjacent items, one of which continues the work while the other destroys
it, are a mistake waiting for its chance (see "The menu and the action list").
