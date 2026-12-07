# How a team does code review with AI agents: agents read, people merge

https://sclaude.dev/materials/ai-code-review-in-a-team.html · updated 2026-12-07

When agents write most of the code, review is where the team either keeps its standards or quietly gives them up. This piece walks through how review works once an agent reads every pull request: who checks what, how findings get fixed, what to do with a change too big to read, and how to know the review has done its job.

## Why review is the step that breaks

Anthropic describes the problem from inside. In announcing [Code Review for Claude Code](https://claude.com/blog/code-review), it reports that code output per engineer grew 200% in a year, that review became a bottleneck, and that many pull requests got skims rather than deep reads. Across the industry the shape is the same: [Faros AI's 2025 telemetry](https://www.faros.ai/blog/ai-productivity-paradox-report-2025) shows teams with high AI adoption merging 98% more pull requests while review time grows 91%.

A team has three ways out. Read less carefully, which lets defects through. Hire more reviewers, which does not scale with agents. Or let an agent do the first, deep read on every change and keep people for the decisions only people should make.

## What Anthropic reports from its own use

The same announcement gives numbers from running agent review on nearly every internal pull request:

- before, 16% of pull requests got substantive review comments; with the agent, 54% do;
- on large pull requests, over 1,000 changed lines, 84% get findings, 7.5 on average; on small ones under 50 lines, 31% do;
- engineers mark less than 1% of the findings as incorrect;
- a review takes about 20 minutes and costs on average $15–25, more for a larger change.

And one line that sets the split of roles: the agent "won't approve PRs — that's still a human call". The agent reads deeply and everywhere; a person decides what goes in.

## Who checks what

A working split has three layers, each doing what it is best at:

| Layer | What it checks | When |
|---|---|---|
| Tools | Formatting, types, lint rules, tests, known vulnerable dependencies | Every push, before anyone reads |
| Agent review | Bugs, missed cases, broken agreements, code that does not do what the spec says | Every pull request, every push to it |
| People | Whether the behaviour is right, whether the change should go in at all, the merge | Once the agent's findings are settled |

The reviewing agent should not be the one that wrote the code. A fresh session with no memory of the reasons behind a change reads it the way a colleague would, and does not defend choices it made an hour ago. [AI code review](https://sclaude.dev/materials/ai-code-review.html) covers how to write the reviewer's rules.

## The review-fix loop

Findings are only useful if something happens to each one. The loop that works: the review posts findings as threads on the pull request; a separate fixing session takes them, fixes what is right, and declines what is not with a reason in the thread; the next push is reviewed again. A person can read every thread and how it ended.

Two things keep the loop honest:

- **Severity on every finding.** Marking each one important, a nit, or a problem older than the change lets the fixing session weigh it. A nit is the readiest to leave with a reason; an old bug too big for this change becomes an issue of its own instead of growing the pull request.
- **A record of each round.** What was found, what was fixed, what was declined, what it cost. Without it nobody can tell a review that is converging from one that is going in circles.

## When the change is too big to read

Past a few thousand changed lines, a single review reads part of the diff well and calls the rest clean. More rounds do not fix that; they read the same part again. The answer is to cut the change before reading it, and to cut it by behaviour rather than by folder: each block is one group of the spec's criteria with every file that carries it, from the database through the server to the screen, so that a rule is read end to end. Each block is read to a clean result before the next opens, and a last pass reads the seams between blocks. [Big features in parts](https://sclaude.dev/materials/big-features-in-parts.html) tells how we arrived at this, and what we tried first.

## Knowing when to stop

An agent reviewer never runs out of things to say. After the real bugs are gone, it finds style, then edge cases of edge cases, then problems in its own previous fixes. The signal to watch is where the findings land: when most new findings sit on the fixes of the last round rather than on the original change, review has stopped finding the change's problems and started feeding on itself. That is the moment to end the search for new findings and settle what is open. [AI review that knows when to stop](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html) goes through the eleven problems we hit and what we do now.

> #### In SClaude
>
> Review is step 4 of every feature. The project's review, on GitHub or on the laptop, reads the pull request; a fresh session fixes or declines each finding by its severity; and after every round the review report shows what was found, how much of it sat on earlier fixes, and what the fix took and cost. When the fixes feed the review two rounds running, the report turns red and offers to end the search. A pull request past 5,000 changed lines is read in blocks by behaviour, and a map under the review step shows where each round sent the fixes and how each thread ended. The merge stays a person's: a hook refuses it to any session.

![The review map by file: each row a review round, icicles growing down where the review keeps finding things in one place](https://sclaude.dev/media/notes/review-map-by-file.jpg)

The map of one review: fourteen rounds, and the icicles where it kept finding things in one place. Where they stop growing, review has done its job. [How to read it](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html)

![SClaude's process map with a feature played over it, the review step lit with its rounds](https://sclaude.dev/presentations/src/img/flow.webp)

Review as one step of the cycle, with its rounds, time and cost. [The process map](https://sclaude.dev/materials/process-map.html)

## Questions

**Can an agent approve a pull request?**

It can say it found nothing, and that is useful evidence. The approval and the merge should stay with a person, who answers for what goes in. Anthropic's own setup draws the same line.

**Should the same agent write and review the code?**

No. A reviewer that shares the author's context shares its blind spots and tends to defend its own choices. Use a fresh session, ideally with instructions written for reviewing.

**How many review rounds are normal?**

It varies with the change, so a fixed number is the wrong rule. Watch where new findings land: while they hit the original change, keep going; once they mostly hit the last round's fixes, stop the search and settle what is open.

**What does agent review cost?**

Anthropic reports $15–25 on average for its deep review, more for big changes. A lighter review costs less and finds less. Count the cost per finished feature next to the defects that did not reach production.
