// Renders Wizard Social's post cards outside a browser (wizard-social#18): run by test_socialfeed.py with node.
// Prints a JSON report of what each fixture card shows; the Python test asserts on it.
import fs from 'node:fs';
import vm from 'node:vm';
const here = new URL('.', import.meta.url).pathname;
const app = fs.readFileSync(here + 'static/app.js', 'utf8');
const icons = app.match(/const icons=(\{.*?\});/s)[1];
const ctx = {window: {}, location: {href: 'https://box.example/wizard-social/'}, localStorage: {getItem: () => null, setItem() {}},
  addEventListener() {}, document: {}, history: {}, URL, console};
vm.createContext(ctx);
vm.runInContext(`const icons=${icons};const icon=n=>'<svg data-i="'+n+'"></svg>';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const base=new URL('.',location.href);function safe(raw){if(typeof raw!=='string'||!raw.trim())return '';try{let u=new URL(raw,base);return ['https:','http:'].includes(u.protocol)?u.href:''}catch{return ''}}
const ago=()=>'5m',full=()=>'full date',when=()=>'',toast=()=>{},api=async()=>({}),act=()=>{};` + fs.readFileSync(here + 'static/social.js', 'utf8'), ctx);
const {card, threads} = ctx.window.SocialUI.render;
const items = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = threads(items).map(([x, t]) => ({id: x.id, thread: t.length, html: card(x, t)}));
process.stdout.write(JSON.stringify(out));
