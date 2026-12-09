#!/usr/bin/env python3
"""The reference board and what sclaude offers against it.

sclaude/templates/board.json is the board sclaude makes; board_setup.py
compares the repository's linked board with it (`plan`), makes or completes
it and names it in the config (`apply`), and puts an issue on no board on it
(`adopt`); board_offer in board.sh asks once a repository. GitHub is a fake
`gh` on PATH, answering by the query it is sent.
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib")
sys.path.insert(0, os.path.join(LIB, "github"))
sys.path.insert(0, LIB)
import board_setup  # noqa: E402

failures = []


def check(name, got, want):
    if got != want:
        failures.append((name, want, got))


def check_true(name, got):
    check(name, bool(got), True)


template = board_setup.template()
columns = template["columns"]

# The reference board is the one config.example.json describes: a board made
# from it is named in the config by the same words the example shows.
with open(os.path.join(ROOT, "sclaude", "config.example.json"), encoding="utf-8") as fh:
    example = json.load(fh)["board"]["columns"]
check("template-is-the-example", {c["role"]: c["name"] for c in columns}, example)
colors = {"GRAY", "BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PINK", "PURPLE"}
check_true("template-colors-are-githubs", all(c["color"] in colors for c in columns))
check_true("template-roles-are-known",
           {c["role"] for c in columns} == set(dict(board_setup.BOARD_ROLES)))


def board(*names, closed=False):
    return {"id": "P", "number": 1, "title": "B", "url": "u", "field": "F",
            "options": [{"id": "o%d" % i, "name": n} for i, n in enumerate(names)]}


ref = [c["name"] for c in columns]
check("plan-none-creates", board_setup.plan([], {}, columns)["state"], "create")
check("plan-reference-writes", board_setup.plan([board(*ref)], {}, columns)["state"], "write")
check("plan-named-is-ok",
      board_setup.plan([board(*ref)], dict(example), columns)["state"], "ok")
# A board of GitHub's own columns keeps them where they mean the same:
# Todo is its backlog; only In QA is missing.
got = board_setup.plan([board("Todo", "In Progress", "Done")], {}, columns)
check("plan-github-default-fixes", got["state"], "fix")
check("plan-github-default-missing", got["missing"], [("qa", "In QA")])
check("plan-github-default-keeps-todo", got["found"].get("backlog"), "Todo")
# A config's own names are checked as they are, and only those it names.
got = board_setup.plan([board(*ref)], {"done": "Shipped"}, columns)
check("plan-config-name-missing", (got["state"], got["missing"]), ("fix", [("done", "Shipped")]))
got = board_setup.plan([board("Doing", "Finished")], {"done": "finished "}, columns)
check("plan-config-only-its-roles", got["state"], "ok")
# A config's columns on a board not linked here: not ours to see or replace.
check("plan-unlinked-named-is-ok", board_setup.plan([], dict(example), columns)["state"], "ok")
# Own names before the words people use: "Ready for QA" is QA, not backlog.
got = board_setup.plan([board("Ready for QA", "In progress", "Done")], {}, columns)
check("plan-names-before-words", (got["state"], got["found"].get("qa"), got["missing"]),
      ("fix", "Ready for QA", [("backlog", "Backlog")]))
# The board that lacks least is the one offered.
got = board_setup.plan([board("Done"), board(*ref)], {}, columns)
check("plan-best-board", got["state"], "write")


# --- apply and adopt, against a fake GitHub ----------------------------------

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
body = json.loads(sys.stdin.read() or "{}")
q = body.get("query", "")
with open(os.environ["GH_LOG"], "a") as fh:
    fh.write(json.dumps(body) + "\n")
world = json.load(open(os.environ["GH_WORLD"]))
if "createProjectV2" in q:
    data = {"createProjectV2": {"projectV2": {"id": "NEW", "number": 7, "url": "https://x/7",
            "field": {"id": "NEWF"}}}}
elif "updateProjectV2Field(" in q:
    data = {"updateProjectV2Field": {"projectV2Field": {"id": "F"}}}
elif "addProjectV2ItemById" in q:
    data = {"addProjectV2ItemById": {"item": {"id": "ITEM"}}}
elif "updateProjectV2ItemFieldValue" in q:
    data = {"updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "ITEM"}}}
elif "issue(number" in q:
    data = {"repository": {"issue": {"id": "I", "projectItems": {"totalCount": world.get("onboard", 0)}}}}
else:
    data = {"repository": {"id": "R", "owner": {"id": "U", "login": "me"},
            "projectsV2": {"nodes": world.get("projects", [])}}}
print(json.dumps({"data": data}))
'''

tmp = tempfile.mkdtemp()
bindir = os.path.join(tmp, "bin")
os.makedirs(bindir)
with open(os.path.join(bindir, "gh"), "w") as fh:
    fh.write(FAKE_GH)
os.chmod(os.path.join(bindir, "gh"), 0o755)
log, world = os.path.join(tmp, "log"), os.path.join(tmp, "world")
repo = os.path.join(tmp, "repo")
subprocess.run(["git", "init", "-q", repo], check=True)
subprocess.run(["git", "-C", repo, "remote", "add", "origin", "git@github.com:me/product.git"], check=True)
env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"], GH_LOG=log, GH_WORLD=world)


def run(*args, projects=(), onboard=0):
    with open(world, "w") as fh:
        json.dump({"projects": list(projects), "onboard": onboard}, fh)
    if os.path.exists(log):
        os.remove(log)
    out = subprocess.run([sys.executable, os.path.join(LIB, "github", "board_setup.py")] + list(args),
                         capture_output=True, text=True, env=env, timeout=60)
    calls = []
    if os.path.exists(log):
        with open(log) as fh:
            calls = [json.loads(line) for line in fh if line.strip()]
    return out.returncode, out.stdout, calls


def config():
    with open(os.path.join(repo, ".sclaude", "config.json")) as fh:
        return json.load(fh)


def node(*names):
    return {"id": "P", "number": 1, "title": "Old", "url": "u", "closed": False,
            "field": {"id": "F", "options": [{"id": "o%d" % i, "name": n, "color": "BLUE",
                                              "description": ""} for i, n in enumerate(names)]}}


rc, out, calls = run("check", repo)
check("check-without-config-is-unknown", out.split("\n")[0], "unknown")
os.makedirs(os.path.join(repo, ".sclaude"))
with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
    fh.write("{}")
rc, out, calls = run("check", repo)
check("check-says-create", out.split("\n")[0], "create")
check_true("check-names-the-repo", '"product"' in out)

# create: a board made, linked by the repository's id, its columns the
# template's, and the config written with them — the rest of it kept.
with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
    json.dump({"commands": {"e2e": "x"}, "board": {"dates": {"start": "S"}}}, fh)
rc, out, calls = run("apply", repo)
check("create-rc", rc, 0)
made = [c for c in calls if "createProjectV2" in c["query"]]
check("create-links-the-repo", [c["variables"].get("repo") for c in made], ["R"])
check("create-titles-it", [c["variables"].get("title") for c in made], ["product"])
opts = [c["variables"]["input"] for c in calls if "updateProjectV2Field(" in c["query"]]
check("create-sets-the-columns", [[o["name"] for o in i["singleSelectOptions"]] for i in opts], [ref])
check("create-on-the-new-field", [i["fieldId"] for i in opts], ["NEWF"])
cfg = config()
check("create-writes-columns", cfg["board"]["columns"], example)
check("create-keeps-the-rest", (cfg["commands"], cfg["board"]["dates"]), ({"e2e": "x"}, {"start": "S"}))

# fix: every option there given back with its id, the missing one added.
with open(os.path.join(repo, ".sclaude", "config.json"), "w") as fh:
    fh.write("{}")
rc, out, calls = run("apply", repo, projects=[node("Todo", "In Progress", "Done")])
opts = [c["variables"]["input"]["singleSelectOptions"] for c in calls if "updateProjectV2Field(" in c["query"]]
check("fix-keeps-ids", [o.get("id") for o in opts[0]] if opts else None, ["o0", "o1", "o2", None])
check("fix-adds-qa", opts[0][-1]["name"] if opts else None, "In QA")
check("fix-makes-nothing", [c for c in calls if "createProjectV2" in c["query"]], [])
cfg = config()
check("fix-names-what-is-there", cfg["board"]["columns"],
      {"backlog": "Todo", "progress": "In Progress", "qa": "In QA", "done": "Done"})

# A config that does not read is never written over, nor one made.
cfg_path = os.path.join(repo, ".sclaude", "config.json")
with open(cfg_path, "w") as fh:
    fh.write('{"commands": {"e2e": "x"},}')
rc, out, calls = run("apply", repo, projects=[node(*ref)])
check("unreadable-config-refused", rc, 1)
check_true("unreadable-config-says-so", "does not read as JSON" in out and not calls)
with open(cfg_path) as fh:
    check("unreadable-config-kept", fh.read(), '{"commands": {"e2e": "x"},}')
os.remove(cfg_path)
rc, out, calls = run("apply", repo, projects=[node(*ref)])
check("no-config-refused", (rc, os.path.exists(cfg_path), calls), (1, False, []))
check_true("no-config-says-so", "is not there" in out)
with open(cfg_path, "w") as fh:
    fh.write("{}")

# adopt: the board most like the configured one, when two have the column.
with open(cfg_path, "w") as fh:
    json.dump({"board": {"columns": example}}, fh)
roadmap = dict(node("Backlog", "Later"), id="ROAD")
rc, out, calls = run("adopt", "6", "Backlog", repo, projects=[roadmap, node(*ref)])
check("adopt-prefers-the-configured-board",
      [c["variables"]["p"] for c in calls if "addProjectV2ItemById" in c["query"]], ["P"])

# adopt: an issue on no board goes on the one with the column, in it.
rc, out, calls = run("adopt", "6", "Backlog", repo, projects=[node(*ref)])
check("adopt-adds", [c["variables"] for c in calls if "addProjectV2ItemById" in c["query"]],
      [{"p": "P", "c": "I"}])
check("adopt-sets-the-column",
      [c["variables"]["o"] for c in calls if "updateProjectV2ItemFieldValue" in c["query"]], ["o0"])
check_true("adopt-says-so", "put on the board" in out)
rc, out, calls = run("adopt", "6", "Backlog", repo, projects=[node(*ref)], onboard=1)
check("adopt-leaves-a-boarded-issue", [c for c in calls if "mutation" in c["query"]], [])
rc, out, calls = run("adopt", "6", "Backlog", repo, projects=[node("Todo")])
check("adopt-needs-the-column", [c for c in calls if "mutation" in c["query"]], [])


# --- board_offer asks once a repository -------------------------------------

def offer(answer, state="create"):
    fake = os.path.join(tmp, "fakelib", "github")
    os.makedirs(fake, exist_ok=True)
    with open(os.path.join(fake, "board_setup.py"), "w") as fh:
        fh.write("import sys\nprint(%r if sys.argv[1] == 'check' else 'applied')\n"
                 % (state + "\nNo board. Make one?"))
    script = ('source "%s/github/board.sh"\n'
              'BOLD=""; OFF=""; LIB="%s"\n'
              'say() { echo "$*"; }; info() { echo "$*"; }; warn() { echo "$*"; }\n'
              'is_yes() { [[ "$1" == y ]]; }\n'
              'is_no() { [[ "$1" == n ]]; }\n'
              'ask() { echo "asked"; printf -v "$2" %%s "%s"; }\n'
              'board_load() { echo loaded; }\n'
              'board_offer "%s"\n') % (LIB, os.path.join(tmp, "fakelib"), answer, repo)
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env).stdout


def declined():
    return subprocess.run(["git", "-C", repo, "config", "--get", "sclaude.boardOffer"],
                          capture_output=True, text=True).stdout.strip()


out = offer("y")
check_true("offer-asks", "asked" in out and "No board. Make one?" in out)
check_true("offer-applies-and-reloads", "applied" in out and "loaded" in out)
check("offer-yes-not-declined", declined(), "")
out = offer("y", state="ok")
check_true("offer-quiet-when-ok", "asked" not in out)
out = offer("")
check("offer-no-answer-is-not-a-no", declined(), "")
os.rename(cfg_path, cfg_path + ".away")
out = offer("y")
check_true("offer-waits-for-a-config", "asked" not in out)
os.rename(cfg_path + ".away", cfg_path)
out = offer("n")
check("offer-no-is-kept", declined(), "declined")
out = offer("y")
check_true("offer-not-asked-again", "asked" not in out)

if failures:
    for name, want, got in failures:
        print("FAIL %s\n  expected: %r\n  got:      %r" % (name, want, got))
    print("\n%d check(s) failed." % len(failures))
    sys.exit(1)
print("All checks passed.")
