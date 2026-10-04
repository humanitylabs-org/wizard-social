import assert from 'node:assert/strict';
import {createHash,randomUUID} from 'node:crypto';
import http from 'node:http';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';

import {finalizeEvent,generateSecretKey,getPublicKey} from 'nostr-tools';
import {createPortal} from '../portal.mjs';

const listen=server=>new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const close=server=>new Promise(resolve=>server.close(resolve));
const address=server=>`http://127.0.0.1:${server.address().port}`;
const request=(url,{headers={},method='GET',body}={})=>fetch(url,{method,headers,body});

test('private subpath keeps assets, signed portal URLs, worker, and legacy origin separate',async()=>{
 const key=generateSecretKey(),pubkey=getPublicKey(key);
 const network=http.createServer((req,res)=>{
  if(req.url==='/api/me'){res.writeHead(200,{'content-type':'application/json'});res.end(JSON.stringify({member:{pubkey}}));return}
  res.writeHead(404).end();
 });
 await listen(network);
 const portalPort=await new Promise(resolve=>{const probe=http.createServer();probe.listen(0,'127.0.0.1',()=>{const port=probe.address().port;probe.close(()=>resolve(port))})});
 let gateway;
 const dataDir=mkdtempSync(join(tmpdir(),'wizard-social-private-subpath-'));
 gateway=http.createServer((req,res)=>{
  if(req.url==='/wizard-social'){res.writeHead(308,{location:'/wizard-social/'}).end();return}
  if(!req.url.startsWith('/wizard-social/')){res.writeHead(404).end();return}
  const upstream=http.request({host:'127.0.0.1',port:portalPort,path:req.url.slice('/wizard-social'.length)||'/',method:req.method,headers:{...req.headers,host:`127.0.0.1:${portalPort}`,'x-forwarded-prefix':'/wizard-social'}},upstreamRes=>{res.writeHead(upstreamRes.statusCode,upstreamRes.headers);upstreamRes.pipe(res)});
  upstream.on('error',error=>res.destroy(error));req.pipe(upstream);
 });
 await listen(gateway);
 const privateOrigin=`http://localhost:${gateway.address().port}`;
 const portal=createPortal({origin:`http://127.0.0.1:${portalPort}`,networkApi:address(network),privateOrigin,basePath:'/wizard-social',dataDir,port:portalPort});
 await portal.listen();
 try{
  const base=privateOrigin+'/wizard-social/';
  const shell=await request(base);
  assert.equal(shell.status,200);
  const html=await shell.text();
  assert.match(html,new RegExp(`<base href="${base}">`));
  assert.match(html,/href="manifest\.webmanifest"/);
  assert.doesNotMatch(html,/href="\/manifest\.webmanifest"/);
  const manifest=await (await request(base+'manifest.webmanifest')).json();
  assert.deepEqual([manifest.id,manifest.start_url,manifest.scope,manifest.share_target.action],['./','./','./','share']);
  const config=await (await request(base+'api/config')).json();
  assert.equal(config.portalBase,base.slice(0,-1));

  const auth=(url,method='GET',body='')=>{
   const tags=[['u',url],['method',method],['nonce',randomUUID()]];
   if(body)tags.push(['payload',createHash('sha256').update(body).digest('hex')]);
   return 'Nostr '+Buffer.from(JSON.stringify(finalizeEvent({kind:27235,created_at:Math.floor(Date.now()/1000),tags,content:''},key))).toString('base64');
  };
  const target=base+'api/preferences';
  const headers={origin:privateOrigin,authorization:auth(target),'x-network-authorization':auth(address(network)+'/api/me')};
  assert.equal((await request(base+'api/preferences',{headers})).status,200);
  const badHeaders={...headers,authorization:auth(`http://127.0.0.1:${portalPort}/api/preferences`)};
  assert.equal((await request(base+'api/preferences',{headers:badHeaders})).status,401);
  const legacy=await request(`http://127.0.0.1:${portalPort}/`);
  assert.match(await legacy.text(),new RegExp(`<base href="http://127.0.0.1:${portalPort}/">`));

 }finally{await portal.close();await close(gateway);await close(network);rmSync(dataDir,{recursive:true,force:true})}
});
