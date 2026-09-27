// Network-first app shell. No private posts, API responses or keys are cached here.
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));
self.addEventListener('fetch',event=>{if(event.request.mode==='navigate'){event.respondWith(fetch(event.request).catch(()=>new Response('<!doctype html><meta name="viewport" content="width=device-width"><title>Wizard Social</title><h1>You’re offline.</h1><p>Reconnect and reopen Wizard Social. Your saved identity and drafts are still on this device.</p>',{headers:{'Content-Type':'text/html; charset=utf-8'}})))}});
