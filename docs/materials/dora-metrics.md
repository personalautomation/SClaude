# DORA metrics: measuring delivery speed and stability

https://sclaude.dev/materials/dora-metrics.html · updated 2026-12-09

DORA's metrics are the most widely used way to say whether a team delivers faster without breaking more. This guide gives the current five, how to count each one from data you already have, the mistakes that make them lie, and how to use them to judge a move to agents.

## What DORA is

DORA (DevOps Research and Assessment) is a research program that has surveyed software teams for more than a decade and publishes a report on its findings each year. It started as an independent group, became part of Google Cloud in 2018, and its early work is the basis of the book *Accelerate* by Nicole Forsgren, Jez Humble and Gene Kim. Its guides and reports are at [dora.dev](https://dora.dev/).

The finding that made it famous is that speed and stability are not a trade-off in the data: teams that deploy often with short lead times also tend to fail less and recover faster. That is why the metrics come as a set. A team that tracks only speed will find it, and pay for it in incidents; a team that tracks only stability will find that too, by shipping nothing.

## The five metrics

DORA's software delivery performance is now measured by five metrics in two groups ([DORA's metrics guide](https://dora.dev/guides/dora-metrics-four-keys/)):

| Metric | Group | What it measures |
|---|---|---|
| Change lead time | Throughput | Time for a change to go from committed to version control to deployed in production |
| Deployment frequency | Throughput | Number of deployments over a period, or the time between them |
| Failed deployment recovery time | Throughput | Time to recover from a deployment that fails and requires immediate intervention |
| Change fail rate | Instability | Share of deployments that require immediate intervention, often a rollback or a hotfix |
| Deployment rework rate | Instability | Share of deployments that were unplanned and happened because of an incident in production |

The set has changed over time, which matters when you read older material ([history of DORA's metrics](https://dora.dev/insights/dora-metrics-history/)). In 2023 "mean time to recover" became failed deployment recovery time, so that outages unrelated to a change, such as a data center failure, no longer count against delivery. In 2024 deployment rework rate was added as a fifth metric, and the five were grouped into throughput and instability. Many tools and articles still say "the four keys"; they mean the first four.

## How to count each one

Git and your deploy log give you the throughput metrics almost for free. The instability metrics need you to know which deployments went wrong, which means some link between deployments and incidents. Count each per service first, then take the team's median.

### Change lead time

For each commit that reached production, the time from the commit to the deployment that first shipped it. Report the median and the 85th or 90th percentile; the tail is where stuck work hides. Then split it into stages: coding, waiting for review, review, waiting for release. The total tells you whether you are getting faster; the stages tell you where the time goes. When agents arrive, coding time usually shrinks and waiting for review usually grows, and the total hides both.

### Deployment frequency

Production deployments per week from the deploy log. Count successful deployments only, and decide once whether a redeploy of the same commit counts (it usually should not).

### Change fail rate

The hardest to count honestly, because it depends on knowing that a deployment failed. The minimum that works: every rollback and every hotfix deployment is tagged in CI and linked to an incident or a defect ticket. Change fail rate is the share of deployments followed by such a rollback or hotfix.

### Failed deployment recovery time

For each failed deployment, the time from the failure starting, as near as your monitoring can tell, to production serving correctly again. Report the median. A one-step rollback is the cheapest way to improve it.

### Deployment rework rate

The share of deployments that were unplanned fixes for something already in production. If deployment frequency climbs and rework rate climbs with it, the extra deployments are repairs, not value. That pattern is the first thing to look for after agents start writing most of the code.

## How SClaude counts each one

SClaude builds a metrics page for each product from what its cycles left behind: the hosting's list of production deployments, git, the pull requests, and one record per finished feature. Nobody fills in a field. The figures cover the last 30 days, all but production suite green below, and take the median where they are a time; each one shows on hover why it matters, what to aim for and how it is counted. On the page three of the five go by their earlier names: lead time for changes, change failure rate and time to restore. The fifth is simply rework rate.

| Metric | Counted from | How | Aim |
|---|---|---|---|
| Deployment frequency | The hosting's production deployments | Deployments that went live, as a weekly rate. A build that failed, or was replaced before it went live, does not count. | Daily (Elite), weekly (High) |
| Change lead time | Git, pull requests, deployments | For each commit a deployment shipped for the first time, from the first commit of its pull request (or the commit itself, if it went to `main` directly) to the deployment going live. Each deployment is compared with every earlier one, so a redeploy after a rollback ships nothing new. The median, with the 90th percentile beside it. | Under a day |
| Change fail rate | Deployments and rollbacks | Deployments after which production was rolled back, over all production deployments. A rollback is found by the incident comment SClaude writes on the feature's issue when it rolls production back. | 5% or less |
| Failed deployment recovery time | Rollbacks | For each rollback, from the deployment that was serving production to the rollback's incident comment. No rollbacks leaves it blank, not zero. | Under an hour |
| Deployment rework rate | Deployments, pull requests, commits | A deployment is rework when every change in it fixed what was already in production: a later pull request of a feature that had shipped, a pull request from a `fix/` branch, or a fix committed straight to `main`. A `fix:` commit inside a new feature's own pull request is that feature's work. | Under 10% |

Beside the five, the page keeps the figures that explain them: the **hotfix rate** (deployments followed within 24 hours by one carrying a fix), **batch size** (commits a deployment put on production for the first time), **days with a deploy** and **time between deploys**, and **production suite green**, the share of production regressions that passed right after a feature shipped, over every finished feature, which stands in for DORA's reliability.

Lead time is split into a pull request's stages, so the page says where the time went: **coding** (first commit to the pull request opening), **pickup** (to its first answer, a review bot's included), **approval**, **merge**, and **deploy** (merge to the first production deployment carrying it). A closing list on the page names what it cannot measure, and why.

![SClaude's metrics page: sessions, tokens, spend, lines edited, production deploys, features finished and a health index, counted without anyone filling a field](https://sclaude.dev/presentations/src/img/dora.webp)

SClaude's metrics page for one product: counted from the features themselves, with no field for anyone to fill in.

## Benchmarks, and why your own baseline matters more

DORA's reports have grouped respondents into performance clusters, from low to elite, with ranges for each metric. These are useful for a rough sense of where you stand, but the clusters and their boundaries change from year to year as the survey population changes. The 2025 report went further and described seven team profiles, each with its own mix of performance, stability and well-being, rather than one ladder ([Google Cloud's announcement of the 2025 report](https://cloud.google.com/blog/products/ai-machine-learning/announcing-the-2025-dora-report)).

For a decision inside your company, compare a team with itself. Take two or three months of history before a change as the baseline, and judge the change by the trend against it. Comparing your payments team with another company's marketing site tells you little; comparing your payments team in March with your payments team in June tells you whether what you did in April worked.

## What to add beside DORA

DORA tells you the outcome. A few process metrics tell you why it moved, and they come from the same git and code-host data:

- **Pull request size**: median lines and files changed. Large changes are slower to review and riskier to deploy, and agents tend to make them larger.
- **Time to first review and review time**: where waiting accumulates once coding gets faster.
- **Open pull requests per person**: a review queue growing faster than people can read.
- **Short-term rework**: the share of new code rewritten or deleted within two or three weeks of merging.
- **CI duration**: when agents push more often, a slow pipeline becomes the next bottleneck.

> #### In SClaude
>
> The same page follows delivery (features shipped, cycle time, flow efficiency) and quality: escaped defects, reopened issues, work by commit type, regression green first time, review threads and acceptance criteria.

## Mistakes that make the numbers lie

1. **Using them as personal targets**The moment a metric judges a person, people optimize the metric: changes get split to raise deployment frequency, incidents get reclassified to lower the failure rate. DORA metrics describe a team and its system.
2. **Using averages**One change stuck for two months drags an average far from what a typical change experiences. Use the median, and the 85th or 90th percentile for the tail.
3. **Starting without a baseline**Without numbers from before a change, there is nothing to compare after. Take the baseline from history before announcing anything.
4. **Comparing unlike teams**A mobile app with store review and a web service that deploys on merge have different floors. Compare a team with its own past.
5. **Watching speed alone**Throughput without instability rewards shipping broken changes quickly. Read the two groups together, always.

## DORA metrics while agents arrive

DORA's own research is a warning against assuming agents improve delivery by themselves. Its 2024 report found that AI adoption raised individual productivity, flow and job satisfaction, but went together with lower delivery throughput and stability, and that small batch sizes and robust testing remain important ([DORA 2024 report](https://dora.dev/research/2024/dora-report/)). The 2025 report, *State of AI-assisted Software Development*, describes AI's primary role as an amplifier, magnifying an organization's existing strengths and weaknesses ([DORA 2025 report](https://dora.dev/research/2025/dora-report/)).

In practice that means measuring the move rather than trusting how it feels:

1. **Baseline first**Two or three months of DORA metrics and the process metrics above, from history, before the pilot starts.
2. **Add the agent's own numbers**Share of agent changes merged without manual edits, review rounds before acceptance, cost per change. See [measuring AI's impact](https://sclaude.dev/materials/ai-impact-metrics.html).
3. **Watch weekly trends**Lead time by stage, rework rate and pull request size, read together. Link each escaped defect to the spec or rule that should have caught it.
4. **Compare at the end of the pilot**The same team against its own baseline, after enough weeks for the first-month dip and novelty to wash out.

The pilot structure this fits into is in the [adoption plan](https://sclaude.dev/materials/adoption-plan.html); the measurement sheet is in [pilot templates](https://sclaude.dev/materials/pilot-templates.html).

## Questions

**Which DORA metrics should we track?**

All five: change lead time, deployment frequency and failed deployment recovery time for throughput; change fail rate and deployment rework rate for instability. Rework rate was added in 2024; much older material lists only four.

**Where does the data come from?**

Git for commits and their times, the CI/CD or hosting deploy log for deployments, and the incident or defect tracker for failures. The throughput metrics need only the first two; the instability metrics need deployments linked to incidents.

**Can we use DORA metrics to assess individual engineers?**

No. They describe a team's delivery system, and turning them into personal targets distorts them quickly: work gets split to inflate deployment counts and incidents get relabeled.

**How do we use DORA to judge an AI rollout?**

Take a baseline from the months before, track throughput and instability together through the pilot, add a few agent-specific numbers, and compare the team with its own baseline at the end. Rising deployments with rising rework means the agents added repair work, not value.
