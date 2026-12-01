#!/usr/bin/env node
// Render assets/svg/**/*.svg to assets/png/ with Chromium (Playwright).
// All artwork is original; text uses system sans-serif fonts.
import { createRequire } from "node:module";
import { readFileSync, readdirSync, statSync, mkdirSync } from "node:fs";
import { join, dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "assets/svg"), DST = join(ROOT, "assets/png");

const walk = (d) => readdirSync(d).flatMap((f) => {
  const p = join(d, f);
  return statSync(p).isDirectory() ? walk(p) : p.endsWith(".svg") ? [p] : [];
});

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
for (const svg of walk(SRC).sort()) {
  const text = readFileSync(svg, "utf8");
  const [, w, h] = text.match(/width="(\d+)" height="(\d+)"/).map(Number);
  await page.setViewportSize({ width: w, height: h });
  await page.setContent(`<html><body style="margin:0;background:transparent">${text}</body></html>`);
  const out = join(DST, relative(SRC, svg).replace(/\.svg$/, ".png"));
  mkdirSync(dirname(out), { recursive: true });
  await page.locator("svg").screenshot({ path: out, omitBackground: true });
  console.log(`${relative(DST, out)}  ${w}x${h}  ${Math.round(statSync(out).size / 1024)} KB`);
}
await browser.close();
