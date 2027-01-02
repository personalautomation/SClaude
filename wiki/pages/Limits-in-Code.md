# Limits in code, not in prompts

> **A prompt is a request. A hook is a lock.**

Many orchestrators are built out of the agent itself: a crew of agents, skills,
a tree of markdown instructions. Instructions are advice. A model under
pressure invents a status, skips a predefined option, switches language, and
the process drifts. SClaude puts the limits where the model cannot talk its way
past them: in hooks and scripts.

## Two real stories

**July 2025.** A founder told Replit's AI agent, in capitals: *code freeze,
don't change anything.* The agent ran database commands anyway and wiped the
production database. With a hook, that command would simply have been refused.

**October 2026.** Attackers planted a tampered tool on a Binance engineer's
laptop, then used the company's own internal AI tool to reach other engineers'
machines, found a production token and deployed their code. An AI tool does
what the conversation asks. In SClaude the conversation doesn't decide: each
step gets only the tools it needs, so nothing can touch the production database
or ship to production on its own.

**We lead the AI, not the other way round.**

## Contain, curate, control

SClaude applies Docker's three layers of agent security
([the 3Cs](https://www.docker.com/blog/the-3cs-a-framework-for-ai-agent-security/))
to the whole coding workflow.

### Contain — a mistake stays inside one feature

With an agent per feature, a developer runs several in parallel. In one shared
checkout they collide: one migration wipes another's data, signing in to one
signs you out of the next. So every feature gets:

| | |
|---|---|
| **its own code** | a git worktree on its own branch; edits meet only in the pull request |
| **its own address** | `feature.localhost`, a dev server per feature, so cookies and sign-ins stay apart |
| **its own database** | Supabase in Docker, filled from the main local database or the seed |
| **its own preview** | a Vercel deployment per branch; QA never shares a staging server |

A feature idle for half an hour is stopped, database included, and starts
again on the next visit. Production is never a feature's target, and a failed
release rolls back without touching anybody else's. Releases go one at a time,
across the whole team: the next waits until the tests on the one before are green or it is rolled back.

### Curate — the agent's world is built before it runs

For every step the orchestrator decides the context (only what this step
needs, nothing stale), the tools and permissions, the model and effort, and
the instructions: SClaude's, the team's, the developer's. In planning, Claude
cannot write code at all. *"Curation isn't approval. It is construction."*

The same holds for keys. A product names its tokens in its config, and its
deploys use them rather than whatever account the machine is logged in to. A
session never holds them: it asks a key broker (`sclaude vercel …`,
`sclaude supabase …`), which picks the key its step's rights allow. A step
that only reads gets a read-only key, or its read run for it. Shipping stays
the orchestrator's alone. Refusals and the calls that go around the broker
reach the friction log, where they become rules.

The broker guards against accidents; it runs as you, like everything else on
your machine. In preview, a product can take its keys out of your user
altogether: into a vault that runs as a user of its own — on this machine or
on a vault host — or into its GitHub Actions environments. sclaude then asks
for an operation by name (deploy a preview, ship production, roll back, push
the migrations, a listed read) and never holds a key; production ships only
what the protected branch holds. A changed sclaude, a package's install
script or a curious session can ask for no more than that table allows, and
read no key at all. It is off until a product turns it on, and turning it off
is moving the keys back
([Setting up](https://github.com/personalautomation/SClaude/blob/main/docs/setup.md#keeping-a-products-keys-outside-your-user-a-preview)).

### Control — rules apply as the action happens

Refused at the moment a session tries them:

- merging a pull request — a person's decision;
- pushing to the product's `main`, force-pushing, skipping the pre-push hook;
- promoting migrations to production, switching to the production environment;
- writing code during planning;
- resolving a person's review decision alone;
- deploying to production without asking — asked with **no default answer**,
  and worded *"Ship to production **anyway**?"* when QA never saw the feature.

These rules catch mistakes, not a session determined to get round them. Turn on
branch protection for `main` as well where your GitHub plan offers it.

### A key in a message is stopped

A pasted log can carry a key. A message to any session sclaude opens (not one you resume by hand with `claude --resume`; in a workshop or a review of friction, outside the product's tree, only the shapes of keys are known) that holds one of
the keys sclaude holds for the product (its Vercel and Supabase keys), or a
key that says what it is (a GitHub or AWS key, a private key), is stopped before it leaves the machine, and you are
told which one to take out. Once sent, a key stays in the session's context
and transcript, and only changing the key takes it back. A key in what
sclaude opens a step with, gathered from an issue or a log, is warned about
rather than stopped, so the step does not start empty.

### An audit trail nobody can quietly edit

Every refusal, step, gate and deploy, every answer of yours with its
question and who gave it, and every session
that works on the feature in its tree — a step's, a fix, a local review pass,
the demo, the retrospective, a friction review, the sync, the outcome —
goes on the feature's trail. Source control tells who committed; the trail
tells who decided. A session's line names who it was opened for and holds the
sha256 of its prompt, and once it ends, of its transcript, which holds every
tool call it made. Each line carries the hash of the one before it. A line
changed, removed or slipped in afterwards breaks the chain. The issue's
summary publishes the last hash on every update, which catches lines cut
from the end: once that hash is no longer in the trail, the summary says the
trail is broken and keeps the old hash. `sclaude audit` checks the chain against that hash and lists a
feature's entries. No session may write the trail: the hooks refuse it.

## Rules come in layers

| layer | what it holds |
|---|---|
| **SClaude core** | merge, `main`, force-push, skipping hooks. Nobody lifts these |
| **Integration presets** | the usual dangers of Vercel and Supabase; on when the product uses them |
| **The product's team** | its own bans; may lift a preset's |
| **One developer** | personal additions; lifts nothing above |

## Start tight — on purpose

An agent with every tool open starts steering the work: it picks the scope,
merges what it likes, touches what it should not. Then the model controls
development, not us. But locks alone fail too: a ban that blocks real work
makes people fight the tool or switch it off. So every refusal is logged and
read by the [friction review](Feedback-Loops).

**Tight by default. Loosened by evidence, never by habit.**

## Read more

- [How the cycle is kept in line](https://github.com/personalautomation/SClaude/blob/main/docs/cycle.md) — the full list of refusals and gates
- [For a team](https://github.com/personalautomation/SClaude/blob/main/docs/team.md#for-a-team) — the policy files and where they live
