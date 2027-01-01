# Agentic development: how a team works with AI agents

https://sclaude.dev/materials/agentic-development.html · updated 2026-09-11

An agent does not suggest a line; it makes the whole change and checks it itself. That shifts the developer's job from typing to briefing and judging. Here is how to do both well, and why a team that stops at this stage often gets faster tasks but not faster releases.

## What a coding agent is

A coding agent is a language model running in a loop with tools. It reads files, searches the code, runs commands, looks at the output, decides what to do next and repeats, until the task is solved or it reaches a point where it needs a person. The difference from a chatbot is the loop: the agent acts on your repository and observes the result of its own actions.

That loop is what makes agents useful and what makes them risky. An agent that can run your tests can also run your migrations. An agent that checks its own work will report success with the same confidence whether its checks were thorough or empty. Everything in this article follows from those two facts.

## Agentic coding, agentic engineering, vibe coding

Three terms are in circulation, and they describe different attitudes rather than different tools.

- **Agentic coding** is the plain description: an agent such as Claude Code, Codex or Cursor's agent mode writes the change instead of suggesting fragments.
- **Vibe coding**, Andrej Karpathy's 2025 phrase, is accepting what the agent produced without really reading it. It is fine for a prototype you will throw away and unfit for production.
- **Agentic engineering** is the name that gained ground in 2026 for the disciplined version: agents write most of the code, and the engineering discipline (specs, tests, review, ownership) stays with people.

In the maturity model used across this site, agentic development is Level 2: a developer directs agents that make most of a change, while the process around the change stays as it was. Level 1 is an AI assistant used for one-off tasks; Level 3, an [AI SDLC](https://sclaude.dev/materials/ai-sdlc.html), puts the whole cycle from requirement to production inside one process with quality gates and checkpoints.

## Autocomplete, chat, agent: what actually changes

|  | Autocomplete | Chat | Agent |
|---|---|---|---|
| Who drives | The developer | The developer | The agent, within the task |
| Unit of output | A line or a function | A fragment in a reply | The whole change: code, tests, description |
| What a person checks | Each suggestion as it appears | The fragment before pasting it | The result: the diff, the tests, how it fits |
| What quality depends on | The developer's attention | The developer's question | The context the agent was given and the checks in the repository |

The last row is the important one. With autocomplete, a careful developer catches a bad suggestion before it lands. With an agent, the developer sees the change only when it is finished, so quality has to come from the brief and from checks that run whether or not anyone is watching. That is what a [harness](https://sclaude.dev/materials/harness-engineering.html) is for.

The tool matters less than it seems. Terminal agents, IDE agents and cloud agents that take an issue and open a pull request all read the same instructions file, the same specs and the same tests. Invest in those and you can change tools later without starting over.

## Writing a task an agent can finish

A good brief has four parts:

1. **Goal and definition of done.** What should be true when the agent stops.
2. **Boundaries.** What may change, what must not, what is out of scope.
3. **Context.** Links to the spec, the related code, and an existing implementation to imitate.
4. **Verification.** Which tests to run, which scenario to walk through by hand.

Compare two briefs for the same task. The weak one: *"Let users pause their subscription."* The agent will invent a pause length, a billing rule and a UI, and each invention is a review comment waiting to happen. The usable one:

```
Task: pausing a subscription

Spec: specs/subscription-pause.md (AC1-AC4)

Do:
- Add POST /subscriptions/{id}/pause and /resume, shaped like the
  existing /cancel endpoint (src/api/subscriptions.py).
- Reuse BillingCalendar for dates; do not compute dates by hand.

Do not:
- change the subscriptions table; the paused_until column already exists
- touch the cancellation flow or its emails

Done when:
- tests/api/test_subscriptions.py passes, with a test per AC
- lint and type checks are clean
- you have walked through pause -> resume in the dev server and
  describe what you saw
```

If a task needs more than a couple of hours of work, it needs a spec, not a longer brief. See [spec-driven development](https://sclaude.dev/materials/spec-driven-development.html).

> #### In SClaude
>
> The brief is not typed by hand each time. Step 1's session agrees the plan and its acceptance criteria with a person; step 2 starts a fresh Claude Code session with the approved plan as its brief, in the feature's own worktree, with its own dev server at its own address. Each step gets its own model, permissions and exit, so the coding session does not carry the planning conversation's clutter and the planning session could not write code in the first place.

## Accepting the result

Agents write tidy, well-named code with a confident summary on top. Neither tells you the change is right. Read it in this order:

1. **Against the task**Is every item of the definition of done met? Is there anything in the diff the task did not ask for?
2. **The tests**Do the new tests check the behavior in the spec, or only that the code runs? Were any existing tests weakened, skipped or deleted?
3. **The boundaries**Public APIs, schemas, configuration, dependencies. Changes here reach beyond the task.
4. **The logic**Edge cases the agent tends to smooth over: dates and time zones, money and rounding, concurrency, empty and huge inputs.

When you reject a change, write down why. If the cause was missing context, a missing rule or a missing check, fix that in the harness. If you fix the code by hand instead, the next task repeats the mistake.

> #### In SClaude
>
> Step 2 does not close on the agent's word. The session checks its work in a real browser at the feature's address, by default records a demo video of the feature with captions, and ends on one question: *Accept* or *Remarks*. The step closes only when the person accepts **and** the product's tests pass. After that the change still goes through an AI review, QA against the acceptance criteria and a person's merge.

## Where teams get stuck

The pattern is common: in the first weeks individual tasks close faster, and releases barely move. Perception is a poor guide here. In METR's [2025 randomized study](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/), 16 experienced open-source developers working on their own repositories took 19% longer with AI tools, while believing afterwards that the tools had sped them up by 20%. The authors are careful that this describes early-2025 tools in specific conditions. Their [February 2026 update](https://metr.org/blog/2026-02-24-uplift-update/) points to a speed-up with newer tools, but they call the estimate unreliable, partly because many developers now refuse to work without AI and drop out of the comparison. The safe conclusion is not a number; it is that you have to measure, because feeling faster is not evidence.

The usual reasons a team stalls at Level 2:

- **Personal prompts, no shared rules.** Each developer has a private way of working with the agent, and the results depend on who ran it.
- **The agent ignores agreements everyone "knows".** Architectural rules that live in people's heads are invisible to it.
- **Pull requests grow, reviewers fall behind.** Writing got cheaper; reading did not. Review becomes the bottleneck.
- **Hand edits after the agent go unexamined.** The same corrections are made again every week.
- **The wrong numbers.** Pull request counts and lines of code go up and are read as success, while lead time and rework are not measured. See [measuring AI's impact](https://sclaude.dev/materials/ai-impact-metrics.html).

Moving from Level 2 to Level 3 means replacing private habits with a shared process: specs, rules, gates and measurement that hold for everyone. For a team on Claude Code, the [Claude Code SDLC](https://sclaude.dev/materials/claude-code-sdlc.html) guide shows that process step by step.

## The developer's new job

Fixing an agent's output by hand is like patching a binary after the compiler: it works once and is lost on the next build. The durable changes are to the sources the agent builds from: instructions, specs and checks. In practice the developer's week shifts toward four things:

- turning requests into tasks an agent can verify;
- keeping the agent's rules and the module knowledge base current;
- reviewing changes against the spec and the tests, not line by line from scratch;
- turning each repeated agent mistake into a rule or a check.

This is still engineering, and senior judgement matters more, not less: deciding what "done" means and what may never happen is the part the agent cannot do for you.

## Questions

**How is agentic development different from vibe coding?**

Vibe coding accepts the agent's output without reading it. Agentic development uses the same tools inside engineering discipline: a brief with a definition of done, tests that prove behavior, and a person who judges the result before it ships.

**Which agent should we choose?**

One that passes your security review and fits your stack. Beyond that, build the process on shared files (instructions, specs, tests) that any agent reads, so the choice can be revisited without losing the work.

**Can an agent finish a task with no developer involved?**

For a change confined to one module with good test coverage, often yes, with a person still merging it. Once a change touches a public API, stored data or another team's system, a person should accept it at a checkpoint.

**How long does it take a team to switch?**

Individuals pick up an agent in days. Changing how a team works, with shared rules, gates and before-and-after numbers, is a pilot of a few months. The [adoption plan](https://sclaude.dev/materials/adoption-plan.html) describes the stages.
