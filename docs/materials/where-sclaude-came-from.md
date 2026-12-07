# Where SClaude came from

https://sclaude.dev/materials/where-sclaude-came-from.html · updated 2026-10-20

It started inside a large corporation and grew up in startups. This is how SClaude came to be, what is worth a look in it, and the feedback loop I am proudest of.

## From a corporation to startups

First, AI went into the product we were building. Then it took over many of our operations, built into the processes or watching over them. Then it reached how we built software: planning, review and, yes, vibe coding, where "manageable" also means control over what AI is doing. There we had the budget for several models and agents checking each other in one chat. Pleasant to watch, and of little use by the end. One lesson survived: do not let the model run the flow.

Then friends running startups asked me to adapt those practices to their reality: one AI subscription instead of a zoo of models, and a goal to ship fast and cheap, yet in a way that still scales and can be maintained a year later.

That became SClaude, an orchestrator for Claude Code, with a few tools around it: a Telegram bot, so a feature keeps moving while you are away from the desk, and keepawake, for the laptop that doubles as the build machine.

## What is worth a look

- **A fixed path for a feature:** issue, plan, code, pull request, review, sync with main, QA, merge, production. Each step closes on evidence, never on a model saying "done".
- **Controlled context and models:** a fresh session per step, the strongest model only where judgement matters, scripts for everything that repeats.
- **A friction log:** every action the rules refused is recorded and reviewed, so the locks loosen on evidence, not by habit.
- **A retrospective after every feature.**

## The retrospective as a teacher

For a long time the friction log was what I was proudest of. Now it is the retrospective. A good retro with people takes real effort: everyone has to feel safe to speak up without fear of being criticized, and without fear of criticizing someone else. One-on-one with a machine, with every step recorded, that problem disappears. The retro reads the whole run, and once a month all of them together, and almost every time it finds something worth changing.

It is open source under the MIT licence, so take what is useful, and tell me where it is wrong.
