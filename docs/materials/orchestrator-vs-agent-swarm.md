# Scripted orchestrator, agent swarm or one agent: comparing AI SDLC approaches

https://sclaude.dev/materials/orchestrator-vs-agent-swarm.html · updated 2026-12-14

Teams putting agents across the development cycle end up with one of a few shapes: one strong agent per developer, a spec toolkit around it, a swarm of agents that talk to each other, or a scripted process that runs agents as steps. Each solves a different problem. This comparison says what each one gives, what it costs, and which team it fits, and reads them against the checklist Anthropic's own engineers use to decide what becomes an agent.

## Four shapes

Whether you are a CTO, the owner of the company or the person responsible for the product, the choice is the same: how your team's development is built around AI, its architecture and its process. Names change monthly; the shapes do not. Most setups teams describe are one of these four, or a mix.

### One agent per developer

Each developer runs a capable coding agent in their terminal or editor, with project instructions and their own habits. The agent writes, tests and often reviews; the process around it is the team's existing one. It is the fastest start and the most common level today.

### A spec toolkit around the agent

A set of commands and templates turns a request into a specification, a plan and a task list before the agent writes code. The structure lives in documents and prompts; the developer runs each phase. It fixes the commonest failure of the first shape, an agent filling gaps in a vague ticket with guesses. See [spec-driven development](https://sclaude.dev/materials/spec-driven-development.html).

### A swarm of agents

Several agents with roles, a planner, coders, a reviewer, a tester, work at once and coordinate through messages or a shared board. A lead agent assigns work and merges results. It promises parallel speed and specialised roles. See [multi-agent development](https://sclaude.dev/materials/multi-agent-development.html).

### A scripted orchestrator

A program, not a model, owns the path: which step runs next, with which instructions, permissions and model, and what evidence closes it. Each step runs an agent in a fresh session; the gates between steps are code. The agent decides how to do a step, never whether a step happened. See [why the path is code](#prompts-are-not-guarantees).

## Side by side

|  | One agent | Spec toolkit | Agent swarm | Scripted orchestrator |
|---|---|---|---|---|
| Who owns the path | Each developer | The developer, guided by templates | A lead agent | Code |
| What closes a step | The agent saying done | A document written | Agents agreeing | Evidence: tests, a pull request, a clean review, a person's yes |
| Where rules are enforced | Prompts | Prompts and templates | Prompts and roles | Hooks and the program, as each action is tried |
| Token cost | Low to medium | Medium | High: each agent keeps its own context | Medium: fresh sessions, a model per step, scripts for gates |
| What a person sees | Their own sessions | The documents | A conversation between agents | One state per feature, a record of each step |
| Team-wide learning | Private tricks | Shared templates | Shared role prompts | Rules that move from a developer to the team to the core |
| After the code is written | The team's existing review and release, by hand | Unchanged: review, QA and release as before | A reviewer or tester role; release by hand | Review, QA, merge, deploy and rollback, each a step of the path |
| Setup effort | Minutes | Hours | Days, then tuning | Days, or adopt one |

The shapes by name, as of December 2026. One agent: Claude Code, Cursor, OpenAI Codex or OpenHands, each run by a developer on their own tasks. Spec toolkit: GitHub Spec Kit, the BMAD Method, Kiro's specs. Agent swarm: CrewAI, Microsoft Agent Framework, Claude Code's agent teams. Scripted orchestrator: SClaude, built on Claude Code.

## What each one is good at

- **One agent** is right for a single developer, a prototype, or a team finding out what agents can do. It stops scaling when the gains get stuck in review, testing and release, which it leaves untouched.
- **A spec toolkit** fixes requirements and planning, the cheapest place to prevent rework. It does not decide what happens after the code is written: review, gates and release stay as they were.
- **A swarm** shines on work that truly splits into independent pieces, and in research settings. On everyday features it tends to break a change into parts that each look fine and do not fit, and its cost grows with the number of agents. Claude Code's docs put agent teams at about [seven times the tokens](https://code.claude.com/docs/en/costs) of a standard session in plan mode.
- **A scripted orchestrator** is right when the team needs the same path every time, evidence at every step and a record it can measure. Its cost is rigidity: a process that is too strict gets worked around, so it needs a way for rules to change by evidence.

## Anthropic's agent checklist, applied to the cycle

In December 2026 Anthropic's forward deployed engineers, the team that takes agents into production at large enterprises, published how they decide what becomes an agent: [How Anthropic's engineers turn ideas into AI agents](https://claude.com/resources/articles/how-anthropics-engineers-turn-ideas-into-ai-agents). It is the most useful document a director can read before this choice, because it is not about coding at all: it is about which part of any process an agent should own.

Before their "should this be an agent?" checklist comes a step that rules out other solutions, among them "plain code for fully deterministic workflows". Then the principle: "Most real processes use a mix of solution types. So we judge the process step by step. Where deterministic rules are enough, we recommend writing code." And the failure they meet most: "A common failure is building an agent for work that turns out to be fully deterministic". One of the article's figures sets the two side by side, a deterministic workflow next to a high-judgment agent; the whole decision is which side of that picture each piece of work falls on.

The checklist's judgment question settles it: "Does each case need interpretation of context, ambiguity, or policy? Or does it follow fixed rules?" Asked of each part of a development cycle, it splits the cycle in two:

| The work | The checklist's answer | So it is |
|---|---|---|
| Which step comes next, and whether it may start | Fixed rules: the same order for every feature | Code |
| Whether a step is done: tests green, a pull request open, review clean, criteria ticked | Checkable by a program, no interpretation | Code |
| What a session may not do: merge, push to main, write code while planning | Fixed policy | Code: hooks |
| Turning a request into a plan with acceptance criteria | Ambiguity to interpret, a template to steer by, a checkable output | An agent |
| Writing the code and its tests | Judgment across the codebase, steered by the plan, checked by the tests | An agent |
| Reading the change in review | Judgment against a rubric, findings a person can check | Agents, several readers |
| Accepting the feature | The error tolerance is the business's call | A person |

Read this way, the first three shapes hand the model exactly the part the checklist gives to code: the path, the gates and the report of done. A swarm goes furthest, since even the order of work is a conversation between agents. A scripted orchestrator is the split the checklist arrives at: a program for the rules, an agent for the judgment, a person for the risk.

## The questions before go-live

How fast an agent writes code is the question a tool trial answers. The article asks others of any agent before go-live: who owns it, what bar it must meet, what happens when it is wrong, and whether the investment carries over to the next team. Anthropic's answer to where projects lose time is blunt: "the build itself is rarely the long pole". Environment setup, system access, scope definition and sign-off are. A development cycle is no different: the code is written in minutes, and the feature waits for review, testing and release.

Here are the article's questions, put to the four shapes:

| The question | One agent | Spec toolkit | Agent swarm | Scripted orchestrator |
|---|---|---|---|---|
| **Business value.** Is there a measured outcome, against a baseline of volume, cycle time and error rate? | Felt, not measured: speed per developer | Not measured | Tokens spent are measured; outcomes are not | Measured from the record: lead time, deploy frequency, failure rate, cost per feature |
| **Acceptance bar.** Agreed "in writing … before the build starts", and locked before testing? | No: done is the agent's word | Yes, in the spec; nothing checks it later | A reviewer agent's opinion | Acceptance criteria written in the plan, ticked one by one in QA |
| **Error tolerance and compensating controls.** Is there a maker-checker, so one missed check does not reach the output? | One layer: the developer, if they look | One layer, earlier | Checker and maker are both agents in one conversation | Layered: tests, a review in a separate session, QA, a person's yes, each a gate the program holds |
| **Go-live sign-off.** "The team records the go/no-go decision with the evidence"; is there a named owner and a rollback trigger? | Release as before, by hand | Release as before, by hand | Release as before, by hand | Merge and deploy are steps that wait for a person's yes; production tests that fail roll it back |
| **One platform.** "one platform per enterprise or business unit works well; a new platform for each use case does not." | A platform per developer: everyone's own prompts and tricks | Shared templates | A platform per swarm design | One path for every feature and every team, which each new feature builds on |
| **Change control.** Changes to prompts, tools or the model "reviewed, tested … and rolled out in stages"? | Each developer edits their own | Template edits, by hand | Role prompts, by hand | A rule moves from a developer to the team to the core, by evidence, with tests on every change |
| **Durability.** Still worth having in a year, as models improve? | Yes: the agent gets better | Partly: stronger models need fewer documents | Doubtful: much of the coordination is compensating for today's models | Yes: a stronger model makes every step better, and the gates still decide whether a step happened |

Two more lines from the article settle the long run. On model upgrades: "With the eval suite in place, the team can treat a model upgrade as a routine change rather than a project." In a development cycle the suite is the product's own tests and gates; when the same gates close every step, a new model changes what a step runs on, not how the team works. And on what a project leaves behind: its last section is titled "A repeatable process is as valuable an output as the agent". The prioritization checkpoints, the runtime, the acceptance framework and the runbooks outlive the first agent. A team that runs one agent per developer builds none of these; it builds as many private processes as it has developers. We saw where that leads in [a zoo of homemade tools](https://sclaude.dev/materials/adoption-plan.html#two-stories-from-real-teams).

## Prompts are not guarantees

The deepest difference is not speed but where the rules live. In the first three shapes, the path and its limits are written in prompts: the agent is asked to plan before coding, asked not to merge, asked to run the tests. In a long session, asked is not enough; an instruction read at the start competes with everything after it. Two failures follow, and both have names: **prompt-only governance**, a limit that exists only as an instruction, and **trusting the agent's report**, a step that counts as done because the agent said so. A scripted path makes the order and the gates facts of the environment: a **deterministic path with probabilistic execution**, where the program decides what happens next and the model decides how. That is why the comparison's "what closes a step" row matters more than the cost row: a step closed on an agent's word is the step that, sooner or later, did not happen.

We learned it the plain way. Our first try was a chat of agents that reviewed each other. The token bill went up enormously, and [the agents kept fixing cases no user would ever meet](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html#agents-that-reviewed-each-other). Then a model ran the flow. Even with explicit instructions and plenty of IMPORTANT warnings, a model running the flow would invent a new status, switch languages halfway or ignore the options it was given. For a production workflow that is not enough, and four controls replaced the good intentions:

1. **Controlled context.** Separate sessions for planning, coding, documentation, the pull request, review, testing and deployment. Less irrelevant context means fewer tokens and fewer distractions.
2. **Controlled models.** A cheaper model for the stages that do not need the strongest one.
3. **Hard constraints.** Protocols and allowed actions enforced, not only asked for in a prompt.
4. **Feedback loops.** Find the friction, and adjust the flow where the agent struggles.

Building with AI this way is closer to managing a project than to writing code. You set up a flow with limits and instructions, and then you build the loops that correct it. The know-how lives in the script. The more work moves into it, the cheaper each feature gets.

## Mixing the shapes

The shapes combine. A scripted orchestrator can use a spec phase as its first step, and run a small group of agents inside one step where the work splits, a review with several readers for instance. What it keeps for itself is the path and the gates. That is the article's own conclusion, a process judged step by step, applied to software delivery. A team rarely needs to choose once and for all; it needs to know which of these problems it is solving now.

## A decision in four lines

- **One developer, or a team still learning what agents can do:** one agent, with good project instructions. Measure nothing yet; learn.
- **Rework comes from vague requirements:** add a spec phase. It is cheap and every later shape keeps it.
- **Work that splits into truly independent pieces, or research:** a swarm, inside a budget.
- **Several people and features in parallel, a release you sign off on, numbers you are asked for:** a scripted orchestrator. The checklist gives the path to code.

> #### In SClaude
>
> SClaude is a scripted orchestrator built on Claude Code. Every feature takes one fixed path, from plan to production and a retrospective; each step runs in a fresh session with its own model and permissions, closes on evidence, and is guarded by hooks that refuse the merge, the push to main and code during planning. The plan step is spec-driven, with acceptance criteria that QA ticks, and the review runs several readers inside its step. Merge and deploy wait for a person's yes, production tests that fail roll production back, and the metrics come from the record of every step. Rules change by evidence: a developer's rule, then the team's, then the core's.

## Questions

**Which approach is fastest?**

For one developer on one task, a single agent. For a team's delivery, measured from issue to production, the approach that removes the waits in review, testing and release, which usually means one that changes those steps rather than only the coding.

**What does Anthropic recommend: an agent or a script?**

Both, step by step. Its engineers' guide to building agents rules out simpler solutions first, plain code among them for deterministic work, and recommends code wherever deterministic rules are enough. In a development cycle the order of steps, the gates and the permissions are such rules; the planning, the coding and the review need an agent's judgment. [The checklist, applied to the cycle](#anthropic-s-agent-checklist-applied-to-the-cycle) goes through it.

**What should be asked before choosing an approach?**

The questions of a go-live sign-off: what outcome is measured and against which baseline, what bar a change must meet and who agreed it, which controls catch an agent's error before production, who says go and how a release is rolled back, whether the setup is one platform for the whole team, and whether it survives the next model. [The questions before go-live](#the-questions-before-go-live) puts them to the four shapes.

**Are agent swarms the future of development?**

They are useful where work splits into independent pieces. For most features the pieces depend on each other, and coordination by conversation costs tokens and loses coherence. A fixed path with parallel work inside some steps tends to hold up better.

**Can a team start with one agent and move on later?**

Yes, and most should. Shared agent instructions and specs with testable criteria, the work of the first two shapes, are what a scripted process needs anyway.

**How does SClaude compare with Claude Code, Spec Kit, BMAD, OpenHands or Cursor?**

They solve different parts of the problem. Claude Code, Cursor and OpenHands are agents: they write the code, and the process around them is still the team's. Spec Kit and BMAD structure the work before the code, through documents and prompts. SClaude runs the whole path around Claude Code, from the issue to production and a retrospective: its plan step is spec-driven, each step closes on evidence rather than on the agent's word, hooks enforce the rules as each action is tried, and the review, QA, deploy and rollback are steps of the same path.

**Is a scripted orchestrator tied to one agent?**

The idea is not: the path, the gates and the record are code around any agent that can run headless. A given tool is built on a given agent; SClaude is built on Claude Code.
