# Why we scripted the orchestrator instead of trusting prompts

https://sclaude.dev/materials/why-a-scripted-orchestrator.html · updated 2026-10-12

A walkthrough of one real feature, from the plan to production and the clean-up, and the reason the flow around the agent is a script rather than another prompt.

## The walkthrough

A real feature, start to finish: planning and coding with the friction log, then the pull request, AI review, production, the checks after the release and the clean-up. Built on a separate demo project, since a client's code is not for showing.

## Why not agents and skills

Because prompts are not guarantees. Even with explicit instructions and plenty of IMPORTANT warnings, a model can invent a new status, switch languages or ignore the options it was given. For a production workflow I need more than good intentions from an assistant:

1. **Controlled context.** Separate sessions for planning, coding, documentation, the pull request, review, testing and deployment. Less irrelevant context means fewer tokens.
2. **Controlled models.** A cheaper model for the stages that do not need the strongest one.
3. **Hard constraints.** Protocols and allowed actions enforced, not only asked for in a prompt.
4. **Feedback loops.** Find the friction, and adjust the flow where AI struggles.

The result is lower token use and a more consistent process.

## What you see in the second half

On LinkedIn the walkthrough went out in two posts; this half is [part 2](https://www.linkedin.com/feed/update/urn:li:activity:7515284574118043649/).

People decide at checkpoints, the review runs in sessions of its own, quality gates run by themselves, and the friction log records every time a rule stopped the agent, so the process can be adjusted where it gets in the way. The goal is not to hand development over to AI, but to run, and keep improving, a reliable process around it.

This is what interests me about AI development: not only using AI to write code, but engineering the tools, constraints and flows that make it useful and predictable at scale. In many ways that is closer to project management than to programming: designing the process, managing the constraints and making the whole system work.
