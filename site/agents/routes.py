#!/usr/bin/env python3
"""The agents Worker's routes on sclaude.dev, each failing open.

    python3 site/agents/routes.py     make the zone's routes for the Worker
                                      exactly ROUTES (CLOUDFLARE_API_TOKEN:
                                      Zone · Workers Routes · Edit)

They live here, not in wrangler.toml: `wrangler deploy` rewrites the routes
it is given and sets each to fail closed, so past the free plan's daily
requests the pages would be refused instead of served from GitHub.
"""
import json
import os
import sys
import urllib.request

ZONE = "387d135a1a70700af3b517ad7310a89e"  # sclaude.dev
SCRIPT = "sclaude-agents"
# Only the addresses worker.js answers or changes: the pages with a Markdown
# twin, /mcp, /ask, the discovery documents. A pattern takes "*" only at its
# end; one without matches the path exactly.
ROUTES = [
    "sclaude.dev/",
    "sclaude.dev/index.html",
    "sclaude.dev/help/",
    "sclaude.dev/help/index.html",
    "sclaude.dev/materials/*",
    "sclaude.dev/mcp*",
    "sclaude.dev/ask*",
    "sclaude.dev/.well-known/*",
    "sclaude.dev/openapi.json",
]
API = f"https://api.cloudflare.com/client/v4/zones/{ZONE}/workers/routes"


def call(method, url, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as res:
        return json.load(res)["result"]


def main():
    have = {r["pattern"]: r for r in call("GET", API) if r.get("script") == SCRIPT}
    for pattern in ROUTES:
        body = {"pattern": pattern, "script": SCRIPT, "request_limit_fail_open": True}
        r = have.pop(pattern, None)
        if r is None:
            call("POST", API, body)
            print("added", pattern)
        elif not r.get("request_limit_fail_open"):
            call("PUT", f"{API}/{r['id']}", body)
            print("fail open", pattern)
    for pattern, r in have.items():
        call("DELETE", f"{API}/{r['id']}")
        print("removed", pattern)
    print("routes: %d, all failing open" % len(ROUTES))


if __name__ == "__main__":
    sys.exit(main())
