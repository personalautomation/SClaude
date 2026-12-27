# instruments

Machine-level Claude Code helper scripts and skills. Not tied to any project —
they live here, symlinked into `~/.local/bin` and `~/.claude/skills`.

## English only

**Everything written in this repository is in English.** Comments, docstrings,
commit-adjacent prose, prompts, terminal output, log lines, error messages,
identifiers, test descriptions — all of it.

This is not a style preference. These tools print to a terminal and to a
Telegram bot that other people read, and the bot picks its language from
Telegram's `language_code`. A Russian string in shared code reaches a reader who
did not ask for it, and there is no mechanism to translate it on the way.

The rule covers new code and any line you touch in old code. Do not leave a
Russian comment standing next to an English one you just wrote.

### The three exceptions

These are load-bearing. Do not "fix" them.

1. **`keepawake/i18n.py`** — key → (Russian, English) pairs. The bot is
   deliberately bilingual and chooses by the client's language. Both halves
   stay; comments *around* them are English.

2. **`keepawake/docs.py`** — the same, for the bot's long-form docs sections.

3. **Cyrillic characters that match keystrokes**, in `sclaude/lib/core/picker.sh`
   (the `q` key). On a Russian keyboard layout `q` types as `й`. Removing it
   means a quit typed with that layout stops counting.

   Yes/no answers are deliberately *not* in this list: `is_yes`/`is_no` in
   `sclaude/lib/core/ui.sh` take only `y`, `yes`, `n`, `no` in any case, and `ask`
   re-asks until it gets one. Do not add Cyrillic or a default back.

### Nothing in Russian where a reader looks

<!-- Added by Claude on 2026-12-14 at the user's request. -->

**Whatever a user or a reader sees on GitHub or on the site has no Cyrillic, no
mention of Russian, and no `ru` locale or address.** That is the site and its
materials, the decks, the README, the guides in `docs/`, the wiki, screenshots,
animations, videos and share cards, alt texts and captions, and what is written
on GitHub: commit messages, release notes, issues, pull requests.

- An example in another language is needed: take Portuguese, Spanish or German.
- A screenshot or a frame of a video is looked at in full before it goes in,
  its language menu and small print too. One that shows Cyrillic, Ukrainian and
  other languages written in it included, is replaced by another moment, not
  blurred.
- The bot's second language is described as "the language of your Telegram app",
  not by name.

The code behind it is not content: the three exceptions above, the code that
serves them and their tests stay, and so does this file. `tests/site.py`
reads the texts (`NO_RUSSIAN`); a picture only a person or a session can read.

### Strings that are coupled across files

Some text is compared, grepped for or quoted elsewhere, and changing one side
alone breaks the other silently. The list is `docs/couplings.md`. Before you
rename or reword a marker, a heading, a file name, a config key, a state field,
or a message another file may read, grep that list for the name and for the
file you are editing, and change every side in the same commit. A new coupling
gets its entry there, and a test that fails when the sides disagree.

## Public repository, private projects

This repository is public (personalautomation/SClaude). The projects sclaude
drives are not. So no session sclaude runs changes this checkout, and none
pushes it on its own (the workshop opened by hand, below, publishes on the
person's word): the live checkout is read-only to every one of them
(`sclaude_guard_args` in `sclaude/lib/core/steps.sh`, `sclaude/hooks/write-guard.py
--readonly`), and a push from it or from a worktree of it is refused
(`OWN_CHECKOUT` in `sclaude/hooks/forbidden-commands.py`). A step's
session that runs into something to fix in sclaude logs it in the friction
log; the retrospective and the friction and deferred reviews fix sclaude, in
the tree's workshop, a worktree of this checkout at
`.sclaude/local/instruments` (`sclaude/lib/improve/workshop.sh`):

- `sclaude core-open` lets such a session write there, without a question:
  they start in plan mode, so the approved plan is the yes; a step's session
  is refused it, and the refusal reaches the friction log too;

  <!-- Changed by Claude on 2026-10-29 at the user's decision: only the
  retrospective and the friction and deferred reviews change sclaude; a
  step's session logs what got in its way, and its friction review fixes
  it. Before, a step's session could open the workshop at the person's yes. -->
- it commits there and reviews its change — `/sreview` for a maintainer of
  sclaude (`MAINTAINERS`), whatever review they choose for anybody else — and
  runs `sclaude core-ready`;
- when the session ends, sclaude publishes it: a check for the product's
  details (`leaks` in `sclaude/lib/improve/workshop.py`), which asks the person on a
  hit, the tests the change touches, then `main` for a maintainer, squashed
  into one commit, or one pull request per tree for anybody else. A change
  left unfinished is not published, and its session is offered back.

The one session that publishes sclaude itself is the workshop the person
opens by hand — `sclaude workshop`, the bot's 🛠 button
(`sclaude/lib/improve/workbench.sh`): it works in a worktree of this checkout
beside it, with the live checkout read-only and without the hook that
refuses a push from a worktree of it (`OWN_CHECKOUT`), and its prompt
(`sclaude/prompts/workbench.md`) has it review the change and push it — or
open its pull request — only on the person's word. It is about no product,
so nothing a product's session saw is in it unless the person puts it there.

<!-- Added by Claude on 2026-11-05 at the user's request: a button that
opens a session to change sclaude, picked up over Remote Control. -->

Whoever commits here, by hand or from a workshop, still works from what they
saw in a product, so nothing committed here names a project's details: no
project names, no pull-request, issue or feature numbers, no file paths,
tables, services or infrastructure of a product. Describe a problem in the
orchestrator's own terms. What belongs to a project's story goes to that
project.

Data about projects that sclaude collects stays with the project: the
deferred friction and the session rules in the product's `.sclaude/`
(`sclaude/lib/improve/deferred.sh`, `sclaude/lib/improve/policy.py`), and terminal recordings
in its `.sclaude/local/`, which git and every Vercel upload are kept out of
(`sclaude/lib/core/scratch.sh`).

## Nothing in sclaude knows one product

sclaude drives products it has never seen, so its code, prompts and hooks
assume nothing about a product's data, schema, stack, scripts, files or
routes: no table read to decide something, no `npm run …` or framework
command typed into a prompt, no product file named in a message. What a
product does is a key in its `.sclaude/config.json` (documented in
`sclaude/config.example.json`), with today's common value as the preset when
the key is absent — a product's trees take a new key only when its branch
merges, and sclaude's change reaches every tree at once. What only one product
needs (its routes, its own scripts, a habit) goes into that product's
`.sclaude/team/` — a prompt addition, a policy entry — not here. Behaviour
that belongs to an integration (Supabase, Vercel) runs only where the
integration is on (`rule_on`, `integrations`), and the commands it runs are
the ones the product's config names.

<!-- Added by Claude on 2026-11-10 at the user's request, after a friction
review found sclaude telling sessions one stack's commands and deciding
things from a product's tables. -->

## Who commits the orchestrator to main

`MAINTAINERS` lists the git addresses allowed to commit sclaude's core straight
to `main`. Everybody else proposes a change on `dev/<name>` (the name comes
from `developer_name` in `sclaude/lib/core/developer.sh`), which reaches `main`
through a pull request. The same holds for what a session made in a workshop:
sclaude sends a maintainer's to `main` and anybody else's as a pull request
from the workshop's own `dev/<name>-<time>` branch.

With `MAINTAINERS` absent everybody is a maintainer, which is what a copy used
by one person wants.

## Commit messages

English, like everything else in this repository — the rule above has no
exception for commit messages. Conventional Commits subject, a body explaining
*why*, and an unbroken trailer block at the end. `githooks/commit-msg` refuses
a message whose trailer block is broken.

A release's notes are the messages of the commits it holds, trailers off
(`.github/release.py`), and the site gives each release a page: write the body
so a user of sclaude can read it, and make a pushed feature's subject
`feat(...)`, which is what makes it a minor version.

## Releases

No workflow makes a release: a token that may create a tag, kept in the
repository's secrets, would reach a workflow on any branch a collaborator
pushes. The session that pushes `main` decides instead, with the
maintainer's own `gh` (only an admin may create a tag):

- after the push, run `python3 .github/release.py pending`; nothing printed,
  nothing to release;
- release (`python3 .github/release.py publish --vault-key <key>`) when it
  holds a `feat`, or fixes a user would notice; leave a few small fixes for
  the next push, which takes them in. Every release carries the vault's
  signed archive, so without the signing key `publish` stops before tagging;
  the passphrase is the maintainer's to type. It then deploys the site and
  waits for the release's page; a page not up leaves the release made and
  prints the command to deploy again;
- say the decision in the report: the version released, or what waits and
  since which tag.

What sclaude pushes to `main` from a maintainer's workshop is not released
then: it waits for the next session that pushes by hand, whose `pending`
takes it in.

## Where things live in sclaude/lib

`sclaude/lib` keeps its modules in folders by what they do — `core`,
`cycle`, `commands`, `review`, `github`, `ship`, `tree`, `improve`,
`metrics`, `flow` (`docs/sclaude.md` says what each holds). Shell and Python
for one job sit side by side. A new module goes into the folder of its job;
bin/sclaude sources a shell module by `<folder>/<name>`, and a Python module
that imports another starts with the two lines every entry point has:

```python
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # every folder of sclaude/lib on the path
```

Names stay unique across the folders and clear of the standard library's;
`tests/paths.py` checks it.

## Linux and macOS

sclaude runs on Linux, WSL and macOS. On a Mac it runs with Homebrew's bash 5
and GNU tools ahead of the system's: every bash entry point (`bin/sclaude`,
`sclaude-watch`, `sclaude-notify`, `chrome-debug`, `keepawake`, `githooks/commit-msg`,
`install.sh`) sources `sclaude/lib/core/macos.sh` first, which puts them on
`PATH` and re-executes under bash 5. So GNU spellings (`sed -i`, `stat -c`,
`date -d`, `timeout`, `setsid`, `flock`) stay as they are; a new bash entry
point takes the same two lines.

What GNU on `PATH` does not give a Mac goes through one place:

- other processes and their ports — `/proc`, `ss` — through
  `sclaude/lib/core/procinfo.sh` and `procinfo.py` (`ps` and `lsof`
  on macOS, the kernel for a process's environment, the HID system
  for the keyboard's idle time); `tests/procinfo.py` fails on a `/proc` read
  or an `ss` run anywhere else in sclaude and in keepawake's scripts. The
  bot's Python modules keep their own reads, macOS's beside each;
- the units — systemd on Linux, launchd agents on macOS (`launchd/*.plist`,
  `sclaude/lib/core/launchd.sh`), written by `install.sh` and refreshed by
  `units_refresh`; `SCLAUDE_OS` (`linux`, `macos`) overrides the system for
  `tests/install.py` and `tests/units.py`, which run each side anywhere;
- `script`, whose flags differ (`term_record` in `terminal.sh`;
  `benchlib.on_terminal` and `under_terminal` for the benches).

Run the benches through `tests/run` on a Mac: it gives them the same `PATH`
and a temporary directory by its real path (`/private/var/…`, which git and
`pwd` answer with).

## Tests

`python3 tests/<name>.py` — each file is standalone and exits non-zero on
failure. `tests/run` runs several side by side, the longest first (the times
of the last run are kept in the git directory), with stdin closed, and prints
the output of the ones that fail. It runs them niced, and on half the cores
while a feature's regression holds the machine's queue, so a product's e2e
beside it do not fail on timeouts. Every bench counts its checks through
`tests/lib/tally.py` (`check`, `check_true`, `fail`, `finish`), which names
the failed ones at the end and sets the exit code, rather than keep its own
count; a new one does too. Three keep their own: `tests/hooks.py`, whose
cases say a hook's verdict in four fields, and `tests/lint.py` and
`tests/site-mobile.py`, which report an outside tool's scan rather than
checks.

Before a commit, run the tests that touch what changed: every test file that
names a changed file (a test sources or runs the modules it guards by name).
A commit does not need the whole suite:

```bash
tests/run --changed
```

Run them all before a push, which is what reaches every machine (auto-sync
from `main`) — about two minutes in parallel, twelve one after another; a
push that changes the site alone, or sclaude alone and none of the files
the site is built from (`SITE_SOURCES`), runs that side's set instead
(below):

```bash
tests/run
```

The site is a test set of its own (`SITE` in `tests/run`): `--changed` on a
change to `site/` or to the pages in `docs/` runs the site's benches and the
benches that name the changed file by its path, and a change to sclaude runs
the site's own benches only where the site is built from it
(`SITE_SOURCES`). The sets whole: `tests/run --site`, `tests/run --sclaude`.
`tests/site-mobile.py` opens every page at phone, tablet and laptop widths in
a headless Chromium, and passes saying so where Playwright is not installed.

The benches build their own temporary worlds and share nothing, which is what
lets them run together; a new one keeps to that — no fixed port it listens on,
no fixed path outside its own temporary directory.

**A test that is red without your change is still yours to fix when the
session that broke it is gone.** Red alone on the base or in the live
checkout, or red only when the suite runs in parallel, counts. First find
whose it is: the test's `git log` (the `Claude-Session:` trailer), the
sessions running now (`ListAgents`) and the features sclaude has in work.
One still running gets the failure and its output with `SendMessage`, and
you agree who fixes it. Nobody left to ask: fix it yourself, in a commit of
its own, and say so in the report. "Not mine" without that look leaves the
suite red for every session after you.

<!-- Added by Claude on 2026-11-03 at the user's word, after two tests red
only under the parallel run were passed over as nobody's. -->

## The README, the wiki and the guides before a push

Before every push, bring the user documentation up to date with what the push
carries: a new command, key, switch or behaviour a user meets goes in, and one
that changed or went away is corrected there. Read the commits being pushed
(`git log origin/main..HEAD`) against it, and commit the update in the same
push. A push with nothing a user would notice needs no edit, but the check is
still made.

The user documentation is in two layers. `README.md` is the front page: what
sclaude solves and why a team would adopt it, the decks, the process map and
the video, who it fits, a three-line start, and the table of the guides. It
names nothing technical beyond that — no command reference, no settings, no
paths. How to use the tools is in the guides it lists: `docs/setup.md`
(environment, installation), `docs/sclaude-guide.md` (the commands, a feature
start to finish), `docs/config.md` (every key of a product's config), `docs/troubleshooting.md` (a message seen and what to do), `docs/glossary.md`, `docs/cycle.md` (gates, refusals, rollback, metrics, the
decisions a product hands to sclaude), `docs/team.md`, `docs/privacy.md`,
`docs/tools.md` (the skills and the other tools) and
`docs/presentations/README.md`. A change a user meets goes into the guide that
describes it; the README changes when what sclaude offers changes — every new
feature of the tools does (below) — and then so does `docs/index.html` — the landing page GitHub Pages serves from
`docs/` on `main`, which tells the same story with the decks' material. How a
part works inside and why goes to `docs/sclaude.md` or `docs/keepawake.md`,
which are updated the same way when the push changes something they describe.

<!-- Changed by Claude on 2026-11-06 at the user's request: the README became
a front page that draws people in, and everything technical moved to the
guides under docs/. -->

The GitHub wiki is built from the same material: `wiki/pages/` holds its
front page, its concept pages and its sidebar, written by hand and kept in step
with the README the same way, and `python3 wiki/build.py` turns every guide and `docs/sclaude.md`/`docs/keepawake.md`
into its detailed pages, in the wiki's clone it keeps at `.git/wiki` of the
checkout (`own_clone`, cloned from origin's address on first use; a path
argument names another clone). A heading renamed in `docs/` renames a wiki page;
`tests/wiki.py` fails on a link of `wiki/pages/` left pointing at the old
name.

**A significant new feature of the tools updates the README and the wiki** —
one that changes what sclaude offers a team, not every `feat`: it is not done
until the README names what it gives and the wiki's concept page it belongs
to in `wiki/pages/` carries it (a page of its own, linked from Home and
`_Sidebar.md`, when it is a story of its own). A maintainer who pushes `main`
then rebuilds the wiki into its clone and pushes it; only collaborators can
edit the wiki. The rebuild's commit subject starts with `Rebuild from`
(`REBUILD` in `wiki/build.py`): the build fetches the clone, stops while it
is behind its remote (pull it first), lists the clone's commits after the
last such one — an edit made on GitHub — and stops, so the person reads them
before they are overwritten; `--overwrite` goes on once they have.

<!-- Added by Claude on 2026-11-17 at the user's request: wiki edits by
collaborators are watched at each rebuild, not overwritten unseen. -->

<!-- Added by Claude on 2026-11-17 at the user's request: a machine with no
wiki clone left the rebuild undone; the build now keeps its own. -->

<!-- Added by Claude on 2026-11-09 at the user's request: a significant new
feature of the tools updates the README and the wiki, not only the guides. -->

The process map is read the same way. A change to the cycle's path — a way
back, a hold, a gate's outcomes, a question asked, where a feature stands and
what the menu calls it, what happens to the issue — is checked against the
whole model in `sclaude/lib/flow/process.py` and its parts: every map's nodes, edges and
details, `POSITIONS`, the commands' places and `WHEN`, and `position`; the
map is corrected in the same push. A block, an arrow or a word that only
some configs run goes in `NEEDS`, `PASS` and `VARIANTS`, not into every
project's map. `tests/process.py` checks that the model
agrees with the code's names — commands, steps, the places `position` answers
— and that the built page is current, not what the map says: a block drawn in
the wrong place, or a way out never drawn, passes it.

A review of a change here — `/sreview`, or whatever review is used — reads
the README, the guides, the docs and the process map against the change as part of it: a
place they no longer describe the code is a finding.
A change to the site is also read against `site/README.md`, "What a review
of a site change checks": phone widths, the three copies of the nav and the
footer, rule order, the search limits, robots.txt.

<!-- Both paragraphs above were added by Claude on 2026-10-29 at the user's
request ("if nothing in the instructions would update the process map, add
it"): the map drew the production hold between the review and the merge
check, with no way out, and no test or review could see it. -->

Shell files have no test runner of their own; check them with `bash -n`.
`tests/lint.py` runs ruff's pyflakes rules over the Python and shellcheck's
errors over the shell (both through `uvx`, skipped when it has not fetched
them); `tests/run --changed` takes it on any change but pages, stylesheets,
pictures and data (`NOT_CODE` in `tests/run`).
`tests/coverage` runs benches with every bash traced and says how much of
each long shell function they ran (`--show <function>` for the lines that
never did) — the first look before rewriting one.

## Editing shell scripts while they run

`bin/sclaude` and `bin/keepawake` are edited by sessions that are themselves
running them. bash reads a script lazily, by offset into an open descriptor, so
an in-place edit shifts everything the process has not read yet. Both files wrap
their bodies in `{ … }` so bash must parse to the closing brace before executing
anything, and end the block with `exit` so bash never reads past it — after
`}` it would resume at the old offset, now mid-line in a grown file. Keep both.

The same hazard is why `sclaude`'s body lives in `sclaude/lib/*/*.sh`: a module is
read whole at `source` time and is safe to edit afterwards.

## A trap when writing Python inside shell

Heredocs and `python3 -c '...'` blocks are single-quoted. An apostrophe in a
comment inside one closes the string literal and breaks the script. Write "the
menu's item" as "the item in the menu", or use a `<<'PY'` heredoc.
