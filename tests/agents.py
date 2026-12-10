#!/usr/bin/env python3
"""site/agents/worker.js, the Worker that serves sclaude.dev to AI agents, run
under node against the built docs/ as its origin: a browser gets the page
untouched, an agent asking for Markdown gets the twin, /mcp answers MCP,
/ask answers NLWeb, and the discovery documents name the endpoints."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402
if not benchlib.SITE_HERE:
    print("agents: skipped — the site is not checked out here")
    sys.exit(0)
WORKER = os.path.join(ROOT, "site", "agents", "worker.js")
DOCS = os.path.join(ROOT, "docs")

SCRIPT = r"""
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
const [worker, docs] = process.argv.slice(2);
const W = await import(pathToFileURL(worker).href);
const asked = [];
// The origin: GitHub Pages, played by the files of docs/.
async function origin(req) {
  const url = new URL(req.url);
  asked.push(url.pathname);
  let path = url.pathname.endsWith("/") ? url.pathname + "index.html" : url.pathname;
  try {
    const body = await readFile(docs + path);
    const type = path.endsWith(".html") ? "text/html; charset=utf-8" : path.endsWith(".md") ? "text/markdown" : "application/octet-stream";
    return new Response(req.method === "HEAD" ? null : body, { headers: { "content-type": type } });
  } catch { return new Response("not found", { status: 404 }); }
}
const out = {};
const go = (path, init = {}) => W.handle(new Request("https://sclaude.dev" + path, init), origin);
const rpc = async (body, headers = {}) => {
  const r = await go("/mcp", { method: "POST", body: JSON.stringify(body), headers: { "content-type": "application/json", accept: "application/json, text/event-stream", ...headers } });
  return { status: r.status, version: r.headers.get("mcp-protocol-version"), body: r.status === 202 ? null : await r.json() };
};
const BROWSER = "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8";
let r = await go("/materials/ai-sdlc.html", { headers: { accept: BROWSER } });
out.browser = { type: r.headers.get("content-type"), vary: r.headers.get("vary"), link: r.headers.get("link"), body: (await r.text()).slice(0, 15) };
r = await go("/materials/ai-sdlc.html", { headers: { accept: "text/markdown, text/html;q=0.9" } });
out.md = { status: r.status, type: r.headers.get("content-type"), vary: r.headers.get("vary"), tokens: r.headers.get("x-markdown-tokens"), body: (await r.text()).slice(0, 40) };
r = await go("/", { headers: { accept: "text/markdown" } });
out.home = (await r.text()).slice(0, 9);
r = await go("/help/", { headers: { accept: "text/markdown" } });
out.help = { type: r.headers.get("content-type"), body: (await r.text()).slice(0, 2) };
r = await go("/materials/no-such-page.html", { headers: { accept: "text/markdown" } });
out.missing = r.status;
r = await go("/materials/no-such-page.html");
out.missingPage = { status: r.status, link: r.headers.get("link") };
r = await go("/pages.css", { headers: { accept: "text/markdown" } });
out.css = { vary: r.headers.get("vary"), type: r.headers.get("content-type") };
out.accepts = ["text/markdown", "text/markdown;q=0.5, text/html", "text/html, text/markdown", "*/*", BROWSER, "text/markdown;q=0", "text/*, text/markdown;q=0.1"].map(W.wantsMarkdown);
out.init = await rpc({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } } });
out.initialized = await rpc({ jsonrpc: "2.0", method: "notifications/initialized" });
out.tools = await rpc({ jsonrpc: "2.0", id: 2, method: "tools/list" }, { "mcp-protocol-version": "2025-06-18" });
out.search = await rpc({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "search", arguments: { query: "spec-driven development" } } });
out.searchHelp = await rpc({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "search", arguments: { query: "linger" } } });
out.fetch = await rpc({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "fetch", arguments: { id: "https://sclaude.dev/materials/ai-sdlc.html" } } });
out.fetchHelp = await rpc({ jsonrpc: "2.0", id: 6, method: "tools/call", params: { name: "fetch", arguments: { id: "help:linger" } } });
out.fetchNone = await rpc({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name: "fetch", arguments: { id: "nope" } } });
out.list = await rpc({ jsonrpc: "2.0", id: 8, method: "tools/call", params: { name: "list_materials", arguments: {} } });
out.askTool = await rpc({ jsonrpc: "2.0", id: 9, method: "tools/call", params: { name: "ask", arguments: { query: { text: "DORA metrics" } } } });
out.nullParams = await rpc({ jsonrpc: "2.0", id: 12, method: "initialize", params: null });
out.batch = await rpc([{ jsonrpc: "2.0", id: 13, method: "ping" }, { jsonrpc: "2.0", id: 14, method: "tools/call", params: null }]);
out.unknownTool = await rpc({ jsonrpc: "2.0", id: 15, method: "tools/call", params: { name: "nope", arguments: {} } });
out.fetchAnchor = await rpc({ jsonrpc: "2.0", id: 16, method: "tools/call", params: { name: "fetch", arguments: { id: "https://sclaude.dev/materials/ai-sdlc.html#the-cycle" } } });
const fake = (text) => ({ materials: [{ id: "m", title: "T", description: "", text }], help: [] });
out.words = {
  aiInAgain: W.search(fake("again and again"), "ai").length,
  stem: W.search(fake("the deployment went out"), "deploy").length,
  plural: ["worktrees", "processes", "queries", "fixes", "docs", "cases", "uses", "phases"].map((q) => W.search(fake("a worktree, one process, a query, a fix, the doc, a case, its use, a phase"), q).length),
  asTyped: ["queries", "cases", "releases", "entries"].map((q) => W.search(fake("the queries, use cases, releases and entries"), q).length),
};
out.fetchForms = [];
for (const id of ["/materials/ai-sdlc.html", "https://sclaude.dev/materials/ai-sdlc/", "ai-sdlc", "ai-sdlc.md", "ai-sdlc#the-cycle", "ai-sdlc?ref=x", "/help#linger", "https://sclaude.dev/help/index.html#linger", "/materials/nope.html"]) {
  const a = await rpc({ jsonrpc: "2.0", id: 20, method: "tools/call", params: { name: "fetch", arguments: { id } } });
  out.fetchForms.push(a.body.result.structuredContent ? a.body.result.structuredContent.id : null);
}
out.emptyBatch = await rpc([]);
out.snippets = W.search(JSON.parse(await readFile(docs + "/agents/index.json", "utf8")), "linger", 1).map((x) => x.snippet);
out.unknown = await rpc({ jsonrpc: "2.0", id: 10, method: "nope" });
out.badVersion = await rpc({ jsonrpc: "2.0", id: 11, method: "ping" }, { "mcp-protocol-version": "1999-01-01" });
out.get = (await go("/mcp")).status;
r = await go("/ask", { method: "POST", body: JSON.stringify({ query: { text: "AI code review in a team" }, meta: { version: "0.55" } }), headers: { "content-type": "application/json" } });
out.ask = await r.json();
out.askEmpty = await (await go("/ask?query=")).json();
out.askNone = await (await go("/ask?query=zzzzqqq")).json();
for (const p of ["/.well-known/ai-catalog.json", "/mcp/server-card", "/.well-known/mcp/server-card.json", "/.well-known/agents.json", "/openapi.json"]) {
  r = await go(p);
  out[p] = { type: r.headers.get("content-type"), cors: r.headers.get("access-control-allow-origin"), body: await r.json() };
}
out.preflight = (await go("/mcp", { method: "OPTIONS" })).status;
out.indexFetches = asked.filter((p) => p === "/agents/index.json").length;
console.log(JSON.stringify(out));
"""

from tally import check_true, finish  # noqa: E402


def main():
    if not shutil.which("node"):
        print("SKIP: node is not installed")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, "run.mjs")
        with open(script, "w") as f:
            f.write(SCRIPT)
        # As .mjs: a node older than 22 reads a .js file with `export` as CommonJS.
        worker = os.path.join(tmp, "worker.mjs")
        shutil.copy(WORKER, worker)
        run = subprocess.run(["node", script, worker, DOCS], capture_output=True, text=True, timeout=60)
    if run.returncode:
        print(run.stdout + run.stderr)
        return 1
    o = json.loads(run.stdout)

    check_true(f"a browser gets the page: {o['browser']}",
               o["browser"]["type"].startswith("text/html") and o["browser"]["body"].lower() == "<!doctype html>")
    check_true("the page says Vary: Accept", o["browser"]["vary"] == "Accept")
    check_true(f"the page's Link names the twin and NLWeb: {o['browser']['link']}",
               'rel="alternate"; type="text/markdown"' in o["browser"]["link"] and 'rel="nlweb"' in o["browser"]["link"])
    check_true(f"Markdown asked for, the twin comes: {o['md']}",
               o["md"]["status"] == 200 and o["md"]["type"].startswith("text/markdown")
               and o["md"]["body"].startswith("# AI SDLC") and o["md"]["vary"] == "Accept" and int(o["md"]["tokens"]) > 100)
    check_true(f"the main page as Markdown is llms.txt: {o['home']!r}", o["home"] == "# SClaude")
    check_true(f"the help as Markdown: {o['help']}", o["help"]["type"].startswith("text/markdown") and o["help"]["body"] == "# ")
    check_true("a page with no twin still gets the site's answer", o["missing"] == 404)
    check_true("a 404 names no twin", o["missingPage"]["status"] == 404 and o["missingPage"]["link"] is None)
    check_true("a file that has no twin is passed untouched", o["css"]["vary"] is None)
    check_true(f"Accept negotiation: {o['accepts']}", o["accepts"] == [True, False, True, False, False, False, False])

    init = o["init"]["body"]["result"]
    check_true(f"initialize: {init}", init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"])
    check_true("a notification is accepted with 202", o["initialized"]["status"] == 202)
    names = [t["name"] for t in o["tools"]["body"]["result"]["tools"]]
    check_true(f"tools: {names}", names == ["search", "fetch", "list_materials", "ask"])
    res = o["search"]["body"]["result"]["structuredContent"]["results"]
    check_true(f"search ranks the material first: {res[:2]}", res and res[0]["id"] == "spec-driven-development")
    check_true("the text content is the same results", json.loads(o["search"]["body"]["result"]["content"][0]["text"])["results"] == res)
    check_true("search finds a help entry by its code", o["searchHelp"]["body"]["result"]["structuredContent"]["results"][0]["id"] == "help:linger")
    doc = o["fetch"]["body"]["result"]["structuredContent"]
    check_true(f"fetch by address: {doc['id']}",
               doc["id"] == "ai-sdlc" and doc["text"].startswith("# AI SDLC") and doc["url"].endswith("/materials/ai-sdlc.html"))
    check_true("fetch a help entry", o["fetchHelp"]["body"]["result"]["structuredContent"]["url"].endswith("/help/#linger"))
    check_true("fetch of an unknown id is a tool error", o["fetchNone"]["body"]["result"].get("isError") is True)
    check_true("list_materials lists the materials", len(o["list"]["body"]["result"]["structuredContent"]["materials"]) >= 20)
    check_true("the ask tool answers NLWeb", o["askTool"]["body"]["result"]["structuredContent"]["_meta"]["response_type"] == "answer")
    check_true("an unknown method is -32601", o["unknown"]["body"]["error"]["code"] == -32601)
    check_true("params: null is taken as none", o["nullParams"]["body"]["result"]["protocolVersion"] == "2025-11-25")
    check_true("a batch answers every message", [a["id"] for a in o["batch"]["body"]] == [13, 14])
    check_true("an unknown tool is -32602", o["unknownTool"]["body"]["error"]["code"] == -32602)
    check_true("fetch takes an address with a fragment", o["fetchAnchor"]["body"]["result"]["structuredContent"]["id"] == "ai-sdlc")
    check_true("the header says the version initialize settled", o["init"]["version"] == "2025-06-18")
    check_true(f"a whole entry's snippet is not marked cut: {o['snippets'][-1:]}", o["snippets"] and not o["snippets"][0].endswith("…"))
    check_true(f"word matching: {o['words']}", o["words"] == {"aiInAgain": 0, "stem": 1, "plural": [1] * 8, "asTyped": [1] * 4})
    check_true(f"fetch by address: {o['fetchForms']}", o["fetchForms"] == ["ai-sdlc"] * 6 + ["help:linger", "help:linger", None])
    check_true("an empty batch is Invalid Request", o["emptyBatch"]["status"] == 400 and o["emptyBatch"]["body"]["error"]["code"] == -32600)
    check_true("an unsupported MCP-Protocol-Version is refused", o["badVersion"]["status"] == 400)
    check_true("GET /mcp opens no stream", o["get"] == 405)

    ask = o["ask"]
    check_true(f"NLWeb _meta: {ask.get('_meta')}",
               ask["_meta"] == {"response_type": "answer", "response_format": "conversational_search", "version": "0.55"})
    check_true(f"NLWeb's first result: {ask['results'][0].get('url')}",
               ask["results"][0]["url"].endswith("/materials/ai-code-review.html")
               and ask["results"][0]["@type"] == "TechArticle")
    check_true("an empty question is INVALID_QUERY", o["askEmpty"]["error"]["code"] == "INVALID_QUERY")
    check_true("no match is NO_RESULTS", o["askNone"]["error"]["code"] == "NO_RESULTS")

    cat = o["/.well-known/ai-catalog.json"]
    check_true("the catalog's type and CORS", cat["type"] == "application/ai-catalog+json" and cat["cors"] == "*")
    card_url = cat["body"]["entries"][0]["url"]
    check_true(f"the catalog names the card: {card_url}", card_url == "https://sclaude.dev/mcp/server-card")
    card = o["/mcp/server-card"]["body"]
    check_true("both card addresses serve one card", card == o["/.well-known/mcp/server-card.json"]["body"])
    with open(os.path.join(ROOT, "site", "agents", "server.json")) as f:
        entry = json.load(f)
    check_true("the card repeats the registry entry (server.json)",
               all(card.get(k) == entry.get(k) for k in ("name", "version", "description", "title", "websiteUrl", "repository", "icons")))
    check_true("the card names /mcp",
               card["remotes"][0]["url"] == "https://sclaude.dev/mcp" and card["remotes"][0]["type"] == "streamable-http")
    check_true("the card's versions are the server's", init["protocolVersion"] in card["remotes"][0]["supportedProtocolVersions"])
    aj = o["/.well-known/agents.json"]["body"]
    ops = {a["operationId"] for f in aj["flows"] for a in f["actions"]}
    spec_ops = {op["operationId"] for p in o["/openapi.json"]["body"]["paths"].values() for op in p.values()}
    check_true(f"agents.json's actions are operations of openapi.json: {ops - spec_ops}",
               aj["sources"][0]["path"] == "https://sclaude.dev/openapi.json" and ops <= spec_ops)
    check_true("CORS preflight", o["preflight"] == 204)
    check_true(f"the index is fetched once and kept: {o['indexFetches']}", o["indexFetches"] == 1)

    # The routes in routes.py are the only requests that reach the
    # Worker: every address it answers needs one.
    import re
    sys.path.insert(0, os.path.join(ROOT, "site", "agents"))
    import routes as routes_py
    routes = [p[len("sclaude.dev"):] for p in routes_py.ROUTES]
    with open(os.path.join(ROOT, "site", "agents", "wrangler.toml")) as f:
        config = "\n".join(line for line in f if not line.lstrip().startswith("#"))
    check_true("wrangler.toml names no route: wrangler deploy would set it to fail closed",
               not re.search(r"^\s*(\[\[)?routes?\b", config, re.M))
    with open(WORKER) as f:
        answered = re.findall(r'^  "(/[^"]*)": \[', f.read(), re.M) + [
            "/mcp", "/ask", "/", "/index.html", "/help/", "/help/index.html", "/materials/ai-sdlc.html"]
    for path in answered:
        check_true(f"no route in routes.py takes {path}",
                   any(path.startswith(r[:-1]) if r.endswith("*") else path == r for r in routes))
    check_true("the Worker is not routed in front of every file", "sclaude.dev/*" not in routes)

    finish()


if __name__ == "__main__":
    sys.exit(main())
