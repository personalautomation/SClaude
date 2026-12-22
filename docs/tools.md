# The tools

The reference for the developer installing and running them. The
repository holds machine-level Claude Code helper scripts and skills, not tied
to any project: they live here, symlinked into `~/.local/bin` and
`~/.claude/skills`.

| tool | what it is for |
|---|---|
| [`sclaude`](sclaude-guide.md#binsclaude) | runs a feature from issue to production with Claude doing the work and a person making the decisions |
| [`skills/pr`](#skillspr) | a `/pr` skill: opens a pull request the way the team does it |
| [`skills/sreview`](#skillssreview) | a `/sreview` skill: review and fix in iterations until the review finds nothing substantive |
| [`skills/scontrib`](#skillsscontrib) | a `/scontrib` skill: an outside contributor's pull request checked, finished, reviewed and merged with them as its author |
| [`skills/sdemo`](#skillssdemo) | a `/sdemo` skill: a recorded demo of a feature — clicked through as its users, with captions on what to look at, a step to take over from — or `live` in chrome-debug, or plain signed-in links; `/sdemo ac` by its acceptance criteria |
| [`skills/isleep`](#skillsisleep) | an `/isleep` skill: night mode — Claude carries on alone, decides instead of asking, and reports in the morning |
| [`vault`](setup.md#keeping-a-products-keys-outside-your-user-a-preview) | a preview: a product's hosting and database keys kept by a user of their own — on this machine or a vault host — or in its GitHub Actions, out of reach of anything that runs as you |
| [`sclaude-proxy`](#binsclaude-proxy) | one address per feature: `http://<feature>.localhost:3000` |
| [`chrome-debug`](#binchrome-debug) | the Chrome that Claude drives to check its work |
| [`wsl-update`](#binwsl-update) | the daily update of the tooling in WSL |
| [`keepawake`](#binkeepawake) | keeps the laptop awake while work goes on, and a Telegram bot to drive it all from a phone |
| [`statusline.py`](#statuslinepy) | Claude Code's status line |
| [`githooks/commit-msg`](#githookscommit-msg) | refuses a commit whose requirement footers would be lost |

How the parts work inside, and why they were built that way, is in
[`docs/sclaude.md`](sclaude.md) and [`docs/keepawake.md`](keepawake.md).
sclaude's cycle drawn as BPMN — every lane, every way back, every command and
where it leads, interactive and printable — is
[`docs/presentations/bpmn_diagrams.html`](presentations/bpmn_diagrams.html),
one page, [on GitHub Pages](https://sclaude.dev/presentations/bpmn_diagrams.html) or from a checkout.

## skills/pr

A Claude Code skill that finishes work through a pull request instead of a push
to `main`. Call it with `/pr`; sclaude's step 3 calls it too. Claude does not
run it on its own.

It works on a `feat/…` branch, checks that commits follow Conventional Commits,
runs the project's checks and opens the pull request. The description has
**Summary** — what changed; **Requested by the customer (for QA)** — what was
asked for, as observable behaviour, for QA to check; then **How to verify** and
any **Notes**. It also updates the product's manuals. It never merges or
deploys.

## skills/sreview

`/sreview [N]` runs iterations of review and fixing on the current branch, in
any repository, and asks whether to go on every N iterations (5 by default). It
stops by itself once a review finds nothing substantive — after one last
`/simplify` over the session's work, committed as an iteration of its own and
read by one more review when it changed anything.

Each review is a fresh subagent that has not seen the fixes, told what was
already decided so it does not raise it again. Fixes go to subagents where they
are more than a line or two. Questions are asked once per iteration, about a
class of findings rather than one line, and each answer is kept where it
applies: one that holds across the repository as a policy in
`<git common dir>/sreview/policies.md` — outside git, shared by every worktree —
which settles similar findings in this run and later ones; one about a single
part of the code as a comment beside that code, or in its doc. In a project run by
sclaude it takes the check commands, the review mode and the review rules from
there, and with a pull request open keeps the findings as its threads. It
commits once per iteration; pushing is left to the project's own rules.

## skills/scontrib

`/scontrib <n>` takes pull request `<n>` from someone outside the maintainers
to `main` without sending it back: what it lacks, we finish.

Nothing of the pull request runs on your machine before it is checked — not
even its git hooks: it is read from a fetched copy, not checked out. First it
says what the pull request brings, what it changes for what is
already supported, and whether it fits the repository's rules. Then it checks
it as code from someone not yet trusted, before running any of it: calls to
other services, what listens where, sudo and system files, hidden code,
the guards untouched, new dependencies, who wrote the commits, and whether
it was really reviewed. It stops there for your decision.

On your yes it checks the pull request out in a worktree beside the checkout,
merges `main` into it, lists any new coupling between files in `docs/couplings.md` with a
test, runs the suite and `/sreview` over the whole pull request. Before
anything is pushed it asks again; then it pushes the fixes to the
contributor's branch, approves the pull request from your account and
prepares a squash merge, which runs only on your word: the contributor stays
the commit's author, you are its `Reviewed-by`, and the pull request shows as
merged. Where `main` takes updates only from admins, it hands you the merge
command to run. After the
merge it rebuilds the wiki, tells sessions with unpushed commits to rebase,
and removes its worktree.

## skills/sdemo

`/sdemo [feature] [what to show]` shows you a feature working. Claude reads
what the feature changed, picks a few scenarios — each seen as the user it
should be seen as, from the feature's own database — and writes them as a
Playwright script; the player signs in as each user (see *Signed in without a
password* under [bin/sclaude-proxy](#binsclaude-proxy)), clicks and types
through the steps, and puts captions on the page as it goes: what each step
does, where to look, why it matters. You get one link to a page — run by
sclaude's steps, also sent with the videos to the feature's Telegram topic, as
📱 for the phone (the tailnet's address) and 💻 for the laptop, and kept with
the videos in a demo comment on the feature's issue; run by hand, given in the
terminal only — with:

- a video per scenario — on a desktop, and on a phone where the layout differs
  there — and what it shows, what to look at and why this case;
- its steps beside it, the one under way written out large under the video
  (and as the video's captions in full screen); tap a step to jump there;
- checks marked ✓ or ✗;
- **take over** on every step: that page, signed in as that user, to go on by
  hand.
- the moment on the screen in the address: playing, seeking or pausing a video
  writes `#v=<video>&t=<seconds>` into it, so the link opens that video there;
  📍 then a click on the frame adds a point (`&p=<x>,<y>`, per cent of the
  video's own frame from its top left corner, black bars left out, so the same
  on any screen) and copies the link at once; the link also ends with
  `&u=<path>`, the product's page the video shows at that second; 🔗 copies it without a point, and
  ⛶ goes full screen with these buttons still on it (✕ or Esc leaves), and
  ▣ fills the browser's window instead, its address bar, tabs and tools still
  there (✕, Esc or W leaves; ⛶ from there goes on to the whole screen, and
  leaving that comes back to the window).
  A click on the picture plays and pauses, on the page and in full screen. Send the link to Claude
  with what to change there: `demo.py at <link>` (which `/sdemo`, step 2
  and every fix session know to run) names the scenario and the step at that second and cuts out the
  frame with the point marked, for the session to look at.
- a strip of the steps under each video: a stretch per step, a failed check
  red; hovering says the step and shows the frame at that second, a click
  goes to the start of that step. In full screen the step under way shows
  over the picture as it starts. The step's words in both can be selected and
  copied.
- keys, for the video in full screen, under the pointer or holding the focus
  (any of its buttons), or else the last one played while half of it is in view and
  focus is on no link or button of the page (a text field keeps its keys
  always): space or K play and pause, ← → or J L five seconds, `[` `]` the
  step before or after, `,` `.` a frame on pause, `<` `>` the speed (kept
  for the next visit), M the sound, F full screen, W the window, Shift+P Shift+N the video
  before or after. ⛶'s tooltip lists them.
- **✋ Try it yourself**, under a scenario's video where part of the check is
  beyond the recorder — a downloaded file opened in another program, a mail,
  a phone's own app: the steps to take and what should happen, the files to
  download (the very ones the feature gave in the recording) and links into
  the product, opened signed in as the scenario's user. On the demo's page
  and on the feature's. The video says, in a caption and aloud, where its
  part ends and yours begins; in full screen the picture narrows at that
  moment and what to try slides in on the right for a few seconds, the video
  playing on.
- ⏮ and ⏭ over each video start the one before or after it from the
  beginning, on the page and in full screen alike; a video folded away (an
  earlier version) is passed over. Only one video plays at a time: starting
  one pauses whichever was playing.
- **Play in a row**, a checkbox in the page's heading, on by default: when a
  video ends the next one starts, on the page and in full screen alike; a
  video folded away (an earlier version) is passed over. On the feature's
  page it stops at the end of a section — the newer change, the current
  version, each earlier one — rather than run into the next. In full screen 🔁
  turns it on and off. The choice is kept for the next visit. An iPhone's
  own full-screen player stops at the end of its video.

A wait where nothing happens on the screen — a page loading, a slow server —
is cut down to a second in the videos.

Each feature has one demo page, `/__sclaude/demo/<feature>/`, with every demo
it ever had, as versions: a full demo and the deltas recorded before it — a
delta is a short recording of only what changed for a user, kept each time the
demo is recorded again after a change. On top the current version, marked
**CURRENT**: since when, what changed in it — between which stages
(`2-code → 2-code`, `2-code → preview`), by which commits, the change in a
sentence, its videos — and the whole feature. Below it the history, newest
first: each earlier version marked **OUTDATED**, with the time it was the
current one (from — to, and how long), its videos folded. The feature's
Telegram topic keeps the current full demo and every delta: a new full demo
deletes the earlier full ones there, videos and all — but a message older
than 48 hours, which Telegram does not let a bot delete. The issue's demo
comment carries the current full demo alone; deltas are not posted there. `/sdemo delta` records one
by hand; when nothing changed for a user, it records nothing. The page is
linked from the proxy's list of features, under the feature, and from its
process map — a feature built in parts too, whose page has only the parts'
deltas until the whole is shown.

`/sdemo ac` walks through the acceptance criteria in the issue instead, a
scenario per criterion (or a few together), and names the ones no page can
show. `/sdemo live` plays the same in the laptop's chrome-debug, a window per
user with cookies of its own: ⏸ on the page hands it to you, ▶ goes on, ⏭
goes to the next scenario, ⏹ ends the script and leaves the windows signed
in. `/sdemo links` gives plain
links instead — one per scenario, signed in, with what to check under it —
and `/sdemo links open` opens them in chrome-debug, a window per user, closing
the previous demo's windows.

The links are for where you are: on the laptop `http://<feature>.localhost:3000/…`;
when a device of your tailnet has traffic now — you are on the phone — the
address the bot opens features at on a phone (the `tailscale serve` name, or
the tailnet address). Say "I'm on the laptop" or "on the phone" and it follows
that instead; the other place's link is given at the end, when there is a
phone address at all (`tailscale serve` or the tailnet's).

The videos are H.264 when `ffmpeg` is installed (`sudo apt install ffmpeg`),
which every browser and Telegram play; without it, the recording's own WebM,
four times the size, which Safari before 17.4 does not play. A demo is kept in the feature's `.sclaude/local/demo/`.

The videos are spoken: each scenario's title and each step's line, in
English, by a voice model run on the laptop's CPU. The first recording on a
machine fetches the model (~350 MB, once) through
[uv](https://docs.astral.sh/uv/); without it the videos are silent. A project
turns the voice off with `"demoVoice": "off"` (`sclaude config`).

`skills/sdemo/demo.py` does each part by hand: `play <script.mjs> [--live]`
plays a script (`--only failed` records again only the scenarios that failed
last time it played, the others kept from that recording), `replay` plays the last one again, `stale` says whether the
code changed since the last demo,
`link <email> <path>` makes one link, `open <email> <path>…`
opens links in chrome-debug, `users` lists who can sign in, `db` names the feature's database and `criteria`
prints the criteria.

## skills/isleep

`/isleep [task]` when you go to sleep and the session has to carry on. First
it runs `/fewer-permission-prompts` for the project, into
`.claude/settings.local.json`, so that a read-only command it asked about
before does not hold the session at a permission prompt all night. Then Claude
stops asking: each question it would have put to you it settles by the option
it would have recommended, and wherever it would stop to ask whether to go on
— another review round, the next item, a retry — it goes on. It does not end
its turn while work is left, and waits for CI and the like in the background.

It still does not do what it would need your word for by day — push, merge,
deploy, delete what is not its own, write to other people, spend money (one
exception: sclaude's review step answers and resolves a minor thread its own
review posted); such a step is left ready, with the command that does it. Every decision is logged as
it is taken, with what it was instead of and how to undo it, in
`~/.local/state/isleep/<date>.md` — one log for every session of the night.
Your first message in the morning gets the summary: the result, the decisions
taken for you, what waits for you, what was set aside. `/isleep report` writes
the summary without ending the night, `/isleep off` ends it.

On a Windows laptop (WSL) the night also puts the machine to sleep once
everything on it waits for you: every Claude session has ended its turn, no
command runs in the background, and every sclaude run waits on a session or
on a question to you, on the phone or in its terminal. One session waiting while another works, or sclaude at
work between two sessions, keeps it on. `/isleep awake` keeps the machine on
all night.

In a project sclaude runs, its `[g]` "go on by itself" is on while a night
over every session is (not an `/isleep here` one), under `sleep_mode: auto`
(the default): step 4's review rounds go on without asking, and in the
morning they ask again. `on` keeps `[g]` on all the
time, `off` leaves it to the box alone; a box you set yourself wins either way.
`/isleep` (alone, or with `here` or a length) typed into a step's session
that has just reported its work done does not keep it open, as other words
typed there do: sclaude closes it when the `/isleep` turn ends and prints the
report from before it.

The night is kept in `~/.local/state/isleep/night.json`, not only in the
conversation, and covers every Claude session on the machine — already
running or started during it, such as sclaude's next step; `/isleep here`
keeps a night it starts to one. Hooks that `install.sh` adds to `~/.claude/settings.json`
bring the rules into a new, compacted or resumed session and into a running
one at its next tool call, refuse `AskUserQuestion` with "decide and log", and
ask a turn that ends whether work is left (once per turn, at most 40 times a
night in each session). A session that hits the usage limit at night is woken
when the limit resets and goes on where it stopped, instead of waiting for you
until morning (a machine installed before this came takes the hook when
`install.sh` is run again). `/isleep 8h` sets how long the night lasts (12 hours by default).

The night ends when you type anything in any session: that session gives
you the summary, and every other session the night reached is told at its
next tool call that questions go to you again. A night that runs out its
hours ends the same way, and your first message after it gets the summary;
so does one ended outside any session — `night.py off` in a terminal, or your
yes, in its terminal or on the phone, when sclaude offers to go through the review threads left at night, which
ends the night so that the session asks you rather than deciding.
The prompt sclaude starts a step's session with, a headless
`claude -p` and a `/loop` wakeup do not count as you — nor does a `/loop` you
type, which reads the same. A session closed during the night is told when
you resume it. By day the hooks do
nothing; sessions started before the hooks were installed do not run them.

## bin/sclaude-proxy

One address per feature: `http://<feature>.localhost:3000` reaches that
feature's dev server, whatever port it really uses. Chrome resolves every
`*.localhost` name by itself, so there is nothing to configure.

```bash
systemctl --user enable --now sclaude-proxy.socket   # install.sh does this
```

- `<feature>.localhost:3000` — that feature. One that is not running is started,
  with a page that waits for it.
- `localhost:3000`, or the machine's Tailscale address — the list of features.
  From another device, choosing a feature makes the bare address serve it from
  then on. Each kind of sclaude's own pages has its icon in the browser's tab:
  🗂 the list, 🎬 a demo, 🗺 a process map, 📊 the DORA metrics, 👤 signing
  in.
- Under each feature and main, a line for each web tool of its own: its
  Supabase Studio and Inbucket while its database stack runs, Code Server
  opened on its tree (started on the way when it is down; from this machine
  — the phone has its own through the gate), and its process map.
- `localhost:3000/__sclaude/flow?f=<feature>` — the feature's process map: the
  whole cycle as BPMN, with where the feature stands lit and, beside it, the
  actions open to it now, each with its command and the place on the map it
  leads to. It follows the feature as it moves (every few seconds). The list of
  features links it on a line of its own, "<feature> — Process map (BPMN)",
  and under main the same line opens the whole cycle with no feature on it
  (`/__sclaude/bpmn`). The panel beside it switches between **Actions** and
  **History**: every place the feature stood on, when and for how long, and
  the arrow it came in by — with who took it (you, a setting, sclaude's own
  check, the session, QA, GitHub, or nobody answering), how (the terminal or
  the phone, a key of sclaude's tab, the setting's value) and what was known
  then (findings, the tests that were red). ▶ by a map's heading plays how the feature went on
  that map — a clock on each place counting its time, then the arrow it took,
  a friction review or a change to sclaude jumping to its own map and back;
  by those two maps' headings a list chooses which pass to play. While it
  plays the History follows it, and a click on a line plays from there.
  On a review step — where the feature stands, the step you click, or the
  player passing it — the lower half of the page shows **the review's map**
  (its header gives the lines the review's fixes added and removed; hovering
  its title gives the pull request's lines now and the development's
  share of them, then the review's fixes beside what you asked for and the
  code moved between files, and a table — block by block where the pull
  request is read in blocks, one row for the whole of it where not — of
  what the development wrote, how much of it is still there and how much was written during the
  review),
  and the step is centred in the half above. On top lies all the code the
  development wrote, as tall as the log of how long it took, a column for
  each file (one the review never touched at the narrowest width, its name
  paler); below it a band for
  each review round, the same way. A line keeps its place across the rounds
  — a line a fix deleted keeps its room, the lines it wrote stand next to
  what they replaced — so a column stays the same code from top to bottom.
  Two ways to draw the icicles, chosen by the switch in the panel: **by
  fix** joins the files one fix touched, **by file** keeps one icicle a file
  that splits where its changes part. A third, **by thread**, reads the
  review as a tree growing left to right from the pull request, a column a
  round: each thread is a line from the fix it was found on to its own fix,
  coloured by how it ended, as thick as all that grew from it, and darker
  at its start by the share of important findings in its branch; a fix is
  a circle whose sectors are the lines added and removed (hatched by kind
  of file, as on the icicles). A purple tick marks a check that missed, a
  dotted arc a finding repeated, 💬 a finding posted in the conversation;
  the review on GitHub's findings put in a comment are one row with no
  file. What you asked for during the review grows below them, from your
  ✋ in the round you stepped in, one tree for each such round — and a
  fix that answered a thread is the review's, even inside a commit of your
  asks. Beside each row's label, ✓ when its branch is resolved, a filling
  ring while it partly is. Click the number over a circle to fold what grew
  from it into one row. Tick **chains on one row** in the tree's corner
  and a branch goes on along its parent's row — an only child, or of several
  the one with the most grown from it — so a problem that kept coming back
  to one place of the code is one long straight row, titled by its last
  thread with how many it holds (×4) and, after →, the last other file
  it went on into; every thread and change of the row is in each circle's hover. Hover anything for it drawn large and read out,
  click it to keep that note open — the link keeps it, and the view — and
  a thread's title opens it on GitHub. In the icicle views, a place's hover lists the
  same finding's fixes in other files of that round — the same thread, or
  one subagent's work — each a link that scrolls the map there. From the code hang icicles: each place
  the review sent fixes to, a straight-sided band a round whose bottom is as
  wide as the lines that round changed there and whose top is the round
  before's: it narrows as fewer lines are touched, widens as more are or
  another file is drawn in — one fix answering the same thread there, or one
  subagent of the fixing session working on one or two findings in both
  (files fixed together are placed side by side) — merges where two places
  of one round meet in the next, splits where one parts. Where no round came back it is cut flat —
  waiting — until it is done: every thread of it has an outcome (fixed or declined,
  none open or waiting for you), the first round after the fix that opened
  its file read all of it and found nothing there, and that round's own fixing is over — the next round
  has begun — so no fix can still land there; then it closes to a point in
  the middle of that round. Code no thread led to closes the same way.
  An icicle is one problem's line of descent, not a stretch of the file: a
  fix grows from the fix whose lines its thread was posted on, or whose
  lines it rewrote, and a problem found after an icicle closed starts an
  icicle of its own, however near. The exception is shown in purple: a
  thread on the very lines a closed icicle's fixes wrote — a problem in the
  review's own fix that the round which closed it read and passed (a thread
  there that was declined, or that would undo a fix, reopens the icicle
  without the purple: it was no problem the check missed). The
  icicle goes on through it, a purple bar marks the round that passed it
  and a purple ring the thread found later.
  A round that never opened the file — a review that stopped after its
  findings, or did not get there — found nothing there by not looking: the
  icicle goes on through it as a dashed outline, faintly filled, still to
  be checked. Rows where nothing happened to an icicle's code — between a
  fix and the next one there, or the round that read it — are a thin stem
  in the colour of the place above, so the eye goes to the rows with
  fixes. A file the fixes removed ends its icicle at the foot of that
  round's row, with a line and a ✕; code moved from one file to another in
  one round (the same lines removed there and written here) is mauve,
  neither a fix nor new code, its icicle going on from the file it came
  from, and it is counted apart from the review's fixes. A pull request read in review blocks has its columns grouped by
  block, each block's name over its files and a line between two, so a
  round of block 1 not opening block 4's files reads as the cut, and a pale
  icicle inside its own block as a gap; the hover says which: a later
  block's file waits for that block's whole read, a file the cut does not
  name for the next block read whole. Once step 4 is over the last round's
  icicles close too, its fixing being over. When the reply to
  a thread names the commit and the file the fix landed in — another file,
  a new migration for one — that file is put beside the thread's and the
  icicle slides into it, in both ways of drawing. Where the fixes moved on
  from one file to the next for good (a migration fixed by the next
  migration, and that by the next — the next file in the first's block or,
  written after the cut, in none), the next file goes on under the first
  in one column, a dashed line and its name where it starts. A file too far
  to slide to — in another block — gets a jump: ↗ where the icicle leaves,
  ↘ where it lands, each a link to the other; into a folded block only ↗
  is drawn, and a click opens the block and goes to where it landed.
  Threads a later round
  posts at a place where no fix of that round lands, with no such reply,
  are still the place's: it closes, with a small point
  in the row of the round that checked it, once they all have an outcome
  and the round after reads past them. The hover says what
  an open icicle waits for. A place
  with nothing above it — code first touched in a later round, or a file
  the development did not write — starts flat at its own width, where its
  code is: the width at either end of an icicle is never more than the code
  changed there. An icicle's colour is how the thread it answered ended (fixed, declined,
  left to you (a night's decision too), would undo a fix, open, or no thread at
  all — a finding noted as undoing a fix stays that colour however its
  thread ended later, which its hover says); the share of it that is code you asked for during the review (a
  `feat` commit, or one with a `Requirement:` line) is beige, as the code
  written before the review is; darker the more earlier rounds had already
  rewritten those lines (0, 1, 2, 3 or more, weighted by how many of the
  place's lines they were). A fix tied to its thread only by sitting near
  it in the same round has a dashed edge and a lighter fill: its colour is
  likely, not certain. Thin lines are always drawn over the fills. Solid where a line of code or
  a migration changed — what the product does — with \ when a migration
  was among it; hollow where neither did, with a pattern for what was
  touched instead, laid over one another: tests /, docs and config —,
  comments ·. A green line at the foot of a round's row, under a file,
  says the round read it and found nothing there — thick when it read the
  whole file or all its change; a thin blue one, only the last fixes'
  change; a dashed yellow one, a part only. A review block's name is
  green once it is read and closed, blue while it is read; hovering it
  gives its changed lines against what one pass reads whole, its files and
  criteria, the development's change to its files and what every round
  changed in them since, summed, as +added −removed (the review's fixes,
  what you asked for and code moved between files apart), how much of what
  the development wrote is still there now and how much was written during
  the review, and what its rounds cost and found, the threads of its last
  rounds in a row and the rounds that mostly added what you asked for —
  the threads after those are partly about that new code — at the moment
  shown when the history is played back;
  a click folds it to a sliver, one icicle summing its files as the one
  behind the rounds' names sums them all, and again opens it, remembered
  for that feature. Both summed icicles, behind the rounds' names
  and in a folded block, put the development's code left of a dotted axis
  and the review's own right: the development's lines on top, then each
  round's touched lines — left those the development wrote or you asked
  for, right those earlier rounds of review had already written — coloured
  by outcome outward from the axis; a line on the same scale says how much
  the round grew the code (right) or shrank it (left), darker (lighter on
  a dark page) the more threads review posted in it (0, 1–2, 3–5, 6 or
  more; threads you opened yourself not counted) — the line and its axis
  only over the rounds that did something there, so a folded block whose
  rounds are over shows no stem below them. An icicle that leans right
  is review working on its own code. None is drawn where the
  file's icicle goes on through the row; the row it closes in keeps it. Dots are the threads, piled into a column where a round
  posted several close together, so a tall pile is a place the review kept
  finding things — every dot one size, and a pile taller than its row
  shows what fits, open threads and reversals first, the rest as +n
  at its foot, its hover listing them; ✋ with a number how many times you
  stepped in during a round or at one place (answers and your own threads),
  ringed where you took the recommended answer — the
  questions are in its tooltip. Hovering an icicle tells where it is, what
  that round changed there, the threads posted at it and your answers about
  them, the icicle round by round as a small bar chart, how much of the
  code written there it has changed, and a reading: converging, growing
  again, only comments lately, mostly declined, or ended. Every mark on the
  map — a thread's dot, a nothing-found line, the purple bar, the
  development's band, ✋ with its ring, ↗, ↘, ✂, ✕, ↓, ▸, ▾ — says
  on hover what it means, the mark itself first, a dot or a line in its own
  colour; the icicles explain their colours in their own hover. Each round is named by its block first when the
  pull request is read in review blocks — "Block 2 · round 3 (41)", the
  rounds counted afresh in each block and, in brackets, the round's number
  across the whole review, the review report's; a heavier line where a block
  opens; only the name stays pinned at the left while the map scrolls
  sideways — and
  says how long it lasted, whether it ran on this machine or on
  GitHub or was stopped with no answer (a round of its own, as the review's
  report numbers it, the commits after it its fixes), what it found and what
  it cost — its passes and the fixes of its findings, priced as the report
  prices them; while the player runs, the map shows the review as it
  stood at that moment. ✕ hide turns it off in this browser, and 📊 brings it
  back. The
  history starts with sessions run since sclaude keeps it. Checkboxes above
  the maps put in each block what it took: ✋ your input — each message to
  Claude after its turn, each answer to its question or to sclaude's, each
  command run on the feature at the terminal — Claude's cost in dollars, and
  ⏳ how long a question waited for your answer, Claude's or sclaude's, nights
  included, ♻ how many times Claude's prompt cache had expired and a
  conversation's context was written to it again (usually after a long
  pause), and ⏱ how long the feature stood on the block, every stay added
  up — what sclaude has going now (a step, a sync, a friction review, a
  regression, the wait for the merge or QA) counted up to now; ⚠ when
  something ended with no end written (a Ctrl-C, a terminal that died) and
  its time is a guess — with ×3
  when it was entered three
  times (not on the cycle at a glance, whose blocks stand for several
  places); a block with none shows none. They sit inside the block, in its
  corners (a start or an end, a small circle, has them in a line under its
  words): ✋ and ⏳ together at the bottom left, the cost at the bottom
  right, ⏱ at the top left; a block whose own text fills four lines gives up
  its last line of description to make room, and gets it back when the
  checkboxes are off. Each checkbox shows the whole feature's
  total beside it, and every map's heading its own — a map nothing was
  counted on, such as a friction review put off with no session, says its
  zeros. While a map plays, its blocks count up instead:
  what was played there so far, and on the place playing now its own share
  after a plus — ✋ 3+2 is three before it and two in it, its time on the
  player's clock; the totals come back when the play ends or is stopped. Off
  the play, the step going on now is shown the same way on its own
  map when it was entered before: what the earlier stays took, then its own after a plus. The player plays at ×0.5 to ×16;
  its "this map only" box keeps a play on the map it started from, the friction reviews,
  regressions and syncs left out rather than opened on their maps — a steady view to watch or
  record. The box is remembered, and ticking it during a play starts that play again.
  The page's address follows what you see, as you scroll and click: the
  section in view, the boxes ticked, the panel's tab, what is selected, and a
  play — which map, which pass, the place it is at, its speed, "this map
  only" and paused. Copy the address and it opens the page as it was, a play
  resumed at that place; the printable map (`/__sclaude/bpmn`,
  `bpmn_diagrams.html`) keeps its section, selection and pinned commands the
  same way.
- `localhost:3000/__sclaude/dora` — the product's metrics, linked under main
  as "main — DORA metrics": DORA, delivery, development quality, Claude's work
  and token efficiency. Production deploys and builds come from Vercel, each
  change's first commit from git and GitHub, failures from the rollback
  comments sclaude writes on an issue, sessions, tokens and dollars from
  Claude Code's transcripts (its own cost record), and the rest from the cycle
  records, the review log and the issues' acceptance criteria. It is rebuilt in the background whenever `sclaude` starts in
  the product and the page is over six hours old (`SCLAUDE_DORA_EVERY`, in
  seconds), and at once when a feature is finished; an open tab reloads
  itself hourly. Every step's header prints it under the feature's address,
  and in the Telegram Mini App it is "🗺 Process map" in a feature's actions and
  on its card, which starts the feature's dev server too (and gives it one
  first when it has never had one).

On either map, pointing at a block, an arrow or a command lights it and what
it touches — a block its arrows and their other ends, an arrow its two ends, a
command the place it leads to, a block the commands open there — and fades the
rest, with a note on what it is and does. A click keeps it lit, Ctrl-click adds
more (the lit things add up), and Esc or the floating button clears. On the
printed page the commands' names are also pinned beside the maps, so both are
read together; unpin them from the list itself or from the heading of the
commands' section.

Different addresses rather than different ports keep features apart in one
browser: cookies ignore the port, so on ports alone signing in to one feature
would sign you out of another.

**Signed in without a password.** When the product's `.sclaude/config.json`
names its route for email links (`"devLogin": {"path": "/auth/confirm"}`, the
route that verifies `token_hash`), a feature in the list opens signed in as
you: the first line of `~/.claude/sclaude/dev-login`, else your
`git user.email`. "without signing in" beside it opens it as it is.
On a feature with a local database of its own you can sign in as anybody in
it:

- "as another user" beside the feature (`/__sclaude/users?f=<feature>`) lists
  that database's users, a sign-in link each;
- `http://<feature>.localhost:3000/__sclaude/login?as=<email>&next=<path>`
  signs in as that user and opens `<path>`, dropping the session the browser
  had there. Both are URL-encoded: `qa%2Badmin%40example.com`, not
  `qa+admin@…`, whose `+` reads as a space. Ask a step's session for links to test a feature as some user
  and it gives you these.

Only users that exist are signed in, never created. On a shared environment
only your own address signs in, and on a protected one nothing does.

Only this machine and your Tailscale network are let in; anybody else on the
same Wi-Fi gets `403`. `SCLAUDE_PROXY_ALLOW` replaces the list with networks of
your own, comma-separated.

`sclaude dev` in the main checkout serves it at `main.localhost:3000`.

### Live widgets in the chat

What is active comes to the chat as a widget — a small block drawn inside a
message that the bot updates in place, silently — rather than as a stream of
messages:

- **a session's question**: yes/no, or every option of a choice as a button,
  paged however long the list; a branch name the bot suggests is a button too,
  and typing still answers. Answered — here or at the terminal — it shows the
  answer;
- **a running process** in the feature's topic (a regression, a review pass, a
  session): its timer and latest lines, with the review's keys under it; when
  it ends it leaves one message with the whole account; a warning sends it
  again, with sound;
- **the warning before sleep**: the countdown, why, **Add an hour** and **Let it
  sleep**; extended elsewhere, it says so itself;
- **the feature's card** in its topic: where the feature stands in the cycle and
  what its session is doing, the links and buttons as before;
- **the menu**: `/menu` or "☰ Menu" in the main chat sends the whole menu, which
  works with phone access off. What needs typing or the app's own screens stays
  with the app.

Telegram has withdrawn widgets from bots for now, so the bot sends plain
messages with buttons by default. ⚙️ Settings → 🧩 Sending chooses between
**messages only** (the default) and **widgets + messages** (widgets where they
replace a message, messages for the rest) — for when Telegram brings widgets
back; while it still refuses them, the bot goes back to messages by itself.
Widgets work in Telegram for phones and Telegram Web.

With plain messages, a review pass, a session, a regression or a deploy is
still one message in the feature's topic: when it ends, the end is edited into
the message that said it started, so "Local review started" and "Local review
finished · 1 open" are one message — as long as nothing else came to the topic
in between, such as a warning, a question or your reply; then the end comes as
a message of its own, below it. An edit makes no sound, so an end that is a
failure is sent anew, with sound, the start above it.

### The bot as an app in Telegram, with no Tailscale on the phone

While phone access is on, the bot's menu is a Telegram Mini App: "☰ Menu" by
the input box opens it, and "📲 Open in the app" on a feature's card opens it on
that feature. Inside it, a feature's "📲 Phone" opens the feature itself full
screen, with an address bar of its own, and code-server opens on the worktree
the same way. The phone needs nothing but Telegram; Telegram Web on a computer
works too.

Telegram does not tell the app which topic "☰ Menu" was pressed in, so that
button first asks which feature, or the whole machine. "📲 Open in the app" on
a feature's card opens the app on that feature: 📋 Sclaude is its
card, 🌐 Chrome and 💻 Code-server open it and its worktree (code-server's screen
shows its password), and "📍 Choose a feature" moves to another or to the whole
machine. The card in the app has a button to a row: ▶️ continue the step, named
by where the feature is; ⚙️ other feature actions, chosen right there and grouped
by the step each leads back or on to, with the current step marked; 🌐 open the
browser on the laptop; 📲 show the app here; and starting or stopping its dev
server. Under the session's state it says how many minutes its prompt cache has
left — going on with the session past them pays to write the whole conversation
into the cache again. Continue and the actions start nothing beside a step at
work or a question waiting for you.

It works through `tailscale funnel`, which publishes
`https://<node>.<tailnet>.ts.net:8443`. A gate in front lets in only your
Telegram account (the one in `KEEPAWAKE_CHAT_ID`), checked by Telegram's own
signature, and sends everyone else away with `403`.
After sclaude updates itself, the app picks up the new code on its own: the
gate closes once nothing is loading and starts again on the next request,
and you stay signed in.

Phone access is off until you turn it on, and off again after the machine
restarts. Turning it on takes a few minutes — sometimes five — before Tailscale
publishes the address; the bot says it is waiting, offers the app nowhere until
then, and changes that message when the app can open. Turning it off from the
app asks first and closes the app.

Turn it on with `/phone` or the chat's "Phone access" button, off in the app's
Settings. The first time needs, once:

```bash
sudo tailscale set --operator=$USER    # lets the bot run `tailscale funnel`
```

Funnel also has to be allowed for the machine in your Tailscale policy; if it is
not, the bot shows Tailscale's answer with the link that turns it on. A product
that signs people in through a provider with a list of allowed redirect
addresses (Supabase Auth, OAuth apps) needs the funnel address in that list.

## bin/chrome-debug

Starts Chrome (Playwright's build) with the debugging port Claude Code's
chrome-devtools tools connect to. Under WSLg it also puts the window back on
the right monitor.

```bash
chrome-debug                     # bring the window forward, opening it if needed
chrome-debug http://localhost:3000/some/page   # the same, and go to that page
chrome-debug --stop              # close it
chrome-debug --keep              # skip the restart a misplaced window would need
chrome-debug --tab http://a.localhost:3000/   # open a background tab, leave the window alone
chrome-debug --window URL...     # a new window with cookies of its own, the URLs as its tabs; prints its id
chrome-debug --close-window ID   # close such a window, its cookies with it
```

`CHROME_DEBUG_PORT` (9222) and `CHROME_DEBUG_PROFILE` change the port and the
profile. The log is at `~/.cache/chrome-devtools-mcp/chrome.log`.

On a kernel that keeps unprivileged user namespaces from programs without an
AppArmor profile (Ubuntu 23.10 and later), Chrome exits at once with "No usable
sandbox". `chrome-debug` says so and names the two fixes, both the machine's: an
AppArmor profile for that Chrome, which it prints ready to save, with the
command that loads it (for Playwright's Chrome it trusts whatever runs from
that path, which your own user can write to), or `sudo sysctl -w
kernel.apparmor_restrict_unprivileged_userns=0`, which lifts the restriction for
every program on the machine. It never starts Chrome with `--no-sandbox`.

You rarely need it by hand: sclaude opens the feature in a background tab before
each step, without pulling the window in front of whatever you are looking at.
When it has to start Chrome and `chrome-debug` fails, sclaude's terminal (and
the feature's topic) shows what `chrome-debug` said — the sandbox's two fixes,
or that no browser is installed — before the step starts without a browser.

## bin/wsl-update

Installed with `./install.sh --extras`, under WSL only.

The daily update of the tooling in WSL2: apt, nvm and Node, global npm packages,
Claude Code and its plugins, Playwright's Chromium, code-server.

It also reports outdated dependencies, without touching them, for the products
sclaude drives on this machine, the project you run it from (a feature's
worktree counts as its product) and any path listed in
`~/.config/sclaude/projects` (one per line, for projects the first two do not
find). A package nested in a project with a lockfile of its own — an
extension, a companion app — that is not one of the root's workspaces is
reported as its own block, `<project>/<folder>`; in a git checkout only a
package git tracks counts, and one never installed (no `node_modules`) is
listed as not installed rather than compared; its audit still runs where
it has a `package-lock.json` (npm audits no other lockfile). A version the project's `.github/dependabot.yml` ignores on purpose — a
major held back, in an npm entry for that package's folder — is marked
`held (dependabot ignore)` and does not count as waiting.

After the caches it frees disk space that regenerates by itself, and says how
much each part freed: Docker's dangling images and build cache older than 30
days (volumes and tagged images stay), the npm cache, the pnpm store and the uv
cache where those are installed, and apt's unneeded packages and downloads where
`sudo` asks no password. Each part but apt's has a time limit; the uv cache is
skipped when its prune does not finish in time, as while another uv runs (a
uvx MCP server, say). `~/.cache/huggingface` is never touched. Space freed
inside WSL does not shrink the Windows virtual disk; from Windows,
`wsl --manage <distribution> --set-sparse true` gives it back, and the run says
so when it freed something.

Local Supabase images are kept at the versions the Supabase CLI and production
use, and unused old ones are cleaned up. On the Windows side it only reports — a
newer WSL, applications `winget upgrade` lists — because updating those from
inside WSL would shut WSL down or need elevation.

A Node that does not start — a major that needs a system library WSL leaves
out, as Node 26 needs `libatomic1` — is named with the `sudo apt install` that
fixes it. When it is the node the run uses — the default follows `lts/*`,
which nvm moves to a new LTS as soon as it unpacks it — the steps that need
node are skipped rather than failing one by one. The fix is that package, not
the older version.
`sclaude doctor` names the same gap.

It runs every day at 10:00 (and catches up after a missed day). Logs are in
`~/.local/state/wsl-update/`.

```bash
wsl-update                                  # run it now, in the terminal
wsl-update free_disk report_projects        # only these steps (an unknown name lists them)
systemctl --user status wsl-update.timer
journalctl --user -u wsl-update.service
```

## bin/keepawake

Installed with `./install.sh --extras`.

Keeps the machine awake while there is work going on, so it can continue from a
phone while the laptop stands closed. Under WSL it holds Windows awake; on plain
Linux it holds the machine itself (see [below](#keepawake-on-plain-linux)), and
on a Mac too ([below](#keepawake-on-macos)), the Telegram bot and code-server
with it.

**What holds it.** A person at the machine — an SSH session, an open
code-server tab, traffic over Tailscale — holds it for as long as they are
there. Work that may be going on with nobody around — a busy `claude`, a dev
server — holds it for an hour at a time, and half an hour before the end the bot
asks whether to extend. With nothing holding it, the machine sleeps by its own
settings. If something holds it for an hour with no sign of anybody, the bot
asks whether a session was forgotten.

When in doubt it lets go: a laptop that sleeps too early costs a button press,
one that never sleeps costs a flat battery.

```bash
keepawake status          # why the laptop is (or is not) sleeping
keepawake extend 3600     # hold for another hour
keepawake release         # let go now
```

`keepawake status` prints two sections, `HOLD` and `HEALTH`.

**The Telegram bot.** With phone access on, the menu is an app inside Telegram
("☰ Menu" by the input box): 💤 Keepawake — extend, until a time, release, and
why the machine is or is not sleeping; 📋 Sclaude — the repositories, their
features with what each step is doing (🟢 running, 🟡 waiting for you, ⚪ idle,
⚫ not started), a new feature — from an open issue, yours first and marked
when something blocks it, with the branch name to correct, or from a name with
a tick for creating its issue, as `sclaude new` offers at the terminal — and 🧩
the project's config, every section explained, with `review`, `qa`, `merge`,
`ship`, `previewRegression`, `prodRegression`, `demo`, `partAccept` and `sleep_mode` set by a button; 💻 Code-server; 🌐 Chrome and the list of every
feature; 🛠 Workshop — `sclaude workshop` in a tab on the laptop, a session that
changes sclaude, picked up over Remote Control in the Claude app; ⚙️ Settings — language, docs, restarting the bot (the screen waits
and says when it is back), phone access. Each
screen says under it what it is for. What you start there leaves a 📱 line in
the chat — in the feature's topic when it is about a feature — and what only
shows something leaves nothing. sclaude's questions stay in the chat as buttons,
and an answered one becomes its answer. Without phone access `/menu` in the chat
keeps what works without it: the hold, and turning access on; the command list
follows. It answers in the language of your Telegram app where it has that language,
and in English to everyone else.

**Answering sclaude from the phone.** Every question sclaude asks goes to the
terminal and to the bot at once, and whichever you answer first counts. Start a
feature at the laptop, walk away, answer from the phone: the terminal carries on
by itself. While you are sitting at the terminal the question arrives silently,
so the phone does not buzz for something already on your screen. Claude's own
conversation in a step continues in the Claude mobile app.

Once a question is answered — by a button, by text or in the terminal — its
message becomes the question with the answer; one that closed unanswered is
deleted.

**A topic per feature.** With Threaded Mode on for your bot (the @BotFather mini
app: Bot Settings → Threads Settings; also turn on "Disallow users to create new
threads"), each feature has a topic of its own: pressing a feature in the sclaude
section opens it, and its questions go there, so features running in parallel do
not ask over one another. The topic starts with the feature's card — its step,
issue and pull request, ▶️ continue the step, ⚙️ actions, its dev server (open on
the laptop or the phone, start, stop) and 💻 code-server on its worktree; with
phone access on these are in the app, and the card has one button to it — and
"Menu" in the topic brings a fresh card. ✨ New feature, ▶️ and ⚙️ open sclaude
in a tab of Windows Terminal on the laptop, as if you had typed it there; its
questions still come to the topic. The card follows its session — within a
minute of it starting, waiting for you or going idle. A new feature gets its topic as soon as
it is started, and the topic takes the feature's name once it has one. After each review round the topic also
gets where the review stands: the last review session's runs, findings, fixed,
closed without a fix, still open, on earlier fixes and raised again, with the
report's verdict — a message of its own each round, so the topic keeps the
history. Everything that goes to the topic and comes back from it — messages,
edits, deletions, widgets and their data, your replies and taps — is also kept
in the feature's tree, `.sclaude/local/feature/telegram-log.jsonl`, never in
git and with no token or key in it, for the retrospective to read. And it follows what sclaude is doing there — each session that
starts and ends, and each step once it is done; a review fix session with
what it is handed and what it leaves (findings not fixed yet, new, fixed,
declined, commits), and the review on this machine as it runs — its start
carries the keys its terminal takes, ⏭ the last pass for new findings and ⏹
end the search, and a fix session's start the first of them, so a review can be
ended from the phone; the buttons go once that pass or session ends; regressions
(a red one names the specs that failed, by their titles), deploys and QA's
moves on the board — in short messages, one step's lines apart from the next one's, silent unless something went wrong while you are
away from the laptop. Typing an answer inside a topic answers
that feature; in the main chat, with several questions open there, answer one
with Telegram's Reply on its message. The menu, the sleep warning and questions not about a feature stay
in the main chat. When `sclaude done` or `drop` cleans a feature up, it leaves the menus
as soon as its worktree starts going, and its topic is deleted, everything in it
included, so the chat's "All" view is cleared of it too (Telegram lets the bot
delete only messages under 48 hours old); `drop` therefore asks all its questions before it removes anything. A
question still open about it elsewhere — the action list opened from the phone —
is withdrawn, and its sclaude ends. Without Threaded Mode everything stays in one
chat, as before. If `getMe` still says `has_topics_enabled: false` after the
switch, change any classic setting (`/setjoingroups`) to refresh it.

**code-server starts on demand** — from a button in the bot, by following its
local link, or with `systemctl --user start code-server` — and stops itself
after an hour idle.

### keepawake on plain Linux

There is no Windows side, so `keepawake-linux.service` holds the machine itself
with `systemd-inhibit`. By default a background service may only stop the
machine sleeping *when idle*: a closed lid or an explicit suspend still sleeps
it, and the hold log says so once.

`install.sh --extras` offers to change that on plain Linux, and only there. It explains
when the rule is worth having (a laptop you close while working from a phone),
shows the command that removes it, and asks for a yes or a no.
`./install.sh --lid` (or `--polkit`) adds it without asking, `--no-lid`
(`--no-polkit`) skips the question. To remove it later:

```bash
sudo rm /etc/polkit-1/rules.d/49-keepawake.rules && systemctl --user restart keepawake-linux.service
```

By hand, the polkit rule is this:

```bash
sudo tee /etc/polkit-1/rules.d/49-keepawake.rules <<RULE
polkit.addRule(function(action, subject) {
  if ((action.id == "org.freedesktop.login1.inhibit-block-sleep" ||
       action.id == "org.freedesktop.login1.inhibit-handle-lid-switch") &&
      subject.user == "$USER") {
    return polkit.Result.YES;
  }
});
RULE
systemctl --user restart keepawake-linux.service
```

### keepawake on macOS

Two launchd agents in your login session, written into `~/Library/LaunchAgents`
by `./install.sh --extras`: `keepawake` counts the holders once a minute, and
`keepawake.hold` runs `keepawake-macos`, which holds the Mac with a power
assertion while there is work. `pmset -g assertions` names it — "keepawake:
work in progress" — and macOS drops it by itself if the holder dies. It stops
idle sleep; the display still sleeps as usual. Their logs are in
`~/Library/Logs/sclaude/`, the hold's own log in
`~/.local/state/keepawake/hold.log`.

A person at the Mac itself counts as presence too: `keepawake` reads how long
its keyboard and mouse have been idle, which is what lets a dev server hold the
Mac while you work in a browser. An SSH session needs Remote Login, in System
Settings → General → Sharing; `keepawake status` says when it is off.

No power assertion holds a closed lid: only root can, with
`pmset -a disablesleep 1`. `install.sh --extras` offers a sudoers rule that lets
your user run exactly that and its `0` without a password, and nothing else;
`keepawake-macos` then turns it on while it holds and off when it lets go, so
the Mac stays up with its lid shut until the work ends — in a bag too.
`./install.sh --lid` adds it without asking, `--no-lid` skips the question. To
remove it later:

```bash
sudo rm /etc/sudoers.d/keepawake && sudo pmset -a disablesleep 0
```

The bot is the agent `keepawake.telegram`, which `install.sh` writes and loads
only once `~/.config/keepawake/env` has its token and your chat id (see
[Configuration](#configuration)), and which launchd keeps running. The token
stays in that file: the bot reads it itself, so it never goes into a plist.
Its log is `~/Library/Logs/sclaude/telegram.log`.

code-server is the agent `keepawake.code-server`, on the repository chosen in
the bot. Loading it starts nothing: the bot's button starts it, its idle timeout
ends it, and nothing brings it back. Install it with `brew install code-server`;
the config is `~/.config/code-server/config.yaml`, as on Linux. There is no
`localhost:8080` forward on a Mac — it is for a Windows browser outside the
tailnet — so the laptop opens code-server at its own address, which is what the
bot's links say.

The phone's gate is the agent `sclaude.gate`, loaded on every Mac: launchd
listens on `127.0.0.1:3001` and starts the gate on the first connection, and
the gate exits again after half an hour with nobody looking. Phone access needs
the `tailscale` command on `PATH`; the Tailscale app installs it from its
settings, or `brew install tailscale` brings its own.

### Configuration

**Telegram.** Create a bot with `@BotFather`, find your `chat_id` (message the
bot and open `https://api.telegram.org/bot<TOKEN>/getUpdates`), and fill in
`~/.config/keepawake/env` from `keepawake/env.example`. The file must be mode
`600`, or the bot refuses to start.

```bash
cp keepawake/env.example ~/.config/keepawake/env
chmod 600 ~/.config/keepawake/env
$EDITOR ~/.config/keepawake/env
systemctl --user enable --now keepawake-telegram.service   # Linux, WSL
./install.sh --extras                                      # macOS: writes and loads keepawake.telegram
```

**SSH for Termius** is the one part that needs `sudo`, which is why `install.sh`
does not do it. On a Mac it is Remote Login, in System Settings → General →
Sharing; on Linux and WSL:

```bash
sudo apt-get install -y openssh-server
sudo tee /etc/ssh/sshd_config.d/10-keepawake.conf <<'EOF'
ListenAddress <tailscale-ip>
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
PermitRootLogin no
EOF
sudo systemctl enable --now ssh
sudo loginctl enable-linger $USER
```

`ListenAddress` is your Tailscale address (`tailscale ip -4`), so SSH is not
reachable from a café's network. `enable-linger` is required: without it the bot
stops as soon as you close your last terminal — exactly when you need it.

Generate the key **on the phone** (Termius → Keychain → Generate) and copy only
the public half into `~/.ssh/authorized_keys`. In Termius: host
`<node>.<tailnet>.ts.net` (the name `tailscale status` shows), port 22, your
user name. No port forwarding or firewall rule is needed: Tailscale runs inside
WSL, so the phone reaches it directly.

code-server opens in the phone's browser at `http://<tailscale-ip>:8080`; the
password is in `~/.config/code-server/config.yaml`. Put its `bind-addr` on the
Tailscale address: on Linux and WSL `install.sh` then also opens
`localhost:8080` for the laptop's browser. A code-server left on its default `127.0.0.1:8080` gets no
such forward — it already answers there.

```bash
journalctl --user -u keepawake-telegram.service -f   # the bot's log on Linux and WSL
tail -f ~/Library/Logs/sclaude/telegram.log          # and on a Mac
```

## statusline.py

Claude Code's status line. On the left, the sclaude session (`1-plan`,
`4-fix-review(2)`, `4-fix-preview`, `5-sync`, `6-epilogue`, …) and the path; in the middle the
branch, the feature's pull request, the session's name and the worktree; on the
right the model, the effort, how full the context is, the prompt cache, and the
usage limits. On a narrow terminal the least important fields drop out first.

`💾 37m` is how long the prompt cache has left: past it, the next message pays
to write the whole context into the cache again. Once it has expired the field
says what that costs — `off ~4%` of the five-hour limit, or `off ~$0.80` until
the status line has seen enough spend to know what a percent is worth. That
rate is learnt across all sessions on the machine, and use outside Claude Code
moves the limit too, so the share is an estimate on the high side.

`install.sh` links it to `~/.claude/statusline.py`, which `settings.json` points
at.

## githooks/commit-msg

Refuses a commit whose `Requirement:` footers would not survive as git
trailers. Git only treats the last paragraph of a message as trailers, and only
if every line in it is one; a stray blank line, or a missing one, silently drops
them — and with them the QA section of the pull request the `pr` skill builds.
The hook asks git itself what it will see, and compares.

`install.sh` points this repository at it through `core.hooksPath`.
