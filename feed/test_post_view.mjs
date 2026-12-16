// Renders the one-post screen, /?post=<X link> (wizard-social#39), outside a browser: run by test_socialfeed.py with
// node. Prints, per case, the screen's text after it opened and after each tap on Show replies / More replies.
import fs from 'node:fs';
import vm from 'node:vm';
const here = new URL('.', import.meta.url).pathname;
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
for (const [name, c] of Object.entries(cases)) {
  const asked = [];
  const ctx = {window: {}, location: {href: 'https://box.example/wizard-social/'}, localStorage: {getItem: () => null, setItem() {}},
    addEventListener() {}, document: {}, history: {}, URL, console, encodeURIComponent, setTimeout, clearTimeout,
    api: async path => { asked.push(path); const r = c.answers[path.split('?')[0] === 'post' ? 'post' : path]; if (!r || r.error) throw Error(r ? r.error : 'Not found'); return r; }};
  vm.createContext(ctx);
  vm.runInContext(`const icon=n=>'<svg data-i="'+n+'"></svg>';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const base=new URL('.',location.href);function safe(raw){if(typeof raw!=='string'||!raw.trim())return '';try{let u=new URL(raw,base);return ['https:','http:'].includes(u.protocol)?u.href:''}catch{return ''}}
const ago=()=>'5m',full=()=>'full date',when=()=>'',toast=()=>{},act=()=>{},working=(el,label,fn)=>fn();` + fs.readFileSync(here + 'static/social.js', 'utf8'), ctx);
  // A host element: each data-social="…" in its HTML becomes a button whose tap runs the screen's handler.
  const el = {isConnected: true, innerHTML: '', buttons: {},
    querySelectorAll(sel) { if (sel !== '[data-social]') return []; const bs = [...this.innerHTML.matchAll(/data-social="([^"]+)"/g)].map(m => ({dataset: {social: m[1]}, getAttribute: () => null})); this.buttons = Object.fromEntries(bs.map(b => [b.dataset.social, b])); return bs; }};
  const text = () => el.innerHTML.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const tap = async what => { if (!el.buttons[what]) throw Error(`no ${what} button after ${JSON.stringify(asked)}: ${text()}`); await el.buttons[what].onclick({target: {closest: () => null}, preventDefault() {}, stopPropagation() {}}); await new Promise(r => setTimeout(r, 30)); };
  await ctx.window.SocialUI.post(el, c.url);
  const steps = [{text: text(), html: el.innerHTML}];
  for (const what of c.taps || []) { await tap(what); steps.push({text: text(), html: el.innerHTML}); }
  out[name] = {steps, asked};
}
process.stdout.write(JSON.stringify(out));
