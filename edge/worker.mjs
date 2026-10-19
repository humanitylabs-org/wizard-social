// This edge exposes only Wizard Social. No arbitrary upstream URLs or paths.
const allowed=new Set(['/','/share','/health','/relay','/api/config','/api/join','/api/me','/api/members','/api/preferences','/api/invites','/api/export','/api/preview','/api/link-preview','/api/preview-embed','/embed/tweet','/app.js','/style.css','/manifest.webmanifest','/sw.js','/icon.svg','/icon-192.png','/icon-512.png']);
export default {async fetch(request,env){
 const u=new URL(request.url);

 const embedHost=u.hostname==='social-embed.wizard001.com';
 if((embedHost?u.pathname!=='/embed/tweet':u.hostname!=='social.wizard001.com'||!allowed.has(u.pathname)||u.pathname==='/embed/tweet')||u.username||u.password)return new Response('Not found',{status:404});
 if(!['GET','HEAD','POST','PUT'].includes(request.method))return new Response('Method not allowed',{status:405});
 if(request.headers.get('origin')&&request.headers.get('origin')!==u.origin)return new Response('Origin not allowed',{status:403});
 const preview=['/api/preview','/api/link-preview','/api/preview-embed','/embed/tweet'].includes(u.pathname);
 if(!env.UPSTREAM_ORIGIN)return new Response('Network temporarily unavailable',{status:503}); // the operator's own portal origin, set at deploy
 const target=new URL(env.UPSTREAM_ORIGIN.replace(/\/+$/,'')+'/wizard-social'+u.pathname+u.search);
 const headers=new Headers();
 for(const k of ['accept','content-type','authorization','x-network-authorization','origin','upgrade','sec-websocket-protocol']){const v=request.headers.get(k);if(v)headers.set(k,v)}
 headers.set('CF-Access-Client-Id',env.ACCESS_ID);headers.set('CF-Access-Client-Secret',env.ACCESS_SECRET);
 headers.set('User-Agent','WizardSocialEdge/0.1');
 headers.set('X-Wizard-Social-Surface',embedHost?'embed':'app');
 headers.set('X-Wizard-Social-Client',request.headers.get('CF-Connecting-IP')||'unknown');
 let response;
 try{response=await fetch(target,{method:request.method,headers,body:['POST','PUT'].includes(request.method)?request.body:undefined,redirect:'manual',cf:{cacheTtl:0,cacheEverything:false}})}catch{return new Response('Network temporarily unavailable',{status:502})}
 if(response.status===101){
  const upstream=response.webSocket;
  if(!upstream)return new Response('Relay unavailable',{status:502});
  const pair=new WebSocketPair(),client=pair[0],bridge=pair[1];
  let closed=false;const stop=(code=1000,reason='')=>{if(closed)return;closed=true;const safeCode=code===1000||code>=3000&&code<=4999?code:1000;for(const ws of [bridge,upstream]){try{ws.close(safeCode,reason.slice(0,100))}catch{}}};
  bridge.addEventListener('message',event=>{if(typeof event.data!=='string'||new TextEncoder().encode(event.data).length>32768){stop(1000,'Message too large');return}try{upstream.send(event.data)}catch{stop()}});
  upstream.addEventListener('message',event=>{try{bridge.send(event.data)}catch{stop()}});
  for(const ws of [bridge,upstream]){ws.addEventListener('close',e=>stop(e.code,e.reason));ws.addEventListener('error',()=>stop())}
  bridge.accept();upstream.accept();
  return new Response(null,{status:101,webSocket:client});
 }
 if(response.status>=300&&response.status<400)return new Response('Network temporarily unavailable',{status:502});
 const safe=new Headers(response.headers);for(const k of ['set-cookie','cf-access-jwt-assertion','cf-access-client-id','cf-access-client-secret'])safe.delete(k);
 if(!preview&&safe.has('Content-Security-Policy'))safe.set('Content-Security-Policy',safe.get('Content-Security-Policy')+"; frame-src https://social-embed.wizard001.com");
 safe.set('Cache-Control','no-store, no-transform');safe.set('X-Robots-Tag','noindex, nofollow');
 return new Response(response.body,{status:response.status,headers:safe});
}};
