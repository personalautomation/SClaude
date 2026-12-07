# The process map: SClaude's cycle as BPMN

https://sclaude.dev/materials/process-map.html · updated 2026-10-26

The cycle at a glance, then the whole process as BPMN, with every lane and every way back. It is drawn from the same model the tests check against the code, so the map never drifts from what actually runs.

[Open the map full screen →](https://sclaude.dev/presentations/bpmn_diagrams.html)

## What is on it

- **The cycle at a glance**: plan, code, pull request, review, sync with main, QA, merge, production, epilogue and retrospective.
- **The whole process as BPMN**, with a lane for each actor and every way back drawn: a remark at acceptance, a red regression, a review that finds something.
- **How a session changes the harness itself** (the blocks marked W) and the friction review after the sessions marked F.
- **Every command**, with the place it leads to.
- **A real feature played back** over the map, step by step.

It prints on A4: choose the paper and scale on the page itself, and the large map is cut between lanes into sheets that glue together.

The map shows the default setup. A product's own map, on its local proxy, shows the cycle its configuration runs — the review in CI or on the developer's machine, QA on a board or none, who merges — and nothing it does not.
