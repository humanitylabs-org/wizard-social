// The Wizard Social network as one network in Wizard Social's feed (humanitylabs-org/wizard-social#7).
// Synthetic and disposable: never a human network.
//
//   node test/qa-feed-network.mjs --agent <the app's agent pubkey> [--port 19730]
//
// Starts the real network worker in local workerd (Miniflare) on http://127.0.0.1:<port> and member A's personal
// portal on <port+1>, enrols members A and B with fresh keys, and as them: A follows B (kind 3), B posts one note
// (kind 1, "Hello from Member B, a fixture post"), and A links the given agent key (kind 10090), the step A's portal
// does when they tap Link (`--no-link`: left to the app's own Network screen, which links it once A is signed in).
// Prints one JSON line {ready, network, portal, linked, passphrase, members}: restore A from `ncryptsec` + passphrase. Then, in Wizard Social, connect the
// portal (Network) and the fetch fills the Wizard Social network: `python3 feed/qa_feed_network.py` runs it all.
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
const port=Number(arg('--port',19730)),agent=arg('--agent',''),link=!process.argv.includes('--no-link'),passphrase='disposable QA passphrase 7',network=`http://127.0.0.1:${port}`,portalA=`http://127.0.0.1:${port+1}`;
if(!/^[a-f0-9]{64}$/.test(agent))throw Error('--agent <64-hex agent pubkey> is required');
const dir=mkdtempSync(join(tmpdir(),'social-feed-qa-7-'));
await build({entryPoints:['network/worker.mjs'],outfile:'artifacts/qa-feed-network-worker.mjs',bundle:true,format:'esm',platform:'browser',target:'es2022',logLevel:'silent'});
const mf=new Miniflare({host:'127.0.0.1',port,workers:[{name:'network',modules:true,scriptPath:'artifacts/qa-feed-network-worker.mjs',compatibilityDate:'2025-01-01',compatibilityFlags:['nodejs_compat'],
 durableObjects:{NETWORK:{className:'SocialNetwork',useSQLite:true}},bindings:{NETWORK_ORIGIN:network,PORTAL_ORIGINS:portalA,ADMIN_TOKEN:'qa-7-admin-not-secret'}}]});
await mf.ready;
const portal=createPortal({origin:portalA,networkApi:network,dataDir:join(dir,'portal-a'),port:port+1});
await portal.listen();
async function call(path,{key,method='GET',body,admin=false}={}){
 const raw=body?JSON.stringify(body):'';const tags=[['u',network+path],['method',method],['nonce',crypto.randomUUID()]];if(raw)tags.push(['payload',hash(raw)]);
 const auth=admin?'Bearer qa-7-admin-not-secret':'Nostr '+Buffer.from(JSON.stringify(finalizeEvent({kind:27235,tags,content:'',created_at:Math.floor(Date.now()/1000)},key))).toString('base64');
 const r=await fetch(network+path,{method,headers:{authorization:auth,...(raw?{'content-type':'application/json'}:{})},...(raw?{body:raw}:{})});
 const data=await r.json();if(!r.ok)throw Error(path+' '+r.status+' '+JSON.stringify(data));return data;
}
const publish=(key,kind,tags,content='')=>call('/api/events',{key,method:'POST',body:{event:finalizeEvent({kind,tags,content,created_at:Math.floor(Date.now()/1000)},key)}});
const a=generateSecretKey(),b=generateSecretKey();
let invite=await call('/admin/invite',{admin:true,method:'POST',body:{}});
await call('/api/join',{key:a,method:'POST',body:{name:'Member A',token:invite.token}});
invite=await call('/api/invites',{key:a,method:'POST',body:{label:'Member B',commandId:crypto.randomUUID()}});
await call('/api/join',{key:b,method:'POST',body:{name:'Member B',token:invite.token}});
await publish(a,3,[['p',getPublicKey(b)]]);
await publish(b,1,[],'Hello from Member B, a fixture post');
if(link)await publish(a,10090,[['p',agent,'wizard-social']]);
console.log(JSON.stringify({ready:true,network,portal:portalA,linked:link,passphrase,members:{a:{name:'Member A',pubkey:getPublicKey(a),ncryptsec:nip49.encrypt(a,passphrase)},b:{name:'Member B',pubkey:getPublicKey(b)}}}));
const stop=async()=>{await portal.close().catch(()=>{});await mf.dispose().catch(()=>{});process.exit(0)};
for(const sig of ['SIGINT','SIGTERM'])process.on(sig,stop);
