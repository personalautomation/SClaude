#!/usr/bin/env python3
#
# The process map (sclaude/lib/flow/process.py) against the code it describes:
#
#   * every command sclaude dispatches is in COMMANDS, and every one there is
#     dispatched; every verb of the action list (actions.sh) has its command;
#   * the numbered steps on the map are STEPS and cycle_number's;
#   * every edge, position and command names a node that exists, and no two
#     nodes of a map stand in one place;
#   * `position` answers what a feature's state says, and only with places
#     the page can light;
#   * docs/presentations/bpmn_diagrams.html is what the model draws now, and so
#     is docs/presentations/process_configs.json (docs/presentations/process_configs.py),
#     which docs/process-emulator.js shows on the site;
#   * `_flow` is a report (no update, no channel), and the proxy serves the map.
#
# Run it with: python3 tests/process.py
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, LIB)
import _path  # noqa: E402,F401 — every folder of sclaude/lib on the path
import process  # noqa: E402
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402

from tally import check, check_true, finish  # noqa: E402


def read(*path):
    with open(os.path.join(ROOT, *path)) as fh:
        return fh.read()


# The epilogue and the parts split from it.
DEPLOY_FAMILY = "".join(read("sclaude", "lib", m) for m in ("ship/deploy.sh", "ship/shipped.sh", "ship/vercel.sh", "ship/qa.sh", "ship/merge.sh", "ship/demo.sh"))


# --- commands ----------------------------------------------------------------

sclaude = "".join(read(*_p.split("/")) for _p in ("bin/sclaude", "sclaude/lib/commands/start.sh", "sclaude/lib/commands/menu.sh", "sclaude/lib/commands/step_commands.sh", "sclaude/lib/commands/done.sh", "sclaude/lib/commands/feature_commands.sh"))
main = sclaude[sclaude.index("main() {"):]
dispatch = main[main.index('case "${1:-}" in'):]
dispatch = dispatch[:dispatch.index("\n  esac")]
words = set(re.findall(r"^\s{4}([a-z][a-z-]*)\)", dispatch, re.M))
words |= {w for alt in re.findall(r"^\s{4}([a-z|-]+)\)", dispatch, re.M) for w in alt.split("|")}
words = {w for w in words if not w.startswith("-")} - {"help", "ls"}
model = {cmd.split()[1] for cmd, *_ in process.COMMANDS if len(cmd.split()) > 1
         and not cmd.split()[1].startswith("<")}
# The model is process.py and its parts; each is named here, so that a change
# to any of them runs this bench (tests/run --changed matches by name).
PARTS = ["process_model", "process_config", "process_position", "process_history",
         "process_costs", "process_diagram", "process_doc", "process_page"]
check("the model's parts are these", [p.__name__ for p in process.PARTS], PARTS)
check("every part on disk is one of them",
      sorted(n[:-3] for n in os.listdir(os.path.join(LIB, "flow")) if re.match(r"process_\w+\.py$", n)), sorted(PARTS))
check_true("every dispatched command is on the map", not (words - model), str(sorted(words - model)))
check_true("every command on the map is dispatched", not (model - words), str(sorted(model - words)))

actions = read("sclaude", "lib", "commands", "actions.sh")
verbs = set(re.findall(r"verbs\+=\(([a-z-]+)\)", actions))
mapped = {verb for _c, verb, *_ in process.COMMANDS if verb} | process.ACTION_ONLY
check_true("every action has its command", not (verbs - mapped), str(sorted(verbs - mapped)))
check_true("every command's verb is an action", not (mapped - verbs - process.ACTION_ONLY),
           str(sorted(mapped - verbs - process.ACTION_ONLY)))

# --- steps -------------------------------------------------------------------

# The steps' table, as the shell reads it (cycle_steps.sh, written from
# cycle_steps.py).
steps_sh = read("sclaude", "lib", "core", "cycle_steps.sh")
steps = re.search(r"^STEPS=\(([^)]*)\)", steps_sh, re.M).group(1).split()
numbered = dict(enumerate(steps, start=1))
script = 'source "%s/core/steps.sh"; for k in sync epilogue retro; do echo "$k $(cycle_number $k)"; done' % LIB
out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30).stdout
for line in out.split("\n"):
    if line:
        kind, number = line.split()
        numbered[int(number)] = kind
for number, kind in numbered.items():
    title = "%d · %s" % (number, kind)
    check_true("step %s on the map" % title, any(n[3] == title for n in process.all_nodes().values()))
    # The sync is S on the blocks it runs ahead of, no block of its own.
    check_true("step %s in the overview" % title,
               any(n[3] == title for n in process.OVERVIEW_NODES.values()) != (kind == "sync"))
check_true("seven steps", len(numbered) == 7, str(numbered))

# --- how each session runs ---------------------------------------------------

spec = dict(re.findall(r"^\s+\[(\w+)\]='([^'|]*)", steps_sh, re.M))
for step in steps:
    words = tuple(spec.get(step, "").split()[:3])
    check_true("%s runs as STEP_SPEC says" % step, process.SPEC.get(step) == words,
               "%s vs %s" % (process.SPEC.get(step), words))
check_true("a local fix runs as step 2", process.SPEC["fix_local"] == process.SPEC["code"])
for fix in ("fix_preview", "fix_prod"):
    check_true("%s runs as step 4" % fix, process.SPEC[fix] == process.SPEC["review"])
sync_sh = read("sclaude", "lib", "tree", "sync.sh")
sync = (re.search(r'^SYNC_MODEL="(\w+)"', sync_sh, re.M).group(1),
        re.search(r'^SYNC_EFFORT="(\w+)"', sync_sh, re.M).group(1), process.SPEC["review"][2])
check_true("the sync runs as SYNC_MODEL says", process.SPEC["sync"] == sync, str(sync))
model, effort, mode = process.SPEC["epilogue"]
check_true("the epilogue runs as outcome.sh launches it",
           "--model %s --effort %s" % (model, effort) in read("sclaude", "lib", "github", "outcome.sh"))
model, effort, mode = process.SPEC["retro"]
retro_sh = read("sclaude", "lib", "improve", "retro.sh")
check_true("the retro runs as retro.sh launches it",
           "--model %s --effort %s" % (model, effort) in retro_sh and "--permission-mode %s" % mode in retro_sh)
check_true("every block says what it does", not (set(process.NODES) - set(process.DETAILS)),
           str(sorted(set(process.NODES) - set(process.DETAILS))))
check_true("every detail is a block's", not (set(process.DETAILS) - set(process.all_nodes())))
for name, nodes in (("workshop", process.WORKSHOP_NODES), ("friction", process.FRICTION_NODES)):
    check_true("every %s block says what it does" % name, not (set(nodes) - set(process.DETAILS)),
               str(sorted(set(nodes) - set(process.DETAILS))))
classify = read("sclaude", "lib", "improve", "friction_classify.py")
check_true("the matching runs as friction_classify.py says",
           '"SCLAUDE_CLASSIFY_MODEL", "%s"' % process.SPEC["f_classify"][0] in classify)
deferred = read("sclaude", "lib", "improve", "deferred.sh")
model, effort, mode = process.SPEC["f_monthly"]
check_true("the monthly review runs as deferred.sh launches it",
           "--model %s --effort %s" % (model, effort) in deferred and "--permission-mode %s" % mode in deferred)
model, effort, mode = process.SPEC["f_review"]
check_true("the friction review runs as run_friction launches it",
           re.search(r"run_friction\(\) \{.*?--model %s --effort %s.*?--permission-mode %s" % (model, effort, mode),
                     read("sclaude", "lib", "improve", "friction.sh"), re.S) is not None)
others = set(process.OVERVIEW_NODES)
check_true("every overview block borrows a detail",
           not (others - set(process.ALIAS)) and all(v in process.DETAILS for v in process.ALIAS.values()),
           str(sorted(others - set(process.ALIAS))))
# W: a session that may change sclaude itself, which is a prompt carrying the
# workshop's block; a fixing session works from its step's prompt.
drawn = process.all_nodes()
for nid, prompt in (("plan", "plan"), ("code", "code"), ("pr", "pr"), ("review", "review"), ("sync", "sync"),
                    ("retro", "retro"), ("fix_local", "code"), ("fix_preview", "review"), ("fix_prod", "review")):
    writes = "<block:workshop>" in read("sclaude", "prompts", prompt + ".md")
    check_true("W on %s as its prompt lets it write sclaude" % nid, ("W" in drawn[nid][5]) == writes,
               "%s: %s" % (nid, drawn[nid][5]))
    logs = "<include:friction>" in read("sclaude", "prompts", prompt + ".md")
    check_true("F on %s as its prompt has it log what got in its way" % nid, ("F" in drawn[nid][5]) == logs,
               "%s: %s" % (nid, drawn[nid][5]))
# The reviews that change sclaude carry W as their prompts let them.
for nid, prompt in (("f_review", "_friction-body"), ("f_monthly", "friction-deferred")):
    check_true("W on %s as its prompt lets it write sclaude" % nid,
               ("W" in process.FRICTION_NODES[nid][5]) == ("<workshop-rules>" in read("sclaude", "prompts", prompt + ".md")))
check_true("no model on a block", not any(re.search(r"\b(opus|sonnet|haiku)\b", n[4])
                                           for n in process.NODES.values()))

# --- the drawing -------------------------------------------------------------

for name, lanes, nodes, edges in process.node_sets():
    lane_names = {lane for lane, _ in lanes}
    seen = {}
    for nid, node in nodes.items():
        check_true("%s: %s in a known lane" % (name, nid), node[0] in lane_names)
        place = node[:2]
        check_true("%s: %s alone in its place" % (name, nid), place not in seen, str(seen.get(place)))
        seen[place] = nid
    for a, b, _label, _kind in edges:
        check_true("%s: edge %s → %s" % (name, a, b), a in nodes and b in nodes)
    svg = process.Diagram(name, lanes, nodes, edges).svg()
    check_true("%s draws every node" % name, svg.count('class="node ') == len(nodes))
    # A hold is left by what a person does: a hold drawn with no way out
    # says the cycle ends there.
    for nid, node in nodes.items():
        if node[2] == "hold":
            check_true("%s: %s has a way out" % (name, nid), any(a == nid for a, *_ in edges))

for pos, over in process.POSITIONS.items():
    check_true("position %s on a map" % pos, pos in process.all_nodes())
    check_true("position %s in the overview" % pos, over in process.OVERVIEW_NODES)
for cmd, _verb, _when, _what, target in process.COMMANDS:
    check_true("%s leads somewhere real" % cmd,
               all(t == "@here" or t in process.all_nodes() for t in process.places(target)))
drop = next(c for c in process.COMMANDS if c[1] == "drop")
check_true("drop ends at the clean-up and done", process.places(drop[4]) == ["cleanup", "end"])
model = process.client_model()
check_true("a place is lit on every map that has it",
           set(model["alias"].get("cleanup", [])) == {"o_end"})
# Without a local suite step 4's close names none, in its title or details.
import process_config  # noqa: E402
_rc = process_config.VARIANTS["review_close"][0]
check_true("no local suite: step 4 closes on the pull request alone",
           _rc[:2] == ("regression.local", {False}) and "local suite" not in _rc[2]["text"]
           and "local regression" not in _rc[2]["details"])
# Merged and not shipped is a way the cycle takes (ship → epilogue): the
# glance draws it.
check_true("the glance: merged, not shipped",
           any(e[:2] == ("ship", "epilogue") and e[2].startswith("no") for e in process.EDGES)
           and any(a == "o_prod" and b == "o_epilogue" and "not shipped" in l for a, b, l, _k in process.OVERVIEW_EDGES))

# --- the map a project's config draws ----------------------------------------

def reach(nodes, edges, start, ends):
    graph = {}
    for a, b, *_ in edges:
        graph.setdefault(a, set()).add(b)
    seen, todo = {start}, [start]
    while todo:
        for b in graph.get(todo.pop(), ()):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen

bare = {}
configs = [("no sections", bare)] + [
    ("review %s, qa %s, merge %s" % (r, q, m),
     dict(process.example_config(), review=r, qa=q, merge=m))
    for r in ("github", "github-local", "local", "off") for q in ("github", "both", "auto", "auto-own") for m in ("github", "both", "auto")]
for name, cfg in configs:
    nodes, edges = process.for_config(cfg, process.NODES, process.EDGES)
    check_true("%s: every arrow between blocks drawn" % name, all(a in nodes and b in nodes for a, b, *_ in edges))
    seen = reach(nodes, edges, "new", {"end"})
    check_true("%s: every block reached from the start" % name, set(nodes) <= seen | {"end"} | set(
        n for n in nodes if n.startswith("f_") or n.startswith("w_")), str(set(nodes) - seen))
    check_true("%s: the end reached" % name, "end" in seen)
    cells = [(n[0], n[1]) for n in nodes.values()]
    check_true("%s: no two blocks in one cell" % name, len(cells) == len(set(cells)),
               str(sorted(c for c in cells if cells.count(c) > 1)))
    check_true("%s: the review drawn unless it is off" % name,
               ("review_run" in nodes) == (cfg.get("review") != "off"))
    n2, e2 = process.for_config(cfg, process.OVERVIEW_NODES, process.OVERVIEW_EDGES)
    check_true("%s: the glance's arrows drawn" % name, all(a in n2 and b in n2 for a, b, *_ in e2))
    with process.configured(cfg):
        process.Diagram(*process.node_sets()[0]).svg()
        lit = [o for o in process.POSITIONS.values() if o]
        check_true("%s: every place lit is drawn" % name, all(x in process.OVERVIEW_NODES for x in lit))
for name, cfg in configs:
    with process.configured(cfg):
        lonely = ["%s/%s" % (m, nid) for m, _l, nodes, edges in process.node_sets()
                  for nid, n in nodes.items()
                  if n[2] == "gate" and sum(1 for a, *_ in edges if a == nid) < 2]
    check_true("%s: every gate has a way for each answer" % name, not lonely, str(lonely))
gh = process.for_config(dict(process.example_config(), review="github"), process.NODES, process.EDGES)[0]
lo = process.for_config(dict(process.example_config(), review="local"), process.NODES, process.EDGES)[0]
check_true("review github and local draw the same review block",
           gh["review_run"][:5] == lo["review_run"][:5] and gh["review_run"][3] == "Review")
glances = [process.for_config(dict(process.example_config(), review=r), process.OVERVIEW_NODES, process.OVERVIEW_EDGES)[0]
           for r in ("github", "github-local", "local")]
check_true("and the same one on the glance", glances[0]["o_ghreview"][3] == "Review"
           and all(g["o_ghreview"] == glances[0]["o_ghreview"] for g in glances))
none = process.for_config(bare, process.NODES, process.EDGES)
check_true("no regression, no board: no gates for them, the flow carried past",
           not {"reg_local", "preview_ok", "prod_ok", "qa_check"} & set(none[0])
           and ("works", "pr") in {(a, b) for a, b, *_ in none[1]}
           and ("prod", "epilogue") in {(a, b) for a, b, *_ in none[1]})
check_true("merge auto with no QA to pass it stays the person's question, as merge_offer asks it",
           process.for_config(dict(merge="auto"), process.NODES, process.EDGES)[0]["merge"][4]
           == "merge: auto, but no QA passed it — so it is asked")
_bare = process.for_config(dict(_integrations=[]), process.OVERVIEW_NODES, process.OVERVIEW_EDGES)
check_true("no preview: no status session beside it", "o_epi_preview" not in _bare[0] and "o_epilogue" in _bare[0])
check_true("merge auto names who merges", process.for_config(dict(merge="auto", qa="auto"), process.NODES, process.EDGES)[0]["merge"][3]
           == "Merged by sclaude")

with tempfile.TemporaryDirectory() as tmp:
    main, tree = os.path.join(tmp, "main"), os.path.join(tmp, "tree")
    os.makedirs(os.path.join(main, ".git", "worktrees", "t"))
    for where, cfg in ((main, {"regression": {"local": ["e2e"]}, "review": None}),
                       (tree, {"regression": {"preview": ["e2e"]}, "review": "local",
                               "board": {"columns": {"done": "Done"}}})):
        os.makedirs(os.path.join(where, ".sclaude"), exist_ok=True)
        with open(os.path.join(where, ".sclaude", "config.json"), "w") as fh:
            json.dump(cfg, fh)
    with open(os.path.join(tree, ".git"), "w") as fh:
        fh.write("gitdir: %s\n" % os.path.join(main, ".git", "worktrees", "t"))
    got = process.config_of(tree)
check_true("config_of: a stage the tree adds is taken key by key",
           got.get("regression") == {"local": ["e2e"], "preview": ["e2e"]}, str(got))
check_true("config_of: null in the main checkout is no value", got.get("review") == "local", str(got))
with process.configured({"ship": "auto"}):
    check_true("ship: auto is sclaude's, as merge: auto and qa: auto are",
               process.NODES["ship"][0] == "sclaude" and process.NODES["ship"][3] == "Ship to Prod?",
               str(process.NODES["ship"][:4]))
with process.configured({"qa": "auto", "board": {"columns": {"done": "Done"}}}):
    check_true("qa: auto is sclaude's \"Skip QA?\"",
               process.NODES["qa_check"][0] == "sclaude" and process.NODES["qa_check"][3] == "Skip QA?",
               str(process.NODES["qa_check"][:4]))
    check_true("qa: auto has no QA verdict to wait for", "qa_verdict" not in process.NODES
               and ("qa_check", "handoff") in {(a, b) for a, b, _l, _k in process.EDGES}, str(sorted(process.NODES)))
with process.configured({"board": {"columns": {"done": "Done"}}}):
    check_true("qa: the verdict otherwise", "qa_verdict" in process.NODES)
    check_true("qa: the person's check otherwise", process.NODES["qa_check"][3] == "QA checks the criteria",
               str(process.NODES["qa_check"][:4]))
with process.configured({"qa": "auto-own", "board": {"columns": {"done": "Done"}}}):
    check_true("qa: auto-own still waits for the board's verdict on others' issues",
               "qa_verdict" in process.NODES and process.NODES["qa_check"][0] == "qa"
               and "author" in process.NODES["qa_check"][4], str(process.NODES["qa_check"][:5]))
with process.configured({}):
    check_true("ship: ask keeps the question in your lane",
               process.NODES["ship"][0] == "person" and process.NODES["ship"][3] == "Ship to production?",
               str(process.NODES["ship"][:4]))
check_true("QA is on the map by the Done column alone",
           "qa_check" in process.for_config({"board": {"columns": {"done": "Done"}}}, process.NODES, process.EDGES)[0]
           and "in_qa" not in process.for_config({"board": {"columns": {"done": "Done"}}}, process.NODES, process.EDGES)[0])
with process.configured({}):
    check_true("a place this map does not draw is lit where the flow goes on",
               process.on_map("qa_check") == "handoff", process.on_map("qa_check"))

# --- where a feature stands --------------------------------------------------

# A place only a smaller map draws lights the block of the whole process it
# happens inside, and every place lit sits on the overview step it belongs to.
import process_page  # noqa: E402
with process.configured(process.example_config()):
    _lit = process_page.lit_with()
check_true("a smaller map's place lights its block on the whole process",
           all(any(x in process.NODES for x in _lit.get(k, [])) for k in process.POSITIONS if k not in process.NODES
               and process.on_map(process.HOSTS.get(k, ""))),
           str({k: _lit.get(k) for k in process.POSITIONS if k not in process.NODES}))
import process_position  # noqa: E402
_now = datetime.datetime.now(datetime.timezone.utc).isoformat()
check_true("a local run at step 4 lights its block of the regression map beside the close",
           process_position.also({"step": "review", "regression": {"local": {"status": "running", "started": _now}}})
           == ["reg_local"]
           and process_position.also({"step": "review", "regression": {"local": {"fix_status": "red open"}}})
           == ["fix_local"]
           and process_position.also({"step": "code", "regression": {"local": {"status": "running", "started": _now}}})
           == [])
_parts1 = {"step": "code", "parts": {"total": 3, "current": 1},
           "regression": {"local": {"status": "running", "started": _now}}}
check_true("a part's regression lights the part's block and its R on the parts map",
           process_position.position(_parts1)[0] == "reg_local" and process_position.also(_parts1) == ["p_code"]
           and "R" in process.busy(_parts1).get("p_code", [])
           and process_position.also(dict(_parts1, regression={})) == [], str(process_position.also(_parts1)))
_gate = read("sclaude", "lib", "review", "review_gate.sh")
check_true("the gate writes a way out of its own pass whichever way it ends",
           all(w in _gate for w in ('review_back_edge "$wt" "$back_from"', "review_run review_close", "review_close review_run"))
           and "back_from=review_run" in _gate)
check_true("the flow's answer carries what is lit beside the place",
           '"also": also' in read("sclaude", "lib", "commands", "actions.sh")
           and "v.also" in read("sclaude", "lib", "flow", "process_live.js"))
check_true("the local regression at step 4 lights step 4, not step 2",
           process.POSITIONS["review_close"] == "o_review" and process.HOSTS["reg_local"] == "code")

now = datetime.datetime.now(datetime.timezone.utc).isoformat()
cases = [
    ("a step", {"step": "code"}, "", "code"),
    ("a local run", {"step": "code", "regression": {"local": {"status": "running", "started": now}}},
     "", "reg_local"),
    ("a local fix", {"step": "code", "regression": {"local": {"fix_status": "red open"}}}, "", "fix_local"),
    ("a local run at step 4", {"step": "review", "regression": {"local": {"status": "running", "started": now}}},
     "", "review_close"),
    ("a local fix at step 4", {"step": "review", "regression": {"local": {"fix_status": "red open"}}},
     "", "review_close"),
    ("parts accepted and not yet one branch", {"step": "pr", "parts": {"total": 2, "current": 1, "built": True, "accepted": True}},
     "", "p_join"),
    ("the parts joined: the feature's own review", {"step": "review", "parts": {"total": 2, "current": 1, "built": True, "accepted": True, "done": True},
                                                    "review": {"local": {"running": now}}}, "", "review_run"),
    ("a preview fix", {"step": "review", "regression": {"preview": {"fix_status": "open"}}}, "", "fix_preview"),
    ("an old run", {"step": "review", "regression": {"local": {"status": "running",
                                                               "started": "2020-01-01T00:00:00+00:00"}}},
     "", "review"),
    ("a sync", {"step": "done", "sync": {"runs": [{"session": "s"}]}}, "OPEN", "sync"),
    ("with QA", {"step": "done", "qa": {"sha": "abc"}}, "OPEN", "qa_check"),
    ("accepted", {"step": "done", "qa": {"sha": "abc", "accepted": "abc"}}, "OPEN", "merge_wait"),
    ("handed over", {"step": "done", "handoff": "abc"}, "OPEN", "merge_wait"),
    ("no preview yet", {"step": "done"}, "OPEN", "preview"),
    ("held", {"step": "done", "pr": 7, "deploy": {"prod": {"sha": "x"}},
              "regression": {"prod": {"status": "failed"}}}, "MERGED", "hold_ways"),
    ("a fix's own PR is not held", {"step": "done", "deploy": {"prod": {"sha": "x"}},
                                    "regression": {"prod": {"status": "failed"}}}, "OPEN", "preview"),
    ("production running", {"step": "done", "deploy": {"prod": {"sha": "x"}},
                            "regression": {"prod": {"status": "running", "started": now}}}, "MERGED", "prod"),
    ("a run cut off from an unrunnable hold is no hold",
     {"step": "done", "pr": 7, "deploy": {"prod": {"sha": "x"}},
      "regression": {"prod": {"status": "running", "started": "2020-01-01T00:00:00+00:00",
                              "unrunnable": True}}}, "MERGED", "done_cmd"),
    ("no pull request carries nothing", {"step": "done", "deploy": {"prod": {"sha": "x"}},
                                         "regression": {"prod": {"status": "failed"}}}, "MERGED", "done_cmd"),
    ("a run again from an unrunnable hold", {"step": "done", "deploy": {"prod": {"sha": "x"}},
                                             "regression": {"prod": {"status": "running", "started": now,
                                                                     "unrunnable": True}}}, "MERGED", "prod"),
    ("a fix merged in a new PR is not held by the old release",
     {"step": "done", "pr": 8, "deploy": {"prod": {"sha": "x", "pr": 7}},
      "regression": {"prod": {"status": "failed"}}}, "MERGED", "done_cmd"),
    ("held by the release of this PR", {"step": "done", "pr": 7, "deploy": {"prod": {"sha": "x", "pr": 7}},
                                        "regression": {"prod": {"status": "failed"}}}, "MERGED", "hold_ways"),
    ("rolled back", {"step": "done", "deploy": {"prod": {"sha": "x"}}, "rollback": {"prod": {"code": "done"}},
                     "regression": {"prod": {"status": "failed"}}}, "MERGED", "done_cmd"),
    ("merged", {"step": "done"}, "MERGED", "done_cmd"),
    ("on the way into the epilogue: its demo first",
     {"step": "done", "prod_pass": {"epilogue": True}}, "MERGED", "epilogue"),
    ("retro ran", {"step": "done", "retro": {"runs": [{"done": True}]}}, "MERGED", "cleanup"),
    ("a retro open", {"step": "done", "retro": {"runs": [{"session": "r"}]}}, "MERGED", "retro"),
    ("a retro resumed after its end", {"step": "done", "retro": {"runs": [
        {"session": "r", "done": True, "finished": "2026-01-01T10:00:00+00:00",
         "resumed": "2026-01-02T10:00:00+00:00"}]}}, "MERGED", "retro"),
    ("a retro resumed and ended again", {"step": "done", "retro": {"runs": [
        {"session": "r", "done": True, "finished": "2026-01-03T10:00:00+00:00",
         "resumed": "2026-01-02T10:00:00+00:00"}]}}, "MERGED", "cleanup"),
    ("a sync going ahead of the step", {"step": "code", "sync": {"runs": [{"session": "s", "started": now}]}},
     "", "sync"),
    ("a sync left unfinished, the step going on", {"step": "review", "steps": {"review": {"runs": [
        {"session": "r", "started": "2020-01-01T00:00:00+00:00", "resumed": now}]}},
        "sync": {"runs": [{"session": "s", "started": now, "finished": now}]}}, "", "review"),
    ("a sync left unfinished in a step before", {"step": "review", "review": {"local": {"running": now}},
                                                 "sync": {"runs": [{"session": "s", "started": now,
                                                                    "finished": now}]}}, "OPEN", "review_run"),
    ("a sync taken up again", {"step": "code", "sync": {"runs": [
        {"session": "s", "started": "2026-01-01T00:00:00+00:00", "finished": "2026-01-01T01:00:00+00:00",
         "resumed": now}]}}, "", "sync"),
    ("a sync killed long ago", {"step": "code", "sync": {"runs": [
        {"session": "s", "started": "2020-01-01T00:00:00+00:00"}]}}, "", "code"),
    ("a sync killed, then taken up a day later", {"step": "code", "sync": {"runs": [
        {"session": "s", "started": "2020-01-01T00:00:00+00:00", "resumed": now}]}}, "", "sync"),
    ("local review passes", {"step": "review", "review": {"local": {"running": now}}}, "OPEN", "review_run"),
    ("local review passes long killed", {"step": "review", "review": {"local": {"running": "2020-01-01T00:00:00+00:00"}}},
     "OPEN", "review"),
    ("asked to ship, or shipping", {"step": "done", "pr": 7, "prod_pass": {"shipping": now}}, "MERGED", "ship"),
    ("asked to ship, the answer a night away", {"step": "done", "pr": 7,
                                                "prod_pass": {"shipping": "2020-01-01T00:00:00+00:00"}},
     "MERGED", "ship"),
    ("no change", {"step": "done", "no_change": True}, "", "cleanup"),
    ("closed", {"step": "done"}, "CLOSED", "cleanup"),
    ("no answer", {"step": "done"}, "", "preview"),
]
for name, state, pr, want in cases:
    got, _why = process.position(state, pr)
    check_true("position: %s" % name, got == want, "want %s, got %s" % (want, got))
    # A sync is lit where its S turns (the page's syncAt).
    check_true("position: %s can be lit" % name, got in process.POSITIONS or got == "sync", got)
_, why = process.position({"step": "code", "friction": {"code-1": {"runs": [{"session": "f"}]}}})
check_true("position: an open friction review is said", "friction review" in why, why)
check_true("busy: a friction review open turns F on the step it follows",
           process.busy({"friction": {"review-3": {"runs": [{"session": "f"}]},
                                      "fix-local-1": {"runs": [{"session": "g", "done": True}]}}}) == {"review": ["F"]})
check_true("busy: a fixing session's review turns F on the fix",
           process.busy({"friction": {"fix-local-2": {"runs": [{"session": "f"}]}}}) == {"fix_local": ["F"]})
check_true("busy: a step's session never turns W: it does not write sclaude",
           process.busy({"steps": {"code": {"runs": [{"session": "c", "started": now}]}}}, {"approved": ["c"]}) == {})
check_true("busy: a session the workshop lets write turns W while its run is open",
           process.busy({"retro": {"runs": [{"session": "r", "started": now}]}}, {"approved": ["r"]}) == {"retro": ["W"]})
check_true("busy: not once that run ended",
           process.busy({"retro": {"runs": [{"session": "r", "started": now, "finished": now, "done": True}]}},
                        {"approved": ["r"]}) == {})
check_true("the badges carry a ring to turn", 'class="ring"' in process.doc() and "ring-turn" in process.doc())
check_true("_flow hands the busy badges to the page", '"busy": busy' in read("sclaude", "lib", "commands", "actions.sh"))
got, _ = process.position({"step": "done"}, "MERGED", {"session": "e", "done": False})
check_true("position: an epilogue broken off", got == "epilogue", got)

# The menu's words for a merged feature, from step_label itself.
def label(state, epilogue=None):
    with tempfile.TemporaryDirectory() as tmp:
        feature = os.path.join(tmp, ".sclaude", "local", "feature")
        os.makedirs(feature)
        with open(os.path.join(feature, "state.json"), "w") as fh:
            json.dump(dict(state, feature="f", branch="feat/f"), fh)
        if epilogue is not None:
            with open(os.path.join(tmp, "f.json"), "w") as fh:
                json.dump(epilogue, fh)
        script = ('LIB="$1"; source "$LIB/core/state.sh"; source "$LIB/core/steps.sh"; '
                  'D="$2"; branch_pr_state() { echo MERGED; }; epilogue_dir() { echo "$D"; }; step_label done "$D"')
        return subprocess.run(["bash", "-c", script, "bash", LIB, tmp],
                              capture_output=True, text=True, timeout=60).stdout.strip()
held = {"step": "done", "pr": 7, "deploy": {"prod": {"sha": "x"}}, "regression": {"prod": {"status": "failed"}}}
running = {"step": "done", "regression": {"prod": {"status": "running", "started": now}}}
for name, state, epi, want in [
        ("held", held, None, "steps done, production held"),
        ("production running", running, None, "steps done, production regression running"),
        ("asked to ship", {"step": "done", "prod_pass": {"shipping": now}}, None, "steps done, shipping to production"),
        ("an epilogue broken off", {"step": "done"}, {"session": "e", "done": False}, "6/7 epilogue"),
        ("the retro ran", {"step": "done", "retro": {"runs": [{"done": True}]}}, None, "all done"),
        ("merged", {"step": "done"}, None, "7/7 retro"),
        ("the map could not say", {"step": "done"}, ["not", "an", "object"], "4/7 done")]:
    got = label(state, epi)
    check_true("menu: %s reads %r" % (name, want), got == want, got)

# The command line answers the same, tab-separated, for cmd_flow.
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "state.json")
    with open(path, "w") as fh:
        json.dump({"step": "done"}, fh)
    out = subprocess.run([sys.executable, os.path.join(LIB, "flow", "process.py"), "position", path, "OPEN"],
                         capture_output=True, text=True, timeout=30).stdout
check_true("position from the command line", out.split("\t")[0] == "preview", out)

# --- the printed map ---------------------------------------------------------

doc = process.doc()
# The published page, where the site is here (benchlib.SITE_HERE).
if benchlib.SITE_HERE:
    committed = read("docs", "presentations", "bpmn_diagrams.html")
    sys.path.insert(0, os.path.join(ROOT, "docs", "presentations"))
    from build import PROCESS, published  # noqa: E402 — the site's visit counter, added as it is published
    check_true("bpmn_diagrams.html is current (python3 docs/presentations/build.py)",
               committed == published(doc, PROCESS))
    import process_configs  # noqa: E402 — the maps the site's emulator shows
    maps = process_configs.text()
    check_true("process_configs.json is current (python3 docs/presentations/build.py)",
               read("docs", "presentations", process_configs.NAME) == maps)
    maps = json.loads(maps)
    script = read("docs", "process-emulator.js")
    for key in process_configs.ORDER:
        offered = re.search(r"\['%s','[^']*',\[(.*?)\]\]" % key, script)
        check_true("the emulator offers the choices of %s that have maps" % key, offered
                   and set(re.findall(r"\['([^']+)'", offered.group(1))) == {s[key] for s in process_configs.settings()})
    with process.configured(process_configs.config(dict(
            review="github", preview="on", qa="auto", previewTests="on", merge="auto", ship="auto", prodTests="on", auto="on"))):
        check_true("auto mode asks for neither the plan nor the work on either map",
                   not {"approve", "works"} & set(process.NODES) and not {"o_approve", "o_works"} & set(process.OVERVIEW_NODES))
        check_true("and the flow goes past both", {("o_plan", "o_code"), ("o_code", "o_pr")}
                   <= {(a, b) for a, b, _l, _k in process.OVERVIEW_EDGES})
check_true("the doc has the detailed map as print sheets", 'id="sheets" class="print-only"' in doc
           and doc.count('class="sheet"') > 1)
check_true("the doc lets the paper be chosen", 'id="paper"' in doc and "cutSheets" in doc)
for n, title in enumerate(process.SECTIONS, start=1):
    shown = process.esc(title)
    check_true("section %d is a page of its own, its header and its heading one title" % n,
               re.search(r'<section style="page:s%d"[ >]' % n, doc) is not None
               and ('@page s%d{@top-left{content:"%s"' % (n, title)) in doc
               and re.search(r'<h2[^>]*>%s[ <]' % re.escape(shown), doc) is not None)
check_true("a header's title prints as written, not as an escape",
           "\\u" not in process.running_heads())
for cmd, _verb, when, _what, _target in process.COMMANDS:
    check_true("%s: its When names where it is open" % cmd, when in process.WHEN, when)
for when, at in process.WHEN.items():
    check_true("%s: open only on real places" % when, all(n in process.all_nodes() for n in at), str(at))
with process.configured(process.example_config()):
    model = process.client_model()
check_true("every edge can be pointed at", all(("e:%s" % k) in doc for k in model["edges"]))
placed = [i for i, c in enumerate(process.COMMANDS) if c[4]]
check_true("the commands with a place are pinned beside the maps", 'id="dock"' in doc and "pin-head" in doc
           and all(('<li data-key="c:%d">' % i) in doc for i in placed))
check_true("the commands with no place are not pinned",
           not any(('<li data-key="c:%d">' % i) in doc for i in range(len(process.COMMANDS)) if i not in placed))
check_true("a pinned command is named alone", process.short_command("sclaude regression <name> prod")
           == "regression prod" and process.short_command("sclaude <name>") == "continue")
check_true("every command row can be pointed at", all(('data-key="c:%d"' % i) in doc
                                                       for i in range(len(process.COMMANDS))))
check_true("the doc lists the commands", "sclaude return &lt;name&gt; [reason]" in doc)

# --- a feature's page, and the way to it -------------------------------------

page = process.page("x<y")
check_true("page escapes the label", "x&lt;y" in page and "x<y</h1>" not in page)
check_true("page asks for its state", "/__sclaude/flow/state?f=" in page)
# The address keeps the page's state (process_url.js): every map with ▶ is a
# section it can name, and the player and the selection answer it.
_plays = set(re.findall(r'data-play="([a-z]+)"', page))
check_true("page keeps its state in the address",
           "window.processUrl" in page and "window.player = player" in page and "selected: selected" in page
           and all('id="map-%s"' % m in page for m in _plays) and 'id="commands"' in page,
           str(sorted(m for m in _plays if 'id="map-%s"' % m not in page)))
_doc = process.doc()
check_true("the printable map keeps its state in the address too",
           "window.processUrl" in _doc and all('id="map-%s"' % m in _doc for m in ("detail", "overview", "workshop")))
known = subprocess.run(["bash", "-c", 'source "%s/tree/branches.sh"; gh() { echo ASKED; }; '
                        'PR_STATE_KNOWN=1 PR_STATE=MERGED branch_pr_state feat/x' % LIB],
                       capture_output=True, text=True, timeout=30).stdout.strip()
check_true("a pull request's state cmd_flow knows is not asked again", known == "MERGED", known)
check_true("cmd_flow hands it down", "local PR_STATE_KNOWN=1 PR_STATE=\"$pr_state\"" in read("sclaude", "lib", "commands", "actions.sh"))
check_true("_flow is a report", re.search(r"status\|ls\|dev\|[^\n]*\|_flow\|", sclaude) is not None)
check_true("_flow is dispatched", "_flow)" in dispatch and "cmd_flow" in dispatch)
proxy = read("bin", "sclaude-proxy")
check_true("the proxy serves the map as the project's config draws it",
           '"/__sclaude/flow"' in proxy and "model.page(label, model.config_of(found[0])," in proxy)
check_true("the proxy runs _flow", '"_flow"' in proxy)
check_true("the proxy lists the map", "/__sclaude/flow?f=" in proxy and 'MAP_NAME = "Process map (BPMN)"' in proxy)
check_true("the proxy serves the whole map for main, by its config",
           '"/__sclaude/bpmn"' in proxy and "model.doc(model.config_of(main[0])" in proxy)
check_true("the proxy opens code-server on a feature's tree, starting its service",
           'CODE_LOCAL = "http://127.0.0.1:8080"' in proxy and '"/__sclaude/code"' in proxy
           and '"folder": found[0]' in proxy and '"start", CODE_SERVICE' in proxy and "— Code Server" in proxy)
check_true("another site's page cannot start code-server", 'if code and cross_site("GET", headers):' in proxy)
check_true("code-server's local entry is the socket that starts it",
           "ListenStream=127.0.0.1:8080" in read("systemd", "code-server-local.socket"))
check_true("the gate frames the map", "path.startswith(FLOW_PREFIX)" in proxy
           and 'FLOW_PREFIX = "/__sclaude/flow?f="' in proxy)
check_true("the Mini App opens it at the same path, starting the server",
           '"/__sclaude/flow?f=%s&start=1" % dev[0]' in read("keepawake", "phone_access.py"))
check_true("the proxy starts the server for start=1", 'asked(url, "start") == "1"' in proxy)
check_true("the map's button starts sclaude dev without holding the bot",
           "setsid nohup sclaude dev --no-browser >/dev/null 2>&1 &" in read("keepawake", "handling.py"))
check_true("the step's header names the map", "flow_address" in read("sclaude", "lib", "cycle", "run.sh"))

# --- how a feature went ------------------------------------------------------

# The writers: session_runs and history_add, beside the state, in the tree.
with tempfile.TemporaryDirectory() as tmp:
    feat = os.path.join(tmp, ".sclaude", "local", "feature")
    os.makedirs(feat)
    st = os.path.join(feat, "state.json")
    with open(st, "w") as fh:
        json.dump({"step": "plan"}, fh)
    subprocess.run(["bash", "-c", 'source "%s/core/state.sh"; f="$1"; '
                    'session_runs "$f" steps.plan open s1; session_runs "$f" steps.plan end s1; '
                    'session_runs "$f" steps.plan open s1; session_runs "$f" steps.plan finish s1 finished; '
                    'history_add "$f" regression.local failed note=\'say "x"\'; '
                    'history_add "$f/../nowhere/state.json" qa in' % LIB, "_", st],
                   capture_output=True, text=True, timeout=30)
    rows = process.read_history(st)
    check_true("history is written beside the state, in the tree's .sclaude/local",
               process.HISTORY_FILE == "history.jsonl" and len(rows) == 5, str(rows))
    check_true("every sitting of a conversation is kept",
               [(r["what"], r["op"]) for r in rows[:4]] == [("steps.plan", "open"), ("steps.plan", "end"),
                                                              ("steps.plan", "open"), ("steps.plan", "finish")])
    check_true("history_add quotes its values", rows[-1].get("note") == 'say "x"', str(rows[-1]))
    check_true("no history where there is no feature", not os.path.exists(os.path.join(tmp, ".sclaude", "local", "nowhere")))


def at(hhmm, day=27):
    return "2026-10-%02dT%s:00+00:00" % (day, hhmm)


rows = [
    {"at": at("10:00"), "what": "steps.plan", "op": "open", "session": "p1"},
    {"at": at("10:10"), "what": "steps.plan", "op": "end", "session": "p1"},
    {"at": at("10:11"), "what": "steps.plan", "op": "open", "session": "p2"},
    {"at": at("10:20"), "what": "steps.plan", "op": "finish", "session": "p2"},
    {"at": at("10:21"), "what": "steps.code", "op": "open", "session": "c1"},
    {"at": at("11:00"), "what": "steps.code", "op": "end", "session": "c1"},
    {"at": at("11:30"), "what": "steps.code", "op": "open", "session": "c1"},
    {"at": at("12:00"), "what": "steps.code", "op": "end", "session": "c1"},
    {"at": at("13:00"), "what": "friction.code-1", "op": "open", "session": "f1"},
    {"at": at("13:10"), "what": "friction.code-1", "op": "finish", "session": "f1", "outcome": "fixed"},
    {"at": at("13:10"), "what": "friction.code-1", "op": "verdict", "verdict": "lifted"},
    {"at": at("13:11"), "what": "workshop", "op": "ready", "session": "f1"},
    {"at": at("13:12"), "what": "workshop", "op": "main"},
    {"at": at("14:00"), "what": "regression.local", "op": "start"},
    {"at": at("14:05"), "what": "regression.local", "op": "passed"},
    {"at": at("13:59"), "what": "friction.pr-1", "op": "empty"},
]
got = process.history({}, rows, "pr")
seq = [v.get("n") or tuple(v["pass"]) for v in got["visits"]]
check_true("history: a place entered again is entered again",
           # A plan's session broken off and opened again took it up: nothing ran
           # between them, and nothing is played there (REOPENED).
           seq[:6] == ["new", "prepare", "plan", "plan", "approve", "plan_check"], str(seq))
code = [v for v in got["visits"] if v.get("n") == "code"]
check_true("history: a conversation resumed is one stay, its sittings summed",
           len(code) == 1 and code[0].get("k") == 2 and code[0].get("s") == 69 * 60, str(code))
check_true("history: the places between are filled in along the map",
           seq[seq.index("code"):seq.index("pr") + 1] == ["code", ("friction", 0), ("workshop", 0), "works", ("regression", 0), "pr"],
           str(seq))
import process_history  # noqa: E402
ws_way = lambda ops: [x["n"] for x in process_history._workshop_way([{"op": o} for o in ops])][len(process_history.WORKSHOP_START):]
RETURN = ["w_change", "w_ready", "w_exit", "w_ready_gate"]
check_true("history: red asks the person; a session sent back plays the return; the answer ends the pass",
           (ws_way(["ready", "red"]),
            ws_way(["ready", "sent-back", "ready", "main"]),
            ws_way(["ready", "red", "reopened", "unready", "dropped"]),
            ws_way(["ready", "red", "main"]),
            ws_way(["ready", "asked", "pr"]),
            ws_way(["unready", "asked"])) ==
           (["w_leaks", "w_tests", "w_clear", "w_decide"],
            ["w_leaks", "w_tests"] + RETURN + ["w_leaks", "w_tests", "w_clear", "w_who", "w_main", "w_done"],
            ["w_leaks", "w_tests", "w_clear", "w_decide", "w_change", "w_exit", "w_ready_gate", "w_decide", "w_drop"],
            ["w_leaks", "w_tests", "w_clear", "w_decide", "w_who", "w_main", "w_done"],
            ["w_decide", "w_who", "w_pr", "w_done"],
            ["w_decide"]))
# The edges the code writes (history_edge) lead the played way.
def edge(hhmm, a, b, by, how="", **kw):
    return dict({"at": at(hhmm), "what": "edge", "op": "%s %s" % (a, b), "by": by, "how": how}, **kw)
def ws_pass(rows):
    return process.history({}, rows)["passes"]["workshop"][0]["steps"]
eg = ws_pass([{"at": at("09:00"), "what": "workshop", "op": "blocked", "session": "s"},
               edge("09:00", "w_exit", "w_ready_gate", "sclaude", session="s"),
               edge("09:00", "w_ready_gate", "w_decide", "sclaude", note="not finished", session="s")])
check_true("history: a change not finished goes to the question, past no check it did not meet",
           [x["n"] for x in eg][-3:] == ["w_exit", "w_ready_gate", "w_decide"]
           and not {"w_leaks", "w_tests", "w_clear"} & {x["n"] for x in eg}, str(eg))
eg = ws_pass([edge("09:00", "w_ready_gate", "w_leaks", "sclaude", session="s"),
               edge("09:00", "w_leaks", "w_tests", "setting", "sclaude.leaks=auto", note="2 line(s)", session="s"),
               edge("09:01", "w_tests", "w_clear", "sclaude", note="red: tests/a.py", session="s"),
               edge("09:01", "w_clear", "w_decide", "sclaude", session="s"),
               edge("10:00", "w_decide", "w_leaks", "person", "phone"),
               edge("10:00", "w_leaks", "w_tests", "sclaude"),
               edge("10:01", "w_tests", "w_clear", "sclaude"),
               edge("10:02", "w_clear", "w_who", "setting", "sclaude.contribute=send"),
               edge("10:02", "w_who", "w_main", "sclaude"),
               edge("10:02", "w_main", "w_done", "sclaude")])
tests_via = next(x for x in eg if x["n"] == "w_tests").get("via", {})
check_true("history: a way the setting took says so, and a send after red plays the tests again",
           [x["n"] for x in eg][[x["n"] for x in eg].index("w_ready_gate") + 1:] ==
           ["w_leaks", "w_tests", "w_clear", "w_decide", "w_leaks", "w_tests", "w_clear", "w_who", "w_main", "w_done"]
           and tests_via.get("by") == "setting" and tests_via.get("how") == "sclaude.leaks=auto"
           and tests_via.get("note") == "2 line(s)"
           and next(x for x in eg if x["n"] == "w_leaks" and x.get("via", {}).get("by") == "person")["via"]["how"] == "phone", str(eg))
eg = process.history({}, [
    {"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c"},
    {"at": at("09:30"), "what": "steps.code", "op": "end", "session": "c"},
    edge("09:30", "code", "works", "sclaude", "the session ended"),
    edge("09:40", "works", "code", "person", "terminal", note="the button is grey"),
    {"at": at("09:41"), "what": "steps.code", "op": "open", "session": "c"},
    {"at": at("10:00"), "what": "steps.code", "op": "end", "session": "c"},
    edge("10:00", "code", "works", "sclaude", "the session ended"),
    edge("10:05", "works", "pr", "person", "tab [n]"),
    {"at": at("10:06"), "what": "steps.pr", "op": "open", "session": "p"},
    {"at": at("10:20"), "what": "steps.pr", "op": "finish", "session": "p"},
    {"at": at("11:00"), "what": "retro", "op": "open", "session": "r"},
    {"at": at("11:20"), "what": "retro", "op": "finish", "session": "r"},
    edge("11:20", "retro", "retro_fix", "sclaude"),
    edge("11:20", "retro_fix", "cleanup", "sclaude", "git", note="no code changed"),
    edge("11:21", "cleanup", "kept", "person", "terminal")])["visits"]
eseq = [v.get("n") for v in eg]
vias = [v for v in eg if v.get("via")]
check_true("history: the cycle follows its edges, with who took each",
           eseq[eseq.index("code"):eseq.index("pr") + 1] == ["code", "works", "code", "works", "pr"]
           and [v["via"]["by"] for v in vias][:4] == ["sclaude", "person", "sclaude", "person"]
           and vias[1]["via"]["note"] == "the button is grey" and vias[3]["via"]["how"] == "tab [n]", str(eg))
check_true("history: edges past the last place play the gates no row enters",
           eseq[-3:] == ["retro_fix", "cleanup", "kept"] and eg[-1]["via"]["by"] == "person", str(eseq))

sy = process.history({}, [
    edge("09:00", "y_when", "merge_check", "sclaude"),
    edge("09:00", "merge_check", "sync", "sclaude", "git merge-tree", note="2 file(s)"),
    {"at": at("09:00"), "what": "sync", "op": "open", "session": "y"},
    {"at": at("09:20"), "what": "sync", "op": "finish", "session": "y"},
    edge("09:20", "sync", "merge_check", "session", "settled"),
    edge("09:20", "merge_check", "main_in", "sclaude"),
    edge("09:20", "main_in", "y_on", "sclaude")])["passes"]["sync"]
check_true("history: a sync plays along its edges and keeps its session's time",
           len(sy) == 1 and [x["n"] for x in sy[0]["steps"]] == ["y_when", "merge_check", "sync", "merge_check", "main_in", "y_on"]
           and next(x for x in sy[0]["steps"] if x["n"] == "sync").get("s") == 20 * 60, str(sy))

# A feature built in two parts: each part a pass on the parts map — its
# build in step 2, then, after step 2 over the whole (on the last part's
# pass), the parts joined — then steps 3 and 4 once, on the detailed map.
def build_rows(n, h, mine=True):
    """Part n's build from hour h; `mine`: with the part each row says."""
    p = {"part": str(n)} if mine else {}
    s = "%02d" % h
    return [
        dict({"at": at(s + ":00"), "what": "steps.code", "op": "open", "session": "c%d" % n}, **p),
        dict({"at": at(s + ":20"), "what": "steps.code", "op": "finish", "session": "c%d" % n}, **p),
        edge(s + ":20", "code", "works", "sclaude", **p), edge(s + ":20", "works", "pr", "sclaude", **p),
        dict({"at": at(s + ":21"), "what": "parts", "op": "built"}, **p)]


def feature_rows(h, wh):
    """The feature's own pull request and review from hour h, the parts
    joined."""
    s = "%02d" % h
    return [
        dict({"at": at(s + ":00"), "what": "steps.pr", "op": "open", "session": "pf"}, **wh),
        dict({"at": at(s + ":09"), "what": "steps.pr", "op": "finish", "session": "pf"}, **wh),
        edge(s + ":09", "pr", "pr_check", "sclaude", **wh), edge(s + ":09", "pr_check", "review_run", "sclaude", **wh),
        dict({"at": at(s + ":10"), "what": "review.local", "op": "start"}, **wh),
        dict({"at": at(s + ":15"), "what": "review.local", "op": "done"}, **wh)]


for mine in (True, False):
    wh = {"part": "whole"} if mine else {}
    split = process.history({}, [
        {"at": at("08:00"), "what": "steps.plan", "op": "open", "session": "pl"},
        {"at": at("08:30"), "what": "steps.plan", "op": "finish", "session": "pl"},
        {"at": at("08:59"), "what": "parts", "op": "capture", "total": "2"}]
        + build_rows(1, 9, mine) + build_rows(2, 10, mine) + [
        dict({"at": at("11:00"), "what": "steps.code", "op": "open", "session": "cw"}, **wh),
        dict({"at": at("11:30"), "what": "steps.code", "op": "finish", "session": "cw"}, **wh),
        edge("11:30", "code", "works", "sclaude", **wh), edge("11:40", "works", "pr", "person", **wh),
        dict({"at": at("11:40"), "what": "parts", "op": "accepted"}, **wh),
        dict({"at": at("11:41"), "what": "parts", "op": "joined", "total": "2"}, **wh)]
        + feature_rows(12, wh),
        transcripts={"c1": {"cost": 2.0}, "pf": {"cost": 1.0}, "cw": {"cost": 3.0}}.get)
    ps = split["passes"]["parts"]
    seqs = [[x["n"] for x in p["steps"]] for p in ps]
    how = "with each row's part" if mine else "from the rows' order"
    check_true("history: a split feature plays a pass of the parts map per part, " + how,
               seqs == [["p_split", "p_enter", "p_code", "p_built"],
                        ["p_enter", "p_code", "p_built", "p_whole", "p_join", "p_on"]]
               and [x.get("s") for x in ps[0]["steps"] if x["n"] == "p_code"] == [20 * 60]
               and next(x for x in ps[1]["steps"] if x["n"] == "p_whole").get("s") == 30 * 60, str(seqs))
    vs = [v.get("n") or v["pass"][0] for v in split["visits"]]
    check_true("history: a split feature's detailed map plays steps 2-4 once, the parts beside them, " + how,
               vs.count("code") == 1 and vs.count("pr") == 1 and "review_run" in vs
               and vs[vs.index("code") + 1:vs.index("code") + 3] == ["parts", "parts"]
               and vs.index("works") > vs.index("code") + 2, str(vs))
    cost = split["metrics"]["cost"]
    check_true("history: a part's sessions cost on the parts map, the feature's PR on the detailed one, " + how,
               cost.get("parts") == {"p_code": 2.0, "p_whole": 3.0} and cost.get("detail") == {"pr": 1.0}, str(cost))

stopped = process.history({}, [
    {"at": at("08:59"), "what": "parts", "op": "capture", "total": "3"}]
    + build_rows(1, 9) + build_rows(2, 10)[:2] + [
    {"at": at("10:30"), "what": "parts", "op": "stop", "part": "2"},
    {"at": at("11:00"), "what": "steps.code", "op": "open", "session": "cw", "part": "whole"},
    {"at": at("11:30"), "what": "steps.code", "op": "finish", "session": "cw", "part": "whole"},
    {"at": at("11:40"), "what": "parts", "op": "accepted", "part": "whole"},
    {"at": at("11:41"), "what": "parts", "op": "joined", "total": "1", "part": "1"},
    {"at": at("14:41"), "what": "steps.pr", "op": "open", "session": "pf", "part": "whole"}])
sq = [[x["n"] for x in p["steps"]] for p in stopped["passes"]["parts"]]
check_true("history: parts ended early are joined as kept, and go on to the feature's pull request",
           sq and sq[-1][-2:] == ["p_join", "p_on"], str(sq))

undone = process.history({}, [
    {"at": at("08:59"), "what": "parts", "op": "capture", "total": "2"},
    {"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c1", "part": "1"},
    {"at": at("09:10"), "what": "steps.code", "op": "end", "session": "c1", "part": "1"},
    {"at": at("09:20"), "what": "parts", "op": "uncapture"},
    {"at": at("09:21"), "what": "steps.code", "op": "open", "session": "c2"},
    {"at": at("09:30"), "what": "steps.code", "op": "finish", "session": "c2"},
    edge("09:30", "code", "works", "sclaude"), edge("09:40", "works", "pr", "person"),
    {"at": at("09:41"), "what": "steps.pr", "op": "open", "session": "p"},
    {"at": at("09:50"), "what": "steps.pr", "op": "finish", "session": "p"}])
uv = [v.get("n") for v in undone["visits"]]
check_true("history: after a replan undoes the split, steps 2-3 play on the detailed map",
           "works" in uv and "pr" in uv and len(undone["passes"]["parts"]) <= 1, str(uv))

fr = process.history({}, [
    edge("09:00", "f_log", "f_empty", "sclaude", key="code-1"),
    edge("09:00", "f_empty", "f_rules", "sclaude", key="code-1"),
    edge("09:00", "f_rules", "f_review", "sclaude", key="code-1"),
    {"at": at("09:00"), "what": "friction.code-1", "op": "open", "session": "f"},
    {"at": at("09:10"), "what": "friction.code-1", "op": "finish", "session": "f", "outcome": "reviewed"},
    edge("09:10", "f_review", "f_plan", "session", key="code-1"),
    edge("09:10", "f_plan", "f_decide", "person", key="code-1"),
    edge("09:10", "f_decide", "f_deliberate", "session", key="code-1"),
    edge("09:10", "f_deliberate", "f_verdict", "session", key="code-1"),
    edge("09:10", "f_verdict", "f_next", "sclaude", "nothing to push", key="code-1")])["passes"]["friction"]
check_true("history: a friction review plays along its edges, its time on the review",
           len(fr) == 1 and [x["n"] for x in fr[0]["steps"]] ==
           ["f_trip", "f_log", "f_empty", "f_rules", "f_review", "f_plan", "f_decide", "f_deliberate", "f_verdict", "f_next"]
           and next(x for x in fr[0]["steps"] if x["n"] == "f_review").get("s") == 10 * 60, str(fr))
empty = process.history({}, [{"at": at("09:00"), "what": "friction.pr-1", "op": "empty"},
                             edge("09:00", "f_log", "f_empty", "sclaude", key="pr-1"),
                             edge("09:00", "f_empty", "f_none", "sclaude", key="pr-1")])
check_true("history: an empty log written as edges is still no pass",
           not empty["passes"]["friction"] and not [v for v in empty["visits"] if "pass" in v], str(empty))

side = [v.get("n") for v in process.history({}, [
    edge("09:00", "new", "prepare", "person"),
    edge("09:00", "prepare", "board_start", "sclaude"),
    edge("09:00", "prepare", "plan", "sclaude"),
    {"at": at("09:01"), "what": "steps.plan", "open": "x", "op": "open", "session": "p"}])["visits"]]
check_true("history: a side place no arrow leaves is not played back to its parent",
           side == ["new", "prepare", "board_start", "plan"], str(side))
late = [v.get("n") for v in process.history({}, [
    {"at": at("09:00"), "what": "steps.pr", "op": "open", "session": "p"},
    {"at": at("09:10"), "what": "steps.pr", "op": "finish", "session": "p"},
    edge("09:10", "pr", "pr_check", "session"),
    edge("09:10", "pr_check", "review_run", "sclaude"),
    {"at": at("09:11"), "what": "review.local", "op": "start"},
    {"at": at("09:15"), "what": "review.local", "op": "end"},
    edge("09:15", "review_run", "review_close", "sclaude"),
    edge("09:15", "review_close", "review", "sclaude"),
    {"at": at("09:16"), "what": "steps.review", "op": "open", "session": "r"}])["visits"]]
check_true("history: an edge into a place written after the row that entered it is not played twice",
           late[late.index("pr"):] == ["pr", "pr_check", "review_run", "review_close", "review"], str(late))
none = process.history({}, [edge("09:00", "w_ask", "w_open", "person", session="f"),
                            edge("09:00", "w_open", "w_change", "sclaude", session="f"),
                            {"at": at("09:10"), "what": "workshop", "op": "none", "session": "f"}])
check_true("history: a workshop opened and left with nothing made is still no pass",
           not none["passes"]["workshop"] and not [v for v in none["visits"] if "pass" in v], str(none))
check_true("history: a sync's label ends on how it went, not on an edge",
           sy[0]["label"].endswith("· finish"), sy[0]["label"])

# once_edge: once in a pass, again after a way back into review, pr or preview.
with tempfile.TemporaryDirectory() as tree:
    os.makedirs(os.path.join(tree, ".sclaude", "local", "feature"))
    open(os.path.join(tree, ".sclaude", "local", "feature", "state.json"), "w").write("{}")
    subprocess.run(["bash", "-c", 'source "$1/sclaude/lib/core/state.sh"; t="$2"; '
                    'once_edge "$t" qa_check qa_verdict qa ""; once_edge "$t" qa_check qa_verdict qa ""; '
                    'edge_taken "$t" qa_check qa_verdict && echo taken >&2; '
                    'cycle_edge "$t" merge_wait preview sclaude ""; edge_taken "$t" qa_check qa_verdict || echo reset >&2; '
                    'once_edge "$t" qa_check qa_verdict qa ""', "-", ROOT, tree],
                   check=True, capture_output=True)
    ops = [json.loads(line)["op"] for line in open(os.path.join(tree, ".sclaude", "local", "feature", "history.jsonl"))]
    check_true("history: once_edge writes once in a pass, and again after a way back into the preview",
               ops == ["qa_check qa_verdict", "merge_wait preview", "qa_check qa_verdict"], str(ops))

# ...and so under pipefail, as bin/sclaude runs, with a history longer than
# a pipe holds: grep -q stopping early must not read as "not taken".
with tempfile.TemporaryDirectory() as tree:
    feature = os.path.join(tree, ".sclaude", "local", "feature")
    os.makedirs(feature)
    open(os.path.join(feature, "state.json"), "w").write("{}")
    with open(os.path.join(feature, "history.jsonl"), "w") as fh:
        # Read newest first, the way is met at once and grep stops while the
        # older lines are still being read.
        for n in range(3000):
            fh.write(json.dumps({"at": "x", "what": "note", "op": "filler %d" % n, "pad": "." * 40}) + "\n")
        fh.write(json.dumps({"at": "x", "what": "edge", "op": "qa_check qa_verdict"}) + "\n")
    subprocess.run(["bash", "-c", 'set -uo pipefail; source "$1/sclaude/lib/core/state.sh"; t="$2"; '
                    'once_edge "$t" qa_check qa_verdict qa ""', "-", ROOT, tree],
                   check=True, capture_output=True)
    ops = [json.loads(line)["op"] for line in open(os.path.join(feature, "history.jsonl"))]
    check_true("history: once_edge under pipefail finds a way taken in a long history",
               ops.count("qa_check qa_verdict") == 1, str(ops.count("qa_check qa_verdict")))

with tempfile.TemporaryDirectory() as tree:
    os.makedirs(os.path.join(tree, ".sclaude", "local", "feature"))
    open(os.path.join(tree, ".sclaude", "local", "feature", "state.json"), "w").write("{}")
    lp = subprocess.run(["bash", "-c", 'source "$1/sclaude/lib/core/state.sh"; t="$2"; '
                          'cycle_edge "$t" merge merge_wait person ""; '
                          'cycle_edge "$t" f_verdict f_next sclaude ""; cycle_edge "$t" fix_prod r_step4 session ""; '
                          'last_place "$t" qa_check qa_verdict handoff merge merge_wait', "-", ROOT, tree],
                         check=True, capture_output=True, text=True).stdout.strip()
    check_true("history: last_place reads the cycle's places past other maps' edges", lp == "merge_wait", lp)

# Every edge the code writes is drawn on its map; every arrow of a map the
# history records is written somewhere, or said to be seen only by others.
drawn_edges = {(a, b) for _n, _l, _nd, es in process.node_sets() for a, b, _x, _k in es}
with process.configured(process.example_config()):
    drawn_edges |= {(a, b) for _n, _l, _nd, es in process.node_sets() for a, b, _x, _k in es}
written = {}
for path in sorted(glob.glob(os.path.join(ROOT, "sclaude", "lib", "*", "*.sh"))):
    for m in re.finditer(r'\b\w*_edge\s+\S+\s+([a-z][a-z0-9_]*)\s+([a-z][a-z0-9_]*)\s+'
                         r'"?(person|setting|sclaude|session|qa|github|none|\$)', open(path).read()):
        written.setdefault((m.group(1), m.group(2)), os.path.relpath(path, ROOT))
check_true("history: every edge the code writes is drawn on a map",
           not [k for k in written if k not in drawn_edges], str([(k, v) for k, v in written.items() if k not in drawn_edges]))
check_true("history: every arrow of a recorded map is written, or said why not",
           not [k for k in drawn_edges if process_history._map_of(k[0]) in process_history.RECORDED
                and k not in written and k not in process_history.UNWRITTEN],
           str([k for k in drawn_edges if process_history._map_of(k[0]) in process_history.RECORDED
                and k not in written and k not in process_history.UNWRITTEN]))
check_true("history: what is said to be written by none is not written",
           not set(written) & set(process_history.UNWRITTEN), str(set(written) & set(process_history.UNWRITTEN)))
rg = got["passes"]["regression"]
check_true("history: a regression run is a pass on its own map, with its time",
           len(rg) == 1 and [x["n"] for x in rg[0]["steps"]] == ["r_local", "reg_local", "r_on"]
           and rg[0]["steps"][1].get("s") == 300, str(rg))
works = [v for v in got["visits"] if v.get("n") == "works"][0]
check_true("history: the time between goes to who it waited on", works.get("wait") and works.get("s") == 120 * 60, str(works))
check_true("history: it ends where the feature stands", got["visits"][-1] == {"n": "pr", "here": True}, str(got["visits"][-1]))
fr = got["passes"]["friction"]
check_true("history: an empty friction log is no pass", len(fr) == 1 and "code-1" in fr[0]["label"], str(fr))
check_true("history: a review that fixed sclaude in the workshop goes by its bug",
           [s["n"] for s in fr[0]["steps"]][-4:] == ["f_bug", "f_verdict", "f_push", "f_next"], str(fr[0]["steps"]))
ws = got["passes"]["workshop"]
check_true("history: a publication without its session is the last pass's",
           len(ws) == 1 and ws[0]["steps"][-1]["n"] == "w_done", str(ws))
nodes = process.all_nodes()
check_true("history: every place it plays is on a map",
           all(s["n"] in nodes for p in fr + ws for s in p["steps"])
           and all(v["n"] in process.NODES for v in got["visits"] if "n" in v))
check_true("history: every detailed place a feature stands on is on the overview",
           all(process.projection()[n] in process.OVERVIEW_NODES for n in process.POSITIONS))
# Where the feature left the map (deviations): a jump the map has no way
# for, a map of its own reached from no block with its letter; a history
# along the map has none.
check_true("deviations: none along the map", not any(v.get("off") for v in got["visits"]), str(got["visits"]))
# Two review sessions in a row: through the review and step 4's close,
# wherever the review runs — every map draws the same cycle.
_two = [{"at": at("09:00"), "what": "steps.review", "op": "open", "session": "r"},
        {"at": at("09:10"), "what": "steps.review", "op": "end", "session": "r"},
        {"at": at("09:20"), "what": "steps.review", "op": "open", "session": "s"}]
_ways = []
for _r in ("github", "local"):
    with process.configured(dict(process.example_config(), review=_r)):
        _ways.append([v["n"] for v in process.history({}, _two, "review")["visits"]])
check_true("history: played on the map the project draws",
           _ways == [["new", "review", "review_run", "review_close", "review"]] * 2, str(_ways))
# And by `process.py history`, which reads the project's config beside the
# state: a local review's tree plays through the close.
with tempfile.TemporaryDirectory() as _t:
    _fd = os.path.join(_t, ".sclaude", "local", "feature")
    os.makedirs(_fd)
    with open(os.path.join(_t, ".sclaude", "config.json"), "w") as _fh:
        # A preview to deploy to: without one the map draws no QA at all.
        json.dump({"review": "local", "deploy": {"preview": "deploy-it"}}, _fh)
    with open(os.path.join(_fd, "state.json"), "w") as _fh:
        _fh.write("{}")
    with open(os.path.join(_fd, process.process_history.HISTORY_FILE), "w") as _fh:
        _fh.write("".join(json.dumps(r) + "\n" for r in _two))
    _cli = subprocess.run([sys.executable, os.path.join(ROOT, "sclaude", "lib", "flow", "process.py"), "history",
                           os.path.join(_fd, "state.json"), "review"], capture_output=True, text=True, timeout=60)
    _vs = json.loads(_cli.stdout or "{}").get("visits", [])
    check_true("process.py history plays on the project's map",
               ([v["n"] for v in _vs], _vs[-1].get("here") if _vs else None)
               == (["new", "review", "review_run", "review_close", "review"], True), _cli.stdout[-300:] + _cli.stderr[-300:])
    # A place that map does not draw (no QA board) stands where it goes on.
    _cli = subprocess.run([sys.executable, os.path.join(ROOT, "sclaude", "lib", "flow", "process.py"), "history",
                           os.path.join(_fd, "state.json"), "in_qa"], capture_output=True, text=True, timeout=60)
    _vs = json.loads(_cli.stdout or "{}").get("visits", [])
    check_true("process.py history stands where the project's map goes on",
               [v["n"] for v in _vs if v.get("here")] == ["handoff"], _cli.stdout[-300:] + _cli.stderr[-300:])
    # No preview at all: no QA, no hand-off; it stands at the merge.
    with open(os.path.join(_t, ".sclaude", "config.json"), "w") as _fh:
        json.dump({"review": "local"}, _fh)
    _cli = subprocess.run([sys.executable, os.path.join(ROOT, "sclaude", "lib", "flow", "process.py"), "history",
                           os.path.join(_fd, "state.json"), "preview"], capture_output=True, text=True, timeout=60)
    _vs = json.loads(_cli.stdout or "{}").get("visits", [])
    check_true("process.py history without a preview stands at the merge",
               [v["n"] for v in _vs if v.get("here")] == ["merge"], _cli.stdout[-300:] + _cli.stderr[-300:])
# Production's suite as project_prod_suite_declined reads it: production
# singled out with no address is none; an address on another environment
# does not count, and a deploy that is not an object is no deploy.
import process_config  # noqa: E402
_local = {"env": ".env.local", "siteUrl": "http://localhost:3000"}
_prod = {"env": ".env.prod", "protected": True}
_suite = {"regression": {"prod": ["e2e"]}, "deploy": {"prod": "ship-it"}}
check_true("map: production with no address runs no suite",
           process_config.setting(dict(_suite, environments={"local": _local, "prod": _prod}), "regression.prod") is False)
check_true("map: production with an address runs its suite",
           process_config.setting(dict(_suite, environments={"prod": dict(_prod, siteUrl="https://x.example")}),
                                  "regression.prod") is True)
check_true("map: a deploy that is not an object is no deploy",
           process_config.setting({"deploy": "vercel", "_integrations": []}, "hosting.preview") is False)
# One review session resumed round after round shares its friction key: each
# round that logged something is followed by a review of its own, and the
# one after the second changes sclaude. Each review is a pass, so the change
# stands beside the review that made it, not between the rounds.
def _round(t0, t1, key="review-1"):
    return [{"at": at(t0), "what": "steps.review", "op": "open", "session": "r"},
            {"at": at(t1), "what": "steps.review", "op": "end", "session": "r"},
            {"at": at(t1), "what": "edge", "op": "review review_run", "by": "session"}]
def _look(t, key="review-1"):
    return [{"at": at(t), "what": "friction." + key, "op": "empty"},
            {"at": at(t), "what": "edge", "op": "f_log f_empty", "key": key},
            {"at": at(t), "what": "edge", "op": "f_empty f_none", "key": key}]
def _friction(t0, t1, who, key="review-1", change=False):
    rows = [{"at": at(t0), "what": "edge", "op": "f_log f_empty", "key": key},
            {"at": at(t0), "what": "edge", "op": "f_empty f_rules", "key": key},
            {"at": at(t0), "what": "edge", "op": "f_rules f_review", "key": key},
            {"at": at(t0), "what": "friction." + key, "op": "open", "session": who}]
    if change:
        rows += [{"at": at(t0), "what": "edge", "op": "w_ask w_open", "session": who},
                 {"at": at(t0), "what": "edge", "op": "w_open w_change", "session": who},
                 {"at": at(t1), "what": "workshop", "op": "ready", "session": who},
                 {"at": at(t1), "what": "workshop", "op": "main", "session": who}]
    return rows + [{"at": at(t1), "what": "friction." + key, "op": "finish", "session": who},
                   {"at": at(t1), "what": "friction." + key, "op": "verdict", "verdict": "lifted" if change else "kept"}]
_rounds = (_round("09:00", "09:10") + _friction("09:11", "09:20", "f1")
           + _round("09:21", "09:30") + _look("09:30")
           + _round("09:31", "09:40") + _friction("09:41", "09:50", "f2", change=True)
           + [{"at": at("09:51"), "what": "steps.review", "op": "open", "session": "r"}])
_got = process.history({}, _rounds, "review")
check_true("deviations: a change to sclaude by the second review of one key stands beside it",
           not any(v.get("off") for v in _got["visits"]), str([v.get("off") for v in _got["visits"] if v.get("off")]))
check_true("history: each review under one key is a pass of its own, named by its verdict",
           [p["label"].split(" · ", 1)[1] for p in _got["passes"]["friction"]] == ["review-1 · kept", "review-1 · lifted"],
           str([p["label"] for p in _got["passes"]["friction"]]))
# A round whose log held only rules is put off with no session (friction.sh
# writes `deferred`, no open, no finish): a pass of its own after a review,
# and a review after it is a pass of its own again.
def _put_off(t, key="review-1"):
    return [{"at": at(t), "what": "edge", "op": "f_log f_empty", "key": key},
            {"at": at(t), "what": "edge", "op": "f_empty f_rules", "key": key},
            {"at": at(t), "what": "friction." + key, "op": "deferred"},
            {"at": at(t), "what": "edge", "op": "f_rules f_classify", "key": key},
            {"at": at(t), "what": "edge", "op": "f_classify f_defer", "key": key}]
_got = process.history({}, _round("09:00", "09:10") + _friction("09:11", "09:20", "f1")
                       + _round("09:21", "09:30") + _put_off("09:30")
                       + _round("09:31", "09:40") + _friction("09:41", "09:50", "f2", change=True)
                       + [{"at": at("09:51"), "what": "steps.review", "op": "open", "session": "r"}], "review")
check_true("history: a review put off between two reviews of one key is a pass between them",
           [p["label"].split(" · ", 1)[1] for p in _got["passes"]["friction"]]
           == ["review-1 · kept", "review-1 · put off, no session", "review-1 · lifted"]
           and not any(v.get("off") for v in _got["visits"]),
           str([p["label"] for p in _got["passes"]["friction"]]) + str([v.get("off") for v in _got["visits"] if v.get("off")]))
# A round held for the person after one put off waits on its own: the put
# off stays where it ran, and the hold is a pass of its own.
_got = process.history({}, _round("09:00", "09:10") + _put_off("09:10") + _round("09:11", "09:20")
                       + [{"at": at("09:20"), "what": "edge", "op": "f_log f_empty", "key": "review-1"},
                          {"at": at("09:20"), "what": "edge", "op": "f_empty f_rules", "key": "review-1"},
                          {"at": at("09:20"), "what": "friction.review-1", "op": "held"},
                          {"at": at("09:20"), "what": "edge", "op": "f_rules f_away", "key": "review-1"},
                          {"at": at("09:21"), "what": "steps.review", "op": "open", "session": "r"}], "review")
check_true("history: a hold after a put-off review of one key waits on its own",
           [p["label"].split(" · ", 1)[1] for p in _got["passes"]["friction"]] == ["review-1 · put off, no session", "review-1"]
           and process.process_history._short(at("09:10")) in _got["passes"]["friction"][0]["label"],
           str([p["label"] for p in _got["passes"]["friction"]]))
# An empty look after a review plays no way inside it, and a re-read by hand
# (no look at the log) is a review of its own, wherever it comes.
_got = process.history({}, _round("09:00", "09:10") + _put_off("09:10") + _look("09:30")
                       + _round("09:31", "09:40") + _friction("09:41", "09:50", "f1") + _look("10:00")
                       + [{"at": at("10:05"), "what": "edge", "op": "f_rules f_review", "key": "review-1"},
                          {"at": at("10:05"), "what": "friction.review-1", "op": "open", "session": "g"},
                          {"at": at("10:10"), "what": "friction.review-1", "op": "finish", "session": "g"},
                          {"at": at("10:11"), "what": "steps.review", "op": "open", "session": "r"}], "review")
_ways = [[x["n"] for x in p["steps"]] for p in _got["passes"]["friction"]]
check_true("history: an empty look plays no way, a re-read is a pass of its own",
           len(_ways) == 3 and not any("f_none" in w for w in _ways) and _ways[0][-1] == "f_defer"
           and _ways[2][-1] != "f_defer", str(_ways))
# A look's `empty` row and its edge are one look, whatever second each got.
_one = _look("09:00")
_one[1] = dict(_one[1], at=at("09:00").replace(":00+", ":01+"))
check_true("history: an empty look is one look across a second's turn",
           len(set(process.process_history._friction_passes([dict(r) for r in _one]))) == 1)
odd = process.history({}, [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c"},
                           {"at": at("09:30"), "what": "steps.code", "op": "end", "session": "c"},
                           {"at": at("10:00"), "what": "steps.plan", "op": "open", "session": "p"}], "plan")["visits"]
check_true("deviations: a jump with no way on the map",
           [v["n"] for v in odd if v.get("off")] == ["plan"] and "no way from 2 · code to 1 · plan" in odd[-1]["off"], str(odd))
_jump = process.process_history.off_lines({"visits": odd})
check_true("deviations: a jump's line names when it happened",
           _jump == "- the map has no way from 2 · code to 1 · plan (once: %s)\n"
           % process.process_history._short(at("10:00")), _jump)
# One with no time says so rather than counting more than it shows.
check_true("deviations: an occurrence with no time says so",
           process.process_history.off_lines({"visits": odd + [{"n": "plan", "off": odd[-1]["off"]}]})
           == "- the map has no way from 2 · code to 1 · plan (2 times: %s; time unknown)\n"
           % process.process_history._short(at("10:00")))
odd = process.history({}, [{"at": at("09:00"), "what": "epilogue", "op": "open", "session": "e"},
                           {"at": at("09:10"), "what": "epilogue", "op": "finish", "session": "e"},
                           {"at": at("09:40"), "what": "sync", "op": "open", "session": "y"},
                           {"at": at("09:50"), "what": "sync", "op": "finish", "session": "y"},
                           {"at": at("10:00"), "what": "retro", "op": "open", "session": "r"}], "retro")["visits"]
check_true("deviations: a sync where no block carries S",
           [v["pass"][0] for v in odd if v.get("off")] == ["sync"], str(odd))
# The retrospective is given them as lines (retro.sh): one per cause, with
# the passes' times — a pass retried in the same wrong place is one line.
_twice = process.history({}, [
    {"at": at("09:00"), "what": "epilogue", "op": "open", "session": "e"},
    {"at": at("09:10"), "what": "epilogue", "op": "finish", "session": "e"},
    {"at": at("09:40"), "what": "sync", "op": "open", "session": "y"},
    {"at": at("09:50"), "what": "sync", "op": "finish", "session": "y"},
    {"at": at("09:55"), "what": "sync", "op": "open", "session": "z"},
    {"at": at("09:58"), "what": "sync", "op": "finish", "session": "z"},
    {"at": at("10:00"), "what": "retro", "op": "open", "session": "r"}], "retro")
_lines = process.process_history.off_lines(_twice).splitlines()
check_true("deviations: the retrospective's lines, one per cause with its times",
           len(_lines) == 1 and _lines[0].startswith("- a sync with main ran between")
           and "(2 times: " in _lines[0], str(_lines))
check_true("deviations: no lines along the map", not process.process_history.off_lines(got), process.process_history.off_lines(got))
# A friction review held for the person ([g]) through review rounds and
# reviewed at last opens sclaude's workshop: the pass begins where its
# session opened, beside the change to sclaude, not at the first hold.
def _held(t, key):
    return [edge(t, "f_log", "f_empty", "sclaude", key=key), edge(t, "f_empty", "f_rules", "sclaude", key=key),
            {"at": at(t), "what": "friction." + key, "op": "held"},
            edge(t, "f_rules", "f_away", "setting", "[g] in step 4", key=key)]
_late = process.history({}, _held("09:00", "review-3") + [
    {"at": at("09:05"), "what": "steps.review", "op": "open", "session": "r1"},
    {"at": at("09:10"), "what": "steps.review", "op": "end", "session": "r1"}] + _held("09:20", "review-3") + [
    {"at": at("09:30"), "what": "steps.review", "op": "open", "session": "r2"},
    {"at": at("09:40"), "what": "steps.review", "op": "end", "session": "r2"},
    edge("09:41", "f_rules", "f_review", "sclaude", "more than rules", key="review-3"),
    {"at": at("09:41"), "what": "friction.review-3", "op": "open", "session": "f"},
    edge("09:45", "w_ask", "w_open", "person", session="f"),
    edge("09:45", "w_open", "w_change", "sclaude", "sclaude core-open", session="f"),
    {"at": at("09:50"), "what": "workshop", "op": "ready", "session": "f"},
    {"at": at("09:51"), "what": "workshop", "op": "main", "session": "f"},
    {"at": at("09:52"), "what": "friction.review-3", "op": "finish", "session": "f", "outcome": "fixed"},
    {"at": at("09:53"), "what": "review.local", "op": "start"}], "review_run")
_seq = [v.get("n") or v["pass"][0] for v in _late["visits"]]
check_true("history: a held friction review's pass begins where it is reviewed, beside its change to sclaude",
           ("friction" in _seq and _seq.index("workshop") == _seq.index("friction") + 1
            and _seq.index("friction") > len(_seq) - 1 - _seq[::-1].index("review")
            and not process.process_history.off_lines(_late)), str(_seq) + process.process_history.off_lines(_late))
_never = process.history({}, _held("09:00", "review-4") + [
    {"at": at("09:05"), "what": "steps.review", "op": "open", "session": "r1"}], "review")
check_true("history: one held and never reviewed stands where it was last held",
           [v.get("n") or v["pass"][0] for v in _never["visits"]][:3] == ["new", "friction", "review"],
           str([v.get("n") or v.get("pass") for v in _never["visits"]]))
_again = process.history({}, [
    edge("09:00", "f_log", "f_empty", "sclaude", key="review-5"), edge("09:00", "f_empty", "f_rules", "sclaude", key="review-5"),
    edge("09:00", "f_rules", "f_review", "sclaude", "more than rules", key="review-5"),
    {"at": at("09:00"), "what": "friction.review-5", "op": "open", "session": "f"},
    {"at": at("09:10"), "what": "friction.review-5", "op": "finish", "session": "f", "outcome": "fixed"},
    {"at": at("09:20"), "what": "steps.review", "op": "open", "session": "r1"}] + _held("09:30", "review-5"), "review")
# A hold is never a re-read (friction.sh holds only a fresh log): after a
# review of the same key it is another review owed, waiting where it was
# held, and the first keeps its place.
_seq = [v.get("n") or v["pass"][0] for v in _again["visits"]]
check_true("history: a hold after a review of the same key is a review of its own, the first kept",
           _seq.count("friction") == 2 and _seq.index("friction") < _seq.index("review") < len(_seq) - 1 - _seq[::-1].index("friction"),
           str([v.get("n") or v.get("pass") for v in _again["visits"]]))
# A hold whose entries another key's review read never ends under its own
# key; the empty look after it and a re-read after that are not the hold's.
_rows = [dict(r) for r in _held("09:10", "review-1") + _look("09:30")
         + [{"at": at("10:05"), "what": "edge", "op": "f_rules f_review", "key": "review-1"},
            {"at": at("10:05"), "what": "friction.review-1", "op": "open", "session": "g"},
            {"at": at("10:10"), "what": "friction.review-1", "op": "finish", "session": "g"}]]
process.process_history._friction_passes(_rows)
check_true("history: an empty look ends a hold, and a re-read after it is a pass of its own",
           len({r["_fpass"] for r in _rows}) == 3 and _rows[0]["_fpass"] != _rows[-1]["_fpass"],
           str([(r["op"], r["_fpass"]) for r in _rows]))
# A review cut off (opened, never finished) and held later is placed where it
# is reviewed at last, as one held from the start is.
_cut = process.history({}, [
    edge("09:00", "f_log", "f_empty", "sclaude", key="review-6"), edge("09:00", "f_empty", "f_rules", "sclaude", key="review-6"),
    edge("09:00", "f_rules", "f_review", "sclaude", "more than rules", key="review-6"),
    {"at": at("09:00"), "what": "friction.review-6", "op": "open", "session": "f1"},
    {"at": at("09:05"), "what": "steps.review", "op": "open", "session": "r1"},
    {"at": at("09:10"), "what": "steps.review", "op": "end", "session": "r1"}] + _held("09:20", "review-6") + [
    {"at": at("09:30"), "what": "steps.review", "op": "open", "session": "r2"},
    {"at": at("09:40"), "what": "steps.review", "op": "end", "session": "r2"},
    edge("09:41", "f_rules", "f_review", "sclaude", "more than rules", key="review-6"),
    {"at": at("09:41"), "what": "friction.review-6", "op": "open", "session": "f2"},
    {"at": at("09:50"), "what": "friction.review-6", "op": "finish", "session": "f2", "outcome": "fixed"}], "review")
_cs = [v.get("n") or v["pass"][0] for v in _cut["visits"]]
check_true("history: a review cut off and held is placed where it is reviewed at last",
           _cs.count("friction") == 1 and _cs.index("friction") > [i for i, n in enumerate(_cs) if n == "review"][1], str(_cs))
# qa auto takes the verdict off the map (PASS): QA's check goes on to the
# handoff with no jump.
with process.configured({"qa": "auto", "merge": "auto",
                         "board": {"columns": {"backlog": "Backlog", "progress": "In progress", "qa": "In QA", "done": "Done"}}}):
    _qa = process.history({}, [edge("09:00", "preview", "in_qa", "sclaude"),
                               edge("09:00", "in_qa", "qa_check", "sclaude", "the issue moved to In QA"),
                               {"at": at("09:00"), "what": "qa", "op": "in"},
                               {"at": at("09:01"), "what": "qa", "op": "accepted"},
                               edge("09:02", "qa_check", "qa_verdict", "qa", "the board"),
                               edge("09:02", "qa_verdict", "handoff", "sclaude"),
                               {"at": at("09:02"), "what": "handoff", "op": "done"}], "handoff")
check_true("history: with qa auto the check goes on to the handoff, no way missing",
           not process.process_history.off_lines(_qa) and "qa_verdict" not in [v.get("n") for v in _qa["visits"]],
           process.process_history.off_lines(_qa) + str([v.get("n") for v in _qa["visits"]]))
# No board: neither In QA nor QA's check is on the map. The hand-off to QA
# is still recorded (`qa in`), and adds no place the map does not draw.
with process.configured({"deploy": {"preview": "deploy-it"}}):
    _nb = process.history({}, [edge("09:00", "preview", "in_qa", "sclaude"),
                               {"at": at("09:00"), "what": "qa", "op": "in"},
                               edge("09:01", "merge", "merge_wait", "github", note="it is still a draft")], "merge")
check_true("history: with no board a QA hand-off makes no way the map lacks",
           not process.process_history.off_lines(_nb)
           and not {"in_qa", "qa_check"} & {v.get("n") for v in _nb["visits"]},
           process.process_history.off_lines(_nb) + str([v.get("n") for v in _nb["visits"]]))
# A status session run_status marked as the preview's (`about`) plays on
# the epilogue's copy beside the preview, and the way on goes from the place
# before it: no deviation. One with no mark is the cycle's own epilogue.
def ep(t, session, op="open", about="preview"):
    row = {"at": at(t), "what": "epilogue", "op": op, "session": session}
    if about and op == "open":
        row["about"] = about
    return row
red_rows = [{"at": at("09:35"), "what": "deploy.preview", "op": "start"},
            {"at": at("09:38"), "what": "deploy.preview", "op": "done"},
            {"at": at("09:40"), "what": "regression.preview", "op": "start"},
            {"at": at("09:50"), "what": "regression.preview", "op": "failed"},
            ep("09:55", "e"), ep("10:00", "e", "finish")]
red = process.history({}, red_rows + [
    {"at": at("11:00"), "what": "steps.review", "op": "open", "session": "r"}], "review")["visits"]
seq = [v.get("n") or v["pass"][0] for v in red]
check_true("history: a red preview's status on its copy, after the run",
           seq[seq.index("preview"):] == ["preview", "regression", "epi_preview", "review"]
           and not any(v.get("off") for v in red), str(red))
vs = process.history({}, red_rows[:4] + [ep("09:55", "e", about="")], "epilogue")["visits"]
check_true("history: a status with no mark is the cycle's own epilogue",
           [v.get("n") for v in vs if "n" in v][-1] == "epilogue"
           and not any(v.get("n") == "epi_preview" for v in vs), str(vs))
# Green after a red status: written again, on the copy too.
vs = process.history({}, red_rows + [
    {"at": at("10:10"), "what": "steps.review", "op": "open", "session": "r"},
    {"at": at("10:15"), "what": "steps.review", "op": "finish", "session": "r"},
    {"at": at("10:20"), "what": "deploy.preview", "op": "start"},
    {"at": at("10:21"), "what": "deploy.preview", "op": "done"},
    {"at": at("10:22"), "what": "regression.preview", "op": "start"},
    {"at": at("10:23"), "what": "regression.preview", "op": "passed"},
    ep("10:24", "e2")], "epilogue")["visits"]
check_true("history: green after a red status is written again on the copy",
           [v.get("n") for v in vs if "n" in v].count("epi_preview") == 2
           and not any(v.get("off") for v in vs), str(vs))
# One finished from the menu while QA checks, or during the review: a step
# aside to the copy with no merge or ship filled in, no deviation, and back
# at the place it left.
vs = process.history({}, red_rows + [
    {"at": at("10:20"), "what": "deploy.preview", "op": "start"},
    {"at": at("10:21"), "what": "deploy.preview", "op": "done"},
    {"at": at("10:22"), "what": "regression.preview", "op": "start"},
    {"at": at("10:23"), "what": "regression.preview", "op": "passed"},
    {"at": at("10:25"), "what": "qa", "op": "in"},
    ep("11:00", "e3"), ep("11:05", "e3", "finish")], "qa_check")["visits"]
names = [v.get("n") for v in vs if "n" in v]
check_true("history: a rewrite finished from the menu during QA is the preview's copy",
           names[names.index("qa_check"):] == ["qa_check", "epi_preview", "qa_check"]
           and not {"merge", "merged", "ship", "epilogue"} & set(names)
           and not any(v.get("off") for v in vs), str(vs))
vs = process.history({}, red_rows + [
    {"at": at("10:10"), "what": "steps.review", "op": "open", "session": "r"},
    ep("10:20", "e4"), ep("10:25", "e4", "finish")], "review")["visits"]
check_true("history: a rewrite finished from the menu during the review is no deviation",
           [v.get("n") for v in vs if "n" in v][-3:] == ["review", "epi_preview", "review"]
           and not any(v.get("off") for v in vs), str(vs))
# The second time round, after the retrospective sent it back: the mark
# still decides, not what came before.
vs = process.history({}, [
    {"at": at("08:00"), "what": "merge", "op": "merged"},
    {"at": at("08:05"), "what": "deploy.prod", "op": "done"},
    ep("08:10", "p", about=""), ep("08:15", "p", "finish"),
    {"at": at("08:20"), "what": "retro", "op": "open", "session": "t"},
    {"at": at("08:30"), "what": "retro", "op": "finish", "session": "t"}] + red_rows)["visits"]
check_true("history: a red status the second time round is on the copy",
           [v.get("n") for v in vs if "n" in v][-1] == "epi_preview", str(vs))
# The mark is written by run_status, before the merge only, into the row.
gh_src = read("sclaude", "lib", "github", "outcome.sh")
run_src = re.search(r"^run_status\(\) \{\n.*?^\}\n", gh_src, re.S | re.M).group(0)
check_true("run_status marks a status before the merge as the preview's",
           '[[ -n "$pr" && "$pr" != null && "$merged" != MERGED ]] && about=preview' in run_src
           and 'SCLAUDE_ABOUT="$about" session_runs "$fstate" epilogue open' in run_src)
with tempfile.TemporaryDirectory() as wt:
    with open(os.path.join(wt, "state.json"), "w") as fh:
        json.dump({}, fh)
    subprocess.run(["bash", "-c", 'source "%s/core/state.sh"; SCLAUDE_ABOUT=preview session_runs "%s/state.json" epilogue open e1; '
                    'session_runs "%s/state.json" epilogue open e2' % (LIB, wt, wt)], check=True)
    with open(os.path.join(wt, "history.jsonl")) as fh:
        hist = [json.loads(line) for line in fh]
    check("the history row carries what the status is about",
          [r.get("about") for r in hist], ["preview", None])
# The rewrite is armed by any red run that got to its session, and cleared
# only by a green session that said its comments are written; red words
# standing over a green preview are not skipped by the fingerprint.
arm = run_src.find("status.preview_red true")
did_not_start = run_src.find('if [[ "$ran" -ne 1 ]]')
clear = run_src.find('"$written" -eq 1 ]]')
check_true("a red run arms the rewrite before the not-started exit, a written green one clears it",
           0 < run_src.find("session_closed") < arm < did_not_start < clear
           and "status.preview_red null" in run_src[clear:clear + 160]
           and 'written=1' in run_src)
check_true("the fingerprint does not skip red words over a green preview",
           'status.preview_red 2>/dev/null || true)" != true ]]' in run_src[:run_src.find("nothing changed, skipping")])
check_true("a resumed epilogue keeps its red preview",
           'state_set "$estate" preview_red' in run_src
           and '"$prod" "$wt" "$preview_red"' in "".join(read(*_p.split("/")) for _p in ("bin/sclaude", "sclaude/lib/commands/start.sh", "sclaude/lib/commands/menu.sh", "sclaude/lib/commands/step_commands.sh", "sclaude/lib/commands/done.sh", "sclaude/lib/commands/feature_commands.sh")))
check_true("the green rewrite is tried on every green pass",
           DEPLOY_FAMILY.count('status_green_again "$slug"') == 2)
with tempfile.TemporaryDirectory() as wt:
    os.makedirs(os.path.join(wt, ".sclaude", "local", "feature"))
    out = []
    for flag in ("true", "null"):
        with open(os.path.join(wt, ".sclaude", "local", "feature", "state.json"), "w") as fh:
            json.dump({"status": {"preview_red": json.loads(flag)}}, fh)
        out.append(subprocess.run(["bash", "-c", 'source "%s/core/state.sh"; for _m in github/github github/issue_sync github/board github/outcome; do source "%s/$_m.sh"; done; '
                                   'run_status() { echo "RAN $5 $6"; }; status_green_again s 7 9 OPEN "%s"'
                                   % (LIB, LIB, wt)], capture_output=True, text=True).stdout.strip())
    check("a green preview rewrites a red status, and only a red one", out, ["RAN 1 0", ""])
check_true("the page pauses on a deviation and says it",
           'id="pl-off"' in page and "function deviate(" in page and "if (s.off) deviate(" in page)
check_true("history: nothing recorded plays where it stands", process.history({}, [], "plan")["visits"] == [{"n": "plan", "here": True}])
def seq_of(rows, here=None):
    return [v.get("n") or tuple(v["pass"]) for v in process.history({}, rows, here)["visits"]]


got = seq_of([{"at": at("09:00"), "what": "steps.plan", "op": "open", "session": "a"},
              {"at": at("12:00"), "what": "steps.plan", "op": "drop", "session": "a"},
              {"at": at("12:00"), "what": "steps.plan", "op": "open", "session": "b"},
              {"at": at("12:30"), "what": "steps.plan", "op": "end", "session": "b"}])
check_true("history: a conversation that never took place is no stay", got.count("plan") == 1, str(got))
local = process.history({}, [{"at": at("09:00"), "what": "review.local", "op": "start"},
                             {"at": at("09:05"), "what": "fix.local", "op": "start"},
                             {"at": at("09:10"), "what": "fix.local", "op": "end"},
                             {"at": at("10:00"), "what": "review.local", "op": "start"},
                             {"at": at("10:04"), "what": "review.local", "op": "end"}])["visits"]
passes = [v for v in local if v.get("n") == "review_run"]
check_true("history: a start after an interrupted run is a stay of its own",
           len(passes) == 2 and passes[1]["s"] == 240, str(local))
got = seq_of([{"at": at("09:00"), "what": "qa", "op": "in"},
              {"at": at("10:00"), "what": "qa", "op": "accepted"},
              {"at": at("10:01"), "what": "merge", "op": "wait"},
              {"at": at("11:00"), "what": "qa", "op": "accepted"},
              {"at": at("11:01"), "what": "merge", "op": "wait"},
              {"at": at("12:00"), "what": "merge", "op": "merged"}])
check_true("history: QA Done seen again is not another verdict",
           got.count("qa_verdict") == 1 and got.count("merge_wait") == 1, str(got))
got = process.history({}, [{"at": at("09:00"), "what": "workshop", "op": "none", "session": "s"}])
check_true("history: a workshop left untouched is no pass", not got["passes"]["workshop"], str(got))
got = seq_of([{"at": at("09:00"), "what": "steps.review", "op": "open", "session": "a"},
              {"at": at("09:30"), "what": "steps.review", "op": "end", "session": "a"},
              {"at": at("09:31"), "what": "review.local", "op": "start"},
              {"at": at("09:35"), "what": "review.local", "op": "end"}])
check_true("history: no long way round is made up between two places",
           got[-2:] == ["review", "review_run"] and "merged" not in got, str(got))
review = [v for v in process.history({}, [
    {"at": at("09:00"), "what": "steps.review", "op": "open", "session": "r"},
    {"at": at("10:00"), "what": "steps.review", "op": "open", "session": "r"},
    {"at": at("10:30"), "what": "steps.review", "op": "end", "session": "r"}])["visits"] if v.get("n") == "review"]
check_true("history: a review carried on into its next round keeps the round",
           len(review) == 1 and review[0]["s"] == 90 * 60, str(review))
retro = [v for v in process.history({}, [
    {"at": at("09:00"), "what": "retro", "op": "open", "session": "t"},
    {"at": at("09:40"), "what": "retro", "op": "drop", "session": "t"}])["visits"] if v.get("n") == "retro"]
check_true("history: a retrospective nobody answered still took its time",
           len(retro) == 1 and retro[0]["s"] == 40 * 60, str(retro))
got = process.history({}, [{"at": at("09:00"), "what": "sync", "op": "open", "session": "a"},
                           {"at": at("12:00"), "what": "sync", "op": "open", "session": "b"},
                           {"at": at("12:30"), "what": "sync", "op": "end", "session": "b"}])
sy = got["passes"]["sync"]
check_true("history: a sync is a pass on its own map", [v.get("pass") for v in got["visits"]][-1] == ["sync", 0], str(got))
check_true("history: a conversation opened in place of a dead one is one stay",
           len(sy) == 1 and [x["n"] for x in sy[0]["steps"]].count("sync") == 1
           and [x for x in sy[0]["steps"] if x["n"] == "sync"][0]["s"] == 210 * 60, str(sy))
got = seq_of([{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "a"},
              {"at": at("10:00"), "what": "steps.review", "op": "open", "session": "r"},
              {"at": at("11:00"), "what": "steps.review", "op": "end", "session": "r"},
              {"at": at("12:00"), "what": "steps.code", "op": "open", "session": "b"},
              {"at": at("12:30"), "what": "steps.code", "op": "end", "session": "b"}])
check_true("history: a stay left open while the feature went elsewhere ends there",
           got.count("code") == 2 and got.index("review") < len(got) - 1 - got[::-1].index("code"), str(got))
sync = [x for x in process.history({}, [
    {"at": at("09:00"), "what": "sync", "op": "open", "session": "a"},
    {"at": at("09:50"), "what": "sync", "op": "open", "session": "b"},
    {"at": at("09:51"), "what": "sync", "op": "drop", "session": "b"}])["passes"]["sync"][0]["steps"]
        if x["n"] == "sync"]
check_true("history: a drop takes back only its own conversation",
           len(sync) == 1 and sync[0]["s"] == 50 * 60, str(sync))
summaries = {"c1": {"human": [[at("09:30"), 60, 3], [at("13:00"), 30, 1]], "cost": 2.5},
             "f1": {"human": [[at("11:05"), 10, 0]], "cost": 0.5}}
mrows = [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c1"},
         {"at": at("10:00"), "what": "steps.code", "op": "end", "session": "c1"},
         {"at": at("11:00"), "what": "friction.code-1", "op": "open", "session": "f1"},
         {"at": at("11:10"), "what": "friction.code-1", "op": "finish", "session": "f1", "outcome": "reviewed"},
         {"at": at("11:20"), "what": "regression.local", "op": "start"},
         {"at": at("11:25"), "what": "ask", "op": "answered", "from": "tty"},
         {"at": at("11:30"), "what": "regression.local", "op": "passed"},
         {"at": at("12:00"), "what": "command", "op": "return", "run": "1.1"}]
m = process.history({}, mrows, "review", summaries.get)["metrics"]
check_true("metrics: each time the person stepped in counts where the feature stood",
           m["input"]["detail"] == {"code": 2, "works": 1} and m["input"]["friction"] == {"f_review": 1}
           and m["input"]["regression"] == {"reg_local": 1}
           and m["input"]["detail"].get("review") is None, str(m))
check_true("metrics: a session costs where it ran",
           m["cost"] == {"detail": {"code": 2.5}, "friction": {"f_review": 0.5}}, str(m))
h = process.history({}, mrows + [{"at": at("13:30"), "what": "steps.code", "op": "open", "session": "c2"},
                                 {"at": at("14:00"), "what": "steps.code", "op": "end", "session": "c2"}],
                    "review", dict(summaries, c2={"human": [[at("13:40"), 5, 0]], "cost": 1.0}).get)
stays = [v.get("m") for v in h["visits"] if v.get("n") == "code"]
check_true("metrics: each stay carries its own share, for the player's count",
           stays == [{"input": 2, "wait": 90, "cost": 2.5, "time": 3600}, {"input": 1, "wait": 5, "cost": 1.0, "time": 1800}]
           and h["metrics"]["input"]["detail"]["code"] == 3, str(stays))
tw = process.history({}, [{"at": at("10:30"), "what": "steps.review", "op": "open", "session": "r"},
                         {"at": at("11:20"), "what": "regression.local", "op": "start"},
                         {"at": at("11:30"), "what": "regression.local", "op": "passed"},
                         {"at": at("12:30"), "what": "steps.review", "op": "end", "session": "r"}],
                    "review", {}.get)["metrics"]
check_true("metrics: a step's time gives up what a regression ran inside it, so no minute counts twice",
           tw["time"]["detail"]["review"] == 6600 and tw["time"]["regression"]["reg_local"] == 600, str(tw["time"]))
# A regression in the middle splits the stay in two, as the player plays it.
check_true("metrics: the times a place was entered go beside its time",
           tw["visits"]["detail"]["review"] == 2, str(tw["visits"]))
import datetime as _dt
_ago = lambda h: (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=h)).isoformat(timespec="seconds")
# What sclaude's state says is going: a run of that step begun (or taken up)
# a moment ago, not finished.
def going_in(step):
    return {"step": step, "steps": {step: {"runs": [{"started": _ago(0.1)}]}}}
_open = _ago(3)
live = process.history(going_in("code"), [{"at": _open, "what": "steps.code", "op": "open", "session": "c"}],
                       "code", {}.get)
check_true("metrics: the step going on counts its open sitting up to now",
           10790 <= live["metrics"]["time"]["detail"].get("code", 0) <= 10830, str(live["metrics"]["time"]))
after = process.history(going_in("review"), [{"at": _ago(3), "what": "steps.review", "op": "open", "session": "r", "run": "A"},
                             {"at": _ago(2), "what": "regression.local", "op": "start", "run": "A"},
                             {"at": _ago(1), "what": "regression.local", "op": "passed", "run": "A"}],
                        "review", {}.get)["metrics"]["time"]
check_true("metrics: the step going on counts its open sitting after a pass, less the pass",
           7190 <= after["detail"].get("review", 0) <= 7230 and after["regression"]["reg_local"] == 3600, str(after))
gap = process.history({}, [{"at": at("10:00"), "what": "steps.review", "op": "open", "session": "r"},
                           {"at": at("11:00"), "what": "steps.review", "op": "end", "session": "r"},
                           {"at": at("11:10"), "what": "friction.review-1", "op": "open", "session": "f"},
                           {"at": at("11:40"), "what": "friction.review-1", "op": "end", "session": "f"},
                           {"at": at("12:00"), "what": "steps.review", "op": "open", "session": "r"},
                           {"at": at("13:00"), "what": "steps.review", "op": "end", "session": "r"}],
                      "review", {}.get)
gt = gap["metrics"]["time"]
check_true("metrics: a pass between two sittings takes nothing off them, and the wait it fell in gives it up",
           gt["detail"]["review"] == 7200 and gt["friction"]["f_review"] == 1800
           and sum(v for m, d in gt.items() if m != "ahead" for v in d.values()) == 3 * 3600, str(gt))
stale = process.history({}, [{"at": _ago(50), "what": "steps.code", "op": "open", "session": "c"},
                             {"at": _ago(49), "what": "steps.review", "op": "open", "session": "r"},
                             {"at": _ago(48), "what": "steps.review", "op": "end", "session": "r"}],
                        "code", {}.get)["metrics"]["time"]
check_true("metrics: an older stay left open, with places after it, ends where the next began",
           stale["detail"].get("code") == 3600, str(stale))
back = process.history(going_in("review"), [{"at": _ago(6), "what": "steps.review", "op": "open", "session": "r", "run": "A"},
                            {"at": _ago(5), "what": "steps.review", "op": "end", "session": "r", "run": "A"},
                            {"at": _ago(3), "what": "steps.review", "op": "open", "session": "r", "run": "B"},
                            {"at": _ago(2), "what": "regression.local", "op": "start", "run": "B"},
                            {"at": _ago(1), "what": "regression.local", "op": "passed", "run": "B"}],
                       "review", {}.get)
going = [v for v in back["visits"] if v.get("live")]
check_true("history: the sitting going on counts on its stay, less the pass, with no wait laid over it",
           len(going) == 1 and going[0]["n"] == "review" and 3600 + 7190 <= going[0]["m"]["time"] <= 3600 + 7230
           and not any(v.get("wait") for v in back["visits"]), str(back["visits"]))
fr2 = process.history({}, [{"at": at("09:00"), "what": "steps.review", "op": "open", "session": "r"},
                           {"at": at("09:30"), "what": "steps.review", "op": "end", "session": "r"},
                           {"at": at("10:00"), "what": "friction.review-1", "op": "open", "session": "f"},
                           {"at": at("10:30"), "what": "friction.review-1", "op": "open", "session": "g"},
                           {"at": at("11:00"), "what": "friction.review-1", "op": "end", "session": "g"}],
                      "review", {}.get)["metrics"]["time"]
# Opened again after a Ctrl-C or a conversation that died: the sitting
# before has no end that can be told, so it counts nothing, not the gap.
check_true("metrics: a friction review opened again counts only the sittings that ended",
           fr2["friction"]["f_review"] == 1800, str(fr2))
cmd = process.history(going_in("code"), [{"at": _ago(3), "what": "steps.code", "op": "open", "session": "c", "run": "A"},
                           {"at": _ago(1), "what": "command", "op": "status", "run": "B"}],
                      "code", {}.get)["visits"]
check_true("history: a command from another terminal leaves the step going on going",
           any(v.get("live") and v["n"] == "code" for v in cmd), str(cmd))
dead = process.history({}, [{"at": _ago(30), "what": "steps.code", "op": "open", "session": "c", "run": "A"},
                            {"at": _ago(29), "what": "ask", "op": "answered", "run": "A"},
                            {"at": _ago(10), "what": "steps.review", "op": "open", "session": "r", "run": "B"},
                            {"at": _ago(9), "what": "steps.review", "op": "end", "session": "r", "run": "B"}],
                       "review", {}.get)["metrics"]["time"]["detail"]
check_true("history: a stay of a run cut off ends at that run's last line, not at the next place",
           dead.get("code") == 3600, str(dead))
down = process.history({}, [{"at": at("10:00"), "what": "retro", "op": "open", "session": "t", "run": "A"},
                            {"at": at("10:20"), "what": "ask", "op": "answered", "run": "A"},
                            {"at": at("13:00"), "what": "retro", "op": "open", "session": "t", "run": "B"},
                            {"at": at("13:30"), "what": "retro", "op": "end", "session": "t", "run": "B"}],
                       "retro", {}.get)["visits"]
check_true("history: a conversation opened again by another run leaves out the time its dead run stood still",
           [(v.get("s"), bool(v.get("unsure"))) for v in down if v.get("n") == "retro"] == [(3000, True)], str(down))
same = process.history({}, [{"at": at("10:00"), "what": "retro", "op": "open", "session": "t", "run": "A"},
                            {"at": at("11:00"), "what": "retro", "op": "open", "session": "t", "run": "A"},
                            {"at": at("11:30"), "what": "retro", "op": "end", "session": "t", "run": "A"}],
                       "retro", {}.get)["visits"]
check_true("history: a conversation carried on in the same run counts its whole time",
           [v.get("s") for v in same if v.get("n") == "retro"] == [5400], str(same))
loose = process.history({}, [{"at": _ago(30), "what": "steps.code", "op": "open", "session": "c"},
                             {"at": _ago(29), "what": "ask", "op": "answered"}],
                        "code", {}.get)["visits"]
check_true("history: a stay whose rows name no run ends at the last line written after it, marked a guess",
           not any(v.get("live") for v in loose)
           and [v.get("s") for v in loose if v.get("n") == "code"] == [3600]
           and all(v.get("unsure") for v in loose if v.get("n") == "code"), str(loose))
idle = process.history({}, [{"at": _ago(1), "what": "steps.code", "op": "open", "session": "c", "run": "A"}],
                       "code", {}.get)["visits"]
check_true("history: a sitting the state does not have going counts nothing up to now, and says so",
           not any(v.get("live") for v in idle) and any(v.get("unsure") for v in idle if v.get("n") == "code"),
           str(idle))
reg = process.history({"step": "review", "regression": {"local": {"status": "running", "started": _ago(0.5)}}},
                      [{"at": _ago(0.5), "what": "regression.local", "op": "start", "run": "A"}],
                      "review", {}.get)
check_true("history: a regression the state has running counts up to now",
           reg["metrics"]["time"].get("regression", {}).get("reg_local", 0) >= 1790, str(reg["metrics"]["time"]))
long = process.history({"step": "code", "steps": {"code": {"runs": [{"session": "c", "started": _ago(5)}]}}},
                       [{"at": _ago(5), "what": "steps.code", "op": "open", "session": "c", "run": "A"}],
                       "code", {}.get)["visits"]
check_true("history: a step open five hours, as the state has it, still goes on",
           any(v.get("live") and v["n"] == "code" and v["s"] >= 5 * 3600 - 30 for v in long), str(long))
wait = process.history({}, [{"at": _ago(4), "what": "merge", "op": "wait", "run": "A"}],
                       "merge_wait", {}.get)["visits"]
check_true("history: a wait the feature stands in counts up to now",
           any(v.get("live") and v["n"] == "merge_wait" for v in wait), str(wait))
sy2 = process.history({}, [{"at": _ago(5), "what": "steps.code", "op": "open", "session": "c0", "run": "A"},
                           {"at": _ago(4), "what": "sync", "op": "open", "session": "s", "run": "A"},
                           {"at": _ago(3), "what": "ask", "op": "answered", "run": "A"}],
                      "code", {}.get)["passes"]["sync"][0]["steps"]
got = [x for x in sy2 if x["n"] == "sync"][0]
check_true("history: a sync ended unseen counts to its run's last line, a guess",
           got.get("s") == 3600 and got.get("unsure"), str(got))
moved = process.history({"step": "code", "steps": {"review": {"runs": [{"session": "r", "started": _ago(30)}]},
                                                    "code": {"runs": [{"session": "c", "started": _ago(20), "done": True}]}}},
                        [{"at": _ago(30), "what": "steps.review", "op": "open", "session": "r", "run": "A"},
                         {"at": _ago(29), "what": "ask", "op": "answered", "run": "A"},
                         {"at": _ago(20), "what": "steps.code", "op": "open", "session": "c", "run": "B"},
                         {"at": _ago(19), "what": "steps.code", "op": "end", "session": "c", "run": "B"}],
                        "code", {}.get)["visits"]
check_true("history: a step's run left open is not going once the feature has moved to another step",
           not any(v.get("live") for v in moved) and any(v.get("unsure") for v in moved if v.get("n") == "review"),
           str(moved))
sy3 = process.history({}, [{"at": _ago(5), "what": "sync", "op": "open", "session": "s", "run": "A"},
                           {"at": _ago(4.9), "what": "steps.code", "op": "open", "session": "c", "run": "A"},
                           {"at": _ago(2), "what": "steps.code", "op": "end", "session": "c", "run": "A"}],
                      "code", {}.get)["passes"]["sync"][0]["steps"]
got3 = [x for x in sy3 if x["n"] == "sync"][0]
check_true("history: a sync ended unseen ends where the next place began, if before its run's last line",
           got3.get("s") == 360 and got3.get("unsure"), str(got3))
dep = process.history({}, [{"at": _ago(5), "what": "deploy.preview", "op": "start", "run": "A"}],
                      "preview", {}.get)["visits"]
check_true("history: a deploy cut off, where the position names the next preview, is no stay going on",
           not any(v.get("live") for v in dep), str(dep))
sy4 = process.history({"sync": {"runs": [{"session": "s", "started": _ago(0.5)}]}},
                      [{"at": _ago(0.5), "what": "sync", "op": "open", "session": "s", "run": "A"}],
                      "code", {}.get)["passes"]["sync"][0]["steps"]
got4 = [x for x in sy4 if x["n"] == "sync"][0]
check_true("history: a sync going on counts up to now and has no end yet",
           got4.get("live") and "to" not in got4 and got4.get("s", 0) >= 1790, str(got4))
sy5 = process.history({}, [{"at": at("11:00"), "what": "sync", "op": "open", "session": "s", "run": "r2"},
                           {"at": at("11:10"), "what": "sync", "op": "stall", "session": "s", "run": "r2"},
                           {"at": at("11:20"), "what": "steps.code", "op": "open", "session": "c", "run": "r3"},
                           {"at": at("12:00"), "what": "steps.code", "op": "end", "session": "c", "run": "r3"},
                           {"at": at("13:00"), "what": "sync", "op": "open", "session": "s", "run": "r4"},
                           {"at": at("13:40"), "what": "ask", "op": "answered", "run": "r4"}],
                      "code", {}.get)["passes"]["sync"]
got5 = [x for p in sy5 for x in p["steps"] if x["n"] == "sync"]
check_true("history: a sync taken up again after a later place counts its sitting to its run's last line",
           sum(x.get("s", 0) for x in got5) == 600 + 2400, str(got5))
mw = process.history({}, [{"at": _ago(5), "what": "merge", "op": "wait", "run": "A"},
                          {"at": _ago(1), "what": "friction.ship-1", "op": "open", "session": "f", "run": "A"},
                          {"at": _ago(0.5), "what": "friction.ship-1", "op": "end", "session": "f", "run": "A"}],
                     "merge_wait", {}.get)["visits"]
check_true("history: a pass during a wait is not the feature leaving it",
           any(v.get("live") and v["n"] == "merge_wait" for v in mw), str(mw))
rt = process.history({}, [{"at": _ago(5), "what": "retro", "op": "open", "session": "t", "run": "A"},
                          {"at": _ago(4), "what": "workshop", "op": "pending", "session": "t", "run": "A"},
                          {"at": _ago(3), "what": "ask", "op": "answered", "run": "A"}],
                     "cleanup", {}.get)["visits"]
check_true("history: a workshop written in the middle of a conversation does not end it",
           [v.get("s") for v in rt if v.get("n") == "retro"] == [7200], str(rt))
rg = process.history({}, [{"at": at("10:00"), "what": "regression.local", "op": "start", "run": "A"},
                          {"at": at("10:10"), "what": "steps.review", "op": "open", "session": "r", "run": "A"},
                          {"at": at("11:10"), "what": "steps.review", "op": "end", "session": "r", "run": "A"}],
                     "review", {}.get)
rgs = [x for p in rg["passes"]["regression"] for x in p["steps"] if x["n"] == "reg_local"]
check_true("history: a regression cut off ends where the next place began",
           rgs and rgs[-1].get("s") == 600 and rgs[-1].get("unsure")
           and rg["metrics"]["time"]["detail"]["review"] == 3600, str(rgs))
dp = process.history({}, [{"at": at("10:00"), "what": "deploy.preview", "op": "start", "run": "r1"},
                          {"at": at("10:02"), "what": "ask", "op": "answered", "run": "r1"},
                          {"at": "2026-10-28T09:00:00+00:00", "what": "steps.code", "op": "open", "session": "c", "run": "r2"}],
                     "code", {}.get)["visits"]
pv = [v for v in dp if v.get("n") == "preview"]
check_true("history: a deploy cut off ends at its run's last line, a guess, not at the next day's place",
           pv and pv[0].get("s") == 120 and pv[0].get("unsure"), str(pv))
mw2 = process.history({}, [{"at": at("10:00"), "what": "merge", "op": "wait", "run": "A"},
                           {"at": at("11:00"), "what": "friction.ship-1", "op": "open", "session": "f", "run": "A"},
                           {"at": at("11:30"), "what": "friction.ship-1", "op": "end", "session": "f", "run": "A"},
                           {"at": at("12:00"), "what": "merge", "op": "wait", "run": "B"},
                           {"at": at("13:00"), "what": "merge", "op": "merged", "run": "B"}],
                      "done", {}.get)["metrics"]["time"]["detail"]
check_true("history: a wait entered again after a pass keeps the time the pass ran in it",
           mw2.get("merge_wait", 0) >= 3 * 3600 - 1800, str(mw2))
rb = process.history({}, [{"at": at("10:00"), "what": "regression.prod", "op": "start", "run": "A"},
                          {"at": at("10:05"), "what": "ask", "op": "answered", "run": "A"},
                          {"at": at("15:00"), "what": "rollback.prod", "op": "done", "run": "B"},
                          {"at": at("15:30"), "what": "ask", "op": "answered", "run": "B"}],
                     "prod", {}.get)["passes"]["regression"]
rbs = [x for p in rb for x in p["steps"] if x["n"] == "prod_ok"]
check_true("history: a regression cut off ends by the run that started it, not a later rollback's",
           rbs and rbs[0].get("s") == 300, str(rbs))
check_true("the page marks a time that is a guess with ⚠, on the block, the map and the feature",
           "guess ? ' ⚠' : ''" in page and "totals('unsure', b.dataset.map)" in page
           and "lead && lead.guess ? ' ⚠' : ''" in page)
check_true("the player's clock measures the longest words it will say, once",
           "if (w.length > longest.length) longest = w;" in page)
check_true("the history sends no sittings' spans out",
           "_spans" not in json.dumps(gap), "")
check_true("the page shows a stay going on after the stays before it, and the player's clock says them",
           "if (st.live && st.m) here[m + ':' + st.n] = st.m" in page and "clock(g, s.s, ms, mine, timeShown()" in page
           and "upToBadges(g, box.x + 2 + 17)" in page)
check_true("metrics: the time a place took is its stays' own, on every map that timed them",
           h["metrics"]["time"]["detail"]["code"] == 5400
           and h["metrics"]["time"].get("regression", {}).get("reg_local") == 600, str(h["metrics"]["time"]))
h = process.history({}, [{"at": at("08:00"), "what": "steps.review", "op": "open", "session": "r0"},
                         {"at": at("09:00"), "what": "steps.review", "op": "end", "session": "r0"},
                         {"at": at("10:00"), "what": "steps.code", "op": "open", "session": "c1"},
                         {"at": at("11:00"), "what": "steps.code", "op": "end", "session": "c1"},
                         {"at": at("15:00"), "what": "steps.review", "op": "open", "session": "c1"},
                         {"at": at("16:00"), "what": "steps.review", "op": "end", "session": "c1"}],
                    "review", {"c1": {"human": [], "cost": 2.0}}.get)
check_true("metrics: a resumed conversation costs on the stay it was opened in last, where it is counted",
           [(v.get("m") or {}).get("cost") for v in h["visits"] if v.get("n") == "review"] == [None, 2.0], str(h["visits"]))
# One review session resumed for every round: the transcript has one running
# total, and sclaude's own record of each launch (run_cost's `costs` and
# `cost_at`) spreads it over the stays it was launched in, its sum kept.
resumed = [{"at": at(a), "what": "steps." + step, "op": op, "session": sid}
           for a, step, op, sid in (("08:00", "review", "open", "r1"), ("09:00", "review", "end", "r1"),
                                    ("09:10", "code", "open", "c9"), ("09:20", "code", "end", "c9"),
                                    ("10:00", "review", "open", "r1"), ("11:00", "review", "end", "r1"),
                                    ("11:10", "code", "open", "c9"), ("11:20", "code", "end", "c9"),
                                    ("12:00", "review", "open", "r1"), ("13:00", "review", "end", "r1"))]
launched = {"steps": {"review": {"runs": [{"session": "r1", "costs": [1.0, 0.5, 0.5],
                                           "cost_at": [at("08:00"), at("10:00"), at("12:00")]}]}}}
h = process.history(launched, resumed, "review", {"r1": {"human": [], "cost": 4.0}}.get)
check_true("metrics: a resumed session costs on each stay by its launch's share, the sum kept",
           [(v.get("m") or {}).get("cost") for v in h["visits"] if v.get("n") == "review"] == [2.0, 1.0, 1.0]
           and h["metrics"]["cost"]["detail"]["review"] == 4.0, str(h["visits"]))
partial = {"steps": {"review": {"runs": [{"session": "r1", "costs": [0.5],
                                          "cost_at": [at("10:00")]}]}}}
h = process.history(partial, resumed, "review", {"r1": {"human": [], "cost": 4.0}}.get)
check_true("metrics: a launch with no share recorded, the whole cost on the stay opened last",
           [(v.get("m") or {}).get("cost") for v in h["visits"] if v.get("n") == "review"] == [None, None, 4.0],
           str(h["visits"]))
h = process.history({}, resumed, "review", {"r1": {"human": [], "cost": 4.0}}.get)
check_true("metrics: no launches recorded, the whole cost on the stay opened last",
           [(v.get("m") or {}).get("cost") for v in h["visits"] if v.get("n") == "review"] == [None, None, 4.0],
           str(h["visits"]))
sy = process.history({}, [{"at": at("10:00"), "what": "steps.code", "op": "open", "session": "c0"},
                          {"at": at("10:05"), "what": "sync", "op": "open", "session": "c1"},
                          {"at": at("10:10"), "what": "sync", "op": "finish", "session": "c1"},
                          {"at": at("14:00"), "what": "sync", "op": "open", "session": "c1"},
                          {"at": at("14:10"), "what": "sync", "op": "finish", "session": "c1"}],
                     "code", {"c1": {"human": [], "cost": 1.0}}.get)["passes"]["sync"]
got = [[(x.get("m") or {}).get("cost") for x in p["steps"] if x["n"] == "sync"] for p in sy]
check_true("metrics: a conversation opened again by a later sync costs on that sync's stay",
           got == [[None], [1.0]], str(got))
ms = process.history({}, [{"at": at("09:00"), "what": "steps.plan", "op": "open", "session": "p"},
                          {"at": at("09:30"), "what": "steps.plan", "op": "finish", "session": "p"},
                          {"at": at("09:50"), "what": "sync", "op": "open", "session": "s1"},
                          {"at": at("10:00"), "what": "sync", "op": "end", "session": "s1"},
                          {"at": at("10:05"), "what": "steps.code", "op": "open", "session": "c"},
                          {"at": at("11:00"), "what": "steps.code", "op": "finish", "session": "c"},
                          {"at": at("11:10"), "what": "sync", "op": "open", "session": "s1"},
                          {"at": at("11:20"), "what": "sync", "op": "finish", "session": "s1"},
                          {"at": at("11:30"), "what": "steps.review", "op": "open", "session": "r"}],
                     "review", {"s1": {"human": [], "cost": 5.0}}.get)["metrics"]["cost"]
check_true("metrics: a sync broken off and resumed counts on the glance where its pass began",
           ms.get("ahead") == {"code": 5.0}, str(ms))
lp = process.history({}, [{"at": at("09:00"), "what": "steps.review", "op": "open", "session": "r"},
                          {"at": at("09:30"), "what": "steps.review", "op": "end", "session": "r"},
                          {"at": at("09:40"), "what": "review.local", "op": "start"},
                          {"at": at("09:45"), "what": "review.local", "op": "end", "open": "2"}],
                     "review", {"r": {"human": [], "cost": 3.0}, "p1": {"human": [], "cost": 1.25,
                                                                         "expired": [[at("09:42"), 60000]]},
                                "p2": {"human": [], "cost": 0.5}}.get,
                     [{"at": at("09:41"), "head": "h", "session": "p1"},
                      {"at": at("09:43"), "head": "h", "session": "p2", "spent": True}])["metrics"]
check_true("metrics: a local review's passes cost on the pass, from the journal, the fixing session on its step",
           lp["cost"]["detail"] == {"review": 3.0, "review_run": 1.75}, str(lp["cost"]))
check_true("metrics: a pass's cache written again counts on the pass too",
           lp["expired"] == {"detail": {"review_run": 1}}, str(lp["expired"]))
ep = process.history({}, [{"at": at("09:00"), "what": "steps.review", "op": "open", "session": "r"},
                          {"at": at("09:30"), "what": "steps.review", "op": "end", "session": "r"},
                          {"at": at("09:40"), "what": "epilogue", "op": "open", "session": "e1", "about": "preview"},
                          {"at": at("09:45"), "what": "epilogue", "op": "finish", "session": "e1"},
                          {"at": at("11:00"), "what": "epilogue", "op": "open", "session": "e2"},
                          {"at": at("11:05"), "what": "epilogue", "op": "finish", "session": "e2"}],
                     "review", {"e1": {"human": [], "cost": 0.4}, "e2": {"human": [], "cost": 0.6}}.get
                     )["metrics"]["cost"]["detail"]
check_true("metrics: each epilogue costs on its own block, the preview's and the last",
           ep.get("epi_preview") == 0.4 and ep.get("epilogue") == 0.6, str(ep))
ex = process.history({}, [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c"},
                          {"at": at("12:00"), "what": "steps.code", "op": "end", "session": "c"}],
                     "code", {"c": {"human": [], "cost": 1.0,
                                    "expired": [[at("11:00"), 250000]]}}.get)["metrics"]["expired"]
check_true("metrics: a cache written again counts where the feature stood", ex == {"detail": {"code": 1}}, str(ex))
# Where the cache was written again: a request past the first that wrote
# more than it read, and more than a short context's growth.
import claude_usage
with tempfile.TemporaryDirectory() as cu:
    tpath = os.path.join(cu, "t.jsonl")

    def req(i, hh, read, wrote):
        return json.dumps({"type": "assistant", "timestamp": "2026-10-14T%s:00Z" % hh,
                           "message": {"id": "m%d" % i, "model": "x", "usage": {
                               "cache_read_input_tokens": read, "cache_creation_input_tokens": wrote}}},
                          separators=(",", ":"))
    with open(tpath, "w") as fh:
        fh.write("\n".join([req(1, "09:00", 0, 90000), req(2, "09:01", 90000, 3000),
                            req(3, "09:02", 93000, 25000), req(4, "11:00", 5000, 120000)]) + "\n")
    got = claude_usage.read(tpath)["expired"]
check_true("usage: only a request that wrote the cache again counts, not the first or a growing one",
           got == [["2026-10-14T11:00:00Z", 120000]], str(got))
# A conversation that ran in the main checkout (an epilogue or a friction
# review of an earlier sclaude) is found there, not only under the tree.
with tempfile.TemporaryDirectory() as tw:
    main_repo, projects = os.path.join(tw, "repo"), os.path.join(tw, "projects")
    subprocess.run(["git", "init", "-q", main_repo], check=True)
    subprocess.run(["git", "-C", main_repo, "commit", "-q", "--allow-empty", "-m", "x"], check=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
    tree = os.path.join(tw, "repo-f")
    subprocess.run(["git", "-C", main_repo, "worktree", "add", "-q", tree], check=True)
    fdir = os.path.join(tree, ".sclaude/local/feature")
    os.makedirs(fdir)
    mfolder = os.path.join(projects, claude_usage.project_name(main_repo))
    os.makedirs(mfolder)
    with open(os.path.join(mfolder, "e-1.jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "cost-state", "sessionId": "e-1", "totalCostUSD": 0.3,
                             "modelUsage": {}}, separators=(",", ":")) + "\n")
    saved_root, claude_usage.ROOT = claude_usage.ROOT, projects
    try:
        found = process.transcripts_of(os.path.join(fdir, "state.json"))("e-1")
    finally:
        claude_usage.ROOT = saved_root
check_true("transcripts: one kept under the main checkout is read too",
           (found or {}).get("cost") == 0.3, str(found))
check_true("the player keeps the totals on maps it does not play, and after it played",
           "played && inPlay.has(map)" in page and "played = null;\n    drawMetrics();\n    pick(-1);" in page)
check_true("the player counts a stay after a plus, and plays at half speed",
           "SHOW[kind](a, b)" in page and 'value="0.5"' in page)
w = process.history({}, mrows + [{"at": at("11:26"), "what": "ask", "op": "answered", "waited": "600"},
                                 {"at": at("11:27"), "what": "ask", "op": "answered", "waited": "0"}],
                    "review", {"c1": {"human": [[at("09:30"), 60, 3, 7200]], "cost": 0}}.get)["metrics"]["wait"]
check_true("metrics: the wait for the person, the whole of it, where it was answered",
           w == {"detail": {"code": 7200}, "regression": {"reg_local": 600}}, str(w))
check_true("the page offers the wait, and shows no zero", 'value="wait"' in page and "if (v)" in page)
check_true("a question of sclaude's says how long it waited",
           'ask_log "$__prompt" "$__from" "$__reply" "$__in" "$((SECONDS - __asked))"' in read("sclaude", "lib", "core", "ui.sh")
           and 'waited="$5"' in read("sclaude", "lib", "core", "io.sh"))
# A sync, which the glance does not draw, counts there under the block it ran
# ahead of (P-11), and once only in the feature's total.
ms = process.history({}, [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c1"},
                          {"at": at("10:00"), "what": "steps.code", "op": "end", "session": "c1"},
                          {"at": at("10:05"), "what": "sync", "op": "open", "session": "y1"},
                          {"at": at("10:20"), "what": "sync", "op": "finish", "session": "y1"},
                          {"at": at("10:30"), "what": "steps.pr", "op": "open", "session": "p1"}],
                     "pr", {"y1": {"human": [], "cost": 1.5}}.get)["metrics"]["cost"]
check_true("metrics: a sync costs on its map, and on the glance under the step it ran ahead of",
           ms.get("sync") == {"sync": 1.5} and ms.get("ahead") == {"pr": 1.5}, str(ms))
check_true("the page sums the glance with the syncs, the feature without them twice",
           "['detail', 'regression', 'ahead']" in page and "map !== 'ahead'" in page)
check_true("metrics: none without transcripts but the history's own",
           process.history({}, mrows, "review")["metrics"]["cost"] == {})
st = [v for p in process.history({}, [
    {"at": at("10:00"), "what": "regression.local", "op": "start"},
    {"at": at("15:00"), "what": "command", "op": "x", "run": "2.2"},
    {"at": at("15:00"), "what": "regression.local", "op": "start"},
    {"at": at("15:05"), "what": "regression.local", "op": "passed"}])["passes"]["regression"]
      for v in p["steps"] if v["n"] == "reg_local"]
check_true("history: an input says nothing of when a run left off", st and st[0].get("s", 0) < 3600, str(st))
with tempfile.TemporaryDirectory() as tmp:
    import claude_usage
    tree = os.path.join(tmp, "tree")
    feat = os.path.join(tree, ".sclaude", "local", "feature")
    os.makedirs(feat)
    folder = os.path.join(tmp, "projects", claude_usage.project_name(tree))
    os.makedirs(folder)
    for sid, nxt in (("a", "b"), ("b", None)):
        with open(os.path.join(folder, sid + ".jsonl"), "w") as fh:
            fh.write(json.dumps({"type": "cost-state", "startTime": 1, "totalCostUSD": 1.5}) + "\n")
            if nxt:
                fh.write(json.dumps({"type": "continued-in", "continuedInSessionId": nxt}) + "\n")
    root, claude_usage.ROOT = claude_usage.ROOT, os.path.join(tmp, "projects")
    try:
        reader = process.transcripts_of(os.path.join(feat, "state.json"))
        got = reader("a")
        reader.done()
    finally:
        claude_usage.ROOT = root
    check_true("metrics: a conversation carried on under a new id is its last transcript, once",
               got and got["cost"] == 1.5 and got["id"].endswith("b.jsonl"), str(got))
    check_true("metrics: the transcripts are cached beside the history",
               os.path.exists(os.path.join(feat, process.TRANSCRIPT_CACHE)))
    with open(os.path.join(folder, "c.jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "cost-state", "startTime": 1, "totalCostUSD": 1.0}) + "\n")
        fh.write(json.dumps({"type": "continued-in", "continuedInSessionId": "d"}) + "\n")
    claude_usage.ROOT = os.path.join(tmp, "projects")
    try:
        reader = process.transcripts_of(os.path.join(feat, "state.json"))
        before = reader("c")
        reader.done()
        with open(os.path.join(folder, "d.jsonl"), "w") as fh:
            fh.write(json.dumps({"type": "cost-state", "startTime": 1, "totalCostUSD": 4.0}) + "\n")
        reader = process.transcripts_of(os.path.join(feat, "state.json"))
        after = reader("c")
    finally:
        claude_usage.ROOT = root
    check_true("metrics: a continuation not on disk yet is followed once it is",
               before["cost"] == 1.0 and after["cost"] == 4.0, "%s %s" % (before, after))
same = {"a": {"human": [], "cost": 2.0, "id": "/t/b.jsonl"}, "b": {"human": [], "cost": 2.0, "id": "/t/b.jsonl"}}
m = process.history({}, [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "a"},
                         {"at": at("10:00"), "what": "steps.code", "op": "open", "session": "b"},
                         {"at": at("11:00"), "what": "steps.code", "op": "end", "session": "b"}],
                    None, same.get)["metrics"]
check_true("metrics: two ids of one conversation count it once", m["cost"] == {"detail": {"code": 2.0}}, str(m))
st = [v for p in process.history({}, [
    {"at": at("10:00"), "what": "regression.local", "op": "start", "run": "1.1"},
    {"at": at("10:20"), "what": "ask", "op": "answered", "run": "1.1"},
    {"at": at("15:00"), "what": "ask", "op": "answered", "run": "2.2"},
    {"at": at("15:01"), "what": "regression.local", "op": "start", "run": "2.2"},
    {"at": at("15:05"), "what": "regression.local", "op": "passed", "run": "2.2"}])["passes"]["regression"]
      for v in p["steps"] if v["n"] == "reg_local"]
check_true("history: a run cut off ends at its own last line, not the next run's",
           [v.get("s") for v in st] == [20 * 60, 4 * 60], str(st))
# A run and a sync on maps of their own, in the history.
h = process.history({"sync": {"runs": [{"session": "a", "started": now}]}},
                    [{"at": at("09:00"), "what": "sync", "op": "open", "session": "a"},
                     {"at": at("09:30"), "what": "sync", "op": "end", "session": "a"},
                     {"at": at("10:00"), "what": "sync", "op": "open", "session": "a"},
                     {"at": at("10:20"), "what": "sync", "op": "close"}], "sync")
check_true("history: a state with a sync is played", h and len(h["passes"]["sync"]) == 1, str(h and h["passes"]))
check_true("history: a sync taken up again is the same pass, and stands there",
           any(x.get("here") for x in h["passes"]["sync"][0]["steps"])
           and not any(v.get("n") == "sync" for v in h["visits"]), str(h))
h = process.history({}, [{"at": at("09:00"), "what": "steps.code", "op": "open", "session": "c"},
                         {"at": at("09:30"), "what": "steps.code", "op": "end", "session": "c"},
                         {"at": at("10:00"), "what": "regression.local", "op": "start"},
                         {"at": at("10:05"), "what": "regression.local", "op": "failed"},
                         {"at": at("10:06"), "what": "fix.local", "op": "start", "session": "x"},
                         {"at": at("10:20"), "what": "fix.local", "op": "end", "session": "x"},
                         {"at": at("10:21"), "what": "friction.fix-local-1", "op": "open", "session": "f"},
                         {"at": at("10:25"), "what": "friction.fix-local-1", "op": "finish", "session": "f"},
                         {"at": at("10:30"), "what": "regression.local", "op": "start"},
                         {"at": at("10:35"), "what": "regression.local", "op": "passed"}], "pr")
seq = [v.get("n") or tuple(v["pass"]) for v in h["visits"]]
check_true("history: a fix's friction review plays after the run it fixed",
           seq.index(("regression", 0)) < seq.index(("friction", 0)) < seq.index(("regression", 1)), str(seq))
check_true("busy: S on the hand-over once QA accepted",
           process.busy({"step": "done", "qa": {"accepted": "x"}, "sync": {"runs": [{"session": "s", "started": now}]}})
           == {"handoff": ["S"]})
check_true("busy: S where the merge waits once handed over",
           process.busy({"step": "done", "handoff": True, "sync": {"runs": [{"session": "s", "started": now}]}})
           == {"merge_wait": ["S"]})
# Every block a sync runs ahead of is lit, and carries S, on the glance: it
# draws no block for the sync.
with process.configured({}):
    for nid in process.NODES:
        if "S" in process.NODES[nid][5] and nid in process.POSITIONS:
            small = process.POSITIONS[nid]
            n = process.OVERVIEW_NODES.get(small)
            check_true("S of %s on %s" % (nid, small), bool(n) and "S" in n[5], small)
# Every map at its drawn size: none stretched past it, so all share a scale.
check_true("every map at one scale", all('style="max-width:%dpx;' % d.width in d.svg()
                                         for d in (process.Diagram(*ns) for ns in process.node_sets())))
def drawn_right(where):
    """Every map as drawn under the config in force: the rules held."""
    # Ways back into one block share its trunk: one channel, one way in, the
    # arrow on the one from lowest down.
    maps = [(ns, process.Diagram(*ns)) for ns in process.node_sets()]
    for ns, d in maps:
        groups = {}
        for i, e in enumerate(d.edges):
            # Ways back on the right, detours on the left: a trunk each per block.
            if d.is_back(e) or e in d.detours:
                side = "back" if d.is_back(e) else "east" if e in d.east else "west"
                groups.setdefault((side, e[1]), []).append(i)
        for target, ways in groups.items():
            check_true("%s/%s: one way in by its trunk: %s" % (where, ns[0], target),
                       len({d.channel_x[i] for i in ways}) == 1 and len({d.entry.get(i, 0) for i in ways}) == 1
                       and sum(1 for i in ways if i not in d.trunk) == 1, str(ways))
            # Which way each goes is told where they meet: an arrow into the
            # trunk on each joining, a chevron up the trunk above it.
            carrier = next(i for i in ways if i not in d.trunk)
            check_true("%s/%s: the ways into %s's trunk show their way" % (where, ns[0], target),
                       all('url(#join' in d.edge(d.edges[i], i) for i in d.trunk if i in ways)
                       and d.edge(d.edges[carrier], carrier).count('class="chev"') == len(ways) - 1)
    # Each gap between rows as tall as what runs in it: a turn 12 px off the
    # block it enters, the levels under the row above clear of the turns, and
    # no gap taller than it needs.
    for ns, d in maps:
        for i, e in enumerate(d.edges):
            if i in d.turn:
                rb = d.nodes[e[1]][1]
                check_true("%s/%s: way %d turns clear of %s" % (where, ns[0], i, e[1]), d.top[rb] - d.turn[i] >= 12)
                ups = [d.level[j] for j, f in enumerate(d.edges) if j in d.level and d.nodes[f[0]][1] == rb - 1]
                check_true("%s/%s: way %d turns below the levels over it" % (where, ns[0], i),
                           all(d.turn[i] - y >= 6 for y in ups), str((d.turn[i], ups)))
        # No line crosses a block but its own two ends.
        boxes = {nid: (d.center(nid)[0] - process.NODE_W / 2, d.top[n[1]],
                       d.center(nid)[0] + process.NODE_W / 2, d.top[n[1]] + process.NODE_H)
                 for nid, n in d.nodes.items()}
        for i, e in enumerate(d.edges):
            drawn = " ".join(re.findall(r'class="line[^"]*" d="M([^"]*)"', d.edge(e, i)))
            pts = [tuple(map(float, q.split())) for q in re.findall(r"-?[\d.]+ -?[\d.]+", drawn)]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                for nid, (lf, tp, rt, bt) in boxes.items():
                    if nid not in e[:2]:
                        check_true("%s/%s: way %d (%s to %s) clear of %s" % (where, ns[0], i, e[0], e[1], nid),
                                   not (min(x1, x2) < rt - 1 and max(x1, x2) > lf + 1
                                        and min(y1, y2) < bt - 1 and max(y1, y2) > tp + 1))
        gaps = [b - a - process.NODE_H for a, b in zip(d.top, d.top[1:])]
        # A row rises into the one above where nothing turns between them
        # (_rows), its runs still clear of the blocks above.
        check_true("%s/%s: rows no farther apart than they need" % (where, ns[0]),
                   not gaps or (min(gaps) >= -process.NODE_H / 2 + 14 and max(gaps) < 60), str(gaps))
        # A risen row leaves the strip under the blocks above to the page's line,
        # and in one lane room for the letters over the block below.
        for nid, n in d.nodes.items():
            for mid, m in d.nodes.items():
                if m[1] == n[1] + 1 and m[0] == n[0] and n[2] not in ("start", "end"):
                    check_true("%s/%s: %s clear under %s" % (where, ns[0], mid, nid),
                               d.top[m[1]] - (d.top[n[1]] + process.NODE_H) >= process.UNDER + 14)
        # A way's label along its row clear of the blocks above it and the
        # page's line under them.
        for i, e in enumerate(d.edges):
            if i in d.corner and e[2] and d.nodes[e[0]][1]:
                r, side = d.nodes[e[0]][1], d.corner[i]
                x = d.center(e[0])[0] + side * (process.NODE_W / 2 + 6)
                lo, hi = sorted((x, x + side * 6 * len(e[2])))
                for mid, m in d.nodes.items():
                    mx = d.center(mid)[0]
                    if m[1] == r - 1 and m[2] not in ("start", "end") \
                            and lo < mx + process.NODE_W / 2 and hi > mx - process.NODE_W / 2:
                        check_true("%s/%s: way %d's label clear of %s" % (where, ns[0], i, mid),
                                   d.center(e[0])[1] - 15 >= d.top[r - 1] + process.NODE_H + process.UNDER)


drawn_right("model")
for name, cfg in configs + [("no suites", dict(process.example_config(), regression={})),
                            ("no local database", dict(process.example_config(), database={}))]:
    with process.configured(cfg):
        drawn_right(name)
# The legend's letters lead to their maps, on the printed page and a feature's.
for name in ("friction", "workshop", "regression", "sync"):
    check_true("the legend links to the %s map" % name,
               'href="#map-%s"' % name in process.LEGEND and 'id="map-%s"' % name in process.doc()
               and 'id="map-%s"' % name in page)
# A way into the epilogue from each place the run stops after its steps and
# writes the issue's status (run_status in remind_prod) — not the merge's
# wait, which the labels and the pull request say — and the status prompt
# claims no end it has not been told of.
check_true("the status is written where the map says",
           {a for a, b, _l, _k in process.EDGES if b in ("epilogue", "epi_preview")} == {"preview", "ship", "prod"}
           and len([e for e in process.EDGES if e[1] == "epilogue"]) == 2
           # The copies beside the stops lead nowhere: the run stops there.
           and not any(a == "epi_preview" for a, *_ in process.EDGES)
           and "Waiting for the merge of PR" in DEPLOY_FAMILY
           and DEPLOY_FAMILY.count('run_status "$slug"')
           - DEPLOY_FAMILY.count('STATUS_LABELS_ONLY=1 run_status') == 9
           and 'status_green_again "$slug"' in DEPLOY_FAMILY)
status_md = read("sclaude", "prompts", "status.md")
check_true("the status prompt claims no end of the cycle",
           "through the whole cycle" not in status_md and "closed feature" not in status_md
           and "never write that the cycle is through" in status_md)
check_true("a map's card hugs its map", ".card:has(> svg.map){width:fit-content" in process.STYLE)
# The clean-up asks: yes removes, no keeps it all.
check_true("the clean-up has its yes and its no",
           {(b, l) for a, b, l, _k in process.EDGES if a == "cleanup"} == {("end", "yes"), ("kept", "no")})
check_true("sclaude done is the run's, not the person's", process.NODES["done_cmd"][0] == "sclaude")
check_true("no sync block on the glance",
           not any("sync" in n[3] for n in process.OVERVIEW_NODES.values()))
broken = {"step": "done", "feature": "x", "handoff": True,
          "sync": {"runs": [{"session": "s", "started": "2020-01-01T00:00:00+00:00"}]}}
check_true("stalled: a sync broken off after the steps stands still on its block",
           list(process.stalled(broken, "OPEN")) == ["merge_wait"]
           and "sclaude sync x" in process.stalled(broken, "OPEN")["merge_wait"]["S"])
check_true("stalled: one going, or broken off in a step, is not",
           process.stalled(dict(broken, sync={"runs": [{"session": "s", "started": now}]}), "OPEN") == {}
           and process.stalled(dict(broken, step="code"), "OPEN") == {})
check_true("stalled: nothing once the pull request is merged or closed, or nothing changed",
           process.stalled(broken, "MERGED") == {} and process.stalled(broken, "CLOSED") == {}
           and process.stalled(dict(broken, no_change=True), "OPEN") == {})
check_true("commands light the blocks of the maps of their own",
           "fix_local" in process.WHEN["with friction logged"] and "sync" in process.WHEN["always"])
check_true("the small maps sum the maps of their own", "['detail', 'regression', 'ahead']" in page)

check_true("a letter says why it is on its block", process.badge_why("preview", "R").startswith("R — the preview suite")
           and process.badge_why("o_code", "R") == process.badge_why("code", "R")
           and process.badge_why("epilogue", "W").startswith("W — "))
check_true("the letters carry their why to hover", '<title>R — after your yes' in process.doc())
notes = process.busy_notes({"step": "code", "regression": {"local": {"status": "running", "started": now,
                                                                      "attempts": "1"}}})
check_true("a running suite says since when and after how many fixes",
           "local suite, running since" in notes["code"]["R"] and "fixing attempts used: 1" in notes["code"]["R"], str(notes))
two = process.busy_notes({"friction": {"code-1": {"runs": [{"session": "f", "started": now}]},
                                       "review-2": {"runs": [{"session": "g", "started": now}]}}})
check_true("an F names the review of its own block", "code-1" in two["code"]["F"] and "review-2" in two["review"]["F"], str(two))

def labels(name, gate):
    with process.configured(process.example_config()):
        sets = dict((n, (l, nd, e)) for n, l, nd, e in process.node_sets())
        lanes, nodes, edges = sets[name]
        svg = process.Diagram(name, lanes, nodes, edges).svg()
    out = []
    for i, e in enumerate(edges):
        if e[0] == gate and e[2]:
            m = re.search(r'data-key="e:%s:%d">.*?<text class="el" x="([\d.]+)" y="([\d.]+)" text-anchor="(\w+)"'
                          % (name, i), svg, re.S)
            out.append((float(m.group(1)), float(m.group(2)), m.group(3)))
    return out
for name, gate in (("detail", "ship"), ("regression", "prod_ok"), ("friction", "f_decide")):
    got = labels(name, gate)
    # Two labels on one side of the block, at one x, need a line of 10.5 px.
    apart = all(abs(a[1] - b[1]) >= 11 for i, a in enumerate(got) for b in got[i + 1:]
                if a[2] == b[2] and abs(a[0] - b[0]) < 60)
    check_true("%s: the ways out of %s are labelled apart" % (name, gate), apart, str(got))
check_true("a friction review open says which and that it holds the step",
           "code-1" in process.busy_notes({"friction": {"code-1": {"runs": [{"session": "f", "started": now}]}}})
           ["code"]["F"])
check_true("_flow hands the notes to the page", '"notes": notes' in read("sclaude", "lib", "commands", "actions.sh"))
check_true("the page offers the metrics by checkboxes, each with the whole feature's total",
           'class="metrics"' in page and 'value="input"' in page and 'value="cost"' in page
           and 'value="time"' in page and 'value="expired"' in page and page.count('class="mt-total"') == 5)
check_true("every map's heading carries its own whole of the metrics",
           page.count('class="mt-map"') == 7 and "document.querySelectorAll('.mt-map')" in page)
check_true("an answer to sclaude and a command go into the history",
           "history_add \"$ASK_TREE/.sclaude/local/feature/state.json\" ask answered" in read("sclaude", "lib", "core", "io.sh")
           and "history_command \"$wt\"" in read("sclaude", "lib", "core", "state.sh")
           and 'SCLAUDE_COMMAND="${1:-menu}"' in sclaude
           and 'export SCLAUDE_RUN="${SCLAUDE_RUN:-' in sclaude and "SCLAUDE_REEXEC" not in sclaude)
check_true("the player pauses the arrow too", "animation-play-state:paused" in process.PLAY_STYLE)
check_true("the player pauses the time, not only the steps",
           "if (!paused) left -=" in process.PLAY_SCRIPT and "if (!paused) gone +=" in process.PLAY_SCRIPT)
for m in ("detail", "overview", "workshop", "friction"):
    check_true("page plays the %s map" % m, 'data-play="%s"' % m in page)
check_true("page chooses the friction and the workshop passes",
           'data-pass="friction"' in page and 'data-pass="workshop"' in page)
check_true("cmd_flow sends the history, played as process.py history plays it",
           "process.played(state, node)" in read("sclaude", "lib", "commands", "actions.sh")
           and "process_history.played(argv[1]" in read("sclaude", "lib", "flow", "process.py")
           and '"history": history' in read("sclaude", "lib", "commands", "actions.sh"))
# cmd_flow's own snippet, run: an error in it empties busy, notes, stalled
# and also on every call, which no grep above would notice.
_snip = re.search(r"done \| python3 -c '(.*?)' (\"\$node\"[^\n]*)", read("sclaude", "lib", "commands", "actions.sh"), re.S)
check_true("cmd_flow's answer snippet is found", _snip is not None)
# Its arguments as the shell hands them, in the order the test hands them.
check_true("cmd_flow hands the snippet the arguments it unpacks",
           _snip is not None and _snip.group(2).split() == ['"$node"', '"$title"', '"$why"', '"$where"', '"$slug"',
                                                          '"$LIB"', '"$state"', '"$pr_state"', '"$wt"'],
           _snip.group(2) if _snip else "")
if _snip:
    with tempfile.TemporaryDirectory() as _t:
        _state = os.path.join(_t, "state.json")
        # A project with a local suite: its config is what the rings follow.
        os.makedirs(os.path.join(_t, ".sclaude"))
        with open(os.path.join(ROOT, "sclaude", "config.example.json")) as _src, \
                open(os.path.join(_t, ".sclaude", "config.json"), "w") as _dst:
            _dst.write(_src.read())
        with open(_state, "w") as _fh:
            json.dump({"step": "review", "regression": {"local": {"status": "running", "started": now}}}, _fh)
        _out = subprocess.run([sys.executable, "-c", _snip.group(1), "review_close", "t", "w", "4/7", "f", LIB,
                               _state, "", _t], input="", capture_output=True, text=True)
        try:
            _ans = json.loads(_out.stdout)
        except ValueError:
            _ans = {}
        check_true("cmd_flow's answer lights the regression map beside the close", _ans.get("also") == ["reg_local"],
                   _out.stdout[-300:] + _out.stderr[-300:])
        check_true("cmd_flow's answer turns R on the close the suite runs at", _ans.get("busy") == {"review_close": ["R"]},
                   str(_ans.get("busy")))
_parts = {"step": "review", "parts": {"total": 3, "current": 2, "built": True, "accepted": True},
          "regression": {"local": {"status": "running", "started": now}}}
_built = {"step": "code", "parts": {"total": 3, "current": 2},
          "regression": {"local": {"status": "running", "started": now}}}
_both = {"step": "review", "regression": {"local": {"status": "running", "started": now},
                                          "preview": {"fix_status": "red open"}}}
with process.configured({"regression": {"local": ["e2e"], "preview": ["e2e"]}}):
    _notes = process.busy_notes(_both)
check_true("each R says its own stage's words",
           "local suite" in _notes.get("review_close", {}).get("R", "")
           and "preview" in _notes.get("review", {}).get("R", ""), str(_notes))
with process.configured({"regression": {"preview": ["e2e"]}}):
    check_true("a preview fix turns R on step 4 with no local suite",
               process.busy({"step": "review", "regression": {"preview": {"fix_status": "red open"}}}) == {"review": ["R"]},
               str(process.busy({"step": "review", "regression": {"preview": {"fix_status": "red open"}}})))
check_true("the rings turn on the glance's block a place is lit on",
           "[id].concat(M.alias[id] || [], f === 'R' ? POS[id] || [] : []).forEach((at) =>" in process.LIVE_SCRIPT)
check_true("a part's local suite turns R on step 2 and on the part while it is built", process.busy(_built) == {"code": ["R"], "p_code": ["R"]},
           str(process.busy(_built)))
check_true("a part's local suite turns R on step 4's close while it is reviewed", process.busy(_parts) == {"review_close": ["R"]},
           str(process.busy(_parts)))
check_true("the state's writers name the same file",
           '"history.jsonl"' in read("sclaude", "lib", "core", "state.sh") and "history.jsonl" in read("sclaude", "lib", "core", "state.sh"))
check_true("the map is not centred across on open (it hid the first lanes)",
           "inline: 'nearest'" in process.LIVE_SCRIPT and "inline: 'center'" not in process.LIVE_SCRIPT)

# --- the proxy's runs of `sclaude _flow` -------------------------------------
#
# A run past its limit is ended with everything it started: a hung git or gh
# holding its stdout must not keep the read waiting. And one run at a time per
# feature, whose result is kept even when the request that started it leaves.
import asyncio  # noqa: E402
import time  # noqa: E402
from importlib.machinery import SourceFileLoader  # noqa: E402
from importlib.util import module_from_spec, spec_from_loader  # noqa: E402

loader = SourceFileLoader("sclaude_proxy", os.path.join(ROOT, "bin", "sclaude-proxy"))
proxy_mod = module_from_spec(spec_from_loader("sclaude_proxy", loader))
loader.exec_module(proxy_mod)
# A model changed on disk is what the next page is drawn from.
with tempfile.TemporaryDirectory() as tmp2:
    import shutil  # noqa: E402
    # The model is process.py and its parts; the parts are read from the copy
    # too, so the ones already imported from the checkout step aside.
    # The copy keeps the checkout's shape: _path.py beside a flow/ folder.
    flow = os.path.join(tmp2, "flow")
    os.makedirs(flow)
    shutil.copy(os.path.join(LIB, "_path.py"), tmp2)
    for name in os.listdir(os.path.join(LIB, "flow")):
        # With the page's scripts and styles, which the parts read beside them.
        if re.match(r"process(_\w+)?\.(py|js|css)$", name):
            shutil.copy(os.path.join(LIB, "flow", name), flow)
    copy = os.path.join(flow, "process.py")
    part = os.path.join(flow, "process_doc.py")
    saved = proxy_mod.process
    saved_parts = {n: m for n, m in sys.modules.items() if n.startswith("process_")}
    for n in saved_parts:
        del sys.modules[n]
    sys.path.insert(0, flow)  # where reload finds "process" by name
    try:
        spec = __import__("importlib.util").util.spec_from_file_location("process", copy)
        mod = __import__("importlib.util").util.module_from_spec(spec)
        sys.modules["process"] = mod
        spec.loader.exec_module(mod)
        proxy_mod.process = mod
        proxy_mod._PROCESS_SEEN[0] = None
        first = proxy_mod.process_map().doc()
        with open(part) as fh:
            text = fh.read()
        with open(part, "w") as fh:
            fh.write(text.replace('"1. The cycle at a glance"', '"1. The cycle, reloaded"'))
        os.utime(part, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
        second = proxy_mod.process_map().doc()
        check_true("the proxy draws the map from the model on disk now",
                   "1. The cycle, reloaded" in second and "1. The cycle, reloaded" not in first)
        # A part left broken: no part is read again, the last good model stays whole.
        with open(os.path.join(flow, "process_model.py"), "a") as fh:
            fh.write("\nRELOAD_MARK = 1\n")
        with open(os.path.join(flow, "process_page.py"), "a") as fh:
            fh.write("\ndef broken(:\n")
        os.utime(os.path.join(flow, "process_page.py"), ns=(time.time_ns() + 2 * 10**9, time.time_ns() + 2 * 10**9))
        third = proxy_mod.process_map().doc()
        check_true("a broken part leaves every part as it was",
                   "1. The cycle, reloaded" in third and not hasattr(sys.modules["process_model"], "RELOAD_MARK"))
    finally:
        sys.path.remove(flow)
        proxy_mod.process = saved
        sys.modules["process"] = process
        sys.modules.update(saved_parts)
with tempfile.TemporaryDirectory() as tmp:
    hung = os.path.join(tmp, "sclaude")
    with open(hung, "w") as fh:
        # A child that keeps stdout open long after its parent is gone.
        fh.write("#!/bin/sh\nsleep 30 &\nsleep 30\n")
    os.chmod(hung, 0o755)
    proxy_mod.SCLAUDE, proxy_mod.FLOW_LIMIT = hung, 1
    began = time.time()
    body = json.loads(proxy_mod.flow_run(tmp))
    check_true("a hung _flow is ended whole", time.time() - began < 10 and "error" in body,
               "%.1fs %s" % (time.time() - began, body))

    counter = os.path.join(tmp, "runs")
    slow = os.path.join(tmp, "slow")
    with open(slow, "w") as fh:
        fh.write('#!/bin/sh\necho x >> "%s"\nsleep 1\necho \'{"node": "plan"}\'\n' % counter)
    os.chmod(slow, 0o755)
    proxy_mod.SCLAUDE, proxy_mod.FLOW_LIMIT = slow, 10

    async def two_tabs():
        first = asyncio.ensure_future(proxy_mod.flow_state("x", tmp))
        await asyncio.sleep(0.2)
        first.cancel()  # the tab that asked is closed
        second = await proxy_mod.flow_state("x", tmp)
        third = await proxy_mod.flow_state("x", tmp)  # fresh: from the store
        return second, third

    second, third = asyncio.run(two_tabs())
    with open(counter) as fh:
        runs = len(fh.read().split())
    check_true("one run of _flow for a closed tab and the next", runs == 1, "%d runs" % runs)
    check_true("the run's answer is kept", json.loads(second).get("node") == "plan"
               and third == second, "%s / %s" % (second, third))

finish()
