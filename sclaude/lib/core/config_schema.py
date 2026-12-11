#!/usr/bin/env python3
#
# The JSON Schema of a product's .sclaude/config.json, published at
# https://sclaude.dev/schema/config.json (site/build.py writes it into docs/).
# A config that names it in "$schema" gets completion, the values a choice
# takes and a warning on a misspelt key in any editor that reads schemas.
#
#   config_schema.py     the schema, as JSON
#
# What each key is for is not written twice: a top-level key's description is
# its section of config.example.json's README (explanations in
# config_menu.py), and a choice's values and their meanings are CHOICES. The
# shape below is what docs/config.md describes; a section the README gains
# without a shape here stops the build, and tests/config-schema.py checks the
# example, the README and what the shell reads against the schema.
#
# The top level takes no key the schema does not know: that is the misspelt
# key the schema is for. Inside a section the same holds where its keys are
# sclaude's (deps, deploy, board, devLogin…); where the names are the
# product's (commands, environments, database.local.env) any name goes.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401  every folder of sclaude/lib on the path
import config_menu  # noqa: E402

ADDRESS = "https://sclaude.dev/schema/config.json"
EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "config.example.json")

STR = {"type": "string"}
STRINGS = {"type": "array", "items": STR}
# Where a product's keys live (secrets.via; secret_ops.py, parse_way).
VIA = {"type": "string", "pattern": "^(sudo|actions|ssh [^ -][^ ]*)$",
       "description": "sudo, ssh <user@host> or actions."}


def strict(properties, **extra):
    return {"type": "object", "properties": properties, "additionalProperties": False, **extra}


def said(text, node=None):
    return {**(node or STR), "description": text}


SHAPES = {
    "commands": {
        "type": "object",
        "additionalProperties": STR,
        "properties": {
            "dev": said("Starts a feature's dev server, told its port in PORT. Absent, `npm run dev`."),
            "e2e": said("The browser suite; against a deployed stage it runs with E2E_BASE_URL set."),
            "smoke": said("The product's few vital paths, run like e2e against a deployment."),
            "e2e:server": said("Serves the built app on the feature's port for the local e2e, "
                               "in place of the dev server, when the same run built it."),
        },
    },
    "regression": strict({
        "local": said("Closes steps 2 and 4 against this machine's dev server.", STRINGS),
        "manual": said("Run instead of `local` when only the manuals changed.", STRINGS),
        "preview": said("Run against the preview deployment before QA.", STRINGS),
        "prod": said("Run against production after the ship.", STRINGS),
        "smoke": said("Run instead of a deployed stage's list where previewRegression or "
                      "prodRegression says smoke.", STRINGS),
    }),
    "testRunner": {**STR, "examples": ["playwright"]},
    "deps": strict({
        "dir": said("The folder the dependencies go to; \"\" for none sclaude handles. Absent, node_modules."),
        "lockfile": said("The file that pins them; \"\" for none. Absent, package-lock.json."),
        "install": said("Installs in place. Absent, npm install."),
        "ci": said("Installs from scratch. Absent, npm ci."),
        "cache": said("A folder their old versions leave behind; \"\" for none. Absent, .next/dev."),
    }),
    "deploy": strict({
        "preview": said("Runs in the feature's tree; the last address it prints is the preview's."),
        "prod": said("Runs in the main checkout once it is up to date with main."),
    }),
    "secrets": {"oneOf": [
        said("A file of KEY=value lines, relative to the main checkout, given to the hosting and database commands alone."),
        strict({
            "file": said("The file of KEY=value lines, relative to the main checkout."),
            "keys": {"type": "object", "additionalProperties": strict({
                "service": {"enum": ["vercel", "supabase"], "description": "The service the key is for."},
                "rights": {"enum": ["read", "write"], "description": "What the key can do."},
                "var": said("Its variable in the file."),
                "as": said("The variable its CLI reads; VERCEL_TOKEN or SUPABASE_ACCESS_TOKEN when absent."),
                "scope": said("The environment it reaches; a protected one, or prod, keeps it from sessions."),
                "broker": {"type": "boolean", "description": "false: sessions use it as asked, outside the per-step rules."},
            }, required=["service", "var"])},
            "vault": said("A preview: the product's id in its vault (vault-admin add)."),
            "via": {"oneOf": [VIA, strict({
                "default": VIA,
                "protected": {**VIA, "description": "The way for production's operations."},
            }, required=["default"])], "description": "A preview: where the keys live — sudo (the vault on this "
                                                       "machine), ssh <user@host> (a vault host) or actions (the "
                                                       "product's GitHub Actions); sclaude asks there instead of "
                                                       "holding them."},
        }, anyOf=[{"required": ["file"]}, {"required": ["via"]}]),
    ]},
    "manuals": {"type": "array", "items": strict({
        "path": said("The page, relative to the repository's root."),
        "what": said("What it describes, in a few words."),
    }, required=["path"])},
    "database": strict({
            "migrations": said("The folder of migration files."),
            "schemaFile": said("The schema snapshot kept in the repository."),
            "historyTable": said("Where the migration tool records what it applied. Name it only if you know it."),
            "promote": said("Applies the migrations to production after the ship."),
            "applyPreview": said("Applies the branch's migrations to the preview's database."),
            "schemaDump": said("Writes the schema file again after a rollback."),
            "local": strict({
                    "environment": said("The name, in `environments`, of the local one."),
                    "exclude": said("The containers a feature does not need.", STRINGS),
                    "setup": said("The command that fills a new stack."),
                    "env": said("Each of your variables, mapped to the `supabase status -o env` key that fills it.",
                                {"type": "object", "additionalProperties": STR}),
                    "cli": said("How the Supabase command line is run. Absent, npx --yes supabase."),
                    "copyFromMain": said("Fill a new stack with a copy of the main local database's data.",
                                         {"type": "boolean"}),
                    "teardown": said("Run before a removed feature's stack goes."),
                    "sweep": said("Run in the main checkout when no feature is in progress."),
            }, description="A Supabase stack of its own for every feature on the local environment."),
    }),
    "board": strict({
        "columns": strict({
            "backlog": said("The column a started feature leaves."),
            "progress": said("The column it enters."),
            "qa": said("Where it goes once the preview is green."),
            "done": said("Where QA passes it; without it QA is not waited for on the board."),
        }),
        "dates": strict({
            "start": said("The issue's date field filled when the feature starts."),
            "end": said("The one filled when it ends."),
        }),
        "issue": strict({
            "label": said("The label a new issue gets."),
            "type": said("The type a new issue gets."),
        }),
    }),
    "metrics": STR,
    "doctor": {"type": "array", "items": strict({
        "what": said("What is checked, as `sclaude doctor` names it."),
        "check": said("Runs in the product's root; exit 0 is ✓."),
        "fix": said("The command to run when it fails."),
    }, required=["check"])},
    "environments": {"type": "object", "additionalProperties": strict({
        "env": said("The .env file, relative to the repository's root (~ allowed)."),
        "protected": said("Real data: no feature is pointed there. The protected one is production.",
                          {"type": "boolean"}),
        "siteUrl": said("Where production answers; the production regression runs against it."),
        "deployed": said("No fixed address, such as previews.", {"type": "boolean"}),
    })},
    "devLogin": strict({"path": said("The product's route for email sign-in links, taking "
                                     "token_hash, type and next.")}, required=["path"]),
    "maintainers": {"type": "array", "items": STR},
    "reviewBlocks": strict({
        "from": said("The changed lines past which a pull request is cut into blocks.",
                     {"type": "integer", "minimum": 1}),
        "size": said("The lines a block holds at most.", {"type": "integer", "minimum": 1}),
    }),
}

# Top-level keys the README explains inside another section rather than as
# one of their own (docs/config.md, "Environments").
OTHER = {
    "envLink": said("The file in a tree your code loads its settings from, which sclaude points at "
                    "the chosen environment's .env file. Absent, .env.local."),
    "envKeys": said("The names of the keys sclaude reads from the .env files, where yours differ.", strict({
        "supabaseUrl": said("Absent, NEXT_PUBLIC_SUPABASE_URL."),
        "database": said("Absent, POSTGRES_URL_NON_POOLING."),
        "secretKey": said("Absent, SUPABASE_SECRET_KEY."),
    })),
    "buildCache": said("The folders a build keeps its settings in, removed when a tree moves to "
                       "another environment. Absent, [\".next\"]; [] for none.", STRINGS),
}


def choice(key):
    values = config_menu.CHOICES[key]
    return {
        "type": "string",
        "enum": [v for v, _ in values],
        "enumDescriptions": [what for _, what in values],
        "default": config_menu.default(key),
    }


def schema(example=EXAMPLE):
    sections = config_menu.explanations(example)
    if not sections:
        sys.exit("config_schema.py: no sections read from %s" % example)
    properties = {
        "$schema": said("This schema's address, for the editor.", {"type": "string", "const": ADDRESS}),
        "README": said("The example's explanations; sclaude reads nothing here.", STRINGS),
    }
    for key, text in sections.items():
        if key in config_menu.CHOICES:
            node = choice(key)
        elif key in SHAPES:
            node = SHAPES[key]
        else:
            sys.exit("config_schema.py: the README explains %r, which has no shape in SHAPES" % key)
        properties[key] = {**node, "description": text}
    for key in list(config_menu.CHOICES) + list(SHAPES):
        if key not in properties:
            sys.exit("config_schema.py: %r is not a section of the example's README" % key)
    properties.update(OTHER)
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "$id": ADDRESS,
        "title": "sclaude's config of a product (.sclaude/config.json)",
        "description": "What sclaude knows about a product. Every key is optional; "
                       "https://github.com/personalautomation/SClaude/blob/main/docs/config.md explains each.",
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }


def text():
    return json.dumps(schema(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    sys.stdout.write(text())
