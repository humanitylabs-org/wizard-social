import {build} from 'esbuild';
import {Miniflare} from 'miniflare';
import assert from 'node:assert/strict';
import {generateSecretKey,getPublicKey,finalizeEvent} from 'nostr-tools';
import {hash} from '../network/core.mjs';
import WebSocket from 'ws';
import {readFileSync} from 'node:fs';
await build({entryPoints:['network/worker.mjs'],outfile:'artifacts/network-worker.mjs',bundle:true,format:'esm',platform:'browser',target:'es2022'});
const live=process.env.LIVE_NETWORK;
const origin=live||'http://network.test',portalA=live?'http://127.0.0.1:9170':'http://one.test',portalB=live?'http://127.0.0.1:9171':'http://two.test';
const adminToken=live?readFileSync(process.env.ADMIN_TOKEN_FILE,'utf8').trim():'test-only-admin';
const mf=live?{dispatchFetch:fetch,dispose:async()=>{}}:new Miniflare({workers:[{name:'network',modules:true,scriptPath:'artifacts/network-worker.mjs',compatibilityDate:'2025-01-01',compatibilityFlags:['nodejs_compat'],durableObjects:{NETWORK:{className:'SocialNetwork',useSQLite:true}},bindings:{NETWORK_ORIGIN:origin,PORTAL_ORIGINS:portalA+','+portalB,ADMIN_TOKEN:'test-only-admin'}}]});
const sk=generateSecretKey(),sk2=generateSecretKey(),pk=getPublicKey(sk);
const sign=(key,kind,tags=[],content='')=>finalizeEvent({kind,tags,content,created_at:Math.floor(Date.now()/1000)},key);
async function req(path,{key=sk,method='GET',body,portal=portalA,admin=false}={}){const raw=body?JSON.stringify(body):'';const tags=[['u',origin+path],['method',method],['nonce',crypto.randomUUID()]];if(raw)tags.push(['payload',hash(raw)]);return mf.dispatchFetch(origin+path,{method,headers:{origin:portal,authorization:admin?'Bearer '+adminToken:'Nostr '+Buffer.from(JSON.stringify(sign(key,27235,tags))).toString('base64'),...(raw?{'content-type':'application/json'}:{})},...(raw?{body:raw}:{})})}
async function socket(key,portal){let ws;if(live){ws=new WebSocket(origin.replace(/^http/,'ws')+'/relay',{origin:portal})}else{const r=await mf.dispatchFetch(origin+'/relay',{headers:{upgrade:'websocket',origin:portal}});assert.equal(r.status,101);ws=r.webSocket;ws.accept();}const messages=[];ws.addEventListener('message',e=>messages.push(JSON.parse(e.data)));const wait=async fn=>{for(let i=0;i<200;i++){const at=messages.findIndex(fn);if(at>=0)return messages.splice(at,1)[0];await new Promise(r=>setTimeout(r,10))}throw Error('WS timeout '+JSON.stringify(messages))};const challenge=await wait(m=>m[0]==='AUTH');ws.send(JSON.stringify(['AUTH',sign(key,22242,[['relay',origin.replace('http','ws')+'/relay'],['challenge',challenge[1]]])]));await wait(m=>m[0]==='OK'&&m[2]===true);return{ws,wait}}
try{
 let r=await req('/admin/invite',{admin:true,method:'POST',body:{}});assert.equal(r.status,201,await r.clone().text());let invite=await r.json();
 r=await req('/api/join',{method:'POST',body:{name:'First tester',token:invite.token}});assert.equal(r.status,201,await r.clone().text());
 r=await req('/api/invites',{method:'POST',body:{label:'Second tester',commandId:crypto.randomUUID()}});assert.equal(r.status,201);invite=await r.json();
 r=await req('/api/join',{key:sk2,portal:portalB,method:'POST',body:{name:'Second tester',token:invite.token}});assert.equal(r.status,201);
 assert.equal((await req('/api/members',{key:generateSecretKey()})).status,403);
 assert.equal((await req('/api/members',{portal:'http://evil.test'})).status,403);
 const a=await socket(sk,portalA),b=await socket(sk2,portalB);b.ws.send(JSON.stringify(['REQ','feed',{kinds:[1],limit:10}]));await b.wait(m=>m[0]==='EOSE');
 const post=sign(sk,1,[],'A real signed note across two origins');a.ws.send(JSON.stringify(['EVENT',post]));assert.equal((await a.wait(m=>m[0]==='OK'&&m[1]===post.id))[2],true);assert.equal((await b.wait(m=>m[0]==='EVENT'))[2].id,post.id);
 b.ws.close();const c=await socket(sk2,portalB);c.ws.send(JSON.stringify(['REQ','history',{kinds:[1],limit:10}]));assert.equal((await c.wait(m=>m[0]==='EVENT'))[2].id,post.id);await c.wait(m=>m[0]==='EOSE');
 const reply=sign(sk2,1,[['e',post.id,'','root']],'Reply from second portal');c.ws.send(JSON.stringify(['EVENT',reply]));assert.equal((await c.wait(m=>m[0]==='OK'&&m[1]===reply.id))[2],true);
 const snapshot=await (await req('/admin/export',{admin:true})).json();assert.equal(snapshot.tables.events.length,2);assert.equal(snapshot.tables.members.length,2);
 assert.equal((await req('/admin/import',{admin:true,method:'POST',body:snapshot})).status,409);
 a.ws.close();c.ws.close();console.log('PASS: '+(live?'LIVE Cloudflare':'local workerd')+' SQLite DO; two origins, NIP42/98 membership, note/reply, reconnect history, denied outsider/origin, exact snapshot');
}finally{await mf.dispose()}
