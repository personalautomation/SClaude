#!/usr/bin/env python3
#
# Notes: messages from sclaude that ask nothing, such as where a feature's
# review stands after each round. Both sides of the channel are checked here
# — ask_notice in sclaude/lib/core/io.sh lays them in notes/ (NOTES_DIR), and
# keepawake/notices.py sends them to the feature's topic and deletes them —
# so that a name changed on one side alone fails here.
#
# Telegram is never called: a fake bot records what it was given.
#
# Run it with: python3 tests/notices.py
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, ROOT)

box = tempfile.mkdtemp(prefix="notices-test-")
os.environ["KEEPAWAKE_STATE"] = os.path.join(box, "state.json")
os.environ["KEEPAWAKE_LOCK"] = os.path.join(box, ".lock")

from keepawake import notices  # noqa: E402
from keepawake import i18n  # noqa: E402
from keepawake import topics as feature_topics  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402


def notice(text, slug="feat-a", ended=""):
    """ask_notice as sclaude calls it, in a real bash."""
    script = ('source "%s/core/io.sh"\nASK_DIR="%s"\nASK_SLUG="%s"\nASK_ENDED="%s"\n'
              'ask_notice "$1"' % (LIB, os.path.join(box, "sclaude"), slug, ended))
    subprocess.run(["bash", "-c", script, "_", text], check=True, timeout=20)


channel = os.path.join(box, "sclaude", "ask", "feat-a")
notes = os.path.join(channel, notices.NOTES_DIR)


def laid():
    return [open(p).read() for p in notices.pending(channel)]


# --- sclaude's side --------------------------------------------------------------
notice("Review — PR #7, session 1\nruns 1 · found 3")
check("a note is laid in the feature's channel", laid(), ["Review — PR #7, session 1\nruns 1 · found 3"])
notice("Review — PR #7, session 1\nruns 1 · found 3")
check("the same text again is not laid twice", len(laid()), 1)
time.sleep(1.1)
notice("Review — PR #7, session 2\nruns 1 · found 1")
check("a new one is laid after it", len(laid()), 2)
notice("Review — PR #7, session 9", slug="")
check("no feature, no note: the repository's channel asks only",
      os.path.isdir(os.path.join(box, "sclaude", notices.NOTES_DIR)), False)
notice("Review — PR #7, session 9", slug="feat-b", ended="feat-b")
check("nor for a feature already ended", os.path.isdir(os.path.join(box, "sclaude", "ask", "feat-b")),
      False)


# --- the bot's side ---------------------------------------------------------------
class FakeBot(object):
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, text, keyboard=None, quiet=False, thread=None):
        if self.fail:
            return 0
        self.sent.append((text, thread, quiet))
        return 100 + len(self.sent)


log = logging.getLogger("notices-test")
topics = []


def topic(name, slug):
    topics.append((name, slug))
    return 31


bot = FakeBot(fail=True)
notices.check(bot, [("shop", "feat-a", channel)], topic, log)
check("a note not sent stays for the next turn", len(laid()), 2)

bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], lambda name, slug: None, log)
check("no topic yet: the notes wait, not the main chat", (bot.sent, len(laid())), ([], 2))

bot = FakeBot()
del topics[:]
notices.check(bot, [("shop", "feat-a", channel)], topic, log)
check("the notes go to the feature's topic, oldest first, each a message",
      [(t.split("\n")[0], th) for t, th, _ in bot.sent],
      [("<b>Review — PR #7, session 1</b>", 31), ("<b>Review — PR #7, session 2</b>", 31)])
check("without a sound: they ask nothing", [q for _, _, q in bot.sent], [True, True])
check("and are gone once sent", laid(), [])
check("the topic is looked up once a turn", topics, [("shop", "feat-a")])

notice("Review — PR #7, session 3 <b>")
check("text is escaped, not markup",
      notices.text_of(notices.pending(channel)[0]), "<b>Review — PR #7, session 3 &lt;b&gt;</b>")
old = notices.pending(channel)[0]
os.utime(old, (time.time() - notices.NOTE_KEEP - 60,) * 2)
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log)
check("a note older than a day is dropped, not sent", (bot.sent, laid()), ([], []))

# --- the feed: what sclaude prints, shorter, a message a turn ------------------------
def feed(level, text, slug="feat-a", quiet=""):
    script = ('source "%s/core/io.sh"\nASK_DIR="%s"\nASK_SLUG="%s"\nASK_ENDED=""\n'
              'ASK_FEED_QUIET="%s"\nask_feed "$1" "$2"' % (LIB, os.path.join(box, "sclaude"), slug, quiet))
    subprocess.run(["bash", "-c", script, "_", level, text], check=True, timeout=20)


feed("say", "\x1b[1mReview round closed\x1b[0m")
feed("info", "  its context is at 40%")
feed("info", "Local regression: running e2e")
feed("warn", "  ✗ e2e failed")
feed("say", "Check the fixes with a review pass?")
feed("say", "Feature name:", slug="")
check("the repository's own lines are not fed",
      os.path.exists(os.path.join(box, "sclaude", notices.NOTES_DIR)), False)
bot = FakeBot()
sounds = []
notices.check(bot, [("shop", "feat-a", channel)], topic, log,
              at_terminal=lambda pid: sounds.append(pid) or False,
              shown=lambda ch: "Check the fixes with a review pass? [y/n]")
check("one message for what gathered", len(bot.sent), 1)
text, thread, quiet = bot.sent[0]
check("headlines, not the indented detail, and no colour codes",
      text, "🖥 Review round closed\nLocal regression: running e2e\n⚠️ ✗ e2e failed")
check("a warning sounds when nobody is at the terminal", quiet, False)
check("and goes to the feature's topic", thread, 31)
check("the feed is taken: nothing is sent twice",
      os.path.exists(os.path.join(notes, notices.FEED_FILE)), False)

feed("warn", "✗ e2e failed")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log, at_terminal=lambda pid: True)
check("at the terminal nothing sounds", bot.sent[0][2], True)

# A quiet stretch (ASK_FEED_QUIET) keeps its say and info off the topic and
# lets a warning through: it ends on one line of its own.
feed("say", "Issue moved to Done", quiet="1")
feed("info", "PR marked ready for review.", quiet="1")
feed("warn", "QA watch could not be armed", quiet="1")
feed("say", "🚀 Preview → QA accepted (auto) → PR #7 ready for the merge")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log, at_terminal=lambda pid: True)
check("a quiet stretch sends its warnings and the line that ends it",
      bot.sent[0][0], "🖥 ⚠️ QA watch could not be armed\n🚀 Preview → QA accepted (auto) → PR #7 ready for the merge")
feed("info", "Deploying the preview")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log, at_terminal=lambda pid: False)
check("progress is silent", bot.sent[0][2], True)
feed("info", "Deploying the preview")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], lambda name, slug: 0, log)
check("with no topic the feed stays out of the main chat", bot.sent, [])
# A text of several lines is one feed line with its breaks marked, and the
# message the phone gets has them back; a line put back keeps the mark.
feed("say", "🧱 Read in 3 blocks:\n  1. one\n  2. two")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log, at_terminal=lambda pid: True)
check("a text of several lines reaches the phone in lines",
      bot.sent[0][0], "🧱 Read in 3 blocks:\n  1. one\n  2. two")
check("the mark of a break is never sent",
      "\u23ce" in notices.feed_message([("say", "1", "a \u23ce b")])[0], False)
check("a line put back keeps its mark, the file one line a text",
      (notices.put_back(channel, [("say", "1", "a \u23ce b", 1, "")]),
       [t for _l, _p, t, *_ in notices.take_feed(channel, now=2)]), (None, ["a \u23ce b"]))
check("a line only inside the question's context is still sent",
      notices.feed_message([("say", "1", "Done")], "PR 7 is Done, merged")[0], "🖥 Done")
# An empty note is dropped, not refused by Telegram every turn ahead of
# the rest.
with open(os.path.join(notes, "000-empty.txt"), "w") as fh:
    fh.write("  \n ")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], topic, log)
check("an empty note is dropped", (bot.sent, os.path.exists(os.path.join(notes, "000-empty.txt"))),
      ([], False))

# No topic yet: the lines wait for it. A send that fails: they go back.
feed("warn", "✗ e2e failed")
bot = FakeBot()
notices.check(bot, [("shop", "feat-a", channel)], lambda name, slug: None, log)
check("no topic yet: the feed waits in its file",
      (bot.sent, os.path.exists(os.path.join(notes, notices.FEED_FILE))), ([], True))
bot = FakeBot(fail=True)
notices.check(bot, [("shop", "feat-a", channel)], topic, log)
check("a feed not sent is kept for the next turn",
      [line[2] for line in notices.take_feed(channel)], ["✗ e2e failed"])
# Not sent for an hour: let go rather than kept for ever.
feed("warn", "old news")
check("lines put back past FEED_KEEP are let go",
      notices.take_feed(channel, now=time.time() + notices.FEED_KEEP + 60), [])
lost_calls = []
feed("warn", "✗ e2e failed")
notices.check(FakeBot(fail=True), [("shop", "feat-a", channel)], topic, log,
              lost=lambda name, slug: lost_calls.append((name, slug)))
check("a failed send asks for the topic again", lost_calls, [("shop", "feat-a")])
notices.take_feed(channel)

# Cut to fit a message, never through an entity: Telegram refuses the markup.
# A line that opens with its kind's icon (phase_line) leads with it; the
# laptop's goes on the rest, a box-drawing rule included.
check("own-icon-leads",
      notices.feed_message([("say", "1", "🛠 Step 4/7 review: fix session 1 resumed")])[0],
      "🛠 Step 4/7 review: fix session 1 resumed")
check("own-icon-loud", notices.feed_message([("alarm", "1", "🚀 Deploy failed: preview")])[0],
      "⚠️ 🚀 Deploy failed: preview")
check("rule-is-no-icon", notices.feed_message([("say", "1", "── 12/12 green")])[0],
      "🖥 ── 12/12 green")
# One step's lines are not mixed with the next one's: a step done ends the
# message, and a start begins a new one once the message holds another
# phase's line; a warning printed while the next step is set up goes with it.
_batch = [("say", "1", "📝 Step 1/7 planning: session 1 finished"), ("say", "1", "Plan approved"),
          ("say", "1", "✅ Step 1/7 done: planning"), ("warn", "1", "database: migrations did not apply"),
          ("say", "1", "💻 Step 2/7 development: session 1 started")]
check("one-step-a-message",
      [notices.feed_message(g)[0] for g in notices.feed_groups(_batch)],
      ["📝 Step 1/7 planning: session 1 finished\nPlan approved\n✅ Step 1/7 done: planning",
       "🖥 ⚠️ database: migrations did not apply\n💻 Step 2/7 development: session 1 started"])
# The step's ✅ comes after its session's friction review, and is not its end.
check("done-after-friction-goes-alone",
      [notices.feed_message(g)[0] for g in notices.feed_groups([
          ("say", "1", "💻 Step 2/7 development: session 1 finished"),
          ("say", "1", "🧱 Friction review started: after step 2/7 development, session 1 · 2 entries"),
          ("say", "1", "🧱 Friction review finished: after step 2/7 development, session 1"),
          ("say", "1", "✅ Step 2/7 done: development")])],
      ["💻 Step 2/7 development: session 1 finished",
       "🧱 Friction review started: after step 2/7 development, session 1 · 2 entries\n"
       "🧱 Friction review finished: after step 2/7 development, session 1",
       "✅ Step 2/7 done: development"])
check("a-start-alone-is-not-cut",
      len(notices.feed_groups([("warn", "1", "x"), ("say", "1", "💻 Step 2/7 development: session 1 started")])), 1)

# Lines that differ: the same line twice is said once (below).
long_text, _ = notices.feed_message([("say", "1", "&" * 1000 + str(i)) for i in range(13)])
check("a long feed fits a message", len(long_text) <= notices.NOTE_MAX, True)
check("cut between entities, the rest counted",
      (long_text.split("\n")[-2].endswith("&amp;…"), long_text.endswith("<i>… 12 more</i>")),
      (True, True))
check("long runs are counted, not sent whole",
      notices.feed_message([("info", "1", "line %d" % i) for i in range(20)])[0].splitlines()[-1],
      "<i>… 8 more</i>")

# A line the message already says is not said again: the same line twice,
# or one a longer line carries whole; a number inside a word is not a match.
check("a line said twice goes once",
      notices.feed_message([("say", "1", "Regression started: local"),
                            ("say", "2", "Regression started: local")])[0],
      "🖥 Regression started: local")
check("a line another carries goes",
      notices.feed_message([("say", "1", "deployed"),
                            ("say", "1", "preview deployed, 3m 02s")])[0],
      "🖥 preview deployed, 3m 02s")
check("a warning inside a quiet line stays, and sounds",
      notices.feed_message([("warn", "1", "deploy failed"),
                            ("info", "1", "preview deploy failed, 3m 02s")]),
      ("🖥 ⚠️ deploy failed\npreview deploy failed, 3m 02s", True))
check("a quiet line inside a warning goes",
      notices.feed_message([("info", "1", "deploy failed"),
                            ("warn", "1", "preview deploy failed")]),
      ("🖥 ⚠️ preview deploy failed", True))
check("of a line said twice the loudest copy stays",
      notices.feed_message([("info", "1", "checks red"), ("warn", "2", "checks red")]),
      ("🖥 ⚠️ checks red", True))
check("not one inside another word",
      notices.feed_message([("say", "1", "part 1"), ("say", "1", "part 10")])[0],
      "🖥 part 1\npart 10")

# A feature ended elsewhere gets no feed: its channel is being deleted.
open(os.path.join(channel, "ended"), "w").close()
os.remove(os.path.join(notes, notices.FEED_FILE)) if os.path.exists(
    os.path.join(notes, notices.FEED_FILE)) else None
feed("info", "removed the worktree")
check("an ended feature's channel gets no feed",
      os.path.exists(os.path.join(notes, notices.FEED_FILE)), False)
os.remove(os.path.join(channel, "ended"))

# --- the review's keys: buttons on the message a pass or fix session started ---------
from keepawake import review_keys  # noqa: E402


def phase(*args, plain=True):
    """A phase line as sclaude prints it (phase_line in steps.sh): as the bot
    reads it, its tag taken off as ask_feed takes it off; plain=False, as
    phase_line gives it to ask_feed, tag and all."""
    script = ('source "%s/core/steps.sh"; for _m in ship/regression ship/regression_gate ship/regression_fix; '
              'do source "%s/$_m.sh"; done; %s' % (LIB, LIB, 'phase_plain "$(phase_line "$@")"' if plain
                                                     else 'phase_line "$@"'))
    return subprocess.run(["bash", "-c", script, "_"] + list(args), capture_output=True,
                          text=True, timeout=20).stdout.rstrip("\n")


def tagged(*args):
    return phase(*args, plain=False)


class KeyBot(FakeBot):
    def __init__(self):
        FakeBot.__init__(self)
        self.kb, self.marks = [], []

    def send(self, text, keyboard=None, quiet=False, thread=None):
        self.kb.append(keyboard)
        return FakeBot.send(self, text, keyboard, quiet, thread)

    def unbutton(self, message_id, keyboard=None):
        self.marks.append((message_id, keyboard and [b["callback_data"] for row in keyboard for b in row]))


def data_of(keyboard):
    return keyboard and [b["callback_data"] for row in keyboard for b in row]


me = str(os.getpid())
for line in (phase("started", "local-review", "7", "2"), phase("finished", "local-review", "7", "2"),
             phase("started", "local-review", "7", "3", "verify"),
             phase("started", "step", "review", "2"), phase("resumed", "step", "review", "2", "3"),
             phase("started", "step", "code", "1")):
    check("a phase line: %s" % line, bool(notices.OWN_ICON.match(line)), True)
check("a searching pass takes the keys",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "2"))]), ("pass", me))
check("a pass on a block names it and takes the keys", (
      phase("started", "local-review", "7", "3.2", "", "block 3 (4/5)"),
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "3.2", "", "block 3 (4/5)"))])),
      ("🔍 Local review started: PR #7, block 3 (4/5), round 3.2", ("pass", me)))
check("so does a pass on the seams",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "seams.1", "", "the seams (5/5)"))]),
      ("pass", me))
check("a round named as the report names it takes the keys",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "3.11", "", "block 3/9"))]),
      ("pass", me))
check("a check of the fixes on a block takes none",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "3", "1", "block 2/5"))]), ("", ""))
check("a check of the fixes takes none",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "3", "verify"))]), ("", ""))
check("a fix session takes the last-round key",
      review_keys.kind_of([("say", me, phase("started", "step", "review", "2"))]), ("session", me))
check("a resumed one too",
      review_keys.kind_of([("say", me, phase("resumed", "step", "review", "2", "3"))])[0], "session")
check("another step takes none", review_keys.kind_of([("say", me, phase("started", "step", "code", "1"))])[0], "")
check("started and finished in one message: nothing left to press",
      review_keys.kind_of([("say", me, phase("started", "local-review", "7", "2")),
                           ("say", me, phase("finished", "local-review", "7", "2") + " · 0 open")])[0], "")

kbot = KeyBot()
feed("say", tagged("started", "local-review", "7", "2"))
notices.check(kbot, [("shop", "feat-a", channel)], topic, log, keys=review_keys)
check("the start goes with the pass's keys", data_of(kbot.kb[-1]), ["rv:pass", "rv:stop"])
first = review_keys.load(channel)
check("and is remembered as the message that has them", first.get("message_id"), 100 + len(kbot.sent))

feed("warn", "  ✗ something printed during the pass")
notices.check(kbot, [("shop", "feat-a", channel)], topic, log, keys=review_keys)
check("a line that is no phase leaves them", (kbot.marks, review_keys.load(channel) == first), ([], True))

alive = lambda pid: True  # noqa: E731
press = lambda data: review_keys.press(kbot, [channel], first["message_id"], data, alive)  # noqa: E731
check("an unknown message is told it is over",
      (review_keys.press(kbot, [channel], 9999, "rv:pass", alive), kbot.marks[-1]), (i18n.t("rv.gone"), (9999, None)))
toast = press("rv:pass")
said_path = os.path.join(channel, review_keys.SAID_FILE)
check("[s] from the phone: the word for sclaude", open(said_path).read(), "pass")
check("its button becomes the one taking it back", kbot.marks[-1], (first["message_id"], ["rv:back", "rv:stop"]))
check("and the toast says so", toast, i18n.t("rv.pass.ok"))
press("rv:stop")
check("stop asks once more first", kbot.marks[-1], (first["message_id"], ["rv:now", "rv:carry"]))
check("and says nothing to sclaude yet", open(said_path).read(), "pass")
press("rv:carry")
check("carry on: back as it was", kbot.marks[-1], (first["message_id"], ["rv:back", "rv:stop"]))

# sclaude takes the word as review_enough does, outside a pass's wait.
wt = os.path.join(box, "wt")
os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"))
with open(os.path.join(wt, ".sclaude", "local", "feature", "state.json"), "w") as fh:
    fh.write("{}\n")


def take(*extra):
    script = ('source "%s/core/io.sh"; source "%s/core/state.sh"; source "%s/review/local_review.sh"\n'
              'LIB="%s"; ASK_DIR="%s"; ASK_SLUG=feat-a\nreview_said_take "$@"; echo "|$(review_enough "$1")"'
              % (LIB, LIB, LIB, LIB, os.path.join(box, "sclaude")))
    return subprocess.run(["bash", "-c", script, "_", wt] + list(extra), capture_output=True,
                          text=True, timeout=20).stdout.strip()


check("sclaude takes the phone's [s]", take(), "pass\n|pass")
check("once", (take(), os.path.exists(said_path)), ("|pass", False))
press("rv:back")
check("taken back from the phone", take(), "back\n|")
review_keys.say(channel, "now")
check("a stop with no pass running is the last pass", take(), "pass\n|pass")
review_keys.say(channel, "now")
check("in a pass's wait it is kept a stop", take("wait"), "now\n|now")
review_keys.say(channel, "junk")
check("a word it does not know is dropped", (take(), os.path.exists(said_path)), ("|now", False))


# A press nobody took goes when step 4 closes, with the enough it would set:
# the next review must not start on a word said about this one.
def drop(ended=""):
    script = ('source "%s/core/io.sh"; source "%s/core/state.sh"; source "%s/review/local_review.sh"\n'
              'ASK_DIR="%s"; ASK_SLUG=feat-a; ASK_ENDED="%s"\nreview_said_drop'
              % (LIB, LIB, LIB, os.path.join(box, "sclaude"), ended))
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=20).returncode


review_keys.say(channel, "pass")
check("a clean-up that ended leaves the channel alone", (drop("feat-a"), os.path.exists(said_path)), (0, True))
check("the press goes with step 4", (drop(), os.path.exists(said_path)), (0, False))

press("rv:now")
check("a stop takes the buttons off", (kbot.marks[-1], review_keys.load(channel)), ((first["message_id"], None), {}))

feed("say", tagged("started", "step", "review", "2"))
notices.check(kbot, [("shop", "feat-a", channel)], topic, log, keys=review_keys)
check("a fix session's start has the last-round key", data_of(kbot.kb[-1]), ["rv:pass"])
session = review_keys.load(channel)
check("whose press says so", review_keys.press(kbot, [channel], session["message_id"], "rv:pass", alive),
      i18n.t("rv.round.ok"))
check("a session has no stop", review_keys.press(kbot, [channel], session["message_id"], "rv:now", alive), "")
os.remove(said_path)
marks = len(kbot.marks)
feed("say", tagged("finished", "step", "review", "2"))
notices.check(kbot, [("shop", "feat-a", channel)], topic, log, keys=review_keys)
check("its end takes the buttons off", kbot.marks[marks:], [(session["message_id"], None)])
check("and the end itself has none", (kbot.kb[-1], review_keys.load(channel)), (None, {}))

feed("say", tagged("started", "local-review", "7", "3"))
notices.check(kbot, [("shop", "feat-a", channel)], topic, log, keys=review_keys)
gone = review_keys.load(channel)
check("sclaude gone: the press says so and the buttons go",
      (review_keys.press(kbot, [channel], gone["message_id"], "rv:pass", lambda pid: False),
       kbot.marks[-1], os.path.exists(said_path)),
      (i18n.t("rv.gone"), (gone["message_id"], None), False))

# --- an activity's start and end in one message (activities.py) -----------
from keepawake import activities  # noqa: E402


def tags_written(script):
    """What ask_feed writes, run as sclaude runs it: [(text, tag)]."""
    tmp = tempfile.mkdtemp(dir=box)
    body = ('source "%s/core/io.sh"; source "%s/core/steps.sh"\n'
            'for _m in ship/regression ship/regression_gate ship/regression_fix; do source "%s/$_m.sh"; done\n'
            'ASK_DIR="%s"; ASK_SLUG=t\n%s' % (LIB, LIB, LIB, tmp, script))
    subprocess.run(["bash", "-c", body], check=True, timeout=20)
    with open(os.path.join(tmp, "ask", "t", "notes", "feed.tsv")) as fh:
        return [tuple(line.rstrip("\n").split("\t")[3:]) for line in fh]


check("sclaude tags an activity's start, its end and the round's tail, nothing else", tags_written(
    'ask_feed say "$(phase_line started local-review 7 2)"\n'
    'ask_feed info "  reading"\n'
    'ask_feed say "$(phase_line finished local-review 7 2) · 1 open"\n'
    'FEED_TAIL=local-review ask_feed say "Step 4 is not done"\n'
    'ask_feed say "PR assigned"\n'),
    [("🔍 Local review started: PR #7, round 2", "o:local-review 7 2"),
     ("  reading", ""),
     ("🔍 Local review finished: PR #7, round 2 · 1 open", "c:local-review 7 2"),
     ("Step 4 is not done", "t:local-review"),
     ("PR assigned", "")])
check("a pass on a block: the block in the words and the key, the start and the end alike", tags_written(
    'ask_feed say "$(phase_line started local-review 7 2 "" "block 2/5")"\n'
    'ask_feed say "$(phase_line finished local-review 7 2 "" "block 2/5") · 1 open"\n'),
    [("🔍 Local review started: PR #7, block 2/5, round 2", "o:local-review 7 2 block 2/5"),
     ("🔍 Local review finished: PR #7, block 2/5, round 2 · 1 open", "c:local-review 7 2 block 2/5")])
check("an empty argument is left out of the key, at the start and the end alike", tags_written(
    'ask_feed say "$(phase_line started fix local "")"\nask_feed say "$(phase_line finished fix local "")"\n'),
    [("🔧 Regression fix started: local", "o:fix local"), ("🔧 Regression fix finished: local", "c:fix local")])
check("the terminal's copy has no tag", subprocess.run(
    ["bash", "-c", 'source "%s/core/steps.sh"; for _m in ship/regression ship/regression_gate ship/regression_fix; '
     'do source "%s/$_m.sh"; done; phase_plain "$(phase_line finished retro) · nothing to act on"' % (LIB, LIB)],
    capture_output=True, text=True, timeout=20).stdout, "🔁 Step 7/7 finished: retrospective · nothing to act on")


os.environ["KEEPAWAKE_TOPICS"] = os.path.join(box, "topics")


class ActBot(KeyBot):
    """Every message it sends to a topic goes into the topic's record, as
    Bot._post writes it."""
    def __init__(self):
        KeyBot.__init__(self)
        self.edits, self.deletes, self.live = [], [], True

    def send(self, text, keyboard=None, quiet=False, thread=None):
        msg = KeyBot.send(self, text, keyboard, quiet, thread)
        feature_topics.remember_in_topic(thread, msg)
        return msg

    def edit(self, message_id, text, keyboard=None):
        if not self.live:
            return False
        self.edits.append((message_id, text, data_of(keyboard)))
        return True

    def delete(self, message_id):
        self.deletes.append(message_id)
        return True


act_box = tempfile.mkdtemp(dir=box)
act_channel = os.path.join(act_box, "sclaude", "ask", "feat-b")


def act_feed(level, text, tail=""):
    script = ('source "%s/core/io.sh"\nASK_DIR="%s"\nASK_SLUG=feat-b\nASK_ENDED=""\n'
              '%sask_feed "$1" "$2"' % (LIB, os.path.join(act_box, "sclaude"),
                                       "FEED_TAIL=%s " % tail if tail else ""))
    subprocess.run(["bash", "-c", script, "_", level, text], check=True, timeout=20)


def act_turn(bot):
    notices.check(bot, [("shop", "feat-b", act_channel)], topic, log, keys=review_keys, acts=activities)


def L(text, tag="", level="say"):
    return (level, "1", text, 0, tag)


def cut(*lines):
    return [len(g) for g in notices.feed_groups(list(lines))]


check("a warning printed while the next step is set up goes with its tagged start",
      cut(L("✅ Step 1/7 done: planning", "c:step plan"), L("database: migrations did not apply", level="warn"),
          L("💻 Step 2/7 development: session 1 started", "o:step code 1")), [1, 2])
check("a group a start leads gives up another activity's end",
      cut(L("🔍 Local review started: PR #7, round 2", "o:local-review 7 2"), L("noted"),
          L("🛠 Step 4/7 review: fix session 1 finished", "c:step review 1")), [2, 1])
check("an end after lines of none leads its own group",
      cut(L("noted"), L("🔍 Local review finished: PR #7, round 2", "c:local-review 7 2")), [1, 1])
check("a tail after another kind's end parts from it, after its own end stays, and nothing after it joins",
      cut(L("🛠 Step 4/7 review: fix session 1 finished", "c:step review 1"), L("Step 4 is not done", "t:local-review"),
          L("🔍 Local review finished: PR #7, round 3", "c:local-review 7 3"), L("Step 4 is not done", "t:local-review"),
          L("PR assigned")), [1, 1, 2, 1])

check("a red regression's log tail stays with its failure line",
      cut(L("🧪 Regression failed: local, on typecheck", "c:regression local", "ring"),
          L("src/a.ts(3,1): error TS2304", "c:regression local", "ring")), [2])

abot = ActBot()
act_feed("say", tagged("started", "local-review", "7", "10"))
act_turn(abot)
start_id = 100 + len(abot.sent)
check("the start goes as before, with the pass's keys", (abot.sent[-1][0], data_of(abot.kb[-1])),
      ("🔍 Local review started: PR #7, round 10", ["rv:pass", "rv:stop"]))
act_feed("say", tagged("finished", "local-review", "7", "10") + " · 1 open")
act_turn(abot)
check("the end is edited into the start rather than sent", len(abot.sent), 1)
check("the start then says both, and carries no keys", abot.edits[-1],
      (start_id, "🔍 Local review started: PR #7, round 10\n🔍 Local review finished: PR #7, round 10 · 1 open",
       None))
check("the keys came off it", abot.marks[-1], (start_id, None))
act_feed("say", "Step 4 is not done — 2 fixed, 1 new", tail="local-review")
act_feed("say", tagged("resumed", "step", "review", "4"))
act_turn(abot)
check("the round's verdict joins the round, cut from the next start in the same turn",
      abot.edits[-1][1].endswith("· 1 open\nStep 4 is not done — 2 fixed, 1 new"), True)
check("and the next start leads a message of its own",
      abot.sent[-1][0], "🛠 Step 4/7 review: fix session 4 resumed")
act_feed("say", "Step 4 is not done — again", tail="local-review")
act_turn(abot)
check("a tail after another message is not edited into an older one",
      abot.sent[-1][0], "🖥 Step 4 is not done — again")
act_feed("say", tagged("started", "step", "review", "5"))
act_turn(abot)
act_feed("say", tagged("finished", "step", "review", "5"))
act_turn(abot)
sent_before = len(abot.sent)
act_feed("say", "Step 4 is not done — on GitHub", tail="local-review")
act_turn(abot)
check("a review pass's tail is not edited into a fix session's end",
      (len(abot.sent) - sent_before, abot.sent[-1][0]), (1, "🖥 Step 4 is not done — on GitHub"))
act_feed("say", tagged("started", "local-review", "7", "12"))
act_turn(abot)
act_feed("say", tagged("finished", "local-review", "7", "12"))
act_turn(abot)
subprocess.run(["bash", "-c", 'source "%s/core/io.sh"\nASK_DIR="%s"\nASK_SLUG=feat-b\nask_notice "$1"'
                % (LIB, os.path.join(act_box, "sclaude")), "_", "Review — PR #7, round 12"], check=True, timeout=20)
act_turn(abot)
sent_before = len(abot.sent)
act_feed("say", "Step 4 is not done — after the report", tail="local-review")
act_turn(abot)
check("a tail after a note sent since goes below it, not into the pass above",
      [t for t, *_ in abot.sent[sent_before:]][-1], "🖥 Step 4 is not done — after the report")
for between, why in (("a line of no activity", "a line of no activity"),
                     ("the diff is large", "a warning while it runs")):
    act_feed("say", tagged("started", "local-review", "7", "13"))
    act_turn(abot)
    act_feed("warn" if "warning" in why else "say", between)
    act_turn(abot)
    act_feed("say", tagged("finished", "local-review", "7", "13"))
    act_turn(abot)
    check("%s below the start breaks it: the end goes on its own" % why,
          abot.sent[-1][0], "🔍 Local review finished: PR #7, round 13")
act_feed("say", tagged("started", "step", "code", "2"))
act_turn(abot)
abot.send("A question in the topic", thread=31)
sent_before = len(abot.sent)
act_feed("say", tagged("finished", "step", "code", "2"))
act_turn(abot)
check("so does a question",
      (len(abot.sent) - sent_before, abot.sent[-1][0]), (1, "💻 Step 2/7 development: session 2 finished"))
act_feed("say", tagged("finished", "local-review", "7", "11"))
act_turn(abot)
check("an end whose start was never sent goes as a message of its own",
      abot.sent[-1][0], "🔍 Local review finished: PR #7, round 11")
act_feed("say", tagged("started", "deploy", "preview"))
act_turn(abot)
deploy_id = 100 + len(abot.sent)
act_feed("alarm", tagged("failed", "deploy", "preview") + " · the log is in the terminal")
act_turn(abot)
check("an end that sounds is sent anew with its start, and the start goes",
      (abot.sent[-1][0], abot.sent[-1][2], abot.deletes[-1]),
      ("🚀 Deploy started: preview\n⚠️ 🚀 Deploy failed: preview · the log is in the terminal", False, deploy_id))
act_feed("say", tagged("started", "deploy", "preview"))
act_turn(abot)
abot.live = False
sent_before = len(abot.sent)
act_feed("say", tagged("finished", "deploy", "preview"))
act_turn(abot)
check("an edit that fails: the end goes as before, and closes it",
      (len(abot.sent) - sent_before, abot.sent[-1][0], "deploy preview" in activities.load(act_channel)["open"]),
      (1, "🚀 Deploy finished: preview", False))
abot.live = True
act_feed("say", tagged("started", "deploy", "preview"))
act_turn(abot)
os.remove(os.path.join(os.environ["KEEPAWAKE_TOPICS"], "31"))
sent_before = len(abot.sent)
act_feed("say", tagged("finished", "deploy", "preview"))
act_turn(abot)
check("with no record of the topic, an end is not joined", len(abot.sent) - sent_before, 1)
with open(os.path.join(act_channel, "notes", activities.RECORD_FILE), "w") as fh:
    fh.write('{"open": {"a": {"id": 1}, "b": {"id": 2, "text": "x", "at": %d, "sent": "x"}, '
             '"c": {"id": 4, "text": "z", "at": %d, "sent": NaN}}, "last": {"id": 3, "text": "y", "sent": true}}'
             % (time.time(), time.time()))
check("a record written wrong reads as none", activities.load(act_channel), {"open": {}, "last": {}})

# Whose a pid is: sclaude_args reads the exact words, so a checkout path
# with a space and a bash with options still name sclaude (asks_for_new,
# _is_sclaude); processes.alive takes a pid that came round to another
# user's process for ended, notices.pid_exists for alive.
from keepawake import processes  # noqa: E402
spaced = os.path.join(box, "My Projects", "bin")
os.makedirs(spaced)
with open(os.path.join(spaced, "sclaude"), "w") as fh:
    fh.write("sleep 30\n")
run = subprocess.Popen(["bash", "-e", os.path.join(spaced, "sclaude"), "new", "--issue", "4"])
try:
    for _ in range(50):
        if notices.sclaude_args(run.pid):
            break
        time.sleep(0.1)
    check("a sclaude run by bash with options, its path with a space, is sclaude",
          notices.sclaude_args(run.pid), [os.path.join(spaced, "sclaude"), "new", "--issue", "4"])
    check("and is asked for `sclaude new`", feature_topics.asks_for_new(run.pid), True)
finally:
    run.kill()
    run.wait()
sleeper = subprocess.Popen(["sleep", "30"])
check("another process is not sclaude", notices.sclaude_args(sleeper.pid), [])
sleeper.kill()
sleeper.wait()
check("nor a pid that is none", (notices.sclaude_args("x"), notices.sclaude_args(None)), ([], []))
# Only where pid 1 is another user's (launchd on macOS; not a rootless container).
if os.getuid() != 0 and (not os.path.exists("/proc/1") or os.stat("/proc/1").st_uid != os.getuid()):
    check("a recorded pid now another user's has ended for the process record",
          (processes.alive(1), notices.pid_exists(1)), (False, True))

# A feature's channel is removed whole when it ends, its notes with it.
notice("Review — PR #7, session 4")
check("notes do not keep an ended feature's channel", feature_topics.clear_channel(channel), True)

shutil.rmtree(box, ignore_errors=True)

finish()
