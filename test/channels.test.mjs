// Channels on the relay (humanitylabs-org/wizard-os#1089 step 3): agent links, channel definitions,
// subscriptions and pooled finds. Runs the same network core the Cloudflare worker uses, on a scratch SQLite.
import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {randomUUID} from 'node:crypto';
import {generateSecretKey,getPublicKey,finalizeEvent} from 'nostr-tools';
import {createNetwork,hash} from '../network/core.mjs';
const origin='http://network.test';
const key=()=>{const sk=generateSecretKey();return {sk,pk:getPublicKey(sk)}};
let clock=Math.floor(Date.now()/1000)-30;
const ev=(k,kind,tags=[],content='')=>finalizeEvent({kind,tags,content,created_at:++clock},k.sk);
function call(net,k,path,method='GET',body){const raw=body===undefined?'':JSON.stringify(body);const tags=[['u',origin+path],['method',method],['nonce',randomUUID()]];if(raw)tags.push(['payload',hash(raw)]);
 const auth=finalizeEvent({kind:27235,tags,content:'',created_at:Math.floor(Date.now()/1000)},k.sk);
 try{return net.request({url:path,method,headers:{authorization:'Nostr '+Buffer.from(JSON.stringify(auth)).toString('base64')},ip:'t',body:raw})}catch(e){return {status:e.code||500,body:{error:e.message}}}}
const code=fn=>{try{fn();return 200}catch(e){return e.code||500}};
const channel=(name,extra={})=>JSON.stringify({name,focus:'Short travel footage',visibility:'friends',query:'travel footage',match_threshold:.6,substance_threshold:.45,questions:[],youtube:[],...extra});
test('agents publish channels and finds for their members; members subscribe; everything else is refused',()=>{
 const net=createNetwork(new DatabaseSync(':memory:'),origin);
 const a=key(),b=key(),agentA=key(),agentB=key(),stranger=key();
 assert.equal(call(net,a,'/api/join','POST',{token:net.invite('Owner','owner').token,name:'Member A'}).status,201);
 assert.equal(call(net,b,'/api/join','POST',{token:net.invite('B').token,name:'Member B'}).status,201);
 // Not linked yet: an agent key is nobody.
 assert.equal(code(()=>net.publish(ev(agentA,30090,[['d','travel']],channel('Travel footage')),agentA.pk)),403);
 assert.equal(call(net,agentA,'/api/query','POST',{filters:[{kinds:[30090]}]}).status,403);
 // A member links an agent; it may not name a member key.
 assert.equal(code(()=>net.publish(ev(a,10090,[['p',b.pk]]),a.pk)),400);
 net.publish(ev(a,10090,[['p',agentA.pk,'wizard-signal']]),a.pk);
 net.publish(ev(b,10090,[['p',agentB.pk,'wizard-signal']]),b.pk);
 assert.deepEqual(net.actor(agentA.pk),{pubkey:agentA.pk,owner:a.pk,agent:true});
 assert.equal(net.actor(stranger.pk),null);
 // The agent publishes its member's channel; a newer definition replaces the old one per d tag.
 net.publish(ev(agentA,30090,[['d','travel'],['name','Travel footage']],channel('Travel')),agentA.pk);
 const def=ev(agentA,30090,[['d','travel'],['name','Travel footage']],channel('Travel footage'));net.publish(def,agentA.pk);
 net.publish(ev(agentA,30090,[['d','memes']],channel('Memes',{visibility:'public'})),agentA.pk);
 const defs=net.query([{kinds:[30090],authors:[agentA.pk]}]);
 assert.deepEqual(defs.map(e=>JSON.parse(e.content).name).sort(),['Memes','Travel footage']);
 assert.equal(code(()=>net.publish(ev(agentA,30090,[['d','x']],channel('Private',{visibility:'private'})),agentA.pk)),400);
 // Agents only publish channel kinds; posts, follows and subscriptions stay with the person's own key.
 assert.equal(code(()=>net.publish(ev(agentA,1,[],'hello'),agentA.pk)),403);
 const addr=`30090:${agentA.pk}:travel`;
 assert.equal(code(()=>net.publish(ev(agentB,30091,[['d',addr],['a',addr],['status','on']]),agentB.pk)),403);
 net.publish(ev(b,30091,[['d',addr],['a',addr],['status','on']]),b.pk);
 // B's agent pools a find into A's channel; A's agent reads it over HTTP (no socket needed).
 const item={id:'x:900',platform:'x',author:'finder',text:'TEST FIXTURE travel clip',url:'https://x.com/finder/status/900'};
 assert.equal(code(()=>net.publish(ev(agentB,4090,[['a',addr],['i','x:901']],JSON.stringify({item,scores:{match:.9,substance:.8}})),agentB.pk)),400);
 const find=ev(agentB,4090,[['a',addr],['i','x:900'],['r',item.url]],JSON.stringify({item,scores:{match:.9,substance:.8}}));
 assert.equal(call(net,agentB,'/api/events','POST',{event:find}).status,200);
 const got=call(net,agentA,'/api/query','POST',{filters:[{kinds:[4090],'#a':[addr]},{kinds:[30091],'#a':[addr]}]});
 assert.equal(got.status,200);assert.deepEqual(got.body.events.map(e=>e.kind).sort(),[30091,4090]);
 const roster=call(net,agentA,'/api/members');assert.equal(roster.status,200);assert.equal(roster.body.agent.owner,a.pk);assert.equal(roster.body.members.length,2);
 assert.equal(call(net,agentA,'/api/me').status,403);
 assert.equal(call(net,agentA,'/api/invites','POST',{label:'x',commandId:randomUUID()}).status,403);
 // Unlinking takes effect at once.
 net.publish(ev(a,10090,[]),a.pk);
 assert.equal(net.actor(agentA.pk),null);
 assert.equal(code(()=>net.publish(ev(agentA,30090,[['d','travel']],channel('Again')),agentA.pk)),403);
 // Existing kinds behave as before.
 net.publish(ev(a,1,[],'A normal post'),a.pk);
 assert.equal(net.query([{kinds:[1]}]).length,1);
});
