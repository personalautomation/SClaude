#!/usr/bin/env python3
#
# Working out what a project can tell us about itself, so the wizard asks as
# little as possible.
#
# The questions sclaude needs answered — which checks make up a regression,
# where the manuals live, what production's address is, where the migrations
# are — mostly have answers lying in the repository already: in package.json's
# scripts, in the directory layout, in whatever config the project keeps about
# its own environments. A wizard that asked all of them from scratch would be
# asking a person to retype what the machine can read.
#
# So this proposes, and the wizard confirms. Everything here is a guess offered
# for correction, never a decision: a wrong guess accepted in silence is worse
# than a question, and the shell side prints each one before it is taken.
#
# Prints a JSON object on stdout. Silent and `{}` on anything unknown — a
# project with no package.json is not an error, it is a project the wizard will
# have to ask about.
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401  every folder of sclaude/lib on the path
import config_schema  # noqa: E402  the address of the schema the file names
from pr_context import gh_json  # noqa: E402  None on any failure of gh

# The regression parts sclaude understands, in the order they are worth running:
# the cheap and local first, so a typo fails in seconds rather than after a
# build. The names are sclaude's; the commands behind them are the project's.
#
# Each entry is (part, [candidate script names]). The first script a project
# actually has wins.
KNOWN_PARTS = [
    ("typecheck", ["typecheck", "type-check", "tsc"]),
    ("lint", ["lint"]),
    # The unit tests, whatever runs them: `test` is the name npm itself gives
    # the script (`npm test`). Checked in unit_script below, since a `test`
    # may be npm's placeholder or the browser suite under its plain name.
    ("unit", ["test:unit", "unit", "test"]),
    ("build", ["build"]),
    ("migrations", ["check:migrations"]),
    ("schema", ["db:schema"]),
    ("e2e", ["test:e2e", "e2e", "test:playwright"]),
]

# What a deployed stage runs, and it is a subset rather than a separate set: a
# preview or production stage asks what a browser sees and nothing more. The
# build of that commit has already happened on the host's side, and the checks
# that write to the database refuse a protected environment outright.
#
# The local stage runs these too — `e2e` against this machine's dev server is
# the whole point of having a suite — so a part named here appears in both
# lists rather than moving out of the first.
DEPLOYED_PARTS = ("e2e",)

# What runs when nothing but the manuals changed since the last green local
# run: the checks that read the code. A manual is code too — a typo in it breaks
# the build. The browser suite is left out (docs/config.md, `regression`, says
# what that misses), and none of these needs the dev server or the database,
# which that shorter run does not bring up.
MANUAL_PARTS = ("typecheck", "lint", "build")

# Where a project might keep the two manuals. The pair is what step 1 reads
# before it guesses at the scope, and step 3 updates in the same pull request.
MANUAL_HINTS = [
    ("app/help/page.tsx", "user-facing — what a person can do"),
    ("app/help/technical/page.tsx", "technical — where things apply"),
    ("docs/help.md", "user-facing — what a person can do"),
    ("docs/technical.md", "technical — where things apply"),
]

# Directories a migration tool would use.
MIGRATION_HINTS = [
    "supabase/migrations",
    "prisma/migrations",
    "db/migrate",
    "migrations",
]

# Files that might name the production host, and the paths inside them to try.
# A project that keeps this somewhere else is asked.
PROD_HINTS = [
    ("config/environments.json", ("prod", "siteUrl")),
    ("config/environments.json", ("production", "siteUrl")),
    ("config/environments.json", ("prod", "url")),
]

def scripts(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
            found = json.load(fh).get("scripts")
    except (OSError, ValueError, AttributeError):
        return {}
    return found if isinstance(found, dict) else {}


# What `npm init` writes into a new package.json's `test`: a script that fails
# on purpose, which as a regression part would turn every run red.
NPM_PLACEHOLDER = "no test specified"


def unit_script(have, name):
    """Whether the script `name` is the project's unit tests.

    The plain `test` is passed over when it is npm's placeholder, or when it is
    the browser suite itself — a browser runner, the same command as an e2e
    script, or one that runs it: proposed as `unit` too, the suite would run twice, the second time
    without the address it is given as `e2e`.
    """
    body = str(have.get(name, ""))
    if NPM_PLACEHOLDER in body:
        return False
    if name != "test":
        return True
    # A browser runner named anywhere in the plain `test`: most likely the e2e
    # suite under that name, whatever wraps it. One only named among a unit
    # runner's options is passed over too — the safe side: a unit part the
    # person adds to the proposal, rather than the browser suite run twice.
    if re.search(r"\b(playwright|cypress)\b", body):
        return False
    e2e = dict(KNOWN_PARTS)["e2e"]
    for other in e2e:
        if other not in have:
            continue
        if body.strip() == str(have[other]).strip():
            return False
        if re.search(r"\brun(-script)?\s+%s(\s|$)" % re.escape(other), body):
            return False
    return True


def guess_regression(root):
    """The parts this project has a script for, split by stage."""
    have = scripts(root)
    commands, local, deployed = {}, [], []
    for part, candidates in KNOWN_PARTS:
        for name in candidates:
            if name not in have:
                continue
            if part == "unit" and not unit_script(have, name):
                continue
            # `db:schema` writes the snapshot unless it is told to check, and a
            # regression that rewrote one would be reporting on a file it had
            # just changed. The flag is sclaude's, not the project's.
            commands[part] = "npm run %s%s" % (name, " -- --check" if part == "schema" else "")
            local.append(part)
            if part in DEPLOYED_PARTS:
                deployed.append(part)
            break
    return commands, local, deployed


def guess_manuals(root):
    out = []
    for path, what in MANUAL_HINTS:
        if os.path.isfile(os.path.join(root, path)):
            out.append({"path": path, "what": what})
    return out


def guess_migrations(root):
    for path in MIGRATION_HINTS:
        full = os.path.join(root, path)
        if os.path.isdir(full):
            try:
                if any(name.endswith(".sql") for name in os.listdir(full)):
                    return path
            except OSError:
                continue
    return ""


def guess_prod_url(root):
    for path, keys in PROD_HINTS:
        try:
            with open(os.path.join(root, path), encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        node = data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                node = None
                break
            node = node[key]
        if isinstance(node, str) and node.startswith("http"):
            return node
    return ""


# Where a schema snapshot might live. It is committed alongside the migrations
# that produced it, and a rollback regenerates it.
SCHEMA_HINTS = ["supabase/schema.sql", "db/schema.sql", "prisma/schema.prisma"]


def guess_promote(root):
    """The commands that put migrations into production, if the project has them."""
    have = scripts(root)
    out = {}
    # The table a migration tool keeps its record in. Named only when the tool
    # is recognised: a guessed table that a rollback then deletes from is worse
    # than no deletion at all.
    if os.path.isdir(os.path.join(root, "supabase")):
        out["historyTable"] = "supabase_migrations.schema_migrations"
    for path in SCHEMA_HINTS:
        if os.path.isfile(os.path.join(root, path)):
            out["schemaFile"] = path
            break
    for key, names in (("promote", ["db:promote"]),
                       ("schemaDump", ["db:schema"])):
        for name in names:
            if name in have:
                out[key] = "npm run %s" % name
                break
    return out


# The product's environments, one for each .env.<name> file at its root: the
# file is the environment (envs.py). `prod` and `production` are proposed
# protected, with the address guess_prod_url finds; everything else is for the
# person to confirm, like the rest of the proposal.
PROTECTED_NAMES = ("prod", "production")


def guess_environments(root):
    out = {}
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for file in names:
        if not file.startswith(".env.") or file.endswith((".example", ".local")):
            continue
        name = file[len(".env."):]
        if not name or not os.path.isfile(os.path.join(root, file)):
            continue
        entry = {"env": file}
        if name == "preview":
            # Deployments with no fixed address: not where a local server runs.
            entry["deployed"] = True
        if name in PROTECTED_NAMES:
            entry["protected"] = True
            url = guess_prod_url(root)
            if url:
                entry["siteUrl"] = url
        out[name] = entry
    return out


# Which of a board's columns plays which part, by the words people use for
# them. The first option matching a role wins; a board with none of them simply
# leaves that role out, which means sclaude will not make that move.
BOARD_ROLES = [
    ("backlog", re.compile(r"backlog|to ?do|todo|new|ready", re.I)),
    ("progress", re.compile(r"in ?progress|doing|started|active", re.I)),
    ("qa", re.compile(r"\bqa\b|testing|to verify|verif", re.I)),
    ("done", re.compile(r"^done$|complete|closed|shipped", re.I)),
]
DATE_ROLES = [
    ("start", re.compile(r"start", re.I)),
    ("end", re.compile(r"target|end|due|finish", re.I)),
]


def origin_repo(root):
    """(owner, name) of the repository's origin on GitHub, or None."""
    try:
        url = subprocess.run(["git", "-C", root, "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?\s*$", url)
    return found.groups() if found else None


def guess_board(root):
    """The board's column and date names, read from GitHub through gh.

    Only the names that match a role are proposed, and all of it is shown before
    it is written: a board is a team's own vocabulary, and a wrong guess here
    would move issues into a column nobody meant.
    """
    where = origin_repo(root)
    if not where:
        return {}
    owner, name = where
    data = gh_json(["api", "graphql", "-f", "owner=" + owner, "-f", "name=" + name,
                    "-f", "query="
                    "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){"
                    "projectsV2(first:5){nodes{field(name:\"Status\"){"
                    "... on ProjectV2SingleSelectField{options{name}}}}}"
                    "issueFields(first:50){nodes{... on IssueFieldDate{name dataType}}}}}"],
                   timeout=20)
    repo = ((data or {}).get("data") or {}).get("repository") or {}
    board = {}

    options = []
    for project in (repo.get("projectsV2") or {}).get("nodes") or []:
        options = [o["name"] for o in ((project or {}).get("field") or {}).get("options") or []]
        if options:
            break
    columns = {}
    for role, pattern in BOARD_ROLES:
        match = next((o for o in options if pattern.search(o)
                      and o not in columns.values()), None)
        if match:
            columns[role] = match
    if columns:
        board["columns"] = columns

    dates = {}
    fields = [f.get("name") for f in (repo.get("issueFields") or {}).get("nodes") or []
              if (f or {}).get("dataType") == "DATE"]
    for role, pattern in DATE_ROLES:
        match = next((f for f in fields if f and pattern.search(f)
                      and f not in dates.values()), None)
        if match:
            dates[role] = match
    if dates:
        board["dates"] = dates
    return board


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    commands, local, deployed = guess_regression(root)

    proposal = {
        "commands": commands,
        "regression": {},
        "manuals": guess_manuals(root),
        "database": {},
    }
    if local:
        proposal["regression"]["local"] = local
    if deployed:
        proposal["regression"]["preview"] = list(deployed)
        proposal["regression"]["prod"] = list(deployed)
    manual = [p for p in local if p in MANUAL_PARTS]
    if manual and proposal["manuals"]:
        proposal["regression"]["manual"] = manual

    environments = guess_environments(root)
    if environments:
        proposal["environments"] = environments

    migrations = guess_migrations(root)
    if migrations:
        proposal["database"]["migrations"] = migrations
    promote = guess_promote(root)
    if promote:
        proposal["database"].update(promote)

    # SCLAUDE_INIT_OFFLINE is for benches: the guess asks GitHub, and a test of
    # the rest of the wizard has no business on the network.
    if not os.environ.get("SCLAUDE_INIT_OFFLINE"):
        board = guess_board(root)
        if board:
            proposal["board"] = board

    # Empty sections are dropped rather than written as `{}`: a config should
    # say what the project has, and an empty object invites somebody to fill it
    # in when the honest answer may be that there is nothing to fill.
    proposal = {key: value for key, value in proposal.items() if value}

    # The schema's address first, so the file opens in an editor with its
    # keys completed and a misspelt one marked (config_schema.py). Not on
    # an empty proposal, which project_init reads as nothing worked out.
    if proposal:
        proposal = {"$schema": config_schema.ADDRESS, **proposal}

    sys.stdout.write(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
