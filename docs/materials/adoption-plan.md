# Bringing AI agents into development: a 13-week plan

https://sclaude.dev/materials/adoption-plan.html · updated 2026-12-19

Licenses alone do not make a team faster. This plan takes one team from a readiness check to a measured result in thirteen weeks: what to decide first, what to do each week, what failure looks like early, and how to decide on the next team.

## What the research says

The studies disagree on the size of the effect because they measure different things: completed tasks, time on a task, merged pull requests, or delivery outcomes for the whole team. Read together, they still point the same way.

| Study | What was measured | Finding |
|---|---|---|
| [Cui et al., three field experiments](https://papers.ssrn.com/abstract=4945566) | 4,867 developers at three companies, GitHub Copilot | 26% more completed tasks (with a wide error); less experienced developers gained most. |
| [Google, randomized trial](https://arxiv.org/abs/2410.12944) | 96 Google engineers, one enterprise task | About 21% less time, with a large confidence interval. |
| [METR, 2025](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/) | 16 experienced developers, 246 tasks in their own open-source repositories | 19% slower with AI allowed. They expected to be 24% faster and afterwards still believed they had been 20% faster. |
| [METR, February 2026 update](https://metr.org/blog/2026-02-24-uplift-update/) | 57 developers, over 800 tasks, from August 2025 | The original developers came out about 18% faster and the new ones about 4%, neither result statistically significant. The authors call it weak evidence: developers who expect big gains increasingly refuse to work without AI. |
| [Faros AI, September 2026](https://www.faros.ai/blog/ai-speed-trap-takeaways) | A year of telemetry from 22,000 developers in 4,000 teams | With adoption deepening, time in QA rose 300.6%, pull requests grew 71.8% and monthly incidents 125.4%; pull requests merged without review rose 76.3%. |
| [LinearB, 2026](https://linearb.io/blog/8-million-prs-engineering-productivity) | 8.1 million pull requests from 4,800 teams | Pull requests written by AI waited over 16 hours for a reviewer to start, against about 200 minutes for the others; 32.7% of them merged within 30 days, against about 84.5%. |
| [Faros AI, 2025](https://www.faros.ai/blog/ai-productivity-paradox-report-2025) | Telemetry from over 10,000 developers in 1,255 teams | High-adoption teams completed 21% more tasks and merged 98% more pull requests; review time rose 91% and pull requests grew 154%. No significant link to company-level delivery or quality. |
| [DORA, 2024](https://cloud.google.com/blog/products/devops-sre/announcing-the-2024-dora-report) | Survey of delivery performance | As AI adoption rose, estimated throughput fell 1.5% and stability fell 7.2%. |
| [DORA, 2025](https://cloud.google.com/blog/products/ai-machine-learning/announcing-the-2025-dora-report) | Nearly 5,000 professionals | 90% use AI at work. AI adoption now goes with higher throughput, but still with lower stability. |
| [Stack Overflow survey, 2025](https://survey.stackoverflow.co/2025/ai) | Developer attitudes | 46% distrust the accuracy of AI tools, 33% trust it; 66% name "almost right, but not quite" as their top frustration. |

Three conclusions matter for a plan. First, the speed-up in writing code is real, but it does not reach releases unless the process around the code changes. Second, people's sense of their own speed-up is unreliable, so measure from git and CI, not from a survey of how fast it feels. Third, since AI amplifies what is there, check the team's engineering basics before adding agents.

## A goal first, then a readiness check

### Set a goal that measures an outcome

A goal decides what the pilot optimizes. Usage goals are easy to hit and say nothing about the result.

| Goal that misleads | Why | Goal that works |
|---|---|---|
| Every developer uses AI daily. | Usage is not effect; it can be hit without any change in delivery. | The pilot team's lead time for changes falls against its baseline. |
| Agents write half of our code. | A volume figure; it rises as fast with bad code as with good. | The share of agent changes accepted without manual edits rises, while the change failure rate does not. |
| We need fewer developers. | The team hears a threat and protects itself; nobody experiments. | The same backlog is delivered in less time. Team-size questions wait for the numbers. |

### Check that the team is ready

The checklist below loosely follows the [DORA AI Capabilities Model](https://dora.dev/ai/capabilities-model/). Give one point per item that is true today.

1. The company has a stated position on AI use that people know about.
2. Security has agreed where code and data may be sent.
3. Changes are small: a typical pull request is reviewed within a day.
4. The test suite runs with one command in minutes.
5. CI builds, tests and lints every pull request.
6. A bad release can be rolled back quickly, without half a day of manual work.
7. Requirements are written down somewhere an agent can read them.
8. Two to three months of delivery figures can be pulled from git and CI.
9. A candidate team owns a service it can deploy on its own, and its lead wants to take part.
10. Management agrees to suspend defect-based targets for the pilot team while it runs.
11. One to three engineers have time to own the agent rules and checks, and will stay as owners.

**9–11 points:** start. **5–8:** start, but expect the first month to go on the missing basics. **0–4:** fix CI, tests and change size first; agents added now will amplify the problems.

## Choosing the pilot team and first tasks

Pick a team whose result will transfer. That means a service that deploys independently, CI feedback in minutes, a backlog that looks like the other teams' backlogs, a lead who wants to try, and no ongoing emergency. A team on the hardest legacy system teaches you about legacy, not about agents.

Good first tasks are clear and bounded:

- a new endpoint or screen modeled on an existing one;
- an export or report with clear acceptance criteria;
- tests for a module that has few;
- a bug with a reliable reproduction;
- a small change inside one module.

Leave for the second month: changes to contracts other teams depend on, data migrations, large refactors, and anything without written requirements. They can still go through agents later, with a person reviewing the design.

> #### In SClaude
>
> Step 1 does not close until the plan has acceptance criteria. They are written into the issue, every later step works against them, and at QA a person ticks them off there. A task without a clear definition of done is caught at the start instead of after review.

## The 13 weeks

| Weeks | Stage | What happens | Sign it is going wrong |
|---|---|---|---|
| 1–2 | Diagnosis | Map how work moves from issue to release. Take the baseline. Agree data rules with security. Select the first tasks. | No baseline at the end of week 2: the pilot cannot show anything. |
| 3–4 | First harness | Short agent instructions, a spec template, checks in CI, named owners for each. | Rules written "just in case" with no new check behind them. |
| 5 | Launch | Two or three real tasks go through the full cycle, spec to release, with the team. From then on, this is how the team works. | A week later tasks are still done the old way. |
| 6–12 | Run and adjust | Weekly review of manual edits after agents; each becomes a rule, check or spec change. Mid-point figures at week 6. | By weeks 8–9 the share of manual edits is not falling. |
| 13 | Review | Compare with the baseline. Decide about the next team. | The comparison uses different metrics than the baseline did. |

### Roles and time

| Role | Who | Responsible for |
|---|---|---|
| Sponsor | CTO or head of engineering | The goal and its metrics, suspending defect targets, the week-13 decision. |
| Pilot team lead | The team's lead | Choosing tasks, keeping the team on the new process, the weekly edit review. |
| Harness owners | One to three engineers | Agent rules, the knowledge the agents read, the checks; later, launching the next teams. |
| Spec author | Analyst, product owner or developer | Specifications with testable criteria and explicit boundaries. |
| Security | Security team | Where data may go, which tools are permitted. |
| Architect | Internal or external | Reviewing changes that cross module or team boundaries. |

> Harness work done "in spare time" does not get done. Put it in the sprint like any other work. Budget model spend per team too: Anthropic reports that [multi-agent systems use about 15 times the tokens of a chat](https://www.anthropic.com/engineering/multi-agent-research-system).

## Policy, tools and data

### What an AI-use policy should say

A clear, communicated stance on AI is one of the capabilities in DORA's model: what counts most is that people know what is allowed and what is expected. One page is enough if it covers:

- the permitted tools and how to get access;
- data that must never go to an external model: personal data, code and documents under NDA, secrets, other confidential business information;
- accountability: the author of a pull request owns its code whoever wrote it, and agent code gets the same review and checks;
- expectations: try agents on your own tasks, with time set aside for it, and share what works and what fails;
- how metrics are used: to see the process and the team, never to rank individuals;
- whom to ask.

A ready template is in [the pilot templates](https://sclaude.dev/materials/pilot-templates.html).

### Choosing tools and where data may go

| Option | When it fits |
|---|---|
| Cloud coding agents (Claude Code, Codex, Cursor, GitHub Copilot) | Sending code to an external provider is allowed under your contracts and data-protection law (e.g. GDPR). |
| A corporate [LLM gateway](https://sclaude.dev/materials/llm-gateway.html) in front of them | You need one place for logs, budgets per team, key revocation and model routing. |
| Open models on your own servers | Some code or data may not leave your network. Expect lower quality on complex agent work and the cost of running GPUs. |

Combinations are common: a cloud model for most work, a self-hosted one for the sensitive parts. Try candidate models on ten to twenty real backlog tasks before deciding. The choice of agent matters less than it seems: instructions, specifications and checks carry over from one tool to the next.

> #### In SClaude
>
> Part of the policy is enforced rather than written: hooks refuse merging a pull request, pushing to the product's main, promoting migrations to production and deploying without asking, at the moment a session tries. SClaude has no telemetry; what it sends goes to the services you already use, under your own logins: Anthropic, your GitHub, your deploy target and, if you set it up, your own Telegram bot.

## Measuring the result

Measure the pilot team against its own baseline, and against a comparison team if you have one:

- **Delivery:** [DORA's metrics](https://sclaude.dev/materials/dora-metrics.html) — lead time, deployment frequency, change failure rate, recovery time, rework.
- **Process:** time waiting for review, change size, the share of work redone.
- **AI-specific:** agent changes accepted without manual edits, defects traced to them, model cost per task.
- **Experience:** a short survey at the start and the end about where time goes and what gets in the way — not as a measure of speed.

Leave out pull request and line counts; they rise whether or not anything improves. At week 13 the sponsor needs three answers: did tasks reach release sooner, did quality hold, and what did it cost. [Measuring the effect of AI](https://sclaude.dev/materials/ai-impact-metrics.html) covers each figure.

## Why pilots fail, and what comes after

| Symptom | Fix |
|---|---|
| Licenses bought, but few people use agent mode. | Teach on the team's own tasks, with the project's context, not on toy examples. |
| The pilot runs on the hardest legacy system. | Start on a typical service; move to the hard one once the process works. |
| No baseline was taken. | Take it before anything changes; git history gives most of it. |
| Code comes faster, review is unchanged and becomes the queue. | Move the first review pass to an agent and to CI checks; people keep design and risk. |
| Agents produce huge pull requests. | Put a size limit and explicit boundaries in the spec. |
| People fix agent code by hand and move on. | Review manual edits weekly and change a rule or check for each. |
| The agent weakens or deletes tests to get green. | Forbid it in the rules and catch it in CI. |
| The team fears layoffs. | State the goal plainly; keep team-size decisions separate and on numbers. |
| Leadership expects full autonomy within a quarter. | Aim for a stable process with people at checkpoints; extend autonomy step by step. |

### After the pilot

Move the shared rules and checks into a common repository or template. Let the harness owners launch the next team, with the same baseline. Treat changes to shared rules like code: proposed, reviewed, merged. Bring teams in one or two at a time, so each can be supported. If you want help planning the next steps, the [roadmap page](https://sclaude.dev/roadmap.html) is a place to start.

> #### In SClaude
>
> The weekly review of manual edits has a built-in counterpart. A private retrospective after each feature names what to do better, quoting the recording; a friction review after a step hit a limit proposes a rule change. A rule starts as one developer's, moves into the team's rules once it proves itself, and can become part of SClaude's core through a pull request.

A finished feature played back: every step, its clock and its cost, and where a person stepped in. A weekly review starts from replays like this one, not from memory.

## Two stories from real teams

### A zoo of homemade tools

A startup asked me how to get more out of AI in its development. What I found:

- There was no shared process, and nobody shared what they knew.
- Some developers spent over €200 a month on AI. Others used a quarter of a €100 plan. The big spenders were not shipping more. The ones ahead simply understood how the model thinks.
- The AI champions spent about half their time, and the company's tokens, on tools of their own. Each built the same bicycle, and each fell into the same holes. The company ended up with a zoo of homemade bicycles.

What we did:

- **Every local tool went into the company's git, as it was.** "It's ugly." Sure, but when everyone is ashamed of the same thing, you get support, not blame.
- **Step by step, one shared tool** that everyone contributes to. That became SClaude, now open source.
- **Metrics collected automatically**, with no extra work for developers.
- **A replay instead of a leaderboard.** After each feature you replay how it went: minutes, cost, manual interventions, friction. Nobody is compared with anyone else, so a senior who no longer knows every detail of the work has no reason to push back.

Two months later the company was one team again. People shared what they knew. Standards appeared almost by themselves. The tools became the company's capital, not one person's. Your process does not have to run on our tool for this to work.

### When business teams build too

Business people see what AI can do and start to build. A pre-sales team, for example, makes a prototype to show a client. Encourage it, and give full support, with a few small restrictions that are really there to help. Business teams also need help to see what is technically realistic, so that they do not promise a client something that is extremely hard to build, or impossible.

We watched some very creative business ideas being brought into a real product. A few things went wrong:

1. The change was simply too big.
2. It took too many rounds to make everything fit.
3. Edge cases and conflicts with the product's architecture kept appearing on the way.

After many rounds it worked. Each round, the parts that did not fit the product got smaller, until they were gone. But it was not easy. So **do not vibe-code a huge delta** and bring it in at once. Take small steps, and check each one against the product as it is. A harness helps: it asks for a plan and criteria before the code, and it keeps each change small enough to review.

The rest is a manager's job. Business interests, technical limits and people's needs meet here, and we settled it by talking and by understanding what people needed. [A harness needs a manager's eyes](https://sclaude.dev/materials/a-harness-needs-a-manager.html) says more about that role.

## Questions

**How long does a rollout take?**

About three months for the first team: two weeks of diagnosis, two weeks to build a first harness, then two months of real work with weekly adjustments. Later teams go faster because they start from what the first built.

**Which tool should we start with?**

One that security permits, that supports an agent mode, that reads project instructions from the repository, and that can go through a gateway if you need one. The rules, specs and checks you build carry over if you switch later.

**Can we use AI without sending code outside?**

Yes, with open models on your own servers, ideally behind a gateway. Expect lower quality on complex agent tasks than the best cloud models, and the cost of running the hardware.

**How do we know it paid off?**

Compare the pilot team's delivery and quality figures with the baseline taken before it started, and include the model cost per task and the time spent on the harness. Pull request counts do not answer the question.

**Should we train the whole company at once?**

No. Train the pilot team on its own tasks. Company-wide training before a process exists teaches tools, not a way of working.

**How do we roll out AI coding tools to developers without a big program?**

Start with one team whose result will transfer, take a baseline, and run a pilot in which real tasks go through the whole cycle, from spec to release. Licenses for everyone change how fast people type, not how fast changes reach users. What the pilot team learns becomes the rules and checks the next teams start from.

**What should an AI policy for developers cover?**

One page: the permitted tools and how to get access, the data that must never reach an external model, who owns code an agent wrote (the author of the pull request, with the same review and checks), what is expected of people, how metrics are used, and whom to ask. A ready template is in the [pilot templates](https://sclaude.dev/materials/pilot-templates.html).
