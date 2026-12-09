#!/usr/bin/env python3
"""The project board sclaude moves issues on, checked against the reference
board in sclaude/templates/board.json, and made or completed on the person's
word.

    board_setup.py check <root>          the state, then what it means
    board_setup.py apply <root>          does what check proposed
    board_setup.py adopt <issue> <column> [root]
                                         puts an issue on no board on the
                                         repository's board, in <column>

`check` prints one word on its first line, and lines for a person after it:

    ok       the linked board has every column the config names
    write    a linked board has the columns, but the config does not name
             them: the `board` section is to be written
    fix      a board is linked but lacks columns: they are to be added to it
    create   no board is linked to the repository: one is to be made
    unknown  the board was not checked: no config, or one that does not
             read; no gh, no network, not on GitHub, a token without the
             `project` scope — nothing is offered

A project that names its columns (`board.columns`) is checked for those
alone: a role left out is a move it chose not to make. One that names none
is checked for the reference board's four, matched first by the name, then
by the words people use for them (BOARD_ROLES in project_init.py), so a
board with "Todo" for its backlog keeps it.

Why the board matters: QA's word is a column. With none, `qa` github has
nothing to wait for, and every merge is asked as unchecked.
"""
import functools
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # noqa: E402,F401  every folder of sclaude/lib on the path
from project_init import BOARD_ROLES, origin_repo  # noqa: E402

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "templates", "board.json")

PROJECTS = """
query($owner:String!, $name:String!) {
  repository(owner:$owner, name:$name) {
    id
    owner { id login }
    projectsV2(first:20) {
      nodes {
        id number title url closed
        field(name:"Status") {
          ... on ProjectV2SingleSelectField { id options { id name color description } }
        }
      }
    }
  }
}"""


@functools.cache
def template():
    with open(TEMPLATE, encoding="utf-8") as fh:
        return json.load(fh)


def norm(text):
    return (text or "").strip().lower()


repo_of = origin_repo


def graphql(query, timeout=30, **variables):
    """The `data` of a GraphQL call through gh, or raises RuntimeError.

    The body goes whole on stdin, so a variable keeps its JSON type: an
    input object stays an object and a number a number.
    """
    body = json.dumps({"query": query, "variables": variables})
    try:
        done = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=body,
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise RuntimeError(str(err))
    try:
        answer = json.loads(done.stdout or "{}")
    except ValueError:
        answer = {}
    if done.returncode != 0 or answer.get("errors"):
        said = "; ".join(e.get("message", "") for e in answer.get("errors") or [])
        raise RuntimeError(said or (done.stderr or "").strip() or "gh failed")
    return answer.get("data") or {}


def read_config(root):
    """The project's config, or RuntimeError when it is missing, does not
    read, or is not an object: one missing is project_init's to propose
    whole, one broken somebody's to mend — written over, it would lose every
    other section. Read before anything is asked or made on GitHub."""
    path = os.path.join(root, ".sclaude", "config.json")
    name = os.path.relpath(path, root)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise RuntimeError("%s is not there" % name)
    except OSError as err:
        raise RuntimeError("%s could not be read (%s)" % (name, err))
    except ValueError as err:
        raise RuntimeError("%s does not read as JSON (%s)" % (name, err))
    if not isinstance(data, dict):
        raise RuntimeError("%s is not a JSON object" % name)
    return data


def config_of(root):
    try:
        return read_config(root)
    except RuntimeError:
        return {}


def named_columns(config):
    """The config's `board.columns`, those of them that name a column."""
    board = config.get("board") if isinstance(config.get("board"), dict) else {}
    columns = board.get("columns") if isinstance(board.get("columns"), dict) else {}
    return {k: v for k, v in columns.items() if isinstance(v, str) and v}


def projects_of(repo):
    """The open boards linked to the repository that have a Status field."""
    out = []
    for node in ((repo.get("projectsV2") or {}).get("nodes") or []):
        if not node or node.get("closed"):
            continue
        field = node.get("field") or {}
        if not field.get("id"):
            continue
        out.append({"id": node["id"], "number": node.get("number"),
                    "title": node.get("title") or "", "url": node.get("url") or "",
                    "field": field["id"], "options": field.get("options") or []})
    return out


def roles_on(project, named, columns):
    """Each role's column on this board: {role: option name}, and the roles
    missing as [(role, name it should have)].

    `named` is the config's own `board.columns`, or {}; `columns` the
    reference board's.
    """
    options = [o.get("name") or "" for o in project["options"]]
    patterns = dict(BOARD_ROLES)
    wanted = [(c["role"], named.get(c["role"]) or c["name"]) for c in columns
              if not named or c["role"] in named]
    # Every role's own name first, the words people use only after: "Ready
    # for QA" is a QA column even though "ready" names a backlog too.
    found = {}
    for role, want in wanted:
        match = next((o for o in options if norm(o) == norm(want)), None)
        if match is not None:
            found[role] = match
    # The narrowest words first: "ready" names a backlog, but not before
    # "QA" in the same column has said it is QA's.
    narrow = ["qa", "done", "progress", "backlog"]
    for role, want in sorted(wanted, key=lambda w: narrow.index(w[0]) if w[0] in narrow else len(narrow)):
        if role in found or named.get(role) or role not in patterns:
            continue
        match = next((o for o in options if patterns[role].search(o)
                      and o not in found.values()), None)
        if match is not None:
            found[role] = match
    missing = [(role, want) for role, want in wanted if role not in found]
    return found, missing


def plan(projects, named, columns):
    """What to offer, as a dict with `state` and what it rests on."""
    if not projects:
        # The config names columns of a board not linked to the repository
        # (one board fed by many, say): it is not ours to see, nor to replace.
        return {"state": "ok" if named else "create"}
    best = None
    for project in projects:
        found, missing = roles_on(project, named, columns)
        if best is None or len(missing) < len(best[2]):
            best = (project, found, missing)
    project, found, missing = best
    if missing:
        return {"state": "fix", "project": project, "found": found, "missing": missing}
    if named and all(norm(named.get(r)) == norm(n) for r, n in found.items()):
        return {"state": "ok", "project": project, "found": found}
    return {"state": "write", "project": project, "found": found}


def check(root):
    """(plan, repository) for the repository at root; the plan's state is
    `unknown` with a `why` when the board was not checked: no config, one
    that does not read, or GitHub not asked."""
    try:
        config = read_config(root)
    except RuntimeError as err:
        return {"state": "unknown", "why": str(err)}, None
    where = repo_of(root)
    if not where:
        return {"state": "unknown", "why": "the repository is not on GitHub"}, None
    try:
        # Asked as every feature starts: a slow GitHub costs the start a few
        # seconds, not half a minute.
        data = graphql(PROJECTS, timeout=10, owner=where[0], name=where[1])
    except RuntimeError as err:
        return {"state": "unknown", "why": str(err)}, None
    repo = data.get("repository") or {}
    if not repo:
        return {"state": "unknown", "why": "GitHub did not answer about the repository"}, None
    repo["name"] = where[1]
    named = named_columns(config)
    return plan(projects_of(repo), named, template()["columns"]), repo


def said(result, repo_name=""):
    """The plan in a person's words."""
    state = result["state"]
    project = result.get("project") or {}
    columns = template()["columns"]
    order = " → ".join(c["name"] for c in columns)
    if state == "create":
        return ["No project board is linked to this repository. sclaude moves an issue",
                "across a board as the feature goes, and QA passes it by moving it to Done;",
                "without one, QA has nothing to wait for and every merge is asked as unchecked.",
                "Make one, \"%s\", with the columns %s," % (template()["title"].format(repo=repo_name), order),
                "linked to the repository, and name it in .sclaude/config.json?"]
    if state == "fix":
        lines = ["The board \"%s\" lacks the columns sclaude moves an issue into:" % project["title"]]
        lines += ["  %-9s '%s'" % (role, name) for role, name in result["missing"]]
        lines += ["Add them to its Status field (nothing on it is removed), and name the",
                  "board's columns in .sclaude/config.json?"]
        return lines
    if state == "write":
        lines = ["The board \"%s\" has the columns, but .sclaude/config.json does not name them:" % project["title"]]
        lines += ["  %-9s '%s'" % (role, name) for role, name in result["found"].items()]
        lines += ["Write them into its `board` section?"]
        return lines
    if state == "unknown":
        return ["The board was not checked: %s" % result.get("why", "")]
    return ["The board \"%s\" has every column." % project.get("title", "")]


def write_section(root, found):
    """Names the board's columns in .sclaude/config.json, keeping the rest.

    Only into a config that is there and reads (read_config).
    """
    path = os.path.join(root, ".sclaude", "config.json")
    data = read_config(root)
    board = data.get("board") if isinstance(data.get("board"), dict) else {}
    columns = board.get("columns") if isinstance(board.get("columns"), dict) else {}
    order = [c["role"] for c in template()["columns"]]
    columns.update(found)
    board["columns"] = {r: columns[r] for r in order if r in columns} | \
        {r: v for r, v in columns.items() if r not in order}
    data["board"] = board
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return path


def set_options(field, options):
    graphql("""mutation($input:UpdateProjectV2FieldInput!) {
      updateProjectV2Field(input:$input) { projectV2Field { ... on ProjectV2SingleSelectField { id } } }
    }""", input={"fieldId": field, "singleSelectOptions": options})


def apply(root):
    result, repo = check(root)
    state = result["state"]
    columns = template()["columns"]
    if state in ("ok", "unknown"):
        print("\n".join(said(result)))
        return 0 if state == "ok" else 1
    if state == "create":
        title = template()["title"].format(repo=repo["name"])
        made = graphql("""mutation($owner:ID!, $title:String!, $repo:ID!) {
          createProjectV2(input:{ownerId:$owner, title:$title, repositoryId:$repo}) {
            projectV2 { id number url field(name:"Status") { ... on ProjectV2SingleSelectField { id } } }
          }
        }""", owner=repo["owner"]["id"], title=title, repo=repo["id"])
        project = (made.get("createProjectV2") or {}).get("projectV2") or {}
        field = (project.get("field") or {}).get("id")
        if not field:
            raise RuntimeError("the new board has no Status field")
        # A new board's own Todo / In Progress / Done hold nothing yet.
        set_options(field, [{"name": c["name"], "color": c["color"],
                             "description": c["description"]} for c in columns])
        print("Made the board \"%s\": %s" % (title, project.get("url", "")))
        found = {c["role"]: c["name"] for c in columns}
    else:
        project = result["project"]
        found = dict(result["found"])
        if state == "fix":
            # Every option given back with its id, so no item loses its column.
            keep = [{"id": o["id"], "name": o["name"], "color": o.get("color") or "GRAY",
                     "description": o.get("description") or ""} for o in project["options"]]
            by_role = {c["role"]: c for c in columns}
            add = [{"name": name, "color": by_role[role]["color"],
                    "description": by_role[role]["description"]}
                   for role, name in result["missing"]]
            set_options(project["field"], keep + add)
            found.update(result["missing"])
            print("Added to the board \"%s\": %s" % (
                project["title"], ", ".join("'%s'" % n for _, n in result["missing"])))
    path = write_section(root, found)
    print("Named its columns in %s — commit it." % os.path.relpath(path, root))
    return 0


ISSUE = """
query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner, name:$name) {
    issue(number:$number) { id projectItems(first:1) { totalCount } }
  }
}"""


def adopt(issue, column, root):
    """Puts an issue that is on no board on the linked board most like the
    configured one that has <column>, in that column. Silent when it is on one already, or no linked
    board has the column; exit 1 when GitHub refused."""
    where = repo_of(root)
    if not where or not column:
        return 0
    try:
        data = (graphql(ISSUE, owner=where[0], name=where[1], number=int(issue))
                .get("repository") or {}).get("issue") or {}
        if not data or (data.get("projectItems") or {}).get("totalCount"):
            return 0
        repo = graphql(PROJECTS, owner=where[0], name=where[1]).get("repository") or {}
        names = {norm(v) for v in named_columns(config_of(root)).values()}

        # The board with the most of the config's columns first: a roadmap
        # linked beside the team's board may have a Backlog too.
        def likeness(project):
            return -len(names & {norm(o.get("name")) for o in project["options"]})
        for project in sorted(projects_of(repo), key=likeness):
            option = next((o for o in project["options"] if norm(o.get("name")) == norm(column)), None)
            if not option:
                continue
            item = ((graphql("""mutation($p:ID!, $c:ID!) {
              addProjectV2ItemById(input:{projectId:$p, contentId:$c}) { item { id } }
            }""", p=project["id"], c=data["id"]).get("addProjectV2ItemById") or {})
                .get("item") or {}).get("id")
            if not item:
                return 1
            graphql("""mutation($p:ID!, $i:ID!, $f:ID!, $o:String!) {
              updateProjectV2ItemFieldValue(input:{projectId:$p, itemId:$i, fieldId:$f,
                value:{singleSelectOptionId:$o}}) { projectV2Item { id } }
            }""", p=project["id"], i=item, f=project["field"], o=option["id"])
            print("Issue #%s put on the board \"%s\", in '%s'." % (issue, project["title"], option["name"]))
            return 0
    except (RuntimeError, ValueError):
        return 1
    return 0


def main(argv):
    if len(argv) < 2:
        sys.stderr.write(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "check":
        root = argv[2] if len(argv) > 2 else "."
        result, repo = check(root)
        print(result["state"])
        print("\n".join(said(result, (repo or {}).get("name", ""))))
        return 0
    if cmd == "apply":
        try:
            return apply(argv[2] if len(argv) > 2 else ".")
        except RuntimeError as err:
            print("Not done: %s" % err)
            return 1
    if cmd == "adopt" and len(argv) > 3:
        return adopt(argv[2], argv[3], argv[4] if len(argv) > 4 else ".")
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
