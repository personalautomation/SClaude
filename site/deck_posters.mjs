#!/usr/bin/env node
// The pictures that stand in for a deck until it loads (docs/deck-frame.js):
// docs/media/decks/<name>.jpg and <name>-dark.jpg. Run it again after the
// slide in a picture changed:
//
//   node site/deck_posters.mjs
//
// Uses the global Playwright, as skills/sdemo/play.mjs does.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { findPlaywright } from "../skills/sdemo/browser.mjs";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const OUT = path.join(ROOT, "docs", "media", "decks");
const SHOTS = [
  // The preview on the main page: the slide it opens on, its animation played out.
  { name: "vibe-coding-story", deck: "vibe_coding_story.html#s5", width: 1280, height: 720, scale: 1, wait: 9000, bare: true },
  // The frame of a material, at the width an article gives it.
  { name: "sclaude-in-depth", deck: "sclaude_in_details.html", width: 758, height: 473, scale: 2, wait: 500 },
];

const { chromium } = findPlaywright() ?? {};
if (!chromium) {
  console.error("error: no playwright — npm install -g playwright && playwright install chromium");
  process.exit(1);
}
fs.mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
await Promise.all(SHOTS.flatMap((s) => ["light", "dark"].map(async (colorScheme) => {
  const page = await browser.newPage({ viewport: { width: s.width, height: s.height }, deviceScaleFactor: s.scale, colorScheme });
  await page.route(/^https?:/, (r) => r.abort());
  await page.goto(pathToFileURL(path.join(ROOT, "docs", "presentations")).href + "/" + s.deck);
  // The preview hides the deck's controls the same way (chrome() in index.html).
  if (s.bare) {
    await page.addStyleTag({ content: ".nav{display:none!important}.viewport{inset:0!important}" });
    await page.evaluate(() => window.dispatchEvent(new Event("resize")));
  }
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(s.wait);
  const file = `${s.name}${colorScheme === "dark" ? "-dark" : ""}.jpg`;
  await page.screenshot({ path: path.join(OUT, file), type: "jpeg", quality: 80 });
  console.log(`wrote docs/media/decks/${file}`);
})));
await browser.close();
