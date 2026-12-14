# Cutting coding-agent token costs: six habits that compound

https://sclaude.dev/materials/cutting-agent-token-costs.html · updated 2026-12-14

A team's agent bill rarely grows because one task is expensive. It grows because the same context is paid for again and again: re-read after a coffee break, dragged through a session that should have ended, handed to a strong model for work a script could do. These six habits cut that repetition, and most of them can be built into the process instead of asked of each developer.

## Where the tokens go

An agent re-sends its whole conversation on every turn: the instructions, the files it read, the tool output it collected, and everything said since. The new question is a few hundred tokens; the history behind it can be a hundred thousand. So the bill is mostly a function of two things: how long the history is, and how often it is paid for at full price.

Prompt caching is what keeps the second number down. When the start of a request matches one sent recently, the provider reads it from its cache instead of processing it again. On Anthropic's API a [cache read costs a tenth of the normal input price](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), and less on the newest models; writing the cache costs a quarter more than normal input for a five-minute lifetime, and twice the price for an hour. A session that keeps its cache warm pays for its history once and then cheaply; one that lets it go cold pays in full again.

## 1. Keep the cache warm, or let the session go

The cache lives for a fixed time after its last use. Claude Code [asks for an hour](https://code.claude.com/docs/en/prompt-caching) for the main conversation on a Claude subscription within its plan's usage, and five minutes with an API key, a cloud provider or once the plan's usage runs out, unless `promptCacheTtl` is set to `1h`; subagents and compaction get five minutes. Come back after the cache has expired and the next message re-processes the whole history at full price.

A warm cache can also be thrown away without a break. [Each model has its own cache](https://code.claude.com/docs/en/prompt-caching), so switching models mid-session makes the next request read the entire history with no cache hits; turning fast mode on or off does the same. Pick the model and effort when the session starts, and change them between sessions, not inside one.

The habit that follows is about attention, not tools: take on no more parallel work than you can answer within the cache's lifetime. Five agents waiting on you while you are in a meeting are five histories going cold.

An idle session is not always a free one, either. A scheduled `/loop`, check-ins on background commands, messages from other sessions, prompt suggestions and idle compaction [can all send the context while nobody types](https://code.claude.com/docs/en/costs). Each is useful where you asked for it; left on in a session you walked away from, it keeps the meter running.

## 2. A fresh session per step

Old context is paid for on every turn, including turns where it no longer matters. The plan's long discussion rides along with every line of the code step; the code step's test output rides along with every review fix. Starting a new session for each step costs nothing, while compacting a long one is itself a large request that reads the whole history to summarize it: cheap while the cache is warm, full price once it has gone cold.

What a fresh session needs is a handover: the approved plan, the criteria, the diff. Written to files the next step reads, it is a few thousand tokens instead of a hundred thousand.

Inside a step, a dead end is better cut than summarized. `/rewind` takes the conversation back to an earlier turn, whose prefix is still in the cache, so the next request reads it cheaply; a compaction builds a new prefix that has to be paid for again.

## 3. The right model per step

The strongest model belongs where judgment decides the outcome: planning a change, finding the real cause of a bug, reviewing a design. Summarizing a diff, writing release notes or filling a template does not need it. Running tests, deploying and checking a gate need no model at all.

The model is half the choice; how hard it thinks is the other half. Thinking tokens are [billed as output](https://code.claude.com/docs/en/costs), which costs five times as much as input, and a hard-thinking request can spend tens of thousands of them. For a routine step a lower setting with `/effort` does the same work for less. Fast mode goes the other way: it buys speed at [twice the price](https://platform.claude.com/docs/en/about-claude/pricing), so it is for the moment someone is waiting, not a default. And work that can wait an hour, such as a batch of reviews run headless overnight through the API, costs half through the Batch API.

Choosing per step rather than per person is what makes this stick. A developer picks one model at the start of the day and keeps it; a process can pick for each step every time.

## 4. Scripts before tokens

Whatever is deterministic should run as code: checking out a branch, reading a status, waiting for CI, parsing a test report. Each of those, done by an agent, costs a turn and leaves its output in the history for every turn after.

The same goes for what the agent reads. A ten-thousand-line test log contains a few failures; a hook or a wrapper can cut it to those before the model sees it. Output that never enters the context is never paid for again. Anthropic's own example of filtering data in code before the model sees it took a task [from 150,000 tokens to 2,000](https://www.anthropic.com/engineering/code-execution-with-mcp): the model read five rows instead of ten thousand.

Where a wrapper is not there yet, a cap is. Claude Code cuts a shell command's output at 30,000 characters by default (`BASH_MAX_OUTPUT_LENGTH`); setting it lower for a project whose tools are chatty keeps one runaway log from riding along with every later turn.

## 5. Lean always-on context

Everything loaded into every session is paid for in every session. Three common sources of weight:

- **Project instructions.** Claude Code's docs recommend keeping [each CLAUDE.md under 200 lines](https://code.claude.com/docs/en/memory): longer files cost context and are followed worse.
- **Procedures.** A release runbook or a review checklist written as a [skill](https://code.claude.com/docs/en/best-practices) costs its name and description in every session, and its full text only when the task calls for it.
- **Tool servers.** Claude Code now [defers their tool definitions](https://code.claude.com/docs/en/costs): only the tools' names and the server's instructions sit in every request until a tool is used. That is much lighter than it was, but not nothing, and a server you never use still costs its share. A command-line tool the agent already knows costs nothing until it is used.

## 6. Delegate the noisy parts, carefully

A subagent works in its own context and hands back only its conclusion. That keeps long searches, big file reads and verbose test runs out of the main conversation, which then stays short and cheap for the rest of the session.

Many agents working side by side are another matter. Claude Code's docs put [agent teams at about seven times the tokens](https://code.claude.com/docs/en/costs) of a standard session when teammates run in plan mode, because each keeps its own context. Parallel agents are worth it when the work truly splits; as a default they multiply the bill. See [multi-agent development](https://sclaude.dev/materials/multi-agent-development.html) for when splitting pays.

## From habits to process

Each habit above can be taught, and each one fades under deadline pressure. The ones that last are those the process does by itself: a new session per step, a model per step, scripts for the gates, logs trimmed before the model reads them. What is left as a personal habit, such as answering within the cache's hour, is short enough to remember.

Measure the result per finished task, not per developer: the cost of a feature from plan to production, and how it moves as habits become process. A falling cost per task with stable quality is the number that shows the work paid off. [Measuring the effect of AI](https://sclaude.dev/materials/ai-impact-metrics.html) covers how to take it.

For a first reference point, Anthropic's docs put the average enterprise cost at [around $13 per developer per active day](https://code.claude.com/docs/en/costs), $150–250 a month, and under $30 a day for 90% of users. On a subscription plan, `/usage` shows which skills, subagents, plugins and tool servers the usage went to, which is where a heavy always-on file or an unused server shows up first.

> #### In SClaude
>
> Four of the six are built in. Every step of the cycle runs in a fresh session with the model that step needs, and the gates, the deploys and the waits run as scripts with no model at all. A review round stays in the same session only while its context is small enough to be worth keeping. The cost of each step and of the whole feature is recorded as it runs and shown on the metrics page and in the review report, so the bill is read per feature.

## Questions

**Which habit saves the most?**

Usually the cache and fresh sessions together: a long history paid for at full price after every break is the largest avoidable cost. Model choice comes next, on teams that run the strongest model for everything.

**Doesn't a fresh session lose context the agent needs?**

Only what is not written down. A plan, its acceptance criteria and the diff carry what the next step needs; the conversation that produced them mostly does not. If a step keeps needing the old discussion, the handover is missing something.

**Is compacting a session a good way to save?**

It is better than carrying a huge history, but it is a large request of its own, and it costs the most when the cache has already gone cold. Ending the session and starting the next step with a written handover is cheaper.

**Do these habits apply to other coding agents?**

Yes. Every provider charges for the context sent, most offer some form of prompt caching, and fresh sessions, model choice, scripts and lean instructions work the same way with any agent.
