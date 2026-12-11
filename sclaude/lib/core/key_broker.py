#!/usr/bin/env python3
# The key broker: a session's way to its product's hosting and provider APIs,
# with the product's own keys (`secrets`, product_secrets.py), which the
# session never reads itself.
#
#   sclaude vercel [--write] <args…>
#   sclaude supabase [--write] <args…>
#
# Run outside a sclaude session — by the person, or by a session they opened
# by hand — the call runs with the weakest key that covers what it asks
# (`--write`, or a read), and nothing is refused.
#
# Inside one, the step decides (RIGHTS), never the session: the step is read
# from the environment sclaude started the session's claude with
# (SCLAUDE_STEP_KIND, claude_launch in pane.sh), which nothing the session runs
# can change. Then:
#
#   - A command on the broker's list (LISTED): the broker runs it with any key
#     the product has for the service, the weakest first; the key is never
#     handed over, since the session asks for this command and gets its output.
#     Its rights are those of the list, not of the key: one stronger than read
#     goes into the feature's history.
#   - A command that ships (SHIPS): refused. Deploying, rolling back and
#     applying migrations is the orchestrator's, as the step's hook already says.
#   - Any other command, which runs with its key in its environment (the key
#     handed over):
#       a read (no --write): a read key → handed over; none → refused to a step
#         without write rights; to one with them a stronger key is handed over,
#         with a warning, into the history and the friction log;
#       a write (--write): refused to a step without write rights; the weakest
#         write key otherwise.
#   A refusal goes into the friction log and the history too.
#
#   A key the product marks `"broker": false` is outside these rules: a
#   session's call runs with it as asked; shipping, the broker's own flags and
#   any Vercel command but a read are still refused.
#
#   On Vercel every command off the list is refused: they deploy or change the
#   project. Supabase commands on the local stack (LOCAL_FIRST, without
#   --linked) run as they are, without a key. A sclaude session whose step
#   cannot be read (UNKNOWN) only reads.
#
# A flag that picks the account or the target (OWN_FLAGS) is the broker's
# alone, and a session that passes one is refused. The command runs without a
# shell, in the session's directory — Vercel's in the main checkout, where the
# project's link lives, unless the session's own has one.
#
# A product whose keys are in a vault or its GitHub Actions (`secrets.via`,
# secret_ops.py) has no key here: through_vault sends a listed read through
# the seam, runs a local Supabase call as it is, and refuses the rest, noted
# as above, but for a key the vault hands over. The steps' rights stay here,
# on this side (vault/PLAN.md, G3).
#
# Until the session's sandbox keeps the secrets file from it (issue 18, phase
# 1), none of this stands against a deliberate attempt: the session can read
# the file. It keeps a misled or careless session from reaching for more
# than its step needs.

import datetime
import functools
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401  every folder of sclaude/lib on the path
import procinfo  # noqa: E402
import product_secrets  # noqa: E402
import secret_ops  # noqa: E402
import state_file  # noqa: E402

HOOKS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "hooks")
sys.path.insert(0, HOOKS)
import _friction  # noqa: E402

# What a step may do on a product's hosting. A step not named reads only, and
# so does a session of sclaude's whose step is not known.
UNKNOWN = "unknown"
RIGHTS = {"plan": "read", "pr": "read", "status": "read", "friction": "read",
          "code": "write", "review": "write"}

# The commands the broker runs with any key: they change nothing and print no
# secret's value. The reads the step's hook lets through (VERCEL_READS in
# forbidden-commands.py; tests/key-broker.py checks they agree). `logs` is
# among them: what an app prints into its runtime log is the app's to keep
# clean, and a session's plain `vercel logs` reads the same lines anyway.
LISTED = {
    "vercel": {("env", "ls"), ("inspect",), ("ls",), ("list",), ("whoami",), ("logs",),
               ("teams", "ls"), ("project", "ls"), ("projects", "ls"),
               ("project", "inspect"), ("projects", "inspect"),
               ("domains", "ls"), ("certs", "ls"), ("dns", "ls"),
               ("rollback", "status"), ("promote", "status"), ("crons", "ls")},
    "supabase": {("projects", "list"), ("branches", "list"), ("migration", "list"),
                 ("functions", "list"), ("inspect", "db")},
}
# Vercel: whatever is not on the list deploys or changes the project, which
# is the orchestrator's (the step's hook reads it so too). Supabase: what
# applies, undoes or rewrites migrations, deploys, or changes the remote
# project's settings.
SHIPS = {
    "supabase": {("db", "push"), ("migration", "up"), ("migration", "down"), ("db", "reset"),
                 ("migration", "repair"), ("migration", "squash"), ("config", "push"),
                 ("functions", "deploy"), ("functions", "delete"),
                 ("secrets", "set"), ("secrets", "unset"),
                 ("postgres-config", "update"), ("postgres-config", "delete"),
                 ("projects", "delete"), ("branches", "delete")},
}
# Supabase calls that work on the local stack unless told otherwise: without
# --linked they need no key and are no ship, and run as they are.
LOCAL_FIRST = {("migration", "up"), ("migration", "down"), ("db", "reset"), ("migration", "squash")}
OWN_FLAGS = {
    "vercel": {"--token", "-t", "--scope", "-S", "--team", "-T", "--cwd",
               "--local-config", "-A", "--global-config", "-Q"},
    "supabase": {"--project-ref", "--db-url", "--workdir", "--profile"},
}
# Options whose value is the next word, so that it is not read as a command.
VALUED = {
    "vercel": OWN_FLAGS["vercel"],
    "supabase": OWN_FLAGS["supabase"] | {"--output", "-o", "--schema", "-s"},
}

REFUSED = 3
SHIPS_REFUSAL = ("applying or rewriting migrations, deploying and changing the remote "
                 "project's settings are the orchestrator's")
VERCEL_REFUSAL = ("on Vercel a step reads only (ls, inspect, logs, env ls…): deploys and "
                  "changes to the project are the orchestrator's")


def say(text):
    print("sclaude %s" % text, file=sys.stderr)


def words_of(service, args):
    """The command's words, options and their values left out."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a in VALUED[service]:
            i += 2
            continue
        if not a.startswith("-"):
            out.append(a)
        i += 1
    return out


def own_flag(service, args):
    for a in args:
        if a.split("=", 1)[0] in OWN_FLAGS[service]:
            return a.split("=", 1)[0]
    return None


def matches(table, words):
    return tuple(words[:2]) in table or tuple(words[:1]) in table


def caller():
    """The step of the sclaude session this runs under, read from its claude's
    environment; None outside one. A session sclaude started (SCLAUDE_SESSION)
    whose step cannot be read — one launched with no step's hook, or a claude
    this cannot find — is UNKNOWN, which reads only: never the person's free
    hand by default."""
    pid = procinfo.ancestor_named("claude")
    env = dict(e.split("=", 1) for e in procinfo.environ_of(pid) if "=" in e) if pid else {}
    # The broker's own when claude's names none — its environment could not
    # be read, or it is no session of sclaude's: either way reads only.
    session = env.get("SCLAUDE_SESSION") or os.environ.get("SCLAUDE_SESSION")
    return env.get("SCLAUDE_STEP_KIND") or (UNKNOWN if session else None)


@functools.lru_cache(maxsize=None)
def tree():
    """The feature's tree the call is about: the session's project directory
    where it is set, else the repository the call runs in — Claude Code sets
    CLAUDE_PROJECT_DIR for hooks, not for the commands a session runs."""
    if os.environ.get("CLAUDE_PROJECT_DIR"):
        return os.environ["CLAUDE_PROJECT_DIR"]
    import subprocess
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    return top or os.getcwd()


def friction(step, command, reason):
    """Into the feature's friction log, which _friction finds from
    CLAUDE_PROJECT_DIR."""
    os.environ.setdefault("CLAUDE_PROJECT_DIR", tree())
    _friction.note(step or "?", "key-broker", command, reason)


def history(what, op, **extra):
    """A row in the feature's history, as history_add in state.sh writes it."""
    feature = os.path.join(tree(), ".sclaude", "local", "feature")
    if not os.path.isdir(feature):
        return
    row = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "what": what, "op": op}
    row.update({k: str(v) for k, v in extra.items() if v})
    # The two fields history_add adds to every row: the sclaude process
    # behind it, and the part of a feature built in parts it is about.
    if os.environ.get("SCLAUDE_RUN"):
        row["run"] = os.environ["SCLAUDE_RUN"]
    try:
        with open(os.path.join(feature, "state.json"), encoding="utf-8") as fh:
            row.update(state_file.part_about(json.load(fh)))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(feature, "history.jsonl"), "a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def weakest(keys, at_least="read"):
    floor = product_secrets.RIGHTS.index(at_least)
    fit = [k for k in keys if product_secrets.strength(k) >= floor]
    return min(fit, key=product_secrets.strength) if fit else None


def as_asked(keys, write):
    """The weakest key that covers what was asked, else the strongest."""
    return weakest(keys, "write" if write else "read") or (
        max(keys, key=product_secrets.strength) if keys else None)


def vercel_link(start):
    """The directory holding the Vercel project link for a command run from
    `start`: its own, or the main checkout's."""
    here = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(here, ".vercel", "project.json")):
            return here, None
        parent = os.path.dirname(here)
        if parent == here or os.path.exists(os.path.join(here, ".git")):
            break
        here = parent
    repo = os.environ.get("REPO") or ""
    link = os.path.join(repo, ".vercel", "project.json")
    if repo and os.path.isfile(link):
        try:
            with open(link) as fh:
                org = json.load(fh).get("orgId")
        except (OSError, ValueError):
            org = None
        return repo, org
    return os.getcwd(), None


def decide(service, args, write, step, keys):
    """(key or None, how, refusal or None, more) — how the call runs, by the
    rules at the top. `more` names a key stronger than the call asked for."""
    words = words_of(service, args)
    if step is None:
        return as_asked(keys, write), "person", None, None
    rights = RIGHTS.get(step, "read")
    simple = [k for k in keys if not k["broker"]]
    flag = own_flag(service, args)
    if flag:
        return None, "", "%s picks the account or the target, which is the broker's to set" % flag, None
    listed = matches(LISTED[service], words)
    # A project is inspected only by its name: with none, in a directory with
    # no link, the CLI offers to link it (VERCEL_INSPECT_PROJECT in
    # forbidden-commands.py, the same rule).
    if service == "vercel" and len(words) < 3 \
            and matches({("project", "inspect"), ("projects", "inspect")}, words):
        listed = False
    if service == "supabase" and matches(LOCAL_FIRST, words) \
            and "--linked" not in (a.split("=", 1)[0] for a in args):
        return None, "local", None, None
    if service == "vercel" and not listed:
        return None, "", VERCEL_REFUSAL, None
    if matches(SHIPS.get(service, set()), words):
        return None, "", SHIPS_REFUSAL, None
    if simple:
        # The product took this account out of the broker's rules: the call
        # runs as asked, with the weakest such key that covers it.
        return as_asked(simple, write), "simple", None, None
    if listed:
        key = weakest(keys)
        more = key["name"] if key and rights == "read" and key["rights"] != "read" else None
        return key, "listed", None, more
    if write and rights != "write":
        return None, "", "the %s step has no write rights on the product's hosting" % step, None
    if not keys:
        return None, "handed", None, None
    if write:
        return weakest(keys, "write"), "handed", None, None
    reader = [k for k in keys if k["rights"] == "read"]
    if reader:
        return reader[0], "handed", None, None
    if rights != "write":
        return None, "", ("no read-only %s key for a command off the broker's list, and the %s step "
                          "may not be given a stronger one" % (service, step)), None
    key = weakest(keys, "write")
    return key, "handed", None, key["name"]


def through_vault(repo, service, args, step):
    """A call for a product whose keys are in a vault or its workflow
    (`secrets.via`, secret_ops.py): there is no key here to hand a command.
    A listed read goes through the seam as the table's read (the trusted side
    picks the target and the key, and checks the flags again); a local
    Supabase call runs as it is; any other is refused and noted, as today's
    refusals are — but a command of a step with write rights for which the
    vault's policy hands a key over (a key named after the service, marked
    `handover`), which then runs with that key. Shipping stays refused: the
    orchestrator ships through the seam itself."""
    words = words_of(service, args)
    command = " ".join([service] + args)[:300]
    what = "key.%s" % service
    rights = "write" if step is None else RIGHTS.get(step, "read")
    listed = matches(LISTED[service], words)
    if service == "vercel" and len(words) < 3 \
            and matches({("project", "inspect"), ("projects", "inspect")}, words):
        listed = False
    flag = own_flag(service, args)
    refusal, env = None, None
    if flag:
        refusal = "%s picks the account or the target, which is the vault's to set" % flag
    elif service == "supabase" and matches(LOCAL_FIRST, words) \
            and "--linked" not in (a.split("=", 1)[0] for a in args):
        env = {}
    elif listed:
        import subprocess
        code, found, _ = secret_ops.run(repo, "%s-read" % service, ["--"] + list(args),
                                        stdin=subprocess.DEVNULL)
        if code == REFUSED and step is not None:
            why = "the vault refused it: %s" % (found.get("refused") or "no reason given")
            history(what, "refused", step=step, command=command, why=why)
            friction(step, command, why)
        return code
    elif service == "vercel":
        refusal = VERCEL_REFUSAL
    elif matches(SHIPS.get(service, set()), words):
        refusal = SHIPS_REFUSAL
    elif rights != "write":
        refusal = ("the %s step reads only, and off the vault's list of reads only a key the vault "
                   "hands over could run this" % step)
    else:
        env, why = secret_ops.handed_over(repo, service)
        if env is None:
            refusal = "not on the vault's list of reads, and the vault hands no key over for it (%s)" % why
        elif step is not None:
            history(what, "handed", step=step, key=service, command=command)
    if refusal:
        say("%s: refused — %s." % (service, refusal))
        if step is not None:
            history(what, "refused", step=step, command=command, why=refusal)
            friction(step, command, refusal)
        return REFUSED
    full = dict(os.environ)
    full.pop("SCLAUDE_STEP_KIND", None)
    full.update(env)
    try:
        os.execvpe(service, [service] + list(args), full)
    except OSError as e:
        say("%s: could not run it: %s" % (service, e.strerror))
        return 127


def main(argv):
    if not argv or argv[0] not in product_secrets.KEY_VARS:
        sys.exit("usage: key_broker.py vercel|supabase [--write] <args…>")
    service, rest = argv[0], argv[1:]
    write = "--write" in rest[:1]
    args = rest[1:] if write else rest
    step = caller()
    repo = os.environ.get("REPO") or "."
    if secret_ops.has_via(repo):
        return through_vault(repo, service, args, step)
    try:
        keys = product_secrets.load(repo)[2]
    except product_secrets.Unreadable as e:
        say("%s: %s — the machine's own login is used." % (service, e))
        keys = []
    all_keys = [k for k in keys if k["service"] == service]
    usable = all_keys if step is None else [k for k in all_keys if k["sessions"]]
    key, how, refusal, more = decide(service, args, write, step, usable)
    command = " ".join([service] + args)[:300]
    what = "key.%s" % service
    if refusal is None and how not in ("person", "local") and all_keys and key is None:
        refusal = "the product's secrets hold no %s key a session may use" % service
    if refusal:
        say("%s: refused — %s." % (service, refusal))
        history(what, "refused", step=step, command=command, why=refusal)
        friction(step, command, refusal)
        return REFUSED
    if more:
        history(what, "stronger", step=step, key=more, command=command, how=how)
        if how == "handed":
            say("%s: warning — no read-only key; handed %s, which can write." % (service, more))
            friction(step, command, "more rights than asked: %s, a write key, handed over for a read — "
                     "the product has no read-only %s key" % (more, service))
    elif how == "handed" and key:
        history(what, "handed", step=step, key=key["name"], command=command)

    env = dict(os.environ)
    for k in keys:
        env.pop(k["var"], None)
        env.pop(k["as"], None)
    if key:
        env[key["as"]] = key["value"]
    env.pop("SCLAUDE_STEP_KIND", None)
    cwd, org = os.getcwd(), None
    call = [service] + args
    if service == "vercel":
        cwd, org = vercel_link(os.getcwd())
        if org and key:
            call += ["--scope", org]
    try:
        os.chdir(cwd)
        os.execvpe(service, call, env)
    except OSError as e:
        say("%s: could not run it: %s" % (service, e.strerror))
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
