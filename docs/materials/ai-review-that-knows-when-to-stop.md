# AI code review that knows when to stop: what broke, and the recipes we kept

https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html · updated 2026-12-14

Writing code with AI is now cheap. Knowing when to stop the AI review is not, and today it is the hardest part of a developer's job. Over two months we rebuilt the review step of SClaude many times; this is what broke, what we do now, and what it gives.

## Two ways it goes wrong

In the teams we help, I see review fail in two ways: people stop it too early, or they accept every suggestion and the code fills up with fixes for cases the app will never meet. I saw the second most when two different models reviewed each other and competed. More code, more problems. I cannot say which is worse.

A recent [Anthropic study](https://www.anthropic.com/research/agents-judgment-calls) found the same: professional analysts working with an agent went with the side it leaned to in 86% of their decisions. When I asked people why, the honest answer was that the cases review finds are narrow and hard to think about, so you trust the model. But when the product handles real money, every detail matters.

So a developer's job now has three parts:

1. Guide the work and give context: what no model was trained on.
2. Give the model the tools it needs, and take away the ones it doesn't.
3. **Stop the review-and-fix loop when it is enough.**

The first is a natural human job. The second is what a good harness does more of with every feature. The third is the hard one, and this note is about it.

## Agents that reviewed each other

We met the second failure, accepting every suggestion, early. In a large company AI had made code cheap, and review became the bottleneck. People trusted AI output because there was so much of it and it came so fast, and it got harder and harder to read it with care. So we built what AI evangelists show on stage: a chat where agents talk to each other and one reviews another. One vendor's assistant reviewed the code that another vendor's model had written. People stepped in only when the agents disagreed.

What we learned:

1. It works best when the models are really different, so they bring different points of view.
2. Tokens drop when not every agent gets the full context.
3. The main drawback: the agents found corner cases that would never reach a user, and fixed them. The code kept growing, and past a certain complexity AI struggles. The token bill went up enormously. We did not roll it out across the company.

Later a startup asked for the same approach. A startup cannot pay for several models, and with one model behind every role, different instructions changed little. It felt like voices inside one head: interesting, and mostly noise.

One idea survived: manage the context and the tokens. So we built a script that runs separate sessions, each with its own context, tools and limits. It is less spectacular than a chat of agents, but controlled, cheaper and easier to reason about.

## The setup in one paragraph

Every feature goes through the same scripted steps: plan, code, pull request, review, deploy. The review step is a loop. A read-only reviewer reads the pull request and posts findings as threads on GitHub. A separate fix session reads the threads, fixes each one or proposes to leave it, runs the tests and pushes. Then the reviewer reads again. The reviewer runs in GitHub Actions or on the developer's machine, as the project chooses. The loop is driven by a script, not by an AI deciding what to do next, and that matters: every rule below lives in code, so it holds on the fourteenth round as well as on the first.

## Eleven problems, and what we do now

### 1. The review read a tree that was already old

We ran reviews in parallel with fixes to save time. The reviewer read code that was changing under it, missed the newest fixes and reported old problems again. **Now:** strictly in sequence — fix, full tests, fix what failed, commit, push, and only then the next review. Fixes made by other steps are pushed before the review starts too, because the review reads only what the pull request carries. Each round reads the code the next person will actually get.

### 2. Big pull requests were read in part, and called clean

Past a few thousand changed lines, a single pass quietly reads part of the diff and calls the rest fine. On one pull request of about 9,700 lines the pass covered about a third, and nothing in its answer said so. **Now:** above about 5,000 changed lines the pull request is cut into review blocks of at most about 3,000 lines, by behaviour, not by layer (a rule's bugs live where database, server and screen meet), tests with their code, manuals last, the foundation first. After each pass we check, from the reviewer's own transcript, which changed files it actually opened; the rest get a short extra pass. "No findings" now means "read and found nothing", not "did not look".

### 3. An unfinished answer counted as a clean review

The review starts helper agents of its own, and sometimes the session handed back an interim "0 findings" before they were done. **Now:** a review counts only when it ends with a fixed closing line, written after every helper finished, and the number of findings matches the findings listed. Anything else is refused and run again on the same code, and refusals are counted in the report. A green review is a real green.

### 4. The review raised the same thing again and again

We decide to leave a finding as it is; two rounds later it comes back in other words. **Now:** a finding we leave is closed with a fixed reply, "Left as it is, at the author's decision:" and the reason. The next review is told about these, and a repeat cites the earlier thread. A decision is made once, and the count of repeats shows whether the reviewer reads your context at all.

### 5. Ping-pong: round 5 undid round 3

Over a long review one filter moved from one place to a second, to a third and back to the second. Each round was right on its own; the fix session simply could not see what an earlier round had settled. **Now:** before editing a file, the fix session reads the threads already resolved on it. A change that would undo one is a reversal, not a fix: it puts both options to the person and writes the reversal down. Reversals are an early sign that a place needs a decision, not another round.

### 6. Every edge case got fixed, and the code kept growing

The expensive one. Reviewers find edge cases real users will never meet; accept them all and the code fills with guards for impossible cases, and the next round finds problems in the guards. **Now:** each finding is marked important, a nit, or a bug that was there before this change. Nits are fixed when cheap and are the first to leave, with a reason. An old bug whose fix is not small goes into its own issue. And some classes of findings never converge — for us, exotic spellings in the shell parser of our safety hooks, about ten new ones a round while real bugs went down — so we stopped that hunt by policy. When the review asks the person about a class of findings, the answer is kept and applied in later rounds and later features.

### 7. Stopping early threw paid work away

Our first "enough" button closed the review step, and the findings already posted, already paid for, were never looked at. **Now:** "enough" stops the search for new findings, never the triage of what was found. You pay for each finding once, and you use it.

### 8. Long fix sessions forgot what they had settled

One fix session for every round is cheaper, with a warm cache, but by round eight its context is full and it starts to contradict itself. **Now:** a round stays in the same session while its context is light; when it gets heavy, a fresh session starts with a short summary of what is open and what was settled.

### 9. The person was the bottleneck, or asleep

A round can take fifteen minutes; a question to the person can take eight hours. **Now:** a "go on by itself" switch lets the loop answer its own questions when the developer walks away — retry a failed pass, wait for the usage limit to reset, send open findings back to a fix session — up to a ceiling of thirty rounds. At night the fix session may close a minor finding that came from the review itself, with its reason, and logs it; in the morning the person gets the list and can reopen any of them. Every question and every round's status also reaches the developer's phone.

### 10. The review could not run, and nobody noticed for hours

The review in GitHub Actions failed because a quota or the Actions minutes ran out, or the runner had no network, and the pipeline waited for a review that would never come. **Now:** when the job fails we read why. A quota with a known reset is retried just after it; otherwise, if the project allows it, the review moves to the developer's machine, with the same threads, journal and report.

### 11. One polish round at the end

When nothing is open, one last session runs a simplify pass over the change, keeping only what changes no behaviour and undoes no resolved thread, and the review reads that too. The code that ships is the cleanest version, not the first one that passed.

## The hard part: when to stop

All of the above makes each round cheaper and more honest. It does not tell you when to stop. On the same pull request the review can fix comment wording for the tenth time in one file and still find real bugs in another. So we started like a good doctor: diagnosis first, then treatment. After every round the person sees a short report — how many of the last round's findings are fixed, how many are new, how many are worth fixing, what the round cost, and the trend — and there is a map of the whole review.

![The review map by file: columns are the changed files, rows are review rounds, and coloured icicles grow down where the review keeps finding things in one place](https://sclaude.dev/media/notes/review-map-by-file.jpg)

The map by file. Width is the code, file by file; each row down is a round, with its time, findings and cost. An icicle is one problem's lineage — a fix, then the fix of that fix — and a deep one means the place needs a decision, not another round. Colour is how each thread ended; ✋ marks where a person stepped in. File names are removed here.

This feature: about nine hours of development and 2,300 new lines, then fourteen review rounds for $23.55, 52 threads fixed, 3 declined, about +550 / −240 lines written by the review itself, and five times a person stepped in. Most of the depth is in the first three files — one setting, its watcher and their test — and most other files were settled in the first rounds. That is where a person should look, not at the round count.

**How to read the map by file, and what to watch for**

Read it from top to bottom, like time.

- **The beige block on top is the development**, before the review. Each file's column is as wide as the code written in it (on a square-root scale, so a big file does not hide the small ones). Pale, empty columns are files the review never touched.
- **Each row below is a round.** On the left: how long it took, where it ran, how many findings it posted and what it cost. An orange ✋ means the person stepped in during that round.
- **A shape that hangs down is an icicle**: the lines a round changed in one place. A shape hangs under the fix whose lines it rewrote. So an icicle that grows over several rows is a fix, then a fix of that fix, and so on. The dark dots on it are the review's threads, where a finding was posted.
- **Why icicles.** A review that works converges: each round finds less in the same place, so the shape narrows as it goes down. That narrowing is the main thing to look at.
- **Colour is how each finding ended**: fixed, declined (left as it is, with a reason), yours (handed to the person), undoes a fix (a reversal), still open, no thread (code the fix session changed when no finding asked for it), moved (code carried from one file to another). A paler shape with a dashed edge was matched to its finding only because the two sit close in the file.
- **Hatching is the kind of file**: / tests, \ database migrations, — docs and config, dots comments only. A solid fill is ordinary code.
- **Tone is depth**:  the darker the shape, the more earlier rounds had already rewritten the same lines (none, one, two, three or more). A dark shape is the review fixing its own fixes.
- **The shape's outline is how far it was checked.** A dashed outline, faintly filled: no round has opened that file since the fix. A thin stem: it was read and found clean, and the chain waits to close. ▼ A point at the bottom: done, the chain is closed. ✕: the file was removed. A purple mark: a round read this place, passed it, and a later round still found a problem there.
- **Short lines under a file are "nothing found"**: thick green, the round read the whole file; thin blue, it read only the last fixes; dashed yellow, it looked at a part.
- **The icicle behind the round names sums the whole pull request.** Left of its dotted axis is the development's code each round touched; right of it is code that earlier rounds had written. The dark zigzag line is each round's added minus deleted lines: to the right, the code grew; to the left, it shrank.

**What to watch for.**

- **An icicle that does not narrow**: one that keeps its width, or gets wider, as it goes down is a review going in circles in that spot. That place needs a decision from a person, not another round. A dark tone says the same: the review keeps rewriting its own fixes.
- **Red (undoes a fix)**: two rounds disagree. Choose one answer and write it down.
- **Purple marks**: a round said "fine" and was wrong. If you see many, do not trust a single clean round.
- **Dashed outlines in the last rounds**: a fix that nobody has read yet. The review is not done, even if it found nothing.
- **The right side of the summed icicle growing**: the review spends its rounds on its own code, not on yours.
- **Rounds that only touch manuals or comments** (shapes hatched with — or dots): there will always be a better sentence. This is a signal to stop.

![The review map by thread: each row a place in the code, each column a round, with lines showing which finding grew from which fix](https://sclaude.dev/media/notes/review-map-by-thread.png)

The same idea by thread, on another feature. A short line that ends is a problem solved; a long line through ten rounds is the review circling one place; dotted links show a decision citing an earlier one.

Here most code chains closed in a few rounds, and a couple ran long and are worth a person's look. The two manuals ran through almost every round, each finding a little less to say: documentation absorbs review rounds without end, because there is always a better sentence. Our takeaway: manuals go into the last review block, and a round that only rewords them is a signal to stop.

**How to read the map by thread, and what to watch for**

Read it from left to right.

- **Each column is a round**, with its time, the number of findings (🐛) and the cost at the top. The ✨ column with a yellow band is the polish round.
- **Each line is a finding**, coloured by how it ended: fixed, declined, yours, undoes a fix, open; a grey line is a change no finding asked for. It starts at the fix where it was found (or at the pull request on the far left) and ends at its own fix. Its thickness is everything that grew from it, like a branch with its twigs.
- **A circle is a fix**, as large as the lines it changed: green for added lines, red for removed ones. The number over a circle is how many findings and changes grew from it. The darker start of a line, just out of a circle, is the share of important findings in that branch.
- **The end of a line** says where it stands: ✓ after a dotted line, a later round read it and found nothing new; ┃ a bar, declined or left to the person, nothing changed; ⋯, no round has read it again yet. An orange ✋ is where the person stepped in.
- **Dotted arcs** connect a finding to an earlier one it repeats. A purple tick before a circle means a round passed a problem that a later round found.

**What to watch for.**

- **Long thick lines that run through many rounds**: the review circles one place. That place needs a decision from a person, not another round.
- **Red lines (undoes a fix)**: two rounds disagree. Choose one answer and write it down.
- **Many dotted arcs**: the review raises again what was already decided. It does not read your earlier answers.
- **Purple ticks**: a round said "fine" and was wrong. If you see many, do not trust a single clean round.
- **⋯ at the ends in the last rounds**: fixes nobody has read again yet. The review is not done, even if it found nothing.

**How I read both maps.** I do not count rounds. First I look at the shape of the whole map: do the icicles narrow as they go down, and is most of it short and closed early, with a few long tails? That is a normal, healthy review. Then I find the two or three deepest places and read what the findings there were about. If they are real bugs, I let the review go on. If they are wording, guards for cases no user will meet, or a back-and-forth between two options, I decide the question myself and stop the loop there. Last, I check the latest rounds: every chain closed, nothing left unread (no dashed outline, no ⋯), and the rounds getting cheaper. When all three hold, the review is done.

## The recipes, in one list

1. Run review and fixes strictly in sequence, and review only what is pushed.
2. Cut big pull requests into blocks by behaviour, and check what the reviewer actually opened.
3. Count a review only when it is complete; refuse and rerun interim answers.
4. Close a declined finding with a fixed phrase and its reason, and tell the next review.
5. Treat a fix that undoes an earlier fix as a reversal: ask, do not apply, and count them.
6. Mark findings by severity, move old bugs to their own issues, and stop classes that never converge, by policy.
7. "Enough" ends the search, not the triage.
8. Keep a fix session while its context is light; start a fresh one when it is not.
9. Let the loop go on without the person, with a round ceiling and a decision log for the morning.
10. When the review cannot run, find out why and move it, automatically.
11. Finish with one behaviour-preserving polish round.
12. Measure every round, and look at where the review works, not at how many rounds it took.

Most of these do not need SClaude. They need the review to be a scripted loop with its rules in code, not a chat where agents decide for themselves. Take whatever is useful from the open-source project, and only the parts you need.
