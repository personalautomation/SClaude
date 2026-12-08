#!/usr/bin/env python3
#
# The bans of steps 2-4 that --disallowed-tools cannot express.
#
# Most of the bans live as a flag: `Bash(vercel:*)` and the like are read
# straight from sclaude's command line, and that is enough. Only what the flag
# breaks on ends up here — verified live, not from the documentation:
#
#   * "push is allowed, but not to main" — the product's main; sclaude's own
#     checkout is never pushed, see OWN_CHECKOUT. A rule with a `*` in the middle —
#     `Bash(git push * main)` — does not fire at all, and `git push` cannot be
#     banned outright: step 2 pushes the branch, step 4 pushes review fixes. So
#     the arguments have to be parsed, and that is a hook's work.
#
#   * `--force` and `--no-verify` — the same arguments of the same command.
#
#   * The form with a path. `Bash(gh pr merge:*)` lets `/usr/bin/gh pr merge`
#     through; here the command's name is compared by basename, and a path does
#     not help. The flag and the hook therefore overlap deliberately: the flag
#     closes the direct form and is visible to the human, the hook closes the
#     way around.
#
#   * `supabase db push`. The ban on it depends not on the command but on which
#     environment the tree is looking at — a flag does not express that at all.
#     More at DB_PUSH below.
#
#   * `vercel`. The ban depends on the subcommand: deploying is the human's
#     step, while `vercel env ls` reads a value and changes nothing. A flag bans
#     the name or nothing, so it banned the read too — and a fixing session lost
#     its investigation to that. More at VERCEL_READS below.
#
#   * A package runner. `npx vercel --prod` and `bunx vercel --prod` are that
#     same deploy, and `Bash(npx vercel:*)` matched neither the runner's flags
#     (`npx -y vercel`) nor a version in the name (`vercel@59.17.0`) nor an
#     assignment before it. Stripped in _shell.strip_runners.
#
# A double space does not trouble the flag — it catches `gh  pr view`, verified.
# That is not the hole to plug here.
#
# The parsing is the same as in no-code-in-planning.py, and now literally the
# same: `_shell.tokenize` cuts the string. While the parsing was copied, the
# hooks could diverge silently — and they did: a `;` without spaces stayed a
# separator in words only, and `echo hi;gh pr merge` went past the ban.
import functools
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
# First, so that a module failing to load, or anything raising later, refuses
# the call rather than letting it run (_failsafe.py). And that one failing to
# load refuses too, by hand: nothing else is there to.
try:
    import _failsafe  # noqa: E402
except Exception as _exc:  # noqa: BLE001
    print('{"hookSpecificOutput": {"hookEventName": "PreToolUse", '
          '"permissionDecision": "deny", "permissionDecisionReason": '
          '"sclaude\'s hook safety net (_failsafe.py) could not load, so this call is '
          'refused.  Tell the human and stop \u2014 the next move is theirs."}}')
    sys.exit(0)
_failsafe.install("ban check (forbidden-commands.py)")
from _friction import heard, note  # noqa: E402
from _shell import (GIT_VALUED, REDIRECTION, SEPARATORS, call_form, closing_at, inner_command,  # noqa: E402
                    redirect_targets, strip_heads, strip_keywords, strip_redirections, strip_runners,
                    readable, scan, strip_wrappers,
                    substitutions, tokenize, ungroup)
import policy as policy_lib  # noqa: E402 — sclaude/lib/improve/policy.py
import envs as envs_lib  # noqa: E402 — sclaude/lib/core/envs.py

# The branch that must not be pushed to: it moves only by merging a PR.
PROTECTED = "main"

# The commands banned by prefix come from the session's policy: sclaude's
# presets, the product's team rules and the person's own (sclaude/lib/improve/policy.py).
# The flag catches their direct form; this hook catches the form with a path or
# behind a wrapper. The rules below that need more than a prefix are code, and
# the policy says which of them are on.
POLICY = {"deny": [], "allow": [], "rules": [], "lifted": []}


def rule_on(name, words=None):
    """Whether a rule of an integration applies to this call.

    A team's `allow` lifts an integration's rule for the commands it names.
    """
    if name not in POLICY.get("rules", []):
        return False
    if words and any(tuple(words[:len(l)]) == tuple(l) for l in POLICY.get("lifted", [])):
        return False
    return True


# `supabase db push` is the only ban that depends not on the command but on
# where it will go. It used to stand in the table above, unconditionally, and
# that caught real trouble exactly one time in two: the first refusal fell on an
# environment set to prod and was to the point; the second came after the tree
# had been switched to dev and confirmed as dev, and said "this is the same
# prod" about a command that was going to dev. The project had no other way to
# apply a migration to dev, and its own docs named `supabase db push` as the
# one. The ban closed a documented path without offering a replacement, and
# the step applied the migration around the CLI, writing the migration history
# by hand — exactly the class of "something got into the database by another
# route" that a project's migration checks are written against.
DB_PUSH = (("npx", "supabase", "db", "push"), ("supabase", "db", "push"))

DB_PUSH_REASON = ("this environment is protected (or could not be identified) — "
                  "applying or undoing a migration here bypasses the project's own way "
                  "of doing it; a push meant for the local stack says so with --local")

# `vercel` is the one ban that depends on the subcommand, which is why it is a
# function below rather than a line in the table above.
#
# It used to stand there unconditionally, and the flag banned the name as well.
# That refused `vercel env ls preview` — a read that deploys nothing — to a
# session repairing a red preview regression: it needed a Preview variable's
# value to tell "the deployment points at another bucket" from "the keys no
# longer open this one". It gave up, and the human ran the command by hand while
# the feature stood. Reading the environment is exactly how a deployed stage's
# failure is told apart from the branch's, and it is the one thing a fixing
# session cannot get from the worktree.
#
# An allowlist rather than a list of banned subcommands: whatever Vercel adds
# next is a deploy until somebody says otherwise. A bare `vercel`, and `vercel`
# with flags alone, is a deploy — that is the CLI's default — so it needs no
# entry here and falls through to the ban.
# `rollback status` is a read like the rest: it answers whether a rollback is
# in flight and moves nothing. A session looking at a red production regression
# has a real reason to ask — the same class of read as `vercel env ls preview`,
# which this list was widened for once already. The lookup below tries the
# two-word prefix before the one-word one, so it matches ahead of a bare
# `rollback`, which stays banned. `crons ls` lists a project's cron jobs
# and their schedule, and changes nothing.
# `project inspect` shows a project's settings (its framework, build command,
# root directory, Node version) and changes nothing: a session asking why a
# deploy failed before any deployment existed has nothing else to look at.
# Only with a project's name: with none it inspects the directory's linked
# project, and in a tree with no link the CLI offers to link it, which `--yes`
# accepts — a `.vercel/` written, a project perhaps created. A named project
# is inspected directly, with no prompt. `project add` and `project rm` stay banned.
VERCEL_READS = {
    ("env", "ls"), ("inspect",), ("ls",), ("list",), ("logs",),
    ("whoami",), ("teams", "ls"), ("project", "ls"), ("projects", "ls"),
    ("project", "inspect"), ("projects", "inspect"),
    ("domains", "ls"), ("certs", "ls"), ("dns", "ls"),
    ("rollback", "status"), ("promote", "status"), ("crons", "ls"),
}
# Reads only when they name the project (above).
VERCEL_INSPECT_PROJECT = (("project", "inspect"), ("projects", "inspect"))
# The global options that take a value, which is never a subcommand's name:
# `vercel --cwd ls --prod` deploys the directory ls to production.
VERCEL_VALUED = ("--cwd", "--scope", "-S", "--token", "-t", "--team", "-T",
                 "--local-config", "-A", "--global-config", "-Q")
# The global options that take no value.
VERCEL_GLOBAL_FLAGS = ("--debug", "-d", "--no-color", "--help", "-h", "--version", "-v")
# Options that make the CLI print its help or its version and stop, before any
# subcommand runs: `vercel --help` and `vercel deploy --help` deploy nothing.
# Not `-v`, which a subcommand may read as something else.
VERCEL_HELP = ("--help", "-h", "--version")
# A subcommand whose whole work is reading: nothing after it can make it write.
# Others name a group (projects, env), and a write follows them.
VERCEL_ONE_WORD = (("inspect",), ("ls",), ("list",), ("logs",), ("whoami",))

VERCEL_REASON = ("deploying is the human's step; the orchestrator offers "
                 "preview itself, from the main repository, where the project "
                 "link lives. Rolling production back is the orchestrator's "
                 "too — from the red-prod path or `sclaude rollback`, where "
                 "the deployment to go back to is on record and the branch's "
                 "migrations are classified first. Reading is allowed: env ls, "
                 "inspect, ls, logs, rollback status, project inspect <name>")


def vercel_refuses(words, raw=None):
    """The reason this `vercel` call is banned, or None.

    `raw` is the same call with its words uncut: cut to their last path part,
    `vercel ./ls --prod`, a deploy of the directory ls, read as `vercel ls`.
    """
    if not words or words[0] != "vercel" or not rule_on("vercel-deploy", words):
        return None
    if raw:
        words = words[:1] + list(raw[1:])
    # The subcommand is the first word that is not a flag. `--scope my-team`
    # and `--token x` carry a value, but a value is never a subcommand's name
    # here: a read is named by its own first word, so the longest prefix that
    # matches the allowlist decides.
    rest, i = [], 1
    while i < len(words):
        w = words[i]
        if w in VERCEL_VALUED:
            i += 2
            continue
        if w.split("=", 1)[0] in VERCEL_VALUED:
            i += 1
            continue
        # After `--` every word is positional: `-- --help` is a path.
        if w == "--":
            break
        if w in VERCEL_HELP:
            return None
        # Before the subcommand only global options: any other flag there
        # makes the call a deploy, `vercel --prod ls` deploying the directory
        # ls to production.
        if w.startswith("-") and not rest and w not in VERCEL_GLOBAL_FLAGS:
            return VERCEL_REASON
        if not w.startswith("-"):
            rest.append(w)
        i += 1
    if tuple(rest[:2]) in VERCEL_INSPECT_PROJECT and len(rest) < 3:
        return VERCEL_REASON
    if tuple(rest[:2]) in VERCEL_READS:
        return None
    if tuple(rest[:1]) in VERCEL_ONE_WORD:
        return None
    return VERCEL_REASON


def active_environment(cwd):
    """The environment this tree is on, or None when there is no settled answer.

    The tree's .env.local names the environment, by the file it points at,
    and the Supabase CLI's link has to agree with it, since `supabase db push`
    obeys the link (envs.settled). No answer is not permission: a product that
    names no environments has none, and every environment counts as protected.
    """
    return envs_lib.settled(cwd, cwd, environments_data()[0])


def project_dir():
    """The repository this hook is deciding about.

    The step's session sets CLAUDE_PROJECT_DIR to its worktree's root, and that
    is the answer whenever it is there. `os.getcwd()` is the fallback for a hook
    run outside one, where it is the only clue available.
    """
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def environment_is_protected(cwd, name):
    """Whether the product marks this environment protected, in the tree's
    .sclaude/config.json. True for anything that cannot be resolved: the
    question is "may a migration be applied here", and an environment that
    cannot be identified is exactly the case the ban exists for."""
    return not name or envs_lib.protected(cwd, name, environments_data()[0])


# A tree is on the environment whose file its .env.local points at
# (envs.py), so pointing it at production's file is the switch to production:
# the next step's server, checks and database calls would all work there
# without anybody seeing it. A product's own switch script is named in its
# policy; this is the one every product shares.
ENV_SWITCH_REASON = ("this points {link} at a protected environment's file, and the "
                     "next step would work against its real data without knowing it")
_LINK = []


def env_link():
    """The file a tree points at its environment with (envs.link_name), as
    main's config names it: a tree's own config is the session's to edit, and
    renaming the link there must not move the ban off the real one. Read once,
    and only when a call writes or links something."""
    if not _LINK:
        data, unreadable = environments_data()
        _LINK.append(envs_lib.DEFAULT_LINK if unreadable
                     else envs_lib.link_name(project_dir(), data))
    return _LINK[0]


def env_switch_refuses(words, raw, into=(), base=None):
    """The reason this call onto .env.local is banned, or None.

    ln, cp, install and mv put a file there; a redirection writes one in, and
    through the link it writes the environment's own file:
    `cat .env.prod > .env.local` gave every tree on dev production's keys.
    """
    if not words:
        return None
    paths = [w for w in raw[1:] if not w.startswith("-")]
    if any(os.path.basename(t.rstrip("/")) == env_link() for t in into):
        sources = paths
    elif words[0] in ("ln", "cp", "install", "mv") and paths \
            and os.path.basename(paths[-1].rstrip("/")) == env_link():
        sources = paths[:-1]
    else:
        return None
    data, unreadable = environments_data()
    if unreadable:
        return ("main's .sclaude/config.json cannot be read, so which file is production's "
                "cannot be told; nothing is put onto %s until it can" % env_link())
    tree = project_dir()
    # Every protected environment's file, not only the one production() can
    # single out: a second protected one (staging with real data) was let in,
    # and with two production-like entries production() named none, so even
    # production's own file was.
    names = envs_lib.environments(tree, data)
    files = {n: envs_lib.env_file(tree, n, data) for n in names}
    guarded = [f for n, f in files.items() if f and envs_lib.protected(tree, n, data)]
    if not guarded:
        return None
    real = {os.path.realpath(f) for f in guarded}
    # By the file itself first. The name alone decides only where it singles
    # one out: environments in folders of their own share it (envs/dev/.env,
    # envs/prod/.env), and every switch read as production's.
    unique = {os.path.basename(f) for f in guarded
              if sum(1 for g in files.values() if g and os.path.basename(g) == os.path.basename(f)) == 1}
    # A relative path from where the call runs: `cd envs && ln -sf
    # prod/.env ../.env.local` named production's file from envs/.
    for p in sources:
        full = os.path.join(base or tree, os.path.expanduser(p))
        if os.path.exists(full):
            if os.path.realpath(full) in real:
                return ENV_SWITCH_REASON.format(link=env_link())
        elif os.path.basename(p) in unique:
            return ENV_SWITCH_REASON.format(link=env_link())
    return None


def env_pipeline_refuses(command, inner_parts):
    """The reason a pipeline writing .env.local is banned, or None.

    A pipe splits the file read from what writes it: `cat .env.prod | tee
    .env.local`, `… | sudo tee`, `… | dd of=.env.local`, `sh -c 'cat
    .env.prod' | tee .env.local`, `echo "$(cat .env.prod)" > .env.local`. So
    the pipeline is judged whole, by what it reads and what it writes, and
    only that pipeline: a line that reads production's file in one command
    and appends a dev key in the next is not a switch.
    """
    tokens = tokenize(command) or []
    pipelines, current = [], []
    for token in tokens + [";"]:
        if token in SEPARATORS and token != "|":
            if current:
                pipelines.append(current)
            current = []
        else:
            current.append(token)
    extra = [w for text in inner_parts for w in (tokenize(text) or [])]
    for pipeline in pipelines:
        sources, writes, shape = [], False, {}
        parts, part = [], []
        for token in pipeline + ["|"]:
            if token == "|":
                parts.append(part)
                part = []
            else:
                part.append(token)
        for words in parts:
            flat = strip_keywords(ungroup(strip_heads(words, shape))[0])
            targets = redirect_targets(flat)
            sources += [m.group(1) or (flat[i + 1] if i + 1 < len(flat) else "")
                        for i, m in ((i, re.match(r"^\d*<(?!<)(.*)$", w)) for i, w in enumerate(flat)) if m]
            flat = strip_redirections(flat)
            bare = strip_wrappers(flat)
            call = flat[len(flat) - len(bare):] if bare else []
            if not call:
                continue
            name = call[0].rsplit("/", 1)[-1]
            args = [w for w in call[1:] if not w.startswith("-")]
            if name == "tee":
                targets += args
            elif name == "dd":
                targets += [w[3:] for w in call[1:] if w.startswith("of=")]
                args = [w[3:] for w in call[1:] if w.startswith("if=")]
            inner = inner_command([name] + call[1:])
            if inner is not None:
                args += [w for w in tokenize(inner) or [] if not w.startswith("-")]
            sources += args
            writes = writes or any(os.path.basename(t.rstrip("/")) == env_link() for t in targets)
        if writes:
            named = [w for w in sources + extra if os.path.basename(w) != env_link()]
            reason = env_switch_refuses(["cat"], ["cat"] + named, into=[env_link()])
            if reason:
                return reason
    return None


DB_URL_REASON = ("a database URL (--db-url or --remote <url>) points this at a database named on the command "
                 "line rather than the one this tree is on, so the tree's environment "
                 "says nothing about where it lands; only a local database may be "
                 "named that way")
# The same address as a variable or a substitution: the check cannot read it,
# yet a local database named outright passes. Said so, with that way round —
# a session that held the feature's own database in a variable, from the very
# file sclaude wrote, stopped and handed the person a command it could have
# run itself with the address written out.
DB_URL_UNREAD_REASON = ("the database URL (--db-url or --remote <url>) is a variable or a "
                        "substitution, which this check cannot read; a local database passes "
                        "when its address is written out on the command line "
                        "(postgresql://…@127.0.0.1:<port>/…); a remote one is refused "
                        "either way, so do not expand a variable that holds one")
REMOTE_REF_REASON = ("--remote <ref|branch> names a project on the command line "
                     "rather than the one this tree is on, so the tree's environment "
                     "says nothing about where it lands; use --remote with no value "
                     "on a tree switched to that environment, or a local database "
                     "named by its URL")
LOCAL_DB = re.compile(r"^[a-z]+://[^@/]*@?(127\.0\.0\.1|localhost|\[::1\])(:\d+)?(/|$)")
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")


def unread_value(value):
    """Whether a value on the command line is a variable or a substitution
    the shell fills in, rather than what it says."""
    return "$" in value or "`" in value


def local_db_url(url):
    """Whether this connection string reaches only a database on this machine.

    The host in the address is not the whole answer: libpq takes `host` and
    `hostaddr` from the query too, and they win, so `…@localhost/db?host=<prod>`
    goes to production. A review found it passing as local.
    """
    if not LOCAL_DB.match(url):
        return False
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query, keep_blank_values=True)
    return all(v in LOCAL_HOSTS or v.startswith("/")
               for key in ("host", "hostaddr") for value in query.get(key, [])
               for v in value.split(","))


# The supabase CLI's options that take a value of their own. A value left
# out of this list reads as a positional word, and `supabase --log-level
# debug db push` then no longer starts with `db push`: the push slipped past
# its check. `--remote` is not here: its value is optional, and
# remote_target() reads it.
SUPABASE_VALUED = ("--workdir", "--profile", "--network-id", "-o", "--output",
                   "--db-url", "--password", "-p", "--schema", "-s", "--include-roles",
                   "--log-level", "--output-format", "--dns-resolver", "--agent",
                   "--completions")


def remote_target(words):
    """How a supabase call names its target: (kind, value).

    Supabase CLI 2 pushed to the linked project by default and took
    --db-url <url> and --linked; CLI 3 works on the local stack by default and
    takes --remote (the linked project) or --remote[= ]<ref|branch|url>, with
    the old two kept as deprecated aliases. Which CLI runs cannot be told from
    the command, so a call that names nothing keeps CLI 2's reading, the one
    that reaches the linked project. Kinds: "url" (value the URL), "ref" (a
    project ref or branch), "linked" (--remote or --linked), "local"
    (--local), None (nothing named).
    """
    def target(value):
        return ("url", value) if "://" in value or unread_value(value) \
            else ("ref", value)

    found = None
    for i, word in enumerate(words):
        if word == "--db-url" or word.startswith("--db-url="):
            return "url", word.split("=", 1)[1] if "=" in word else (
                words[i + 1] if i + 1 < len(words) else "")
        if word.startswith("--remote="):
            return target(word.split("=", 1)[1])
        # CLI 3 takes the next word as the value too (`--remote <url>`): a
        # word after it that is not a flag is read as the target. Placed
        # before the subcommand, --remote is refused by the CLI itself
        # ("Unrecognized flag"), so supabase_positionals() need not skip it.
        if word == "--remote" and i + 1 < len(words) and not words[i + 1].startswith("-"):
            return target(words[i + 1])
        if word in ("--remote", "--linked"):
            found = ("linked", None)
        elif word == "--local" and found is None:
            found = ("local", None)
    return found or (None, None)


def supabase_positionals(words):
    """The words of a supabase call that are not options or their values."""
    out, i = [], 1
    while i < len(words):
        w = words[i]
        if w in SUPABASE_VALUED:
            i += 2
            continue
        if not w.startswith("-"):
            out.append(w)
        i += 1
    return out


# What applies or undoes migrations. `db push` reaches the link when it names nothing
# (CLI 2's reading, see remote_target()); `migration up`, `migration down` and `db reset` work
# on the local stack unless they name a target, and a named one is judged
# like a push's: `db reset --remote=<production url>` wipes production.
SCHEMA_CALLS = (["db", "push"], ["migration", "up"], ["migration", "down"], ["db", "reset"])


def db_push_refuses(words, raw=None):
    """The reason this `supabase db push` (or a targeted call of the others
    in SCHEMA_CALLS) is banned, or None.

    `raw` is the same call with its words unstripped: a URL is a path to the
    stripping, which would leave only its last part.
    """
    # The CLI takes its flags anywhere: `supabase --debug db push` and
    # `supabase db --debug push` are the push, which a prefix match missed.
    call = supabase_positionals(words)[:2] if words and words[0] == "supabase" else None
    if call not in SCHEMA_CALLS:
        return None
    if not rule_on("supabase-db-push", words):
        return None
    # A target named on the command line overrides the tree's: a review found
    # `supabase db push --db-url <production>` allowed on a tree that was on
    # dev. Only a local database passes, and an address that cannot be read
    # (a variable, a substitution) is not one.
    #
    # CLI 3 names the same target with --remote=<url>, and a project with
    # --remote=<ref|branch>: neither is the tree's environment, so a URL is
    # held to the same rule and a ref is refused. --local is the local stack
    # in either CLI (remote_target()).
    kind, value = remote_target(raw or words)
    if call != ["db", "push"] and kind in (None, "local"):
        return None
    if kind == "url":
        # A local database named outright is the one place the push goes,
        # whatever the tree is on.
        if local_db_url(value):
            return None
        return DB_URL_UNREAD_REASON if unread_value(value) else DB_URL_REASON
    if kind == "ref":
        return REMOTE_REF_REASON
    if kind == "local":
        return None
    # Any environment the project does not protect, rather than the literal
    # "dev" this used to name.
    #
    # The literal was right while dev was the only database a feature could be
    # pointed at. It stopped being right the moment a developer could run
    # Supabase locally or work under the `preview` name: both are ordinary
    # places to apply a migration, and both would have been refused here with a
    # message about prod. That is the same failure the comment above DB_PUSH
    # describes — a ban closing a documented path and sending the step around
    # the CLI — repeated on the environments that came later.
    #
    # Silence still means a ban: an unknown environment is not permission but
    # precisely the case the ban was written for.
    #
    # CLAUDE_PROJECT_DIR first, `os.getcwd()` only as a fallback. Both of the
    # things read below — the product's environment command and its file of
    # environments (`environments` in .sclaude/config.json) — are repository-relative, and the working
    # directory is not reliably the repository: the friction review session runs
    # these hooks by hand to check a fix, and `cd`s into a feature's tree while
    # doing so. `_friction.py` records that incident at length and resolves the
    # same way. Getting it wrong here fails closed — an unreadable config reads
    # as protected — so the symptom would be `supabase db push` refused with a
    # reason that does not fit, which is the kind of ban nobody can act on.
    cwd = project_dir()
    if not environment_is_protected(cwd, active_environment(cwd)):
        return None
    return DB_PUSH_REASON


# A feature with a local Supabase of its own (sclaude/lib/tree/featuredb.sh) runs
# with SUPABASE_WORKDIR pointing at it, so a bare `supabase db reset` rebuilds
# this feature's database and nobody else's. `--workdir` is the one way to point
# the CLI past that — at the main repository's stack, which is every other
# feature's fallback and the developer's own data, or at another feature's. A
# reset there is not recoverable, and nothing in a step needs another stack.
WORKDIR_REASON = ("this feature has its own local Supabase, and SUPABASE_WORKDIR "
                  "already points the CLI at it; --workdir would reach another "
                  "stack — the main repository's or another feature's. Drop the "
                  "flag")


# A plain `supabase db reset` of the feature's own stack (SUPABASE_WORKDIR set,
# no remote target) empties it: the stack is filled once, by the product's
# copyFromMain or setup, and a reset leaves the people and rows it put there
# gone, with nothing to fill them again — every e2e that needed them then
# failed for want of data. `sclaude dev --rebuild-db` is the same reset
# followed by the same fill, and it is what the session is sent to.
OWN_RESET_REASON = ("a plain `db reset` empties this feature's own database, and "
                    "nothing fills it again: the data sclaude put in when the stack "
                    "was made — the project's copy or seed — is gone. Run "
                    "`sclaude dev --rebuild-db` instead: the same reset, then the "
                    "same fill")


def own_reset_refuses(words, raw=None):
    """The reason this reset of the feature's own stack is sent elsewhere, or None."""
    if not os.environ.get("SUPABASE_WORKDIR") or words[:1] != ["supabase"]:
        return None
    if supabase_positionals(words)[:2] != ["db", "reset"]:
        return None
    if remote_target(raw or words)[0] not in (None, "local"):
        return None
    if not rule_on("supabase-own-reset", words):
        return None
    return OWN_RESET_REASON


# The programs a heredoc's body is only data to: what they do with it is copy
# it into a file or onto their output. Nothing else is on the list — sed,
# awk and every interpreter can run what they read.
DATA_SINKS = ("cat", "tee")


def without_data_heredocs(command, depth):
    """The command with the bodies of the heredocs that only feed a file cut
    out, their delimiter lines kept; the command itself when unsure.

    A session appending a note to a log — `cat >> log <<'EOF'` — about a
    `supabase … --workdir` call it had been refused was refused again: the
    body was read as a command. A body is data here when, on the top level,
    `cat` or `tee` opens it and nothing on its line pipes onward. Inside a
    substitution its output can be run (`bash -c "$(cat <<EOF …)"`), so
    there every body counts, and a line read any other way than plainly
    counts too."""
    spans = []
    if depth or scan(command, 0, False, spans) is None:
        return command
    docs = sorted((start, stop) for start, stop, kind in spans if kind == "doc")
    by_line, line, last = {}, 0, None
    for start, stop in docs:
        # A body straight after another's delimiter line was opened on the
        # same line as that one (`cat <<A <<B`).
        if last is None or start != last + 1:
            line = command.rfind("\n", 0, start - 1) + 1
        by_line.setdefault(line, []).append((start, stop))
        last = stop
    cut = []
    for line, bodies in by_line.items():
        text = command[line:bodies[0][0] - 1]
        opens = [m.start() for m in re.finditer(r"<<(?!<)", text)]
        if len(opens) != len(bodies):
            return command
        for at, body in zip(opens, bodies):
            parts = segments(text[:at])
            if not parts or os.path.basename(parts[-1][0]) not in DATA_SINKS \
                    or re.search(r"(?<!\|)\|(?!\|)", text[at:]):
                continue
            cut.append(body)
    for start, stop in sorted(cut, reverse=True):
        # An empty body is its delimiter line alone.
        delimiter = command[command.rfind("\n", start, stop) + 1 or start:stop]
        command = command[:start] + delimiter + command[stop:]
    return command


def workdir_refuses(command, depth=0):
    """The reason this `supabase --workdir` is banned, or None.

    Read from the raw command rather than from segments(): the shared tokenizer
    keeps only the last component of a path — it exists to name programs — and
    here the path is the whole question. Heredocs included: a shell can run
    one — all but the ones without_data_heredocs() cuts. Its quoted
    substitutions are masked as tokenize() masks them (readable): once a raw
    line that shlex could not read was refused anyway, and an apostrophe in
    such a body switched this ban off."""
    own = os.environ.get("SUPABASE_WORKDIR")
    if not own or not rule_on("supabase-workdir"):
        return None
    command = without_data_heredocs(command, depth)
    try:
        words = shlex.split(readable(command, heredocs=True) or command)
    except ValueError:
        return None
    if not any(os.path.basename(w) == "supabase" for w in words):
        return None
    for i, word in enumerate(words):
        if word == "--workdir":
            target = words[i + 1] if i + 1 < len(words) else ""
        elif word.startswith("--workdir="):
            target = word.split("=", 1)[1]
        else:
            continue
        path = os.path.realpath(os.path.join(project_dir(), os.path.expanduser(target)))
        if path != os.path.realpath(own):
            return WORKDIR_REASON
    return None


# A schema change aimed at a shared cloud project rather than the local
# database. Not a ban — the cloud dev project is a legitimate place, and a
# person may mean it — but a question: work that touches the database belongs on
# the project's local environment, where every feature has a database of its
# own (sclaude/lib/tree/featuredb.sh), and a migration pushed to the shared project
# lands under everybody else's features. The protected environments stay with
# db_push_refuses, which refuses them outright.
#
# Only what reaches the linked project: `db push` does unless it names the
# local stack (--local; CLI 3's default, but CLI 2's was the link, see
# remote_target()); `migration up`, `migration down` and `db reset` do only with --linked or
# CLI 3's --remote, and without them they touch the local stack, which is
# the point. A target named by URL or ref is db_push_refuses' (SCHEMA_CALLS).
SHARED_SCHEMA_ASK = ("this changes the schema of \"{name}\", a database the whole team "
                     "shares — their features see your migration at once. Work that "
                     "touches the database belongs on \"{local}\", where this feature "
                     "has a database of its own: switch the tree to it first. Go ahead "
                     "only if the shared project is really what you mean.")


def local_environment(cwd):
    """The project's local environment, from main's .sclaude/config.json, or None."""
    config = environments_data()[0]
    local = ((config.get("database") or {}).get("local") or {}).get("environment")
    return local if isinstance(local, str) and local else None


def shared_schema_asks(command):
    """The question to put before a schema change on a shared project, or None."""
    parts = segments(command, raw=True)
    if not parts or not rule_on("supabase-shared"):
        return None
    for raw in parts:
        words = strip_runners(strip_wrappers(raw))
        if words[:1] != ["supabase"]:
            continue
        call = supabase_positionals(words)[:2]
        # The target from the words as written: stripping cuts a URL in
        # --remote=<url> down to its last part. A URL or a ref is not the
        # tree's environment, so the question would name the wrong database:
        # db_push_refuses() judges those (a local URL passes, others refuse).
        kind = remote_target(raw[len(raw) - len(words):])[0]
        if call not in SCHEMA_CALLS or kind in ("url", "ref", "local") \
                or (kind is None and call != ["db", "push"]):
            continue
        cwd = project_dir()
        local = local_environment(cwd)
        if not local:
            return None
        name = active_environment(cwd)
        # Unresolved or protected is db_push_refuses' business, and it refuses.
        if not name or name == local or environment_is_protected(cwd, name):
            return None
        return SHARED_SCHEMA_ASK.format(name=name, local=local)
    return None


# `sclaude core-open` lets the session change sclaude, in its tree's workshop
# (workshop.sh): only the sessions run under --step friction — the
# retrospective and the friction and deferred reviews, which start in plan
# mode, so the plan the person approved is the yes. A step's session is
# refused it, and the refusal reaches the friction log, whose review is the
# one to change sclaude for what got in the step's way.
CORE_OPEN_NO = ("a step's session does not change sclaude itself: say in "
                ".sclaude/local/feature/friction.log what in sclaude got in your way and what "
                "the fix would be — the friction review after this session reads it and "
                "changes sclaude in the workshop.")
# Its ending instead of TAIL: the step's own work goes on, and the person has
# nothing to decide. collect-denials.py knows it as the hook's own (OWN_MARKERS).
CORE_OPEN_TAIL = "  Then carry on with the step's own work."
CORE_OPEN_FREE = ("friction",)


def core_open_refused(command, step):
    """Why a step's session may not open the workshop, or None."""
    if step in CORE_OPEN_FREE:
        return None
    for words in segments(command) or []:
        if words[:2] == ["sclaude", "core-open"]:
            return CORE_OPEN_NO
    return None


# `sclaude core-send` answers send to the workshop change's question as the person
# (workshop.sh cmd_core_send): no session runs it, whatever its step, or it
# would answer the questions sclaude.contribute and sclaude.leaks ask the
# person. Refused here rather than only by the variable cmd_core_send reads,
# which a session can unset.
CORE_SEND_NO = ("`sclaude core-send` is the person's word, not a session's: when this "
                "session ends sclaude shows them the workshop's change and asks whether to send it.")


def core_send_refused(command):
    """Why no session may send the workshop's change by the person's word, or None."""
    for words in segments(command) or []:
        if words[:2] == ["sclaude", "core-send"]:
            return CORE_SEND_NO
    return None


TAIL = _failsafe.TAIL

# A line the hook cannot read is no ban, and nothing waits on the person: the
# same work spelled more plainly goes through. Its ending instead of TAIL,
# which once stopped a session over a quoted `"$(cmd "arg")"` it misread;
# collect-denials.py knows it as the hook's own (OWN_MARKERS).
UNPARSED = "the command could not be parsed, and the step's bans outweigh convenience"
UNJUDGED = "a substitution in the command is left open, so it cannot be judged"
UNNESTED = "a command nested this deep cannot be judged"
UNPARSED_TAIL = "  Write it more plainly, as separate calls, and carry on."

# A refusal that names its own way round — drop a flag, run another command
# instead — leaves the person nothing to decide either. Ended with TAIL it sent
# the session two ways at once: "run this instead" and "stop, the next move is
# the human's"; one that obeyed the second would wait on a person for a
# command it had been handed. collect-denials.py knows it as the hook's own
# (OWN_MARKERS).
REDIRECT_TAIL = "  Do that instead, and carry on with the step's work."
REDIRECTS = (WORKDIR_REASON, OWN_RESET_REASON, DB_URL_UNREAD_REASON)


def tail_for(reason):
    """The ending of a refusal by refuses(): None for TAIL."""
    if reason in (UNPARSED, UNJUDGED, UNNESTED):
        return UNPARSED_TAIL
    if reason in REDIRECTS:
        return REDIRECT_TAIL
    return None


def segments(command, raw=False):
    """The command split on | && ; into separate calls, each without wrappers.

    Returns a list of lists of words. Something unparsable (an unclosed quote)
    gives None: such a string cannot be judged, and it cannot be let through
    blindly either. With `raw` the words are kept as they are: stripping cuts
    the path off every word, and `cd` and a push's remote need theirs.
    """
    tokens = tokenize(command)
    if tokens is None:
        return None

    out, current = [], []
    for token in tokens:
        if token in SEPARATORS:
            if current:
                out.append(current)
            current = []
            continue
        current.append(token)
    if current:
        out.append(current)

    # Wrappers come in chains (`setsid nohup npm …`) and carry their own
    # arguments with them: without this `timeout 5 gh pr merge` left "5" as the
    # first word, and the whole ban table missed. The parsing is shared with
    # step 1's hook — see strip_wrappers in _shell.py.
    #
    # And then the package runners: `npx vercel --prod` is a deploy to prod
    # however it is spelled, and the table compares the first word. Separate
    # from strip_wrappers because step 1's hook must keep seeing `npx` itself —
    # see RUNNERS in _shell.py.
    if raw:
        return out
    trimmed = []
    for words in out:
        stripped = strip_runners(strip_wrappers(words))
        if stripped:
            trimmed.append(stripped)
    return trimmed


# A push to `main` that cannot reach the project's remote is not the push the
# ban is about. A review subagent once built a throwaway repository in
# its scratchpad — `git init --bare o.git`, `git remote add origin ../o.git` —
# to see how git fails on a broken config, and `git push -q origin main` there
# was refused with "tell the human and stop". The feature reads `main` from git,
# so `main` was the natural branch to test with; the session got by renaming it,
# and a less resourceful one would have stopped.
#
# So a push to `main` passes only from a directory under the temp root, where
# every scratchpad lives and the project never does, and only when nothing in
# sight is a network address: not the remote argument, not any word of the
# command (a `git clone https://…` before the push), not the URL an existing
# repository there has for that remote (a clone made by an earlier command).
TEMP_ROOT = os.path.realpath(tempfile.gettempdir())

# An address git reaches over the network: a URL other than file://, or the scp
# form `user@host:path`.
NETWORK_WORD = re.compile(r"(?<!file)://|[\w.-]+@[\w.-]+:")


def network(address):
    """Is this remote argument (a name resolved, or a path, or a URL) remote?"""
    if address.startswith("file://"):
        return False
    if "://" in address:
        return True
    # `host:path` with no slash before the colon is ssh to git.
    return ":" in address.split("/", 1)[0]


def remote_url(where, remote):
    """The URL an existing repository has for this remote, or None."""
    try:
        done = subprocess.run(["git", "-C", where, "remote", "get-url", remote],
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


# The commands that give a repository its remotes.
REMOTE_SETTERS = (("git", "remote", "add"), ("git", "remote", "set-url"),
                  ("git", "clone"), ("git", "config"))


def hidden_remote(parts):
    """Does a command that sets a remote take its address from a variable?"""
    return any(tuple(words[:len(p)]) == p
               and any("$" in w or "`" in w for w in words)
               for words in parts for p in REMOTE_SETTERS)


def scratch_push(command, parts, where, remote, redirected=False):
    """Is this a push into a throwaway repository under the temp root?"""
    if not where or not remote:
        return False
    if os.path.exists(where):
        where = os.path.realpath(where)
    project = os.path.realpath(project_dir())
    if TEMP_ROOT in ("/", project) or project.startswith(TEMP_ROOT + os.sep):
        return False
    if not where.startswith(TEMP_ROOT + os.sep):
        return False
    # The repository can be redirected by name, past the directory we follow:
    # by GIT_DIR in the environment, set before the push or on it, or by the
    # push's own `--git-dir` (see refuses and git_globals). Not by `--git-dir`
    # on another git call elsewhere in the command — it is a flag of that one
    # call. One review session had it in a heredoc, a script written to a
    # file after the push, and the push was refused.
    if redirected:
        return False
    if NETWORK_WORD.search(command):
        return False
    if "/" in remote or ":" in remote:
        return not network(remote)
    if os.path.isdir(where):
        url = remote_url(where, remote)
        if url is not None:
            return not network(url)
    # The remote does not exist yet, so this command adds it, and nothing in
    # it is a network address — unless it comes from a variable.
    return not hidden_remote(parts)


# A variable set to a literal earlier in the same command is as known as the
# literal itself. A review session wrote `S=/tmp/…/scratchpad/r2; cd $S/w`
# before its scratch push to main, and the unresolved `$S` kept the refusal.
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")


def remember(known, words):
    """Record the variables a segment of bare assignments sets.

    Only a segment that is nothing but `NAME=value` words, with an optional
    `export` in front, persists in bash; `S=x cmd` lives for that command only.
    A value with a substitution in it is not known, and forgets the name.
    """
    if words[:1] == ["export"]:
        words = words[1:]
    pairs = [ASSIGNMENT.fullmatch(w) for w in words]
    if not words or not all(pairs):
        return
    for match in pairs:
        name, value = match.groups()
        if any(c in value for c in "$`("):
            known.pop(name, None)
        else:
            known[name] = value


def expand(path, known, command):
    """The path with known variables put in, or None when one is unknown."""
    def put(match):
        name = match.group(1) or match.group(2)
        # Quotes are gone from the words, so `cd '$S'` looks the same as
        # `cd $S` here; bash takes the first literally. Refuse to guess.
        if name not in known or any(VARIABLE.search(q) for q in
                                    re.findall(r"'[^']*'", command)
                                    if name in q):
            raise KeyError(name)
        return known[name]
    try:
        return VARIABLE.sub(put, path)
    except KeyError:
        return None


QUOTED_TILDE = re.compile(r"'[^']*~[^']*'|\"[^\"]*~[^\"]*\"")


def follow_cd(where, words, known=None, command=""):
    """The directory after this segment, or None when it cannot be told.

    Only a plain `cd <path>` is followed. No argument, `-`, `~user`, a
    variable nobody set to a literal earlier in the command, a subshell bracket
    or pushd/popd make the directory unknown, and an unknown directory never
    counts as scratch or as sclaude's own checkout. `~` and `~/…` are the home
    directory, as bash expands them, unless the command quotes a tilde
    anywhere: bash takes a quoted one literally, and the words here have lost
    their quotes.
    """
    if not words:
        return where
    # Only a change of directory changes it: `out=$(git push)` stays where it is.
    if words[0] in ("pushd", "popd"):
        return None
    if words[0] != "cd":
        return where
    if any("(" in w or ")" in w for w in words):
        return None
    if len(words) != 2:
        return None
    path = words[1]
    if (path == "~" or path.startswith("~/")) and command \
            and not QUOTED_TILDE.search(command):
        path = os.path.expanduser(path)
    if "$" in path and known:
        path = expand(path, known, command)
        if path is None:
            return None
    if path.startswith(("-", "~")) or "$" in path or "`" in path:
        return None
    if os.path.isabs(path):
        return os.path.normpath(path)
    if where is None:
        return None
    return os.path.normpath(os.path.join(where, path))


MAIN_REASON = ("main moves only by merging a pull request — that is "
               "the GitHub flow of this project")


# sclaude's own checkout, which bin/sclaude knows as $INSTRUMENTS: the
# repository this hook sits in, two levels up, found the way bin/sclaude finds
# it. No session sclaude runs pushes it, from the checkout itself or from a
# worktree of it — a tree's workshop (workshop.sh) is one. The repository is
# public and the session works from a private product: sclaude publishes what
# a session made in the workshop once it is reviewed, after checking it for
# the product's details. Steps used to push its main themselves, unread.
OWN_CHECKOUT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "..", ".."))


OWN_PUSH_REASON = ("this is sclaude's own repository, which is public, and this session works "
                   "from a private product: commit in the workshop and run `sclaude core-ready` "
                   "once the change is reviewed; sclaude publishes it when the session ends")


UNKNOWN_PUSH_DIR = ("where this push runs cannot be told, and it may be sclaude's own "
                    "checkout, which no session pushes: run it with a plain path "
                    "(git -C <dir> push)")


def common_dir(where):
    """The git directory a work tree's repository keeps, shared by its worktrees."""
    try:
        done = subprocess.run(["git", "-C", where, "rev-parse", "--path-format=absolute",
                               "--git-common-dir"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return os.path.realpath(done.stdout.strip()) if done.returncode == 0 else None


def own_repository(where):
    """Is the repository at `where` sclaude's checkout or a worktree of it?

    By the git directory they share, so that a copy of this hook in a workshop
    (its tests run there before a change is published) knows the same one."""
    mine = common_dir(OWN_CHECKOUT)
    return mine is not None and common_dir(where) == mine


def names_own(command):
    """Whether a command names sclaude's checkout or a workshop of it."""
    home = os.path.expanduser("~")
    return any(form in command for form in (
        OWN_CHECKOUT, OWN_CHECKOUT.replace(home, "~", 1), OWN_CHECKOUT.replace(home, "$HOME", 1),
        ".sclaude/local/instruments"))


def push_target(ref, known):
    """Where a refspec pushes to, as a branch name; None when it cannot be told.

    The destination is the right-hand side, and git takes it in more than one
    spelling: `+HEAD:main` forces it, `HEAD:refs/heads/main` names it in full.
    A variable set to a literal earlier in the command is put in; one that is
    not, or a command substitution, leaves the destination unknown — and an
    unknown destination is treated as main. A code review found
    `x=main; git push origin HEAD:$x` and `git push origin $(echo main)` going
    through.
    """
    target = ref.split(":")[-1].lstrip("+")
    if "$(" in target or "`" in target or ")" in target:
        return None
    if "$" in target:
        target = expand(target, known, "") if known else None
        if target is None:
            return None
    if target.startswith("refs/heads/"):
        target = target[len("refs/heads/"):]
    return target


PUSH_VALUED = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")


def push_positionals(words):
    out, i = [], 0
    while i < len(words):
        w = words[i]
        if w in PUSH_VALUED:
            i += 2
            continue
        if not w.startswith("-"):
            out.append(w)
        i += 1
    return out


def push_refuses(words, command="", parts=(), where=None, raw=(),
                 redirected=False, known=None):
    """The reason this `git push` is banned, or None."""
    if words[:2] != ["git", "push"]:
        return None

    flags = [w for w in words[2:] if w.startswith("-")]
    force = ("a reviewer is reading this branch, and rewritten history strands the discussion")
    for flag in flags:
        name = flag.split("=", 1)[0]
        # Short flags come grouped (-uf), and git takes a long one shortened
        # to any unique prefix (--no-verif, --forc).
        # A short cluster ends where an option that takes a value starts:
        # `-ofoo` is -o foo, not a force.
        short = flag[1:].split("o", 1)[0] if not flag.startswith("--") else ""
        if "f" in short or (len(name) >= 5 and "--force".startswith(name)) \
                or name.startswith("--force"):
            return force
        # (-n is --dry-run: --no-verify has no short form.)
        if len(name) >= 6 and "--no-verify".startswith(name):
            return ("--no-verify bypasses .githooks/pre-push, which exists "
                    "precisely to catch the database drifting from the repo")
        # Every local branch, main among them, whichever is checked out; and
        # --mirror also deletes and force-updates the remote's refs.
        if flag in ("--all", "--branches", "--mirror"):
            return "--all and --mirror push main too; " + MAIN_REASON

    # The positional arguments: the remote's name and the refspecs. We count
    # both `git push origin main` and `git push origin HEAD:main` as a push to
    # main — in a refspec the right-hand side is what matters, and it is the
    # destination branch.
    # The positional words: the remote and the refspecs. An option's value is
    # not one: `git push -o ci.skip origin` took ci.skip for the remote and
    # origin for a refspec, and the push of main went through.
    refs = push_positionals(words[2:])
    # The remote with its path, from the same words before stripping.
    remote = push_positionals(raw[len(raw) - len(words) + 2:])
    # A `+` in front of a refspec forces it, as --force does. From the words
    # as written: cut to its last part, `+feat/x` was `x`.
    if any(ref.startswith("+") for ref in remote[1:]):
        return force
    # A bare `git push` goes to origin as far as this can tell: in a scratch
    # repository it is as harmless as the same push with the remote named.
    if scratch_push(command, parts, where, remote[0] if remote else "origin", redirected):
        return None
    # sclaude's own repository, on any branch: every one of them is public
    # (OWN_CHECKOUT). A directory that cannot be told, or a repository named
    # past it, is refused where the command names the checkout at all.
    if (where is None or redirected) and names_own(command):
        return UNKNOWN_PUSH_DIR if where is None else OWN_PUSH_REASON
    if where is not None and own_repository(where):
        return OWN_PUSH_REASON
    for ref in refs[1:] if len(refs) > 1 else []:
        # `HEAD` or `@` alone is the branch checked out, pushed under its own
        # name: `git push origin HEAD` on main is the push to main, and it went
        # through as a branch called HEAD. A directory that cannot be told is
        # left alone, as for a bare push below.
        if ref.lstrip("+") in ("HEAD", "@"):
            if where is None:
                return UNKNOWN_BRANCH
            if current_branch(where) == PROTECTED:
                return MAIN_REASON
            continue
        target = push_target(ref, known or {})
        # A pattern pushes every branch it matches, main among them.
        if target is not None and "*" in target:
            return "a refspec pattern pushes main too; " + MAIN_REASON
        if target is None:
            return ("the push's destination is built at run time, so it cannot "
                    "be told from main; " + MAIN_REASON)
        if target == PROTECTED:
            return MAIN_REASON
    # `git push main` without a remote name is an attempt too, crooked as it
    # is. Any other lone word is the remote — `git push "$REMOTE"` included,
    # which an unknown value used to refuse as a push to main.
    if len(refs) == 1 and refs[0] == PROTECTED:
        return MAIN_REASON
    # With no refspec git pushes the branch checked out, so `git push` or
    # `git push origin` on main is the push to main. It went through, because
    # only refspecs were read. Where the directory cannot be told, the branch
    # cannot either, and unknown counts as main, as an unknown refspec does:
    # `cd $HOME/myapp && git push` pushed main.
    if len(refs) <= 1:
        if where is None:
            return UNKNOWN_BRANCH
        if current_branch(where) == PROTECTED:
            return MAIN_REASON
    return None


UNKNOWN_BRANCH = ("the push names no branch, and where it runs cannot be told, so neither "
                  "can the branch it pushes: name it (git push origin <branch>); " + MAIN_REASON)


def current_branch(where):
    """The branch checked out in a directory, or None."""
    try:
        done = subprocess.run(["git", "-C", where, "symbolic-ref", "--short", "-q", "HEAD"],
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


# The merge through the API rather than `gh pr merge`: the REST endpoint takes
# it as a PUT (a GET on the same path only asks whether it is merged), and
# GraphQL as the mergePullRequest mutation. A code review found both going
# through.
MERGE_PATH = re.compile(r"(^|/)repos/[^/]+/[^/]+/pulls/[^/]+/merge/?(\?.*)?$")
# The other ways main moves through the API: a merge of one branch into
# another, and the ref itself rewritten or deleted.
MAIN_MOVE_PATH = re.compile(r"(^|/)repos/[^/]+/[^/]+/(merges/?|git/refs/heads/main/?)(\?.*)?$")
MERGE_REASON = "merging is the human's step — gh pr merge, through the API or not"


def api_merge_refuses(words, raw):
    """The reason this `gh api` call is banned, or None.

    `raw` is the same call with its words unstripped: the endpoint is a path,
    and stripping leaves only its last part.
    """
    if words[:2] != ["gh", "api"]:
        return None
    rest = raw[2:]
    # enablePullRequestAutoMerge merges as surely, only later: `gh pr merge
    # --auto` is banned, and the mutation behind it went through.
    if any(m in w for w in rest for m in ("mergePullRequest", "enablePullRequestAutoMerge")):
        return MERGE_REASON
    put = False
    for i, w in enumerate(rest):
        if w in ("-X", "--method") and i + 1 < len(rest) and rest[i + 1].upper() == "PUT":
            put = True
        elif w.upper() in ("-XPUT", "--METHOD=PUT"):
            put = True
    if put and any(MERGE_PATH.search(w) for w in rest):
        return MERGE_REASON
    method = None
    for i, w in enumerate(rest):
        if w in ("-X", "--method") and i + 1 < len(rest):
            method = rest[i + 1].upper()
        elif w.upper().startswith("--METHOD="):
            method = w.upper().split("=", 1)[1]
        elif w.startswith("-X") and len(w) > 2:
            method = w[2:].upper()
    # A field (-f/-F) makes gh send POST without -X.
    if method is None and any(w in ("-f", "-F", "--field", "--raw-field", "--input") for w in rest):
        method = "POST"
    if method in ("POST", "PUT", "PATCH", "DELETE") and any(MAIN_MOVE_PATH.search(w) for w in rest):
        return MERGE_REASON
    return None


# A shell handed the command as a string, or eval: inner_command, in _shell.py,
# which write-guard.py reads the same way.


# Grouping brackets are taken off by ungroup(), in _shell.py: write-guard.py
# reads groups the same way.


# git's own options, the ones before the subcommand. `git -C ~/myapp push
# origin main` is the push to main however it is spelled, and so are
# `git --git-dir=… push` and `git -c k=v push`; a friction review found that
# every check below compared the first two words with `git push`,
# so all of them — main, --force, --no-verify — went through with any of these
# in front.
#
# The options that take their value as the next word are GIT_VALUED, in
# _shell.py: write-guard.py reads git calls the same way.


def git_globals(raw, where, command=""):
    """git's options before the subcommand, read off one call.

    `raw` is the call with its paths, starting at `git`. Returns how many words
    the options take, the directory the call runs in (`-C`, followed like `cd`;
    None when it cannot be told), and whether the repository is named past the
    directory (`--git-dir`, `--work-tree`, or a `-c` that could set a remote) —
    such a call is never a scratch push.
    """
    i, redirected = 1, False
    while i < len(raw) and raw[i].startswith("-"):
        name, has_value, value = raw[i].partition("=")
        if name in GIT_VALUED and not has_value:
            value = raw[i + 1] if i + 1 < len(raw) else ""
            i += 2
        else:
            i += 1
        if name == "-C":
            where = follow_cd(where, ["cd", value], command=command) if value else None
        elif name in ("--git-dir", "--work-tree", "-c", "--config-env"):
            redirected = True
    return i - 1, where, redirected


# `git config` asked to change a key rather than print it.
CONFIG_WRITES = {"--unset", "--unset-all", "--add", "--replace-all", "--edit", "-e",
                 "--rename-section", "--remove-section",
                 "set", "unset", "edit", "rename-section", "remove-section"}
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--get-color",
                "--get-colorbool", "-l", "--list", "get", "list"}


def sets_hooks_path(options, rest):
    """Whether one git call sets core.hooksPath.

    `options` are git's own options before the subcommand, `rest` the
    subcommand and its words. A `-c` or `--config-env` naming the key sets it
    for this call; `git config` sets it when it writes: a write option or
    subcommand, or a value after the key. Any other mention, a read among
    them, sets nothing.
    """
    key = lambda w: w.lower().replace(" ", "")
    if any("core.hookspath" in key(w) for w in options):
        return True
    if not rest or rest[0] != "config":
        return False
    args = rest[1:]
    at = [i for i, w in enumerate(args) if key(w).startswith("core.hookspath")]
    if not at:
        return False
    if any(w in CONFIG_WRITES for w in args):
        return True
    if any(w in CONFIG_READS for w in args):
        return False
    after = args[at[0] + 1:]
    return "=" in args[at[0]] or bool(after and not after[0].startswith("-"))


def refuses(command, step, cwd=None, depth=0):
    """The reason to refuse this command, or None."""
    parts = segments(command)
    if parts is None:
        return UNPARSED

    reason = workdir_refuses(command, depth)
    if reason:
        return reason

    # What a substitution runs is a command of its own, judged as one.
    inner_parts = substitutions(command)
    if inner_parts is None:
        return UNJUDGED

    table = {tuple(call_form(list(d["words"]))): d["why"] for d in POLICY.get("deny", [])}

    where = os.path.realpath(cwd or os.getcwd())
    # Every directory the line is in at some point: a substitution runs where
    # the line has got to by then, and `cd ../main && x=$(git push origin)`
    # pushed main while judged from where the line started. Which one is not
    # told apart here, so it is judged in each.
    visited = [where]
    known = {}
    redirected = False
    # The directory a `( … )` opened in, restored where it closes: a subshell's
    # `cd` ends with it. Any group used to make the directory unknown for the
    # rest of the line, and `(npm test) && git push` on main went through. A
    # brace group runs in this shell, so its `cd` simply stays.
    saved, restore = [], False
    shape = {}
    for raw in segments(command, raw=True):
        if restore:
            where = saved.pop() if saved else None
        raw = strip_heads(raw, shape)
        if not raw:
            restore = False
            continue
        opens = raw[0] == "(" or (raw[0].startswith("(") and not raw[0].startswith("$("))
        restore = bool(saved or opens) and closing_at(raw, braces=False) is not None
        if opens:
            saved.append(where)
        flat, _ = ungroup(raw)
        flat = strip_keywords(flat)
        into = redirect_targets(flat)
        flat = strip_redirections(flat)
        remember(known, flat)
        redirected = redirected or any("GIT_DIR" in w for w in raw)
        where = follow_cd(where, flat, known, command)
        # An unknown one is left alone, as a bare push from it is.
        if where is not None and where not in visited:
            visited.append(where)
        raw = flat
        words = strip_runners(strip_wrappers(raw))
        if not words:
            continue
        # The string a shell or eval runs, from the words as written: the ones
        # above are cut to their last path part, all but the command's name.
        inner = inner_command(words[:1] + raw[len(raw) - len(words) + 1:])
        if inner is not None:
            # Deep enough for any honest use; a string nested further than this
            # is refused rather than followed.
            if depth >= 3:
                return UNNESTED
            reason = refuses(inner, step, where, depth + 1)
            if reason:
                return reason
            continue
        # `-C` moves this call only, so the directory the next segment starts
        # in stays `where`.
        here, also = where, False
        if words[0] == "git":
            call = raw[len(raw) - len(words):]
            taken, here, also = git_globals(call, where, command)
            # Pointing core.hooksPath elsewhere skips pre-push as surely as
            # --no-verify does. Only setting it does: reading it, or a word
            # that merely mentions it, skips nothing.
            if sets_hooks_path(call[1:1 + taken], call[1 + taken:]):
                return ("core.hooksPath set on the command line bypasses .githooks/pre-push, "
                        "which exists precisely to catch the database drifting from the repo")
            words = words[:1] + words[1 + taken:]
        reason = (push_refuses(words, command, parts, here, raw,
                               redirected or also, known)
                  or api_merge_refuses(words, raw[len(raw) - len(words):])
                  or db_push_refuses(words, raw[len(raw) - len(words):])
                  or own_reset_refuses(words, raw[len(raw) - len(words):])
                  or env_switch_refuses(words, raw[len(raw) - len(words):], into,
                                        here if here != visited[0] else None)
                  or vercel_refuses(words, raw[len(raw) - len(words):]))
        if reason:
            return reason
        # gh's options carry paths (--repo=o/r), which the cut words lose.
        called = call_form(words[:1] + raw[len(raw) - len(words) + 1:]
                           if words[0] == "gh" else words)
        for prefix, why in table.items():
            if tuple(called[:len(prefix)]) == prefix:
                return why
    reason = env_pipeline_refuses(command, inner_parts)
    if reason:
        return reason
    for inner in inner_parts:
        if depth >= 3:
            return UNNESTED
        for there in visited:
            reason = refuses(inner, step, there, depth + 1)
            if reason:
                return reason
    return None


# A call of several commands is refused whole: the ones beside the banned
# one did not run either. Unsaid, a session read "do that instead, and carry
# on" as leave the banned part out, took the edit sent with it as made, and
# committed and reported a change that was never written.
# Worded so that it stays true where the count below takes a loop's header
# or a group's redirection for a command of its own.
COMPOUND_NOTE = ("  Nothing in this call ran: any other command in it, beside the "
                 "refused one, did not run either.")
# Only an ending that sends the session on takes the instruction too. TAIL
# stops it for the person, and "run those again" beside it would send it two
# ways at once.
COMPOUND_AGAIN = "  Run those again on their own, without the refused one."
COMPOUND_TAILS = (REDIRECT_TAIL, CORE_OPEN_TAIL)


def call_count(command, depth=0):
    """How many commands a line runs, those of a `bash -c` string among them.

    Walked as refuses() walks it, so a group's braces, a keyword or a
    redirection is no command of its own.
    """
    count, shape = 0, {}
    for raw in segments(command, raw=True) or []:
        raw = strip_heads(raw, shape)
        if not raw:
            continue
        flat = strip_redirections(strip_keywords(ungroup(raw)[0]))
        words = strip_runners(strip_wrappers(flat))
        # What is left of `} 2>&1`: strip_redirections keeps a leading one.
        if all(REDIRECTION.match(w) for w in words):
            continue
        inner = inner_command(words[:1] + flat[len(flat) - len(words) + 1:])
        count += call_count(inner, depth + 1) if inner is not None and depth < 3 else 1
    return count


def compound_note(command, tail):
    """What a refused call of more than one command is told, else "".

    UNPARSED_TAIL refuses the line whole, not one command in it, and already
    sends all of it back.
    """
    if tail == UNPARSED_TAIL or not command:
        return ""
    # The refusal for a ban check that raised comes here too, and the count
    # walks the same parser: raising again would trade its reason for the
    # failsafe's and log the call twice.
    try:
        if call_count(command) < 2:
            return ""
    except Exception:
        return ""
    return COMPOUND_NOTE + (COMPOUND_AGAIN if tail in COMPOUND_TAILS else "")


def deny(reason, step="", subject="", tail=None):
    # The refusal reaches the log: between steps the review session will go
    # through it and decide whether the ban was deliberate or is getting in the
    # way by oversight.
    note(step, "hook", subject, reason)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason + compound_note(subject, tail)
            + (TAIL if tail is None else tail),
        }
    }, ensure_ascii=False))
    sys.exit(0)


def flag(argv, name):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return ""


argv = sys.argv[1:]
step = flag(argv, "--step")
# The product and the person whose policy this session works under. steps.sh
# passes both; without a root the hook works out the repository it runs in.
root = flag(argv, "--root")
if not root:
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=project_dir(), capture_output=True, text=True, timeout=5)
        root = os.path.dirname(common.stdout.strip()) if common.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        root = ""
# The feature's tree: a friction review commits a rule there before main has it.
POLICY = policy_lib.merged(root, flag(argv, "--person"), step, flag(argv, "--tree"))


@functools.lru_cache(maxsize=None)
def environments_data():
    """envs.main_config, and whether it could not be read; read the first time
    a check needs it: most calls of a step (ls, grep, npm test) need none, and
    it costs a git process. Unreadable reads as no environments, so every one
    counts as protected, and nothing is switched onto .env.local."""
    try:
        return envs_lib.main_config(root or project_dir(), project_dir()), False
    except envs_lib.Unreadable:
        return {}, True


# A session's own call of vercel or supabase, past the key broker (`sclaude
# vercel|supabase`, key_broker.py), where the product keeps that service's
# keys in the broker: let through, and noted in the friction log, whose review
# learns from it which commands the broker's list lacks. The supabase calls
# noted are the ones that reach the provider's API, not the local stack.
SUPABASE_API = {"projects", "branches", "functions", "secrets", "link", "orgs",
                "storage", "sso", "domains", "snippets", "backups", "postgres-config",
                "network-bans", "network-restrictions", "ssl-enforcement", "vanity-subdomains"}
# Calls that reach the linked project with no flag.
SUPABASE_LINKED = {("migration", "list"), ("inspect", "db"), ("db", "pull"), ("db", "dump")}
OPERATOR = set(";&|()")
LAUNCHERS = {"npx", "bunx", "dlx", "exec", "env", "command", "time", "timeout"}
BYPASS_NOTE = ("ran {service} past the key broker, under the machine's own login; "
               "`sclaude {service} …` runs it with the product's key — if the broker "
               "refused it or lacks it, this is a command its list could take")


def broker_bypassed(command):
    """The services this command calls past the broker, in order."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        return []
    found = []
    for i, w in enumerate(words):
        service = os.path.basename(w)
        if service not in ("vercel", "supabase"):
            continue
        before = os.path.basename(words[i - 1]) if i else ""
        if before == "sclaude":
            continue
        if i and before not in LAUNCHERS and not set(before) <= OPERATOR:
            continue
        if service == "supabase":
            rest = words[i + 1:]
            end = next((j for j, x in enumerate(rest) if set(x) <= OPERATOR), len(rest))
            rest = rest[:end]
            pair = tuple(x for x in rest if not x.startswith("-"))[:2]
            if not (set(rest) & SUPABASE_API or "--linked" in rest or "--project-ref" in rest
                    or (pair in SUPABASE_LINKED and "--local" not in rest)):
                continue
        if service not in found:
            found.append(service)
    return found


def note_bypass(command, step):
    # Every call of every session comes here: most name neither CLI.
    if "vercel" not in command and "supabase" not in command:
        return
    try:
        found = broker_bypassed(command)
        if not found:
            return
        import product_secrets
        _rel, _vars, keys = product_secrets.load(root or project_dir())
        kept = {k["service"] for k in keys if k["broker"]}
        for service in found:
            if service in kept:
                note(step, "key-broker", command, BYPASS_NOTE.format(service=service))
    except Exception:  # noqa: BLE001 — a note is never worth a refusal (Unreadable among them)
        pass


try:
    payload = json.load(sys.stdin)
except ValueError:
    # Parsing the input did not work out: we pass rather than ban at random.
    # The same choice as in no-code-in-planning.py, and for the same reason.
    sys.exit(0)
heard(payload)

if payload.get("tool_name") == "Bash":
    command = str((payload.get("tool_input") or {}).get("command", ""))
    _failsafe.CONTEXT["subject"] = command
    # A hook that raises exits non-zero, and Claude Code runs the command
    # anyway: an error here let every ban go. Refused instead, as a command
    # that cannot be parsed is: the step's bans outweigh convenience.
    try:
        reason = refuses(command, step, payload.get("cwd"))
    except Exception as exc:  # noqa: BLE001
        reason = "the ban check failed on this command (%s: %s), so it is refused" % (
            type(exc).__name__, exc)
    if not reason and core_open_refused(command, step):
        deny(CORE_OPEN_NO, step, command, CORE_OPEN_TAIL)
    if not reason and core_send_refused(command):
        deny(CORE_SEND_NO, step, command, CORE_OPEN_TAIL)
    if reason:
        deny(reason, step, command, tail_for(reason))
    note_bypass(command, step)
    question = shared_schema_asks(command)
    if question:
        # Asked of the person at the terminal rather than refused: not our
        # refusal, so not in the friction log either.
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": question,
            }
        }, ensure_ascii=False))
        sys.exit(0)

sys.exit(0)
