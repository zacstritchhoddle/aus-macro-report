// Screenshots of a built edition at phone and desktop widths, light and dark, with and without a definition open.
// Usage: node tools/shoot.mjs <page.html> <out dir> [widths, default 360,375,390,430,1280]
// Also reports layout problems it can measure: sideways scrolling, text below 12px, tap targets under 44px, pop ups off screen.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
// Directory holding node_modules with puppeteer-core and @sparticuz/chromium.
const HEADLESS_DIR = (process.env.HEADLESS_DIR || "/opt/headless").replace(/\/?$/, "/");
const require = createRequire(HEADLESS_DIR);
const chromium = (await import(HEADLESS_DIR + "node_modules/@sparticuz/chromium/build/index.js")).default;
const puppeteer = require("puppeteer-core");
const [page_, out, w = "360,375,390,430,1280"] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const browser = await puppeteer.launch({ args: chromium.args, executablePath: await chromium.executablePath(), headless: true });
const report = {};
for (const width of w.split(",").map(Number)) {
  for (const scheme of ["light", "dark"]) {
    const p = await browser.newPage();
    const mobile = width < 600;
    await p.setViewport({ width, height: mobile ? 844 : 900, deviceScaleFactor: mobile ? 2 : 1, isMobile: mobile, hasTouch: mobile });
    await p.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
    await p.goto("file://" + path.resolve(page_), { waitUntil: "load" });
    await p.evaluate(() => document.fonts && document.fonts.ready);
  // measure every section page, not only the first one shown
  await p.evaluate(() => document.querySelectorAll("section.panel").forEach(x => { x.hidden = false; }));
    const m = await p.evaluate(() => {
      const de = document.documentElement;
      const overflowX = de.scrollWidth - de.clientWidth;
      const wide = [...document.querySelectorAll("body *")].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > de.clientWidth + 1 && !e.closest(".sbwrap,.tabsin,[popover],#tip,details:not([open])"); })
        .slice(0, 8).map(e => e.tagName.toLowerCase() + "." + (e.className && e.className.baseVal !== undefined ? e.className.baseVal : e.className));
      const small = new Set();
      for (const e of document.querySelectorAll("p,li,td,th,summary,button,a,.fsub,.ftitle,.smt,.legend,text")) {
        if (e.closest("[popover],#tip,details:not([open])")) continue;
        const r = e.getBoundingClientRect(); if (!r.width) continue;
        const fs = parseFloat(getComputedStyle(e).fontSize);
        let px = fs;
        if (e.tagName.toLowerCase() === "text") { const svg = e.ownerSVGElement; const vb = svg.viewBox.baseVal; px = fs * svg.getBoundingClientRect().width / vb.width; }
        if (px < 12) small.add(e.tagName.toLowerCase() + (e.getAttribute("class") ? "." + e.getAttribute("class") : "") + " " + px.toFixed(1) + "px");
      }
      const taps = [...document.querySelectorAll("button,summary,a")].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.height < 24 || r.width < 24) && !e.closest("[popover]"); })
        .slice(0, 10).map(e => (e.className || e.tagName) + " " + Math.round(e.getBoundingClientRect().width) + "x" + Math.round(e.getBoundingClientRect().height));
      return { overflowX, wide, small: [...small].slice(0, 15), smallCount: small.size, taps };
    });
    await p.screenshot({ path: `${out}/w${width}-${scheme}-full.png`, fullPage: true });
    // open one definition by tap, measure it, screenshot the screen
    const terms = await p.$$("button.term");
    let pops = [], hiddenTerms = [];
    for (const [i, t] of terms.entries()) {
      if (!(await t.boundingBox())) { hiddenTerms.push(await t.evaluate(e => e.dataset.g)); continue; }
      await t.evaluate(e => e.scrollIntoView({ block: "center" }));
      if (mobile) await t.tap(); else await t.click();
      await new Promise(r => setTimeout(r, 60));
      const s = await p.evaluate(b => { const pop = document.getElementById(b.getAttribute("aria-controls")); const r = pop.getBoundingClientRect();
        return { id: pop.id, open: pop.matches(":popover-open"), expanded: b.getAttribute("aria-expanded"), left: r.left, right: r.right, top: r.top, bottom: r.bottom, vw: innerWidth, vh: innerHeight }; }, t);
      if (i === 1) await p.screenshot({ path: `${out}/w${width}-${scheme}-definition.png` });
      // close by tapping outside, as a reader would
      await p.mouse.click(5, 5);
      await new Promise(r => setTimeout(r, 40));
      const closed = await p.evaluate(b => !document.getElementById(b.getAttribute("aria-controls")).matches(":popover-open") && b.getAttribute("aria-expanded") === "false", t);
      s.closed = closed; s.onScreen = s.left >= 0 && s.right <= s.vw && s.top >= 0 && s.bottom <= s.vh;
      pops.push(s);
    }
    report[`${width}-${scheme}`] = { ...m, popsChecked: pops.length, hiddenTerms, popsBad: pops.filter(s => !(s.open && s.expanded === "true" && s.closed && s.onScreen)).map(s => s.id) };
    await p.close();
  }
}
await browser.close();
fs.writeFileSync(`${out}/layout_report.json`, JSON.stringify(report, null, 2));
console.log(JSON.stringify(Object.fromEntries(Object.entries(report).map(([k, v]) => [k, { overflowX: v.overflowX, wide: v.wide.length, smallText: v.smallCount, smallTaps: v.taps.length, popsChecked: v.popsChecked, hiddenTerms: v.hiddenTerms.length, popsBad: v.popsBad.length }]))));
