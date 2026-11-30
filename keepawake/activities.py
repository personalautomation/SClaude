#!/usr/bin/env python3
#
# An activity's start and end in one message. sclaude tags every phase line
# with the activity it is about (phase_tag in sclaude/lib/core/steps.sh) — a
# review pass, a session, a regression, a deploy: its kind and arguments —
# and whether the line opens it or closes it; the review's verdict on a round
# says it is the tail of the local review pass that closed before it
# (ask_feed in sclaude/lib/core/io.sh). The bot keeps the message each open
# activity started in, and edits its end into it rather than sending another:
# "Local review started" and "Local review finished" become one message, the
# start's.
#
# By the tag alone, never by the words: two lines are one activity only when
# sclaude said so. A line with no tag, or an end whose start this channel
# never sent, goes as a message of its own, as before.
#
# Only while the start is still the topic's last message (the person's
# decision: other messages about the activity join it, any other breaks it —
# and what an activity prints while it runs carries no tag, so it breaks it
# too). A question, a report, a warning, the person's reply — anything sent
# there since — and the end goes as a message of its own, as before, never
# edited into a message above something else, where it would go unseen.
#
# An edit makes no sound. An end that should sound — a regression red, a
# deploy failed — is sent anew with the start above it, and the start is
# deleted: still one message, and the phone still rings.
#
# A module of its own, handed to notices.check (acts), as review_keys is.
import json
import math
import os
import time

from keepawake import notices
from keepawake.notices import kind, tag_of
from keepawake.state import topic_ledger

# The record, in the channel's notes/: the open activities by key, and the
# activity the last one closed, which a tail may join.
#
#   {"id": the message carrying it, "text": that message's text,
#    "at": its start, "sent": when "id" was sent}
RECORD_FILE = "activities.json"
# An activity open this long is let go: a step's session may wait out a
# weekend, but not a week.
KEEP = 7 * 24 * 3600
# Telegram refuses a bot the delete of its own message after 48 hours: a
# start older than this is not replaced by a loud end, which would leave it
# beside its copy. The end then goes on its own, with its sound.
DELETE_AGE = 46 * 3600


def _path(channel):
    return os.path.join(channel, notices.NOTES_DIR, RECORD_FILE)


def load(channel, now=None):
    now = time.time() if now is None else now
    try:
        with open(_path(channel), encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        rec = {}
    if not isinstance(rec, dict):
        rec = {}
    def whole(v):
        return (isinstance(v, dict) and type(v.get("id")) is int and isinstance(v.get("text"), str)
                and all(type(v.get(k) or 0) in (int, float) and math.isfinite(v.get(k) or 0)
                        for k in ("at", "sent"))
                and isinstance(v.get("key") or "", str))
    acts = rec.get("open") if isinstance(rec.get("open"), dict) else {}
    rec["open"] = {k: v for k, v in acts.items() if whole(v) and now - (v.get("at") or 0) < KEEP}
    # A record written wrong is read as none: a KeyError here would lose the
    # turn's lines, already taken from the feed.
    if not whole(rec.get("last")):
        rec["last"] = {}
    return rec


def save(channel, rec):
    path = _path(channel)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as fh:
            json.dump(rec, fh, ensure_ascii=False)
        os.replace(path + ".new", path)
    except OSError:
        pass


def last_message(thread, msg):
    """Whether msg is still the topic's last message: nothing the bot,
    sclaude-notify or the person sent there since (the topic's record,
    topic_ledger)."""
    try:
        with open(topic_ledger(thread), encoding="utf-8") as fh:
            ids = [int(x) for x in fh.read().split() if x.isdigit()]
    except (OSError, ValueError, TypeError):
        ids = []
    # No record (a write that failed): not known, so not joined.
    return bool(ids) and msg >= max(ids)


def target(rec, tags):
    """(key, entry) of the activity a group ends, by its lines' tags, or
    (None, None) for a message of its own. By its first line — a group the
    bot cuts begins with what it is about (notices.feed_groups) — and never
    a group that opens an activity or ends two."""
    if any(r == "o" for r, _ in tags):
        return None, None
    role, key = tags[0]
    if role == "c":
        if any(r == "c" and k != key for r, k in tags):
            return None, None
        entry = rec["open"].get(key)
        return (key, entry) if entry else (None, None)
    if role == "t":
        last = rec.get("last") or {}
        if last.get("id") and kind(last.get("key") or "") == key and not any(r == "c" for r, _ in tags):
            return last.get("key"), last
    return None, None


def take(bot, channel, group, text, loud, thread, now=None):
    """The group into the message of the activity it ends: the id of the
    message that now carries it, 0 when the network kept it, or None for
    notices to send it as before."""
    tags = [tag_of(x) for x in group]
    if not group or not any(r for r, _ in tags):
        return None
    now = time.time() if now is None else now
    rec = load(channel, now)
    key, entry = target(rec, tags)
    if not entry or not last_message(thread, entry["id"]):
        return None
    # The laptop's icon goes: the line is the activity's.
    whole = entry["text"] + "\n" + (text[len("🖥 "):] if text.startswith("🖥 ") else text)
    if len(whole) > notices.NOTE_MAX:
        return None
    if loud:
        if now - (entry.get("sent") or now) > DELETE_AGE:
            return None
        msg = bot.send(whole, quiet=False, thread=thread)
        if not msg:
            return 0
        bot.delete(entry["id"])
    else:
        # The review's buttons on the start come off with the end (notices
        # drops them on any phase line); the edit carries none.
        if not bot.edit(entry["id"], whole):
            # Deleted by hand, no longer to be edited, or the network: the end
            # goes as before, its send closing the record (sent) — twice in
            # the topic if the edit was applied unanswered, by the person's
            # decision, rather than holding the feed back to retry.
            return None
        msg = entry["id"]
    rec["open"].pop(key, None)
    rec["last"] = dict(entry, id=msg, text=whole, key=key, sent=now if loud else entry.get("sent") or now)
    save(channel, rec)
    return msg


def sent(channel, group, text, msg, now=None):
    """A group the feed sent as a message of its own: one that opens an
    activity is remembered as its message, one that closes it as the
    message a tail may join."""
    if not msg or msg < 0:
        return
    # In order: the group's last start left open, or the last end in it.
    opened = closed = ""
    for role, key in map(tag_of, group):
        if role == "o":
            opened = key
        elif role == "c":
            opened, closed = ("" if key == opened else opened), key
    if not (opened or closed):
        return
    now = time.time() if now is None else now
    rec = load(channel, now)
    entry = {"id": msg, "text": text, "at": now, "sent": now}
    if opened:
        rec["open"][opened] = entry
    else:
        rec["open"].pop(closed, None)
        rec["last"] = dict(entry, key=closed)
    save(channel, rec)
