# Unattended agent work: nights, backlogs and demos you watch later

https://sclaude.dev/materials/unattended-agent-work.html · updated 2026-12-17

An agent that stops at every question works only as long as someone sits beside it. Leave it overnight and it waits at the first one. This piece is about the opposite: what an agent may settle by itself, what must still wait for a person, how to hand it a whole backlog, and how to check its work in the morning without replaying the night.

## Why agents stop

A coding agent stops for three reasons: it needs a decision, it needs a permission, or it has finished a piece and asks whether to go on. During the day each stop costs a minute. At night or in a meeting, each one costs hours, and the most common is the cheapest to answer: "another round?", "this read-only command?", "go on to the next item?".

Unattended work is not about making agents bolder. It is about sorting the stops in advance: which ones the agent may answer as it would have recommended, and which ones must wait however long it takes.

## What an agent may decide alone

A useful line: the agent decides what it would have recommended anyway, where the choice is easy to undo. Another review round, the next item in a list, a retry after a flaky test, the obvious option of a question it would have asked. It does not decide what needs a person's word by day: pushing, merging, deploying, deleting what is not its own, writing to other people, spending money. Such a step is left ready, with the command that does it.

Two rules make this safe to read in the morning:

- **Every decision is logged as it is taken**, with what it was instead of and how to undo it. The morning starts with that list, not with a transcript.
- **The forbidden actions are refused by the environment**, not just by the instructions. A night mode written only in a prompt is a promise; with [hooks](https://sclaude.dev/materials/hooks-as-guardrails.html) refusing the merge and the push, it is a rule.

## Handing over a backlog

One feature overnight is a start. A queue of them is where unattended work pays. The hard part is the order: an issue blocked by another must wait for it, an epic gives way to its sub-issues, and some issues build on others without saying so. Links between issues settle most of the order; a short agent session can propose the rest, with a reason beside each, for a person to look at once before the queue starts.

Each item then goes through the whole cycle, plan to production, and the next starts from the new main branch, so it builds on what the last one merged. The gates that would ask a person answer themselves on the word given once at the start; the checks that decide on evidence, such as tests and review, still decide. What the queue cannot settle, such as a test that stays red after its fixes, waits for a person and does not block the night by spinning.

## A demo instead of watching

Work done at night still has to be accepted by day, and reading a diff is a poor way to accept behaviour. A better one: the agent records a demo of each feature working, the way its users would see it. It reads what the change does, picks a few scenarios, and drives a browser through them, with captions saying what each step shows and why it matters. The video goes to the issue for whoever accepts the work.

A demo turns a morning of reading into minutes of watching, and its value is in what it exposes: a button that does nothing, a page that was never wired, a case the spec named and the code skipped. A link to a moment in the video makes a remark precise: "at 0:42, this total is wrong" is a remark the next session can act on.

> #### In SClaude
>
> Night mode lets every session on the laptop settle its own small questions by the option it would have recommended, keeps going where it would have asked whether to, and logs each decision with how to undo it; the first message in the morning gets the summary. It still cannot merge, push to main or ship. Auto mode takes the open issues one after another, ordered by their links, through the whole cycle on your word given once, and can be stopped after the feature at work. Step 2 records a demo of each feature with Playwright, its captions read aloud, if you want, by a voice model on the laptop, and sends it to the issue and to your Telegram; questions go to the phone as well as the terminal, and the first answer counts.

## Starting small

1. **Write down the forbidden list**Push, merge, deploy, delete, message people, spend. Make the environment refuse them before any night run.
2. **Run one task overnight**A small, well-specified one. In the morning, read the decision log before the code: were the decisions the ones you would have taken?
3. **Add the demo**Accept the night's work by watching it. Note what the demo showed that the diff did not.
4. **Then a queue**Three linked issues, ordered once by you. Stop after the first if the decisions look wrong.

## Questions

**Is it safe to let an agent work overnight?**

As safe as the boundaries around it. With the irreversible actions refused by the environment, a separate working copy and database per task, and every decision logged, the worst case is work to throw away in the morning, not damage.

**What if the agent decides wrongly at night?**

Each decision is logged with what it replaced and how to undo it, and the irreversible steps were left for you. You undo the decision and the work built on it, and the log shows where a rule or instruction should change.

**Why a video rather than tests?**

Tests check what someone thought to test. A demo shows the feature as a user meets it, including what nobody wrote a test for. The two work together: tests gate the change, the demo helps a person accept it.

**Does unattended work need a special agent?**

No. It needs a process around the agent: a list of what it may decide, refusals for what it may not, a log, and checks that decide on evidence. Those can wrap any coding agent.
