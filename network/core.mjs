import {verifyEvent,matchFilter} from 'nostr-tools';
import {sha256} from '@noble/hashes/sha2.js';
import {bytesToHex} from '@noble/hashes/utils.js';
import {CHANNEL_KINDS,AGENT_KINDS,PARAM_REPLACEABLE,KIND_AGENT_LINK,checkChannelEvent,agentKeys,dTag} from './channels.mjs';
export const hash=s=>bytesToHex(sha256(new TextEncoder().encode(s)));
export const now=()=>Math.floor(Date.now()/1000);
export const fail=(code,message)=>Object.assign(new Error(message),{code});
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
export const randomToken=()=>bytesToHex(crypto.getRandomValues(new Uint8Array(24)));
export function createNetwork(db,origin,broadcast=()=>{}){
 const mode='private';
 db.exec(`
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
 // Channels (wizard-os#1089): a member may link agent keys (kind 10090) that publish channel events for them.
 function agentOwner(pk){
  if(!hex(pk)||member(pk))return null;
  for(const r of db.prepare('SELECT pubkey,json FROM events WHERE kind=? AND deleted=0 AND instr(json,?)>0').all(KIND_AGENT_LINK,'"'+pk+'"'))
   if(member(r.pubkey)&&agentKeys(JSON.parse(r.json)).includes(pk))return r.pubkey;
  return null;
 }
 const actor=pk=>member(pk)?{pubkey:pk,owner:pk,agent:false}:(o=>o?{pubkey:pk,owner:o,agent:true}:null)(agentOwner(pk));
 const wsUrl=origin.replace(/^http/,'ws')+'/relay';
 function invite(label='Friend',role='member'){
  const token=randomToken();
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
 const clientIp=req=>req.ip||'unknown';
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
  const who=actor(pk);
  if(!who||e?.pubkey!==pk)throw fail(403,'Only your own member identity can publish.');
  if(!validEvent(e)||![0,1,3,5,7,10000,...CHANNEL_KINDS].includes(e.kind))throw fail(400,'Invalid or unsupported Nostr event.');
  if(who.agent&&!AGENT_KINDS.includes(e.kind))throw fail(403,'A linked agent publishes only channels and finds.');
  if(CHANNEL_KINDS.includes(e.kind))checkChannelEvent(e,fail,k=>!!member(k));
  if(db.prepare('SELECT 1 FROM events WHERE id=?').get(e.id))return 'duplicate: already stored';
  if(db.prepare('SELECT 1 FROM tombstones WHERE id=? AND pubkey=?').get(e.id,pk))throw fail(400,'blocked: deleted event');
  if(e.kind===0){let p;try{p=JSON.parse(e.content)}catch{throw fail(400,'Invalid profile')};if(!p||typeof p.name!=='string'||!p.name.trim()||p.name.length>60||typeof(p.about??'')!=='string'||(p.about??'').length>500)throw fail(400,'Invalid profile');}
  if(e.kind===1&&!e.content.trim())throw fail(400,'Write something first.');
  if(e.kind===7&&e.content!=='+')throw fail(400,'Only likes are supported.');
  limit('post:'+pk,90);
  db.exec('BEGIN IMMEDIATE');
  try{
   if([0,3,10000,KIND_AGENT_LINK].includes(e.kind)){
    const old=db.prepare('SELECT id,created_at FROM events WHERE pubkey=? AND kind=? AND deleted=0 ORDER BY created_at DESC,id ASC LIMIT 1').get(pk,e.kind);
    if(old&&(old.created_at>e.created_at||(old.created_at===e.created_at&&old.id<e.id)))throw fail(400,'Newer settings already exist. Retry.');
    db.prepare('UPDATE events SET deleted=1 WHERE pubkey=? AND kind=?').run(pk,e.kind);
   }
   if(PARAM_REPLACEABLE.includes(e.kind)){
    // Replaceable per (author, kind, d tag): the newest definition or subscription wins.
    const d=dTag(e),same=db.prepare('SELECT id,created_at,json FROM events WHERE pubkey=? AND kind=? AND deleted=0').all(pk,e.kind).filter(r=>dTag(JSON.parse(r.json))===d);
    if(same.some(old=>old.created_at>e.created_at||(old.created_at===e.created_at&&old.id<e.id)))throw fail(400,'Newer settings already exist. Retry.');
    for(const old of same)db.prepare('UPDATE events SET deleted=1 WHERE id=?').run(old.id);
   }
   if(e.kind===5)for(const t of e.tags.filter(t=>t[0]==='e'&&hex(t[1]))){db.prepare('INSERT OR IGNORE INTO tombstones VALUES(?,?)').run(t[1],pk);db.prepare('UPDATE events SET deleted=1 WHERE id=? AND pubkey=?').run(t[1],pk)}
   db.prepare('INSERT INTO events VALUES(?,?,?,?,?,0)').run(e.id,e.pubkey,e.kind,e.created_at,JSON.stringify(e));
   if(e.kind===0){const p=JSON.parse(e.content);db.prepare('UPDATE members SET name=?,about=? WHERE pubkey=?').run(p.name.trim(),(p.about||'').slice(0,500),pk)}
   db.exec('COMMIT');
  }catch(err){db.exec('ROLLBACK');throw err}
  broadcast(e);
  return '';
 }

 function request(req){
 const path=new URL(req.url,'http://local').pathname;
 const reply=(status,body)=>({status,body});
 limit('http:'+clientIp(req),1500);
   if(path.startsWith('/api/')){
    const raw=req.body||'';let body={};if(raw){try{body=JSON.parse(raw)}catch{throw fail(400,'Invalid JSON')}}
    const pk=authenticate(req,raw);
    if(path==='/api/join'&&req.method==='POST'){
     limit('join:'+clientIp(req),50);
     if(member(pk))return reply(200,{member:member(pk)});
     const name=typeof body.name==='string'?body.name.trim():'';
     if(!name||name.length>60||typeof body.token!=='string'||body.token.length>100)throw fail(400,'Enter your name and a valid invitation.');
     db.exec('BEGIN IMMEDIATE');try{
      const inv=db.prepare('SELECT * FROM invites WHERE hash=?').get(hash(body.token));
      if(!inv||inv.used_by||inv.expires<now())throw fail(403,'This invitation is invalid, expired, or already claimed. Ask for a fresh one.');
      db.prepare('INSERT INTO members(pubkey,name,role,joined) VALUES(?,?,?,?)').run(pk,name,inv.role,now());
      db.prepare('UPDATE invites SET used_by=? WHERE hash=?').run(pk,inv.hash);db.exec('COMMIT');
     }catch(e){db.exec('ROLLBACK');throw e}
     return reply(201,{member:member(pk)});
    }
    const who=actor(pk);
    // Channels (wizard-os#1089): members and their linked agents read and publish over HTTP, for agents without a socket.
    if(who&&path==='/api/query'&&req.method==='POST')return reply(200,{events:query(body.filters)});
    if(who&&path==='/api/events'&&req.method==='POST'){const result=publish(body.event,pk);return reply(200,{ok:true,id:body.event.id,message:result})}
    if(who?.agent&&path==='/api/members'&&req.method==='GET')return reply(200,{members:db.prepare('SELECT pubkey,name,about,joined FROM members ORDER BY joined').all(),agent:{pubkey:pk,owner:who.owner}});
    const m=member(pk);if(!m)throw fail(403,who?'A linked agent can only read and publish channel events.':'This identity has not joined yet. Open an invitation to join.');
    if(path==='/api/me'&&req.method==='GET')return reply(200,{member:m});
    if(path==='/api/members'&&req.method==='GET')return reply(200,{members:db.prepare('SELECT pubkey,name,about,joined FROM members ORDER BY joined').all()});
    if(path==='/api/preferences'){
     if(req.method==='GET')return reply(200,JSON.parse(db.prepare('SELECT json FROM preferences WHERE pubkey=?').get(pk)?.json||'{"saved":[]}'));
     if(req.method==='PUT'){
      if(!Array.isArray(body.saved)||body.saved.length>1000||body.saved.some(x=>!hex(x)))throw fail(400,'Invalid saved list');
      const p={saved:[...new Set(body.saved)]};db.prepare('INSERT INTO preferences VALUES(?,?) ON CONFLICT(pubkey) DO UPDATE SET json=excluded.json').run(pk,JSON.stringify(p));return reply(200,p);
     }
    }
    if(path==='/api/invites'&&m.role==='owner'){
     if(req.method==='POST'){
      const commandId=body.commandId,label=String(body.label||'Friend').slice(0,60);
      if(typeof commandId!=='string'||!/^[a-f0-9-]{36}$/.test(commandId))throw fail(400,'A stable command ID is required.');
      db.prepare('DELETE FROM commands WHERE expires<?').run(now());
      const prior=db.prepare('SELECT * FROM commands WHERE id=?').get(commandId);
      if(prior){if(prior.pubkey!==pk||prior.label!==label)throw fail(409,'Command identity mismatch.');return reply(200,JSON.parse(prior.response));}
      limit('invites:'+pk,20);db.exec('BEGIN IMMEDIATE');let result;
      try{result=invite(label);db.prepare('INSERT INTO commands VALUES(?,?,?,?,?)').run(commandId,pk,label,JSON.stringify(result),now()+14*86400);db.exec('COMMIT')}catch(e){db.exec('ROLLBACK');throw e}
      return reply(201,result);
     }
     if(req.method==='GET'){
      const invitations=db.prepare('SELECT response FROM commands WHERE (pubkey=? OR pubkey=?) AND expires>? ORDER BY rowid DESC').all(pk,'bootstrap-owner',now()).map(row=>JSON.parse(row.response)).filter(x=>db.prepare('SELECT hash FROM invites WHERE hash=? AND used_by IS NULL AND expires>?').get(hash(x.token),now()));
      return reply(200,{invites:invitations});
     }
    }
    if(path==='/api/export'&&req.method==='GET')return reply(200,{events:db.prepare('SELECT json FROM events WHERE pubkey=? AND deleted=0 ORDER BY created_at,id').all(pk).map(row=>JSON.parse(row.json)),profile:m});
    throw fail(404,'Not found.');
   }

 throw fail(404,'Not found.');
 }
 return {db,member,actor,invite,query,publish,authenticate,validEvent,limit,request,wsUrl};
}
