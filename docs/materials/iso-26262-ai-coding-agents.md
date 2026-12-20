# AI coding in regulated industries: ISO 26262, IEC 61508, ISO 27001 and an audit trail

https://sclaude.dev/materials/iso-26262-ai-coding-agents.html · updated 2026-11-19

Safety and security standards were written before AI agents wrote code. They still answer the question, if you read them as they are: a tool you cannot trust is allowed when nothing it gets wrong can pass unnoticed, and when you can prove it. If we cannot standardize the AI, we can standardize the process and the checks.

## What ISO 26262 asks of a software tool

Functional safety has the most precise rules for tools, so it is the best place to start. Even teams outside automotive can borrow the reasoning. [ISO 26262-8](https://www.iso.org/standard/68390.html), clause 11, does not ask whether a tool is good. It asks two things.

- **Tool impact (TI).** Can a fault in the tool put an error into the product, or hide one? If it cannot, the tool is TI1. If it can, it is TI2.
- **Tool error detection (TD).** How sure are you that such an error is prevented or caught before release? High confidence is TD1, medium is TD2, anything less is TD3.

The two together give the tool confidence level (TCL):

|  | TD1: errors caught with high confidence | TD2: medium | TD3: low or unknown |
|---|---|---|---|
| TI1: cannot introduce or hide an error | TCL1 | TCL1 | TCL1 |
| TI2: can | TCL1 | TCL2 | TCL3 |

A TCL1 tool needs no qualification. A TCL2 or TCL3 tool does, by one of four methods: increased confidence from use, evaluation of the tool's development process, validation of the tool, or development of the tool to a safety standard. The higher the ASIL, the fewer of these the standard highly recommends.

[IEC 61508-3](https://webstore.iec.ch/en/publication/5517), clause 7.4.4, sorts tools the same way, into three classes. A T1 tool produces nothing that reaches the executable code. A T2 tool supports testing or verification: it can miss a defect, but it cannot create one. A T3 tool produces output that can, directly or indirectly, become part of the executable code. A T3 tool needs evidence that it is fit, or that its errors are caught.

## Can an AI agent be qualified?

An agent writes code. So a fault in it can put an error into the product: it is TI2 in ISO 26262 and T3 in IEC 61508. There is no argument about this part. The open question is whether the agent itself can earn enough confidence to be trusted, the way a compiler is.

The four methods were written for tools that stay the same. An agent strains each of them, but none is closed:

- **Confidence from use** needs a history of the same version in similar use. A model changes every few weeks. A team can pin a model version and build a history for it, but each upgrade starts that history again.
- **Validation** needs tests that show the tool does its job correctly. For an agent, these tests are *evals*, and this is where the real work is today (below).
- **Evaluating the development process** or **developing to a safety standard** would have to cover how the model was built and trained. A team that buys a model cannot produce that, though vendors publish more about their testing every year.

### How regulated teams test an AI agent before they use it

Teams that take this seriously do not trust a public benchmark score. They test the agent on their own work, the way any tool is validated for its intended use:

- **An eval set from their own history.** Past changes with known good outcomes: the requirement, the code a person accepted, the tests that had to pass. The agent gets the same requirement, and its result is checked by the same tests and reviewed against the same rules. Public benchmarks such as SWE-bench show the method; a team's own set shows whether it holds on their code, language and coding rules.
- **Known traps.** Cases built to catch the errors that matter in the domain: an unchecked return value, an integer overflow, a missed boundary, a secret written into code, a test weakened so it passes. The question is not only "does it solve the task" but "what does it get wrong, and is that caught".
- **Repeated runs.** The same task run many times, because the agent's output varies. The spread of results matters as much as the average.
- **A pinned version, tested again on change.** The model, its version, the instructions and the tools it may use are fixed and recorded. A new model version is treated as a new tool: the evals run again before it is used.
- **Monitoring in use.** After release, the same measures keep running on real work: how often its changes are reworked, rolled back or rejected in review.

Finance has done this for years under another name. Banks validate every model they rely on under model risk management rules, such as the US Federal Reserve's SR 11-7: an independent check of what the model is for, tests of its results against outcomes, and ongoing monitoring. Many now apply the same discipline to AI tools. In pharma, risk-based validation under GAMP 5 and the FDA's Computer Software Assurance approach asks the same question: what is this tool used for, and how much testing does that risk call for?

Evals give real evidence. They show how a specific version behaves on a specific kind of work, and they tell a team where the agent is weak, so the checks after it can be aimed there. What they cannot do is cover the request nobody foresaw, and an agent meets those every day. That is why, in practice, evals support the argument, and the checks after the agent carry it. A team that rests the whole safety case on the agent's eval score will find an assessor asking about the cases the evals did not cover.

So the answer to the question is: the agent, partly. But the development process around it and the result it produces can be qualified and validated in full, and that is what the rest of this article is about.

## The way that works: standardize the process and the checks

The TCL table has one more way to TCL1, and it is the one that holds up. A TI2 tool is TCL1 when its errors are caught with high confidence: TD1. The standard does not care where that confidence comes from. It can come from the checks that every change goes through after the tool is done.

> **If we cannot standardize the AI, we can standardize the process and the checks.** The agent stays a tool you do not trust. What you trust is the path every change it makes has to take, and the record that it took it.

This is how code generators are usually handled already. Their output is not trusted because the generator is qualified. It is trusted because it passes the same review, analysis and tests as code a person wrote. An AI agent fits the same pattern. Practitioners describe the same route: decide the tool's level explicitly for each workflow, and make the independent checks strong enough to claim TD1.

Two consequences follow, and both matter to the plan:

- **The level belongs to the workflow, not the tool.** The same agent can be TCL1 in a project where every change is reviewed, analysed and tested, and TCL3 in one where its output goes in on trust. Vibe coding on its own sits at TCL3; the same agent inside a checked workflow reaches TCL1.
- **The checks must not depend on the agent.** A test the agent wrote and then made pass, or a review by the same conversation that wrote the code, is not independent detection. It is the tool checking itself. An instruction that tells the agent to check its work is the same thing.

A public case shows why. In February 2026 [Cloudflare rebuilt most of Next.js](https://blog.cloudflare.com/vinext/) in under a week, with one engineer directing an AI agent, for about $1,100 in tokens. Almost every line was written by AI, and the project had over 1,700 unit tests and 380 end-to-end tests. Days later a [security audit](https://www.hacktron.ai/blog/hacking-cloudflare-vinext) found two dozen problems, four of them critical: one user's data could end up in another user's response, and a URL encoded twice got past the access check. All tests passed. They sent one request at a time, and nobody had written a test for what nobody had thought of. Tests written with the code check the code against its author's idea of it. Independent detection has to come from somewhere else.

AI-written code also gets no special treatment from coding rules. Allowances some guidelines make for generated code were written for model-based generators, whose output is predictable from the model. An agent's output is not. Treat its code as if a person wrote it: the full MISRA or project rule set, the full analysis.

## Three ways a team can work with AI agents

The standards are one side. The other is what an auditor actually meets. Teams use agentic coding, AI-assisted development with agents that write and run code, in one of three ways, and one of them is built for an audit.

- **Vibe coding.** A developer asks, the agent writes, the developer accepts what looks right. Fast, and fine for a prototype. On its own it gives a regulated product no requirement before the code, no independent check and no record beyond the commit: those have to be added around it.
- **An SDLC written in instructions.** The team writes its process into the agent's instructions: CLAUDE.md, AGENTS.md, a set of skills. "Always write tests. Never push to main. Ask before deploying." This is better, and it is where most teams stop. But an instruction is a request. A model under pressure, in a long session, after its context was compacted, can skip it, and nothing records that it did.
- **An SDLC the tooling enforces.** The process lives outside the agent, in a harness around it: scripts, hooks and quality gates that are deterministic and run whatever the model decides. The agent cannot merge, because the command is refused. A step does not close because the agent says "done", but because the tests are green. And every step leaves a record.

|  | Vibe coding | SDLC in instructions | SDLC the tooling enforces |
|---|---|---|---|
| Requirement fixed before the code | No | If the agent follows the instruction | Yes: approved by a person, code refused until then |
| Who can merge and deploy | Whoever runs the agent | The agent, if it ignores the rule | A person; the agent's command is refused |
| Independent review | The author's glance | Often the same session reviewing itself | A separate review with a clean context |
| Tests as evidence | Whatever ran | The agent's report that they passed | Run by scripts; the gate reads the result |
| Access to production keys | The developer's own | The developer's own | Per step; production keys outside the agent's reach |
| What the agent did | Lost | In a transcript nobody keeps | Kept, with hashes |
| Proof the record was not edited | None | None | A hash chain, its head published outside |

An auditor does not need to understand AI to read this table. The first two columns rest on trust in a person or a model. The third rests on controls, which is what every standard below asks for.

## Pharma: audit trails were always the rule

SClaude's author, Ilia Poliakov, spent six years building software in pharma, and before that worked in the financial sector. In both, the same lesson held: nobody asks you to trust a tool. They ask you to show what happened, who approved it, and that the record was not changed. That is why SClaude keeps an audit trail at all.

Pharma made this a formal rule long before AI. Software that touches regulated data or processes is validated under GxP, usually by the risk-based approach of [ISPE's GAMP 5](https://ispe.org/publications/guidance-documents/gamp-5-guide-2nd-edition), whose 2022 second edition added guidance on AI and machine learning. Its records fall under the FDA's [21 CFR Part 11](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-11) and, in the EU, under [GMP Annex 11](https://health.ec.europa.eu/medicinal-products/eudralex/eudralex-volume-4_en).

- **21 CFR Part 11**, section 11.10(e), asks for "secure, computer-generated, time-stamped audit trails" of every action that creates, changes or deletes a record, and says a change "shall not obscure previously recorded information".
- **Data integrity** is judged by ALCOA+: a record is attributable, legible, contemporaneous, original and accurate, and also complete, consistent, enduring and available.
- **Computer system validation** asks for the intended use, the risk, and evidence that the system does what it should, before and after every change.

Apply this to AI-written code and the answer is clear. The agent is a tool that changes regulated software. Its changes need the same change control as anybody's. The record of what it did must be attributable to a session, made at the time, original, and impossible to change without a trace. A transcript nobody keeps fails ALCOA+. A hash-chained trail with each session's model, prompt hash and transcript hash is close to what an inspector expects.

## Banks and finance: the same answer in other words

Financial firms rarely speak of tool qualification. They speak of compliance, AI governance, change management, segregation of duties and evidence. The question is the same, and so is the answer.

- **[ISO/IEC 27001:2022](https://www.iso.org/standard/27001)** asks for a secure development life cycle, secure coding, security testing and change management (Annex A controls 8.25, 8.28, 8.29 and 8.32). An agent's change is a change: it needs the same approval, testing and record.
- **PCI DSS v4**, requirement 6, asks that custom software is reviewed before it reaches production, by someone other than its author. An agent reviewing its own code does not meet that.
- **SOC 2** (change management, CC8.1) and **SOX** IT general controls ask that changes are authorised, tested and approved, and that the person who writes a change is not the one who ships it.
- **The EU's Digital Operational Resilience Act** (Regulation 2022/2554, applied since 17 January 2025) asks financial entities for documented ICT change management with controlled, recorded changes.

Not one of these forbids AI-written code. Each of them rests on separation of duties and records, so the same agent meets them once those are added around it. An SDLC written in instructions is a good start, and it becomes defensible once controls enforce it and records show they ran. What passes is a process where the agent writes, something independent checks, a person approves, and the record shows all three.

## The evidence an auditor will want to see

An argument is only as good as its records. Whatever the sector, a team should be able to show this for any change an agent made:

1. **A classification**For each workflow the agent is used in: what it can affect, the checks that catch its errors, the resulting level, and why.
2. **The requirement**Which requirement the change serves, written and approved before the code, so the code cannot redefine it.
3. **The tool's configuration**Which model and version, with which instructions, made which change.
4. **What the agent did**The commands it ran and the files it changed, kept as they happened.
5. **Independent review**A record of review by someone, or something, that did not write the code.
6. **Analysis and tests**Static analysis results, the tests run, their results and their coverage, on the code as merged.
7. **Approval and separation of duties**Who approved the merge and the release, and proof the agent could not do it alone.
8. **Records that cannot change quietly**Evidence that the records above were not edited after the fact.

Most of this is what a regulated process asks for anyway. What is new is points 3, 4 and 8: the tool itself is now part of what must be traced.

Point 7 is where today's agent tools are weakest. [A 2026 study](https://arxiv.org/abs/2608.15678) read the documentation of four agentic coding tools against eighteen policy documents from seven providers. The terms make the user responsible for checking what the agent produced. Nothing the tools record shows that the check took place. Source control tells you who committed. An auditor wants to know who decided.

## The question an auditor will ask

Regulated teams want the same speed from AI agents as everyone else. A bank, a car maker, a hospital supplier or a rail signalling company can see what agents do for a startup. But their code goes to an auditor or an assessor. And the first question will be: how do you know you can trust the tool that wrote this code, and how do you prove what it did?

This matters in every sector where a software change has to be justified, not only made:

| Sector | What governs the code |
|---|---|
| Automotive | ISO 26262 (functional safety), ISO/SAE 21434 (cybersecurity), Automotive SPICE (development process), ISO/PAS 8800 (AI in vehicles) |
| Industrial control, energy, process plants | IEC 61508, IEC 61511, IEC 62443 (secure development of industrial products) |
| Rail | EN 50716, which replaced EN 50128 |
| Machinery | ISO 13849 and IEC 62061 (safety-related control systems) |
| Nuclear power | IEC 60880 (software for safety functions) |
| Pharma and life sciences | GxP, GAMP 5, FDA 21 CFR Part 11, EU GMP Annex 11 |
| Medical devices and health software | IEC 62304, the FDA's and the EU MDR's expectations |
| Aviation and space | DO-178C with DO-330 for tools |
| Banks, payments, insurance | ISO/IEC 27001, PCI DSS, SOC 2, SOX change controls, the EU's Digital Operational Resilience Act, Basel's BCBS 239 for risk data |
| Public sector and critical infrastructure | ISO/IEC 27001, NIST's Secure Software Development Framework (SP 800-218), national security baselines, NIS2 in the EU |

None of these standards names AI coding agents. That does not leave a gap. Each already has rules for the tools used in development, for how a change is reviewed, and for the records of it. An AI agent is a tool. Its changes are changes. The rules apply as they are.

## Where SClaude stands

SClaude is built on the same idea the standards point to: the agent is not trusted, the path is. It is an open-source harness and orchestrator for Claude Code: an AI SDLC, a software development life cycle the tooling enforces, the third column of the table above. That makes it a strong step toward the evidence an auditor wants. Each change an agent makes goes the same fixed way, and each gate closes on a result, not on the agent saying "done".

> #### In SClaude
>
> **The requirement before the code.** Step 1 writes a plan and acceptance criteria into the issue, and a person approves them before any code exists. In planning, a hook refuses every attempt to write code. The plan also names what the change must leave as it is, such as a check, a permission or a flow others rely on. The coding session asks before touching it, and the review reads the change against it.

> #### In SClaude
>
> **Rules enforced at the moment of action: policy as code.** Hooks refuse merging a pull request, pushing to the main branch, force-pushing, skipping a git hook, promoting migrations to production and deploying to production without a person's yes. The refusal happens as the command is tried, whatever the conversation said before. Every refusal is logged and reviewed. See [hooks as guardrails](https://sclaude.dev/materials/hooks-as-guardrails.html).

> #### In SClaude
>
> **Independent checks.** The review runs as its own session with a clean context, apart from the one that wrote the code, round by round until it finds nothing substantive. The tests run as scripts, quality gates in the Definition-of-Done sense, at up to four points: locally, on a preview, on production and after a rollback. A person accepts the work on a preview, with a recorded demo of it. Merging and shipping to production stay a person's decision: a human in the loop at merge and release.

> #### In SClaude
>
> **Least privilege, and isolation.** Each step gets only the keys its rights allow, through a key broker. Production keys can live in a vault under a user of their own, or in the product's GitHub Actions, where no session can read them: production then ships only the protected branch's head. Each feature runs in its own copy of the repository, with its own dev server, its own preview and, where the product supports it, its own database: a migration written for one feature cannot reach another's data. What a person sends a session is checked too: a message that holds a key from the product's secrets file, or a key that says what it is, is stopped before it leaves the machine. See [protecting secrets from AI agents](https://sclaude.dev/materials/protect-secrets-from-ai-agents.html).

> #### In SClaude
>
> **A tamper-evident audit trail.** Every feature keeps an audit trail, the provenance of every change, chained by hash: every step and gate, every refusal, every answer to the process's questions with the question and who gave it, and every agent session that works on the feature, review passes included, with who it was opened for, its model, the SHA-256 hash of its full prompt and, when it ends, the hash of its transcript, which holds every command it ran and every answer the person gave inside it. Each line carries the hash of the line before it, so a line changed, removed or slipped in afterwards breaks the chain. The trail's last hash is published on the issue each time the issue's summary is updated, so lines cut from the end are caught too. `sclaude audit` checks both.

> #### In SClaude
>
> **Measured, not claimed.** The four DORA metrics, rework, code churn, review threads and their fate, and what every feature cost, collected from the process itself with no form to fill. A rollback is found and counted by itself. An auditor asking "how often do changes fail?" gets a number.

> #### In SClaude
>
> **A written process that matches the running one.** Auditors often find that the documented procedure and the real one have drifted apart. SClaude's process map is built from a model in its code, and its tests fail when the code gains a command, a step or a way back that the map does not show. The process you show an auditor is the process that runs. See [the process as BPMN](https://sclaude.dev/materials/ai-development-process-bpmn.html).

> #### In SClaude
>
> **Deviations recorded and reviewed.** Every refusal by a hook and every obstacle a session hits goes into a friction log. After each step a friction review decides what to do with it: fixed, put off, or deliberate, and the issue shows the verdict. After each feature a retrospective improves the process itself. Pharma calls this deviation management and CAPA; banks call it continuous improvement of controls.

> #### In SClaude
>
> **Four eyes on production.** With production run through GitHub Actions, the `production` environment's required reviewers make every production operation wait for a person's yes in GitHub's app. The keys are not forbidden to the agent's session; they are not there at all. That is separation of duties an auditor can check in the repository's settings.

> #### In SClaude
>
> **Rollback as a controlled event.** A rollback can only take an earlier production deployment. The tests run again after it, an incident comment goes on the issue, and the metrics count it as a failed change by themselves. That is the record an ICT incident needs under the EU's Digital Operational Resilience Act.

> #### In SClaude
>
> **Acceptance you can watch.** The demo a person accepts is recorded: one video per scenario, the steps beside it, a link to any second of it, and steps to try by hand. An auditor sees what was accepted, not only that something was. Steps a person must run by hand after a deploy are written into the plan, and SClaude says them when production goes live, so none is forgotten.

> #### In SClaude
>
> **The rules in force, versioned with the code.** The team's rules for agent sessions, its bans and its prompt additions, live in the product's own repository, in `.sclaude/team/`, and change through commits like the code. For any change you can see which rules applied when it was made.

SClaude runs on your own machines and talks only to the services you already use, under your own logins. It has no telemetry. Where data may not leave the company, Claude Code can be pointed at a model behind your own [LLM gateway](https://sclaude.dev/materials/llm-gateway.html).

The team brings the parts that belong to its own product: the level of each workflow, its static analyser, its coding rules and its coverage targets. SClaude runs the commands the team names in the product's config at each gate, and keeps the record that they ran.

### And can you trust SClaude itself?

SClaude is a tool in the chain too, so an assessor will ask the same question about it. It is built to answer it:

- **Open source.** The whole tool can be read: an assessor or the team's own engineers can see exactly what each gate does. This is what the method "evaluation of the tool's development process" needs, and a closed tool cannot give.
- **Tested.** SClaude has its own suite of 139 test benches. A change to it does not go out with a red one.
- **Every change recorded.** Each release carries the notes of every commit in it. The ship workflow in a product's repository pins SClaude by a full commit hash, not a moving branch. The vault's release archive is signed, and the outside tools it runs are pinned by their SHA-256 hashes.
- **The same version, used again and again.** A pinned version, used feature after feature, builds the history the method "increased confidence from use" asks for.

## Traceability from requirement to production, in one issue

Traceability is where most AI coding setups are weakest and where auditors look first. A regulated process has to answer the same chain of questions for every change: what was asked, what was agreed, how it was built, who checked it, who accepted it, and where it went. With vibe coding the chain has to be rebuilt by hand afterwards. With an SDLC written in instructions, each link depends on the agent remembering to write it down.

Automotive SPICE asks for exactly this: bidirectional traceability from requirements to code, tests and release. In SClaude the chain is written by the process itself, into the feature's GitHub issue, as the work happens: a traceability matrix nobody fills in by hand. One issue holds the whole story:

| The auditor's question | Where the issue answers it |
|---|---|
| What was asked? | The issue's description, as the person wrote it, and a **User request** comment that restates it, with every addition marked as the owner's and every change from the description named. |
| What was agreed before the code? | Numbered **acceptance criteria** (AC1, AC2…), written in planning and approved by a person before any code exists. Each one is ticked when it is met. |
| How was it built? | A **Sessions and progress** table: every step and every agent session, with its id, start and end; each review session with how many findings it raised and how many rounds it took; each fix after a red test run; the branch and the pull request. |
| Who checked it? | Each review round in the same table, the review threads on the pull request, and the test results at each stage: local, preview, production. |
| Did a person accept the AI's result? | The developer accepts the work in step 2, after a recorded **demo** posted to the issue: one video per scenario, with steps to try by hand. QA leaves a **QA Accepted** comment. Where QA was set to automatic, the comment says so in plain words: nobody looked. |
| Where and how was it deployed? | Labels `deployed-preview` and `deployed-prod`, the preview's address, the regression result at each stage, and a **Current status** comment: merged, in production as of which commit, how many criteria are ticked. |
| What does the product do now? | A **Current behaviour** section, which says where the shipped product differs from the original description. |
| Was any of this changed afterwards? | The head of the feature's hash-chained **audit trail**, published in the summary. |

![Parts of one feature's GitHub issue: the Sessions and progress table with every step, session and review round; the ticked acceptance criteria; the deployed-preview and deployed-prod labels and the Current status comment](https://sclaude.dev/media/notes/issue-traceability.jpg)

One feature's issue, three parts of it: how it was built, what was agreed, where it went. The process wrote all of it as the work happened.

Beyond the issue, SClaude also records where the person stepped in, and how often. Every answer a person gives to the process's questions is a line in the feature's history and its audit trail, and every answer given inside an agent session is in that session's transcript, whose hash the trail keeps. The metrics page counts the interventions per feature, how far the agent ran between two of them, and the share of sessions nobody had to step into. That answers a question regulated teams are starting to hear: how much of this was the machine's decision, and how much a person's?

The process map replays any feature's history step by step, so a reviewer who is not a developer can see the path it took, including every way back: a failed test, a review round, a remark from the person.

## What is coming in the standards

The standards are catching up, slowly, and a team should know where they are heading.

- **[ISO/IEC TR 5469:2024](https://www.iso.org/standard/81283.html)**, functional safety and AI systems. A technical report: informative, nothing to certify against. Its scope includes the use of AI systems to design and develop safety-related functions, which is exactly the case of a coding agent.
- **[ISO/PAS 8800:2024](https://www.iso.org/standard/83303.html)**, road vehicles, safety and AI. It is about AI inside the vehicle. For the tools around it, it points back to ISO 26262-8 clause 11.
- **[ISO/IEC TS 22440](https://www.iso.org/standard/89535.html)**, functional safety and AI systems, requirements. Still a draft. It is the first that will set requirements, including for the use of AI to design, develop and verify safety-related functions.
- **[ISO/IEC 42001:2023](https://www.iso.org/standard/81230.html)**, the AI management system. A company that only uses AI tools can certify against it too. Its controls ask for an AI policy, defined responsibilities, records of how AI is used, and checks on the AI supplier.

None of them is likely to let an agent be qualified on evals alone. Everything points the same way: the process around the AI is what gets assessed.

## Questions

**Does ISO 26262 forbid code written by AI?**

No. It has no rule about who or what writes the code. It asks how far you can trust the tools you use, and an AI agent is one of them. Code an agent wrote is allowed when the errors it may contain are caught with high confidence.

**Can an AI coding agent be qualified or validated?**

Partly. The good news is that the SDLC process the agent works inside, and the result it produces, can be qualified and validated. For the agent itself, the well-known practice is evals on the team's own past work, with a pinned model version and repeated runs: they give real evidence of how it behaves and where it is weak, but they cannot cover every request it will meet. What sets SClaude apart from similar tools is the process: it is fixed, enforced and recorded, so it can be assessed. The result goes through the same review, analysis and tests as code a person wrote, with the evidence kept. That is what makes the agent TCL1 (TD1) for the workflow, and it is the argument an assessor can accept.

**Can pharma use AI coding agents under GxP and 21 CFR Part 11?**

Yes, as a tool inside a validated process. The agent itself is not validated; the process around it is: requirements before the code, risk-based testing, independent review, change control, and an audit trail that is attributable, contemporaneous and cannot be changed without a trace. With that in place, code an agent wrote is held to the same standard as any other code in a GxP system, and can meet it.

**Can a bank use AI coding agents under ISO 27001, PCI DSS or SOC 2?**

Yes. None of them forbids AI-written code. They ask that every change is approved, tested, reviewed by someone other than its author, and recorded. An agent fits when the process around it does that and keeps the evidence. The agent a developer already uses fits too, once the separation of duties and the record are added around it.

**Is vibe coding allowed in a regulated industry?**

For prototypes and internal experiments that never reach production, usually yes. For production code, only if its output goes through a controlled SDLC: a requirement fixed before the code, an independent check, and a record of what the tool did. The same agent and the same speed; what changes is the path the code takes.

**Is an SDLC written into CLAUDE.md or AGENTS.md enough for an audit?**

It is a good first step. To pass an audit, add what an instruction alone cannot give: an instruction is a request the model can skip, and nothing records whether it was followed. An auditor wants controls that cannot be skipped, such as hooks that refuse a command and gates that read test results, and records that show they ran.

**What about IEC 61508, IEC 62304 and DO-178C?**

An agent is a T3 tool under IEC 61508: its output becomes executable code. The route is the same: show that its errors are caught by independent verification. Medical software under IEC 62304 and aviation under DO-178C lead to the same answer: the output is verified as fully as hand-written code, and the process keeps the records.

**Is a test written by the agent independent?**

Not on its own. If the agent wrote both the code and its test, the test can share the code's mistake. Keep requirements and acceptance criteria fixed before the code, review the tests themselves, and add analysis and tests the agent did not write.

**How do you keep requirements traceability with AI coding agents?**

Fix the requirement and its acceptance criteria before the code, and have the process, not the agent, write each later link: the sessions that built it, the review rounds, the test results at each stage, the person's acceptance, and where it was deployed. In SClaude all of it lands in the feature's issue, from the request to the commit in production.

**What should an audit trail for AI-generated code contain?**

For each change: the requirement, the model and version, the instructions it was given, what it ran, who reviewed and approved it, the test and analysis results, and proof none of it was edited afterwards. Hashing the prompt and the transcript, and chaining the records by hash, gives that proof while the prompts and transcripts themselves stay where they are, out of the trail.

**Does the EU AI Act make coding agents high-risk?**

No. Coding assistants are not among the high-risk uses the Act lists. Using one to build a safety component does not change that: what ships is ordinary code, and the safety and security standards above are what govern it.

SClaude's author has spent a long career in regulated industries: six years in pharma, and finance before that. If you want to bring this way of working into your own process, with your standards, your tools and your auditors, we can help you adapt it: [write to us](https://sclaude.dev/contact.html).
