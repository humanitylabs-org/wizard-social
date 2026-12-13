// Where Wizard Social's "Switch on YouTube" button goes (wizard-social#24), outside a browser: run by test_socialfeed.py
// with node. Reads [{href, shell}] on stdin (this page's address, the shell origin /api/connect names or null) and
// prints the Google link the Connect screen builds for each.
import fs from 'node:fs';
import vm from 'node:vm';
const here = new URL('.', import.meta.url).pathname;
const src = fs.readFileSync(here + 'static/connect.js', 'utf8');
const out = [];
for (const {href, shell} of JSON.parse(fs.readFileSync(0, 'utf8'))) {
  const ctx = {window: {}, location: new URL(href), URL, encodeURIComponent, console, api: async () => ({switch: true, shell, networks: []})};
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  const ui = ctx.window.ConnectUI;
  await ui.load();
  out.push({href, shell, step: ui.google('?start=service&service=youtube'), home: ui.google()});
}
process.stdout.write(JSON.stringify(out));
