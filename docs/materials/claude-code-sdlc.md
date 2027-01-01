# Claude Code SDLC: a team's development cycle built on Claude Code

https://sclaude.dev/materials/claude-code-sdlc.html · updated 2027-01-01

Claude Code can plan, write, test and review. A team that wants a release cycle out of it still has to decide who starts each step, what a step hands the next, and where a person says yes. This guide maps Claude Code's features to the steps of a development cycle, shows what has to be built between them, and walks one open-source cycle through a real feature — with the videos, the review maps and the numbers.

## What a Claude Code SDLC is

A Claude Code SDLC, or Claude SDLC for short, is a software development life cycle in which Claude Code does the work at every step, from the requirement to production, and the steps are joined into one process the whole team follows. It is an [AI SDLC](https://sclaude.dev/materials/ai-sdlc.html) with one agent chosen: the same ideas, built from the parts Claude Code actually has.

The difference from "the team uses Claude Code" is who owns the path. When each developer opens Claude Code in their own way, there are as many processes as developers: one plans first, another goes straight to code, a third reviews by eye. In a Claude Code SDLC the path is shared: every feature is planned, built, reviewed and released the same way, the rules are the same for everyone, and a person approves at the same points. That is [agentic development](https://sclaude.dev/materials/agentic-development.html) made a team's habit rather than a developer's.

What a Claude Code SDLC is for and why, in seven minutes: the problems of AI coding in a team, and one fixed path from issue to production.

## Why a team needs one

Agents made writing code fast; they did not make releases fast. When coding speeds up, [review becomes the bottleneck](https://sclaude.dev/materials/ai-code-review.html#why-review-becomes-the-bottleneck), changes grow, and [a huge delta vibe-coded in one go](https://sclaude.dev/materials/adoption-plan.html#when-business-teams-build-too) lands on a reviewer who cannot hold it in their head. Left alone, every developer builds their own tooling around the agent, and in a few months the team has [a zoo of homemade tools](https://sclaude.dev/materials/adoption-plan.html#two-stories-from-real-teams) and is no longer one team. The question underneath is old: autonomy or standards. A shared cycle answers it the way good engineering always has — a common road, and freedom on it. [How SClaude began](https://sclaude.dev/materials/vibe-coding-story.html) tells that story from the inside, and [a transformation, before and after](https://sclaude.dev/materials/transformation-without-a-program.html) shows what changes in a team once the cycle runs.

## The Claude SDLC, step by step

A step is useful to the team only when the next one can start from its result. So each step needs three things: the work Claude does, a result it leaves behind, and a clear rule for when it is done.

| Step | What Claude does | What it leaves for the next step | When it is done |
|---|---|---|---|
| 1. Plan | Reads the issue and the code, asks what is unclear, writes the plan. | A plan with acceptance criteria | A person approves it |
| 2. Code | Builds from the plan and writes the tests. | A branch with passing tests | The tests are green and a person has tried the result |
| 3. Review | Reads the change in a fresh session and reports problems. Another session fixes them. | A pull request with every finding answered | Nothing important is open |
| 4. Accept | Shows the final version, with the fixes from the review. | Each criterion ticked in the issue | A person ticks the last one |
| 5. Release | Little: merge, deploy and rollback are work for a script. | A release, checked by tests | A person says yes to the merge and to the release, and production tests are green |
| 6. Learn | Reads what happened and proposes a better rule. | A new rule, skill or check | The team accepts the change |

You can try the first three steps by hand today. Use a new session for each one, so that a step starts from the written result and not from a long conversation:

```
# 1. Plan: Claude changes nothing until you approve, then saves the plan
claude --permission-mode plan "Plan issue 42, with acceptance criteria.
  When I approve the plan, only save it as specs/42.md and stop."

# 2. Code: a new session builds from the saved plan
claude "Build specs/42.md on a new branch. Every criterion needs
  a passing test. Commit when the tests pass."

# 3. Review: try the result yourself, then a new session reads the change
claude "Run /code-review on this branch and save what it finds
  as specs/42-review.md. Fix nothing."
```

One more session fixes what is in `specs/42-review.md`, deletes that file and opens the pull request.

This works for one person and one feature. In a team, somebody has to start each step, check its result and keep the rules the same for everyone. The rest of this guide is about that.

## What Claude Code gives each step

Claude Code already has a part for almost every step of the cycle. Most teams use a few of them; a cycle uses them together.

| Step | Claude Code's part | What it does there |
|---|---|---|
| Context | [CLAUDE.md](https://sclaude.dev/materials/claude-md.html), [AGENTS.md](https://sclaude.dev/materials/agents-md.html), MCP servers | The project's rules and conventions, read at every session; access to the issue tracker, the docs and the database. [Context engineering](https://sclaude.dev/materials/context-engineering.html) is the craft of choosing what goes in; [the templates](https://sclaude.dev/materials/agents-md-templates.html) are a start. |
| Plan | Plan mode | Claude reads the code and writes the plan without changing a file; a person approves it before the build. [Spec-driven development](https://sclaude.dev/materials/spec-driven-development.html) turns the plan into criteria the next steps are checked against. |
| Code | Subagents, skills, git worktrees | Focused agents for parts of the job, repeatable procedures as skills, and a separate working tree per feature, so parallel work does not collide. [When a chain of agents pays off](https://sclaude.dev/materials/multi-agent-development.html), and when it does not. |
| Test | The agent runs the suite | Tests written with the code, run before the step may end. [AI test generation](https://sclaude.dev/materials/ai-test-generation.html) covers what to ask for and what to distrust. |
| Guardrails | [Hooks](https://sclaude.dev/materials/hooks-as-guardrails.html), permissions in `settings.json` | A hook runs before an action and can refuse it; permissions allow and deny tools and commands. A rule in a hook holds where a rule in a prompt is only advice. |
| Review | A review skill, the GitHub Action | A fresh session reads the change and posts findings, on the developer's machine or on every pull request in CI. [AI code review](https://sclaude.dev/materials/ai-code-review.html) explains the setup. |
| Automation | Headless mode (`claude -p`) | Claude Code run from a script or a pipeline, with no one at the keyboard — also [at night, on a backlog](https://sclaude.dev/materials/unattended-agent-work.html). |
| Models and cost | Model choice, an [LLM gateway](https://sclaude.dev/materials/llm-gateway.html) | Which model does which step, and where the traffic goes. [Six habits that cut token costs](https://sclaude.dev/materials/cutting-agent-token-costs.html) add up over a cycle. |
| Learning | CLAUDE.md, skills, hooks again | A mistake made twice becomes a rule, a skill or a check that the next session starts with. |

Together these parts are the [harness](https://sclaude.dev/materials/harness-engineering.html): the environment the agent writes code in. The harness decides more about the result than the model does.

## What Claude Code leaves to the team

Each of those parts works inside one session. A cycle is everything between the sessions, and that is what Claude Code does not decide for you:

- **Who starts the next step.** A plan approved at six in the evening waits until somebody opens a terminal and asks for the code. Each hand-over that needs a person is a queue.
- **What a step hands the next.** The plan, the acceptance criteria, the branch, the review threads still open: if they live in one session's context, the next session starts without them.
- **When a step is done.** A model saying "done" is not a result. Green tests, a passed review and a person's acceptance are, and something has to check them before the next step starts.
- **Which rules apply where.** Planning should not write code; review should not merge; nobody's session should push to main. The same hook does not fit every step.
- **Where people say yes.** The plan, the accepted behaviour, the merge and the release are the team's calls. The cycle has to stop there, and ask on whatever device the person has with them.
- **What it costs and what it gives.** Tokens, time per step, how many times a person had to step in, and the delivery numbers before and after.

Claude Code is the engine. A cycle is the road: the order of the steps, the gates between them and the record of what happened. And a road needs someone to look after it: [a harness needs a developer's hands and a manager's eyes](https://sclaude.dev/materials/a-harness-needs-a-manager.html).

## Three ways teams build it

1. **Conventions**A shared CLAUDE.md, a few skills and a written process everyone agrees to follow. Cheap to start, and it lasts until the first deadline: nothing makes a session follow it.
2. **Homemade scripts**Each developer wraps Claude Code in scripts of their own. Fast for that developer, and after a few months the team has as many processes as people, and no shared numbers.
3. **A shared orchestrator**One script owns the path: it starts a fresh Claude Code session for each step that needs one, with its own instructions and rules, checks the result, and hands over to the next. A script, because a model running the flow will sooner or later invent a new status, switch languages or ignore the options it was given, however many warnings the prompt carries in capitals. [The approaches compared](https://sclaude.dev/materials/orchestrator-vs-agent-swarm.html) sets it next to agent swarms and a single agent.

## A real feature through the cycle

SClaude is an open-source orchestrator for exactly this: a Claude Code SDLC for a team. It grew out of a startup's own work and [is now public](https://sclaude.dev/materials/sclaude-is-public.html). Here is one feature taken through it, start to finish, on a demo project:

A real feature, start to finish: planning and coding with the friction log, then the pull request, AI review, production, the checks after the release and the clean-up. Built on a separate demo project, since a client's code is not for showing.

A feature goes through the same steps every time. The script starts a Claude Code session for each step that needs one, and does the merge and the deploy itself:

1. **Plan** — in plan mode, from a line typed in the terminal or on a phone, or from an issue the team already has. A person approves the plan and its acceptance criteria.
2. **Code** — in the feature's own worktree, with its own dev server and, where the project has them, its own database and preview. The step ends on green tests and on the person's acceptance of the behaviour, not on Claude saying it is finished. A feature too big for one go is [built in parts](https://sclaude.dev/materials/big-features-in-parts.html), shown part by part and accepted once.
3. **Pull request and review** — a review on every change, on GitHub or on the developer's machine, round after round until it finds nothing substantive; the findings are fixed by fresh sessions.
4. **Merge and deploy** — done by the script, once a person has ticked the acceptance criteria on the final version and said yes, by the project's rules, with a rollback that refuses to undo somebody else's release.
5. **Retrospective** — after each feature, and a friction review after each step: what got in the way becomes a fix to the rules the next feature starts with.

The same cycle at a glance, with a real feature played over it: each step lit in turn, its clock, the way it took, and what it cost. [The full process map](https://sclaude.dev/materials/ai-development-process-bpmn.html#the-full-map-every-lane-and-every-command) has every lane and every way back.

> #### In SClaude
>
> The rules are hooks, set per step: the planning session cannot write code, no session can push to main or touch production by itself, and every refusal is logged so the retrospective sees it. The questions a step asks reach the person's phone — [built on a laptop, run from a phone](https://sclaude.dev/materials/laptop-to-phone.html) — and the decisions behind each step follow [Anthropic's playbook, play by play](#anthropic-s-playbook-play-by-play).

## Anthropic's playbook, play by play

Anthropic's [AI-native SDLC playbook](https://claude.com/resources/articles/the-ai-native-sdlc-playbook) puts the problem in one line: "Build is no longer the constraint — the human-speed steps around it are." It says how a team should work with coding agents, play by play, without how to build it. Here is how each play is built in SClaude:

| Play | The playbook | How it is built |
|---|---|---|
| Plan | "With a solid plan, the implementation is often a single pass." | A person approves the plan and its criteria; the build starts fresh from it. Late changes update the issue, the plan and the criteria together. |
| Build | "A skill is a control, though an advisory one." | So the rules live in hooks, in layers. Each feature gets its own worktree, dev server and, where the project has them, database and preview. |
| Test | Claude checks its own work. | Regression is a script: the same result every time, at zero tokens. A step ends on green tests, not on a model saying "done". |
| Evals | "When Claude makes a mistake twice, the correction goes into CLAUDE.md." | Nobody has to notice the second time: a friction review after each step and a retrospective after each feature count it. Hooks and prompts are tested on every change. |
| Deploy | The agent "may act up to the production gate and cannot pass it." | Merge, deploy and rollback are done by the script, strictly by the project's rules. |
| Maintain | Watch production. | Hosting and database platforms already do it well, so SClaude plugs into them instead of copying them. |

## Review you can see

Review is where a Claude Code SDLC wins or loses its time. An AI review never runs out of things to say; the hard part is knowing when another round is worth it. [AI code review](https://sclaude.dev/materials/ai-code-review.html) sets the rules — agents read, people merge — and SClaude draws every review as a map, so a person sees in a glance where the rounds went.

![The review map by file: columns are the changed files, rows are review rounds, and coloured icicles grow down where the review keeps finding things in one place](https://sclaude.dev/media/notes/review-map-by-file.jpg)

The map by file, a treemap of the change: width is the code, file by file; each row down is a round, with its time, findings and cost. An icicle is one problem's lineage — a fix, then the fix of that fix — and a deep one means the place needs a decision, not another round. This feature: fourteen rounds for $23.55, 52 threads fixed, 3 declined, five times a person stepped in.

![The review map by thread: each row a place in the code, each column a round, with lines showing which finding grew from which fix](https://sclaude.dev/media/notes/review-map-by-thread.png)

The same idea by thread, on another feature. A short line that ends is a problem solved; a long line through ten rounds is the review circling one place; dotted links show a decision citing an earlier one.

What the maps taught us — cut the change into review blocks, put the manuals last, stop when the icicles stop growing — is in [AI review that knows when to stop](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html).

## Measure it

A cycle that nobody measures is a belief. Two sets of numbers matter: the delivery numbers the team already knows — [DORA metrics](https://sclaude.dev/materials/dora-metrics.html): lead time, deployment frequency, change failure rate, time to restore — and the numbers of the agent's work itself: [the share of commits written by the agent, a person's minutes per hour of its work, actions between interventions, cost](https://sclaude.dev/materials/ai-impact-metrics.html).

![SClaude's metrics page: sessions, tokens, spend, lines edited, production deploys, features finished and a health index, counted without anyone filling a field](https://sclaude.dev/presentations/src/img/dora.webp)

SClaude's metrics page for one product: counted from the features themselves, with no field for anyone to fill in.

## Where to start

1. **Write the path down**The steps a feature goes through today, who decides at each one, and what counts as done. That is the cycle you will automate; inventing a new one at the same time doubles the risk.
2. **Move the rules into hooks**Take the three rules that matter most — no push to main, no change to production, no code before an approved plan — and make them hooks, not lines in CLAUDE.md.
3. **Join two steps first**Plan and code are the usual pair: an approved plan starts the build by itself, and the build ends on tests. Add review next, then the release.
4. **Measure before and after**Lead time, change size, review time and rework, from git, before the first change to the process. [The 13-week adoption plan](https://sclaude.dev/materials/adoption-plan.html) lays out the whole pilot, and [the pilot templates](https://sclaude.dev/materials/pilot-templates.html) give the script, the table and the documents for it.

To see the whole system before deciding, [SClaude in depth](https://sclaude.dev/materials/sclaude-in-depth.html) is the deck on how it works, and [your roadmap](https://sclaude.dev/roadmap.html) turns all of this into a plan for your team.

## Questions

**Which SDLC steps can Claude's agents do?**

Planning, coding, writing tests, reviewing and fixing what the review found. They can also record a demo and propose better rules after a feature. People approve the plan, accept the behaviour and decide on the merge and the release. Deploy and rollback are safer as a script, which does the same thing every time.

**What is an agentic SDLC with Claude?**

Another name for a Claude Code SDLC: a development cycle where Claude's agents do the work at each step, and people decide at fixed points. What matters is the process between the steps, not how many agents run at once. [The approaches compared](https://sclaude.dev/materials/orchestrator-vs-agent-swarm.html) shows why more agents do not replace it.

**Is a Claude Code SDLC different from an AI SDLC?**

An AI SDLC is the idea: agents at every step, joined into one process. A Claude Code SDLC is that idea built with one agent, so its parts are concrete — CLAUDE.md for context, plan mode for planning, hooks for rules, headless runs for automation. The same cycle could be built around another agent, with other parts.

**Do I need an orchestrator, or is Claude Code enough?**

For one developer on one feature at a time, Claude Code with a good CLAUDE.md, a few skills and hooks goes a long way. An orchestrator starts to pay when several people or several features run in parallel, when the steps should follow each other without someone starting each one, and when the team wants the same rules and the same numbers for everyone.

**Does Anthropic describe a Claude Code SDLC?**

Anthropic's [AI-native SDLC playbook](https://claude.com/resources/articles/the-ai-native-sdlc-playbook) describes how a team should work with coding agents, step by step, with Claude Code's features in each. It describes where to go, not the tooling that joins the steps; [the playbook, play by play](#anthropic-s-playbook-play-by-play) above shows one way to build it.

**How long does it take to bring a team onto it?**

A pilot that proves it on real backlog tasks takes about thirteen weeks: two of diagnosis and a baseline, two to build the first harness, then real features through the whole cycle and the numbers before and after. [The adoption plan](https://sclaude.dev/materials/adoption-plan.html) lays it out week by week.

**Is SClaude free?**

Yes. It is open source under the MIT licence: use it for your company, your clients or a commercial product, and change it however you like. It needs Claude Code and a GitHub repository.
