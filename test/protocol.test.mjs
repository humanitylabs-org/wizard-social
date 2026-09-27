import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {WebSocket} from 'ws';
import {generateSecretKey,getPublicKey,finalizeEvent} from 'nostr-tools';
import {createApp,hash} from '../server.mjs';
const key=()=>{const sk=generateSecretKey();return {sk,pk:getPublicKey(sk)}};
const event=(k,kind,content='',tags=[])=>finalizeEvent({kind,content,tags,created_at:Math.floor(Date.now()/1000)},k.sk);
async function request(app,k,path,method='GET',body,extra={}){const raw=body===undefined?'':JSON.stringify(body),tags=[['u',app.origin+path],['method',method],['nonce',randomUUID()]];if(raw)tags.push(['payload',hash(raw)]);const auth=event(k,27235,'',tags);const headers={Connection:'close',Authorization:'Nostr '+Buffer.from(JSON.stringify(auth)).toString('base64'),...extra};if(raw)headers['Content-Type']='application/json';const res=await fetch(app.origin+path,{method,headers,...(raw?{body:raw}:{})});return {status:res.status,data:await res.json(),auth,headers,raw};}
async function client(app,k=null){const ws=new WebSocket(app.wsUrl),messages=[];ws.on('message',x=>messages.push(JSON.parse(x.toString())));await new Promise((r,j)=>{ws.once('open',r);ws.once('error',j)});const wait=async fn=>{for(let i=0;i<200;i++){const n=messages.findIndex(fn);if(n>=0)return messages.splice(n,1)[0];await new Promise(r=>setTimeout(r,10))}throw Error('Message timeout '+JSON.stringify(messages))};if(k){const a=await wait(x=>x[0]==='AUTH');const e=event(k,22242,'',[['relay',app.wsUrl],['challenge',a[1]]]);ws.send(JSON.stringify(['AUTH',e]));const ok=await wait(x=>x[0]==='OK'&&x[1]===e.id);assert.equal(ok[2],true)}return {ws,wait,messages,send:x=>ws.send(JSON.stringify(x)),close:()=>ws.close()};}
const scratch=process.env.TMPDIR||'/home/telos/.hermes/cache/scratch';
test('private network complete protocol journey, replay/privacy gates, durable state',async()=>{
 const dir=mkdtempSync(join(scratch,'social-test-'));let app=createApp({dataDir:dir,origin:'http://127.0.0.1:9161',port:9161});await app.listen();
 let clients=[];
 try{
  const a=key(),b=key(),outsider=key();const owner=app.invite('QA owner','owner'),member=app.invite('QA member');
  assert.equal((await request(app,a,'/api/join','POST',{token:owner.token,name:'QA Alpha'})).status,201);
  assert.equal((await request(app,b,'/api/join','POST',{token:member.token,name:'QA Beta'})).status,201);
  assert.equal((await request(app,outsider,'/api/join','POST',{token:member.token,name:'QA outsider'})).status,403);
  assert.equal((await request(app,outsider,'/api/members')).status,403);
  assert.equal((await request(app,b,'/api/invites','POST',{label:'No'})).status,404);
  const commandId=randomUUID();const issued=await request(app,a,'/api/invites','POST',{label:'Allowed',commandId});assert.equal(issued.status,201);const retried=await request(app,a,'/api/invites','POST',{label:'Allowed',commandId});assert.equal(retried.status,200);assert.equal(issued.data.token,retried.data.token);
  assert.equal((await fetch(app.origin+'/api/members')).status,401);
  const q=await request(app,a,'/api/me');assert.equal(q.status,200);
  assert.equal((await fetch(app.origin+'/api/me',{headers:q.headers})).status,401);
  const tampered=await request(app,a,'/api/me','GET',undefined,{Origin:'https://evil.example'});assert.equal(tampered.status,403);
  const ca=await client(app,a),cb=await client(app,b),anon=await client(app);clients=[ca,cb,anon];
  anon.send(['REQ','secret',{kinds:[1]}]);assert.match((await anon.wait(x=>x[0]==='CLOSED'))[2],/auth-required/);
  cb.send(['REQ','live',{kinds:[1,7,3,5]}]);await cb.wait(x=>x[0]==='EOSE');
  const post=event(a,1,'A real shared link\n\nhttps://example.com/first',[['r','https://example.com/first']]);
  ca.send(['EVENT',post]);assert.equal((await ca.wait(x=>x[0]==='OK'&&x[1]===post.id))[2],true);assert.equal((await cb.wait(x=>x[0]==='EVENT'&&x[2].id===post.id))[2].content,post.content);
  ca.send(['EVENT',post]);assert.equal((await ca.wait(x=>x[0]==='OK'&&x[1]===post.id))[2],true);assert.equal(app.query([{ids:[post.id]}]).length,1);
  const forged={...post,id:'0'.repeat(64),content:'tampered'};ca.send(['EVENT',forged]);assert.equal((await ca.wait(x=>x[0]==='OK'&&x[1]===forged.id))[2],false);
  const stolen=event(b,1,'Wrong identity');ca.send(['EVENT',stolen]);assert.equal((await ca.wait(x=>x[0]==='OK'&&x[1]===stolen.id))[2],false);
  const reply=event(b,1,'Worth reading',[['e',post.id,app.wsUrl,'root'],['p',a.pk]]);cb.send(['EVENT',reply]);assert.equal((await cb.wait(x=>x[0]==='OK'&&x[1]===reply.id))[2],true);
  const like=event(b,7,'+',[['e',post.id],['p',a.pk]]);cb.send(['EVENT',like]);assert.equal((await cb.wait(x=>x[0]==='OK'&&x[1]===like.id))[2],true);
  const follow=event(b,3,'',[['p',a.pk]]);cb.send(['EVENT',follow]);assert.equal((await cb.wait(x=>x[0]==='OK'&&x[1]===follow.id))[2],true);
  assert.deepEqual((await request(app,b,'/api/preferences','PUT',{saved:[post.id]})).data.saved,[post.id]);
  assert.deepEqual((await request(app,a,'/api/preferences')).data.saved,[]);
  const removal=event(b,5,'',[['e',post.id]]);cb.send(['EVENT',removal]);assert.equal((await cb.wait(x=>x[0]==='OK'&&x[1]===removal.id))[2],true);assert.equal(app.query([{ids:[post.id]}]).length,1);
  for(const c of clients)c.close();clients=[];await app.close();
  app=createApp({dataDir:dir,origin:'http://127.0.0.1:9161',port:9161});await app.listen();assert.equal(app.query([{ids:[post.id]}]).length,1);assert.equal(app.member(a.pk).name,'QA Alpha');assert.deepEqual((await request(app,b,'/api/preferences')).data.saved,[post.id]);
  const c=await client(app,a);clients=[c];const del=event(a,5,'',[['e',post.id]]);c.send(['EVENT',del]);assert.equal((await c.wait(x=>x[0]==='OK'&&x[1]===del.id))[2],true);assert.equal(app.query([{ids:[post.id]}]).length,0);
  console.log('VERIFIED private: join, one-use invite, owner-only invites, auth, live cross-user post/reply/like/follow, replay/tamper/outsider rejection, private saves, restart, author-only deletion');
 }finally{for(const c of clients)c.close();await app.close();rmSync(dir,{recursive:true,force:true})}
});
test('public-read variant is independently usable, writes remain restricted, privacy cannot flip',async()=>{
 const dir=mkdtempSync(join(scratch,'social-public-test-'));const app=createApp({dataDir:dir,origin:'http://127.0.0.1:9162',port:9162,mode:'public'});await app.listen();let clients=[];
 try{const k=key(),inv=app.invite();await request(app,k,'/api/join','POST',{token:inv.token,name:'QA Public'});const post=event(k,1,'Public test');app.publish(post,k.pk);const c=await client(app);clients=[c];c.send(['REQ','public',{kinds:[1]}]);assert.equal((await c.wait(x=>x[0]==='EVENT'))[2].id,post.id);const denied=event(k,1,'No auth');c.send(['EVENT',denied]);assert.equal((await c.wait(x=>x[0]==='OK'))[2],false);assert.throws(()=>createApp({dataDir:dir,mode:'private'}),/immutable/);console.log('VERIFIED public-read with authenticated writes and immutable database visibility');}
 finally{for(const c of clients)c.close();await app.close();rmSync(dir,{recursive:true,force:true})}
});
