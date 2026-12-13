import {build} from 'esbuild';
import {mkdir,readFile,writeFile,copyFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
await mkdir('dist',{recursive:true});
await build({entryPoints:['src/app.js'],outfile:'dist/app.js',bundle:true,minify:true,target:['chrome110','safari16'],legalComments:'none',define:{'process.env.WIZARD_SOCIAL_HOST':'"portal"'}});
// The same client inside the Wizard Social app (wizard-social#7): feed/server.py serves it under /network/. Committed
// (a Wizard installs the source as is); CI rebuilds it and fails when it drifts.
await build({entryPoints:['src/app.js'],outfile:'web/vendor/wizard-social-network.js',bundle:true,minify:true,target:['chrome110','safari16'],legalComments:'none',define:{'process.env.WIZARD_SOCIAL_HOST':'"wizard-app"'}});
const stamp=createHash('sha256').update(await readFile('dist/app.js')).update(await readFile('src/style.css')).digest('hex').slice(0,12);
await writeFile('dist/index.html',(await readFile('src/index.html','utf8')).replaceAll('__BUILD__',stamp));
for(const f of ['style.css','sw.js','manifest.webmanifest','icon.svg','icon-192.png','icon-512.png'])await copyFile('src/'+f,'dist/'+f);
console.log(JSON.stringify({build:stamp,ok:true}));
