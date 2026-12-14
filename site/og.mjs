#!/usr/bin/env node
// Share cards for the site's pages: one 1200×630 picture per material, one
// for the materials hub and one for the roadmap, in docs/media/og/. A link to
// a material posted on LinkedIn or in a chat then shows its own title, not
// the landing page's picture. site/build.py names a card in a page's
// og:image when the file is there; tests/site.py fails on a material
// without one.
//
//   node site/og.mjs            draw every card that is missing
//   node site/og.mjs --all      draw them all again (after a title or a length changed)
//
// Uses the global Playwright, the same one skills/sdemo/play.mjs uses.
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const OUT = path.join(ROOT, "docs", "media", "og");
const MARK = fs.readFileSync(path.join(ROOT, "docs", "media", "brand", "mark.svg"), "utf8");

function playwright() {
  try {
    const root = execFileSync("npm", ["root", "-g"], { encoding: "utf8" }).trim();
    return createRequire(path.join(root, "noop.js"))("playwright");
  } catch {
    console.error("error: no playwright — npm install -g playwright && playwright install chromium");
    process.exit(1);
  }
}

function header(file) {
  const m = fs.readFileSync(file, "utf8").match(/^\s*<!--(\{[\s\S]*?\})-->/);
  if (!m) throw new Error(`${file}: no JSON header`);
  return JSON.parse(m[1]);
}

const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");

function card({ kicker, title, foot, tone }) {
  const [glow, ink] = tone === "road" ? ["rgba(61,184,255,.30)", "#7FE3FF"] : ["rgba(255,140,90,.30)", "#FFC27A"];
  return `<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Source+Serif+4:opsz,wght@8..60,600&family=Inter:wght@500;600&display=swap" rel="stylesheet">
<style>
html,body{margin:0;width:1200px;height:630px;overflow:hidden}
body{background:#081321;color:#EEF1F6;font-family:Inter,sans-serif;position:relative}
body::before{content:"";position:absolute;inset:0;background:radial-gradient(760px 420px at 92% 0%,${glow},transparent 60%),radial-gradient(640px 380px at 0% 100%,rgba(99,102,241,.18),transparent 60%)}
body::after{content:"";position:absolute;inset:0;background-image:linear-gradient(#1F2A40 1px,transparent 1px),linear-gradient(90deg,#1F2A40 1px,transparent 1px);background-size:60px 60px;opacity:.35;-webkit-mask-image:linear-gradient(to bottom,#000,transparent 85%)}
main{position:relative;z-index:1;height:100%;box-sizing:border-box;padding:64px 76px 56px;display:flex;flex-direction:column}
.k{font:600 22px Inter;letter-spacing:.12em;text-transform:uppercase;color:${ink}}
h1{font:400 76px/1.04 "Instrument Serif",serif;letter-spacing:-.015em;margin:26px 0 auto;max-width:1020px}
.f{display:flex;align-items:center;justify-content:space-between;font:500 24px Inter;color:#9AA4B8}
.b{display:flex;align-items:center;gap:14px;font:600 34px "Source Serif 4",serif;color:#EEF1F6}
.b svg{width:50px;height:auto}.b i{font-style:normal;color:#00F0C8}
</style></head><body><main>
<div class="k">${esc(kicker)}</div><h1>${esc(title)}</h1>
<div class="f"><span class="b">${MARK}<span><i>S</i>Claude</span></span><span>${esc(foot)}</span></div>
</main></body></html>`;
}

const all = process.argv.includes("--all");
const jobs = [];
const dir = path.join(ROOT, "site", "materials");
for (const name of fs.readdirSync(dir).filter((n) => n.endsWith(".html")).sort()) {
  const h = header(path.join(dir, name));
  jobs.push({ slug: name.slice(0, -5), kicker: `Materials · ${h.group}`, title: h.title, foot: h.length || `${h.minutes} min read`, tone: "mat" });
}
jobs.push({ slug: "materials", kicker: "Materials", title: "How teams move to AI agents — written down", foot: "Guides and tools for engineering leaders", tone: "mat" });
jobs.push({ slug: "pilot-baseline", kicker: "Materials · Tool", title: "The pilot's baseline sheet: before, week 6, final", foot: "In the browser · Excel · CSV", tone: "mat" });
jobs.push({ slug: "team", kicker: "Our team", title: "The people who bring AI into your process", foot: "Outcome-based terms · certified team", tone: "road" });
jobs.push({ slug: "roadmap", kicker: "Your AI transformation roadmap", title: "From AI hype to a team that ships with agents", foot: "A 13-week pilot · built around your process", tone: "road" });

fs.mkdirSync(OUT, { recursive: true });
const todo = jobs.filter((j) => all || !fs.existsSync(path.join(OUT, `${j.slug}.jpg`)));
if (!todo.length) {
  console.log("every card is there (--all to draw them again)");
  process.exit(0);
}
const browser = await playwright().chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
for (const j of todo) {
  await page.setContent(card(j), { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  // A title too long for three lines gets a smaller size rather than a crop.
  await page.evaluate(() => {
    const h = document.querySelector("h1");
    let size = 76;
    while (h.scrollHeight > 3 * size * 1.06 && size > 48) h.style.fontSize = `${(size -= 4)}px`;
  });
  await page.screenshot({ path: path.join(OUT, `${j.slug}.jpg`), type: "jpeg", quality: 86 });
  console.log(`wrote docs/media/og/${j.slug}.jpg`);
}
await browser.close();
