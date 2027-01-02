# The map a project's config draws: what each block needs, the variants a
# setting picks, and where each command of sclaude stands on the map.
#
# Part of sclaude/lib/flow/process.py, which re-exports it.

import json
import os

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import process_model


# --- the map a project's config draws ---------------------------------------
#
# A project's map shows its own cycle, not every one sclaude can run: the
# review or none, QA on a board or none, a merge by a
# person or by sclaude. The model above holds them all; for_config takes out
# what a config does not run (NEEDS), carries the flow past a block taken
# out (PASS), and puts in the words a setting changes (VARIANTS). A block or
# an arrow not in NEEDS is on every project's map.

# A block, or an arrow by (from, to), and the setting it needs: (name,
# values), or a list of them of which any will do. An arrow named here is not carried past a block taken out — it
# is one way of a choice, and the choice drops it.
NEEDS = {
    # Auto mode answers the two gates of a feature itself: the plan is taken as
    # approved, step 2 closes without the Accept question.
    **{key: ("auto.run", {False}) for key in ("approve", "works", "o_approve", "o_works")},
    # The review, wherever it runs: the same arrows for every setting; with
    # review off it is taken out and the flow carried past it (PASS).
    "review_run": ("review", {"github", "local", "github-local"}),
    # With no review, the ways straight to the gate it would have stood before.
    ("pr_check", "review_close"): ("review", {"off"}),
    ("review", "review_close"): ("review", {"off"}),
    ("review_run", "S"): ("review", {"local", "github-local"}),
    "f_away": ("review", {"local"}),
    ("f_rules", "f_away"): ("review", {"local"}),
    ("f_away", "f_review"): ("review", {"local"}),
    # Off, or local: step 4 opens on its gate, whose pass is the local one.
    "r_local": ("regression.local", {True}),
    "r_stop": ("regression.local", {True}),
    "r_preview": ("regression.preview", {True}),
    "r_prod": ("regression.prod", {True}),
    # A badge by (block, letter): R only where that stage has a suite.
    ("code", "R"): ("regression.local", {True}),
    # Step 4's suites: a red preview or production fixed from its session,
    # and the local suite its gate runs (whose R the glance's 4 · review
    # borrows from this block).
    ("review", "R"): [("regression.local", {True}), ("regression.preview", {True}), ("regression.prod", {True})],
    ("review_close", "R"): ("regression.local", {True}),
    ("preview", "R"): ("regression.preview", {True}),
    ("prod", "R"): ("regression.prod", {True}),
    ("o_prod", "o_review"): ("ship", {"ask", "auto"}),
    "reg_local": ("regression.local", {True}),
    "fix_local": ("regression.local", {True}),
    "preview_ok": ("regression.preview", {True}),
    "fix_preview": ("regression.preview", {True}),
    "prod_ok": ("regression.prod", {True}),
    "rollback": ("regression.prod", {True}),
    "fix_prod": ("regression.prod", {True}),
    "hold_ways": ("regression.prod", {True}),
    "in_qa": ("board.qa", {True}),
    "qa_check": ("board.done", {True}),
    "qa_verdict": ("board.verdict", {True}),
    "merge": ("merge", {"both", "auto", "auto-asked"}),
    "o_ghreview": ("review", {"github", "local", "github-local"}),
    "o_qa": ("board.done", {True}),
    # ship: off never deploys: the yes and what follows it go.
    ("ship", "prod"): ("ship", {"ask", "auto"}),
    "prod": ("ship", {"ask", "auto"}),
    # No preview to deploy to (preview_deploy_named): the preview, QA on it
    # and the hand-off go, and the review's close leads to the merge; the
    # ways back to a preview go with it.
    **{key: ("hosting.preview", {True}) for key in (
        "epi_preview", "o_epi_preview",
        "preview", "handoff", "o_preview", ("qa_verdict", "preview"), ("handoff", "preview"),
        ("merge_wait", "preview"), ("o_qa", "o_preview"), ("o_merge", "o_preview"))},
}

# Where the flow goes on when a block is taken out: an arrow into it is
# carried to this one, and on down the chain while that one is out too.
PASS = {
    "approve": "plan_check", "works": "pr", "o_approve": "o_code", "o_works": "o_pr",
    "review_run": "review_close",
    "reg_local": "pr", "preview_ok": "in_qa", "in_qa": "qa_check",
    "qa_check": "qa_verdict", "qa_verdict": "handoff", "prod_ok": "epilogue",
    "merge": "merge_wait",
    "o_ghreview": "o_review", "o_qa": "o_merge",
    "preview": "preview_ok", "handoff": "merge", "o_preview": "o_qa",
}

# The words, and for a few the lane, a setting changes: block -> [(name,
# values, {field: value})], the first that matches taken. Fields: lane,
# row, kind, title, text, details. A block moved to another lane takes a row
# of its own there when the one it had is taken.
VARIANTS = {
    "merge": [("merge", {"auto"}, {
        "lane": "sclaude", "row": 22.5, "title": "Merged by sclaude",
        "text": "merge: auto — once the gates before it passed and GitHub says the way is clear",
        "details": "With merge set to auto, sclaude merges the pull request itself once the gates before it passed and GitHub says the way is clear; a red check of the merge with main holds it until the branch or main moves."}),
              ("merge", {"auto-asked"}, {
        "text": "merge: auto, but no QA passed it — so it is asked",
        "details": "Merge is set to auto, but nothing says QA passed the feature: there is no Done column on a board, and qa is not auto. So sclaude asks you before it merges, once the gates before it passed and GitHub says the way is clear."}),
              ("merge", {"both"}, {"text": "offered here once the gates before it passed, or merge it on GitHub"})],
    "handoff": [("merge", {"auto"}, {
        "text": "ready for review, a summary; stays with its author for sclaude to merge",
        "details": "The draft is marked ready and a summary of what the merge rests on is posted: the preview, QA's verdict, the criteria, the review's findings, the checks. With merge set to auto it stays in its column and with its author: sclaude merges it next, and a merge that does not go through is the author's to finish."})],
    "merge_wait": [("merge", {"github"}, {
        "text": "merge it on GitHub; polled every 30 s, main checked every 2 min"})],
    "qa_check": [("qa", {"auto"}, {
        "lane": "sclaude", "title": "Skip QA?",
        "text": "qa: auto — moved to Done once the preview is up and its tests, if any, are green",
        "details": "With qa set to auto, sclaude moves the issue to Done itself once the preview is up and its tests, if any, are green; a person can still hand it back from the board."}),
                 ("qa", {"both"}, {
        "text": "on the preview, ticking them in the issue — or a key in sclaude's wait"}),
                 ("qa", {"auto-own"}, {
        "text": "the issue's author, on the preview — sclaude, when that is you",
        "details": "With qa set to auto-own, an issue opened by the GitHub account sclaude runs as — the person working on it — is moved to Done by sclaude, as with auto; anybody else's issue waits for its author's check on the board, as with github."})],
    "prepare": [("database.local", {False}, {
        "text": "worktree from origin/main, branch feat/<slug>, its own dev server"})],
    # Keys in a vault or the product's workflow (secrets.via, secret_ops.py):
    # the hosting is asked for typed operations, never run here with a key.
    # A stage with no suite comes first: the words below all speak of one.
    "preview": [("regression.preview", {False}, {
        "text": "deployed (three tries); no suite runs against it",
        "details": "Deploys the feature to a preview (up to three tries), the branch's migrations applied there once no other feature's suite runs on the preview database. No suite runs against it. A deploy that fails three times goes to the fixing session, the command that failed named, and deploys again; after two such sessions it is yours."}),
                ("secrets.via", {True}, {
        "text": "the committed tree sent up through the vault or workflow, the preview regression run against it",
        "details": "This product's keys are in a vault or its GitHub Actions (secrets.via): the feature's commit goes up through it as data (deploy-preview), up to three tries, and the branch's migrations go onto the preview's database by the typed db-push, applied by the trusted side's own CLI from supabase/migrations (alone on the preview database until its suite has run); a product's own applyPreview, or migrations kept elsewhere, are not run — said, and the preview runs without the branch's schema. A product's own deploy.preview runs here without the keys, said before it runs. Then the preview regression runs against the deployment. An unchanged tree already green is not deployed again, nor, once merged, one whose preview QA accepted; before the merge, a demo for QA that failed or fell behind the code is still recorded again then. On Vercel, a preview behind its sign-in page (Vercel Authentication) stops the regression before any suite runs, saying how to open it or let the suite through, and the step waits as for a preview with no address. A deploy that fails three times goes to the fixing session as a red run does — the command that failed named — and deploys again; after two such sessions it is yours."})],
    "prod": [("regression.prod", {False}, {
        "text": "the migrations if there are any, then the deploy; no suite runs there",
        "details": "The branch's migrations go up if it has any, then the deploy. No suite runs against production. A ship that fails reopens step 4 at once, its session told which command failed. As the pass ends, it says what the plan's After the deploy section leaves the person to run by hand, once a feature."}),
             ("secrets.protected", {"actions"}, {
        "text": "the typed db-push, deploy-prod of main's head in the product's Actions — a reviewer's approval waited for there — then the production regression",
        "details": "This product's production keys are in its GitHub Actions (secrets.via): the branch's migrations go up by the typed db-push and the deploy by deploy-prod, each a run of the product's ship workflow on the protected branch, which deploys that branch's head itself and refuses when it is not the commit sclaude names. Where the production environment asks for a reviewer, the run waits for one: sclaude says so in the terminal with the run's link, GitHub's app asks the reviewer, and sclaude polls the run up to an hour. A product's own promote, or migrations outside supabase/migrations, are not run — said. Then the production regression runs against production. A ship that fails reopens step 4 at once, its session told which command failed. As the pass ends, it says what the plan's After the deploy section leaves the person to run by hand, once a feature."}),
             ("secrets.via", {True}, {
        "text": "the typed db-push, deploy-prod of main's head through the vault, then the production regression",
        "details": "This product's keys are in a vault (secrets.via): the branch's migrations go up by the typed db-push and the deploy by deploy-prod; the vault deploys the protected branch's head from its own clone and refuses when it is not the commit sclaude names. A product's own promote, or migrations outside supabase/migrations, are not run — said; a product's own deploy.prod runs here without the keys, said before it runs. Then the production regression runs against production. A ship that fails reopens step 4 at once, its session told which command failed. As the pass ends, it says what the plan's After the deploy section leaves the person to run by hand, once a feature."}),
             ("database.promote", {False}, {
        "text": "the deploy, then the production regression"})],
    "rollback": [("secrets.via", {True}, {
        "text": "the typed rollback through the vault or workflow, the down blocks, a check, the incident on the issue",
        "details": "This product's keys are in a vault or its GitHub Actions (secrets.via): the rollback is the typed rollback operation to the recorded deployment — through Actions a run that may wait for production's reviewer — and its status a listed read, the wait counted by the clock. Then the down blocks of the feature's own migrations that the release going back does not hold, only when every one is runnable and the person agrees (another feature's that rode along stay, and are named; the code itself waits for a yes only when a migration took something away and stays), a check that the old release serves, and an incident comment on the issue; the schema snapshot is not regenerated, its command needing the keys."})],
    "o_qa": [("qa", {"auto"}, {"lane": "sclaude", "title": "QA: auto", "text": "accepted when the preview is green"}),
             ("qa", {"auto-own"}, {"text": "by the issue's author; by sclaude when that is you"})],
    # The demo for QA is recorded only where a person does QA; with qa: auto
    # — or auto-own on the worker's own issue — it is brought up to the code
    # before the last epilogue instead (demo_refresh in demo.sh, qa_settle).
    "code": [("demo", {"off"}, {
        "text": "builds it, checks it in Chrome, commits with Requirement: ACn",
        "details": "A fresh session builds from the plan, checks the result in Chrome at the feature's own address, and commits with a Requirement: ACn footer naming the criterion each commit serves. It closes with a report criterion by criterion; first /simplify cleans the change (simplify: on, the default; a part's session its part). demo: off — no demo video is recorded."})],
    # A look at each part (partAccept: each, parts.sh): a part's session ends
    # on its demo and the Accept question too.
    "p_code": [("partAccept", {"each"}, {
        "text": "this part alone, read by a fresh subagent; Accept",
        "details": "A step-2 session for this part alone, handed only its criteria and the feature's. Before it closes, a fresh subagent reads the part's diff for what would cost more later — the design the next parts build on, bugs the tests miss, a criterion not met — and the session fixes what it agrees with, up to three rounds. A request the person makes goes where the session puts it: now when it touches what is built, into a later part in the plan otherwise. partAccept: each — the part is shown with its demo and ends on the Accept question; the whole is accepted again once every part is built. A part that had already ended on its own marker when the setting became each is asked about in sclaude's terminal, before it closes. The local regression follows. No pull request yet."})],
    "works": [("demo", {"off"}, {
        "text": "the report, then Accept in the session's dialog, or remarks to it"})],
    "preview_ok": [("demo", {"off"}, {
        "details": "Green: the issue goes to In QA. Red: no label is claimed, the cycle goes back to step 4 and a fixing session opens there."}),
                   ("qa", {"auto"}, {
        "details": "Green: the issue goes to In QA. Red: no label is claimed, the cycle goes back to step 4 and a fixing session opens there."}),
                   ("qa", {"auto-own"}, {
        "details": "Green: on somebody else's issue, when the product's code changed since the feature's demo, it is recorded again for QA — what changed, then the whole feature (or kept, when nothing a user meets changed) — and the issue goes to In QA; on your own issue it goes to In QA with no demo, which waits for the epilogue. Red: no label is claimed, the cycle goes back to step 4 and a fixing session opens there."})],
    "epilogue": [("demo", {"off"}, {
        "details": "A short session writes a Current status comment on the issue and on every parent up the chain, and Current behaviour where the product now differs from a description. Labels deployed-preview and deployed-prod are set by how each stage ended."}),
                 ("hosting.preview", {False}, {
        "details": "A short session writes a Current status comment on the issue and on every parent up the chain, and Current behaviour where the product now differs from a description. Labels deployed-preview and deployed-prod are set by how each stage ended. With no preview nobody did QA on one, so before the last one, when the product's code changed since the feature's demo, the demo is recorded again for the issue — or kept, when nothing a user meets changed — and what it found wrong in the product is printed."}),
                 ("qa", {"auto"}, {
        "details": "A short session writes a Current status comment on the issue and on every parent up the chain, and Current behaviour where the product now differs from a description. Labels deployed-preview and deployed-prod are set by how each stage ended. Nobody does QA here, so before the last one, when the product's code changed since the feature's demo, the demo is recorded again for the issue — or kept, when nothing a user meets changed — and what it found wrong in the product is printed."}),
                 ("qa", {"auto-own"}, {
        "details": "A short session writes a Current status comment on the issue and on every parent up the chain, and Current behaviour where the product now differs from a description. Labels deployed-preview and deployed-prod are set by how each stage ended. On your own issue nobody did QA, so before the last one, when the product's code changed since the feature's demo, the demo is recorded again for the issue — or kept, when nothing a user meets changed — and what it found wrong in the product is printed."})],
    "o_prod": [("hosting.prod", {False}, {"kind": "task", "title": "Not shipped from here", "text": "no production deploy named"}),
               ("ship", {"off"}, {"kind": "task", "title": "Not shipped from here", "text": "ship: off — production is yours to deploy"}),
               ("regression.prod", {False}, {"kind": "task", "text": "shipped; no suite runs there"}),
               ("ship", {"auto"}, {"text": "shipped by sclaude; a red suite, not rolled back: held here"})],
    "ship": [("hosting.prod", {False}, {
        "title": "Not shipped from here",
        "text": "no production deploy named — the issue closes as merged and accepted",
        "details": "The product names no production deploy (deploy.prod) and is not on Vercel: once the merge is in the issue closes as merged and accepted, and the epilogue and the clean-up follow."}),
             ("ship", {"auto"}, {
        "lane": "sclaude", "title": "Ship to Prod?",
        "text": "ship: auto — asked only when a gate was passed over, others' code rides along or may, or the release before went wrong",
        "details": "With ship set to auto, sclaude ships once the merge is in without asking — the deployment production runs now is recorded first, for a rollback. The question comes back where QA or a check was passed over on the way (merged before the preview went green or QA accepted it, or merged as a change nothing deploys that carried more), and where other features' code between production and main would go out with it — or might, because what production serves cannot be told. It waits while another feature's release, any developer's, is at work in production, then goes on by itself; when the one it waited for did not end green, or the line cannot be reached, it asks."}),
             ("secrets.shipoff", {True}, {
        "title": "Not shipped from here",
        "text": "ship: off — the issue closes as merged and accepted",
        "details": "With ship set to off, sclaude never deploys production: once the merge is in the issue closes as merged and accepted, and the epilogue and the clean-up follow. This product's keys are in a vault or its GitHub Actions (secrets.via), so there is no key here to ship by hand: production takes main with the next feature shipped once ship is ask or auto, or it is deployed from the hosting's dashboard."}),
             ("ship", {"off"}, {
        "title": "Not shipped from here",
        "text": "ship: off — the issue closes as merged and accepted",
        "details": "With ship set to off, sclaude never deploys production: once the merge is in the issue closes as merged and accepted, and the epilogue and the clean-up follow. Shipping is the product's deploy command (vercel --prod on Vercel), run by hand from the repository on an up-to-date main."}),
             ("secrets.via", {True}, {
        "details": "Asked once the merge is in. The deployment production runs now is recorded first, for a rollback. A no closes the issue as declined and goes on to the epilogue; this product's keys are in a vault or its GitHub Actions (secrets.via), so shipping later is the next feature shipped, or the hosting's dashboard, and what the plan's After the deploy section leaves the person is said then and there. No answer at all closes nothing: the feature stays here, and it is asked again at the next sclaude <feature>."})],
    "r_preview": [("previewRegression", {"smoke"}, {
        "text": "the product's smoke set, against the preview, before QA"})],
    "r_prod": [("prodRegression", {"smoke"}, {
        "text": "the product's smoke set, against production, after the ship"})],
    "o_preview": [("regression.preview", {False}, {"kind": "task", "text": "deployed"})],
    # No local suite: step 4 closes on the pull request alone.
    "review_close": [("regression.local", {False}, {
        "text": "on the way in and after each session: threads, red or running checks",
        "details": 'Step 4 opens on this gate, and every session of it ends on it. On the way in, before any session, it asks more: a person\'s comment anywhere on the pull request is open too, and a pull request it cannot read opens a session; with nothing open and nothing waiting for a session (one interrupted, a review sent back) the step closes with no session at all. Leaving step 4 closes it only when nothing is open — no unresolved thread, no unanswered finding in a comment, no running or red check. A pull request merged or closed meanwhile does not hold it, nor does one GitHub does not answer about (a polish round still owed goes first): the step closes saying which. Nor does a head the review in Actions skipped on purpose (a no-review label you put on, the workflow\'s own not-reviewed, review: off), or one nothing in Actions reviews at all under review: github (no review workflow): the step closes saying it was not reviewed, with no session and no polish round; a skip by the no-review label sclaude put on for a review not GitHub\'s is taken off and not taken as one — under github-local that head is reviewed here, under github step 4 stops until it is. Otherwise sclaude waits and what is open goes back to a session without a question; [s] or ⏭ makes the next session the last for new findings. Nothing left open on a head the review read: one polish round goes to a fresh session before the step closes, /simplify over what changed since step 2\'s own (the whole pull request when that point is not known) — once a feature, with simplify: on, and none when nothing changed since (one declined at [g]\'s ceiling is owed again by a later step 4); read in blocks, at the last one only; none once the search was ended, nor on a head let go unreviewed, nor on a merged or closed pull request; it goes back to a session the way open work does — held the same if you left the last session — and the gate after its session counts it taken, its push reviewed like any. A session you left yourself (/exit, Ctrl-C) with [g] off holds step 4 open until the next sclaude <name>. A session sclaude closed on its done marker — the review is waited for, or run here, only after it — goes back by whose work is open: threads from before it, or a red check, to the same session; only new ones to the same session while its context is under 250k tokens (or 65% of a smaller auto-compact window) and its last request under 55 minutes old, else to a fresh one. With [g] on the rounds go on even then (30 a step 4, then it asks), a pass that did not complete — it did not run, or its answer was refused — is tried again ten times with growing pauses, and after the search ended the fixes are checked. A night session fixes an older bug, unless the fix has to wait for you, and itself resolves a minor finding the review posted, with no reply under it yet but the review\'s own \"still open\", and replies saying so; the others it leaves for you to confirm: sclaude asks whether to go through them now, and on your yes they go back to a fresh session that asks about each and, on your yes, replies and resolves them (an older bug it can file as an issue); the rest of your threads wait for your hand on GitHub.'})],
    "o_merge": [("merge", {"auto"}, {"lane": "sclaude", "text": "by sclaude: merge auto"}),
                ("merge", {"auto-asked"}, {"text": "asked: auto, but no QA passed it"}),
                ("merge", {"github"}, {"text": "yours, on GitHub"})],
}


def setting(cfg, name):
    """A setting the map depends on, read as sclaude reads it
    (project_review_mode, project_flow_mode, project_regression_parts, the
    board's columns in project.sh)."""
    cfg = cfg or {}
    if name == "review":
        return cfg.get("review") if cfg.get("review") in ("local", "off", "github-local") else "github"
    if name in ("qa", "merge"):
        mode = cfg.get(name)
        # As merge_offer (merge.sh): auto asks where no QA is there to pass it.
        if (name == "merge" and mode == "auto" and setting(cfg, "hosting.preview") and not setting(cfg, "board.done")
                and setting(cfg, "qa") not in ("auto", "auto-own") and not setting(cfg, "auto.run")):
            return "auto-asked"
        words = ("github", "both", "auto", "auto-own") if name == "qa" else ("github", "both", "auto")
        return mode if mode in words else ("both" if name == "merge" else "github")
    if name in ("previewRegression", "prodRegression"):
        return cfg.get(name) if cfg.get(name) in ("smoke", "none") else "full"
    if name == "ship":
        # No production deploy: never offered, as with off (remind_prod).
        if not setting(cfg, "hosting.prod"):
            return "off"
        return cfg.get("ship") if cfg.get("ship") in ("auto", "off") else "ask"
    if name in ("hosting.preview", "hosting.prod"):
        # As preview_deploy_named and prod_deploy_command: the product's own
        # command, or Vercel (_integrations, config_of). No tree — the
        # example's map — is drawn hosted.
        deploy = cfg.get("deploy")
        if isinstance(deploy, dict) and deploy.get(name.split(".", 1)[1]):
            return True
        names = cfg.get("_integrations")
        return names is None or "vercel" in names
    if name in ("secrets.via", "secrets.protected"):
        # As has_via and way_for read it (secret_ops.py): the way a
        # protected operation takes — actions, or a vault (sudo, ssh).
        spec = cfg.get("secrets")
        if not (isinstance(spec, dict) and "via" in spec):
            return False if name == "secrets.via" else None
        if name == "secrets.via":
            return True
        via = spec["via"]
        if isinstance(via, dict):
            via = via.get("protected") or via.get("default")
        return "actions" if isinstance(via, str) and via.split() == ["actions"] else "vault"
    if name == "secrets.shipoff":
        return setting(cfg, "secrets.via") and setting(cfg, "ship") == "off"
    if name == "auto.run":
        # No key of a config: how auto mode drives a feature, asked for by the
        # emulator of the site (docs/presentations/process_configs.py).
        return bool(cfg.get("_autoRun"))
    if name == "demo":
        return "off" if cfg.get("demo") == "off" else "on"
    if name == "partAccept":
        return "each" if cfg.get("partAccept") == "each" else "whole"
    if name.startswith("regression."):
        # As project_regression_parts runs them: a deployed stage set to
        # none has no suite, and one set to smoke runs the smoke list when
        # the product declares one.
        stage = name.split(".", 1)[1]
        lists = cfg.get("regression") or {}
        # Nothing ships under ship: off, so production's suite never runs.
        if stage == "prod" and setting(cfg, "ship") == "off":
            return False
        if stage == "preview" and not setting(cfg, "hosting.preview"):
            return False
        # Production singled out with no address to run against
        # (project_prod_suite_declined), read as envs.py reads it.
        if stage == "prod" and isinstance(cfg.get("environments"), dict):
            import envs
            if envs.production(None, cfg) and not envs.production_site(None, cfg):
                return False
        if stage in ("preview", "prod"):
            mode = setting(cfg, stage + "Regression")
            if mode == "none":
                return False
            if mode == "smoke" and lists.get("smoke"):
                return True
        return bool(lists.get(stage))
    if name in ("board.qa", "board.done"):
        # done is what QA is waited for by (qa_wait); qa only where the issue
        # is moved to before it (issue_qa_ready). No preview, no QA on one.
        if not setting(cfg, "hosting.preview"):
            return False
        columns = (cfg.get("board") or {}).get("columns") or {}
        return bool(columns.get("done") and (name == "board.done" or columns.get("qa")))
    if name == "board.verdict":
        # QA's word read off the board: none with qa auto, where sclaude
        # accepts the green preview itself and waits for nobody.
        return setting(cfg, "board.done") and setting(cfg, "qa") != "auto"
    if name.startswith("database."):
        return bool((cfg.get("database") or {}).get(name.split(".", 1)[1]))
    return None


def _needs(cfg, key):
    """Whether cfg runs key: its (name, values), or any of a list of them."""
    need = NEEDS.get(key)
    if not need:
        return True
    return any(setting(cfg, name) in values for name, values in (need if isinstance(need, list) else [need]))


def for_config(cfg, nodes, edges):
    """One map as cfg runs it: the blocks it needs, the arrows carried past
    the ones it does not, the words it changes; rows left empty closed up."""
    kept = {}
    for nid, node in nodes.items():
        if not _needs(cfg, nid):
            continue
        lane, row, kind, title, text, flags = node
        for name, values, fields in VARIANTS.get(nid, []):
            if setting(cfg, name) in values:
                lane, kind = fields.get("lane", lane), fields.get("kind", kind)
                row = fields.get("row", row)
                title, text = fields.get("title", title), fields.get("text", text)
                break
        flags = "".join(f for f in flags if _needs(cfg, (nid, f)))
        kept[nid] = (lane, row, kind, title, text, flags)
    out, seen = [], set()
    for a, b, label, kind in edges:
        if a not in kept or not _needs(cfg, (a, b)):
            continue
        if b not in kept:
            if (a, b) in NEEDS:
                continue
            hops = 0
            while b not in kept and b in PASS and hops < len(PASS):
                b, hops = PASS[b], hops + 1
            if b not in kept or b == a:
                continue
            kind = "" if kind == "msg" else kind
        if (a, b) in seen:
            continue
        seen.add((a, b))
        out.append((a, b, label, kind))
    rows = {r: i for i, r in enumerate(sorted({n[1] for n in kept.values()}))}
    kept = {nid: (n[0], rows[n[1]]) + n[2:] for nid, n in kept.items()}
    return kept, out


def _variant_details(cfg):
    details = dict(process_model.DETAILS)
    for nid, variants in VARIANTS.items():
        for name, values, fields in variants:
            if setting(cfg, name) in values:
                if "details" in fields:
                    details[nid] = fields["details"]
                break
    return details


def config_of(tree):
    """The project's config as sclaude reads it for a tree (project_config,
    project_get): the main checkout's, this machine's choices over it, with a
    key it lacks taken from the tree's own copy. {} when neither can be read."""
    main = tree
    try:
        with open(os.path.join(tree, ".git")) as fh:
            line = fh.read().strip()
        if line.startswith("gitdir:"):
            gitdir = line.split(":", 1)[1].strip()
            main = os.path.dirname(os.path.dirname(os.path.dirname(os.path.normpath(gitdir))))
    except OSError:
        pass
    def read(where):
        try:
            with open(os.path.join(where, ".sclaude", "config.json")) as fh:
                got = json.load(fh)
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def fill(first, second):
        # Key by key down every path, as project_get falls back: the first's
        # value, the second's where the first has none (null is none).
        out = dict(second)
        for key, value in first.items():
            if value is None:
                continue
            if isinstance(value, dict) and isinstance(second.get(key), dict):
                out[key] = fill(value, second[key])
            else:
                out[key] = value
        return out
    first, second = read(main), (read(tree) if main != tree else {})
    # This machine's choices, outside git, over the main checkout's.
    import config_menu
    first.update(config_menu.overrides(os.path.join(main, ".sclaude", "config.json")))
    cfg = fill(first, second)
    # What the product is hosted on, for hosting.*: policy.py's integrations
    # (the team's, or told from the repository), as product_uses reads them.
    try:
        import policy
        cfg["_integrations"] = list(policy.merged(main)["integrations"])
    except Exception:  # noqa: BLE001 — unreadable: no Vercel, as product_uses reads it
        cfg["_integrations"] = []
    # A section read whole (project_config_with): the board's, from the file
    # that has it.
    if "board" in first or "board" in second:
        cfg["board"] = first.get("board") if first.get("board") is not None else second.get("board")
    return cfg


def passed(nid, drawn):
    """A place among `drawn`: the block itself, or the one the flow goes on
    to when they hold none (PASS). "" when neither."""
    hops = 0
    while nid and nid not in drawn and hops < len(PASS):
        nid, hops = PASS.get(nid, ""), hops + 1
    return nid if nid in drawn else ""


def on_map(nid):
    """A place on the map drawn now (passed)."""
    return passed(nid, all_nodes())


EXAMPLE_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config.example.json")


def example_config():
    try:
        with open(EXAMPLE_CONFIG) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


# Commands: (command, verb in the action list or "", when it applies, what it
# does, the node it leads to or "").
COMMANDS = [
    ("sclaude", "", "always", "the menu: features in progress", ""),
    ("sclaude new [name]", "", "always", "a new feature at step 1", "new"),
    ("sclaude auto [stop|status|end]", "", "always", "auto mode: the open issues one after another, ordered by their links; the gates answer themselves; end forgets a stopped run", "a_start"),
    ("sclaude <name>", "resume", "always", "continue: the current step, or the end of the cycle", "@here"),
    ("sclaude status", "", "always", "a table of every feature and its step", ""),
    ("sclaude doctor", "", "always", "what this machine lacks, with the fix", ""),
    ("sclaude config", "", "always", "the project's config, explained; the review mode", ""),
    ("sclaude actions [name]", "", "always", "the action list of one feature", ""),
    ("sclaude dev [name]", "dev", "always", "start the dev server (--stop stops it)", "prepare"),
    ("sclaude sync <name>", "sync", "always", "merge origin/main in; a conflict opens the sync session", "merge_check"),
    ("sclaude replan <name>", "replan", "before the cycle ends", "back to step 1 in a new conversation; the code stays", "plan"),
    ("sclaude parts <name> stop", "", "before the cycle ends", "a feature built in parts ends with the parts built so far; the rest become an issue", "p_whole"),
    ("sclaude return <name> [reason]", "return", "a finished feature", "back to step 4 with what was said since", "review"),
    ("sclaude issue <name>", "issue", "always", "link or create the feature's issue", "new"),
    ("sclaude news <name>", "news", "with a pull request", "what moved on the PR since the last session", "review"),
    ("sclaude preview <name>", "preview", "after step 1", "deploy a preview of the branch", "preview"),
    ("sclaude rollback <name>", "rollback", "once production carried it", "the previous release back; a red one sends the fix to step 4", "rollback"),
    ("sclaude regression <name>", "regression", "always", "the local regression, the one steps 2 and 4 close on", "reg_local"),
    ("sclaude regression <name> prod", "regression-prod", "production red and carrying it", "production's suite again; green, or no production suite, lifts the hold", "prod_ok"),
    ("sclaude friction <name>", "friction", "with friction logged", "review what the safety rules refused", "f_review"),
    ("sclaude done <name>", "done", "at step 4 or done", "the retro, then the clean-up after the merge", "done_cmd"),
    ("sclaude reset <name>", "reset", "before the cycle ends", "start the step over, forgetting its conversation", "@here"),
    ("sclaude drop <name>", "drop", "always", "abandon the feature, each trace asked about", ("cleanup", "end")),
    ("sclaude epilogue [name]", "", "an epilogue broken off", "write the status into the issue", "epilogue"),
    ("sclaude deferred", "", "monthly, offered", "the review of the friction put off", "f_monthly"),
    ("sclaude audit <name>", "", "always", "whether the feature's audit trail holds, and its entries: steps, answers, refusals, sessions with their hashes", ""),
    ("sclaude review-stats", "", "always", "what review sessions cost in context", "review"),
    ("sclaude review-report <name>", "", "with review rounds", "is the review still worth it", "review"),
    ("sclaude checks [pr]", "", "in a session", "wait for the checks of the pushed head", "review_close"),
    ("sclaude core-open", "", "in a session", "let the session write sclaude in its workshop", "w_open"),
    ("sclaude core-ready", "", "in a session", "mark the workshop's change ready to publish", "w_ready"),
    ("sclaude vercel [--write] …", "", "in a session", "Vercel with the product's own key, as the step allows", ""),
    ("sclaude supabase [--write] …", "", "in a session", "Supabase with the product's own key, as the step allows", ""),
    ("sclaude vault status|audit|update [<version>]|init|add", "", "always", "a product whose keys are in a vault (secrets.via): its status and audit, the root commands to install and fill it", ""),
    ("sclaude propose", "", "a developer's branch", "send dev/<name>'s commits to sclaude as a PR", "w_pr"),
    ("sclaude workshop", "", "always", "a session that changes sclaude with you, in a worktree of its own", ""),
    ("sclaude core-send", "", "a workshop change waiting", "answer send to the question the tree's workshop change waits on", "w_decide"),
    ("sclaude update", "", "always", "take sclaude's main now, whatever sclaude.update says", ""),
]

def places(target):
    """A command's places: its target is one node, several (a tuple), "@here"
    or nothing."""
    if not target:
        return []
    return list(target) if isinstance(target, tuple) else [target]


# Verbs in the action list with no command of their own.
ACTION_ONLY = {"back", "nothing"}


def all_nodes():
    return {nid: n for _name, _lanes, nodes, _edges in node_sets() for nid, n in nodes.items()}


def node_sets_named():
    return {name: nodes for name, _lanes, nodes, _edges in node_sets()}


def node_sets():
    return [("detail", process_model.LANES, process_model.NODES, process_model.EDGES), ("overview", process_model.OVERVIEW_LANES, process_model.OVERVIEW_NODES, process_model.OVERVIEW_EDGES),
            ("workshop", process_model.WORKSHOP_LANES, process_model.WORKSHOP_NODES, process_model.WORKSHOP_EDGES),
            ("friction", process_model.FRICTION_LANES, process_model.FRICTION_NODES, process_model.FRICTION_EDGES),
            ("regression", process_model.REGRESSION_LANES, process_model.REGRESSION_NODES, process_model.REGRESSION_EDGES),
            ("sync", process_model.SYNC_LANES, process_model.SYNC_NODES, process_model.SYNC_EDGES),
            ("parts", process_model.PARTS_LANES, process_model.PARTS_NODES, process_model.PARTS_EDGES),
            ("auto", process_model.AUTO_LANES, process_model.AUTO_NODES, process_model.AUTO_EDGES)]
