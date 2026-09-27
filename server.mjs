import http from 'node:http';
import {readFileSync, mkdirSync, existsSync} from 'node:fs';
import {resolve, join} from 'node:path';
import {randomBytes, createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {WebSocketServer} from 'ws';
import {verifyEvent, matchFilter} from 'nostr-tools';
import {fileURLToPath} from 'node:url';

const ROOT=fileURLToPath(new URL('.',import.meta.url));
export const hash=s=>createHash('sha256').update(s).digest('hex');
const now=()=>Math.floor(Date.now()/1000);
const fail=(code,message)=>Object.assign(new Error(message),{code});
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
export function createApp({dataDir=process.env.DATA_DIR||join(ROOT,'data'),origin=process.env.PUBLIC_ORIGIN||'http://127.0.0.1:9160',mode=process.env.NETWORK_MODE||'private',port=Number(process.env.PORT||9160)}={}){
 if(!['private','public'].includes(mode))throw Error('Invalid network mode');
 mkdirSync(dataDir,{recursive:true,mode:0o700});
 const db=new DatabaseSync(join(dataDir,'social.sqlite'));
 db.exec(`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;
 CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS members(pubkey TEXT PRIMARY KEY,name TEXT NOT NULL,about TEXT NOT NULL DEFAULT '',role TEXT NOT NULL DEFAULT 'member',joined INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS invites(hash TEXT PRIMARY KEY,label TEXT NOT NULL,role TEXT NOT NULL,expires INTEGER NOT NULL,used_by TEXT,created INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,pubkey TEXT NOT NULL,kind INTEGER NOT NULL,created_at INTEGER NOT NULL,json TEXT NOT NULL,deleted INTEGER NOT NULL DEFAULT 0);
 CREATE INDEX IF NOT EXISTS event_time ON events(created_at DESC,id);
 CREATE INDEX IF NOT EXISTS event_author_kind ON events(pubkey,kind);
 CREATE TABLE IF NOT EXISTS tombstones(id TEXT NOT NULL,pubkey TEXT NOT NULL,PRIMARY KEY(id,pubkey));
 CREATE TABLE IF NOT EXISTS auth_used(id TEXT PRIMARY KEY,expires INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS preferences(pubkey TEXT PRIMARY KEY,json TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS commands(id TEXT PRIMARY KEY,pubkey TEXT NOT NULL,label TEXT NOT NULL,response TEXT NOT NULL,expires INTEGER NOT NULL);
 `);
 const stored=db.prepare('SELECT value FROM meta WHERE key=?').get('mode');
 if(stored&&stored.value!==mode)throw Error('Privacy mode is immutable for this database. Use a new data directory.');
 db.prepare('INSERT OR IGNORE INTO meta VALUES(?,?)').run('mode',mode);
 const member=pk=>db.prepare('SELECT * FROM members WHERE pubkey=?').get(pk);
 const wsUrl=origin.replace(/^http/,'ws')+'/relay';
 function invite(label='Friend',role='member'){
  const token=randomBytes(24).toString('base64url');
  db.prepare('INSERT INTO invites VALUES(?,?,?,?,NULL,?)').run(hash(token),String(label).slice(0,60),role,now()+14*86400,now());
  return {token,url:origin+'/#invite='+token,label,expires:now()+14*86400};
 }
 function validEvent(e){
  return e&&typeof e==='object'&&typeof e.content==='string'&&e.content.length<=12000&&Number.isSafeInteger(e.created_at)&&e.created_at>=0&&e.created_at<=now()+120&&Array.isArray(e.tags)&&e.tags.length<=128&&e.tags.every(t=>Array.isArray(t)&&t.length<=8&&t.every(x=>typeof x==='string'&&x.length<=2048))&&verifyEvent(e);
 }
 function authenticate(req,body=''){
  const v=req.headers.authorization||'';if(!v.startsWith('Nostr ')||v.length>12000)throw fail(401,'Sign in to continue.');
  let e;try{e=JSON.parse(Buffer.from(v.slice(6),'base64').toString())}catch{throw fail(401,'Invalid authorization.');}
  if(!validEvent(e)||e.kind!==27235||Math.abs(e.created_at-now())>60||e.content!=='')throw fail(401,'Invalid or expired authorization.');
  const tags=k=>e.tags.filter(t=>t[0]===k);
  if(tags('u').length!==1||tags('u')[0][1]!==origin+req.url||tags('method').length!==1||tags('method')[0][1]!==req.method)throw fail(401,'Authorization target mismatch.');
  if(body&&(tags('payload').length!==1||tags('payload')[0][1]!==hash(body)))throw fail(401,'Authorization payload mismatch.');
  db.prepare('DELETE FROM auth_used WHERE expires<?').run(now());
  try{db.prepare('INSERT INTO auth_used VALUES(?,?)').run(e.id,now()+125)}catch{throw fail(401,'Authorization was already used. Retry.');}
  return e.pubkey;
 }
 const rates=new Map();
 function limit(key,max,seconds=60){
  const t=now();let r=rates.get(key);if(!r||r.until<t){r={count:0,until:t+seconds};rates.set(key,r)}
  if(++r.count>max)throw fail(429,'A little too fast. Try again shortly.');
  if(rates.size>5000)for(const [k,v]of rates)if(v.until<t)rates.delete(k);
 }
 const clients=new Set();
 const clientIp=req=>/^[a-fA-F0-9:.]{3,80}$/.test(req.headers['x-wizard-social-client']||'')?req.headers['x-wizard-social-client']:req.socket.remoteAddress;
 function query(filters){
  if(!Array.isArray(filters)||!filters.length||filters.length>8)throw fail(400,'Invalid filters');
  const output=new Map();
  for(const f of filters){
   if(!f||typeof f!=='object'||Array.isArray(f)||Object.keys(f).length>12)throw fail(400,'Invalid filter');
   for(const [k,v]of Object.entries(f)){
    if(['ids','authors','kinds'].includes(k)||k.startsWith('#')){if(!Array.isArray(v)||v.length>200||v.some(x=>k==='kinds'?!Number.isSafeInteger(x):typeof x!=='string'||x.length>2048))throw fail(400,'Invalid filter values');}
    else if(['since','until','limit'].includes(k)&&(!Number.isSafeInteger(v)||v<0))throw fail(400,'Invalid filter range');
   }
   const clauses=['deleted=0'],args=[];
   for(const k of ['authors','ids','kinds'])if(f[k]?.length){const col={authors:'pubkey',ids:'id',kinds:'kind'}[k];clauses.push(`${col} IN (${f[k].map(()=>'?').join(',')})`);args.push(...f[k]);}
   if(f.since!=null){clauses.push('created_at>=?');args.push(f.since)}if(f.until!=null){clauses.push('created_at<=?');args.push(f.until)}
   const rows=db.prepare(`SELECT json FROM events WHERE ${clauses.join(' AND ')} ORDER BY created_at DESC,id ASC LIMIT 10000`).all(...args);
   let count=0;const cap=Math.min(f.limit??500,1000);
   for(const r of rows){if(count>=cap)break;const e=JSON.parse(r.json);if(matchFilter(f,e)){output.set(e.id,e);count++}}
  }
  return [...output.values()].sort((a,b)=>b.created_at-a.created_at||a.id.localeCompare(b.id));
 }
 function publish(e,pk){
  if(!member(pk)||e?.pubkey!==pk)throw fail(403,'Only your own member identity can publish.');
  if(!validEvent(e)||![0,1,3,5,7,10000].includes(e.kind))throw fail(400,'Invalid or unsupported Nostr event.');
  if(db.prepare('SELECT 1 FROM events WHERE id=?').get(e.id))return 'duplicate: already stored';
  if(db.prepare('SELECT 1 FROM tombstones WHERE id=? AND pubkey=?').get(e.id,pk))throw fail(400,'blocked: deleted event');
  if(e.kind===0){let p;try{p=JSON.parse(e.content)}catch{throw fail(400,'Invalid profile')};if(!p||typeof p.name!=='string'||!p.name.trim()||p.name.length>60||typeof(p.about??'')!=='string'||(p.about??'').length>500)throw fail(400,'Invalid profile');}
  if(e.kind===1&&!e.content.trim())throw fail(400,'Write something first.');
  if(e.kind===7&&e.content!=='+')throw fail(400,'Only likes are supported.');
  limit('post:'+pk,90);
  db.exec('BEGIN IMMEDIATE');
  try{
   if([0,3,10000].includes(e.kind)){
    const old=db.prepare('SELECT id,created_at FROM events WHERE pubkey=? AND kind=? AND deleted=0 ORDER BY created_at DESC,id ASC LIMIT 1').get(pk,e.kind);
    if(old&&(old.created_at>e.created_at||(old.created_at===e.created_at&&old.id<e.id)))throw fail(400,'Newer settings already exist. Retry.');
    db.prepare('UPDATE events SET deleted=1 WHERE pubkey=? AND kind=?').run(pk,e.kind);
   }
   if(e.kind===5)for(const t of e.tags.filter(t=>t[0]==='e'&&hex(t[1]))){db.prepare('INSERT OR IGNORE INTO tombstones VALUES(?,?)').run(t[1],pk);db.prepare('UPDATE events SET deleted=1 WHERE id=? AND pubkey=?').run(t[1],pk)}
   db.prepare('INSERT INTO events VALUES(?,?,?,?,?,0)').run(e.id,e.pubkey,e.kind,e.created_at,JSON.stringify(e));
   if(e.kind===0){const p=JSON.parse(e.content);db.prepare('UPDATE members SET name=?,about=? WHERE pubkey=?').run(p.name.trim(),(p.about||'').slice(0,500),pk)}
   db.exec('COMMIT');
  }catch(err){db.exec('ROLLBACK');throw err}
  for(const c of clients)if((mode==='public'||c.pk)&&c.ws.readyState===1)for(const [id,filters]of c.subs)if(filters.some(f=>matchFilter(f,e)))send(c,['EVENT',id,e]);
  return '';
 }
 const common={
  'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
  'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
  'Permissions-Policy':'camera=(), microphone=(), geolocation=()',
 };
 const json=(res,code,value)=>{res.writeHead(code,{...common,'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(value))};
 async function bodyOf(req){let body='';for await(const b of req){body+=b;if(Buffer.byteLength(body)>24000)throw fail(413,'Request too large.')}return body;}
 const server=http.createServer(async(req,res)=>{
  try{
   const path=new URL(req.url,'http://local').pathname;
   if(req.headers.origin&&req.headers.origin!==origin)throw fail(403,'Origin not allowed.');
   limit('http:'+clientIp(req),1500);
   if(req.method==='GET'&&path==='/health')return json(res,200,{ok:true,version:'0.1.0',mode});
   if(req.method==='GET'&&path==='/relay'){
    res.writeHead(200,{...common,'Content-Type':'application/nostr+json','Access-Control-Allow-Origin':'*'});res.end(JSON.stringify({name:'Wizard Social',description:'An invitation-only network for shared discoveries. '+(mode==='private'?'Member-only read and write.':'Public read, member-only write.'),supported_nips:[1,2,9,11,25,42],software:'wizard-social',version:'0.1.0',limitation:{auth_required:mode==='private',restricted_writes:true,max_message_length:32768,max_subscriptions:16,max_limit:1000}}));return;
   }
   if(req.method==='GET'&&path==='/api/config')return json(res,200,{name:'Wizard Social',mode,relay:wsUrl,version:'0.1.0',inviteOnly:true});
   if(path.startsWith('/api/')){
    const raw=await bodyOf(req);let body={};if(raw){try{body=JSON.parse(raw)}catch{throw fail(400,'Invalid JSON')}}
    const pk=authenticate(req,raw);
    if(path==='/api/join'&&req.method==='POST'){
     limit('join:'+clientIp(req),50);
     if(member(pk))return json(res,200,{member:member(pk)});
     const name=typeof body.name==='string'?body.name.trim():'';
     if(!name||name.length>60||typeof body.token!=='string'||body.token.length>100)throw fail(400,'Enter your name and a valid invitation.');
     db.exec('BEGIN IMMEDIATE');try{
      const inv=db.prepare('SELECT * FROM invites WHERE hash=?').get(hash(body.token));
      if(!inv||inv.used_by||inv.expires<now())throw fail(403,'This invitation is invalid, expired, or already claimed. Ask for a fresh one.');
      db.prepare('INSERT INTO members(pubkey,name,role,joined) VALUES(?,?,?,?)').run(pk,name,inv.role,now());
      db.prepare('UPDATE invites SET used_by=? WHERE hash=?').run(pk,inv.hash);db.exec('COMMIT');
     }catch(e){db.exec('ROLLBACK');throw e}
     return json(res,201,{member:member(pk)});
    }
    const m=member(pk);if(!m)throw fail(403,'This identity has not joined yet. Open an invitation to join.');
    if(path==='/api/me'&&req.method==='GET')return json(res,200,{member:m});
    if(path==='/api/members'&&req.method==='GET')return json(res,200,{members:db.prepare('SELECT pubkey,name,about,joined FROM members ORDER BY joined').all()});
    if(path==='/api/preferences'){
     if(req.method==='GET')return json(res,200,JSON.parse(db.prepare('SELECT json FROM preferences WHERE pubkey=?').get(pk)?.json||'{"saved":[]}'));
     if(req.method==='PUT'){
      if(!Array.isArray(body.saved)||body.saved.length>1000||body.saved.some(x=>!hex(x)))throw fail(400,'Invalid saved list');
      const p={saved:[...new Set(body.saved)]};db.prepare('INSERT INTO preferences VALUES(?,?) ON CONFLICT(pubkey) DO UPDATE SET json=excluded.json').run(pk,JSON.stringify(p));return json(res,200,p);
     }
    }
    if(path==='/api/invites'&&m.role==='owner'){
     if(req.method==='POST'){
      const commandId=body.commandId,label=String(body.label||'Friend').slice(0,60);
      if(typeof commandId!=='string'||!/^[a-f0-9-]{36}$/.test(commandId))throw fail(400,'A stable command ID is required.');
      db.prepare('DELETE FROM commands WHERE expires<?').run(now());
      const prior=db.prepare('SELECT * FROM commands WHERE id=?').get(commandId);
      if(prior){if(prior.pubkey!==pk||prior.label!==label)throw fail(409,'Command identity mismatch.');return json(res,200,JSON.parse(prior.response));}
      limit('invites:'+pk,20);db.exec('BEGIN IMMEDIATE');let result;
      try{result=invite(label);db.prepare('INSERT INTO commands VALUES(?,?,?,?,?)').run(commandId,pk,label,JSON.stringify(result),now()+14*86400);db.exec('COMMIT')}catch(e){db.exec('ROLLBACK');throw e}
      return json(res,201,result);
     }
     if(req.method==='GET'){
      const invitations=db.prepare('SELECT response FROM commands WHERE (pubkey=? OR pubkey=?) AND expires>? ORDER BY rowid DESC').all(pk,'bootstrap-owner',now()).map(row=>JSON.parse(row.response)).filter(x=>db.prepare('SELECT hash FROM invites WHERE hash=? AND used_by IS NULL AND expires>?').get(hash(x.token),now()));
      return json(res,200,{invites:invitations});
     }
    }
    if(path==='/api/export'&&req.method==='GET')return json(res,200,{events:db.prepare('SELECT json FROM events WHERE pubkey=? AND deleted=0 ORDER BY created_at,id').all(pk).map(row=>JSON.parse(row.json)),profile:m});
    throw fail(404,'Not found.');
   }
   if(!['GET','HEAD'].includes(req.method))throw fail(405,'Method not allowed.');
   const assets={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/manifest.webmanifest':'manifest.webmanifest','/sw.js':'sw.js','/icon.svg':'icon.svg','/icon-192.png':'icon-192.png','/icon-512.png':'icon-512.png','/share':'index.html'};
   const file=assets[path];if(!file)throw fail(404,'Not found.');
   const mime=file.endsWith('.html')?'text/html; charset=utf-8':file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.webmanifest')?'application/manifest+json':file.endsWith('.svg')?'image/svg+xml':'image/png';
   const data=readFileSync(join(ROOT,'dist',file));res.writeHead(200,{...common,'Content-Type':mime,'Cache-Control':'no-cache'});res.end(req.method==='HEAD'?undefined:data);
  }catch(e){json(res,e.code||500,{error:e.code?e.message:'Something went wrong. Your draft is safe; please retry.'});if(!e.code)console.error('request failure',e.stack)}
 });
 const wss=new WebSocketServer({noServer:true,maxPayload:32768,perMessageDeflate:false});
 const send=(c,x)=>{if(c.ws.readyState!==1)return;if(c.ws.bufferedAmount>1024*1024){c.ws.close(1013,'Slow connection');return}c.ws.send(JSON.stringify(x))};
 server.on('upgrade',(req,socket,head)=>{
  if(req.url!=='/relay'||(req.headers.origin&&req.headers.origin!==origin)||clients.size>=200){socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');return;}
  try{limit('ws:'+clientIp(req),100);if([...clients].filter(c=>c.ip===clientIp(req)).length>=24)throw fail(429,'Too many connections')}catch{socket.destroy();return}
  wss.handleUpgrade(req,socket,head,ws=>wss.emit('connection',ws,req));
 });
 wss.on('connection',(ws,req)=>{
  const c={ws,pk:null,ip:clientIp(req),challenge:randomBytes(24).toString('hex'),subs:new Map(),alive:true};clients.add(c);send(c,['AUTH',c.challenge]);
  const authTimer=setTimeout(()=>{if(mode==='private'&&!c.pk)ws.close(1008,'Authentication required')},30000);authTimer.unref();
  ws.on('pong',()=>c.alive=true);
  ws.on('message',data=>{
   let msg;try{
    limit('msg:'+(c.pk||c.challenge),500);msg=JSON.parse(data.toString());if(!Array.isArray(msg))throw fail(400,'Invalid message');
    const [type,id,...rest]=msg;
    if(type==='AUTH'){
     const e=id;
     if(!validEvent(e)||e.kind!==22242||e.content!==''||Math.abs(e.created_at-now())>60||e.tags.filter(t=>t[0]==='challenge').length!==1||e.tags.find(t=>t[0]==='challenge')?.[1]!==c.challenge||e.tags.filter(t=>t[0]==='relay').length!==1||e.tags.find(t=>t[0]==='relay')?.[1]!==wsUrl||!member(e.pubkey)){send(c,['OK',e?.id||'',false,'restricted: invited members only']);return;}
     if(c.pk&&c.pk!==e.pubkey)throw fail(403,'Identity cannot change on this connection');c.pk=e.pubkey;clearTimeout(authTimer);send(c,['OK',e.id,true,'']);return;
    }
    if(type==='EVENT'){if(!c.pk){send(c,['OK',id?.id||'',false,'auth-required: sign in']);return}const message=publish(id,c.pk);send(c,['OK',id.id,true,message]);return;}
    if(type==='CLOSE'){c.subs.delete(id);return;}
    if(type==='REQ'){
     if(typeof id!=='string'||!id||id.length>64)throw fail(400,'Invalid subscription id');
     if(mode==='private'&&!c.pk){send(c,['CLOSED',id,'auth-required: invited members only']);return}
     if(!c.subs.has(id)&&c.subs.size>=16){send(c,['CLOSED',id,'rate-limited: too many subscriptions']);return}
     const ev=query(rest);c.subs.set(id,rest);for(const e of ev)send(c,['EVENT',id,e]);send(c,['EOSE',id]);return;
    }
    throw fail(400,'Unsupported message');
   }catch(e){if(msg?.[0]==='EVENT')send(c,['OK',msg[1]?.id||'',false,e.code?e.message:'Event rejected']);else send(c,['NOTICE',e.code?e.message:'Invalid message']);}
  });
  ws.on('error',e=>console.warn('relay transport error',e.message));ws.on('close',()=>{clearTimeout(authTimer);clients.delete(c);rates.delete('msg:'+c.challenge)});
 });
 const heartbeat=setInterval(()=>{for(const c of clients){if(!c.alive){c.ws.terminate();continue}c.alive=false;c.ws.ping()}},25000);heartbeat.unref();
 return {server,db,invite,query,publish,member,mode,origin,wsUrl,listen:()=>new Promise(r=>server.listen(port,'127.0.0.1',r)),close:()=>new Promise(r=>{clearInterval(heartbeat);for(const c of clients)c.ws.terminate();wss.close();server.close(()=>{db.close();r()})})};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const app=createApp();app.listen().then(()=>console.log(JSON.stringify({ready:true,origin:app.origin,mode:app.mode,port:process.env.PORT||9160})));
 for(const sig of ['SIGINT','SIGTERM'])process.on(sig,()=>app.close().then(()=>process.exit(0)));
}
