// The Connect screen's groups and taps (wizard-os#1816), outside a browser: run by test_socialfeed.py with node.
// Reads {networks, handoff, imports: {network: answer}, after: [networks after the import]} on stdin, paints the
// screen, taps the tiles named in `taps` and prints the screen's text, its group headings, the greyed tiles, what it
// asked the box, whether More ways opened and whether the feed was opened.
import fs from 'node:fs';
import vm from 'node:vm';
const here = new URL('.', import.meta.url).pathname;
const c = JSON.parse(fs.readFileSync(0, 'utf8'));
const asked = [], toasts = [];
let status = {switch: true, handoff: c.handoff, networks: c.networks}, fed = 0;
const ctx = {window: {}, location: new URL('https://box.example/wizard-social/'), URL, console, encodeURIComponent, setTimeout, clearTimeout,
  setInterval: () => 0, clearInterval() {}, navigator: {}, toast: m => toasts.push(m), working: (el, label, fn) => fn(),
  safe: s => s || '', icon: () => '', SocialUI: {sources: async () => {}},
  esc: s => String(s ?? '').replace(/[&<>"']/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch])),
  api: async (path, body) => {
    asked.push(path + (body ? ' ' + body.network : ''));
    if (path === 'connect') return status;
    const r = c.imports[body.network];
    if (!r) throw Error('no answer for ' + body.network);
    if (!r.needs) status = {...status, networks: c.after};
    return r;
  }};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(here + 'static/connect.js', 'utf8'), ctx);
const more = {open: false};
const el = {isConnected: true, innerHTML: '', buttons: {},
  querySelector(sel) { return sel === '.social-connect-more' ? more : sel === '.social-following-host' ? {childElementCount: 1} : null; },
  querySelectorAll(sel) {
    if (sel !== '[data-connect]') return [];
    const bs = [...this.innerHTML.matchAll(/<button[^>]*?data-connect="([^"]+)"(?: data-id="([^"]+)")?/g)].map(m => ({dataset: {connect: m[1], id: m[2]}}));
    this.buttons = Object.fromEntries(bs.map(b => [b.dataset.connect + (b.dataset.id ? ':' + b.dataset.id : ''), b]));
    return bs;
  }};
const ui = ctx.window.ConnectUI;
await ui.load();
ui.paint(el, {feed: () => { fed++; }});
const look = () => ({
  text: el.innerHTML.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(),
  groups: [...el.innerHTML.matchAll(/data-group="([^"]+)"/g)].map(m => m[1]),
  order: [...el.innerHTML.matchAll(/data-connect="tap" data-id="([^"]+)"/g)].map(m => m[1]),
  greyed: [...el.innerHTML.matchAll(/is-unavailable" data-connect="tap" data-id="([^"]+)"/g)].map(m => m[1])});
const steps = [look()];
for (const id of c.taps || []) {
  const b = el.buttons['tap:' + id];
  if (!b) throw Error('no tile ' + id);
  await b.onclick({preventDefault() {}});
  await new Promise(r => setTimeout(r, 30));
  steps.push({...look(), more: more.open, fed});
}
process.stdout.write(JSON.stringify({steps, asked, toasts, fed}));
