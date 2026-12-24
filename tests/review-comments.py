#!/usr/bin/env python3
#
# A finding outside the diff is a comment of the pull request, not a thread:
# open until a later comment with its link says it was fixed or left. Read by
# two readers that must agree — comment_findings in
# sclaude/lib/review/pr_context.py and COMMENT_FINDINGS in the reference
# workflow — and settled by the workflow's own steps, which are run here as
# they stand, against a gh that answers from a file.
#
# Run it with: python3 tests/review-comments.py
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "sclaude", "lib", "review"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import pr_context  # noqa: E402
from tally import check, check_true, finish  # noqa: E402

with open(os.path.join(ROOT, "sclaude", "templates", "claude-code-review.yml"), encoding="utf-8") as fh:
    TEMPLATE = fh.read()
PULL = "https://github.com/o/r/pull/7"


def env_block(name):
    """A folded value of the workflow's env, its line breaks kept: jq and
    GraphQL read them as the spaces YAML makes of them."""
    m = re.search(r"^  %s: >-\n((?:    .*\n)+)" % name, TEMPLATE, re.M)
    return textwrap.dedent(m.group(1))


def step(name):
    """The script of a step, its expressions filled in."""
    part = TEMPLATE[TEMPLATE.index("      - name: %s\n" % name):]
    body = re.search(r"^        run: \|\n((?:          .*\n|\s*\n)+)", part, re.M).group(1)
    known = {"github.repository": "o/r", "github.repository_owner": "o", "github.event.repository.name": "r",
             "github.server_url": "https://github.com", "github.run_id": "55"}
    return re.sub(r"\$\{\{ ([^}]+?) \}\}", lambda m: known[m.group(1)], textwrap.dedent(body))


def comment(n, body, login="claude[bot]", kind="Bot", place="NONE"):
    return {"id": n, "html_url": "%s#issuecomment-%d" % (PULL, n), "body": body, "created_at": "2026-01-01T10:00:00Z",
            "author_association": place, "user": {"login": login, "type": kind}}


def finding(n, path, title="It breaks", minor="", note=pr_context.NOT_IN_DIFF, **who):
    return comment(n, "`%s` %s — %s**%s**\n\nWhat happens." % (path, note, "(%s) " % minor if minor else "", title), **who)


def link(n):
    return "%s#issuecomment-%d" % (PULL, n)


def as_graphql(c):
    return {"author": {"login": c["user"]["login"].replace("[bot]", ""), "__typename": c["user"]["type"]},
            "authorAssociation": c["author_association"], "body": c["body"], "createdAt": c["created_at"],
            "url": c["html_url"]}


OWNER = {"login": "ann", "kind": "User", "place": "OWNER"}
STRANGER = {"login": "eve", "kind": "User", "place": "NONE"}
ACTIONS = {"login": "github-actions[bot]"}
TALK = [
    finding(10, "lib/a.py:42"),
    finding(11, "lib/b.py:7", minor="nit"),
    finding(12, "lib/c.py:9", minor="pre-existing"),
    finding(13, "lib/d.py:3-5", note=pr_context.NO_THREAD),
    # Neither is the review's finding: another's comment in its shape, and
    # the review's words in another.
    finding(14, "lib/e.py:1", **STRANGER),
    comment(15, "Two more findings, outside the diff"),
    comment(100, "Resolved automatically: fixed in abc1234. Guarded.\n\n" + link(11), **ACTIONS),
    comment(101, "Left as it is, at the author's decision: on purpose — " + link(12), **OWNER),
    # A stranger's word settles nothing, nor does a link to another comment
    # whose number begins the same, nor a decision that names no finding.
    comment(102, "Left as it is: no — " + link(10), **STRANGER),
    comment(103, "Resolved automatically: done. " + link(10) + "7", **OWNER),
    comment(104, "Left as it is: all of it", **OWNER),
    # Closing one finding, its reason names another: only the last link is
    # what it answers.
    comment(99, "Resolved automatically: fixed in abc1234. The related one in %s is separate.\n\n%s" % (link(10), link(11)), **ACTIONS),
    comment(105, "Looking at %s now" % link(13), **OWNER),
]
WANT = {"lib/a.py": "open", "lib/b.py": "fixed", "lib/c.py": "declined", "lib/d.py": "open"}

# --- sclaude's reader ---------------------------------------------------------
nodes = pr_context.comment_findings([as_graphql(c) for c in TALK])


def state(t):
    later = t["comments"]["nodes"][1:]
    return "open" if not t["isResolved"] else "declined" if pr_context.decline_of(later) is not None else "fixed"


check("python-states", {t["path"]: state(t) for t in nodes}, WANT)
check("link-after-another-by-comma", pr_context.answered_link("Left as it is: %s,%s" % (PULL, link(13))), link(13))
check("links-without-spaces", pr_context.answered_link("Left as it is: both %s;%s" % (link(10), link(13))), link(13))
check("python-lines", [t["line"] for t in nodes], [42, 7, 9, 3])
check("python-minor", [pr_context.minor_of(t["comments"]["nodes"][0]["body"]) for t in nodes],
      [None, "nit", "pre-existing", None])
check("python-headline", pr_context.headline(nodes[1]["comments"]["nodes"][0]["body"]), "**It breaks**")
check("python-reason", pr_context.decline_of(nodes[2]["comments"]["nodes"][1:]), "on purpose")
# The local review posts under the person's account, signed in its own way.
local = finding(20, "x.py:1", **OWNER)
local["body"] += "\n\n" + pr_context.FROM_LOCAL % "abc1234"
got = pr_context.comment_findings([as_graphql(local)])
check_true("python-local-is-the-reviews", got and pr_context.signed_locally(got[0]["comments"]["nodes"][0]["body"]))
local["author_association"] = "NONE"
check("python-local-from-a-stranger", pr_context.comment_findings([as_graphql(local)]), [])

# Two lists paged in one request, each to its own end.
asked = []


def paged(args, cwd=None):
    after = next((a[6:] for a in args if a.startswith("after=")), "")
    said = next((a[5:] for a in args if a.startswith("said=")), "")
    asked.append((after, said))
    talk = [as_graphql(c) for c in (TALK[:6] if not said else TALK[6:] if said == "p1" else [])]
    return {"data": {"repository": {"pullRequest": {
        "reviewThreads": {"nodes": [] if after else [{"id": "T", "comments": {"nodes": []}}],
                          "pageInfo": {"hasNextPage": False, "endCursor": "t1"}},
        "comments": {"nodes": talk, "pageInfo": {"hasNextPage": not said, "endCursor": "p2" if said else "p1"}}}}}}


pr_context.gh_json = paged
read = pr_context.review_threads("/", 7, "o/r")
check("pages-read-to-the-end", (asked, [t.get("path") for t in read if t.get("conv")], len(read)),
      ([("", ""), ("t1", "p1")], list(WANT), 5))

# Step 4's snapshot shows an open one with the threads, saying what it is, and
# neither it nor the word that settled one as discussion; the person's own
# words stay there.
pr_context.pr_view = lambda cwd, pr, fields: {"statusCheckRollup": [], "comments": [
    dict(as_graphql(c), author={"login": c["user"]["login"].replace("[bot]", "")}) for c in TALK]}
snap = pr_context.render("/nonexistent", 7, "o/r")
check_true("snapshot-shows-the-open-one",
           "**`lib/a.py:42` (a comment, not a thread) — claude:** " + link(10) in snap, snap)
check("snapshot-discussion", [w in snap for w in ("Guarded.", "on purpose", "all of it", "Two more findings", "Looking at")],
      [False, False, True, True, True])
# The stranger's look-alike alone is still discussion.
check("snapshot-discussion-has-no-finding", snap.count(pr_context.NOT_IN_DIFF), 1)
# A returning session is told of an open finding, not of a settled one or of
# what settled it.
pr_context.gh_list = lambda path, cwd=None: []
news = pr_context.render_new("/nonexistent", 7, "o/r", "2025-12-31T10:00:00Z")
check("new-findings-only-open", [w in news for w in ("lib/a.py:42", "lib/b.py:7", "Guarded.", "on purpose", "all of it")],
      [True, False, False, False, True])
# A person's "Still open:" is their word, said to the session, and settles
# nothing; the local review's own goes with its finding. An answer to an
# ordinary comment hides neither.
SIGNED = "\n\n" + pr_context.LOCAL_SIGNATURE + " · abc1234</sub>"
MORE = TALK + [comment(200, "Still open: it crashes on empty input " + link(10), **OWNER),
               comment(201, "Still open: the cache is cold.\n\n" + link(11) + SIGNED, **OWNER),
               comment(204, "Left as it is: no, it crashes for me " + link(11), **STRANGER),
               comment(202, "Please rename the flag", **OWNER),
               comment(203, "Left as it is: see " + link(202), **OWNER)]
REVIEWS = [{"author": {"login": who}, "state": how, "body": what, "submittedAt": "2026-01-01T10:00:00Z"}
           for who, how, what in (("bob", "CHANGES_REQUESTED", "The export drops the last row"),
                                  ("cat", "CHANGES_REQUESTED", ""), ("dan", "APPROVED", ""),
                                  ("claude", "COMMENTED", "Summary of the run"))]
pr_context.pr_view = lambda cwd, pr, fields: {"statusCheckRollup": [], "reviews": REVIEWS, "comments": [
    dict(as_graphql(c), author={"login": c["user"]["login"].replace("[bot]", "")}) for c in MORE]}
news = pr_context.render_new("/nonexistent", 7, "o/r", "2025-12-31T10:00:00Z")
check("new-keeps-what-people-said", [w in news for w in ("lib/a.py:42", "empty input", "cache is cold", "rename the flag", "crashes for me")],
      [True, True, False, True, True])
# A submitted review's summary is in neither list of comments. It stands among
# them by its time, and a request is over once its author approves: only its words stay.
told = pr_context.with_reviews(
    [{"body": "never mind", "createdAt": "2026-01-03T10:00:00Z"}],
    {"reviews": [{"author": {"login": "bob"}, "state": "CHANGES_REQUESTED", "body": "Do X", "submittedAt": "2026-01-02T10:00:00Z"},
                 {"author": {"login": "eve"}, "state": "CHANGES_REQUESTED", "body": "", "submittedAt": "2026-01-02T11:00:00Z"},
                 {"author": {"login": "eve"}, "state": "APPROVED", "body": "", "submittedAt": "2026-01-02T12:00:00Z"},
                 {"author": {"login": "dan"}, "state": "CHANGES_REQUESTED", "body": "Do Y", "submittedAt": "2026-01-02T13:00:00Z"},
                 {"author": {"login": "dan"}, "state": "APPROVED", "body": "", "submittedAt": "2026-01-02T14:00:00Z"}]})
check("reviews-by-time", [c["body"] for c in told], ["Requested changes. Do X", "Do Y", "never mind"])
for name, text in (("new", news), ("snapshot", pr_context.render("/nonexistent", 7, "o/r"))):
    check("%s-tells-submitted-reviews" % name, [w in text for w in (
        "drops the last row", "— cat", "— dan", "Summary of the run")], [True, True, False, False])
# The person's decision to settle one by hand is read by its link.
with tempfile.TemporaryDirectory() as tree:
    os.makedirs(os.path.join(tree, ".sclaude", "local", "feature"))
    with open(os.path.join(tree, pr_context.YOURS_FILE), "w") as fh:
        fh.write("%s\tlater\n" % link(10))
    check("yours-by-link", pr_context.yours(tree), {link(10): "later"})

# --- the workflow -------------------------------------------------------------
GH = r'''#!/usr/bin/env python3
import json, os, sys
world = os.environ["GH_WORLD"]
with open(world) as fh:
    data = json.load(fh)
args = sys.argv[1:]
def save():
    with open(world, "w") as fh:
        json.dump(data, fh)
if data.get("offline") and args[0] == "api" and "--slurp" in args and (
        data["offline"] in args[1] or data["offline"] in args[-1]):
    print("[]")  # what gh leaves when the network fails
    sys.exit(1)
if args[:2] == ["api", "graphql"]:
    print(json.dumps([{"data": {"repository": {"pullRequest": {"headRefOid": "h" * 40, "state": data["state"],
        "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": data["threads"]}}}}}]))
elif args[:2] == ["pr", "comment"]:
    n = 1 + max([c["id"] for c in data["comments"]] + [200])
    data["comments"].append({"id": n, "html_url": data["pull"] + "#issuecomment-%d" % n, "body": sys.stdin.read(),
                             "created_at": "x", "author_association": "NONE",
                             "user": {"login": "github-actions[bot]", "type": "Bot"}})
    save()
elif args[:2] == ["pr", "view"]:
    print("h" * 40)
elif any("/pulls/" in a for a in args):
    if data.get("headless"):
        sys.exit(1)
    print("p" * 40)
elif any("/issues/" in a for a in args):
    if data.get("down"):
        # As gh does: the error's own body on stdout, slurped like a page.
        print(json.dumps([{"message": "Server Error", "status": "502"}]))
        sys.exit(1)
    print(json.dumps([data["comments"][:3], data["comments"][3:]]))
elif any(a.endswith("/check-runs") for a in args) and "--input" in args:
    with open(args[args.index("--input") + 1]) as fh:
        data["check"] = json.load(fh)
    save()
elif any(a.endswith("/check-runs") for a in args):
    print("false")
elif any("/statuses/" in a for a in args):
    data["status"] = json.load(sys.stdin)
    save()
'''

if not shutil.which("jq"):
    print("note: jq is not installed; the workflow's own steps are not run")
else:
    with tempfile.TemporaryDirectory() as tmp:
        stubs, world = os.path.join(tmp, "bin"), os.path.join(tmp, "world.json")
        os.makedirs(stubs)
        for name, text in (("gh", GH), ("git", "#!/bin/sh\nexit 0\n")):
            with open(os.path.join(stubs, name), "w") as fh:
                fh.write(text)
            os.chmod(os.path.join(stubs, name), 0o755)
        env = dict(os.environ, PATH=stubs + os.pathsep + os.environ["PATH"], GH_WORLD=world, PR_NUMBER="7",
                   RUNNER_TEMP=tmp, GITHUB_OUTPUT=os.path.join(tmp, "out"),
                   GITHUB_STEP_SUMMARY=os.path.join(tmp, "summary"), REVIEW_CAP="10", FINDINGS_CHECK="F")
        for name in ("FINDINGS_QUERY", "FINDINGS_PAGES", "FINDINGS_OPEN", "FINDINGS_DECLINED", "COMMENT_FINDINGS"):
            env[name] = env_block(name)

        def run(name, **more):
            # As the runner starts a step: bash -e, no pipefail.
            done = subprocess.run(["bash", "-e", "-c", step(name)], cwd=tmp, capture_output=True, text=True,
                                  env=dict(env, **more))
            return done.returncode, done.stdout + done.stderr

        def put(**more):
            with open(world, "w") as fh:
                json.dump(dict({"state": "OPEN", "threads": [], "comments": TALK, "pull": PULL}, **more), fh)

        def now():
            with open(world) as fh:
                return json.load(fh)

        def report(before, found=0, unthreaded=0, complete=True, reviewed="true", head="h" * 40, event="", result="success", answer=None):
            if answer is None:
                answer = json.dumps({"resolved": [], "found": found, "unthreaded": unthreaded, "full_rerun": False, "complete": complete})
            rc, said = run("Report review findings", HEAD_SHA=head, EVENT_SHA=event, REVIEWED=reviewed, STRUCTURED=answer, REVIEW_RESULT=result,
                           COMMENTS_BEFORE=str(before))
            got = now().get("check") or {}
            return rc, got.get("conclusion"), got.get("external_id"), (got.get("output") or {}), said

        done = subprocess.run(["jq", "-c", env["COMMENT_FINDINGS"]], input=json.dumps([TALK[:5], TALK[5:]]),
                              capture_output=True, text=True)
        rows = json.loads(done.stdout or "[]")
        check("jq-states", {r["path"]: r["state"] for r in rows}, WANT)
        both = [TALK[0], TALK[3], comment(110, "Left as it is: both %s;%s,%s" % (link(10), PULL, link(13)), **OWNER)]
        done = subprocess.run(["jq", "-c", env["COMMENT_FINDINGS"]], input=json.dumps([both]), capture_output=True, text=True)
        check("jq-links-without-spaces", [r["state"] for r in json.loads(done.stdout or "[]")], ["open", "declined"])
        check("jq-lines", [r["line"] for r in rows], [42, 7, 9, 3])

        put()
        rc, said = run("List open findings")
        check("list-runs", rc, 0)
        try:
            with open(os.path.join(tmp, ".claude-review", "open-findings.json")) as fh:
                handed = json.load(fh)
        except (OSError, ValueError):
            handed = {"findings": [], "declined": []}
            print(said)
        check("handed-open", [f["thread_id"] for f in handed["findings"]], ["comment-10", "comment-13"])
        check("handed-declined", [(f["path"], "on purpose" in f["reason"]) for f in handed["declined"]], [("lib/c.py", True)])
        with open(env["GITHUB_OUTPUT"]) as fh:
            check_true("counted-for-later", "comment_findings=4" in fh.read())

        # A run that says nothing of them leaves them open, the check red and
        # the commit reviewed: they are remembered, not read again.
        rc, conclusion, mark, output, said = report(4)
        check("unsaid-stays-red", (rc, conclusion, mark), (0, "failure", "reviewed"))
        check_true("counted-in-the-title", output.get("title", "").startswith("2 unresolved review findings"), output)
        check_true("listed-by-link-and-title", link(10) in output.get("summary", "") and "**It breaks**" in output["summary"]
                   and "not in this pull request" not in output["summary"], output)
        check("no-annotation-outside-the-diff", output.get("annotations"), [])
        run_of = {"output": output}
        check("stale-red-is-explained-once-settled",
              (pr_context.findings_explained("/", "o/r", "h", {link(10)}, run_of),
               pr_context.findings_explained("/", "o/r", "h", set(), run_of)), (False, True))

        # Fixed: a comment with its link; an id that is no open finding closes nothing.
        put()
        rc, said = run("Resolve fixed findings", RESOLVED=json.dumps({"resolved": [
            {"thread_id": "comment-10", "commit": "abc1234", "reason": "It's guarded."},
            {"thread_id": "comment-12", "commit": "abc1234", "reason": "no"},
            {"thread_id": "comment-99", "commit": "abc1234", "reason": "no"}]}))
        added = now()["comments"][len(TALK):]
        check("closed-one", (rc, [c["body"].strip() for c in added]),
              (0, ["Resolved automatically: fixed in abc1234. It's guarded.\n\n" + link(10)]))
        check("both-read-it-closed", {t["path"]: state(t) for t in pr_context.comment_findings(
            [as_graphql(c) for c in now()["comments"]])}["lib/a.py"], "fixed")
        check_true("one-left", report(4)[3].get("title", "").startswith("1 unresolved review finding "))

        # Everything settled: green.
        settled = TALK + [comment(110, "Left as it is: a — " + link(10), **OWNER),
                          comment(111, "Left as it is: b — " + link(13), **OWNER)]
        put(comments=settled)
        check("settled-is-green", report(4)[1:3], ("success", "reviewed"))
        check("status-says-the-same", [now()["status"][k] for k in ("context", "state", "description")],
              ["F", "success", "No unresolved review findings in the whole PR"])
        # Said to be posted and nowhere to be read: red, and read again.
        rc, conclusion, mark, output, _ = report(4, found=1, unthreaded=1)
        check("lost-is-red", (conclusion, mark, pr_context.UNTHREADED_TITLE in output["title"]), ("failure", "not-reviewed", True))
        put(comments=settled + [finding(120, "lib/z.py:1")])
        rc, conclusion, mark, output, _ = report(4, found=1, unthreaded=1)
        check("posted-is-counted-once", (conclusion, mark, output["title"][:28]), ("failure", "reviewed", "1 unresolved review finding "))
        # One deleted while the review ran is not one lost.
        put(comments=settled[1:])
        check("deleted-is-not-lost", report(4)[1:3], ("success", "reviewed"))
        # Lost and unfinished: the review runs again and brings them.
        put(comments=settled)
        check("unfinished-over-lost", "did not finish" in report(4, found=1, unthreaded=1, complete=False)[3]["title"], True)
        # More than one argument of a command may hold (128 KiB on Linux).
        many = [finding(300 + i, "lib/m%d.py:1" % i) for i in range(60)]
        for c in many:
            c["body"] += "\n" + "x" * 3000
        put(comments=many)
        rc, conclusion, _, output, said = report(60)
        check("many-reported", (rc, conclusion, output.get("title", "")[:29]), (0, "failure", "60 unresolved review findings"))
        rc, said = run("List open findings")
        with open(os.path.join(tmp, ".claude-review", "open-findings.json")) as fh:
            check("many-handed", (rc, len(json.load(fh)["findings"])), (0, 60))
        # A closed pull request was skipped: green, and not marked read.
        put(comments=settled, state="CLOSED")
        check("closed-is-not-reviewed", report(4)[1:3], ("success", "not-reviewed"))
        # What GitHub did not give is not counted: the check and the status
        # are red over whatever an earlier review of the commit said, in the
        # words sclaude runs the review again on. gh fails with the error's
        # own body, and prints an empty list with the network gone.
        def uncounted(name, before=4, at="h", world=None, **more):
            put(**(world or {}))
            rc, conclusion, mark, output, said = report(before, **more)
            got, status = now().get("check") or {}, now().get("status") or {}
            with open(env["GITHUB_STEP_SUMMARY"]) as fh:
                summary = fh.read()
            os.unlink(env["GITHUB_STEP_SUMMARY"])
            check("uncounted-is-red %s" % name,
                  (rc, conclusion, mark, status.get("state"), status.get("context"), (got.get("head_sha") or "")[:1],
                   pr_context.review_unfinished(got), "`/review`" in summary and "not counted" in summary,
                   "is resolved." in summary),
                  (0, "failure", "not-reviewed", "failure", "F", at, True, True, False))
            return output

        if os.path.exists(env["GITHUB_STEP_SUMMARY"]):
            os.unlink(env["GITHUB_STEP_SUMMARY"])
        thread = {"id": "T1", "isResolved": False, "isOutdated": False, "path": "a", "line": 1, "originalLine": 1,
                  "comments": {"nodes": [{"author": {"login": "claude", "__typename": "Bot"}, "body": "**x**", "url": "u"}]}}
        output = uncounted("comments", world={"down": True, "threads": [thread]}, found=1, unthreaded=1)
        check_true("uncounted-lists-what-it-read", "[`a:1`](u)" in output["summary"] and "found 1 more" not in output["summary"], output)
        uncounted("comments-offline", world={"offline": "/comments"})
        output = uncounted("threads", world={"offline": "graphql"})
        check_true("uncounted-lists-the-comments", link(10) in output["summary"], output)
        # Posted or lost cannot be told without the count from before.
        output = uncounted("no-count-before", before="", world={"comments": settled}, found=1, unthreaded=1)
        check_true("uncounted-names-the-loose", "reported 1 outside the threads" in output["summary"], output)
        # The list step gave no head: the event's, else the pull request's.
        uncounted("event-head", world={"offline": "graphql"}, head="", event="e" * 40, at="e")
        uncounted("asked-head", world={"offline": "graphql"}, head="", at="p")
        put(headless=True)
        rc, conclusion, _, _, said = report(4, head="")
        check("no-head-says-so", (rc != 0, conclusion, "::error::Could not read the pull request's head" in said), (True, None, True))
        put(offline="graphql")
        rc, said = run("Resolve fixed findings", RESOLVED=json.dumps({"resolved": []}))
        check("resolve-without-threads-says-so", (rc, "::warning::Could not read the review threads" in said), (0, True))
        # Only the first step failed: nothing open, and still no green.
        # So is a review that failed; one that succeeded with no answer was
        # skipped on purpose.
        for name, words, more in (
                ("no-list", "ran without the list", {"before": "", "head": "", "event": "e" * 40, "reviewed": "false"}),
                ("failed", "failed or was cancelled", {"before": 4, "answer": "", "result": "failure", "reviewed": "false"}),
                ("cancelled", "failed or was cancelled", {"before": 4, "answer": "", "result": "cancelled", "reviewed": "false"})):
            put(comments=settled)
            rc, conclusion, mark, output, _ = report(**more)
            check("unfinished-is-red %s" % name,
                  (rc, conclusion, mark, pr_context.review_unfinished(now()["check"]), words in output["summary"],
                   "could not be counted" in output["title"] + output["summary"], now()["status"]["state"]),
                  (0, "failure", "not-reviewed", True, True, False, "failure"))
        put(comments=settled)
        check("skipped-is-green", report(4, answer="", reviewed="false")[1:3], ("success", "not-reviewed"))
        put(offline="graphql")
        # The threads unread, the comments are counted all the same: what
        # this run posts is not taken for lost.
        os.unlink(env["GITHUB_OUTPUT"])
        rc, said = run("List open findings")
        with open(env["GITHUB_OUTPUT"]) as fh:
            check("counted-without-the-threads", (rc != 0, "comment_findings=4" in fh.read()), (True, True))
        put(down=True, threads=[thread])
        rc, said = run("List open findings")
        with open(os.path.join(tmp, ".claude-review", "open-findings.json")) as fh:
            check("unreadable-comments-leave-the-threads", (rc, [f["thread_id"] for f in json.load(fh)["findings"]]), (0, ["T1"]))

sys.exit(finish())
