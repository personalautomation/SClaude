// What play.mjs asks of the browser's side, kept apart so a test can import
// it without playing a demo.
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import path from "node:path";

// Playwright: the global install first — the one whose browsers are in
// ~/.cache/ms-playwright, which chrome-debug runs too — then the product's
// own, resolved up from each of `from` (the working directory, the demo
// script's folder). A machine without a global one but with a product that
// depends on Playwright then plays its demos as they are. Null when neither.
export function findPlaywright(from = [process.cwd()], npmRoot = globalRoot) {
  const roots = [];
  try {
    const g = npmRoot();
    if (g) roots.push(g);
  } catch {}
  for (const dir of from) if (dir) roots.push(path.resolve(dir));
  for (const root of roots) {
    try {
      return createRequire(path.join(root, "noop.js"))("playwright");
    } catch {}
  }
  return null;
}

function globalRoot() {
  return execFileSync("npm", ["root", "-g"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
}

// Inputs a value is set in, not typed into: the browser's picker reads no
// keystrokes as "2026-12-15", and a slider or a colour none at all.
const SET_NOT_TYPED = new Set(["date", "time", "datetime-local", "month", "week", "color", "range"]);

export function setNotTyped(tag, type) {
  return String(tag).toLowerCase() === "input" && SET_NOT_TYPED.has(String(type || "").toLowerCase());
}
