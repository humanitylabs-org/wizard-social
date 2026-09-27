import {createNetwork,now,fail,hash,randomToken} from './core.mjs';
import {matchFilter} from 'nostr-tools';
const VERSION='0.2.0';
const headers={'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff','referrer-policy':'no-referrer','x-wizard-protocol':'1'};
const json=(v,status=200,extra={})=>new Response(JSON.stringify(v),{status,headers:{...headers,...extra}});
export default {fetch(request,env){return env.NETWORK.get(env.NETWORK.idFromName('network-v1')).fetch(request)}};
export class SocialNetwork {
 constructor(state,env){
  this.state=state;this.env=env;this.boot=crypto.randomUUID();
  const sql=state.storage.sql;
  this.db={exec(s){if(['BEGIN IMMEDIATE','COMMIT','ROLLBACK'].includes(s))return;sql.exec(s)},prepare(s){return {get(...a){return [...sql.exec(s,...a)][0]},all(...a){return [...sql.exec(s,...a)]},run(...a){return sql.exec(s,...a)}}}};
  this.net=createNetwork(this.db,env.NETWORK_ORIGIN,e=>this.broadcast(e));
  this.db.exec('CREATE TABLE IF NOT EXISTS edge_rates(key TEXT PRIMARY KEY,n INTEGER NOT NULL,until INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS portal_origins(origin TEXT PRIMARY KEY,pubkey TEXT NOT NULL)');
 }
 rate(key,max){const t=now();this.db.prepare('DELETE FROM edge_rates WHERE until<?').run(t);const r=this.db.prepare('SELECT n,until FROM edge_rates WHERE key=?').get(key);if(r&&r.n>=max)throw fail(429,'Rate limit; retry later.');this.db.prepare('INSERT INTO edge_rates VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET n=excluded.n,until=excluded.until').run(key,(r?.n||0)+1,r?.until||t+60)}
 cors(request){const o=request.headers.get('origin');const allowed=String(this.env.PORTAL_ORIGINS||'').split(',').map(s=>s.trim()).filter(Boolean);if(o&&!allowed.includes(o)&&!this.db.prepare('SELECT 1 FROM portal_origins WHERE origin=?').get(o)){let valid=false;try{const v=new URL(o);valid=v.origin===o&&(v.protocol==='https:'||(v.protocol==='http:'&&['127.0.0.1','localhost'].includes(v.hostname)))}catch{}if(!valid||!['/api/portal/register','/api/join'].includes(new URL(request.url).pathname))throw fail(403,'Portal origin is not registered on this network.');}return o?{'access-control-allow-origin':o,'vary':'Origin','access-control-allow-headers':'Authorization,Content-Type','access-control-allow-methods':'GET,POST,PUT,OPTIONS'}:{}}
 async fetch(request){
  let cors={};try{
   cors=this.cors(request);const u=new URL(request.url);if(u.origin!==this.env.NETWORK_ORIGIN)throw fail(403,'Network origin mismatch.');
   if(request.method==='OPTIONS')return new Response(null,{status:204,headers:cors});
   this.rate('http:'+(request.headers.get('cf-connecting-ip')||'local'),1500);
   if(u.pathname==='/health')return json({ok:true,version:VERSION,protocol:1,storage:'durable-object-sqlite',mode:'private'},200,cors);
   if(u.pathname==='/api/config')return json({name:'Wizard Social',mode:'private',relay:this.net.wsUrl,networkApi:this.env.NETWORK_ORIGIN,version:VERSION,protocol:1,inviteOnly:true},200,cors);
   if(u.pathname==='/relay'&&request.headers.get('upgrade')?.toLowerCase()==='websocket'){
    if(this.state.getWebSockets().length>=100)throw fail(429,'Too many connections');
    const pair=new WebSocketPair();const c={pk:null,challenge:randomToken(),subs:[],opened:now(),rateAt:now(),rateCount:0};
    this.state.acceptWebSocket(pair[1]);pair[1].serializeAttachment(c);this.state.waitUntil(this.state.storage.setAlarm(Date.now()+31000));pair[1].send(JSON.stringify(['AUTH',c.challenge]));
    return new Response(null,{status:101,webSocket:pair[0]});
   }
   if(u.pathname==='/relay')return json({name:'Wizard Social',supported_nips:[1,2,9,11,25,42,98],version:VERSION,limitation:{auth_required:true,restricted_writes:true,max_message_length:32768,max_limit:1000}},200,cors);
   if(Number(request.headers.get('content-length')||0)>2_000_000)throw fail(413,'Request too large');
   const admin=u.pathname.startsWith('/admin/');let raw='';if(request.body){const reader=request.body.getReader(),parts=[];let size=0;while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>(admin?2_000_000:24000)){await reader.cancel();throw fail(413,'Request too large')}parts.push(value)}const b=new Uint8Array(size);let i=0;for(const p of parts){b.set(p,i);i+=p.length}raw=new TextDecoder().decode(b)}
   if(admin){
    const token=request.headers.get('authorization')||'';
    if(!this.env.ADMIN_TOKEN||hash(token)!==hash('Bearer '+this.env.ADMIN_TOKEN))throw fail(403,'Not authorized');
    if(u.pathname==='/admin/status'&&request.method==='GET')return json({boot:this.boot,sockets:this.state.getWebSockets().length},200,cors);
    if(u.pathname==='/admin/export'&&request.method==='GET')return json(this.snapshot(),200,cors);
    if(u.pathname==='/admin/import'&&request.method==='POST'){
     const data=JSON.parse(raw);this.importSnapshot(data);return json({ok:true,counts:this.counts()},200,cors);
    }
    if(u.pathname==='/admin/invite'&&request.method==='POST'){
     if(this.db.prepare('SELECT COUNT(*) AS n FROM members').get().n)throw fail(409,'Use owner-signed invitations after enrollment.');
     return json(this.net.invite('Owner','owner'),201,cors);
    }
    throw fail(404,'Not found');
   }
   const req={url:u.pathname+u.search,method:request.method,headers:{authorization:request.headers.get('authorization')||''},ip:request.headers.get('cf-connecting-ip')||'local',body:raw};
   const result=this.state.storage.transactionSync(()=>{
    if(u.pathname==='/api/portal/register'&&request.method==='POST'){const pk=this.net.authenticate(req,raw);if(!this.net.member(pk))throw fail(403,'Membership required');const o=request.headers.get('origin');if(!o)throw fail(400,'Portal Origin required');this.rate('origins:'+pk,20);this.db.prepare('INSERT OR IGNORE INTO portal_origins VALUES(?,?)').run(o,pk);return {status:200,body:{ok:true}};}
    const r=this.net.request(req);if(u.pathname==='/api/join'&&r.status<300&&request.headers.get('origin'))this.db.prepare('INSERT OR IGNORE INTO portal_origins VALUES(?,?)').run(request.headers.get('origin'),r.body.member.pubkey);return r;});return json(result.body,result.status,cors);
  }catch(e){return json({error:e.code?e.message:'Network request failed'},e.code||500,cors)}
 }
 send(ws,msg){try{ws.send(JSON.stringify(msg))}catch{try{ws.close(1011,'Reconnect')}catch{}}}
 webSocketMessage(ws,message){let msg;try{
  if(typeof message!=='string'||new TextEncoder().encode(message).length>32768)throw fail(400,'Message too large');
  const c=ws.deserializeAttachment();if(!c)throw fail(401,'Reconnect');
  if(now()-c.rateAt>=60){c.rateAt=now();c.rateCount=0}if(++c.rateCount>500)throw fail(429,'Rate limit');ws.serializeAttachment(c);
  msg=JSON.parse(message);if(!Array.isArray(msg))throw fail(400,'Invalid message');const [type,id,...rest]=msg;
  if(type==='AUTH'){
   const e=id,t=k=>e.tags.filter(x=>x[0]===k);
   if(!this.net.validEvent(e)||e.kind!==22242||e.content!==''||Math.abs(e.created_at-now())>60||t('challenge').length!==1||t('challenge')[0][1]!==c.challenge||t('relay').length!==1||t('relay')[0][1]!==this.net.wsUrl||!this.net.member(e.pubkey)||(c.pk&&c.pk!==e.pubkey)){this.send(ws,['OK',e?.id||'',false,'restricted: members only']);return}
   c.pk=e.pubkey;ws.serializeAttachment(c);this.send(ws,['OK',e.id,true,'']);return;
  }
  if(!c.pk||!this.net.member(c.pk)){if(type==='REQ')this.send(ws,['CLOSED',id,'auth-required: member authentication']);else if(type==='EVENT')this.send(ws,['OK',id?.id||'',false,'auth-required: member authentication']);else throw fail(401,'Authenticate first');return}
  if(type==='EVENT'){this.rate('post:'+c.pk,90);const result=this.state.storage.transactionSync(()=>this.net.publish(id,c.pk));this.send(ws,['OK',id.id,true,result]);return}
  if(type==='CLOSE'){c.subs=c.subs.filter(x=>x[0]!==id);ws.serializeAttachment(c);return}
  if(type==='REQ'){
   if(typeof id!=='string'||!id||id.length>64||(!c.subs.some(x=>x[0]===id)&&c.subs.length>=16))throw fail(400,'Invalid subscription');
   const events=this.net.query(rest);c.subs=c.subs.filter(x=>x[0]!==id);c.subs.push([id,rest]);if(new TextEncoder().encode(JSON.stringify(c)).length>1900)throw fail(400,'Subscription filters exceed portable relay limit');ws.serializeAttachment(c);
   for(const e of events)this.send(ws,['EVENT',id,e]);this.send(ws,['EOSE',id]);return;
  }
  throw fail(400,'Unsupported message');
 }catch(e){if(msg?.[0]==='EVENT')this.send(ws,['OK',msg[1]?.id||'',false,e.code?e.message:'Event rejected']);else this.send(ws,['NOTICE',e.code?e.message:'Invalid message'])}}
 async alarm(){let pending=false;for(const ws of this.state.getWebSockets()){const c=ws.deserializeAttachment();if(!c?.pk){if(!c||now()-c.opened>=30){try{ws.close(1008,'Authentication timeout')}catch{}}else pending=true;}}if(pending)await this.state.storage.setAlarm(Date.now()+31000)}
 webSocketClose(ws,code,reason){try{ws.close(code,reason)}catch{}}
 webSocketError(ws){try{ws.close(1011,'Reconnect')}catch{}}
 broadcast(e){for(const ws of this.state.getWebSockets()){const c=ws.deserializeAttachment();if(!c?.pk||!this.net.member(c.pk))continue;for(const[id,filters]of c.subs)if(filters.some(f=>matchFilter(f,e)))this.send(ws,['EVENT',id,e])}}
 counts(){return Object.fromEntries(['members','events','invites','tombstones','preferences','commands'].map(t=>[t,this.db.prepare(`SELECT COUNT(*) AS n FROM ${t}`).get().n]))}
 snapshot(){return {format:1,tables:Object.fromEntries(['members','events','invites','tombstones','preferences','commands'].map(t=>[t,this.db.prepare(`SELECT * FROM ${t}`).all()]))}}
 importSnapshot(data){
  const cols={members:['pubkey','name','about','role','joined'],events:['id','pubkey','kind','created_at','json','deleted'],invites:['hash','label','role','expires','used_by','created'],tombstones:['id','pubkey'],preferences:['pubkey','json'],commands:['id','pubkey','label','response','expires']};
  if(data.format!==1||!data.tables||Object.keys(cols).some(t=>!Array.isArray(data.tables[t])))throw fail(400,'Invalid snapshot');
  if(Object.values(this.counts()).some(n=>n))throw fail(409,'Import requires an empty network');
  for(const r of data.tables.events){const e=JSON.parse(r.json);if(!this.net.validEvent(e)||e.id!==r.id||e.pubkey!==r.pubkey||e.kind!==r.kind||e.created_at!==r.created_at||![0,1].includes(r.deleted))throw fail(400,'Invalid signed event in snapshot')}
  this.state.storage.transactionSync(()=>{for(const[t,keys]of Object.entries(cols))for(const row of data.tables[t])this.db.prepare(`INSERT INTO ${t} (${keys.join(',')}) VALUES (${keys.map(()=>'?').join(',')})`).run(...keys.map(k=>row[k]??null))});
 }
}
