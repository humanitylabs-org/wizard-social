// Local Channels fixture (humanitylabs-org/wizard-os#1089 step 3). Synthetic and disposable: never a human network.
//
//   node test/qa-channels-network.mjs [--port 19300]
//
// Starts the real network worker in local workerd (Miniflare) on http://127.0.0.1:<port>, two personal portals on
// <port+1> (member A) and <port+2> (member B), enrols both members with fresh keys, and prints one JSON line:
// {ready, network, portals:{a,b}, members:{a:{name,pubkey,ncryptsec},b:{...}}, passphrase}. Restore each member in
// their portal with "Restore from backup" (the ncryptsec and the passphrase), the same as a person moving phones.
//
// The whole two-person journey with Wizard Signal: run `npm ci --ignore-scripts && npm run build` here, then in a
// clone of humanitylabs-org/wizard-signal (default branch) run `python3 qa-pooling.py --social <this checkout>`.
// It starts this fixture itself plus one Signal per member (channels switch on, connected to their portal).
import {build} from 'esbuild';
import {Miniflare} from 'miniflare';
import {mkdtempSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {generateSecretKey,getPublicKey,finalizeEvent} from 'nostr-tools';
import * as nip49 from 'nostr-tools/nip49';
import {hash} from '../network/core.mjs';
import {createPortal} from '../portal.mjs';
const arg=(name,fallback)=>{const i=process.argv.indexOf(name);return i>0?process.argv[i+1]:fallback};
const port=Number(arg('--port',19300)),network=`http://127.0.0.1:${port}`,portalA=`http://127.0.0.1:${port+1}`,portalB=`http://127.0.0.1:${port+2}`;
const passphrase='disposable QA passphrase 1089';
const dir=mkdtempSync(join(tmpdir(),'social-channels-qa-1089-'));
await build({entryPoints:['network/worker.mjs'],outfile:'artifacts/qa-channels-network-worker.mjs',bundle:true,format:'esm',platform:'browser',target:'es2022',logLevel:'silent'});
const mf=new Miniflare({host:'127.0.0.1',port,workers:[{name:'network',modules:true,scriptPath:'artifacts/qa-channels-network-worker.mjs',compatibilityDate:'2025-01-01',compatibilityFlags:['nodejs_compat'],
 durableObjects:{NETWORK:{className:'SocialNetwork',useSQLite:true}},bindings:{NETWORK_ORIGIN:network,PORTAL_ORIGINS:`${portalA},${portalB}`,ADMIN_TOKEN:'qa-1089-admin-not-secret'}}]});
await mf.ready;
const portals=[createPortal({origin:portalA,networkApi:network,dataDir:join(dir,'portal-a'),port:port+1}),createPortal({origin:portalB,networkApi:network,dataDir:join(dir,'portal-b'),port:port+2})];
for(const p of portals)await p.listen();
async function call(path,{key,method='GET',body,portal,admin=false}={}){
 const raw=body?JSON.stringify(body):'';const tags=[['u',network+path],['method',method],['nonce',crypto.randomUUID()]];if(raw)tags.push(['payload',hash(raw)]);
 const auth=admin?'Bearer qa-1089-admin-not-secret':'Nostr '+Buffer.from(JSON.stringify(finalizeEvent({kind:27235,tags,content:'',created_at:Math.floor(Date.now()/1000)},key))).toString('base64');
 const r=await fetch(network+path,{method,headers:{authorization:auth,...(portal?{origin:portal}:{}),...(raw?{'content-type':'application/json'}:{})},...(raw?{body:raw}:{})});
 const data=await r.json();if(!r.ok)throw Error(path+' '+r.status+' '+JSON.stringify(data));return data;
}
const a=generateSecretKey(),b=generateSecretKey();
let invite=await call('/admin/invite',{admin:true,method:'POST',body:{}});
await call('/api/join',{key:a,portal:portalA,method:'POST',body:{name:'Member A',token:invite.token}});
invite=await call('/api/invites',{key:a,portal:portalA,method:'POST',body:{label:'Member B',commandId:crypto.randomUUID()}});
await call('/api/join',{key:b,portal:portalB,method:'POST',body:{name:'Member B',token:invite.token}});
const member=(name,key)=>({name,pubkey:getPublicKey(key),ncryptsec:nip49.encrypt(key,passphrase)});
console.log(JSON.stringify({ready:true,network,portals:{a:portalA,b:portalB},members:{a:member('Member A',a),b:member('Member B',b)},passphrase,data:dir}));
const stop=async()=>{for(const p of portals)await p.close().catch(()=>{});await mf.dispose().catch(()=>{});process.exit(0)};
for(const sig of ['SIGINT','SIGTERM'])process.on(sig,stop);
