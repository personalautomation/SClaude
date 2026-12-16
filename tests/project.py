#!/usr/bin/env python3
#
# A test bench for the project's own config.
#
# The orchestrator used to carry one product's answers inside it: the
# regression's parts and their npm scripts, the manuals' paths, production's
# address, the migrations directory. They now live in `.sclaude/config.json` at the
# root of whichever repository sclaude is run from, and what is guarded here is
# the property that made the move worth making — **no default is this product's
# answer**. A reintroduced fallback would work silently in the wrong repository,
# which is worse than refusing.
#
# The other half is the wizard. A repository with no config is offered one built
# from what is already there, and the guesses must be right for a project that
# is not this one: the bench builds a small foreign project — a different
# bundler, manuals as markdown, no database — and checks what comes back.
#
# Run it with: python3 tests/project.py
import json
import os
import shutil
import shlex
import subprocess
import sys
import tempfile


def _cfg(path):
    """The path of a product's config, its .sclaude/ folder made first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, check_true, finish  # noqa: E402


def run_bash(script, cwd, modules=("core/io", "core/ui", "core/state", "core/project", "core/environment")):
    body = "set -uo pipefail\n"
    body += 'BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; BLUE=""; OFF=""\n'
    for name in modules:
        body += 'source "%s/%s.sh"\n' % (LIB, name)
    body += ('die()  { echo "$*" >&2; exit 1; }\n'
             'warn() { echo "$*" >&2; }\n'
             'info() { echo "$*"; }\n'
             'say()  { echo "$*"; }\n'
             'LIB="%s"\n' % LIB)
    body += script
    out = subprocess.run(["bash", "-c", body], cwd=cwd, capture_output=True,
                         text=True, timeout=30)
    return out.stdout, out.stderr, out.returncode


def detect(root):
    out = subprocess.run([sys.executable, os.path.join(LIB, "core", "project_init.py"), root],
                         capture_output=True, text=True, timeout=30,
                         env=dict(os.environ, SCLAUDE_INIT_OFFLINE="1"))
    try:
        return json.loads(out.stdout)
    except ValueError:
        return {}


tmp = tempfile.mkdtemp()
try:
    # --- reading a config ----------------------------------------------------

    proj = os.path.join(tmp, "proj")
    os.makedirs(proj)
    with open(_cfg(os.path.join(proj, ".sclaude/config.json")), "w") as fh:
        json.dump({
            "commands": {"typecheck": "pnpm typecheck", "e2e": "pnpm e2e"},
            "regression": {"local": ["typecheck", "e2e"], "preview": ["e2e"]},
            "manuals": [{"path": "docs/a.md", "what": "one"}],
            "environments": {"prod": {"env": ".env.prod", "protected": True,
                                      "siteUrl": "https://example.test"}},
            "database": {"migrations": "db/migrations"},
        }, fh)

    out, _, _ = run_bash('REPO=%s; project_regression_parts local' % proj, tmp)
    check("parts-local", out.strip(), "typecheck e2e")
    out, _, _ = run_bash('REPO=%s; project_regression_parts preview' % proj, tmp)
    check("parts-preview", out.strip(), "e2e")
    # A stage the project does not describe answers nothing rather than
    # borrowing another stage's list.
    out, _, _ = run_bash('REPO=%s; project_regression_parts prod' % proj, tmp)
    check("parts-undeclared-stage-is-empty", out.strip(), "")

    out, _, _ = run_bash('REPO=%s; project_command typecheck' % proj, tmp)
    check("command-read", out.strip(), "pnpm typecheck")

    # Production with no suite by the project's word — no list, or none —
    # and not when the config cannot be read, which empties the list too.
    declined = 'REPO=%s; project_prod_suite_declined && echo yes || echo no'
    out, _, _ = run_bash(declined % proj, tmp)
    check("prod-declined-no-list", out.strip(), "yes")
    broken = os.path.join(tmp, "broken")
    with open(_cfg(os.path.join(broken, ".sclaude/config.json")), "w") as fh:
        fh.write("{ not json")
    out, _, _ = run_bash(declined % broken, tmp)
    check("prod-not-declined-unreadable", out.strip(), "no")
    out, _, _ = run_bash(declined % os.path.join(tmp, "nowhere"), tmp)
    check("prod-not-declined-missing", out.strip(), "no")

    # --- what a deployed stage runs: previewRegression / prodRegression -----
    modes = os.path.join(tmp, "modes")
    def stage_parts(cfg, stage):
        with open(_cfg(os.path.join(modes, ".sclaude/config.json")), "w") as fh:
            json.dump(dict({"commands": {"e2e": "x", "smoke": "x --grep @smoke", "lint": "l"},
                            "regression": {"local": ["lint", "e2e"], "preview": ["e2e"],
                                           "prod": ["e2e"], "smoke": ["smoke"]}}, **cfg), fh)
        out, _, _ = run_bash('REPO=%s; project_regression_parts %s; '
                             'echo "[$(project_stage_regression_word %s)]"' % (modes, stage, stage), tmp)
        return out.strip().splitlines()
    check("mode-absent-full", stage_parts({}, "preview"), ["e2e", "[]"])
    check("mode-unknown-full", stage_parts({"prodRegression": "most"}, "prod"), ["e2e", "[]"])
    check("mode-smoke-preview", stage_parts({"previewRegression": "smoke"}, "preview"), ["smoke", "[smoke]"])
    check("mode-smoke-prod-only", (stage_parts({"prodRegression": "smoke"}, "prod"),
                                   stage_parts({"prodRegression": "smoke"}, "preview")),
          (["smoke", "[smoke]"], ["e2e", "[]"]))
    check("mode-none", stage_parts({"previewRegression": "none"}, "preview"), ["[]"])
    stage_parts({"previewRegression": "smoke"}, "preview")
    out, _, _ = run_bash('REPO=%s; echo "[$(project_regression_added preview)]"' % modes, tmp)
    check("mode-smoke-adds-nothing", out.strip(), "[]")
    check("mode-local-untouched", stage_parts({"previewRegression": "none", "prodRegression": "none"}, "local"),
          ["lint e2e", "[]"])
    stage_parts({"prodRegression": "none"}, "prod")
    out, _, _ = run_bash('REPO=%s; project_prod_suite_declined && echo yes || echo no' % modes, tmp)
    check("prod-declined-none", out.strip(), "yes")
    # A list, but production has no address to run it against: nothing can
    # run there, and the feature goes on to its end as with none.
    stage_parts({"environments": {"prod": {"env": ".env.prod", "protected": True}}}, "prod")
    out, _, _ = run_bash('REPO=%s; project_prod_suite_declined && echo yes || echo no' % modes, tmp)
    check("prod-declined-without-a-site", out.strip(), "yes")
    # No production singled out at all: nobody said there is none.
    for envs, name in (({}, "none"),
                       ({"a": {"env": ".env.a", "protected": True}, "b": {"env": ".env.b", "protected": True}}, "two")):
        stage_parts({"environments": envs}, "prod")
        out, _, _ = run_bash('REPO=%s; project_prod_suite_declined && echo yes || echo no' % modes, tmp)
        check("prod-not-declined-no-production-%s" % name, out.strip(), "no")
    stage_parts({"environments": {"prod": {"env": ".env.prod", "protected": True,
                                           "siteUrl": "https://example.com"}}}, "prod")
    out, _, _ = run_bash('REPO=%s; project_prod_suite_declined && echo yes || echo no' % modes, tmp)
    check("prod-not-declined-with-a-list", out.strip(), "no")
    nosmoke = {"previewRegression": "smoke",
               "regression": {"local": ["e2e"], "preview": ["e2e"]}}
    check("mode-smoke-undeclared-is-full", stage_parts(nosmoke, "preview"),
          ["e2e", "[smoke — none declared, the full list]"])
    # demo: on unless it says off, and step 2's prompt asks for one only then.
    for cfg, want in (({}, "on"), ({"demo": "off"}, "off"), ({"demo": "no"}, "on")):
        with open(_cfg(os.path.join(modes, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)
        out, _, _ = run_bash('REPO=%s; project_demo_mode' % modes, tmp)
        check("demo-mode-%s" % cfg.get("demo", "absent"), out.strip(), want)
    for demo, want in (("1", True), ("", False)):
        text = subprocess.run([sys.executable, os.path.join(LIB, "cycle", "render_prompt.py"),
                               os.path.join(LIB, "..", "prompts", "code.md"),
                               os.path.join(LIB, "..", "prompts")],
                              capture_output=True, text=True,
                              env=dict(os.environ, SCLAUDE_V_DEMO=demo, SCLAUDE_V_FEATURE="x")).stdout
        check("code-prompt-demo-%s" % bool(demo),
              ("/sdemo" in text, "the demo's link" in text, "the work in this session is done" in text),
              (want, want, True))
    for cfg, want in (({}, "on"), ({"simplify": "off"}, "off"), ({"simplify": "no"}, "on")):
        with open(_cfg(os.path.join(modes, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)
        out, _, _ = run_bash('REPO=%s; project_simplify_mode' % modes, tmp)
        check("simplify-mode-%s" % cfg.get("simplify", "absent"), out.strip(), want)
    for simplify, want in (("1", True), ("", False)):
        text = subprocess.run([sys.executable, os.path.join(LIB, "cycle", "render_prompt.py"),
                               os.path.join(LIB, "..", "prompts", "code.md"),
                               os.path.join(LIB, "..", "prompts")],
                              capture_output=True, text=True,
                              env=dict(os.environ, SCLAUDE_V_SIMPLIFY=simplify, SCLAUDE_V_FEATURE="x", SCLAUDE_V_NOT_IN_PARTS="1",
                                       SCLAUDE_V_BASE="main")).stdout
        check("code-prompt-simplify-%s" % bool(simplify),
              ("/simplify" in text, "git diff main...HEAD" in text,
               "what `/simplify` changed" in text, "the work in this session is done" in text),
              (want, want, want, True))
    for cfg, want in (({}, "ask"), ({"ship": "auto"}, "auto"), ({"ship": "off"}, "off"), ({"ship": "yes"}, "ask")):
        with open(_cfg(os.path.join(modes, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)
        out, _, _ = run_bash('REPO=%s; project_ship_mode' % modes, tmp)
        check("ship-mode-%s" % want + ("-" + cfg.get("ship", "absent")), out.strip(), want)
    out, _, _ = run_bash('REPO=%s; project_prod_url' % proj, tmp)
    check("prod-url-read", out.strip(), "https://example.test")
    out, _, _ = run_bash('REPO=%s; project_migrations_dir' % proj, tmp)
    check("migrations-dir-read", out.strip(), "db/migrations")

    # A key the project does not carry answers empty and non-zero — the callers
    # read that as "we do not know", which is never the same as a default.
    out, _, rc = run_bash('REPO=%s; project_command nosuch' % proj, tmp)
    check("unknown-command-is-empty", out.strip(), "")
    check("unknown-command-refuses", rc != 0, True)
    out, _, rc = run_bash('REPO=%s; project_db_url_var' % proj, tmp)
    check("unknown-section-is-empty", out.strip(), "")

    # The main checkout's config is every feature's: a key set there by hand
    # reaches each of them. A worktree's copy answers only a key the main
    # checkout lacks — a feature in flight adding it.
    wt = os.path.join(tmp, "proj-feature")
    os.makedirs(wt)
    with open(_cfg(os.path.join(wt, ".sclaude/config.json")), "w") as fh:
        json.dump({"commands": {"typecheck": "from-the-worktree", "fresh": "only-here"}}, fh)
    out, _, _ = run_bash('REPO=%s; project_command typecheck %s' % (proj, wt), tmp)
    check("main-config-wins", out.strip(), "pnpm typecheck")
    out, _, _ = run_bash('REPO=%s; project_get commands.fresh %s' % (proj, wt), tmp)
    check("worktree-adds-a-key-main-lacks", out.strip(), "only-here")
    # A command the branch changed is the branch's: its code needs it. One it
    # left alone is still main's, edits by hand in the main checkout included.
    repo = os.path.join(tmp, "git-main")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def g(cwd, *a):
        subprocess.run(["git", "-C", cwd] + list(a), check=True, env=env,
                       capture_output=True)

    def put(root, cfg):
        with open(_cfg(os.path.join(root, ".sclaude/config.json")), "w") as fh:
            json.dump(cfg, fh)

    os.makedirs(repo)
    g(repo, "init", "-q", "-b", "main")
    put(repo, {"commands": {"build": "old build", "lint": "lint"},
               "database": {"local": {"cli": "tool@1"}}})
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "base")
    tree = os.path.join(tmp, "git-feature")
    g(repo, "worktree", "add", "-q", "-b", "feat", tree)
    put(tree, {"commands": {"build": "new build", "lint": "lint"},
               "database": {"local": {"cli": "tool@2"}}})
    g(tree, "commit", "-q", "-am", "the branch needs a new build and tool")
    put(repo, {"commands": {"build": "old build", "lint": "lint --fixed"},
               "database": {"local": {"cli": "tool@1"}}})
    out, _, _ = run_bash('REPO=%s; project_command build %s' % (repo, tree), tmp)
    check("branch-changed-command-is-the-branchs", out.strip(), "new build")
    out, _, _ = run_bash('REPO=%s; project_command lint %s' % (repo, tree), tmp)
    check("branch-left-command-is-mains", out.strip(), "lint --fixed")
    out, _, _ = run_bash('REPO=%s; project_tree_first database.local.cli %s' % (repo, tree), tmp)
    check("branch-pinned-tool-is-the-branchs", out.strip(), "tool@2")

    # A whole section read at once comes from where it is: main's when it has
    # one, the worktree's when only that one does.
    out, _, _ = run_bash('REPO=%s; project_config_with commands %s' % (proj, wt), tmp)
    check("section-from-main", out.strip(), os.path.join(proj, ".sclaude/config.json"))
    out, _, _ = run_bash('REPO=%s; project_config_with database.local %s' % (proj, wt), tmp)
    check("section-main-lacks-from-nowhere", out.strip(), os.path.join(proj, ".sclaude/config.json"))
    with open(os.path.join(wt, ".sclaude/config.json"), "w") as fh:
        json.dump({"commands": {"fresh": "only-here"}, "database": {"local": {"env": {}}}}, fh)
    out, _, _ = run_bash('REPO=%s; project_config_with database.local %s' % (proj, wt), tmp)
    check("section-main-lacks-from-the-worktree", out.strip(), os.path.join(wt, ".sclaude/config.json"))

    # A regression stage: main's list, with what the branch's list adds in
    # its place there; a part the branch drops still runs; without a copy of
    # its own, or with none for the stage, main's list as it is.
    with open(os.path.join(wt, ".sclaude/config.json"), "w") as fh:
        json.dump({"commands": {"unit": "u", "types": "t"},
                   "regression": {"local": ["unit", "types", "e2e"], "preview": ["e2e"]}}, fh)
    out, _, _ = run_bash('REPO=%s; project_regression_parts local %s' % (proj, wt), tmp)
    check("branch-adds-in-place", out.strip(), "unit types typecheck e2e")
    out, _, _ = run_bash('REPO=%s; project_regression_added local %s' % (proj, wt), tmp)
    check("branch-added-named", out.strip(), "unit types")
    with open(os.path.join(wt, ".sclaude/config.json"), "w") as fh:
        json.dump({"regression": {"local": ["typecheck", "lint"]}}, fh)
    out, _, _ = run_bash('REPO=%s; project_regression_parts local %s' % (proj, wt), tmp)
    check("branch-drop-still-runs", out.strip(), "typecheck lint e2e")
    out, _, _ = run_bash('REPO=%s; project_regression_parts preview %s' % (proj, wt), tmp)
    check("branch-without-stage-main-list", out.strip(), "e2e")
    out, _, _ = run_bash('REPO=%s; project_regression_added preview %s' % (proj, wt), tmp)
    check("branch-without-stage-adds-nothing", out.strip(), "")
    out, _, _ = run_bash('REPO=%s; project_regression_parts local' % proj, tmp)
    check("no-worktree-main-list", out.strip(), "typecheck e2e")

    # --- no config at all ----------------------------------------------------
    #
    # The whole point of the move: absence, not this product's answers.

    bare = os.path.join(tmp, "bare")
    os.makedirs(bare)
    for call, name in (("project_regression_parts local", "parts"),
                       ("project_command typecheck", "command"),
                       ("project_prod_url", "prod-url"),
                       ("project_migrations_dir", "migrations"),
                       ("project_db_url_file", "db-file")):
        out, _, _ = run_bash('REPO=%s; %s' % (bare, call), tmp)
        check("bare-%s-is-empty" % name, out.strip(), "")

    # Nothing about this product may survive as a default anywhere in the
    # library. These are the exact strings that used to be written into it, and
    # a comment mentioning them is fine — a line of code is not.
    for module, needles in (
            ("ship/regression.sh", [".vercel.app", "REGRESSION_LOCAL_PARTS="]),
            ("ship/deploy.sh", ["supabase/migrations"]),
            ("ship/vercel.sh", ["supabase/migrations"]),
            ("ship/shipped.sh", ["supabase/migrations"]),
            ("ship/rollback.sh", ["POSTGRES_URL_NON_POOLING", ".env.prod"]),
    ):
        path = os.path.join(LIB, module)
        with open(path, encoding="utf-8") as fh:
            code = [line for line in fh
                    if not line.strip().startswith("#")]
        for needle in needles:
            check_true("no-default-%s-in-%s" % (needle[:18], module),
                       not any(needle in line for line in code))

    # --- the wizard's guesses ------------------------------------------------
    #
    # A project that is deliberately not this one: a different bundler, manuals
    # as markdown, no database, no environments file.

    foreign = os.path.join(tmp, "foreign")
    os.makedirs(os.path.join(foreign, "docs"))
    with open(os.path.join(foreign, "package.json"), "w") as fh:
        json.dump({"scripts": {"typecheck": "tsc --noEmit", "lint": "eslint",
                               "build": "vite build", "test": "vitest",
                               "test:e2e": "playwright test"}}, fh)
    for name in ("help.md", "technical.md"):
        with open(os.path.join(foreign, "docs", name), "w") as fh:
            fh.write("# x\n")

    guess = detect(foreign)
    # The unit tests are found under npm's own name for them, `test`,
    # whatever runner is behind it, and run before the build.
    check("foreign-local-parts", guess["regression"]["local"],
          ["typecheck", "lint", "unit", "build", "e2e"])
    check("foreign-unit-command", guess["commands"]["unit"], "npm run test")
    check("foreign-deployed-parts", guess["regression"]["preview"], ["e2e"])
    # The manual-only run is proposed only alongside manuals, and holds the
    # checks that read the code — not e2e, which needs the dev server.
    check("foreign-manual-parts", guess["regression"]["manual"],
          ["typecheck", "lint", "build"])
    check("foreign-command", guess["commands"]["build"], "npm run build")
    check("foreign-manuals",
          [m["path"] for m in guess["manuals"]],
          ["docs/help.md", "docs/technical.md"])
    # Nothing was invented for what this project does not have. An empty section
    # is dropped rather than written, so a reader is not invited to fill in
    # something whose honest answer is "there is none".
    check("foreign-no-database", "database" in guess, False)
    check("foreign-no-environments", "environments" in guess, False)

    # e2e belongs to both stages rather than moving out of the local one: a
    # suite against this machine's dev server is the point of having one.
    check_true("e2e-is-local-too", "e2e" in guess["regression"]["local"])

    # A `test` that is not the unit tests is not proposed as them: npm's
    # placeholder fails on purpose, and a `test` that is the browser suite
    # (the same command, or one running it) would run it twice.
    for label, test in (("placeholder", 'echo "Error: no test specified" && exit 1'),
                        ("same-as-e2e", "playwright test"),
                        ("runs-e2e", "npm run test:e2e"),
                        ("a-browser-runner", "npx playwright test --project=chromium")):
        other = os.path.join(tmp, "unit-" + label)
        os.makedirs(other)
        with open(os.path.join(other, "package.json"), "w") as fh:
            scripts = {"test": test}
            if label != "a-browser-runner":
                scripts["test:e2e"] = "playwright test"
            json.dump({"scripts": scripts}, fh)
        check("unit-not-proposed-" + label, "unit" in (detect(other).get("regression") or {}).get("local", []), False)
    # The runner named as an option of the unit runner is still unit tests.
    other = os.path.join(tmp, "unit-mentions-a-runner")
    os.makedirs(other)
    with open(os.path.join(other, "package.json"), "w") as fh:
        json.dump({"scripts": {"test": "vitest run --exclude playwright/**"}}, fh)
    check("unit-mentioning-a-runner-proposed", detect(other)["commands"].get("unit"), "npm run test")
    # A named unit script wins over the plain `test`.
    named = os.path.join(tmp, "unit-named")
    os.makedirs(named)
    with open(os.path.join(named, "package.json"), "w") as fh:
        json.dump({"scripts": {"test": "npm run test:unit && npm run test:e2e",
                               "test:unit": "jest"}}, fh)
    check("unit-named-script", detect(named)["commands"].get("unit"), "npm run test:unit")

    # A project with nothing recognisable proposes nothing, and the wizard says
    # so rather than writing an empty file that looks configured.
    empty = os.path.join(tmp, "empty")
    os.makedirs(empty)
    check("nothing-recognised", detect(empty), {})

    # A schema part is always asked to check rather than to write: `db:schema`
    # rewrites the snapshot unless told otherwise, and a regression that
    # rewrote one would be reporting on a file it had just changed.
    withdb = os.path.join(tmp, "withdb")
    os.makedirs(os.path.join(withdb, "supabase", "migrations"))
    with open(os.path.join(withdb, "package.json"), "w") as fh:
        json.dump({"scripts": {"db:schema": "bash dump.sh",
                               "db:promote": "node promote.mjs",
                               "db:preview": "node apply.mjs preview"}}, fh)
    with open(os.path.join(withdb, "supabase", "migrations", "0001.sql"), "w") as fh:
        fh.write("create table t (id int);\n")
    guess = detect(withdb)
    check_true("schema-part-checks-only",
               "--check" in guess["commands"]["schema"])
    check("migrations-dir-guessed", guess["database"]["migrations"],
          "supabase/migrations")
    check_true("history-table-named-when-known",
               guess["database"].get("historyTable"))
    # The promote's own command is the project's, not a guess at npm's name.
    check("promote-guessed", guess["database"]["promote"], "npm run db:promote")
    # The preview apply is not guessed: it writes to a database, and a
    # `db:preview` may just as well be a dry run.
    check_true("apply-preview-never-guessed",
               "applyPreview" not in guess["database"])

    # --- the example file ----------------------------------------------------
    #
    # It is what the wizard points at when it cannot work anything out, so it
    # has to be valid and it has to parse into what the readers expect.

    with open(os.path.join(ROOT, "sclaude", "config.example.json"),
              encoding="utf-8") as fh:
        example = json.load(fh)
    for key in ("commands", "regression", "manuals", "environments", "database"):
        check_true("example-has-%s" % key, key in example)
    # Every part the example's stages name has a command, which is the rule the
    # run enforces at run time.
    for stage in ("local", "preview", "prod"):
        for part in example["regression"].get(stage, []):
            check_true("example-command-for-%s" % part,
                       bool(example["commands"].get(part)))
    # A manual entry is {path, what}: the reader takes `path` and would
    # otherwise put a dict where a string belongs.
    for entry in example["manuals"]:
        check_true("example-manual-has-a-path", bool(entry.get("path")))

    # The example must be copyable as it stands, so nothing inside the sections
    # the readers walk may be commentary. The prose lives in one top-level key.
    check_true("example-prose-is-top-level", isinstance(example.get("README"), list))
    for key in ("commands", "regression", "environments", "database"):
        check("example-%s-has-no-prose" % key,
              any(k.startswith("_") or k == "README" for k in example[key]), False)

    # --- the board guess -----------------------------------------------------
    #
    # gh is replaced by a canned answer: what is under test is which option is
    # taken for which role, and that a board with no such option leaves the
    # role out rather than inventing it.
    sys.path.insert(0, LIB)
    import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
    import project_init
    board_repo = os.path.join(tmp, "board")
    os.makedirs(board_repo)
    subprocess.run(["git", "init", "-q", board_repo], check=True)
    subprocess.run(["git", "-C", board_repo, "remote", "add", "origin",
                    "git@github.com:acme/app.git"], check=True)
    asked = []

    def canned(options, fields):
        def fake(args, **_):
            asked.append(args)
            return {"data": {"repository": {
                "projectsV2": {"nodes": [{"field": None},
                                         {"field": {"options": [{"name": o} for o in options]}}]},
                "issueFields": {"nodes": [{"name": n, "dataType": t} for n, t in fields]}}}}
        return fake

    project_init.gh_json = canned(
        ["Todo", "Doing", "Testing", "Done"],
        [("Kickoff start", "DATE"), ("Due", "DATE"), ("Start", "TEXT")])
    check("board-guess-roles", project_init.guess_board(board_repo),
          {"columns": {"backlog": "Todo", "progress": "Doing", "qa": "Testing",
                       "done": "Done"},
           "dates": {"start": "Kickoff start", "end": "Due"}})
    check_true("board-guess-asks-the-origin-repo",
               any("owner=acme" in a and "name=app" in a for a in asked))
    project_init.gh_json = canned(["Inbox", "Doing"], [])
    check("board-guess-leaves-unknown-roles-out",
          project_init.guess_board(board_repo), {"columns": {"progress": "Doing"}})
    project_init.gh_json = lambda args, **_: None
    check("board-guess-silent-without-gh", project_init.guess_board(board_repo), {})

    # command_missing: the first word of a plain command line (no assignment,
    # path or shell syntax: those are the caller's to run as they are),
    # said when this process cannot find it — the npx or npm a start ran
    # without, which surfaced only as a migration and a server that failed.
    for line, want_out, want_rc in (
            ("no-such-program-anywhere run dev", "no-such-program-anywhere", 0),
            ("A=1 B=two no-such-program-anywhere --x", "", 1),
            ("bash -c true", "", 1),
            ("E2E_WORKERS=2 bash -c true", "", 1),
            ("", "", 1),
            # bash's to read, not ours: a quoted value, a group, a second command
            ('OPTS="--a --no-such-program-anywhere" no-such-program-anywhere', "", 1),
            ("(cd web && no-such-program-anywhere run dev)", "", 1),
            ("true; no-such-program-anywhere", "", 1),
            # a path is the tree's, where the caller runs it
            ("./scripts/no-such-program-anywhere", "", 1),
            # its own PATH, where its program is looked up
            ("PATH=/nowhere no-such-program-anywhere", "", 1),
            ("PATH+=:bin no-such-program-anywhere", "", 1)):
        out, _, rc = run_bash("command_missing %s" % shlex.quote(line), tmp)
        check("command-missing-%r" % line, (out, rc), (want_out, want_rc))

finally:
    shutil.rmtree(tmp, ignore_errors=True)


# --- the manuals the prompts name ---------------------------------------------
#
# The prompts named one product's two pages; they name the product's own now,
# from `manuals` in its config, and say so when it names none.
_mtmp = tempfile.mkdtemp()
try:
    _mn = os.path.join(LIB, "cycle", "manual_names.py")
    def _names():
        return subprocess.run([sys.executable, _mn, _mtmp], capture_output=True, text=True).stdout.strip()
    check("manuals-none", _names().startswith("none"), True)
    os.makedirs(os.path.join(_mtmp, ".sclaude"))
    with open(os.path.join(_mtmp, ".sclaude", "config.json"), "w") as fh:
        json.dump({"manuals": [{"path": "docs/a.md", "what": "for people"}, {"path": "docs/b.md"}]}, fh)
    check("manuals-named", _names(), "`docs/a.md` (for people) and `docs/b.md`")
    with open(os.path.join(_mtmp, ".sclaude", "config.json"), "w") as fh:
        json.dump({"manuals": ["app/help/page.tsx"]}, fh)
    check("manuals-as-a-plain-path", _names(), "`app/help/page.tsx`")
    for prompt in ("code.md", "plan.md", "pr.md"):
        text = open(os.path.join(LIB, "..", "prompts", prompt), encoding="utf-8").read()
        check("prompt-names-no-product-page-%s" % prompt, "/help" in text, False)
        check("prompt-names-the-manuals-%s" % prompt, "<manuals>" in text, True)
finally:
    shutil.rmtree(_mtmp, ignore_errors=True)

finish()
