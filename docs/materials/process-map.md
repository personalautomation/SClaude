# The SClaude process map: every lane and every command

https://sclaude.dev/materials/process-map.html · updated 2026-10-26

The cycle at a glance, then the whole process as BPMN, with every lane and every way back. It is drawn from the same model the tests check against the code, so the map never drifts from what actually runs.

[Open the map full screen →](https://sclaude.dev/presentations/bpmn_diagrams.html)

New to it? [The AI SDLC process map, step by step](https://sclaude.dev/materials/ai-development-process-bpmn.html) explains why each step is there, with a real feature played through it. Its [config emulator](https://sclaude.dev/materials/ai-development-process-bpmn.html#try-the-ai-workflow-with-your-settings) redraws the map for your settings.

## What is on it

- **The cycle at a glance**: plan, code, pull request, review, sync with main, QA, merge, production, epilogue and retrospective.
- **The whole process as BPMN**, with a lane for each actor and every way back drawn: a remark at acceptance, a red regression, a review that finds something.
- **How a session changes the harness itself** (the blocks marked W) and the friction review after the sessions marked F.
- **Every command**, with the place it leads to.
- **A real feature played back** over the map, step by step.

It prints on A4: choose the paper and scale on the page itself, and the large map is cut between lanes into sheets that glue together.

The map shows the default setup. A product's own map, on its local proxy, shows the cycle its configuration runs — the review or none, QA on a board or none, who merges — and nothing it does not.
