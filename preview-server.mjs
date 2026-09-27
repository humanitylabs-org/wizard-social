import http from 'node:http';
import {DatabaseSync} from 'node:sqlite';
import {mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {createHash,randomBytes} from 'node:crypto';
import {verifyEvent} from 'nostr-tools';
import {fileURLToPath} from 'node:url';
import {buildPreview,publicUrl,tweetId} from './preview-fetch.mjs';
const hash=s=>createHash('sha256').update(s).digest('hex');
const now=()=>Math.floor(Date.now()/1000);
const fail=(code,message)=>Object.assign(Error(message),{code});
export function embedDocument(id,theme,origin,embedOrigin='https://social-embed.wizard001.com'){
 const nonce=randomBytes(18).toString('base64');
 const csp=`default-src 'none'; script-src 'nonce-${nonce}' https://platform.twitter.com https://cdn.syndication.twimg.com; style-src 'unsafe-inline'; img-src https://*.twimg.com data:; connect-src https://*.twitter.com https://*.twimg.com https://*.x.com; frame-src https://platform.twitter.com https://syndication.twitter.com; base-uri 'none'; form-action 'none'; frame-ancestors ${origin}; sandbox allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox`;
 const html=`<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body{margin:0;background:transparent;color:${theme==='light'?'#24221f':'#ece6dc'};font:13px system-ui}#tweet{width:100%;min-height:1px}.twitter-tweet{margin:0!important}a{color:inherit}</style></head><body><div id="tweet"></div><script nonce="${nonce}">
 if(location.origin!==${JSON.stringify(embedOrigin)})throw Error('Wrong embed origin');
 const tell=(state,height)=>parent.postMessage({type:'wizard-tweet',id:'${id}',state,height},${JSON.stringify(origin)});
 let done=false;const report=()=>tell('ready',Math.ceil(document.body.scrollHeight));
 const timer=setTimeout(()=>{if(!done)tell('blocked')},14000);
 window.loadTweet=()=>{twttr.widgets.createTweet('${id}',document.getElementById('tweet'),{theme:'${theme}',dnt:true,conversation:'none',align:'center'}).then(el=>{if(!el){tell('blocked');return}done=true;clearTimeout(timer);report();new ResizeObserver(report).observe(document.body)}).catch(()=>tell('blocked'))};
 const s=document.createElement('script');s.src='https://platform.twitter.com/widgets.js';s.onload=window.loadTweet;s.onerror=()=>tell('blocked');document.body.append(s);
 </script></body></html>`;
 return {html,csp};
}
export function createPreviewServer({socialDb=process.env.SOCIAL_DB,cacheDir=process.env.PREVIEW_DATA_DIR,origin=process.env.PUBLIC_ORIGIN||'https://social.wizard001.com',port=Number(process.env.PORT||9164),embedOrigin=process.env.EMBED_ORIGIN||'https://social-embed.wizard001.com',fetchPreview=buildPreview}={}){
 if(new URL(embedOrigin).origin===new URL(origin).origin)throw Error('Embed origin must be separate from identity origin');
 mkdirSync(cacheDir,{recursive:true,mode:0o700});const members=new DatabaseSync(socialDb,{readOnly:true});const db=new DatabaseSync(join(cacheDir,'previews.sqlite'));
 db.exec('PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS previews(url TEXT PRIMARY KEY,json TEXT NOT NULL,expires INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS auth_used(id TEXT PRIMARY KEY,expires INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS tickets(token TEXT PRIMARY KEY,pubkey TEXT NOT NULL,tweet TEXT NOT NULL,expires INTEGER NOT NULL);');
 const inFlight=new Map(),rates=new Map();let requests=0;
 function auth(req){
  const raw=req.headers.authorization||'';if(!raw.startsWith('Nostr ')||raw.length>12000)throw fail(401,'Sign in to load previews.');let e;try{e=JSON.parse(Buffer.from(raw.slice(6),'base64').toString());if(e.kind!==27235||e.content!==''||!Number.isSafeInteger(e.created_at)||Math.abs(e.created_at-now())>60||!Array.isArray(e.tags)||e.tags.length>16||!e.tags.every(t=>Array.isArray(t)&&t.every(x=>typeof x==='string'&&x.length<4096))||!verifyEvent(e))throw Error()}catch{throw fail(401,'Invalid authorization.');}
  const tags=k=>e.tags.filter(t=>t[0]===k);if(tags('u').length!==1||tags('u')[0][1]!==origin+req.url||tags('method').length!==1||tags('method')[0][1]!==req.method)throw fail(401,'Authorization target mismatch.');
  if(!members.prepare('SELECT 1 FROM members WHERE pubkey=?').get(e.pubkey))throw fail(403,'Membership required.');
  db.prepare('DELETE FROM auth_used WHERE expires<?').run(now());try{db.prepare('INSERT INTO auth_used VALUES(?,?)').run(e.id,now()+125)}catch{throw fail(401,'Authorization already used.')}
  let rate=rates.get(e.pubkey);if(!rate||rate.until<now()){rate={count:0,until:now()+60};rates.set(e.pubkey,rate)}if(++rate.count>120)throw fail(429,'Try again shortly.');return e.pubkey;
 }
 const headers={'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'",'X-Frame-Options':'DENY'};
 const json=(res,status,obj)=>{res.writeHead(status,headers);res.end(JSON.stringify(obj))};
 const server=http.createServer(async(req,res)=>{try{
  if(req.url.length>4096)throw fail(414,'URL too long');const u=new URL(req.url,origin);
  if(req.method!=='GET')throw fail(405,'GET only');
  if(req.headers.origin&&req.headers.origin!==origin)throw fail(403,'Origin not allowed');
  if(u.pathname==='/health')return json(res,200,{ok:true,service:'wizard-social-previews',version:1});
  if(++requests%100===0){db.prepare('DELETE FROM tickets WHERE expires<?').run(now());db.prepare('DELETE FROM previews WHERE expires<?').run(now()-86400);for(const[k,v]of rates)if(v.until<now())rates.delete(k)}
  if(u.pathname==='/embed/tweet'){
   if(req.headers['x-wizard-social-surface']!=='embed'&&!(embedOrigin.startsWith('http://127.0.0.1:')&&req.headers.host===new URL(embedOrigin).host))throw fail(403,'Use the isolated embed origin');
   const token=u.searchParams.get('token')||'';if(!/^[A-Za-z0-9_-]{32}$/.test(token))throw fail(403,'Expired embed');
   const ticket=db.prepare('SELECT * FROM tickets WHERE token=? AND expires>?').get(hash(token),now());if(!ticket||!members.prepare('SELECT 1 FROM members WHERE pubkey=?').get(ticket.pubkey))throw fail(403,'Expired embed');
   const {html,csp}=embedDocument(ticket.tweet,u.searchParams.get('theme')==='light'?'light':'dark',origin,embedOrigin);res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Content-Security-Policy':csp,'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'});res.end(html);return;
  }
  if(!['/api/preview','/api/preview-embed'].includes(u.pathname))throw fail(404,'Not found');const pk=auth(req);
  let url;try{url=publicUrl(u.searchParams.get('url')).href}catch{throw fail(400,'This link cannot be previewed.')}
  if(u.pathname==='/api/preview-embed'){
   const id=tweetId(url);if(!id)throw fail(400,'Use an X post link');const token=randomBytes(24).toString('base64url');db.prepare('INSERT INTO tickets VALUES(?,?,?,?)').run(hash(token),pk,id,now()+300);return json(res,200,{src:embedOrigin+'/embed/tweet?token='+token,tweetId:id});
  }
  const cached=db.prepare('SELECT json FROM previews WHERE url=? AND expires>?').get(url,now());if(cached)return json(res,200,JSON.parse(cached.json));
  if(!inFlight.has(url)){
   if(inFlight.size>=6)throw fail(503,'Previews are busy. Try again shortly.');
   const job=(async()=>{let result;try{result=await fetchPreview(url)}catch{result={type:'link',url,site:new URL(url).hostname,title:'',description:'',image:null,unavailable:true,tweetId:tweetId(url)}}
    db.prepare('INSERT INTO previews VALUES(?,?,?) ON CONFLICT(url) DO UPDATE SET json=excluded.json,expires=excluded.expires').run(url,JSON.stringify(result),now()+(result.unavailable?120:86400));db.prepare('DELETE FROM previews WHERE url IN (SELECT url FROM previews ORDER BY expires DESC LIMIT -1 OFFSET 500)').run();return result})();inFlight.set(url,job);job.finally(()=>inFlight.delete(url)).catch(()=>{});
  }
  return json(res,200,await inFlight.get(url));
 }catch(e){json(res,e.code||500,{error:e.code?e.message:'Preview temporarily unavailable.'})}});
 server.requestTimeout=15000;server.headersTimeout=10000;
 return {server,db,listen:()=>new Promise(r=>server.listen(port,'127.0.0.1',r)),close:()=>new Promise(r=>server.close(()=>{members.close();db.close();r()}))};
}
if(process.argv[1]===fileURLToPath(import.meta.url)){const app=createPreviewServer();await app.listen();console.log('Wizard Social previews listening on loopback');}
