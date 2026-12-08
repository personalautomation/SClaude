# Anthropic's AI-native SDLC playbook, play by play in practice

https://sclaude.dev/materials/the-playbook-play-by-play.html · updated 2026-11-23

Has anyone ever told you how things should be, but not how to get there? Anthropic's AI-native SDLC playbook can feel like that: a good guide to how a team should work with coding agents, without how to build it. Here is how one open-source tool does each play.

Anthropic's [The AI-native SDLC playbook](https://claude.com/resources/articles/the-ai-native-sdlc-playbook) puts it in one line: "Build is no longer the constraint — the human-speed steps around it are." We are all on that road. SClaude is open source, so you can see how others have done it, and not repeat their mistakes while racing for speed. It is built on the same principles; here is each play.

## Plan

The playbook: "With a solid plan, the implementation is often a single pass." In SClaude a feature starts from a line typed in the terminal or on a phone, or from a GitHub issue the team already has. A person approves the plan, and the build starts fresh from it. Late changes are welcome: SClaude helps update the issue, the plan and the criteria.

## Build

The playbook: "A skill is a control, though an advisory one." So the rules live in hooks, in layers. Each feature gets its own worktree and dev server, and, where the project uses them, its own database and preview, so parallel features never get in each other's way.

## Test

Claude checks its own work. Regression is a script: the same result every time, at zero tokens. A step ends on green tests, not on a model saying "done".

## Evals

Hooks and prompts are tested on every change, and every real feature is a test too: a friction review after each step and a retrospective after each feature. The playbook: "When Claude makes a mistake twice, the correction goes into CLAUDE.md." In SClaude nobody has to notice the second time; the tool counts it.

## Deploy

The playbook: the agent "may act up to the production gate and cannot pass it." Merge, deploy and rollback are done by SClaude, by script, strictly by the rules.

## Maintain

Hosting and database platforms already watch production well. SClaude's users are small teams, so it plugs into the best of those tools instead of copying them.

The playbook is the map. SClaude is a road built on it: [a Claude Code SDLC](https://sclaude.dev/materials/claude-code-sdlc.html) for a team. [The review recipes](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html) are the part of the road that took the longest to build.
