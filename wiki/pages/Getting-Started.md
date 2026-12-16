# Getting started

## Install

```bash
curl -fsSL https://sclaude.dev/install | bash
sclaude doctor          # what this machine still lacks, and how to fix it
```

The line clones this repository into `~/sclaude` over HTTPS — without the
files of the website, which sclaude does not run — and runs its `install.sh`
([Installation](Setup#installation) has the same by hand). The
installer asks how this machine takes updates from the public `main` and
whether it sends fixes back; by default nothing is sent without your yes.
`sclaude doctor` lists every gap with the command that fixes it.

**Clone this repository, not a fork of it.** sclaude updates itself from the
repository it was cloned from: installed from a fork, it takes nothing from
here until somebody syncs the fork ([Where updates come
from](Setup#where-updates-come-from)).

**Starting from nothing?** [AI SDLC in practice: a step-by-step start](https://sclaude.dev/materials/sclaude-in-depth.html) walks through it all on a
fresh machine: WSL, the tools and sign-ins, a product with its tests and
hosting, and one feature from its issue to production, with what to check after
every command and a video of the real terminal every few steps.

## Your first feature

```bash
cd <your product> && sclaude new
```

The first `sclaude new` in a product offers to write its config, read from what
is already there — tests from `package.json`, manuals and migrations from the
layout, the board from the repository's GitHub project — and shows it for
confirmation before anything is written. A repository with no board that has
SClaude's columns (Backlog, In progress, In QA, Done) is offered one, made and
linked for you, or the missing columns added to the board it has.

Then pick an issue. SClaude creates the feature's sandbox and starts
[step 1](The-Cycle): Claude tells you what it understood and waits for you to
correct it before it plans.

## The commands you will use most

```bash
sclaude                 # the menu: features in progress
sclaude new [name]      # start a feature at step 1
sclaude <name>          # continue a feature from its current step
sclaude status          # every feature and its step
sclaude actions [name]  # everything you can do with one feature
sclaude config          # the product's settings, each one explained
sclaude done <name>     # clean up after the merge
```

## The skills

| skill | what it does |
|---|---|
| `/pr` | opens a pull request the GitHub-flow way |
| `/sreview` | review-and-fix rounds until the review finds nothing substantive; your answers become policies |
| `/scontrib` | an outside contributor's pull request checked as untrusted code, finished by us, reviewed and merged with them as its author |
| `/sdemo` | records a demo of the feature, a video per scenario, with a link to take over any step by hand and a link to any moment, with a point on the frame, to send Claude with a remark |
| `/isleep` | night mode: Claude decides instead of asking and leaves a morning summary |

## The guides

| read | for |
|---|---|
| [Setting up](https://github.com/personalautomation/SClaude/blob/main/docs/setup.md) | the environment, what is required, installation |
| [Using sclaude](https://github.com/personalautomation/SClaude/blob/main/docs/sclaude-guide.md) | every command, a feature from start to finish |
| [How the cycle is kept in line](https://github.com/personalautomation/SClaude/blob/main/docs/cycle.md) | gates, refusals, rollback, metrics |
| [For a team](https://github.com/personalautomation/SClaude/blob/main/docs/team.md) | one copy, the product's config, layered rules |
| [Privacy](https://github.com/personalautomation/SClaude/blob/main/docs/privacy.md) | what leaves your machine |
| [The tools](https://github.com/personalautomation/SClaude/blob/main/docs/tools.md) | the skills, the proxy, chrome-debug, keepawake and the bot |
