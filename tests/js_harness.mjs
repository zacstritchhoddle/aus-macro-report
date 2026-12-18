// Runs the page's own script against a small stand-in for the browser DOM, then presses every control.
// Input on stdin: {script, figures:[{id, src, svgs:[{tips:[{tip, x}], xh}], buttons:[key], views:[{key, hidden}]}],
//                  terms:[{gid, target}], popovers:[gid]}
// The definition buttons are pressed twice over: once as a browser with the Popover API, once as one without it.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const spec = JSON.parse(readFileSync(0, "utf8"));
class El {
  constructor(tag, attrs = {}) { this.tag = tag; this.attrs = { ...attrs }; this.dataset = {}; this.style = {}; this.children = []; this.listeners = {}; this.hidden = false; this.textContent = ""; this.parent = null; this.className = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  fire(t, e = {}) { const ev = { clientX: 100, clientY: 200, target: this, preventDefault() {}, stopPropagation() { this.stopped = true; }, ...e };
    (this.listeners[t] || []).forEach(f => f(ev)); return ev; }
  get classList() { const el = this; el._cls ||= new Set();
    return { add: c => el._cls.add(c), remove: c => el._cls.delete(c), contains: c => el._cls.has(c) }; }
  contains(n) { while (n) { if (n === this) return true; n = n.parent; } return false; }
  getBoundingClientRect() { return { left: 1150, right: 1190, top: 700, bottom: 720 }; }
  focus() { this.focused = (this.focused || 0) + 1; }
  appendChild(c) { c.parent = this; this.children.push(c); this.textContent += c.textContent; return c; }
  add(c) { c.parent = this; this.children.push(c); return c; }
  closest(sel) { const hit = sel.startsWith(".") ? (n => n.cls === sel.slice(1)) : (n => n.tag === sel);
    let n = this; while (n) { if (hit(n)) return n; n = n.parent; } return null; }
  all() { return this.children.flatMap(c => [c, ...c.all()]); }
  get offsetWidth() { return 120; } get offsetHeight() { return 30; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) {
    const m = { "svg.chart": e => e.tag === "svg", ".xh": e => e.cls === "xh", "[data-tip]": e => "tip" in e.dataset,
      "figure .seg": e => e.cls === "seg", "button": e => e.tag === "button", ".view": e => e.cls === "view",
      "button.term": e => e.cls === "term" }[sel];
    return this.all().filter(m);
  }
}
const doc = new El("document");
const tip = doc.add(new El("div")); tip.id = "tip";
const figs = {};
for (const f of spec.figures) {
  const fig = doc.add(new El("figure")); fig.dataset.src = f.src; figs[f.id] = fig;
  if (f.buttons.length > 1) { const seg = fig.add(new El("div")); seg.cls = "seg";
    f.buttons.forEach((k, i) => { const b = seg.add(new El("button", { "aria-pressed": i ? "false" : "true" })); b.dataset.v = k; }); }
  for (const vw of f.views) { const v = fig.add(new El("div")); v.cls = "view"; v.dataset.v = vw.key; v.hidden = vw.hidden;
    for (const s of vw.svgs) { const svg = v.add(new El("svg"));
      if (s.xh) { const xh = svg.add(new El("line")); xh.cls = "xh"; }
      s.tips.forEach(t => { const r = svg.add(new El("rect")); r.dataset.tip = t.tip; if (t.x !== null) r.dataset.x = t.x; }); } }
}
const terms = (spec.terms || []).map(t => { const b = doc.add(new El("button", { "aria-controls": t.target, "aria-expanded": "false" })); b.cls = "term"; b.dataset.g = t.gid; return b; });
const pops = {};
for (const g of spec.popovers || []) { const p = doc.add(new El("div")); p.id = "g-" + g; pops[p.id] = p; p.add(new El("a")); }
const document = { documentElement: { clientWidth: 1200 }, getElementById: id => id === "tip" ? tip : (pops[id] || null), querySelectorAll: s => doc.querySelectorAll(s),
  createElement: t => new El(t), listeners: {}, addEventListener(t, f) { (this.listeners[t] ||= []).push(f); },
  fire(t, e) { (this.listeners[t] || []).forEach(f => f(e)); } };
vm.runInNewContext(spec.script, { document, innerWidth: 1200, innerHeight: 800, scrollX: 0, scrollY: 0 });

const out = { hover_checked: 0, hover_failed: [], toggles_checked: 0, toggle_failed: [] };
for (const f of spec.figures) {
  const fig = figs[f.id];
  for (const r of fig.querySelectorAll("[data-tip]")) {
    r.fire("pointermove");
    const ok = tip.textContent === r.dataset.tip + f.src && tip.style.opacity === 1;
    const xh = r.closest("svg").querySelector(".xh");
    const xhOk = !r.dataset.x || (xh.attrs.x1 === r.dataset.x && xh.style.opacity === 1);
    r.fire("pointerleave");
    const gone = tip.style.opacity === 0;
    out.hover_checked++;
    if (!(ok && xhOk && gone)) out.hover_failed.push(`${f.id}: ${r.dataset.tip}`);
  }
  const buttons = fig.querySelectorAll("button");
  for (const b of buttons) {
    b.fire("click");
    const views = fig.querySelectorAll(".view");
    const shown = views.filter(v => !v.hidden).map(v => v.dataset.v);
    const pressed = buttons.filter(x => x.attrs["aria-pressed"] === "true").map(x => x.dataset.v);
    out.toggles_checked++;
    if (shown.length !== 1 || shown[0] !== b.dataset.v || pressed.length !== 1 || pressed[0] !== b.dataset.v) out.toggle_failed.push(`${f.id}:${b.dataset.v}`);
  }
}
// Definitions, browser with the Popover API: the browser opens the popover on the press and fires "toggle".
out.terms_native = 0; out.terms_fallback = 0; out.term_failed = [];
const expanded = b => b.attrs["aria-expanded"] === "true";
const placed = p => typeof p.style.left === "string" && p.style.left.endsWith("px") && parseFloat(p.style.left) >= 12 &&
  parseFloat(p.style.left) + 120 <= 1200 - 12 && parseFloat(p.style.top) >= 12 && parseFloat(p.style.top) + 30 <= 800 - 12;
{
  const d2 = { ...document, listeners: {} };
  d2.addEventListener = function (t, f) { (this.listeners[t] ||= []).push(f); };
  const HTMLElement = function () {}; HTMLElement.prototype.popover = null;
  // fresh copies so the two runs do not share listeners
  const fresh = new Map();
  const copyTerms = terms.map(b => { const c = new El("button", { ...b.attrs, "aria-expanded": "false" }); c.cls = "term"; c.dataset.g = b.dataset.g; return c; });
  const copyPops = {}; for (const id in pops) { const c = new El("div"); c.id = id; copyPops[id] = c; }
  d2.getElementById = id => id === "tip" ? tip : (copyPops[id] || null);
  d2.querySelectorAll = s => s === "button.term" ? copyTerms : document.querySelectorAll(s);
  vm.runInNewContext(spec.script, { document: d2, innerWidth: 1200, innerHeight: 800, scrollX: 0, scrollY: 0, HTMLElement });
  for (const b of copyTerms) {
    const p = copyPops[b.attrs["aria-controls"]];
    if (!p) { out.term_failed.push("native no popover " + b.dataset.g); continue; }
    b.fire("click"); p.fire("toggle", { newState: "open" });
    const opened = expanded(b) && placed(p);
    p.fire("toggle", { newState: "closed" });  // Esc or tap outside, handled by the browser
    const closed = !expanded(b);
    out.terms_native++;
    if (!(opened && closed)) out.term_failed.push("native " + b.dataset.g);
  }
}
// Definitions, browser without the Popover API: the page's own fallback opens, closes, and answers Esc, taps outside and the close button.
for (const b of terms) {
  const p = pops[b.attrs["aria-controls"]];
  if (!p) { out.term_failed.push("fallback no popover " + b.dataset.g); continue; }
  const ev = b.fire("click");
  const opened = p.classList.contains("open") && expanded(b) && placed(p) && ev.stopped;
  b.fire("click");
  const toggledShut = !p.classList.contains("open") && !expanded(b);
  b.fire("click"); document.fire("keydown", { key: "Escape" });
  const escShut = !p.classList.contains("open") && !expanded(b) && b.focused >= 1;
  b.fire("click"); document.fire("click", { target: p.children[0] });
  const insideStays = p.classList.contains("open");
  document.fire("click", { target: tip });
  const outsideShut = !p.classList.contains("open") && !expanded(b);
  // the close button inside the definition (the × on a phone's bottom sheet)
  const x = p.closeBtn ||= (() => { const c = p.add(new El("button")); c.cls = "gclose"; const i = c.add(new El("span")); return i; })();
  const focusedBefore = b.focused || 0;
  b.fire("click"); document.fire("click", { target: x });
  const closeShut = !p.classList.contains("open") && !expanded(b) && (b.focused || 0) > focusedBefore;
  out.terms_fallback++;
  if (!(opened && toggledShut && escShut && insideStays && outsideShut && closeShut)) out.term_failed.push("fallback " + b.dataset.g);
}
// only one definition open at a time
if (terms.length > 1) { terms[0].fire("click"); terms[1].fire("click");
  const n = Object.values(pops).filter(p => p.classList.contains("open")).length;
  if (n !== 1) out.term_failed.push("more than one open"); document.fire("click", { target: tip }); }
console.log(JSON.stringify(out));
