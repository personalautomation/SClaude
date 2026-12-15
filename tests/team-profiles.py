#!/usr/bin/env python3
"""The team page's profiles on a laptop: whole, unscrolled, alike in size.

docs/team.js draws a profile taller than the window smaller as a whole
(`fit`), so its proportions stay and nothing scrolls. Each profile is opened
in a headless Chromium at common laptop windows, and the bench fails when:

- its sheet scrolls, or the dialog reaches past the window;
- the page behind it scrolls while it is open;
- one profile is drawn much smaller than another at the same window: a
  profile written much longer than the rest (site/team.json) shows as
  smaller text. Under SPREAD the difference is not seen.

On a big screen nothing is scaled. Phones are site-mobile.py's.
It needs node and Playwright with its Chromium; without them it passes,
saying so.
"""
import functools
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
from tally import check_true, finish  # noqa: E402
if not benchlib.SITE_HERE:
    print("team-profiles: skipped — the site is not checked out here")
    sys.exit(0)
DOCS = os.path.join(ROOT, "docs")
# A 1080p screen at 125% (Windows' default on a laptop), a 1366x768 laptop
# under its browser's bars, and a big screen.
WINDOWS = [(1536, 735), (1366, 657), (1920, 960)]
SPREAD = 0.06  # the most two profiles' scales may differ by
BIG = (1920, 960)

SCAN = r"""
import { createRequire } from "module";
const [root, base, windows] = [process.argv[2], process.argv[3], JSON.parse(process.argv[4])];
const { chromium } = createRequire(root + "/x.js")("playwright");
const browser = await chromium.launch();
const out = [];
for (const [w, h] of windows) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, reducedMotion: "reduce" });
  await ctx.route("**/*", r => new URL(r.request().url()).hostname === "127.0.0.1" ? r.continue() : r.abort());
  const p = await ctx.newPage();
  await p.goto(base + "team.html", { waitUntil: "load" });
  await p.evaluate(() => document.fonts.ready);
  const slugs = await p.evaluate(() => [...document.querySelectorAll(".tm-dlg")].map(d => d.id));
  for (const slug of slugs) {
    await p.click(`[data-person="${slug}"]`);
    await p.evaluate(() => document.fonts.ready);
    await p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
    out.push(await p.evaluate(([slug, w, h]) => {
      const d = document.getElementById(slug), s = d.querySelector(".tm-sheet"), r = d.getBoundingClientRect();
      const page = document.scrollingElement;
      return { slug, w, h, open: d.open, zoom: parseFloat(d.style.zoom || "1"),
               scrolls: s.scrollHeight - s.clientHeight, top: r.top, bottom: r.bottom,
               behind: getComputedStyle(document.body).overflow };
    }, [slug, w, h]));
    await p.click(`#${slug} .tm-x`);
    await p.waitForFunction(() => !location.hash);  // its history.back() lands before the next opens
  }
  await ctx.close();
}
await browser.close();
console.log(JSON.stringify(out));
"""


def skip(why):
    print(f"team-profiles: skipped — {why}")
    sys.exit(0)


node = shutil.which("node")
npm = shutil.which("npm")
if not node or not npm:
    skip("no node")
modules = subprocess.run([npm, "root", "-g"], capture_output=True, text=True).stdout.strip()
if not modules or not os.path.isdir(os.path.join(modules, "playwright")):
    skip("no global Playwright (npm i -g playwright && npx playwright install chromium)")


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
    run = subprocess.run([node, script, modules, base, json.dumps(WINDOWS)], capture_output=True, text=True, timeout=300)
server.shutdown()
if run.returncode != 0:
    if "Executable doesn't exist" in run.stderr:
        skip("Playwright has no Chromium (npx playwright install chromium)")
    print(run.stdout + run.stderr)
    print("team-profiles: the scan failed")
    sys.exit(1)

seen = json.loads(run.stdout.strip().splitlines()[-1])
check_true("the page has profiles", len({s["slug"] for s in seen}) >= 1)
for s in seen:
    at = f"{s['slug']} at {s['w']}x{s['h']}"
    check_true(f"{at}: opens", s["open"])
    check_true(f"{at}: its sheet does not scroll", s["scrolls"] <= 1, f"scrolls {s['scrolls']} px at zoom {s['zoom']}")
    check_true(f"{at}: fits the window", s["top"] >= 0 and s["bottom"] <= s["h"], f"spans {s['top']:.0f}..{s['bottom']:.0f}")
    check_true(f"{at}: the page behind is held", s["behind"] == "hidden", s["behind"])
    if (s["w"], s["h"]) == BIG:
        check_true(f"{at}: full size on a big screen", s["zoom"] == 1, f"zoom {s['zoom']}")
for w, h in WINDOWS:
    zooms = {s["slug"]: s["zoom"] for s in seen if (s["w"], s["h"]) == (w, h)}
    if len(zooms) > 1:
        check_true(f"at {w}x{h} the profiles are drawn alike in size", max(zooms.values()) - min(zooms.values()) <= SPREAD,
                   ", ".join(f"{k} {v:.2f}" for k, v in zooms.items()) + f" (more than {SPREAD} apart: shorten the longest)")
finish()
