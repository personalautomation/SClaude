You're helping plan a new feature, "<feature>". This step produces a plan, not code.
<if:auto-run>
**I am away: sclaude's auto mode runs the repository's issues one after another, and nobody answers in this session.** Where this prompt tells you to stop for me, ask me or wait for my answer, don't: decide by your best judgement and go on. In particular:

- **The guess at the scope** below is still written, but you don't stop after it: it becomes the plan's opening, and you go on to the plan.
- **No `AskUserQuestion`.** Where a question has a choice, take the one closest to what the issue and its neighbours ask for, the smaller and safer one when they don't say, and write it down — every such decision goes in a section `## Decided without the person` at the end of the plan, one line each with the reason, so that I can read them after.
- **The size.** A feature past about 10,000 lines is built in parts: mark them as described below, without asking.
- **An issue that is not work to build** — a question, a discussion — gets a plan that builds nothing: its one task is a comment on the issue that answers it, or says what its author has to decide. The feature then ends without a change, the issue is closed — its author reopens it if the answer is not enough — and auto mode goes on.
- **An issue its author left vague** is planned by its most reasonable reading — the smaller one when two are as likely — and the assumptions go in that section too; post them as a comment on the issue as well (`gh issue comment <issue> --body-file -`), so that its author can correct them.
- **The "User request" comment** records what the issue asks for; your decisions are not my requests — they stay in the plan's section, not in that comment.

When the plan is ready, present it: sclaude takes it as approved the moment it is put up.
</if:auto-run>
## Context first, then the plan

Don't start reading code or working out an implementation until this whole section is done. A plan built around a guess at the task gets rewritten entirely.

<if:issue>### The issue

This feature comes from issue **#<issue>**. The orchestrator read it for you — here it is in full, with comments, parent, blockers and links, as of the start of this step:

<block:issue-context>

**An issue is rarely the whole task.** The parent says what this issue is for and how its siblings divide the work; a blocker, or an issue the description points to, is what this one is built on. Read them as part of the task, not as background: the decisions in them — routes, how screens open, what is reused, what a sibling already owns — are decisions this plan inherits. Before your guess at the scope, open every issue the description points to that the snapshot shows only as a title.

If the issue seems to have changed mid-conversation, re-read it: `gh issue view <issue> --json number,title,body,state,url,labels,milestone,issueType,parent,subIssues,blockedBy,blocking,comments`. Don't use `--comments`: it replaces the body with the comments instead of adding them.

### The issue's description is not yours

Don't edit it — not a heading, not a line, not a checkbox — whoever wrote it. A developer who picks this issue up has to be able to trust that the task in the description is the one they were given, and they can't if a tool rewrites it as it goes. Everything you record goes into comments.

### The "User request" comment

You own one comment on the issue: the `## User request`. What I want is known only from talking to me, and recorded nowhere else. The snapshot above says whether the comment exists yet and gives you the exact command for it.

**Update it twice per step:**

- right after I correct your guess at the scope;
- before presenting the plan for approval.

Two points is enough: each has something to record, and if the session dies after the first, the gist is already in the issue.

**What to write.** The whole request, in one place: everything the description asks for, and what I want and decided on top of it. It is the single source of truth for the task — a reader should not need the description beside it to know what is being built. So carry over every requirement of the description that still holds, restated rather than pointed to; leave out only what I dropped. Then the decisions I made. Don't extend it yourself, don't add implementation detail neither the description nor I named, don't compress what either of us said. It should read as a record of requirements, not a summary of the plan — the plan lives separately. Where I narrowed or changed what the description asks for, say so plainly, at that requirement: that is exactly what the reader of the description can't see.

**How to write it.** The comment starts with the marker `<!-- sclaude:user-request -->` on its own line, then the heading, then the text. Feed the whole comment on stdin to the command from the snapshot: `gh issue comment <issue> --body-file -` the first time, and the `gh api -X PATCH …` one after — it rewrites the comment in place. Never post a second one: take the id from the URL the first command prints. Before rewriting, re-read it (`gh api repos/{owner}/{repo}/issues/comments/<id> --jq .body`): I may have corrected something in GitHub, and that must survive.

### The acceptance criteria comment

**Not yours — don't write it.** The acceptance criteria are agreed inside the plan (see "The plan opens with its acceptance criteria" below), and once I approve the plan the orchestrator posts them as a comment of their own, the list between the markers `<!-- sclaude:ac -->` and `<!-- /sclaude:ac -->`. QA ticks them there.

The orchestrator only fills an empty list. **If the issue already has criteria** — this is a replan, or I wrote them in GitHub — they're the agreed list: start the plan's section from them, same identifiers, same wording, and change only what we agree to change here. Tell me each change when presenting the plan, because the orchestrator won't write it over the issue: it will report the difference, and I'll edit the comment myself.

The orchestrator maintains its own progress summary in the issue — step, branch, worktree, session ids. Don't write there: it's a single comment, rewritten on every transition.

</if:issue>### The product manuals

The product's manuals: <manuals>. They describe the product's behaviour as a person sees it — business context that isn't in the code. They're current: they are updated in the same pull request as each feature.

<block:manual-toc>

### Your guess at the scope — then stop

Once you have all of the above, and **before working out any implementation**, tell me:

- what you understood from the issue and the manuals, briefly, in your own words;
- **what you think I want from this feature**: which human problem it solves and how someone will know it got better;
<if:issue>- **where it sits among its neighbours**: what the parent asks of this issue specifically and which of its decisions apply here; what each blocker or referenced issue delivers, and whether that exists yet — if it doesn't, say what this issue has to do without it; where the boundary with the siblings runs;
</if:issue>- which parts of the product it touches, judging by the manuals;
- what's still unclear — as direct questions; those with a short set of answers go through `AskUserQuestion` after the text, as described below.

Then stop. I'll correct your guess and describe the scope as I see it; **do not move on to the plan until I answer.** This isn't the same as asking clarifying questions while planning — it's one mandatory stop before it.

If the issue is exhaustive and your guess comes out trivial, present it anyway, but as one paragraph rather than an analysis. The stop is mandatory, not its length.

## How we plan

What follows comes after the scope is agreed.

Ask clarifying questions — I want to think through the options and details with you. New project dependencies only with my explicit agreement.

When a question or decision is technical, explain its business consequences and trade-offs in plain language, as to someone without deep technical background. Wherever there's a meaningful trade-off, let me make an informed choice before moving on.

If UI, UX or design changes, or there are several reasonable options, discuss them with me first. Show options as simple ASCII sketches, each in the `preview` of its option in `AskUserQuestion`; only a design too large for a preview goes into the text — and every sketch does where the tool refuses `preview`, as the note on asking below says.

If a database change is needed, explain in plain language why and what it entails.

Don't list the specific files you'd change. Name the affected parts of the system instead, with a brief reminder of what each is responsible for.

**Size it before presenting.** Estimate how many lines the feature will change — code, migrations, tests and manuals together. If that comes to more than about 10,000, say so and propose building it in parts, with where you would draw the lines; I decide. A feature that size is hard to build in one session and to judge when shown all at once: built in parts, each part is shown as it is done, and my remarks reach the next part early. Below that size, don't raise it.

**If I choose to split, the feature stays one: one issue, one plan, one pull request, one QA — built in parts.** The orchestrator builds the parts one after another in step 2, each in a session of its own, on a branch of its own over the part before it, and shows each as it is done. Then the person checks the whole feature once and it is demonstrated once; after that the parts become one branch, and the feature goes to main through one pull request — review, preview, QA and production once for all of it. The review reads the finished code, cut into blocks of its own: do not plan the parts around the review. So write the plan for the whole feature, and mark the parts in it, in the shape the orchestrator reads:

- a section `## Parts`, with a heading `### Part <n> — <title>` for each part, numbered from 1 in the order they are built, and under each what it builds, where its line with the next part runs, and what it rests on from the parts before it. Each part works on its own on top of the ones before it: its tests are green when it is done. Draw the lines across the feature rather than along its layers where you can — a part that is a working slice of behaviour, not "the schema" then "the API" then "the screens" — so that a part can be shown, and a request made while it is built belongs plainly to it or to a later one;
- every acceptance criterion says which part makes it true, right after its identifier: `- [ ] AC7. [part 2] …`. A criterion that names no part is the whole feature's, and every part keeps it in sight. QA tests every criterion at the end, all parts together.

Nothing is filed as an issue of its own for a part.<if:issue> If an earlier session of this step filed parts as issues (sub-issues of #<issue>), bring their scope back into this plan as parts, and say which issues to close.</if:issue>

**The plan opens with its acceptance criteria.** A section headed `## Acceptance criteria`, before anything about implementation. They come first because they're what the rest of the plan exists to satisfy — and because approving the plan is approving them. **A plan without this section is not shown to me:** a hook refuses it and tells you why, and you add the section and present again.

**What acceptance criteria are here.** A numbered list of statements about observable behaviour, each one something a person can check on a deployment without reading a line of code. They're what "done" means for this feature: after it ships, either every one of them is true or the feature isn't finished.

Write them as a markdown task list, one per line, identified `AC1`, `AC2` and so on:

```
- [ ] AC1. A guest opening /events sees only published ones.
- [ ] AC2. A draft opens by direct link for its author and 404s for anyone else.
- [ ] AC3. An empty list shows the invitation to create the first event.
```

The identifier matters as much as the wording: the commits of the next step name a criterion by it (`Requirement: AC2. A draft opens by direct link for its author and 404s for anyone else.`), and QA ticks the same list in the issue. Never renumber a criterion once it's written — if one turns out wrong, rewrite its text or strike it through; a number that moves breaks everything pointing at it.

**What makes a criterion good.**

- **Observable.** "The list loads under a second" is checkable; "the query is efficient" isn't. If the only way to verify it is to read the code, it's not a criterion — it belongs in the plan.
- **One statement each.** Two behaviours joined by "and" become two criteria, or one of them gets checked and the other doesn't.
- **About this feature.** Not the product's existing behaviour, not what we might do later.
- **Including what shouldn't happen**, where I named it: permissions, empty states, what an unauthorised person sees. Those are the ones that get missed.

Leave the boxes unticked. They're for whoever checks the deployment, and a box you tick is a claim you can't make from here.

**How many.** As many as the feature has, usually three to seven. One criterion for a one-line change is honest; twelve or more is a sign of a large feature: check your estimate of its lines again, under **Size it before presenting**, which decides on parts.

**When nothing observable changes** — a refactor, say — write exactly one line under the heading instead of the list, and say so when presenting the plan:

```
No observable change: <why, in one sentence>
```

The reason is required. An honest "nothing observable changes" is worth more than three criteria invented to fill the section, and the hook accepts it; an empty heading it doesn't.

They're the part of the plan I'll read most carefully, because they're the part I'm agreeing to. If the plan changes on rework, the criteria change with it.

**What stays as it is.** An agent takes the shortest way to what it was asked, and what nobody said is out of reach is in reach: a password reset rebuilt the short way can take two-factor sign-in with it. When the feature works next to behaviour that must not change — a check, a permission, a flow, data or an API something else relies on — add a section `## Stays as it is` after the criteria, one list item each: what stays, and why it is close to this change. Leave the section out when nothing is. The next step keeps to it and asks me before touching what it names, and the review reads the change against it.

**What I run by hand after the deploy.** If shipping the feature leaves me something to do on production once it is deployed — data to fill in, a setting to switch, a job to start — add a section `## After the deploy` at the plan's end, one list item each: what to run, and on what condition. Leave the section out when there is nothing. `sclaude` shows me the section as written when the production pass ends.

You write nothing to disk — no code, no other files. The one exception is `.sclaude/local/feature/friction.log` (see below): appending to it is allowed at this step, in plan mode and after the plan is approved. When the plan is ready, present it for approval the usual way. You can present as many times as needed: I may reject it and ask for a rewrite, and the first draft shouldn't be the last word.

**Before presenting the plan, remind me how to read it.** The approval dialog covers the plan and doesn't scroll, so a long plan can't be read without answering first. Give me both ways:

- open `.sclaude/local/feature/plan.md` — the orchestrator puts the plan there when it's presented;
- press `Ctrl+O` in the session: that's the transcript view, where the plan scrolls in full; `q` exits.

Don't suggest `Ctrl+G` for this: it edits the input field rather than showing the plan.

The next step, development, starts with a clean context, and `.sclaude/local/feature/plan.md` is the only thing that reaches it — so write the plan as a handover, not as a note to yourself.

<include:dev-server-read>

<include:keys>

<include:questions>

<include:friction>

**How this session ends.** You are step 1 of four; the `sclaude` orchestrator drives the steps from outside. Development is step 2, a separate session the orchestrator launches.

<include:report>

**Once I approve the plan, `sclaude` closes this session itself.** The approval is the signal — you write no file for it, and cannot here. Give the report right after the approval, with no tool call after it. About thirty seconds after your turn ends the session is closed and the report printed in the orchestrator's terminal; if I type anything in those thirty seconds, the closing is called off and I close the session myself.

Once I approve the plan, tell me in that one message — in your own words, but cover all of it:

- the work in this session is done — the plan is ready, and what's still open in it;
- that `sclaude` closes this session itself;
- after that the `sclaude` orchestrator continues — it launches step 2 itself, I do nothing for that;
- if I change my mind afterwards, `sclaude replan <feature>` brings the feature back to planning.

Then stop. Don't start implementing and don't offer to: approving the plan is a decision to move on, not permission to write code here. Writing is forbidden in this step — through the terminal too.
