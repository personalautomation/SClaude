#!/usr/bin/env python3
#
# Messages from sclaude that ask nothing: where a feature's review stands
# after each round. sclaude lays each in notes/ of the feature's channel
# (ask_notice in sclaude/lib/core/io.sh); the bot sends them to the feature's
# topic in the order they came, each as a message of its own — the topic
# keeps them all, nothing is edited — and deletes the file once sent.
#
# A module of its own, with what it needs from the bot passed in: the bot's
# file is long, and edited by more than one line of work at a time.
import glob
import html
import json
import os
import re
import time

from keepawake import cycle_table

NOTES_DIR = "notes"
# A note the bot could not send for this long is dropped: a status from a
# day ago says nothing true.
NOTE_KEEP = 24 * 3600
# Telegram's limit on a message, with room for the markup.
NOTE_MAX = 3800


def read_json(path):
    """A record kept beside the notes, {} when it is missing, unreadable or
    not an object."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_whole(path, data):
    """The bot's record written whole or not at all, compact, in a directory
    that is there; an OSError is the caller's."""
    from keepawake import project_config  # here: it imports topics, which imports this
    project_config.sclaude_module("state_file").write(path, data, indent=None)


def write_json(path, data):
    """The record written whole or not at all; a failure is the next turn's."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_whole(path, data)
    except OSError:
        pass


def pid_exists(pid):
    """Whether a process has the pid, another user's counting too (EPERM);
    processes.alive takes only this user's."""
    try:
        os.kill(int(pid), 0)
        return True
    except (ValueError, TypeError, ProcessLookupError):
        return False
    except PermissionError:
        return True


def sclaude_args(pid):
    """The words of pid's command line when it runs sclaude, past a bash or
    sh (and its options) that runs the script; [] for any other process, or
    none. Read exactly (procinfo's argv_of), so a path with a space stays
    one word. A note a killed run left behind outlives it, and its pid may
    be another process's by now (after a reboot, or when pids come round)."""
    from keepawake import project_config
    try:
        args = project_config.sclaude_module("procinfo").argv_of(int(pid))
    except (ValueError, TypeError):
        return []
    while args and not args[-1]:
        args = args[:-1]
    if args and os.path.basename(args[0]) in ("bash", "sh"):
        args = args[1:]
        while args and args[0].startswith("-"):
            args = args[1:]
    return args if args and os.path.basename(args[0]) == "sclaude" else []


def pending(channel):
    """The notes waiting in a channel, oldest first."""
    found = glob.glob(os.path.join(glob.escape(channel), NOTES_DIR, "*.txt"))
    return sorted(found, key=lambda path: (os.path.getmtime(path), path))


def clip(text, room):
    """text escaped for HTML, cut to room characters of the escaped form —
    never through an entity — with "…" where it was cut; "" when nothing
    fits."""
    out, used = [], 0
    for i, ch in enumerate(text):
        piece = html.escape(ch)
        if used + len(piece) > room - (1 if i < len(text) - 1 else 0):
            return "".join(out) + "…" if out else ""
        out.append(piece)
        used += len(piece)
    return "".join(out)


def text_of(path):
    """A note as a message: its first line in bold, as a title; "" for an
    empty one, which Telegram would refuse every turn."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        body = fh.read().strip()
    if not body:
        return ""
    title, _, rest = body.partition("\n")
    title = clip(title, NOTE_MAX // 4)
    return "<b>%s</b>%s" % (title, "\n" + clip(rest, NOTE_MAX - len(title)) if rest else "")


# What sclaude printed about the feature (ask_feed in sclaude/lib/core/io.sh):
# a line each, "<time>\t<level>\t<pid>\t<text>". The bot takes the file
# whole by renaming it — the next line printed starts a new one — and sends
# what gathered as one message a turn, shorter than the terminal: headlines,
# warnings and alarms, not the indented detail under them, and not the lines
# an open question already shows.
FEED_FILE = "feed.tsv"
# The most lines one message carries; the rest are counted.
FEED_MAX_LINES = 12
# Lines that matter to someone away from the laptop.
FEED_LOUD = ("warn", "alarm")
# What sounds: those, and "ring" — a line that needs the person without being
# a warning, such as a regression's failure that bin/sclaude-notify puts here
# (its own sound), which is not marked ⚠️.
FEED_SOUND = FEED_LOUD + ("ring",)
# How long lines that could not be sent are put back before they are let go.
FEED_KEEP = 3600
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# The icons sclaude's phase_line opens every session's start and end with
# (phase_icon in sclaude/lib/core/steps.sh): a line that opens with one names its
# kind, and the message then opens with that icon rather than the laptop's.
# These and no others — a "✓ passed" or a "⚠ careful" of sclaude's own is
# still the laptop's.
PHASE_ICONS = cycle_table.steps.icons()
OWN_ICON = re.compile("^(?:%s) " % "|".join(re.escape(i) for i in PHASE_ICONS))
# The first five are the steps' own sessions, whose step's ✅ belongs with them.
STEP_ICONS = PHASE_ICONS[:5]


# What ask_feed (sclaude/lib/core/io.sh) writes in place of a line break, a
# feed line being one line of the file. Turned back into a break as the
# message is made (unfold), never as the file is read: a line put back for
# the next turn is written to the file again.
FEED_BREAK = " \u23ce "


def unfold(text):
    """A feed line as the phone shows it: its breaks back where they were."""
    return text.replace(FEED_BREAK, "\n")


def take_feed(channel, now=None):
    """The lines gathered since the last turn, [(level, pid, text, time,
    tag)], the file taken for good. The tag is the activity's (ask_feed in
    sclaude/lib/core/io.sh, keepawake/activities.py); a line written before
    sclaude kept one has none."""
    now = time.time() if now is None else now
    path = os.path.join(channel, NOTES_DIR, FEED_FILE)
    taken = "%s.%d" % (path, os.getpid())
    try:
        os.rename(path, taken)
    except OSError:
        return []
    out = []
    try:
        with open(taken, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) not in (4, 5):
                    continue
                at = int(parts[0]) if parts[0].isdigit() else 0
                # Put back turn after turn and still not sent: let go.
                if at and now - at > FEED_KEEP:
                    continue
                out.append((parts[1], parts[2], ANSI.sub("", parts[3]), at or int(now),
                            parts[4] if len(parts) == 5 else ""))
    finally:
        try:
            os.remove(taken)
        except OSError:
            pass
    return out


def put_back(channel, lines):
    """Lines taken but not sent, written back for the next turn: after any
    printed since, which a turn or two of disorder costs less than losing."""
    path = os.path.join(channel, NOTES_DIR, FEED_FILE)
    try:
        with open(path, "a", encoding="utf-8") as fh:
            for level, pid, text, at, tag in lines:
                fh.write("%d\t%s\t%s\t%s\t%s\n" % (at, level, pid, text, tag))
    except OSError:
        pass


# A step's lines and the next one's are not one message: a line closing a
# step ("✅ Step 1/7 done") ends the message, and one opening a session or a
# run ("... started", "... resumed") begins a new one once the message holds
# another's phase line already. What stands between — a warning printed while
# the next step is set up — goes with the start it leads to; but not a line
# sclaude tagged as another activity's (activities.py), which goes to that
# activity's message, and the start leads its own.
OPENS = re.compile(r"\b(started|resumed)\b")
CLOSES = "✅ "


def tag_of(line):
    """(role, key) of a feed line's activity tag (ask_feed in
    sclaude/lib/core/io.sh): role o (opens), c (closes) or t (a tail, whose
    key is the kind it follows), or ("", "") for a line of none."""
    role, _, key = (line[4] if len(line) > 4 else "").partition(":")
    return (role, key) if role in ("o", "c", "t") else ("", "")


def kind(key):
    """An activity's kind, its key's first word: what a tail names."""
    return key.split(" ")[0]


def _parted(first, line, prev):
    """Whether line starts a new group after a group that begins with first,
    by the activity tags (activities.py), so that an activity's end and its
    tail are a group of their own, to be edited into its start: an end after
    lines of none or another activity's end; a line of none after an end or
    a tail; a tail but after another tail or the end of an activity of its
    kind just before it (prev). Not a start after lines of none — what is
    printed while the next step is set up goes with it; and a group a start
    leads keeps its lines of none, as before, giving up only another
    activity's end."""
    (role_a, key_a), (role_b, key_b), (role_p, key_p) = tag_of(first), tag_of(line), tag_of(prev)
    if role_b == "t":
        return not (role_p == "t" or role_p == "c" and kind(key_p) == key_b)
    if role_a == "o":
        return role_b == "c" and key_b != key_a
    if role_b == "o":
        return role_a != ""
    if role_a == "t":
        return True
    if role_a == "c" and role_b == "c":
        return key_a != key_b
    return bool(role_a) != bool(role_b)


def feed_groups(lines):
    """The gathered lines cut where one step's account ends and another's
    begins, oldest first: [[line, ...], ...]."""
    groups, current, lead = [], [], None
    for line in lines:
        text = ANSI.sub("", line[2] or "").strip()
        own = OWN_ICON.match(text)
        # A step's ✅ comes after the friction review of its last session:
        # it is not that review's end, and goes on its own.
        if lead and (own and OPENS.search(text)
                     or text.startswith(CLOSES) and lead not in STEP_ICONS):
            groups.append(current)
            current, lead = [], None
        # And where what a line belongs to changes (_parted): each
        # activity's lines go to its message (activities.py), the others as
        # before, never edited in with them.
        elif current and _parted(current[0], line, current[-1]):
            groups.append(current)
            current, lead = [], None
        current.append(line)
        lead = lead or (own and own.group(0).strip())
        if text.startswith(CLOSES):
            groups.append(current)
            current, lead = [], None
    if current:
        groups.append(current)
    return groups


def headline(level, text):
    """Whether a printed line goes to the phone: a headline or a warning, not
    the indented detail under a headline. The one test for both the plain
    message and a process's widget (processes.kept), so the two cannot
    disagree. sclaude keeps what the phone must hear off an indent."""
    return bool(text.strip()) and not (text[:1].isspace() and level not in FEED_SOUND)


def said_in(text, other):
    """Whether other carries text whole, not cutting a word at either end."""
    return bool(re.search(r"(?<!\w)%s(?!\w)" % re.escape(text), other))


def loudness(level):
    """How loud a line is, as feed_message weighs one against another: a
    warning (⚠️ and a sound) over a line that only sounds, over a quiet one."""
    return 2 if level in FEED_LOUD else 1 if level in FEED_SOUND else 0


def feed_message(lines, shown=""):
    """The message for the gathered lines, and whether it should sound: (text,
    loud), or ("", False) when nothing is worth a message."""
    # Lines of what the question shows, matched from their start: a short
    # headline ("Done") is not shown just because those letters are somewhere
    # in the context.
    shown = {ANSI.sub("", ln).strip() for ln in (shown or "").splitlines()} - {""}
    kept = []
    for level, _pid, text, *_ in lines:
        # Indented lines are the detail under a headline; a line an open
        # question carries is already on the phone.
        if not headline(level, text):
            continue
        # The prompt is a line of its own that ends in its form ("[y/n]"):
        # the printed question is the start of that line.
        if any(ln == text.strip() or ln.startswith(text.strip() + " ") for ln in shown):
            continue
        kept.append((level, text.strip()))
    # A line another line of the message already says — the same line
    # printed twice, or a short one a longer one carries whole, by whole
    # words ("line 1" is not in "line 10") — goes, when that line is at least
    # as loud: a warning inside a plain line stays, or the message would go
    # quiet. Of two alike the loudest stays, the first of equals.
    def drowned(i, level, text):
        for j, (other_level, other) in enumerate(kept):
            if j == i or not said_in(text, other):
                continue
            if loudness(other_level) > loudness(level):
                return True
            if loudness(other_level) == loudness(level) and (text != other or j < i):
                return True
        return False
    kept = [(level, text) for i, (level, text) in enumerate(kept)
            if not drowned(i, level, text)]
    if not kept:
        return "", False
    # Cut by whole lines, each escaped within what is left: a cut through
    # "&amp;" or "<i>" is markup Telegram refuses, and the batch is gone.
    body, room = [], NOTE_MAX - 40
    for level, text in kept[:FEED_MAX_LINES]:
        line = clip(("⚠️ " if level in FEED_LOUD else "") + text, room)
        if not line:
            break
        body.append(unfold(line))
        room -= len(line) + 1
    if len(kept) > len(body):
        body.append("<i>… %d more</i>" % (len(kept) - len(body)))
    # A message that opens with a phase line is about that phase — the batch
    # is cut so (feed_groups) — and leads with its icon, not the laptop's.
    head = "" if OWN_ICON.match(kept[0][1]) else "🖥 "
    return head + "\n".join(body), any(level in FEED_SOUND for level, _ in kept)


def check(bot, channels, topic, log, now=None, at_terminal=None, shown=None, lost=None,
          keys=None, procs=None, acts=None):
    """Send every waiting note. channels: [(name, slug, directory)] of the
    features; topic(name, slug): the feature's topic, 0 for the main chat
    (no topics there), None for none yet — the notes then wait.
    at_terminal(pid): whether the person sits at the terminal that printed —
    then nothing sounds; shown(channel): the text an open question carries;
    lost(name, slug): called when a send failed — a topic deleted by hand is
    made again there, and what waits goes to the new one. keys: the review's
    buttons (review_keys.py) — a message that a review pass or fix session
    started carries them, and the next phase line takes them off. procs: a
    running process as a widget (processes.py) — its lines go into it.
    acts: an activity's end edited into the message that opened it
    (activities.py), while no widgets take it."""
    now = time.time() if now is None else now
    for name, slug, channel in channels:
        # Only to the feature's topic. The feed mirrors the terminal, and in
        # the main chat it would mix every feature's lines; the terminal still
        # has them. No topic yet (None): the lines wait for it. No topic to
        # be had (0) — no topics in the chat, or a refusal holding the chat or
        # this feature: they are let go.
        thread = None
        if os.path.exists(os.path.join(channel, NOTES_DIR, FEED_FILE)):
            thread = topic(name, slug)
        lines = take_feed(channel, now) if thread is not None else []
        context = shown(channel) if shown and lines else ""
        groups = feed_groups(lines) if lines else []
        kept_back = False
        for i, group in enumerate(groups):
            text, loud = feed_message(group, context)
            if not (text and thread):
                continue
            pids = {line[1] for line in group}
            if loud and at_terminal and any(at_terminal(pid) for pid in pids):
                loud = False
            # A phase line means what had the buttons is over, whatever this
            # message is about.
            if keys and keys.has_phase(group):
                keys.drop(bot, channel)
            keyboard = keys.buttons_for(group) if keys else None
            sent = procs.take(bot, channel, group, thread, loud, keyboard, keys, context) if procs else None
            # Edited into its start (activities.py), or None: sent as before.
            joined = None
            if sent is None and acts and not (procs and procs.widgets.enabled()):
                joined = acts.take(bot, channel, group, text, loud, thread, now)
                if joined is not None:
                    sent = joined
            if sent is None:
                sent = bot.send(text, keyboard=keyboard, quiet=not loud, thread=thread)
                if acts and sent:
                    acts.sent(channel, group, text, sent, now)
            # -1: the group had nothing left to say, and nothing carries it.
            # Edited into its start, it is no start of its own to hold keys.
            if sent and sent > 0 and keys and joined is None:
                keys.sent(channel, group, sent)
            if not sent:
                # The network: back to the file, this group and the rest,
                # for the next turn.
                put_back(channel, [line for g in groups[i:] for line in g])
                kept_back = True
                log.warning("the feed of %s/%s waits: not sent", name, slug)
                if lost:
                    lost(name, slug)
                break
        # Not after lines put back: a closing line among them would be split
        # from its process's account by a sweep that ends it first.
        if procs and not kept_back:
            procs.sweep(bot, channel)
        notes = pending(channel)
        if not notes:
            continue
        thread = None
        for path in notes:
            try:
                text = text_of(path)
                if not text or now - os.path.getmtime(path) > NOTE_KEEP:
                    os.remove(path)
                    continue
                if thread is None:
                    thread = topic(name, slug)
                    if thread is None:
                        # No topic yet, or the feature is going: the notes
                        # wait, and go with its channel if it ends.
                        break
                if not bot.send(text, quiet=True, thread=thread):
                    # The network, or a topic gone: the rest wait for the
                    # next turn, in order.
                    if lost:
                        lost(name, slug)
                    break
                os.remove(path)
            except OSError as exc:
                log.warning("the note %s of %s/%s: %s", os.path.basename(path), name, slug, exc)
