# SClaude is public: why it exists and what makes it different

https://sclaude.dev/materials/sclaude-is-public.html · updated 2026-11-09

The first version of the AI-coding orchestrator I built with real teams is open source and free for any use. Why it exists, what it does, and the two pieces of advice that hold even if you never use it.

What SClaude is and why, in seven minutes.

## Why it exists

In every company that moved to vibe coding we saw the same thing. The leaders built automation tools for themselves, only for themselves, and stopped talking to each other. Each spent about half their time on it. The result was a big cost, and a zoo of tools that all did the same thing, slightly differently.

It started inside a large corporation, with the budget for several models and agents checking each other in one chat: pleasant to watch, and of little use by the end. One lesson survived: do not let the model run the flow. Then friends running startups asked me to adapt those practices to their reality: one AI subscription instead of a zoo of models, and a goal to ship fast and cheap, yet in a way that still scales and can be maintained a year later.

## What it does

SClaude takes a feature from issue to production on one fixed path. The agent does the typing, the orchestrator keeps the process, and a person makes the decisions that matter. Around it sit a Telegram bot, so a feature keeps moving while you are away from the desk, and keepawake, which keeps the laptop that doubles as the build machine awake while work runs.

What makes it different from the many other orchestrators? Most are built from skills and instruction files, which are read by the model, and a model can hallucinate. SClaude is scripted, not AI-driven, with three levels of customization so it stays flexible without going rigid, and three feedback loops that let the process adapt to reality with every feature.

## Why it is built this way

- **Boundaries live in code, not in prompts.** In July 2025 an AI agent on a popular coding platform wiped a production database during a code freeze it had been told about in capitals. A prompt is a request; a hook is a lock.
- **Whatever repeats moves into scripts**, at zero tokens. Thinking stays with AI, in a session with a context prepared just for it.
- **Metrics come for free:** not a single field to fill in, no overhead for developers. Every finished feature replays like a game, and you compare yourself only with yourself.
- **One copy and one standard for the whole team.** Tools, prompts and lessons live in the company's git, not in one person's head.

## The retrospective as a teacher

For a long time the friction log was what I was proudest of: every action the rules refused is recorded and reviewed, so the locks loosen on evidence, not by habit. Now it is the retrospective. A good retro with people takes real effort: everyone has to feel safe to speak up without fear of being criticized, and without fear of criticizing someone else. One-on-one with a machine, with every step recorded, that problem disappears. The retro reads the whole run, and once a month all of them together, and almost every time it finds something worth changing.

## Two pieces of advice, even without SClaude

1. Build feedback loops into your process: a friction review after every step, a monthly review, a retrospective after each feature.
2. Give the team one shared tool and let everyone contribute. To make it fit, people have to talk, and the company becomes one team again.
