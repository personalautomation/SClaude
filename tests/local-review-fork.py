#!/usr/bin/env python3
"""What the review's fork found against what reached the answer
(fork_findings and unaccounted in local_review.py).

The pass posts from the code-review skill's result, which the skill may
already have filtered; the fork's own last answer, in its transcript, holds
everything it found. A candidate that reached neither the answer nor a
thread is named, so a finding never leaves a review without a word."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "sclaude", "lib", "review")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from tally import check, finish  # noqa: E402

PROBE = r"""
import json, sys
sys.path.insert(0, %r)
import local_review as lr
tree, session = sys.argv[1], sys.argv[2]
fork = lr.fork_findings(tree, session)
found = [{"path": "a.ts", "line": 10}]
known = [{"path": "b.ts", "line": 5}, {"path": "c.ts", "line": "?"}]
print(json.dumps({"fork": fork, "missing": lr.unaccounted(fork or [], found, known)}))
""" % LIB


def probe(home, tree, session):
    out = subprocess.run([sys.executable, "-c", PROBE, tree, session], capture_output=True,
                         text=True, env=dict(os.environ, HOME=home), timeout=60)
    if out.returncode:
        sys.stderr.write(out.stderr)
        return None
    return json.loads(out.stdout)


def fork(home, tree, session, name, *texts):
    folder = os.path.join(home, ".claude", "projects", __import__("re").sub(r"[^A-Za-z0-9]", "-", tree),
                          session, "subagents")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".jsonl"), "w") as fh:
        fh.write("not json\n")
        for t in texts:
            fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}) + "\n")


with tempfile.TemporaryDirectory() as tmp:
    home, tree = os.path.join(tmp, "home"), os.path.join(tmp, "tree")
    os.makedirs(tree)

    got = probe(home, tree, "s0")
    check("no transcript: nothing claimed", got, {"fork": None, "missing": []})

    findings = [
        {"file": "a.ts", "line": 11, "summary": "posted", "severity": "important"},
        {"file": "b.ts", "line": 7, "summary": "a thread holds it", "severity": "nit"},
        {"file": "d.ts", "line": 3, "summary": "filtered out", "severity": "nit"},
        {"file": "a.ts", "line": 40, "summary": "far from the posted one", "severity": "pre_existing"},
    ]
    fork(home, tree, "s1", "agent-1", "working…", "Done.\n```json\n%s\n```\n" % json.dumps(findings))
    got = probe(home, tree, "s1")
    check("json answer: every candidate read", len(got["fork"]), 4)
    check("json answer: the ones neither posted nor threaded",
          [(p, n, v) for p, n, v in got["missing"]], [("d.ts", 3, "nit"), ("a.ts", 40, "pre_existing")])

    fork(home, tree, "s2", "agent-2",
         "### a.ts:10 — [important] posted\nwhy\n\n### e.ts:2 — [nit] left out\nwhy\n\nREVIEW: complete")
    got = probe(home, tree, "s2")
    check("heading answer: read too", [(p, n, v) for p, n, v in got["missing"]], [("e.ts", 2, "nit")])

    fork(home, tree, "s3", "agent-3", "Nothing found.")
    check("an answer without findings: nothing claimed", probe(home, tree, "s3"), {"fork": None, "missing": []})

finish()
