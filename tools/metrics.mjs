// Per-width checks of a built edition: sideways overflow, smallest rendered chart text per class, smallest tap targets,
// body text size, and whether the scoreboard scrolls inside itself. Usage: node tools/metrics.mjs <page.html> [widths]
import { createRequire } from "node:module"; import path from "node:path";
// Directory holding node_modules with puppeteer-core and @sparticuz/chromium.
const HEADLESS_DIR = (process.env.HEADLESS_DIR || "/opt/headless").replace(/\/?$/, "/");
const require = createRequire(HEADLESS_DIR);
const chromium = (await import(HEADLESS_DIR + "node_modules/@sparticuz/chromium/build/index.js")).default;
const puppeteer = require("puppeteer-core");
const [page_, ws = "320,360,375,390,430,520,768,1280"] = process.argv.slice(2);
const b = await puppeteer.launch({ args: chromium.args, executablePath: await chromium.executablePath(), headless: true });
for (const width of ws.split(",").map(Number)) {
  const p = await b.newPage(); const mobile = width < 600;
  await p.setViewport({ width, height: 844, deviceScaleFactor: 2, isMobile: mobile, hasTouch: mobile });
  await p.goto("file://" + path.resolve(page_), { waitUntil: "load" });
  await p.evaluate(() => document.fonts && document.fonts.ready);
  // measure every section page, not only the first one shown
  await p.evaluate(() => document.querySelectorAll("section.panel").forEach(x => { x.hidden = false; }));
  const m = await p.evaluate(() => {
    const de = document.documentElement, min = {};
    for (const t of document.querySelectorAll("svg.chart text")) {
      const svg = t.ownerSVGElement, r = svg.getBoundingClientRect(); if (!r.width) continue;
      const px = parseFloat(getComputedStyle(t).fontSize) * r.width / svg.viewBox.baseVal.width;
      const k = (svg.closest(".sm") ? "sm." : "") + (t.getAttribute("class") || "text");
      min[k] = Math.min(min[k] ?? 99, +px.toFixed(1));
    }
    const sb = document.querySelector(".sbwrap");
    return { overflowX: de.scrollWidth - de.clientWidth, body: getComputedStyle(document.querySelector(".main > p:not(.answer):not(.strip)")).fontSize,
      scoreboardScrolls: sb.scrollWidth > sb.clientWidth, chartText: min,
      trends: [...document.querySelectorAll(".sb .trend")].map(t => { const r = t.getBoundingClientRect();
        return { w: Math.round(r.width), rows: t.querySelectorAll(".rpr").length,
          minText: Math.min(...[...t.querySelectorAll("dt,dd")].map(e => parseFloat(getComputedStyle(e).fontSize))),
          capText: parseFloat(getComputedStyle(t.querySelector(".tcap")).fontSize),
          inside: [...t.querySelectorAll(".tcap,dt,dd")].every(e => { const q = e.getBoundingClientRect(); return q.left >= r.left - 0.5 && q.right <= r.right + 0.5; }) }; }),
      visibleCharts: [...document.querySelectorAll("svg.chart")].filter(s => s.getBoundingClientRect().width).map(s => s.classList.contains("chart-m") ? "m" : "d").reduce((a, c) => (a[c] = (a[c] || 0) + 1, a), {}) };
  });
  console.log(width, JSON.stringify(m));
  await p.close();
}
await b.close();
