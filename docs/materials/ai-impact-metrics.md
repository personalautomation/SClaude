# Measuring the effect of AI on development

https://sclaude.dev/materials/ai-impact-metrics.html · updated 2026-11-25

A month after agents arrive, every activity chart goes up and everyone feels faster. Neither says whether users get working changes sooner. This article covers what to measure instead, how to set up a before-and-after comparison, and how to report it to leadership.

## Why the first month's numbers mislead

After agents arrive, pull requests multiply, commits get bigger, and developers say they are faster. All three can be true while releases stay where they were, or get worse, because the extra output piles up in review, in rework and in fixes after release.

How fast it feels is a poor guide. In [METR's 2025 randomized study](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/), 16 experienced open-source developers worked on 246 real tasks in their own repositories, each task randomly allowed or not allowed to use AI. They expected AI to make them 24% faster. They were 19% slower with it, and afterwards still believed they had been 20% faster. The study used early-2025 tools on large, familiar codebases, so the number itself should not be generalized; METR's [February 2026 update](https://metr.org/blog/2026-02-24-uplift-update/) sees signs of a speed-up with newer tools but calls the estimate unreliable, because developers who expect big gains increasingly decline to work without AI. The durable lesson is the gap between perception and measurement.

So measure, on the same team, before and after: how fast changes reach users, whether quality held, and how the work feels to the people doing it.

## Metrics that track the rollout, not the effect

These figures are easy to collect, and that is why they show up in rollout reports. Each tells you that AI is being used, not that delivery improved.

| Metric | What it actually shows | Why it misleads as an effect |
|---|---|---|
| Lines of code, or the share written by AI | Volume | More code is not more value; generated code inflates it at no cost. |
| Pull requests and commits | Activity | [Faros AI](https://www.faros.ai/blog/ai-productivity-paradox-report-2025) saw 98% more merged pull requests on high-adoption teams, with no significant company-level gain in delivery or quality. |
| Suggestion acceptance rate | How often a developer pressed Tab | Accepted code may be rewritten a minute later, or cause a bug a month later. |
| Active users, licenses in use | Adoption | Useful to know whether the rollout reached people; silent on outcomes. |

Keep them for steering the rollout if you like. Do not put them in the report that answers "did it work".

## Three frameworks: DORA, SPACE and DevEx

Three established frameworks cover what the activity figures miss. They are complementary: one measures delivery, one guards against measuring a single dimension, and one asks where the friction is.

| Framework | What it measures | Use it for |
|---|---|---|
| [DORA](https://dora.dev/guides/dora-metrics/) | Change lead time, deployment frequency, failed deployment recovery time, change fail rate, deployment rework rate. | The core before-and-after comparison of delivery. See [DORA metrics](https://sclaude.dev/materials/dora-metrics.html). |
| [SPACE](https://queue.acm.org/detail.cfm?id=3454124) (Forsgren, Storey et al., 2021) | Satisfaction and well-being, performance, activity, communication and collaboration, efficiency and flow. | Making sure the picture has at least three dimensions, from system data and surveys together. |
| [DevEx](https://queue.acm.org/detail.cfm?id=3595878) (Noda, Storey, Forsgren, Greiler, 2023) | Feedback loops, cognitive load, flow state. | Seeing where the work moved: agents cut the wait while writing but can lengthen the wait for review. |

DORA's own research is a reminder of why all three matter: in the [2025 report](https://cloud.google.com/blog/products/ai-machine-learning/announcing-the-2025-dora-report), AI adoption went with higher delivery throughput but still with lower stability. A report that showed only throughput would have missed half the story.

A DevEx survey at the start and end of a pilot is cheap: five to ten questions on how long people wait for builds, tests and reviews, how often they are interrupted, and how hard it is to understand the code they change. Use it to find where the work got stuck, not to measure speed.

## AI metrics worth adding

On top of the frameworks, a few figures say how much the agents themselves contribute and at what price:

- **Agent changes merged without manual edits.** The share of agent pull requests that a person accepted as they were. The most direct sign that the agents have the context and rules they need.
- **Manual edits after the agent.** Commits by a person on an agent's branch before merge. Each one is a cause to look for: a missing rule, check or requirement.
- **Defects and rollbacks from agent changes,** compared with those from changes people wrote. Without this, a faster lead time can hide a quality drop.
- **Review rounds before acceptance.** How many times a change went back. Rising rounds mean review has become the queue.
- **Cost per task.** Model spend, from gateway logs or provider bills, divided by delivered tasks. Add the hours spent maintaining the harness.

Our running example: the agent fixes a renewal-billing bug, but a reviewer has to rewrite the date logic because it used the server's time zone. That is one manual edit, one review round more, and a cause ("no rule for time zones in billing") to fix in the harness so the next date bug comes out right the first time.

> #### In SClaude
>
> The metrics page draws these figures from real cycles with nobody filling anything in. Among them: autonomy (tool calls per human input), the share of commits Claude wrote, and what a feature, a deploy or a pull request cost, week by week; the review counted per feature — rounds, threads, and the share closed without a fix or still open; and how much a person had to step in for what Claude did. Next to them are the four DORA keys with rework and hotfix rates, and quality figures such as escaped defects and regressions green first time.

![SClaude's metrics page: share of commits written by Claude, a person's minutes per hour of Claude's work, actions between interventions, cost and a health index](https://sclaude.dev/presentations/src/img/dora.webp)

AI figures beside the delivery ones: the share of commits an agent wrote, how many actions it takes between a person's interventions, and a person's minutes per hour of its work.

## Setting up the measurement in a pilot

1. **Choose the teams**The pilot team, and if possible a comparison team that keeps working as before. A comparison separates the effect of agents from a good quarter.
2. **Take the baseline**Two to three months of history from git and CI (the [git baseline script](https://sclaude.dev/materials/pilot-templates.html) gives most of it), process figures such as review wait and change size, and a DevEx survey.
3. **Agree how numbers are used**Metrics describe the team and the process, never individuals. Say so in writing, before the first figure is shown.
4. **Remove targets that punish trying**A defect target, for instance, makes people avoid anything new. Suspend it for the pilot team while the pilot runs.
5. **Review weekly**Trends, manual edits after agents, and which defects trace back to a gap in the spec. The point is to adjust the harness, not to grade the week.
6. **Compare after two to three months**Against the team's own start and against the comparison team. Account for seasonality and for a different mix of tasks.

> Ranking individuals by AI usage backfires: people optimize the ranking instead of the work. Keep figures at team level; if individuals look at their own numbers, let it be privately and for their own use.

> #### In SClaude
>
> SClaude's metrics start counting from its own first feature, so a team takes its "before" from git history with the [baseline script](https://sclaude.dev/materials/pilot-templates.html). For individuals SClaude offers a private mirror rather than a leaderboard: after each feature the developer can replay it on the process map, step by step with its minutes, inputs and cost, and a private retrospective names what could go better.

## Reporting to leadership

Leadership has three questions. Answer them in this order, each against the baseline:

1. **Did changes reach users sooner?** Lead time and deployment frequency, before and after.
2. **Did quality hold?** Change fail rate and rework, before and after.
3. **What did it cost?** Model spend, team time spent on the harness, and the ongoing maintenance it needs.

Then two short sections: the share of changes agents now make and their effect on quality, and what changed in the work itself — where waiting moved, what the team stopped doing, what it still does by hand and why. A one-page report with these five parts answers more than a dashboard of activity charts. If you are planning such a pilot, the [roadmap](https://sclaude.dev/roadmap.html) describes how to set one up.

## Questions

**How do we measure developer productivity after introducing AI?**

Compare delivery outcomes on the same team before and after: DORA's lead time, deployment frequency, change fail rate, recovery time and rework, plus process figures such as review wait. Add AI-specific figures and a short developer-experience survey.

**Why not count pull requests or lines of code?**

They measure activity. Agents raise both cheaply, and large studies of AI adoption have seen pull request counts climb with no matching gain in delivery or quality.

**What is DevEx?**

A framework by Noda, Storey, Forsgren and Greiler that looks at developer experience through three dimensions: feedback loops, cognitive load and flow state. It is measured mostly by survey, and shows where work gets stuck.

**How long until the effect shows?**

Plan on two to three months. The first weeks mix the learning curve with real change, and delivery figures need enough releases to be stable.

**How do we calculate the ROI of AI coding tools?**

Set what it cost against what changed, both against the baseline. The cost is model spend and licences, plus the team's time building and maintaining the harness. The return is in lead time and deployment frequency for speed, change fail rate and rework for quality, and the cost per delivered task. Pull requests and lines of code are not a return: they rise from the first day whatever happens to delivery.

**What should we report to the board about AI in engineering?**

Three answers, each against the baseline: did changes reach users sooner, did quality hold, and what did it cost. Then the share of changes agents now make, and what changed in the work itself. One page with these parts answers more than a dashboard of activity.
