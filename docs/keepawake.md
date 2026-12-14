# How keepawake works, and why

[docs/tools.md](tools.md#binkeepawake) covers what keepawake does, its commands
and its set-up. This is
how it decides, and the traps it was built around.

## Who holds the machine awake

**Holders come in two kinds, and the difference is what they prove.**

*Hard* ones mean a person is at the machine right now: a live SSH session, an
open code-server tab, traffic going through the tailnet. Sleep does not come at
all, the timer is not counted with them, and no questions are asked.

*Soft* ones mean work is going on but there may be nobody around: a busy
`claude`, a running dev server, a running code-server service. They give an hour,
and half an hour before the end the bot asks whether to extend.

**Soft ones divide in two again, and that is not a formality.** `claude`,
`sclaude` and VS Code prove work: the transcript, the step's state and the edit
journal grow because somebody — a person or an agent — is doing something. The
dev server and the code-server service prove only their own existence: the dev
server's log grows from the requests of a forgotten open tab (an HMR reconnect,
the page polling its own API), and the service is alive simply because it was
switched on once. Their sign never goes out, so the deadline moved an hour
forward every minute: the laptop did not sleep for days, the "it will sleep in
half an hour" warning never had time to reach the threshold, and the question
about forgotten holders is asked only about hard ones. Such holders now hold only
when there is somebody alive at the machine — recent input in a terminal or a
code-server tab, or noticeable load. This does not lose the person: at the laptop
itself Windows does not sleep because of the mouse and keyboard, while from a
phone the hard holders hold — tailnet traffic, an SSH session, a code-server tab.
Tailnet traffic is a peer Tailscale reports Active, funnel's ingress relays
(`tag:ingress`) excepted: they carry the menu app and the bot's own checks, and
counted they held the laptop for as long as the app was open anywhere.

With nobody there, Windows sleeps by its own settings.

Extending does not accumulate: while a single holder is alive, the deadline is
always "an hour from now". Otherwise three short connections would leave the
laptop awake for three hours after all of them had closed.

Once an hour, if hard holders are holding while there are no traces of work — an
hour without a single keystroke and an unoccupied machine — the bot asks whether
a session has been forgotten and offers to stop the services or to sleep.

**"An hour without a single keystroke" is counted by both of a terminal's
stamps.** A tty has two, and neither can be trusted on its own: `mtime` is moved
by a program's **output**, so a forgotten tab with `tail -f` or a dev server
prints into the void and looks like work — because of which the question about a
forgotten session was never asked at all, in exactly the case it was created for.
`atime` is moved by reading from the terminal, that is by what a person typed,
but an automaton feeding input into a pty moves it too. So the smaller of the
stamps is taken: nobody is there only when both are silent. This does not lose a
live session — what is typed moves `atime`, and the shell's echo immediately
moves `mtime`, so for a person at work both are fresh at once. The rule does not
extend to code-server's heartbeat: that is an ordinary file, and `mtime` there
means exactly what it says.

## Files

| File | What is in it |
| --- | --- |
| `bin/keepawake` | the holder detector, `status`, manual extension |
| `keepawake/hold_loop.py` | the holding side's loop on Linux and macOS: the state read every 30 seconds, the lock taken and dropped, the log lines `status` greps |
| `bin/keepawake-linux` | the holding side on plain Linux: a `systemd-inhibit` lock |
| `bin/keepawake-macos` | the holding side on macOS: an IOKit power assertion, and the lid through `pmset` where the sudoers rule allows it |
| `launchd/keepawake.plist`, `launchd/keepawake.hold.plist` | macOS's agents: the minute's count and the holding side |
| `launchd/keepawake.telegram.plist` | macOS's agent for the bot, written once the token and the chat id are there |
| `launchd/keepawake.code-server.plist` | macOS's agent for code-server, loaded and started only by the bot |
| `keepawake/units.py` | what a button runs for a service: `systemctl --user` on Linux, `launchctl` for the same service's agent on macOS |
| `keepawake/state.py` | the state under `flock`, atomic writes, the "should we hold" decision |
| `keepawake/telegramd.py` | the bot's process: the environment, the loop, the periodic checks; when its own code or sclaude's library changes and the new code imports, it runs itself again in place (the sclaude runs it started live on) |
| `keepawake/botapi.py` | Telegram's Bot API client with its retries, and the bot's profile |
| `keepawake/handling.py` | what the person sends: commands, typed text, button presses |
| `keepawake/menus.py` | the menu in the chat, its keyboards and the anchor message |
| `keepawake/holding.py` | the awake screen: extending and releasing the hold |
| `keepawake/status_report.py` | the status screen: what holds the machine and why |
| `keepawake/sleep_warning.py` | the warning before sleep, forgotten hard holders, the phone after a boot |
| `keepawake/activities.py` | an activity's start and end in one message: the end, and the review's verdict on the round, edited into the message that said it started |
| `keepawake/processes.py` | a process sclaude runs as a widget in its feature's topic: its lines go into it, one message when it ends |
| `keepawake/widgets.py`, `keepawake/widget_html/` | HTML widgets (Bot API 10.4): the templates, their state within Telegram's 1024 bytes, the switch between them and plain messages |
| `keepawake/asks.py` | sclaude's questions on the phone and what becomes of their messages |
| `keepawake/topics.py` | a topic per feature: its record, naming it, deleting it with the feature |
| `keepawake/tg_journal.py` | the journal of a feature's topic: what the bot and `sclaude-notify` sent, edited and deleted there, and what the person typed, pressed and tapped, one JSON line each in the feature's tree |
| `keepawake/card_view.py` | the feature's card in its topic |
| `keepawake/sessions.py` | the steps' sessions: which claude runs where, the list of features |
| `keepawake/repos.py` | the repositories the bot knows and their features |
| `keepawake/project_config.py` | the project's config on the phone |
| `keepawake/phone_access.py` | the phone's way in: tailscale serve and funnel, the gate |
| `keepawake/services.py` | Chrome's debugging port, code-server, the features' dev servers |
| `keepawake/shell.py` | running commands: the PATH a unit lacks, the one wrapper |
| `keepawake/i18n.py` | the bot's strings in each of its languages |
| `keepawake/docs.py` | the docs the bot prints on a button |
| `bin/code-server-start` | opens the repository chosen in the bot |
| `bin/code-server-proxy` | the localhost forward on Linux and WSL, address from code-server's config |
| `windows/KeepAwake.ps1` | `SetThreadExecutionState` and the polling loop on the Windows side |
| `windows/KeepAwake.vbs` | a hidden manual start, should it be needed |
| `bin/keepawake-windows` | starts and stops the Windows side from WSL |
| `systemd/keepawake.timer` | the minute-by-minute polling of holders |
| `systemd/keepawake-telegram.service` | the bot's daemon |
| `systemd/code-server.service` | VS Code in the browser, tailnet only, on demand |
| `systemd/code-server-local.socket` | the same server for the Windows browser |

## Between WSL and Windows

**The counting happens in WSL, the executing in Windows.** The state file lies on
the Windows drive (`C:\Users\<user>\.keepawake\state.json`) because PowerShell
reads it — and reads it at the moment WSL may already have stopped. The other
direction, reading from Windows over `\\wsl$`, breaks exactly when it is needed.

Time in the file is whole Unix-epoch UTC seconds only. `date +%s`, `time.time()`
and `[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()` give the same integer, and the
comparison does not depend on the switch to summer time — otherwise on the last
Sunday of October, when the local hour repeats twice, the system would be an hour
out.

**Fail-safe everywhere.** The Windows side keeps the system awake only if the
file was read, the schema's version is its own, the deadline is in the future and
`updated_ts` is younger than fifteen minutes. The last is the protection against
"WSL died and the file remained": the detector runs once a minute and refreshes
the stamp even when nothing has changed. Any failure means "release": failing to
sleep is a battery flattened overnight, sleeping too early is pressing a
button.

**A button carries the deadline it was sent for** (`extend:1757000000`). Without
that, a press on yesterday's notification would extend the hold at an arbitrary
moment the next day; the window is now checked, and a stale button answers with
an alert.

## On a Mac

**The counting is bin/keepawake's, as everywhere; the holding is a power
assertion.** `keepawake-macos` runs the loop Linux's holder runs
(`keepawake/hold_loop.py`) and, while the state says to hold, keeps an IOKit
assertion, `PreventUserIdleSystemSleep`, made through ctypes rather than by a
`caffeinate` child. Made directly it carries a name of its own, so
`pmset -g assertions` says "keepawake: work in progress" rather than one more
"caffeinate command-line tool"; and macOS drops it when the process ends,
however it ends, which is the fail-safe a `systemd-inhibit` child gives Linux
and the stale-state check gives Windows. The display is not held: the screen
goes dark by its own settings while the machine works on.

**The lid takes root, so it is a choice.** No assertion a user's process can
take holds a MacBook with its lid shut; `pmset -a disablesleep 1` does, and
only root can run it. The optional sudoers rule `install.sh` offers lets the
person's user run exactly that and its `0`; the holder turns it on with the
hold and off with the release. Unlike the assertion, the setting outlives the
process, so the holder leaves a mark that it turned it on
(`~/.local/state/keepawake/.macos-lid`) and, finding the mark at start — a
holder killed mid-hold, launchd bringing it back — turns it off before
anything else, once it holds the single-instance lock: a second holder that
loses the lock, started while the first still runs, leaves the lid alone. A
`disablesleep` the person set themselves carries no mark and
is left alone. The undo the installer prints turns it off too: with the rule
gone the holder could not, and a Mac left with it on would never sleep.

**A tty's atime means nothing there.** macOS moves no stamp of a terminal on a
read: typing changes its mtime by the echo alone, exactly as a program's
output does. So the bot's "is the person at the terminal that asked"
(`at_terminal`) cannot be read from the tty. What the Mac does keep is how
long its own keyboard and mouse have been idle — the HID system's idle time
(`input_idle` in `procinfo.sh`, `asks.input_idle`) — and `at_terminal` reads
that instead. It cannot tell one window from another, and a terminal reached
over SSH from the phone is not seen at all; a question asked there is told
with sound, which is the side to be wrong on. The "an hour without input"
count takes the HID idle time and the terminals' mtime alone, so work over
SSH from the phone with the lid closed is still someone there; the price is
that a forgotten tab still printing counts as someone too.

**The rest is the platform's own.** The other processes and their ports come
from `ps` and `lsof` through `procinfo.sh` (a dev server started by hand,
outside sclaude, does not hold a Mac: it has no log of sclaude's to watch,
and macOS keeps no count of the bytes a process wrote); the services are launchd agents in the user's session, and
code-server counts as keepawake's own agent, the one the bot starts and
stops (one started with `brew services` does not hold the Mac); an SSH session needs
Remote Login, whose job launchd keeps in the system domain while it is on;
since OpenSSH 9.8 a session is an `sshd-session` process, on Linux too.

**The bot names services as systemd does, and units.py translates.** Every
button that starts, stops or restarts something — code-server, the bot itself,
the phone's gate — and `sclaude-notify`'s check that the bot is up ask
`keepawake/units.py`, which on a Mac runs `launchctl` for the agent of the same
service: `kickstart` to start (loading an agent written but not loaded first, as
systemctl finds a unit file on its own), `kickstart -k` to restart,
`kill TERM` to stop, and `launchctl print` for whether it runs. The proxy asks
it the same about code-server.

**No EnvironmentFile.** launchd has no way to read the token's file into the
environment, and a plist in `LaunchAgents` is readable by everyone, so the bot
reads `~/.config/keepawake/env` itself when its environment has no token; the
mode check on that file is the same.

**code-server is started by the bot alone.** Its agent has neither `RunAtLoad`
nor `KeepAlive`: launchd's way of restarting a failed job, `SuccessfulExit`,
runs the job at every login to learn how it exits, which would bring up a
server meant to start on a button and to stay down after its idle timeout. Nor
is there a `localhost:8080` forward: it serves a Windows browser outside the
tailnet, and a Mac's browser opens code-server at its own address, which the
bot's links and the proxy's Code Server redirect read from its config.

## Driving sclaude from the bot

**The `sclaude` cycle can be driven from the bot too.** Not by emulating a
terminal but by dividing the roles: the orchestrator stays the orchestrator, the
bot shows its questions and passes the answers on, and the step's own
conversation goes to the Claude mobile app.

A question lives in a file rather than in a process (`sclaude/lib/core/io.sh`): the
orchestrator lays it out in `.git/sclaude/ask.json` and waits for an answer from
two places at once — the terminal where the question was asked, and the channel.
Whoever answers first has answered. Hence **hot switching**: a feature was begun
at the laptop, reached "Is step 'development' finished?", was left — and answered
from a phone; the live process in the terminal prints the answer after the prompt
and carries on by itself. The same in reverse: an answer in the terminal clears
the question, and the bot settles its message on the next turn.

**A question's message does not outlive the question.** Answered anywhere — by a
button, by text, in the terminal — the message becomes the question with its
answer and loses its buttons; a typed answer is deleted, since the question now
shows it. Closed unanswered — the session was killed, a yes/no reply was neither
and the question is asked again, a word a list refused, the repository is gone —
the message is deleted. A typed reply the bot cannot tell an answer (neither yes
nor no, a word for a list) goes on to the orchestrator, which judges it, and the
message is settled by the record; a number the list lacks is held back with a
note instead, since the orchestrator would refuse it out of sight.
The disappearance of `ask.json` says only that the question closed, so an
answered one leaves `.git/sclaude/closed/<id>.json` (reply and source) before it
goes; the bot reads and deletes those records, and the orchestrator clears any
older than a week for machines where the bot does not run. Telegram lets a bot
delete only for 48 hours; an older message is edited to "no longer relevant"
instead. The message id is dropped once the message is settled.

A press carries the repository, not the question, so a press on an older message
would answer whatever the repository asks now. The bot compares the message with
the one showing the open question and answers any other with "already closed".

**A channel and a topic per feature.** Features run in parallel, each under its
own orchestrator, and one channel per repository let only one of them reach the
phone: the second found it busy and asked the terminal alone. A function working
on a feature declares `local ASK_SLUG="$slug"`, and its questions go to
`.git/sclaude/ask/<slug>/` (`ask_channel` in `sclaude/lib/core/io.sh`); bash's dynamic
scope ends the binding with the function. The binding begins only once the
feature's worktree exists: the name and the GitHub issue `sclaude new` asks about
go to the repository's channel. The bot reads the feature from the
directory's name and, with Threaded Mode on in @BotFather, shows its questions in
a topic of its own (`createForumTopic` in the private chat), named slug first —
a phone shows about thirty characters of it — and the repository after it while
the name stays within 48. A press is routed by the message it came from, and text
typed in a topic answers that topic's feature; in the main chat text answers the
question it replies to (Telegram's Reply), or the one question shown there —
with several and no reply, the bot asks which. Replies to a command typed in a topic go back
to that topic.

What the bot knows of a feature — its topic and the message showing its open
question — lives in the feature's worktree and nowhere else, in
`.sclaude/local/feature/telegram.json`, which git and uploads leave out. The
topic goes with the worktree: `remove_worktree` reads the record while the
worktree is there and, once it is gone, leaves it in the channel's `ended` mark
(`ask_record`, `ask_feature_end`), which also ends the binding. The bot deletes
the topic's messages, then the topic, then the channel. The messages go by id:
in a private chat a deleted topic leaves them standing in the chat's "All" view.
So every message sent into a topic or typed there is recorded, one id a line,
in `~/.local/state/keepawake/topics/<thread>` (`topic_ledger` in `state.py`):
by the bot (`remember_in_topic`) and by `sclaude-notify`, which sends past it.
What sclaude sends that way about a feature — regressions, QA's moves on the
board, a quota or usage limit — goes to the feature's topic, and its text does
not name the feature: the topic is the feature. Only when it falls back to the
main chat, with no topic to go to, does `--as` put the name before it.
`delete_topic` sends them to `deleteMessages` first, having taken the record
aside by a rename, so an id `sclaude-notify` appends meanwhile starts a new one
and is deleted on the next turn rather than lost. Telegram lets a bot delete
only messages under 48 hours old; older ones stay in "All". So a
feature asks nothing once its worktree is removed: `done` makes its offer about
side worktrees first, and `drop` asks all its questions (worktree, branches, pull
request, issue) before it does any of it. A worktree removed by hand takes the
topic's id with it: its channel goes ten minutes later, and the topic is left to
delete by hand. Telegram does not let a bot close a topic in a private chat, only
delete it. The daemon's state keeps the repository channels' messages, and a
feature channel's only while it has no worktree.

**Notes: what the topic is told without being asked.** After each review round
sclaude also says where the review stands: `review_report` in `review_gate.sh` has
`review_report.py` write the numbers of the last finished review round to the file
`SCLAUDE_REPORT_BRIEF` names, and `ask_notice` (`sclaude/lib/core/io.sh`) lays that
text in the feature channel's `notes/`, skipping a text the same as the last one
— the report is printed at more than one point of a round. With the review on
this machine the topic hears no table after a pass: the pass's own line there
says what is open, and the numbers said it again; the table goes to the topic
when it is the only word on a round, a fix session's end with no pass after it
or a gate that closed without one. The bot sends every
note to the feature's topic in the order they came, each a message of its own and
without a sound, and deletes it once sent (`keepawake/notices.py`); a message is
never edited, so the topic keeps the history. A note the network kept back waits
for the next turn, one older than a day is dropped, and the notes go with the
channel when the feature ends. Notes go to the main chat only when the chat has
no topics; with a topic not made yet, or the feature going, they wait
(`note_topic`). A send that failed because the topic was deleted by hand makes
the topic again, and what waits goes there. The module is separate from the bot's own modules, which
pass it the channels and the way to a topic.

The topic also follows what sclaude is doing. Every line `say`, `info`, `warn`
and `alarm` print while sclaude works on a feature is appended to the channel's
`notes/feed.tsv` (`ask_feed`, no process of its own per line; a break inside a
text is written as ` ⏎ `, `FEED_BREAK`, and is a break again in the message); each turn the bot
takes the file by renaming it and sends what gathered as one message, shorter
than the terminal: headlines, warnings and alarms, not the indented detail under
them, nor the lines an open question already carries. It is silent unless a
warning or an alarm is in it and the person is not at the terminal that printed
it — the same test of the terminal's last keystroke that keeps questions silent
at the laptop. The feed goes only to the topic: with none yet the file waits,
lines a failed send took go back to it for an hour (`FEED_KEEP`), and a long
batch is cut by whole lines, never through an HTML entity. A line the message
already says goes: the same line twice, or one a longer line carries whole, by
whole words (`said_in`), when the line that carries it is at least as loud
(`loudness`), so a warning is never dropped into a quiet line; of a line twice
the loudest copy stays. The bot itself sends a plain message to a topic — no
buttons, the topic named, not a reply to the person — unless the last such
message there said the same, its times ("4m 05s") aside, as quietly and within
the past two minutes (`Bot.send`, `same_text`, `SAID_WINDOW`); and an edit, a caption or a widget's state equal to what that
message was last given in the past ten minutes (`EDIT_TRUST`) is not sent at all —
Telegram's "message is not modified" still answers the first after a
restart. With widgets on, the
lines of a running process go into its widget instead, and one message follows
when it ends (the widgets paragraph below). Which lines go is one test,
`headline` in `notices.py`, for the message and the widget alike; so what the
phone must hear stays off an indent in sclaude — a sentence on one line, a
heading that does not end in a colon over an indented list, and every change
made outside (a merge, a promote, a publication) ends on a line of success, as
a failure always did. A stretch that ends on one line of its own sets
`ASK_FEED_QUIET` around it: its say and info stay off the topic, warnings
still go — an automatic QA reaches it as "🚀 Preview <address> → QA accepted
(auto) → PR #N ready for the merge".

Each of these lines opens with its kind's icon, the one its tab carries
where it has one (`phase_icon` in `steps.sh`): 🛠 a review fix session, 🔍
the local review, 🧪 a regression, 🔧 its fix, 🚀 a deploy, 🧱 a friction
review, ✅ a step done. A message that opens with such a line leads with its
icon rather than the laptop's 🖥 (`OWN_ICON` in `notices.py`). And one step's
lines are not mixed with the next one's (`feed_groups`): a step done ends the
message, a start or resume begins a new one once the message holds another
phase's line, and a warning printed while the next step is set up goes with
the start it leads to. A step done that follows a friction review goes on its
own: that review comes between the step's last session and its end.

**An activity's start and end in one message** (`activities.py`). A review
pass, a session, a regression, a deploy: its start goes as a message, and its
end — with the review's verdict on the round after a local pass — is edited
into that message rather than sent, so "Local review started" and "Local
review finished · 1 open" are one message. Only by what sclaude says: each
phase line ends with its activity's tag (`phase_tag` in `steps.sh` — the kind
and its arguments, and whether the verb opens or closes it), which `ask_feed`
takes off the text and writes beside it in the feed, and the verdict says it
is the tail of a local review pass (`FEED_TAIL`). The bot keeps the open
activities' messages in the channel's `notes/activities.json`, and edits an
end in only while its start is still the topic's last message (the topic's
record, `topic_ledger`, which the bot, `sclaude-notify` and the person's
messages go into): a question, a report, a warning or a reply between, and the
end goes as a message of its own, as before — never edited out of sight above
something else. A tail joins only a pass of its kind. A line with no tag, an
end whose start was never sent, a start no longer to be edited, or a group too
long for one message goes as its own message, as before. An edit makes no
sound: an end that should sound (a regression red, a deploy failed) is sent
anew with its start above it, the start deleted — or on its own, when the
start is older than Telegram lets a bot delete (`DELETE_AGE`). The review's
keys come off the start with its end. With widgets on, the widget takes these
lines instead.

**The review's keys on the phone** (`review_keys.py`). The message that a
local review pass started ("Local review started: PR #7, round 3") carries the
two keys its terminal takes: ⏭ the last pass for new findings (`[s]`, which
becomes ↩️ to take it back) and ⏹ end the search (`[n n]`: the pass stops at once, asked once more
before it stops). The message that a fix session started carries the first alone: the
round is the last, and after it the review only checks the fixes. A pass that
only checks them has no buttons, as its terminal takes no keys. A press writes
its word — `pass`, `back` or `now` — into the feature's channel
(`review-said`, `SAID_FILE`), and sclaude takes it from there
(`review_said_take` in `local_review.sh`): a pass's wait looks every second and
acts as on the key, and `review_enough`, which everything else asks, takes it
first; a stop with no pass running counts as the last pass. Which message has
the buttons is kept in the channel's `notes/review-buttons.json`, with the pid
of the sclaude that printed the line. The next phase line the topic gets — the
pass or session ended, or anything else started — takes them off, so they do
not pile up; a press on a message whose sclaude is gone is told the review has
ended, and its buttons go too.

Every session sclaude opens for a feature — a step, a friction review, a
regression fix, the epilogue, the retrospective — tells the topic when it
starts and when it ends, in one shape (`phase_line` in `steps.sh`, numbered
over the seven of the cycle): "Step 4/7 review: fix session 2 started", "Friction
review finished: after step 4/7 review, fix session 3". A step's lines name its
session, since the step goes on after one ends — a review takes several — and
the step itself is told once, when it closes: "Step 4/7 done: review" — not
after a part built or a review block read, which have lines of their own. The
review on this machine, which runs inside a step with no session of its own,
is told the same way ("Local review started: PR #7, round 3", and at its end
how many findings it leaves open; a pull request read in review blocks names
the block, "Local review started: PR #7, block 2/5, round 2.1", and so does a
fix session's line, "· block 2/5"; the round is named as the review report's
row will be — the block's round, "seams.1" over the seams, the run's number
among all of them when read whole — by `round_name` in `review_report.py`), and so is a plan a session changed, by how
much: "Plan changed · +3 −1 lines" — the lines that changed are printed in the terminal.
A step 4 session is a fix session: it fixes what the review found. Its line
says what it is handed — "Step 4/7 review: fix session 1 resumed · findings:
2 not fixed yet, 4 new · red: tests" — and the "Step 4 is not done" line,
without a sound since the next session opens by itself, saying where the last
round left the review, when that can be told, instead of the count the
review's own line just gave:
"Step 4 is not done — findings: 3 fixed, 1 declined, 2 not
fixed yet, 4 new, 1 on lines since changed · 1 left to you · red: tests"
(`brief` in `pr_context.py`). Both count from the fix session's last look at
the pull request, its transcript's last entry: fixed and declined are the
threads closed since, by the review confirming a fix or by a "Left as it
is"; not fixed yet the ones it had seen and that are still open; new the ones
posted since; left to you the threads the person kept. The fix session's own
line keeps to its work: what is settled or the person's is left out. At its
end, finished or ended, the line gives what the round left (`review_tally`,
counted from the round's start, `steps.review.round_since`): "Step 4/7
review: fix session 1 finished · 2 commits · findings: 1 declined, 5 for the
review to check, 0 new". With the review on this machine its fixes are
checked after it, so what it leaves of what it had is "for the review to
check", not "still open", and "fixed" appears only when something confirmed
a fix within the round. A round the review closed while the session goes on
is told the same way: "Step 4/7 review: fix session 1, round 3 finished ·
3 commits · findings: 5 fixed, 0 new". A regression sends one line when it
starts and one when it ends ("Regression failed: local, on e2e: <the failed
specs> · 11/12, 14m 03s"), with a sound only when it is red. A preview deploy says when it starts and
how it ended ("Deploy finished: preview · <its address>", or failed after
every try, with a sound); production, which begins with a question, says only
how it ended. The commands a deploy runs stay in the terminal, and with the
question they are what it rests on.
"Finished" is a session
sclaude closed on its report; "ended" one a person left, which says nothing
of the work being done (`session_closed` in `session_watch.sh`). A detail rides on the
same line only where the reader needs it: how many friction entries a review
has, the regression part a fix is for, that a fix goes back to the session of
the last one, a retrospective that found nothing to act on.

**The menu, split by where it is.** In a feature's topic there is nothing to
choose: the topic is the feature, so the menu there is the feature's card —
step, session, links, dev server, code-server (`?folder=` opens the worktree,
whichever project the server started on) — with buttons that act on it
directly. The card is the topic's first message; "Menu", `/menu` or text that
answered nothing bring a fresh one, and the old goes. It is not pinned: a pin in
a topic of a private chat announces itself in the main chat. A card's buttons
name the feature in their data when it fits 64 bytes and leave it to the topic
otherwise. The main chat keeps what is not about one feature: sleep, status,
Chrome and the list of features, code-server, the repositories and their
features — a press on one opens its topic — and Settings. Without Threaded Mode
the card stands where the feature list was, with a way back to it. Any other
refusal (`bot_topic_wrong_home`, a 403, one the bot does not know) is taken for
the whole chat and treated the same: the main chat for fifteen minutes, twice as long on each repeat, up to
six hours, until a topic is made again. Telegram has answered such a request
with a refusal and made a broken topic all the same, so asking again on every
turn filled the chat with copies. A refusal known to be about one request
alone (a name Telegram does not take) holds only that feature, for fifteen
minutes, its review notes going to the main chat meanwhile (its feed of
terminal lines is let go, as in a chat without topics); a rate limit, a server
error or the network holds nothing. With phone
access on all of this lives in the menu app (below), and the chat's menu and a
topic's card are each one button to it.

The main chat holds one menu at a time, and so does each topic (`screens`, by
thread): a menu sent anew —
by a command, "Menu", or a word the bot did not know — replaces the last, and the
typed command goes. A menu that did something rather than lead elsewhere is
edited into what it did, without buttons, and stays as a line of history, as an
answered question does.

The bot's own questions are settled the same way: the sleep warning becomes
"extended until" or "will sleep" when the deadline moved, by a press or without
one, and goes once its deadline has passed. No message about sleep outlives its
truth: each answer — to the warning, /extend, /sleep, the keepawake menu, the
question about forgotten holders — is kept with its expiry (`sleep_trail` in the
state) and goes when it passes, within Telegram's 48 hours for deleting; a new
answer or warning takes every earlier one away, so the chat shows at most the
one that holds now. A line the network kept is tried again on the next turn. The question about forgotten holders goes
once nothing holds, someone typed, or no session is left; the "until what time?"
prompt becomes the answer, or goes with its input box when the person leaves it.

**A feature's topic keeps a journal** (`keepawake/tg_journal.py`), since
Telegram keeps no history the machine can read back. Every call about the
topic — from the bot (`Bot.call`) or from `sclaude-notify` (its sends and
deletions, with `--in`) — and every update from it (the daemon's loop) is one
JSON line in `.sclaude/local/feature/telegram-log.jsonl`: when, which way,
what (`sendMessage`, `editMessageText`, `deleteMessage`, `sendWidget`,
`editMessageWidgetData`, `answerWidgetQuery`, a message typed, a button
pressed, a widget tapped), the topic and the message, the text or caption,
the buttons' labels, a widget's data, the files' names, and whether Telegram
took it, with its words when it did not. None of how sclaude talks to
Telegram is kept: no token, no address, no chat id, no field of a payload named
like a key, a hash, a signature or the widget's init data, no widget's HTML
(its size only), no file's bytes. An edit or a deletion names only its
message: the topic is found in the bot's record of the topic's messages. The
file is in the feature's tree, out of git, and goes with the tree; a message in
the main chat, and the topic's deletion after the tree is gone, have no
feature to go to and are not kept. The retrospective reads it beside the
terminal for what was said twice or said for nothing.

**Active things can go as widgets** (off by default, below). Bot API 10.4 lets a message carry a
small HTML widget whose state the bot changes silently (`editMessageWidgetData`)
and which asks the bot on a tap (`widget_query`, answered with
`answerWidgetQuery` within 15 seconds — always, a failed tap too). The daemon
asks for `widget_query` by name in `allowed_updates`, since it is not in
Telegram's default set. The sleep warning is the first: a widget
(`widget_html/hold.html`) that counts down to the deadline by itself, says
why sleep is coming and what Windows does next, and answers "add an hour" and
"let it sleep" in place. A deadline moved elsewhere changes the widget's state
and caption, not its text; a tap on a window that is over is answered "out of
date" and the widget goes, as the message's button did. A widget's code is
fixed once sent — the labels in the person's language go into it then — and
everything else is its state, at most 1024 bytes (`widgets.state` cuts the
longest field to fit). A session's question is the second (`widget_html/ask.html`,
`asks.widget_press`): yes/no, or every option of a choice as a button — eight
labels or forty digits a page, the next page asked of the bot — so a list
longer than an inline keyboard takes needs no typed number. Labels the
question did not pass are read from the numbered list printed above it, which
then leaves the caption. The question itself is the caption above the widget,
its context cut until it fits Telegram's 1024 characters; answered — here, at
the terminal or by text — the widget shows the answer and its buttons go. A
question that wants typed text stays a message, unless it suggests an answer
("Branch name [<suggested>]: " when a feature starts from an issue): the
suggestion is then the widget's one button, and a typed reply still answers
it. A process sclaude runs is the
third (`processes.py`, `widget_html/proc.html`): the feed line that starts one
("🧪 Regression started", a review pass, a session) opens a widget captioned by
it, which counts the time itself and shows the latest lines — they go into it
by a silent edit instead of piling up below. The line that ends it (a `✅`, or
a phase line of the same kind that starts nothing: "finished", "failed"), or
the next start, takes the widget away and leaves one message with its account:
the start, then its latest lines — the result last — with how many between were
left out; a warning while it runs sends the widget again, with sound, the
review's keys moved onto it. A process begun and ended within one turn stays a
message, and one whose printing processes are all gone and which has printed
nothing — its detail lines included — for an hour (`QUIET_END`) is ended after
that turn's lines are read: the process that prints a start is not always the
one that runs it. Such an end the network keeps refusing is given up unsent —
an hour from its first refusal when its topic is gone, a day otherwise
(`GIVE_UP`).
Lines before a new start in one turn are the open process's last, a warning
among them aside — it goes with the start it leads to. An end sends its
account before anything that follows; not sent, nothing changes and the lines
come back next turn. The ended widget's removal waits in the record
(`notes/process.json` in the feature's channel, with the open process) and is
tried every turn until done; a widget whose edit fails — deleted by hand — is
sent again. Turned off — by hand, or by Telegram refusing a widget — the open
process ends at its next lines, which close its account (the review's keys
move to it while the pass runs), and a new start goes as a message.

The menu is the fourth (`menu_widget.py`, `widget_html/menu.html`): /menu or
"Menu" in the main chat sends the whole menu as a widget, the last one taken
away, and it works with phone access off — the widget needs no network. A tap
asks the bot with the button's place on the screen (`m:<row>.<place>`; the
actions are kept in the state as `menu_widget`); the bot answers the query at
once and runs the press through `webmenu.answer` — the Mini App's own screens —
since a press may take longer than the 15 seconds a query has, and the next
screen arrives as the widget's state. A screen too
large for the state's 1024 bytes loses rows from the bottom — the last, the
way back, stays — then shorter labels, then whole lines of its text, which
then loses its markup. The press is answered at once and runs right after,
in the loop; the next screen carries a press counter, so the widget always
hears it, and a tap names the counter of the screen it was made on — one made
on an earlier screen is answered with the current one. The buttons are off
while a press is out; a press whose screen never comes gives up after a
minute, and one that failed is drawn as failed. Such a press leaves no
"📱" line in the chat: the widget shows what it did; a change to the hold still
takes the earlier lines about sleep away. Links open from the
widget; the Mini App's own buttons are left out, and a screen that wants
typing says to use the app or a command. A topic's menu stays its feature's
card.

The feature's card is the fifth (`card_view.py`, `widget_html/card.html`): in
its topic it is a slim widget — the cycle's places by their icons, the one the
feature is at highlighted, and what its session is doing — whose caption is
the rest of the card (the names, the links, the dev server and code-server;
`feat.cardslim` leaves out the step and the session the widget shows) and whose
buttons stand under it as before. The place is read from the label's "N/7"
(the state's step stops at the four steps). A redraw (`card_view.redraw`)
changes the widget's state and caption; words past a caption's 1024
characters lose the card's last lines before a press's note, which is cut
only when the card's first line and the note alone do not fit
(`card_widget` in the feature's record says the card is a widget). A widget past Telegram's 48 hours for deleting is drawn
out of date by its state (`menus.retire`). ⚙️ Settings → 🧩 Sending has two
values: **widgets + messages** — widgets where they replace a message, plain
messages for the rest — and **messages only** (`widgets` in the state,
`widgets.enabled`), the default. Telegram withdrew widgets from bots after
Bot API 10.4 — `sendWidget` answers `input_media_widget_not_allowed` — so the
messages are the working path again and the widgets are kept for when it
brings them back: turned on while Telegram still refuses, the first refusal
(`widgets.REFUSED`, seen by `Bot.send_widget`) turns the switch off again, so
the sleep warning's next try, a turn later, goes as a message.

While widgets are on and the bot is running (`bot_running`: its systemd unit
is active), `bin/sclaude-notify --in` does not send a phase line
meant for a feature's topic ("🧪 Regression started", its end): it writes it
into the feature's feed, as `ask_feed` does, so the regression's widget takes
it — a regression tells of itself through `sclaude-notify`, not through the
feed. So does a line that carries its activity's tag with widgets off, for
the bot to edit the regression's end into its start; the tag goes on each of
its lines, so a red part's log tail stays with its line, and comes off the
text either way. A line it would have sent with sound is written at the level `ring`,
which sounds (`FEED_SOUND`) without the ⚠️ of a warning, and keeps its
indented lines (a red part's log tail); the person at the terminal that asked
keeps it silent, as every feed line.

**At the laptop a question arrives silently.** It is sent anyway — one can step
away mid-step, and then the message is already waiting in the chat — but while
the person is sitting at that very terminal it does not buzz the phone
(`disable_notification`): the question is on the screen as it is, and that is
where it is answered.

Presence is measured by the terminal of the process that asked the question: its
`pid` already travels in the channel, and the controlling terminal is found from
it. Not "the freshest terminal of all", as in the `bin/keepawake` detector — a
forgotten neighbouring tab has nothing to do with this question. We look at
`atime` rather than `mtime`, and that is not pedantry: a tty's `mtime` is moved
by a program's **output**, so `ask` itself, having printed the prompt, would
declare the person present — every question in a row would go out silent, those
asked from the bot included. `atime` is moved only by a successful read from the
terminal, that is by what was really typed, and idle turns of `read -t` do not
touch it. The threshold is five minutes: reading a long question or thinking over
an answer, a person stays silent for a minute or two without going anywhere. Any
uncertainty is resolved in favour of sound: no `pid`, no terminal (a launch from
the bot off WSL goes through `setsid`), `/proc` will not read — the message
arrives as usual. A launch from the bot on WSL has a terminal, its tab, and is
never taken for the person at it: the asker's environment carries
`SCLAUDE_FROM_PHONE` (`from_phone`), since a new tab's `atime` is its first
moment and would read as five minutes of presence.

The question declares the answer's form itself — as `ask`'s third argument
rather than by parsing the prompt: guessing from `[y/N]` would diverge from the
code at the first edit to the text. `yn` and `yn:yes` give two buttons (the first
being the one Enter gives in the terminal), `pick:N` gives a button per option
(as messages only, behind ⚙️ Settings → 🧩 Sending, a large N asks for a number as
text, as in the terminal); with no form the
answer arrives as an ordinary message. What was printed before the question
travels with it: a "Publish?" without the list of commands `run_block` shows in
the terminal would be agreement to who knows what.

A step with no terminal is refused. It used to go into the background instead
(`claude --bg`, the conversation continuing in the Claude app over Remote
Control), and that was written for an entrance nobody uses: ssh through Termius
gives a real tty, so does the terminal inside code-server, and nothing
automated starts a step at all — `sclaude-watch` only polls GitHub and prints
`sclaude <slug>` for a human to run, and the Telegram bot's buttons open
`sclaude` in a tab of Windows Terminal on the laptop (below). So no terminal means `sclaude` was invoked by something that
was never meant to invoke it: `ssh host sclaude <feature>` without `-t`, a
systemd unit, a cron line, a pipe. Carrying on there is worse than stopping —
the step runs where nobody is watching, `after_step` is never reached, and the
next step and the friction review never happen, while the orchestrator returns
as though it had done its work. It now says all of that and starts nothing.

The two entrances do not get in each other's way. An open step session cannot be
opened a second time — the check asks `claude agents --json` rather than looking
for a process in `ps`: a session started without arguments does not show its UUID
in the command line, and the old `pgrep` did not see it at all. The channel is
also occupied by one orchestrator: whoever comes second gives way and asks the
terminal (in a tab a press on the phone opened, nobody is there: the question
goes unanswered), otherwise it would overwrite the first's question and that one would
hang, waiting for an answer that would no longer go to it. It says so once in
its terminal (*Not sent to the phone: sclaude pid … holds this feature's
questions*). The owner holds it while its pid is a live sclaude, with a
terminal or without one (the bot starts sclaude with none on purpose); it is
never signalled. A live pid that is not a sclaude — reused after the owner
died — holds nothing, and the newcomer takes the channel. A question that
outlived its owner (killed with Ctrl-C, an ssh session dropped) is not shown by
the bot — it checks the `pid` and removes it.

Termius and code-server have not gone anywhere: a full-screen `claude` is real
there, and for long stretches of work by hand that is still more convenient.

## The menu as an app in Telegram

**What the person starts is in the app; what the bot asks stays in the chat.**
With phone access on, "☰ Menu" (`setChatMenuButton`, set for the chat as well
as for the bot: the chat's own setting changes at once, the bot's only when a
chat is reopened) opens a Mini App served by the gate. The chat keeps the
bot's questions as buttons that become their answers, and a line, marked 📱,
of everything started from the app — in the feature's topic when it was about
a feature. What only showed something leaves nothing. With widgets on, the
chat's `/menu` gives the whole menu as a widget (above), phone access on or
off; with widgets off it gives the way to the app, or, without phone access,
what must work without it: the hold and turning access on. The command list
(`setMyCommands`) follows phone access.

**The page has no screens of its own** (`keepawake/webmenu.py`). A press is
handed to the chat's own `Handler.callback` as though it came from a menu
message with the id 0, and `PageBot` catches what the handler does to that
message: an edit becomes the page's next screen, a reply its note, a result
(`Handler.result`) both the screen and the chat's 📱 line. One handler for both,
so the app and the chat cannot disagree about what a button does. Where the two
must differ — a time typed into the page's own field instead of a second message
with a reply box, a docs section as a screen, a confirmation before access goes
off — `press` takes the action before the handler does, and `ON_PAGE` tells the
screens to leave out links that only work on the tailnet. Each screen has a line
under it saying what it is for (`HELP`).

**A screen that waits asks again by itself.** The bot's restart from the page
restarts another process than the gate that draws the page, and nothing tells
the page when it is done. So its answer names a `follow` action,
`restart_wait:<time pressed>`, which the page sends quietly every 1.5 s: the new
process takes `restart_page` off at start (`report_restart`), and the page then
shows "back online" with Settings under it; a minute without it (`RESTART_WAIT`)
says the bot is not back. A quiet call that hangs is given up after 8 s and one
that fails is tried again, up to twenty in a row — counted, since a page back
from the background has a stale clock — after which the page keeps the last
error and offers to check again. Any press cancels the wait.

**The gate** (`sclaude-proxy --gate`, on 127.0.0.1:3001 behind `tailscale
funnel` on :8443) lets in only the bot's owner. Every call of the menu carries
Telegram's signed `initData` and is checked by itself; a feature's page and
code-server (`/__code/`, its own paths under a prefix only the gate knows) are
reached with a cookie the gate signs once `initData` checked out. Telegram Web
shows a Mini App in a frame inside web.telegram.org, where a browser keeps no
`SameSite=Lax` cookie, so every cookie on the gate's way — its own and the
product's — is made `SameSite=None; Partitioned`: kept for that frame and keyed
to the site around it. What Lax did against a forged request the gate does
itself: a request another site made the browser send (`Sec-Fetch-Site`, or
`Origin` from an older browser) is refused, a plain link followed is not.

**The gate on new code.** The gate imports keepawake's menu and sclaude's
modules on first use, and the phone may keep the Mini App open for hours, so a
gate that lived through sclaude's update served the old menu beside modules
imported new. Started by its socket (`sclaude-gate.socket`), it looks every
`SCLAUDE_GATE_CODE_EVERY` seconds (30) at its own file, keepawake and
sclaude's library; once one changed, the new code compiles and imports in a
child, and no connection is open, it closes, and the socket starts it again on
the next connection, on the new code. The phone stays signed in: the cookie is
signed with the bot's token. On code that does not import it stays on the old
and says so; run by hand, with nothing to start it again, it never closes for
this. The main proxy, which loads neither, does not do it.

**Phone access waits for the address.** A funnel just turned on is not reachable
at once: while it was off its name left public DNS, and it comes back only after
minutes (five, once). A phone that asks too early is told the name does not
exist and keeps that answer five minutes more. So `gate_origin` counts the
funnel only once the name is published — asked of the zone's own nameserver,
which keeps no answer, with DNS over HTTPS when that fails, and the system's
resolver only when DNS over HTTPS cannot be reached at all (some networks
block every such service by name; asked otherwise, the network's resolver
would keep "no such name" for a phone on the same Wi-Fi; a tailnet address it
gives is left out, as it reaches the node and not the relay) — and until then
nothing offers the app. The bot says it is waiting (`phone_wait`) and turns that
message into "phone access is on" when it is ready; past fifteen minutes it
offers the app anyway and logs why. The loop (`check_phone`) notices every
change, made from the chat, the app (another process) or the terminal, and
redraws what offers the app: the Menu button, the commands, the menu screens
and the cards in the topics. The probe itself — DNS, then a TLS request through
the relay, up to some fifteen seconds — runs in a thread (`PROBE`), so presses
are not held behind it; the loop leaves its answer in the state
(`published`), where the gate, another process, reads it rather than keep a
first answer of its own for life. The fifteen minutes count from the wait the
chat showed, or, for access turned on from the terminal, from the loop's first
look that found the name unreachable.

**The page stands on a feature.** Opened from a topic (`?f=`), the app's
Sclaude, Chrome and Code-server are that feature's (`home_feature`); opened by
the Menu button, which is one for the whole chat and tells the page nothing of
the topic it was pressed in, it stands on nothing and asks which feature first
(`home_pick`): a guess — the feature sclaude worked on last — showed one
feature's card from another's topic. The feature's actions are sclaude's own question
(`sclaude actions`): the page shows it with its buttons and answers it through
the channel (`answer_page`), naming the question it answers so an answer cannot
land on the next one; options are grouped by where they lead (`ACT_*`). A
feature at work — a session in any state but idle, an orchestrator waiting on a
question, or sclaude running a regression for it, proved by the live sclaude
that runs it — its pid in the state, or the regression queue's holder note
(`feature_busy`, `regression_alive`; a guess by time alone, as the
card may show, stops nothing) — gets no second orchestrator from Continue or the
actions, in the chat or on the page.

**Cards follow their session.** A topic's card is a message drawn once, so the
loop looks once a minute (`check_card_states`) at each card's session and
redraws the card when its state changed from the one it shows (`card_state` in
the record, written wherever a card is drawn), or where the feature stands did
(`card_place`, `feature_place`: the step, and past the steps the session after
them whose run is open). Past the steps the session is that open run's
(`after_open`), not the first conversation live in the worktree: the
epilogue's stays open beside the retrospective's; a regression's fix session
sclaude has open (`fix_open`) comes before the step's conversation left idle
beside it, and of two sessions live in the worktree the one at work. A session
idle within a minute of its run's start (`FRESH_START`) reads as working: its
first prompt is on its way. With no session at work, the card says what
sclaude itself does (`sclaude_busy`, "🔵 sclaude is working: …") instead of
"no session" or "idle": the caption of the process its widget shows while a
process that printed for it lives (`notes/process.json`), else a regression
running by the state while a live sclaude proves it (`regression_alive`: the
run's own pid, `regression.<stage>.pid`, or the regression queue's holder note
naming the feature and stage, its pid running sclaude), else the local review running by the state (believed three hours, as
the process map believes it), else a question the orchestrator asks. A demo's
recording (`demo_refresh`, a part's demo) has a session of its own in the
worktree, and while its run is open (`demo_open`) the card says "recording the
demo" rather than taking it for the step's conversation. Those words are part
of what the card is compared by (`card_status`), so the card changes when
that work starts and ends. One `claude agents` answer serves
the whole pass; when Claude Code does not answer, nothing is redrawn. The
minutes left of the session's prompt cache (`cache_left`, the status line's
reckoning) are on the page only, drawn at each press.

**A feature going is gone for the menus.** `stop_dev` marks the worktree
`closing` before git spends a minute deleting it; the menus leave such a
feature out (`CLOSING_MARK`). A question still waiting about a feature that
another process has ended sees the end mark (`ask_ended_mark`), withdraws and
ends its sclaude: an open question would keep the bot from deleting the topic.

**Off unless asked for.** Tailscale keeps a funnel across reboots, and a door to
the internet nobody remembers opening is one to close: at start the bot turns
phone access off if it was turned on before the machine started (`phone_on_at`
against the kernel's boot time). A restart of the bot alone leaves it as it was.

**A press starts `sclaude` in a tab on the laptop.** ✨ New feature, ▶️ and
⚙️ on a feature's card, and 🛠 Workshop in the menu (`sclaude workshop`, run
from sclaude's checkout: a session that changes sclaude) run `sclaude` as if
it were typed into the laptop's terminal: `start_sclaude` opens a tab of Windows Terminal that runs it and
stays on a shell when it ends. The service has no Windows directories on its
PATH and no WSL variables, so `wt.exe` is the signed-in user's, from the
`%LOCALAPPDATA%` that `cmd.exe` reports, and the distribution is named by
`wslpath -w /`; found once, that is kept for the bot's run. The tab counts as
opened when it has taken its script (the script's first line removes it),
within ten seconds, on a thread of its own so the chat's loop never waits for
it; the page waits for the question that follows (the actions list) that much
longer. The step has its terminal there, its
Claude session reaches the phone over Remote Control, and its questions come
to the chat as ever; `SCLAUDE_FROM_PHONE` turns the arrow-key lists into those
questions. Off WSL, with no Windows Terminal, or a tab that never took its
script, it starts in the background as before, where a step is refused for
want of a terminal.

**A new feature on the page is the terminal's picker.** Without a terminal
`sclaude new` asks only for a name, so the chat's "✨ New feature" starts it
at once. The page draws what `pick_start` draws instead — the open issues from
`issue_list.py`, one's own first, the blockers before the labels (the board
status the terminal shows after them is left out) — then the
issue with its blockers and the branch name it suggests in a field, or a name
with a tick for its issue, and starts `sclaude new --issue <n> --blocked-ok
<branch>` or `--create-issue`/`--no-issue <name>`: the answers go with the
command and the chat is asked nothing again. A name that sclaude would die on
(no Latin letter, a branch or directory that exists) is refused on the page.
The list is reused for two minutes, so the issue's screen and the start do not
wait for GitHub again.

**The project's config.** 🧩 on a repository's screen is `sclaude config`: the
sections of `.sclaude/config.json` with their summary and the explanation from
`config.example.json` (both through `config_menu.py`, as the terminal reads
them). The ones with choices are set through `sclaude config set`, so that what
a choice implies — `review_actions_sync` — happens as at the terminal; the rest
are shown. A choice is this machine's (`.sclaude/local/config.json`, outside
git, over the committed file — `effective` and `overrides` in
`config_menu.py`): 📌 marks one on the list, and its screen says what the
project recommends. It is in the chat's handler, so the chat and the page have it alike.

**A new feature has its topic from the start.** "✨ New feature" opens a topic
at once, so the questions about the name already go there (`new_feature_topic`);
when a worktree appears that is newer than the topic, the topic is that
feature's and is renamed for it. One left unclaimed for twelve hours is deleted.

## Two Windows traps

Both cost debugging and both are pinned down in the code.

`schtasks` refuses with "Access is denied" on any logon trigger: `ONLOGON` counts
as privileged, while PowerShell started from WSL is unprivileged. So systemd
inside WSL brings the Windows side up (`keepawake-windows`) — and shuts it down
when the distribution stops: while WSL is not running there is nobody to hold
for, and there must be no deviation from Windows' own rules.

PowerShell 5.1 reads UTF-8 **without a BOM** as ANSI. Any non-ASCII byte then
decodes to something else, string lengths drift apart, the parser loses block
boundaries, and the script dies on `Missing closing '}'` at a spot where
everything is written correctly. `install.sh` copies the file with a BOM — do not
change that to a plain `cp`.
