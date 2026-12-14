# AI SDLC process map: our AI development process in BPMN

https://sclaude.dev/materials/ai-development-process-bpmn.html · updated 2026-12-14

An AI agent writes a feature in half an hour. Getting that feature safely to production takes a process. This is the AI development process we arrived at, drawn as a BPMN diagram: what each step does, why we keep it, and how one real feature went through it, with the time, the cost and the tests that failed.

## The whole process in half a minute

A process you can see is a process you can manage. This is our whole AI SDLC on one process map, from the issue to production. Below, a real feature goes through it. It was an app that installs on a phone, works in five languages and opens with no network. It started at 20:25. At 10:05 the next morning it was in production, with its tests green.

SClaude plays this from the feature's own record. The clock shows how long the feature stood on each step, the night included. The dollars are what Claude Code counted for it. Look at the red line: the preview failed, and the feature went back.

| Step | Time on it | Cost | What happened |
|---|---|---|---|
| Plan | 5 min | $1.65 | A plan with 21 acceptance criteria |
| Code | 36 min | $10.05 | Built, tested and accepted |
| Pull request | 2 min | $0.34 | Opened with the criteria in it |
| Review | 12 h 16 min, with the night | $35.61 | 19 rounds, 46 findings: 42 fixed, 4 declined |
| Preview | 4 min, and 10 min for the fix | $1.21 | Tests failed, one fix, tests passed |
| Merge | 11 min | – | Waited for a person's yes |
| Production | 1 min | – | Released, tests passed |
| Epilogue | 1 min | $0.29 | The result written into the issue |

The total is $49.15. The code itself took 36 minutes. Everything around the code took the rest, and that is the part a process has to solve.

[Try it with your settings ↓](#try-the-ai-workflow-with-your-settings) [See the full BPMN map ↓](#the-full-map-every-lane-and-every-command)

## How to read the BPMN diagram

You do not need to know BPMN. It is a standard way to draw who does what, and in which order: a flow diagram with a lane for each participant. The lanes here are columns: you, QA, the script (SClaude), a Claude session, GitHub. Work moves down.

- **Purple** is a Claude session. The model works here, and tokens are spent here.
- **Green** is the script. It does the same thing every time and costs no tokens.
- **Red blocks** are people. **Yellow blocks** are checks and choices.
- **Red dashed lines** go back. There are many of them, and they matter most: they say what happens when something goes wrong.
- The letters are small maps of their own: **S** checks the main branch, **R** runs the tests, **F** reads what got in the session's way, **W** may improve SClaude itself.

![The process map with the pointer on the plan step: its arrows are lit, the rest is faded, and a note says which model runs it, what it does and which command leads to it](https://sclaude.dev/media/process/hover.png)

Point at any block and the map explains it: what runs there, on which model, and which commands lead to it.

The colours show the main idea of the process: AI agents write and review, a script runs the quality gates. **The model does the work that needs judgment. The script owns the path.** We tried it the other way, and a model that runs the process invents new statuses and ignores the options it was given. [The approaches compared](https://sclaude.dev/materials/orchestrator-vs-agent-swarm.html) tells that story.

## Try the AI workflow with your settings

Teams work in different ways, so the AI development workflow is not the same for everyone. Choose a case or change any setting, and see what your process would look like. It is the same map SClaude would draw for your project.

The emulator needs JavaScript. [The full map](https://sclaude.dev/presentations/bpmn_diagrams.html) shows the process with every step on.

Some things do not change, whatever you choose. The plan comes before the code, and the checks come before the merge. Auto mode removes the questions, not the tests.

## 1. Plan: agree before the code exists

![The start of the map: sclaude new leads to the plan session, the plan goes to a person, corrections go back, an approved plan goes on](https://sclaude.dev/media/process/step-plan.png)

Corrections go back to the plan as many times as you need. Only an approved plan goes on.

**Why it is there.** A wrong idea costs a sentence to fix in a plan and a day to fix in code. An AI agent never says "I did not understand the task". It fills the gaps with guesses and builds them well.

**What happens.** You pick an issue. The script makes a separate copy of the code for this feature, with its own address and, where the project has one, its own database. So several features can run at once and not break each other. Then Claude reads the issue and says what it understood. You correct it, and only then it plans.

The plan ends with acceptance criteria: a numbered list of things a person can check on the running product without reading code. Every later step uses this list. The code is written to it, the review reads against it, and QA ticks it.

**What closes the step:** a plan you approved. During this step Claude cannot write code. A hook refuses it, however sure the model is.

## 2. Code: built, shown and accepted

![The code step on the map: the session shows its work to a person, a no goes back to the session, a yes goes on](https://sclaude.dev/media/process/step-code.png)

The person looks at the working feature here, before anything is spent on review.

**Why it is there.** "Done" from a model is a claim, not a result. So the step needs two proofs: the tests pass, and a person accepts what they see.

**What happens.** A fresh session builds the feature from the approved plan. It starts clean, so the discussion from planning does not cost tokens or confuse it. It checks its own work in a real browser. Then it records a demo: a short video for each scenario, with captions. You watch, and you accept or say what is wrong.

![A page of a recorded demo: the video of a scenario on a phone with its steps beside it, what to look at and why, and links to take over at any step](https://sclaude.dev/media/notes/demo-point.jpg)

The demo of the feature from the animation, one scenario on a phone. Each step has a link that opens the product at that moment, so you can go on by hand. The product's name is hidden.

**Why the acceptance comes before the review.** We had it the other way for large features. The person saw the result late, made one big remark, and a paid review of the old code went into the bin. Now the person looks first.

**What closes the step:** your yes and green tests. Both, not one of them.

## 3 and 4. Pull request and AI code review: until nothing is open

![The pull request and review steps: the review posts findings, the session pushes fixes, and the loop goes on until nothing is open and the tests are green](https://sclaude.dev/media/process/step-review.png)

The review and the fixing session are two different sessions. The session that wrote the code never reviews it.

**Why the pull request is a step.** This is the moment to update the manuals and hand the criteria to QA. When nobody owns that work, it is the first thing a team skips. It is simple, so a cheaper model does it: 34 cents here.

**Why the review is a step.** Code is now written faster than people can read it. A review by a separate session finds what the author missed, and it never gets tired.

**What happens.** The review reads the change and posts findings. A session fixes them or explains why not. The review reads the fixes. Round after round, until nothing is left open. The next animation shows the same feature on the full map, with 19 such rounds. You can leave the rounds to go on by themselves and step away.

The same feature on the whole map. The review rounds are played faster than the rest. Count the visits in the corner of each block: ×19.

**How it knows when to stop.** An AI review can always find one more thing. So each finding is marked: important, minor, or older than this change. In this feature 12 of the 46 were important and 30 were minor. You can end the search with one key, at the computer or on the phone. SClaude draws every review as a map, so you can see when the rounds stop paying. [AI review that knows when to stop](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html) shows how to read it.

**What closes the step:** no open finding, and the tests green again.

## 5. Sync: the branch keeps up with the team

![The sync map: main is checked before each step; a clean merge goes in without asking, a conflict goes to a session that resolves it](https://sclaude.dev/media/process/map-sync.png)

The map behind every letter S. Most of the time it takes the left way, and nobody notices it.

**Why it is there.** While your feature is being built, others merge theirs. If you find the conflict on the last day, everything you checked was checked on old code.

**What happens.** Before each step the script merges the latest main branch into the feature. It asks nobody and spends no tokens. Only a real conflict opens a session, on a cheaper model. If the resolved conflict changed the product, the preview, its tests and QA run again, because the code they passed is not the same code any more.

## Preview and QA: the step that paid for itself

![The preview and QA on the map: green tests lead to QA, red tests go back to the review step, QA can accept or send the feature back](https://sclaude.dev/media/process/step-qa.png)

Two checks, and each one can send the feature back.

**Why it is there.** A product that works on the developer's machine can still fail on a server. The feature in the animation is a good example. It had passed 19 rounds of review, and all its local tests were green. Then the script put it on a preview server and ran the tests there. They failed in under a minute.

The map behind the letter R, at that moment. The tests run twice, because a red test is often just an unstable one. Red again, so a session gets the failing log and fixes the cause.

The bug was real. On the server, every new version of the app had the same version label. A phone that had the app installed would have kept its old offline pages after every release. On the developer's machine the label was always right, so neither the review nor the local tests saw it. The fix took 10 minutes and $1.21. After a release, the same bug would have reached every user who had installed the app. (Two other red tests were false alarms about a toolbar the hosting adds to previews. The session taught the test to skip it.)

**Then a person checks.** QA opens the preview, goes through the criteria and ticks them in the issue. If something is wrong, they write it in their own words and move the issue back. Their words open the review step again. The product in the animation has no QA column, so its map has no QA block: each project's map shows only the steps that project runs.

**What closes the step:** green tests on the preview, and QA's word where there is a QA.

## Merge and release: human in the loop, a script acts

![The merge and production on the map: production is tested after the release, and red tests send the feature back with the release rolled back](https://sclaude.dev/media/process/step-ship.png)

No Claude session stands on this part of the map. That is on purpose.

**Why it is there.** These are the two actions that are hardest to undo. So a model does neither of them. A person says yes, and the script does the work the same way every time. A hook refuses a merge or a push to main from any Claude session.

**What happens.** You see the criteria, the tests and the findings in one place, and you merge. The question also reaches your phone. After the release the tests run once more, on production. If they fail, the script puts the previous release back first (on Vercel it does this by itself), and only then does anyone start fixing. If somebody else released in the meantime, it does not touch their release. It stops and asks you.

**What you can change.** A project can let the script merge and release without asking. In our example the release was set that way, and the merge waited for a person. The tests run in both cases.

## 6 and 7. Epilogue and retrospective: the process learns

![The end of the map: the epilogue writes the status into the issues, the retrospective may send a fix back to the pull request step, then the clean-up](https://sclaude.dev/media/process/step-learn.png)

If the retrospective finds missed work, it goes back to step 3 and through the same checks.

**Why the epilogue is there.** The owner asks "is it live?", and nobody should have to look for the answer. A short session writes the result into the issue and into every issue above it. An epic then shows where it stands.

**Why the retrospective is there.** Without it, the team pays for the same mistake in every feature. A session reads the record of the whole run and answers three questions. What was missed? What could you do better? What could the tool do better?

**The smaller loop, after each step.** Strict rules sometimes block honest work. When a hook refuses something, the refusal goes into a log. After the step a short review reads the log. It removes the rule that was in the way, keeps the one that was right, or puts the question off for a month to see if it comes back.

[![The friction review map: a refusal goes into a log, a review reads it, a person approves its plan, and each entry is lifted, kept, fixed or put off for a month](https://sclaude.dev/media/process/map-friction.png)](https://sclaude.dev/media/process/map-friction.png)

The map behind the letter F. Rules start strict and are loosened on evidence, with a person's yes. Click to enlarge.

## What else the process can do

### Build a big feature in parts

A feature of ten thousand lines does not fit into one session. SClaude builds it part by part and shows you each part as soon as it is ready. It is still one plan, one acceptance and one release. [Big features in parts](https://sclaude.dev/materials/big-features-in-parts.html) tells how we got there on the third try.

![The map of a feature built in parts: each part is coded and shown, then the whole is checked and accepted, and the parts become one branch](https://sclaude.dev/media/process/map-parts.png)

Parts are for building and showing. The feature goes to production whole.

### Work through the backlog without you

In auto mode SClaude takes the open issues one after another. It orders them by what depends on what, shows you the queue once, and takes each issue through the same cycle. The tests still decide. What it cannot settle waits for you.

### Continue from where it stopped

A closed laptop, a lost connection or a usage limit does not lose the work. The script keeps each feature's place outside the model's memory. The next command continues the same conversation.

### Tell you what you can do right now

Each feature has its own copy of the map. It shows where the feature stands, what each step cost, and which actions are open at this moment. Nobody has to remember the commands.

![A feature's own map: time and cost on each step, and a panel with where the feature stands and the actions open now, each with its command](https://sclaude.dev/media/process/live.png)

The same feature the next day: the time and the cost on each step, and what can be done now. The feature's name is replaced with <name>.

### Show the numbers

The record that plays the animations also feeds the metrics: lead time, failed releases, cost per feature, how often a person had to step in. Nobody fills in a form. [DORA metrics](https://sclaude.dev/materials/dora-metrics.html) explains which numbers to watch.

## What we changed on the way

We did not draw this map first and then build it. Most of the red lines are there because something went wrong once. A few examples:

| What went wrong | What is on the map now |
|---|---|
| A large remark from the person came after the review and made the review useless | The demo and the acceptance come before the review |
| Each part of a big feature had its own pull request, and fixing the first one made the next ones out of date | One pull request for the whole feature, read in blocks by behaviour |
| A manual step for after the release was written in a report and forgotten | The plan has a section for it, and the script reads it out when the release is live |
| A useful rule was lost because only one developer knew it | The friction review and the retrospective write it into the shared rules |

The map cannot fall behind the code. It is drawn from a model that our tests compare with the program: a new step or command that is not on the map fails the tests. That is why we can show it to you as it is.

## The full map: every lane and every command

[![The top of the full process map: columns for you, QA, the script, the Claude session and GitHub, with the steps as blocks and the ways back in red](https://sclaude.dev/media/process/full-map.png)](https://sclaude.dev/presentations/bpmn_diagrams.html)

The top of the full map. Click to open all of it: the live map explains each block and command when you point at it.

[Open the map full screen →](https://sclaude.dev/presentations/bpmn_diagrams.html)

What is on it:

- **The cycle at a glance**: plan, code, pull request, review, sync with main, QA, merge, production, epilogue and retrospective.
- **The whole process as BPMN**, with a lane for each participant and every way back: a remark at acceptance, a failed test run, a review that finds something.
- **How a session changes SClaude itself** (the blocks marked W), and the friction review after the sessions marked F.
- **Every command**, with the place it leads to.

The map prints on A4. Choose the paper and the scale on the page itself. The large map is cut between the lanes into sheets that you glue together.

This map shows the default setup. The map of your own project shows only the cycle your settings run: with a review or without one, with QA on a board or without QA, and who merges. Each feature also gets a map of its own, and you can play the feature back on it, step by step, as in the animations above.

## Take it for your team

You can start with the idea alone. Draw your own AI development process with the same three questions for each step. Why is it there? What proves it is done? Where does the work go if it fails? A step with no answer to the first question can go. A step with no answer to the third is where features get stuck.

Or take the process ready-made. SClaude is open source and runs on Claude Code. You choose where the review runs. You also choose who merges and which tests run where.

[Your roadmap](https://sclaude.dev/roadmap.html) shows how to bring such a process to a team in 13 weeks.

## Questions

**What does an AI software development process look like?**

A plan with acceptance criteria, code, a pull request, an AI code review, a preview with tests and QA, a merge, a release and a retrospective. AI agents do the work inside the steps. A person approves the plan, the finished work, the merge and the release. The process map on this page shows all of it, with every way back.

**Is this an AI SDLC, an ASDLC or an ADLC?**

The names mean almost the same thing: a development life cycle where AI agents take part in every step. [AI SDLC](https://sclaude.dev/materials/ai-sdlc.html) is the common one. ASDLC is short for agentic SDLC. ADLC usually means agentic development life cycle, and AWS calls its own method AI-DLC. Teams draw it in different ways. This page shows one working example as a BPMN process map.

**Is this process too heavy for a small change?**

It gets shorter by itself. A change that touches only documents or CI settings skips the local tests, the preview, QA and production. It goes through the pull request, the review and the merge. A small product change goes the whole way, but each step is short.

**How many times does a person have to step in?**

At four points by default, plus QA: you approve the plan, accept the work, and say yes to the merge and then to the release. A project can hand some of these to the script. Everything else runs by itself and calls you only when it cannot go on.

**Why is a script in charge and not an agent?**

The order of the steps and the checks between them follow fixed rules. A script follows fixed rules every time and costs no tokens. A model is better used where judgment is needed: the plan, the code and the review.

**Was 12 hours of review worth it?**

Most of that time is the night, when one session waited until morning. The review passes themselves took about 36 minutes in total. They led to 42 fixes, 11 of them for important findings. You can stop the rounds earlier with one key if the findings become minor.

**Can I use this map for my own project?**

Yes. SClaude is open source under the MIT licence. Once it runs in your repository, it draws the map for your settings, and each feature gets its own live copy.
