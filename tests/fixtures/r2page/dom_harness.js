// A small stand-in for the browser, enough to run assets/report.js under node and read what it wrote.
// Usage: node dom_harness.js <report.js> <scenario JSON>. Prints a JSON result. Scenario fields:
//   hash      the address's fragment, such as "#%E0%A4%A"
//   panels    ids of the section panels on the page
//   compare   the Compare panel's data (the JSON the build writes), or omitted for no panel
//   picks     the indicator keys to choose, one for each place on the chart, through the picker as a reader would
//   remove    a place to take off the chart, after the picks
//   open      a place whose picker to open last
//   search    words to type in the picker
'use strict';
const fs = require('fs');
const [script, scenarioArg] = process.argv.slice(2);
const sc = JSON.parse(scenarioArg);
const calls = [];

class El {
  constructor(tag, props) {
    this.tagName = tag; this.children = []; this.attrs = {}; this.style = {}; this.dataset = {}; this.listeners = {};
    this._text = ''; this.hidden = false; this.parentNode = null; this.value = ''; this._q = {}; this._qa = {};
    const cls = new Set();
    this.classList = {add: (...c) => c.forEach(x => cls.add(x)), remove: (...c) => c.forEach(x => cls.delete(x)),
      toggle: (c, on) => { (on === undefined ? !cls.has(c) : on) ? cls.add(c) : cls.delete(c); }, contains: c => cls.has(c)};
    Object.defineProperty(this, 'className', {get: () => [...cls].join(' '),
      set: v => { cls.clear(); String(v).split(/\s+/).filter(Boolean).forEach(x => cls.add(x)); }});
    Object.assign(this, props || {});
  }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this._text = String(v); this.children = []; }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  dispatch(t, e) { (this.listeners[t] || []).forEach(f => f(e || {})); }
  querySelector(s) { return this._q[s] || null; }
  querySelectorAll(s) { return this._qa[s] || []; }
  closest() { return null; }
  contains() { return false; }
  focus() {}
  showModal() { this.open = true; }
  close() { this.open = false; }
  all(test) { return this.children.flatMap(c => [...(test(c) ? [c] : []), ...c.all(test)]); }
  scrollIntoView() { calls.push('scrollIntoView'); }
  scrollBy() {}
  getBoundingClientRect() { return {left: 0, top: 0, right: 600, bottom: 300, width: 600, height: 300}; }
  get offsetLeft() { return 0; } get offsetWidth() { return 60; } get offsetHeight() { return 20; }
  get clientWidth() { return 600; } get scrollWidth() { return 600; }
  createTHead() { return this.appendChild(new El('thead')); }
  createTBody() { return this.appendChild(new El('tbody')); }
  insertRow() { return this.appendChild(new El('tr')); }
  insertCell() { return this.appendChild(new El('td')); }
}

const byId = {};
const doc = new El('#document');
doc.documentElement = new El('html', {hidden: false});
doc.getElementById = id => { calls.push('getElementById:' + id); return byId[id] || null; };
doc.createElement = t => new El(t);
doc.createElementNS = (ns, t) => new El(t);
doc.createTextNode = t => new El('#text', {_text: String(t)});
doc._qa['svg.chart'] = []; doc._qa['figure .seg'] = []; doc._qa['button.term'] = [];
byId.tip = new El('div');

const panels = (sc.panels || []).map(id => { const p = new El('section', {id}); p.classList.add('panel');
  p._q.h2 = new El('h2'); byId[id] = p; return p; });
doc._qa['section.panel'] = panels;
if (panels.length) {
  const nav = new El('nav'), bar = new El('div', {scrollLeft: 0});
  nav._q['.tabsin'] = bar; nav._qa.a = [];
  doc._q['nav.tabs'] = nav; doc._q['.mast'] = new El('header');
}

let places = [], drops = [], list, search;
if (sc.compare) {
  const root = new El('div', {id: 'cmp'});
  const plot = new El('div'), read = new El('div'), tbl = new El('div'), src = new El('div');
  places = [0, 1, 2].map(i => new El('button')); drops = [0, 1, 2].map(i => new El('button'));
  list = new El('div'); search = new El('input');
  for (const [name, el] of Object.entries({'.cmp-dlg': new El('dialog'), '.cmp-list': list, '.cmp-search': search,
    '.cmp-topics': new El('div'), '.cmp-close': new El('button'), '.cmp-dh': new El('h3'), '.cmp-count': new El('p')})) root._q[name] = el;
  root._q['.cmp-plot'] = plot; root._q['.cmp-read'] = read; root._q['.cmp-tbl div'] = tbl; root._q['.cmp-src'] = src;
  root._qa['.cmp-choose'] = places; root._qa['.cmp-drop'] = drops; root._qa['.cmp-range button'] = [];
  byId.cmp = root; byId['cmp-data'] = new El('script', {_text: JSON.stringify(sc.compare)});
  byId['cmp-t'] = new El('div'); byId['cmp-r'] = new El('div');
}

const root_topics = () => byId.cmp._q['.cmp-topics'].children;

const g = {document: doc, location: {hash: sc.hash || ''}, history: {pushState() {}}, innerWidth: 1000, innerHeight: 800,
  scrollX: 0, scrollY: 0, addEventListener() {}, scrollTo() {}, scrollBy() {}};
const run = new Function(...Object.keys(g), fs.readFileSync(script, 'utf8'));
const out = {error: null};
try { run(...Object.values(g)); } catch (e) { out.error = String(e); }
out.calls = calls;
out.shown = panels.filter(p => !p.hidden).map(p => p.id);
if (sc.compare && !out.error) {
  const options = () => list.all(e => e.dataset.k), type = words => { search.value = words; search.dispatch('input'); };
  (sc.picks || []).forEach((k, i) => { places[i].dispatch('click'); type(' ');
    root_topics().forEach(b => { if (!options().some(o => o.dataset.k === k)) b.dispatch('click'); });
    const o = options().find(o => o.dataset.k === k); if (!o.disabled) o.dispatch('click'); });
  if ('remove' in sc) drops[sc.remove].dispatch('click');
  if ('open' in sc || 'search' in sc) places[sc.open || 0].dispatch('click');
  if (sc.search) type(sc.search);
  out.options = options().map(o => o.textContent); out.taken = options().filter(o => o.disabled && o.dataset.k).map(o => o.textContent);
  out.list = list.textContent;
  const read = byId.cmp._q['.cmp-read'];
  out.readout = read.children.filter(r => r.className === 'cmp-row').map(r => r.children.map(c => c.textContent));
  out.sources = byId.cmp._q['.cmp-src'].children.map(p => p.textContent);
  out.ticks = byId.cmp._q['.cmp-plot'].all(e => e.attrs.class === 'ytick').map(e => [e.textContent, Number(e.attrs.x)]);
  out.title = byId['cmp-t'].textContent;
}
process.stdout.write(JSON.stringify(out));
