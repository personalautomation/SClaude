# What changes for an owner when agents write the code

https://sclaude.dev/materials/ai-for-product-owners.html · updated 2026-12-24

When agents write the code, whoever owns the product — a product owner, a founder, a director — stops waiting for a build to look at and starts receiving one for every feature, with a video of it working. This piece is about what that gives in practice: demos you can remark on to the second, progress you read without asking, quality that holds from one feature to the next, a proof of concept you can make yourself in an afternoon, and what stays a person's call.

## The product owner role, moved to three points

Code stops being the slow part. A feature that took a sprint is built in hours, and a team ships more features than its product owner used to review. What is scarce now is a clear idea of what the feature is for, and an acceptance quick enough to keep up. So the role gathers at three points of every feature:

1. **Set the feature's vision.** Who it is for, what they should be able to do, how you will know it works: a few sentences, in your words. The agent asks what it is missing, writes the detailed plan and the acceptance criteria itself, and shows them to you before any code; you correct what it got wrong ([spec-driven development](https://sclaude.dev/materials/spec-driven-development.html)).
2. **Accept the feature from a recorded demo**, a video per scenario with a caption on each step, not from the description of a pull request or a call with a developer.
3. **Tick the criteria in the issue**, where the agent wrote them down, so what was asked and what was checked sit in one place.

Between those points you are not in the way: the questions the agents cannot settle alone come to your phone, and the work goes on as soon as you answer.

The rest of this piece is what SClaude, an open-source orchestrator for Claude Code, gives a product owner along that path. The pictures of one scenario are from a small sample app, recorded with the same tool; the feature's page and its history are from a real product, with its name blurred.

## See the feature without reading code

When a feature is built, the agent records a demo of it before it asks you to accept the work. It does not film whatever it touched: it writes scenarios from the acceptance criteria, signs in as the user each scenario is about, and clicks and types through the product as that user would. Each step carries a caption in the frame, and each scenario three notes beside the video: what it shows, where to look, and why this case matters. Screens that differ on a phone get their own recording at phone size.

The demo arrives where you already are: as a comment on the feature's issue with a video per scenario, and in the feature's chat on your phone. You watch it on the way to work. Then you answer in one of two words, Accept or Remarks, and only a remark sends the agent back to work.

After a remark is fixed, you do not watch the whole thing again. The next demo shows the change alone, and the full demo is recorded once more before the feature goes out, so the final version is always on record.

## A remark that points at a second and a place

The most useful thing on the demo page is the smallest: the 📍 button over each video. Pause where something is wrong, press 📍, click the place in the frame, and the page copies a link that holds the video, the second, the point and the product's page shown at that moment. Paste it with one line of text: "this button should be on the right".

![A demo video paused at 0:14 on an event page as a guest sees it, a red point placed on the hidden address, the video's buttons above it (point, copy link with the time, in the window, full screen), the scenario's steps on the right with their times and take over links, and a Try it yourself block under the video](https://sclaude.dev/media/notes/demo-point.jpg)

One scenario of a demo, paused at 0:14 with a point on the address that a guest must not see. The address now names that second and that point; the step under way is highlighted on the right. The blue strip under the video is the scenario's steps, one segment each.

What this saves is the conversation that usually follows a remark. Nobody asks "which screen?" or "what did you click before that?". The agent opening the link cuts out that exact frame with your point marked on it, says in a line what it sees there, and only then changes code. If what it sees is not what you meant, you find out from that one line, not from the next demo.

The same point works across devices: it is stored relative to the video's own frame, not to your screen, so a link made on a phone points at the same place on a laptop.

## What else the demo page does, and what it is for

| On the page | What it gives you |
|---|---|
| Steps beside each video, with their times; a click jumps there | You read the scenario first and watch only the step you doubt. |
| ✓ on the steps that check a result | You see which moments are the proof, not the walk to them. |
| *Take over* on every step | Opens that page of the running feature, signed in as the scenario's user, so you try the next click yourself without setting up data or accounts. |
| Desktop and phone recordings side by side | A layout broken on one of them is seen before release, not reported after. |
| *Try it yourself*, where a recording cannot go | Installing an app, airplane mode, a file opened in another program: the agent writes the steps and the expected result for you to do by hand, instead of skipping them. |
| Play in a row, full screen with the copy button, keys | The whole feature plays as one film, and a link can be copied from full screen, where people actually notice things. |
| Version history: current since, replaced by, how long each lasted | You see what changed after your remarks and can open what you saw yesterday. |
| Voice-over, unless the project turns it off | The demo can be watched without reading the captions, or shown to someone else as it is. |

![The feature's demo page: the current version, v2, with its time, and the feature's scenario videos in a grid, two on desktop and one recorded at phone size](https://sclaude.dev/media/notes/demo-feature-page.jpg)

The feature's page: the current version and its scenarios, desktop and phone, playable in a row. Three of the six are shown.

![A Try it yourself block under a scenario: why it is by hand, the calendar file to download, and three numbered steps, two of them with the result to expect](https://sclaude.dev/media/notes/demo-try-yourself.jpg)

What a recording cannot show, here a file opened in a calendar app, handed over as steps with the result to expect.

![The history of the demo: version 1, outdated, current from Tuesday 21:01 to Wednesday 10:06, replaced by version 2, with its scenarios still playable](https://sclaude.dev/media/notes/demo-history.jpg)

Earlier versions stay playable, with how long each was the current one.

## Progress you can read without asking

"Where are we with it?" is answered before anyone asks:

- **A chat topic per feature** on your phone. It says when each step starts and ends, carries the demo, and asks the questions the agent cannot settle alone; you answer there, and the work goes on.
- **The issue keeps its own summary.** A table of the steps with their times, the fix rounds after review and what they cost, the test runs and their verdicts. It is updated as the work moves; nobody writes a status report.
- **The board moves by itself**: a feature goes to the next column when its step closes, not when someone remembers to drag it.
- **The acceptance criteria are in the issue**, as a comment of their own, and every commit names the criterion it serves. Whoever tests the feature ticks them there.
- **A process map** shows where each feature stands on the whole path, and plays its history back: how many times it went back, and from where.

## Quality that does not depend on the day

With people, a feature's quality depends on who built it and how their week went. With agents on a fixed path it depends on the path, and the path is the same every time:

- **The plan is agreed before code**: the agent turns your vision into a plan and criteria, asks what it needs, and waits for your correction. A misunderstanding costs a line of text, not a rewritten feature.
- **A step closes on evidence**, not on the agent's word: tests pass, the demo was recorded, the criteria are met.
- **The review runs in rounds until it finds nothing substantive**, and each round is counted and priced in the issue.
- **The preview is tested before release, and production after it**; a failed deploy goes back in one command.
- **A feature sent back by testing returns with the tester's words**, passed to the agent as they were written, not retold.

Hooks enforce the hard edges whatever the agent intends: no code while the plan is open, no merge or push to the main branch by an agent. The [harness](https://sclaude.dev/materials/harness-engineering.html) keeps the shape; the model fills it.

## More features at once

Each feature runs in a tree of its own, with its own address to open and, where the product runs its database locally, a database of its own. Several are built side by side, and you get several demos a day instead of a queue. Auto mode takes a list of issues, orders it by the links between them and builds them one after another, stopping only where a person must decide ([unattended agent work](https://sclaude.dev/materials/unattended-agent-work.html) covers how). A new feature can be started from the phone: a few lines of vision go in, the laptop starts the work, and the plan it writes waits for your correction, which you can give from the phone too.

## A proof of concept in an afternoon, by the product owner

A presale demo or an idea to show the business used to wait for a developer's free week, or was built as a throwaway that ignored the product's architecture. With the rules of the product written down for agents, a product owner can build it on the real code in a few hours:

1. Describe the idea in a few sentences, as you would to the team: who it is for, what they should be able to do, what would convince the customer.
2. Read the plan the agent writes from it, and correct it. This is where the scope of a proof of concept is decided: what to fake, what must be real.
3. The agent builds it in its own tree. The project's rules — its [CLAUDE.md](https://sclaude.dev/materials/claude-md.html) and policies — tell it where code goes, which layers it may touch and which patterns to follow; hooks refuse what is forbidden outright.
4. Review and tests run as for any feature, so the proof of concept does not bring in a second architecture.
5. The demo is the deliverable: a link with videos to send to the customer or the board, and take-over links to click through it live.
6. If the idea is taken, developers continue the same branch on the same path, instead of rewriting a prototype.

The rules are what make this safe. A prototype built outside them is quick and then expensive; one built inside them is quick and stays usable.

## For the owner of the business: return, cost, risk

An owner or a director asks three more things, and each has an answer that does not wait for the end of the year:

- **Does it pay off?** Measure delivery before and after, not how busy people look: the baseline and the board report are in [measuring the effect of AI](https://sclaude.dev/materials/ai-impact-metrics.html), with a sheet to fill in in the [pilot templates](https://sclaude.dev/materials/pilot-templates.html).
- **What does it cost?** Each feature's issue shows its steps with their times and its review rounds with their price, so the cost of a feature is read, not estimated; [cutting agent token costs](https://sclaude.dev/materials/cutting-agent-token-costs.html) covers how to bring it down.
- **What can go wrong?** An agent cannot merge or push to the main branch or write code while a plan is open: [hooks](https://sclaude.dev/materials/hooks-as-guardrails.html) refuse it, rather than the model being asked not to. And nothing reaches production except through the path, with its review and tests. Whether production goes out on a person's word or by itself is a project setting the team chooses. Where the code and prompts may go is a matter of policy and, if needed, a [gateway](https://sclaude.dev/materials/llm-gateway.html); the [adoption plan](https://sclaude.dev/materials/adoption-plan.html) lists what such a policy covers.

Responsibility does not move to the agent: the feature is still the owner's, as it was when a developer built it. What changes is where their time goes. Less of it is spent writing descriptions, explaining them again and asking how things stand; the agent writes the plan, records the demo and keeps the issue up to date. More of it is left for the decisions themselves: whether the feature is the right one, whether the plan is, whether what the demo shows is what the customer needs. And each of those decisions stays in the issue, with the plan and the demo it was made on.

## What not to do

- **Do not skip reading the plan to save time.** You do not write it, but ten minutes of correcting it replace a day of remarks on the demo.
- **Do not accept from the summary alone.** Watch the steps marked ✓ at least; that is what the demo is for.
- **Do not describe a remark in words when you can point at it.** A 📍 link is shorter and cannot be misread.
- **Do not let a proof of concept bypass the project's rules** "because it is only a demo". The demo that wins a deal becomes the feature.

## Questions

**How does AI change the product owner's role?**

Less time waiting for builds and translating between business and developers; more features to accept, and faster. The work gathers at three points of a feature: a vision the agent plans from, an acceptance from a recorded demo, and the criteria ticked in the issue. None of them needs a specification or reading code.

**Can a product owner build a proof of concept without developers?**

Yes, on the real code, when the product's architecture is written down as rules the agent follows and hooks enforce. The proof of concept then goes through the same review and tests as any feature, and developers can continue it rather than rewrite it.

**How does a product owner accept work an agent did?**

From a recorded demo of each scenario, built from the acceptance criteria: watch the steps that prove a result, take over any step to try it signed in, and answer Accept or Remarks. A remark can point at the exact second and place in the video.

**Who is responsible when an agent makes a mistake?**

The owner of the feature, as with a developer's mistake. The difference is that they decide with more time to think and less to write: the agent drafts the plan and records the demo, and the owner judges them. The plan, the criteria, the demo and the acceptance are kept in the issue, and every commit names the criterion it serves, so a mistake is traced to the step where it came in.

**What can a coding agent not do on its own?**

In a team set up for it: merge or push to the main branch, write code before its plan is approved, close a step without evidence, or skip the tests before production. These are enforced by hooks and by the path itself, not asked of the model, so they hold even when the agent is wrong about what it should do.

**How does a business owner see whether AI pays off?**

By delivery measured before and after the change — lead time, deploy frequency, failed changes — and by the cost each feature shows in its issue, not by lines of code or hours saved by estimate.

**How do I see progress on AI-built features?**

In the feature's chat on your phone, which reports each step as it starts and ends; in the issue, whose summary of steps, times, review rounds and test verdicts updates itself; and on the board, whose columns move as steps close.
