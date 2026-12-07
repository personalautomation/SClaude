# Big features, built in parts

https://sclaude.dev/materials/big-features-in-parts.html · updated 2026-12-07

Some features are simply big, and ten thousand lines of code is no longer a limit for what a team needs. That is where AI coding starts to hurt, and where SClaude v1.1 builds the feature in parts.

SClaude v1.1: a big feature, built in parts, in three minutes.

## Where it hurts

- The context fills up and gets compacted, and earlier decisions get lost.
- Every step re-reads the whole context, so each step costs more.
- Nobody really reviews a 10,000-line pull request.

The usual advice is to split the feature at the business level, and it is still right when it makes sense. But some features are one natural whole. Cut one only so that it fits into a session, and you have to keep that artificial boundary in your head in every review and every test. Today a person's time and focus matter most, and that is exactly where things get missed.

## One feature, several parts

SClaude keeps a big feature whole: one issue, one plan, one QA. It only builds it in parts.

- Each part gets a fresh session with a small context: lower cost, sharper code.
- You check the whole feature once: one demo, one acceptance.
- The review reads the change in blocks of its own, so every part gets a real review.
- Preview, QA and production run once, for the whole feature.

## What we tried first, and why we dropped it

The parts did not start this way. We got here in three tries, and the two that failed are worth telling.

1. **Later parts as issues of their own**The feature was cut, and each piece went through the whole cycle alone: its own preview, QA, demo and production. The person tested a half-feature several times over, and main took a whole that nobody had ever seen together.
2. **One feature, a pull request per part**One issue, one plan, one QA — but each part opened its own pull request into the feature's branch, reviewed alone, in order. The idea was a diff small enough for a person to read. At first each part was reviewed as soon as it was built, before the person had seen the feature; their first large remark at the demo threw that review away. So the reviews moved after the acceptance — and the real problem showed.
3. **One pull request, read in blocks**What runs now. The parts are only how the feature is built and shown; once it is accepted they become one branch and one pull request.

Why the pull request per part failed: with a model writing the code, the review of the first part changed it so much that the later parts, already built on top of it, were reviewed against code that was about to move. Every fix had to travel up the stack of branches, the later reviews were spent on code that no longer existed, and the review of a feature dragged on for days. And the reason for the scheme — a pull request small enough for a person to read — did not hold: nobody read them that way, the review was the model's anyway.

So the review stopped following the order the parts were built in. A large pull request is now cut into **review blocks by behaviour**: each block is a group of the plan's acceptance criteria with the files that carry them, so a rule is read end to end — from its criterion through the database and the server to the screen. Each block is read to a clean verdict before the next one opens, its fixes go on top of the whole branch, so nothing is reviewed against stale neighbours, and a last pass reads the seams between the blocks. How the review knows when to stop is a story of its own: [an AI review that knows when to stop](https://sclaude.dev/materials/ai-review-that-knows-when-to-stop.html).

> The lesson we took: a scheme built for a person's reading habits does not survive a model doing the reading. Cut the work for how it is built and shown; cut the review for how the code behaves.
