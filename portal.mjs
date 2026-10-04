import http from 'node:http';
import {readFileSync,mkdirSync,existsSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {DatabaseSync} from 'node:sqlite';
import {createHash,randomBytes} from 'node:crypto';
import {verifyEvent} from 'nostr-tools';
import {buildPreview,publicUrl,tweetId} from './preview-fetch.mjs';
import {embedDocument} from './preview-server.mjs';
const ROOT=fileURLToPath(new URL('.',import.meta.url)),hash=s=>createHash('sha256').update(s).digest('hex'),now=()=>Math.floor(Date.now()/1000),fail=(code,message)=>Object.assign(Error(message),{code});
const VERSION=existsSync(join(ROOT,'release.json'))?JSON.parse(readFileSync(join(ROOT,'release.json'),'utf8')).version:'0.2.1';
export function createPortal({origin=process.env.PUBLIC_ORIGIN,networkApi=process.env.NETWORK_API,embedOrigin=process.env.EMBED_ORIGIN||'',privateOrigin=process.env.PRIVATE_ORIGIN||'',basePath=process.env.BASE_PATH||'',dataDir=process.env.DATA_DIR||join(ROOT,'data'),port=Number(process.env.PORT||9160),host=process.env.BIND_HOST||'127.0.0.1',fetchPreview=buildPreview}={}){
 for(const v of [origin,networkApi,...(embedOrigin?[embedOrigin]:[]),...(privateOrigin?[privateOrigin]:[])]){const u=new URL(v);if(u.origin!==v||u.username||u.password||!(['https:'].includes(u.protocol)||(u.protocol==='http:'&&['127.0.0.1','localhost'].includes(u.hostname))))throw Error('Use HTTPS origins (or localhost for testing)')}
 if((privateOrigin&&!basePath)||(!privateOrigin&&basePath)||!/^$|^\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)*$/.test(basePath))throw Error('Private origin and a simple absolute base path must be configured together');
 if(embedOrigin===origin)throw Error('Embed origin must be isolated from key storage');
 mkdirSync(dataDir,{recursive:true,mode:0o700});const db=new DatabaseSync(join(dataDir,'portal.sqlite'));
 db.exec('PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS preferences(pubkey TEXT PRIMARY KEY,json TEXT NOT NULL); CREATE TABLE IF NOT EXISTS auth_used(id TEXT PRIMARY KEY,expires INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS previews(url TEXT PRIMARY KEY,json TEXT NOT NULL,expires INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS tickets(token TEXT PRIMARY KEY,pubkey TEXT NOT NULL,tweet TEXT NOT NULL,expires INTEGER NOT NULL);');
 const inFlight=new Map(),rates=new Map();
 const common={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Permissions-Policy':'camera=(), microphone=(), geolocation=()','Content-Security-Policy':`default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self' ${networkApi} ${networkApi.replace(/^http/,'ws')}; frame-src ${embedOrigin||"'none'"}; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`};
 const json=(res,status,value)=>{res.writeHead(status,{...common,'Content-Type':'application/json'});res.end(JSON.stringify(value))};
 const surface=req=>req.headers['x-forwarded-prefix']===basePath&&privateOrigin?{origin:privateOrigin,base:privateOrigin+basePath}:{origin,base:origin};
 function rate(pk){const t=now();let r=rates.get(pk);if(!r||r.until<t)rates.set(pk,r={count:0,until:t+60});if(++r.count>150)throw fail(429,'Try again shortly');if(rates.size>1000)for(const[k,v]of rates)if(v.until<t)rates.delete(k)}
 async function authenticate(req,raw){
  const value=req.headers.authorization||'';let e;
  try{if(!value.startsWith('Nostr ')||value.length>12000)throw Error();e=JSON.parse(Buffer.from(value.slice(6),'base64'));if(e.kind!==27235||e.content!==''||Math.abs(e.created_at-now())>60||!Array.isArray(e.tags)||e.tags.length>16||!verifyEvent(e))throw Error()}catch{throw fail(401,'Invalid authorization')}
  const tag=k=>e.tags.filter(t=>t[0]===k),requestSurface=surface(req);if(tag('u').length!==1||tag('u')[0][1]!==requestSurface.base+req.url||tag('method').length!==1||tag('method')[0][1]!==req.method||(raw&&(tag('payload').length!==1||tag('payload')[0][1]!==hash(raw))))throw fail(401,'Authorization target mismatch');
  db.prepare('DELETE FROM auth_used WHERE expires<?').run(now());try{db.prepare('INSERT INTO auth_used VALUES(?,?)').run(e.id,now()+125)}catch{throw fail(401,'Authorization already used')}
  rate(e.pubkey);
  const proof=req.headers['x-network-authorization'];if(typeof proof!=='string'||proof.length>12000)throw fail(401,'Network membership proof required');
  const r=await fetch(networkApi+'/api/me',{headers:{authorization:proof},signal:AbortSignal.timeout(8000),redirect:'error'});if(!r.ok)throw fail(r.status===401?401:403,'Network membership not confirmed');
  const member=(await r.json()).member;if(member?.pubkey!==e.pubkey)throw fail(403,'Network identity mismatch');return e.pubkey;
 }
 const server=http.createServer(async(req,res)=>{try{
  if(req.url.length>4096)throw fail(414,'URL too long');const requestSurface=surface(req),u=new URL(req.url,requestSurface.base);
  if(req.headers.origin&&req.headers.origin!==requestSurface.origin)throw fail(403,'Origin not allowed');
  if(u.pathname==='/embed/tweet'){
   if(!embedOrigin||(req.headers.host!==new URL(embedOrigin).host&&req.headers['x-wizard-social-surface']!=='embed'))throw fail(403,'Use isolated embed origin');
   const token=u.searchParams.get('token')||'';if(!/^[A-Za-z0-9_-]{32}$/.test(token))throw fail(403,'Expired embed');
   const t=db.prepare('SELECT * FROM tickets WHERE token=? AND expires>?').get(hash(token),now());if(!t)throw fail(403,'Expired embed');
   const parentOrigin=privateOrigin&&u.searchParams.get('parent')===privateOrigin?privateOrigin:origin;const {html,csp}=embedDocument(t.tweet,u.searchParams.get('theme')==='light'?'light':'dark',parentOrigin,embedOrigin);res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Content-Security-Policy':csp,'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'});return res.end(html);
  }
  if(req.method==='GET'&&u.pathname==='/health')return json(res,200,{ok:true,version:VERSION,protocol:1,role:'personal-portal',networkApi});
  if(req.method==='GET'&&u.pathname==='/api/config')return json(res,200,{name:'Wizard Social',mode:'private',networkApi,relay:networkApi.replace(/^http/,'ws')+'/relay',embedOrigin,portalBase:requestSurface.base,version:VERSION,protocol:1,inviteOnly:true});
  if(u.pathname.startsWith('/api/')){
   let raw='';for await(const b of req){raw+=b;if(Buffer.byteLength(raw)>24000)throw fail(413,'Request too large')}
   const pk=await authenticate(req,raw);
   if(u.pathname==='/api/preferences'){
    if(req.method==='GET')return json(res,200,JSON.parse(db.prepare('SELECT json FROM preferences WHERE pubkey=?').get(pk)?.json||'{"saved":[]}'));
    if(req.method==='PUT'){let body;try{body=JSON.parse(raw)}catch{throw fail(400,'Invalid JSON')}if(!Array.isArray(body.saved)||body.saved.length>1000||body.saved.some(x=>typeof x!=='string'||!/^[a-f0-9]{64}$/.test(x)))throw fail(400,'Invalid saved list');const p={saved:[...new Set(body.saved)]};db.prepare('INSERT INTO preferences VALUES(?,?) ON CONFLICT(pubkey) DO UPDATE SET json=excluded.json').run(pk,JSON.stringify(p));return json(res,200,p)}
   }
   if(req.method==='GET'&&['/api/link-preview','/api/preview','/api/preview-embed'].includes(u.pathname)){
    let url;try{url=publicUrl(u.searchParams.get('url')).href}catch{throw fail(400,'Cannot preview this link')}
    if(u.pathname==='/api/preview-embed'){
     if(!embedOrigin)throw fail(503,'Interactive embeds are not configured; the readable card is available');const id=tweetId(url);if(!id)throw fail(400,'Use an X post URL');const token=randomBytes(24).toString('base64url');db.prepare('DELETE FROM tickets WHERE expires<?').run(now());db.prepare('INSERT INTO tickets VALUES(?,?,?,?)').run(hash(token),pk,id,now()+300);return json(res,200,{src:embedOrigin+'/embed/tweet?token='+token+'&parent='+encodeURIComponent(requestSurface.origin),tweetId:id});
    }
    const cache=db.prepare('SELECT json FROM previews WHERE url=? AND expires>?').get(url,now());if(cache)return json(res,200,JSON.parse(cache.json));
    if(!inFlight.has(url)){if(inFlight.size>=6)throw fail(503,'Previews are busy');const job=(async()=>{let result;try{result=await fetchPreview(url)}catch{result={type:'link',url,site:new URL(url).hostname,title:'',description:'',image:null,unavailable:true,tweetId:tweetId(url)}}db.prepare('INSERT INTO previews VALUES(?,?,?) ON CONFLICT(url) DO UPDATE SET json=excluded.json,expires=excluded.expires').run(url,JSON.stringify(result),now()+(result.unavailable?120:86400));db.prepare('DELETE FROM previews WHERE url IN (SELECT url FROM previews ORDER BY expires DESC LIMIT -1 OFFSET 500)').run();return result})();inFlight.set(url,job);job.finally(()=>inFlight.delete(url)).catch(()=>{})}return json(res,200,await inFlight.get(url));
   }
   throw fail(404,'Not found');
  }
  if(!['GET','HEAD'].includes(req.method))throw fail(405,'Method not allowed');
  const assets={'/':'index.html','/share':'index.html','/app.js':'app.js','/style.css':'style.css','/manifest.webmanifest':'manifest.webmanifest','/sw.js':'sw.js','/icon.svg':'icon.svg','/icon-192.png':'icon-192.png','/icon-512.png':'icon-512.png'};const file=assets[u.pathname];if(!file)throw fail(404,'Not found');
  const mime=file.endsWith('.html')?'text/html; charset=utf-8':file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.webmanifest')?'application/manifest+json':file.endsWith('.svg')?'image/svg+xml':'image/png';res.writeHead(200,{...common,'Content-Type':mime});const body=file==='index.html'?readFileSync(join(ROOT,'dist',file),'utf8').replace('__BASE_HREF__',requestSurface.base+'/'):readFileSync(join(ROOT,'dist',file));res.end(req.method==='HEAD'?undefined:body);
 }catch(e){if(!res.headersSent)json(res,e.code||500,{error:e.code?e.message:'Portal request failed; please retry'})}});
 server.requestTimeout=20000;server.headersTimeout=10000;
 return {server,db,listen:()=>new Promise(r=>server.listen(port,host,r)),close:()=>new Promise(r=>server.close(()=>{db.close();r()}))};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){const p=createPortal();await p.listen();console.log('Wizard Social personal portal ready');for(const sig of ['SIGINT','SIGTERM'])process.on(sig,()=>p.close().then(()=>process.exit(0)))}
