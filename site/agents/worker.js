// sclaude.dev for AI agents: a Cloudflare Worker in front of the static site
// (GitHub Pages). It changes nothing a browser sees: a request it does not
// answer itself goes to the site as it came.
//
// - A page asked for with `Accept: text/markdown` preferred over HTML gets its
//   Markdown twin (a material's `.md`, the help guide, llms.txt for the main
//   page); every such page the site answers says `Vary: Accept`.
// - /mcp is an MCP server (Streamable HTTP, stateless, JSON answers) with the
//   tools search, fetch, list_materials and ask; /mcp/server-card and
//   /.well-known/mcp/server-card.json are its Server Card, and
//   /.well-known/ai-catalog.json the AI Catalog that names it.
// - /ask is NLWeb (spec v0.55, the conversational_search answer).
// - /.well-known/agents.json and /openapi.json describe /ask for agents.json.
//
// What it searches is docs/agents/index.json, written by site/build.py
// (agents_index). The discovery documents are served from here, not from
// docs/, so that none of them is published before the endpoints it names.

const SITE = "https://sclaude.dev";
const VERSION = "1.0.1";
const PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26"];
const NLWEB = "0.55";
const TTL = 300_000; // ms an index fetched from the site is kept
const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, OPTIONS",
  "access-control-allow-headers": "content-type, accept, mcp-protocol-version, mcp-session-id",
  "access-control-expose-headers": "mcp-protocol-version",
};

// --- the site's data -----------------------------------------------------

let cached = null;

async function index(origin) {
  if (cached && Date.now() - cached.at < TTL) return cached.data;
  const res = await origin(new Request(`${SITE}/agents/index.json`));
  if (!res.ok) throw new Error(`the site's index answered ${res.status}`);
  cached = { at: Date.now(), data: await res.json() };
  return cached.data;
}

const STOP = new Set(("a an and are as at be by can do does for from how i in is it of on or " +
  "the to what when where which who why with you your").split(" "));

function words(text) {
  return (text.toLowerCase().match(/[\p{L}\p{N}][\p{L}\p{N}.+#-]*/gu) || [])
    .map((w) => w.replace(/[.-]+$/, ""))
    .filter((w) => w.length > 1 && !STOP.has(w));
}

// A term finds itself and, when it is a plural, its singular: "queries" also
// finds "query", "cases" "case", "fixes" "fix". The term is always one of the
// forms, so a guess at the singular can only add. Each form matches at the
// start of a word: a short one (an abbreviation such as "ai") only as the
// whole word or its plural, so it is not found in "again"; a longer one as a
// stem, so "deploy" finds "deployment" too.
function forms(term) {
  const out = new Set([term]);
  if (term.length > 3) {
    if (/[^s]s$/.test(term)) out.add(term.slice(0, -1));
    if (/(x|ch|sh|ss)es$/.test(term)) out.add(term.slice(0, -2));
    if (/ies$/.test(term)) out.add(term.slice(0, -3) + "y");
  }
  return [...out];
}

function pattern(term) {
  const alt = forms(term).map((f) => {
    const t = f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return f.length < 4 ? `${t}(?:e?s)?(?![\\p{L}\\p{N}])` : t;
  });
  return new RegExp(`(?<![\\p{L}\\p{N}])(?:${alt.join("|")})`, "giu");
}

// How often a term occurs, counted to the most a text may score for it.
function count(hay, re) {
  re.lastIndex = 0;
  let n = 0;
  while (n < 10 && re.exec(hay)) n++;
  return n;
}

// Materials and help entries as one list (the build writes both whole),
// made once for each index fetched.
const lists = new WeakMap();
function items(data) {
  if (!lists.has(data)) {
    lists.set(data, [...data.materials.map((m) => ({ ...m, kind: "material" })),
      ...data.help.map((h) => ({ ...h, kind: "help" }))]);
  }
  return lists.get(data);
}

function plain(md) {
  return md.replace(/\*\*|`|\*/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
}

function snippet(text, res) {
  const body = plain(text).replace(/\s+/g, " ");
  const at = Math.min(...res.map((re) => body.search(re)).filter((i) => i !== -1), Infinity);
  const start = at === Infinity ? 0 : Math.max(0, at - 80);
  const end = start + 280;
  return (start ? "…" : "") + body.slice(start, end).trim() + (end < body.length ? "…" : "");
}

export function search(data, query, limit = 5) {
  const terms = [...new Set(words(query))];
  if (!terms.length) return [];
  const res = terms.map(pattern);
  const phrase = query.toLowerCase().trim();
  const scored = items(data).map((it) => {
    const title = it.title.toLowerCase(), desc = (it.description || "").toLowerCase();
    let score = 0, hits = 0;
    for (const re of res) {
      const n = count(it.text, re), inTitle = count(title, re) > 0, inDesc = count(desc, re) > 0;
      if (n || inTitle || inDesc) hits++;
      score += (inTitle ? 8 : 0) + (inDesc ? 4 : 0) + n;
    }
    if (phrase.length > 3 && (title.includes(phrase) || desc.includes(phrase))) score += 15;
    if (it.kind === "help" && it.code.toLowerCase() === phrase) score += 50;
    score *= hits / terms.length; // an item that has every word beats one that repeats a few
    return { it, score };
  });
  return scored.filter((s) => s.score > 0)
    .sort((a, b) => b.score - a.score || a.it.title.localeCompare(b.it.title))
    .slice(0, Math.max(1, Math.min(limit, 20)))
    .map(({ it, score }) => ({ ...it, score: Math.round(score * 10) / 10, snippet: snippet(it.text, res) }));
}

// A material by its slug or any form of its address (absolute or from the
// site's root; .html, .md, a trailing slash, a query or a fragment), a help
// entry by help:<code> or its address.
function find(data, id) {
  const key = String(id || "").trim();
  const help = key.match(/^help:(.+)$/) || key.match(/\/help(?:\/(?:index\.html)?)?#(.+)$/);
  if (help) return items(data).find((it) => it.kind === "help" && it.code === help[1]) || null;
  const slug = key.replace(/^https?:\/\/[^/]+/, "").replace(/[?#].*$/, "")
    .replace(/^\/?(?:materials\/)?/, "").replace(/(?:\.html|\.md|\/)$/, "");
  return items(data).find((it) => it.kind === "material" && it.id === slug) || null;
}

// --- Markdown for a page asked for as Markdown ---------------------------

// The twin of a page, or null: a material's .md, the help guide's source, and
// llms.txt (the site in Markdown) for the main page.
export function twin(path) {
  if (path === "/" || path === "/index.html") return "/llms.txt";
  if (path === "/help/" || path === "/help/index.html") return "/troubleshooting.md";
  const m = path.match(/^\/materials\/([a-z0-9-]+)(\.html)?$/);
  return m ? `/materials/${m[1]}.md` : null;
}

// The q an Accept header gives a type: that of its most specific range
// (RFC 9110, 12.5.1), 0 when none matches.
function quality(accept, type) {
  const [tm, ts] = type.split("/");
  let spec = 0, q = 0;
  for (const part of accept.split(",")) {
    const [range, ...params] = part.trim().toLowerCase().split(";");
    const [main, sub] = range.trim().split("/");
    const s = main === tm && sub === ts ? 3 : main === tm && sub === "*" ? 2 : main === "*" && sub === "*" ? 1 : 0;
    if (s > spec) {
      const p = params.map((x) => x.trim()).find((x) => x.startsWith("q="));
      spec = s;
      q = p ? parseFloat(p.slice(2)) || 0 : 1;
    }
  }
  return q;
}

// Markdown only when the client names it and likes it at least as much as
// HTML: a browser, which never names it, always gets the page.
export function wantsMarkdown(accept) {
  if (!accept || !/text\/markdown/i.test(accept)) return false;
  const md = quality(accept, "text/markdown");
  return md > 0 && md >= quality(accept, "text/html");
}

async function markdown(request, url, path, origin) {
  const res = await origin(new Request(`${SITE}${path}`, { method: request.method }));
  if (!res.ok) return null;
  const body = request.method === "HEAD" ? null : await res.text();
  const headers = {
    "content-type": "text/markdown; charset=utf-8",
    "vary": "Accept",
    "cache-control": "public, max-age=600",
    "content-location": path,
    "link": `<${SITE}${url.pathname}>; rel="canonical"`,
    ...CORS,
  };
  if (body !== null) headers["x-markdown-tokens"] = String(Math.ceil(body.length / 4));
  return new Response(body, { status: 200, headers });
}

// --- MCP ----------------------------------------------------------------

const TOOLS = [
  {
    name: "search",
    title: "Search SClaude's materials and help",
    description: "Search sclaude.dev: articles on bringing AI agents into a team's development (AI SDLC, " +
      "spec-driven development, AI code review, agent guardrails, token costs, DORA metrics, adoption plans) " +
      "and the help for messages the sclaude tool prints. Returns ids to pass to fetch.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "What to look for, in plain words or a message's code." },
        limit: { type: "integer", minimum: 1, maximum: 20, default: 5 },
      },
      required: ["query"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "fetch",
    title: "Read a material or a help entry",
    description: "The full text, as Markdown, of a material or a help entry: its id from search or " +
      "list_materials (a slug such as ai-sdlc, or help:<code>), or its sclaude.dev address.",
    inputSchema: {
      type: "object",
      properties: { id: { type: "string", description: "An id from search, or a page's address." } },
      required: ["id"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "list_materials",
    title: "List SClaude's materials",
    description: "Every material on sclaude.dev by group, with its id, title, description and date.",
    inputSchema: { type: "object", properties: {} },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
  {
    name: "ask",
    title: "Ask sclaude.dev (NLWeb)",
    description: "NLWeb's ask: a question in natural language, answered with schema.org items " +
      "(the same as POST /ask).",
    inputSchema: {
      type: "object",
      properties: {
        query: {
          type: "object", description: "The query object containing text and filters",
          properties: { text: { type: "string" }, site: { type: "string" }, itemType: { type: "string" } },
          required: ["text"],
        },
        context: { type: "object", description: "Semantic context including conversation history" },
        prefer: { type: "object", description: "Response preferences (streaming, formatting, mode)" },
        meta: { type: "object", description: "Protocol metadata, version, and session context" },
      },
      required: ["query"],
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
];

const INSTRUCTIONS = "sclaude.dev is the site of SClaude, an open-source AI SDLC for teams on Claude Code. " +
  "Use search to find a material or a help entry, then fetch to read it; cite the url each result gives.";

function textResult(value, structured) {
  const out = { content: [{ type: "text", text: typeof value === "string" ? value : JSON.stringify(value) }] };
  if (structured) out.structuredContent = structured;
  return out;
}

async function callTool(name, args, origin) {
  if (!TOOLS.some((t) => t.name === name)) return null;
  const data = await index(origin);
  if (name === "search") {
    const query = String(args.query || "").trim();
    if (!query) return { ...textResult("The query is empty."), isError: true };
    const found = search(data, query, Number(args.limit) || 5);
    // The shape OpenAI's connectors read from a search tool: results of id, title, url.
    const results = found.map((r) => ({ id: r.id, title: r.title, url: r.url, text: r.snippet }));
    return textResult({ results }, { results });
  }
  if (name === "fetch") {
    const it = find(data, args.id);
    if (!it) return { ...textResult(`Nothing on sclaude.dev has the id ${JSON.stringify(args.id)}; search first.`), isError: true };
    const doc = {
      id: it.id, title: it.title, text: it.text, url: it.url,
      metadata: it.kind === "material"
        ? { group: it.group, published: it.published, updated: it.updated, markdown: it.markdown }
        : { code: it.code },
    };
    return textResult(doc, doc);
  }
  if (name === "list_materials") {
    const materials = data.materials.map(({ id, title, description, group, url, updated }) =>
      ({ id, title, description, group, url, updated }));
    return textResult({ materials }, { materials });
  }
  if (name === "ask") {
    const answer = nlweb(data, args || {});
    return textResult(answer, answer);
  }
  return null;
}

function ok(id, result) {
  return { jsonrpc: "2.0", id, result };
}

function rpcError(id, code, message) {
  return { jsonrpc: "2.0", id: id ?? null, error: { code, message } };
}

async function rpc(msg, origin) {
  if (!msg || msg.jsonrpc !== "2.0" || typeof msg.method !== "string") {
    return rpcError(msg && msg.id, -32600, "Invalid Request");
  }
  const notification = !("id" in msg);
  if (notification) return null; // notifications/initialized and the like: nothing to answer
  const { id, method } = msg;
  const params = msg.params && typeof msg.params === "object" ? msg.params : {};
  switch (method) {
    case "initialize":
      return ok(id, {
        protocolVersion: PROTOCOLS.includes(params.protocolVersion) ? params.protocolVersion : PROTOCOLS[0],
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "sclaude.dev", title: "SClaude", version: VERSION, websiteUrl: SITE },
        instructions: INSTRUCTIONS,
      });
    case "ping":
      return ok(id, {});
    case "tools/list":
      return ok(id, { tools: TOOLS });
    case "tools/call": {
      try {
        const result = await callTool(params.name, params.arguments || {}, origin);
        if (!result) return rpcError(id, -32602, `Unknown tool: ${params.name}`);
        return ok(id, result);
      } catch (e) {
        return ok(id, { ...textResult(`The site could not be read: ${e.message}`), isError: true });
      }
    }
    case "resources/list":
      return ok(id, { resources: [] });
    case "prompts/list":
      return ok(id, { prompts: [] });
    default:
      return rpcError(id, -32601, `Method not found: ${method}`);
  }
}

function json(value, status = 200, extra = {}) {
  return new Response(value === null ? null : JSON.stringify(value), {
    status,
    headers: { ...(value === null ? {} : { "content-type": "application/json" }), ...CORS, ...extra },
  });
}

async function mcp(request, origin) {
  if (request.method !== "POST") {
    // No server-sent stream to open: every answer comes back on its POST.
    return json(rpcError(null, -32000, "Method not allowed: POST JSON-RPC messages to this address."), 405, { allow: "POST, OPTIONS" });
  }
  const asked = request.headers.get("mcp-protocol-version");
  if (asked && !PROTOCOLS.includes(asked)) {
    return json(rpcError(null, -32000, `Unsupported MCP-Protocol-Version: ${asked}`), 400);
  }
  let body;
  try {
    body = await request.json();
  } catch {
    return json(rpcError(null, -32700, "Parse error"), 400);
  }
  if (Array.isArray(body) && !body.length) return json(rpcError(null, -32600, "Invalid Request"), 400);
  const answers = (await Promise.all([body].flat().map((m) => rpc(m, origin)))).filter(Boolean);
  // The header says the version the session runs on: the one initialize settled, else the one asked.
  const settled = answers.map((a) => a.result && a.result.protocolVersion).find(Boolean);
  const version = { "mcp-protocol-version": settled || asked || PROTOCOLS[0] };
  if (!answers.length) return json(null, 202, version);
  return json(Array.isArray(body) ? answers : answers[0], 200, version);
}

// --- NLWeb --------------------------------------------------------------

function failure(code, message) {
  return { _meta: { response_type: "failure", version: NLWEB }, error: { code, message } };
}

function nlwebItem(r) {
  if (r.kind === "help") {
    return { "@type": "HowTo", "@context": "https://schema.org", name: r.title, url: r.url,
      description: r.snippet, score: r.score };
  }
  return { "@type": "TechArticle", "@context": "https://schema.org", name: r.title, url: r.url,
    description: r.description, datePublished: r.published, dateModified: r.updated,
    encodingFormat: "text/html", associatedMedia: { "@type": "MediaObject", contentUrl: r.markdown, encodingFormat: "text/markdown" },
    about: r.group, snippet: r.snippet, score: r.score };
}

export function nlweb(data, req) {
  const query = req.query;
  const text = typeof query === "string" ? query : query && typeof query.text === "string" ? query.text : "";
  if (!text.trim()) {
    return failure("INVALID_QUERY", "query.text is required.");
  }
  const format = (req.prefer && req.prefer.response_format) || "conversational_search";
  if (format !== "conversational_search") {
    return failure("UNSUPPORTED_FORMAT", "Only conversational_search is answered.");
  }
  const found = search(data, text, 8);
  if (!found.length) {
    return failure("NO_RESULTS", "Nothing on sclaude.dev matches.");
  }
  return { _meta: { response_type: "answer", response_format: "conversational_search", version: NLWEB },
    results: found.map(nlwebItem) };
}

async function ask(request, url, origin) {
  let req;
  if (request.method === "GET") {
    req = { query: { text: url.searchParams.get("query") || url.searchParams.get("q") || "" } };
  } else if (request.method === "POST") {
    try {
      req = await request.json();
    } catch {
      return json(failure("INVALID_QUERY", "The body is not JSON."), 400);
    }
  } else {
    return json(null, 405, { allow: "GET, POST, OPTIONS" });
  }
  // Streaming is not offered: whatever prefer.streaming says, the whole answer comes at once, as JSON.
  try {
    return json(nlweb(await index(origin), req || {}));
  } catch (e) {
    return json(failure("INTERNAL_ERROR", e.message), 500);
  }
}

// --- discovery documents -------------------------------------------------

export function serverCard() {
  return {
    $schema: "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
    // Name, version, description and icons are the MCP Registry entry's, server.json
    // beside this file; tests/agents.py compares them.
    name: "dev.sclaude/sclaude",
    version: VERSION,
    title: "SClaude",
    description: "Search and read SClaude's open playbook for an AI SDLC, and the help for sclaude's messages.",
    websiteUrl: SITE,
    repository: { url: "https://github.com/personalautomation/SClaude", source: "github", subfolder: "site/agents" },
    icons: [
      { src: `${SITE}/media/brand/favicon.svg`, mimeType: "image/svg+xml", sizes: ["any"] },
      { src: `${SITE}/media/brand/apple-touch-icon.png`, mimeType: "image/png", sizes: ["180x180"] },
    ],
    remotes: [{ type: "streamable-http", url: `${SITE}/mcp`, supportedProtocolVersions: PROTOCOLS }],
  };
}

export function aiCatalog() {
  return {
    specVersion: "1.0",
    entries: [{ identifier: "urn:air:sclaude.dev:mcp:sclaude", type: "application/mcp-server-card+json", url: `${SITE}/mcp/server-card` }],
  };
}

export function openapi() {
  return {
    openapi: "3.1.0",
    info: { title: "sclaude.dev for agents", version: VERSION,
      description: "Ask sclaude.dev in natural language (NLWeb), or read any page as Markdown." },
    servers: [{ url: SITE }],
    paths: {
      "/ask": {
        post: {
          operationId: "ask", summary: "Ask sclaude.dev a question (NLWeb v0.55)",
          requestBody: { required: true, content: { "application/json": { schema: {
            type: "object", required: ["query"],
            properties: { query: { type: "object", required: ["text"], properties: { text: { type: "string" } } },
              prefer: { type: "object" }, meta: { type: "object" } },
          } } } },
          responses: { 200: { description: "An NLWeb answer or failure", content: { "application/json": { schema: { type: "object" } } } } },
        },
        get: {
          operationId: "askGet", summary: "The same question as a query parameter",
          parameters: [{ name: "query", in: "query", required: true, schema: { type: "string" } }],
          responses: { 200: { description: "An NLWeb answer or failure", content: { "application/json": { schema: { type: "object" } } } } },
        },
      },
      "/materials/{slug}.md": {
        get: {
          operationId: "material", summary: "A material as Markdown",
          parameters: [{ name: "slug", in: "path", required: true, schema: { type: "string" } }],
          responses: { 200: { description: "The material", content: { "text/markdown": { schema: { type: "string" } } } } },
        },
      },
    },
  };
}

export function agentsJson() {
  return {
    agentsJson: "0.1.0",
    info: { title: "sclaude.dev", version: VERSION,
      description: "Find and read sclaude.dev's materials on an AI SDLC for teams on coding agents." },
    sources: [{ id: "sclaude", path: `${SITE}/openapi.json`, description: "sclaude.dev's endpoints for agents." }],
    overrides: [],
    flows: [
      {
        id: "find_and_read", title: "Find and read a material",
        description: "Ask a question, then read the best material's Markdown.",
        actions: [{ id: "ask_action", sourceId: "sclaude", operationId: "ask" },
          { id: "read_action", sourceId: "sclaude", operationId: "material" }],
        links: [{ origin: { actionId: "find_and_read", fieldPath: "requestBody.query.text" },
          target: { actionId: "ask_action", fieldPath: "requestBody.query.text" } }],
        fields: {
          parameters: [], requestBody: { type: "object", properties: { query: { type: "object", properties: { text: { type: "string", description: "The question." } } } } },
          responses: { success: { type: "object", description: "The NLWeb answer: results with url and associatedMedia.contentUrl (the Markdown)." } },
        },
      },
    ],
  };
}

const DOCUMENTS = {
  "/mcp/server-card": [serverCard, "application/mcp-server-card+json"],
  "/.well-known/mcp/server-card.json": [serverCard, "application/mcp-server-card+json"],
  "/.well-known/ai-catalog.json": [aiCatalog, "application/ai-catalog+json"],
  "/.well-known/agents.json": [agentsJson, "application/json"],
  "/openapi.json": [openapi, "application/json"],
};

// --- the entry ------------------------------------------------------------

// `origin` is how the site itself is fetched: the global fetch in the Worker
// (a request to its own zone goes to GitHub Pages, not back to the Worker), a
// stub in tests.
export async function handle(request, origin = fetch) {
  const url = new URL(request.url);
  const path = url.pathname;
  if (request.method === "OPTIONS" && (path === "/mcp" || path === "/ask" || path in DOCUMENTS)) {
    return new Response(null, { status: 204, headers: { ...CORS, "access-control-max-age": "86400" } });
  }
  if (path === "/mcp") return mcp(request, origin);
  if (path === "/ask") return ask(request, url, origin);
  if (path in DOCUMENTS && (request.method === "GET" || request.method === "HEAD")) {
    const [make, type] = DOCUMENTS[path];
    return new Response(request.method === "HEAD" ? null : JSON.stringify(make(), null, 1), {
      headers: { "content-type": type, "cache-control": "public, max-age=3600", ...CORS },
    });
  }
  const md = twin(path);
  if (md && (request.method === "GET" || request.method === "HEAD") && wantsMarkdown(request.headers.get("accept"))) {
    const answer = await markdown(request, url, md, origin);
    if (answer) return answer;
  }
  const res = await origin(request);
  if (!md || !(res.ok || res.status === 304)) return res; // a 304 keeps the Vary its 200 had
  // The page as GitHub answered it, with a cache told that Accept matters and
  // the Markdown twin named, for a client that reads headers.
  const out = new Response(res.body, res);
  out.headers.append("vary", "Accept");
  out.headers.append("link", `<${SITE}${md}>; rel="alternate"; type="text/markdown"`);
  out.headers.append("link", `<${SITE}/ask>; rel="nlweb"`);
  return out;
}

export default {
  fetch: (request) => handle(request),
};
