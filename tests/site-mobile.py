#!/usr/bin/env python3
"""The site on a phone, a tablet and a laptop: nothing wider than the screen, nothing cut at its edge.

Every page of docs/ (the decks and the process map too, not the decks'
sources) is opened in a headless Chromium at each of WIDTHS, and
fails when the page is wider than the screen — it then slides sideways — or
when an element reaches past the screen's edge outside anything that
scrolls, which is text cut by an `overflow:hidden` around it. The CSS causes
seen so far are listed in site/README.md, "What a review of a site change
checks".

It needs node and Playwright with its Chromium (installed globally, as for
the demos of /sdemo); without them it says so and passes.
"""
import functools
import glob
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import benchlib  # noqa: E402
if not benchlib.SITE_HERE:
    print("site-mobile: skipped — the site is not checked out here")
    sys.exit(0)
DOCS = os.path.join(ROOT, "docs")
WIDTHS = [320, 360, 412, 430, 768, 1024, 1440]

SCAN = r"""
import { createRequire } from "module";
const [root, base, widths, pages] = [process.argv[2], process.argv[3], JSON.parse(process.argv[4]), JSON.parse(process.argv[5])];
const { chromium } = createRequire(root + "/x.js")("playwright");
const browser = await chromium.launch();
const out = [];
await Promise.all(widths.map(async w => {
  const ctx = await browser.newContext({ viewport: { width: w, height: 800 }, isMobile: w < 1024, hasTouch: w < 1024, deviceScaleFactor: 1, reducedMotion: "reduce" });
  // Nothing leaves the machine: no visit counted by the site's analytics,
  // and every page, the decks too, carries its own fonts.
  await ctx.route("**/*", r => new URL(r.request().url()).hostname === "127.0.0.1" ? r.continue() : r.abort());
  const p = await ctx.newPage();
  p.setDefaultTimeout(20000);
  for (const path of pages) {
    await p.goto(base + path, { waitUntil: "load" });
    await p.evaluate(() => document.fonts.ready);
    await p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
    const found = await p.evaluate(() => {
      const vw = document.documentElement.clientWidth, sw = document.documentElement.scrollWidth, bad = [];
      const scrolls = el => { for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) if (/(auto|scroll)/.test(getComputedStyle(a).overflowX)) return true; return false; };
      const shown = el => { for (let a = el; a; a = a.parentElement) { const s = getComputedStyle(a); if (s.display === "none" || s.visibility === "hidden" || s.opacity === "0") return false; } return true; };
      const past = r => r.right > vw + 1 || (r.left < -1 && r.left > -1000);  // far off to the left: hidden on purpose
      const name = el => el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (typeof el.className === "string" && el.className.trim() ? "." + el.className.trim().split(/\s+/).join(".") : "");
      for (const el of document.body.querySelectorAll("*")) {
        const r = el.getBoundingClientRect();
        if (r.width <= 2 || r.height <= 2 || ["SCRIPT", "STYLE"].includes(el.tagName)) continue;  // 1px: read by screen readers only
        if (!past(r) || past(el.parentElement.getBoundingClientRect()) || scrolls(el) || !shown(el)) continue;
        bad.push(`${name(el)} spans ${Math.round(r.left)}..${Math.round(r.right)} px: "${(el.innerText || "").trim().replace(/\s+/g, " ").slice(0, 40)}"`);
      }
      return { sw, vw, bad };
    });
    if (found.sw > found.vw || found.bad.length)
      out.push({ path, w, wider: found.sw - found.vw, bad: found.bad.slice(0, 5) });
  }
  await ctx.close();
}));
await browser.close();
console.log(JSON.stringify(out));
"""


def skip(why):
    print(f"site-mobile: skipped — {why}")
    sys.exit(0)


node = shutil.which("node")
npm = shutil.which("npm")
if not node or not npm:
    skip("no node")
modules = subprocess.run([npm, "root", "-g"], capture_output=True, text=True).stdout.strip()
if not modules or not os.path.isdir(os.path.join(modules, "playwright")):
    skip("no global Playwright (npm i -g playwright && npx playwright install chromium)")

# docs/agents: pages for AI agents, read as text, not on a phone.
pages = sorted(p for p in (os.path.relpath(f, DOCS).replace(os.sep, "/")
                           for f in glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True))
               if not p.startswith(("presentations/src/", "agents/")))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=DOCS))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_address[1]}/"
with tempfile.TemporaryDirectory() as tmp:
    script = os.path.join(tmp, "scan.mjs")
    with open(script, "w") as f:
        f.write(SCAN)
    try:
        run = subprocess.run([node, script, modules, base, json.dumps(WIDTHS), json.dumps(pages)],
                             capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired as e:
        for part in (e.stdout, e.stderr):
            print(part.decode(errors="replace") if isinstance(part, bytes) else (part or ""))
        print("site-mobile: the scan did not finish in 15 minutes")
        sys.exit(1)
server.shutdown()
if run.returncode != 0:
    if "Executable doesn't exist" in run.stderr:
        skip("Playwright has no Chromium (npx playwright install chromium)")
    print(run.stdout + run.stderr)
    print("site-mobile: the scan failed")
    sys.exit(1)

found = sorted(json.loads(run.stdout.strip().splitlines()[-1]), key=lambda f: (f["path"], f["w"]))
for f in found:
    head = f"docs/{f['path']} at {f['w']} px"
    if f["wider"] > 0:
        head += f": the page is {f['wider']} px wider than the screen"
    print("FAIL:", head)
    for b in f["bad"]:
        print("   ", b)
print("site-mobile: %s" % (f"ok ({len(pages)} pages, {len(WIDTHS)} widths)" if not found else f"{len(found)} failure(s)"))
sys.exit(1 if found else 0)
