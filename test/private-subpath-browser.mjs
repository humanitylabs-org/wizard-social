import assert from 'node:assert/strict';
import http from 'node:http';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {chromium} from '@playwright/test';
import {createPortal} from '../portal.mjs';

const listen=server=>new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const close=server=>new Promise(resolve=>server.close(resolve));
const address=server=>`http://127.0.0.1:${server.address().port}`;
const network=http.createServer((req,res)=>{res.writeHead(req.url==='/api/me'?200:404,{'content-type':'application/json'});res.end(JSON.stringify({member:null}))});
await listen(network);
const portalPort=await new Promise(resolve=>{const probe=http.createServer();probe.listen(0,'127.0.0.1',()=>{const port=probe.address().port;probe.close(()=>resolve(port))})});
const dataDir=mkdtempSync(join(tmpdir(),'wizard-social-private-browser-'));
const gateway=http.createServer((req,res)=>{
 if(req.url==='/wizard-social'){res.writeHead(308,{location:'/wizard-social/'}).end();return}
 if(!req.url.startsWith('/wizard-social/')){res.writeHead(404).end();return}
 const upstream=http.request({host:'127.0.0.1',port:portalPort,path:req.url.slice('/wizard-social'.length)||'/',method:req.method,headers:{...req.headers,host:`127.0.0.1:${portalPort}`,'x-forwarded-prefix':'/wizard-social'}},upstreamRes=>{res.writeHead(upstreamRes.statusCode,upstreamRes.headers);upstreamRes.pipe(res)});
 upstream.on('error',error=>res.destroy(error));req.pipe(upstream);
});
await listen(gateway);
const privateOrigin=`http://localhost:${gateway.address().port}`,base=privateOrigin+'/wizard-social/';
const portal=createPortal({origin:`http://127.0.0.1:${portalPort}`,networkApi:address(network),privateOrigin,basePath:'/wizard-social',dataDir,port:portalPort});
await portal.listen();
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{
 const context=await browser.newContext(),page=await context.newPage(),requests=[];
 page.on('request',entry=>requests.push(new URL(entry.url()).pathname));
 await page.goto(base,{waitUntil:'networkidle'});await page.waitForSelector('.onboarding');
 assert.ok(!(await page.locator('body').innerText()).includes('is not defined'),'startup errors must not masquerade as successful onboarding');
 await page.goto(base+'?text=Private%20share%20canary',{waitUntil:'networkidle'});
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('ws:incoming')).text),'Private share canary');
 await page.evaluate(async()=>{await fetch('manifest.webmanifest');await fetch('sw.js')});
 assert.equal(await page.evaluate(()=>document.baseURI),base);
 assert.deepEqual(await page.evaluate(()=>navigator.serviceWorker.ready.then(registration=>({scope:registration.scope,script:registration.active.scriptURL}))),{scope:base,script:base+'sw.js'});
 for(const asset of ['/wizard-social/app.js','/wizard-social/style.css','/wizard-social/manifest.webmanifest','/wizard-social/sw.js'])assert.ok(requests.includes(asset),`missing scoped asset ${asset}`);
 assert.ok(!requests.includes('/app.js'));assert.ok(!requests.includes('/api/config'));
 await context.close();
 console.log(JSON.stringify({ok:true,base,serviceWorkerScope:base}));
}finally{await browser.close();await portal.close();await close(gateway);await close(network);rmSync(dataDir,{recursive:true,force:true})}