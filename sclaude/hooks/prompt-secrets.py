#!/usr/bin/env python3
#
# A key in what the person sends a session is stopped before it leaves the
# machine.
#
# The other hooks watch what a session does: the files it reads, the commands
# it runs. What the person types or pastes goes to the model as it is, and a
# pasted log or error carries whatever was in it: a key from the product's
# secrets file, a token in a URL, a private key. Once sent, it sits in the
# model's context and in the session's transcript, and taking it back means
# changing the key.
#
# So every prompt of a session sclaude opens is read here first (the hook
# claude_launch adds through `with_key_stop`, which finds it by this file's
# name), for two things:
#   - the product's keys, the ones its secrets file holds for sclaude
#     (`key_values` in product_secrets.py);
#   - the shapes of keys that announce themselves (KEY_SHAPES).
# On a hit the prompt is blocked: Claude Code erases it and shows the reason
# to the person alone, naming the variable or the kind of key, never the
# value. They take the key out and send again.
#
# The prompt sclaude itself launches the session with is never blocked: it
# carries the issue, review threads and logs, and a block would leave the step
# with nothing to do and nobody to see why. A hit in it is shown to the person
# as a warning, to change the key if it is real. claude_launch (pane.sh) exports its hash
# as SCLAUDE_PROMPT_SHA256 (`digest` in product_secrets.py, the same on both sides), and claude
# hands its environment to the hook. Its part past the argument limit, which
# the session reads from a file (`prompt_overflow`), is not seen here.
#
# A check that breaks lets the prompt through. This guards the person's own
# text, typed at their own terminal; a broken check that held it would leave
# them unable to say anything to their session, while the hooks that guard
# what the session does stay on.
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path

# Keys whose shape says what they are. A key with no prefix of its own (a
# Vercel or Supabase token) is found only when it is one of the product's
# keys; the file's other variables are not checked.
KEY_SHAPES = [
    ("an Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    ("an OpenAI API key", r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_-]{32,}"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    ("an AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("a Stripe secret key", r"\b[rs]k_live_[A-Za-z0-9]{20,}"),
    ("a Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("a Supabase access token", r"\bsbp_[a-f0-9]{40}\b"),
    ("a Telegram bot token", r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}"),
    ("a private key", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
]


def found(prompt, cwd):
    """What the prompt carries, named without its value: a list of phrases."""
    hits = [name for name, shape in KEY_SHAPES if re.search(shape, prompt)]
    try:
        import product_secrets
        from dev_login import main_root
        hits += ["the product's key %s" % var
                 for value, var in product_secrets.key_values(main_root(cwd)).items()
                 if value in prompt]
    except Exception:  # noqa: BLE001 — no file, or one that cannot be read: the shapes still count
        pass
    return hits


def main():
    try:
        payload = json.load(sys.stdin)
        prompt = str(payload.get("prompt") or "")
        try:
            from product_secrets import digest
            own = os.environ.get("SCLAUDE_PROMPT_SHA256") == digest(prompt)
        except Exception:  # noqa: BLE001 — the shapes still count
            own = False
        cwd = payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        hits = found(prompt, cwd)
    except Exception:  # noqa: BLE001 — see the head of the file
        return
    if hits and own:
        print(json.dumps({"systemMessage": (
            "sclaude's opening prompt holds %s, from what it gathered (the issue, a thread, a log). "
            "If it is a real key, change it." % "; ".join(hits))}))
    elif hits:
        print(json.dumps({"decision": "block", "reason": (
            "Not sent: the message holds %s. Once sent, a key stays in the session's context and "
            "transcript, and only changing the key takes it back. Take it out, or name the key by its "
            "variable, and send again." % "; ".join(hits))}))


if __name__ == "__main__":
    main()
