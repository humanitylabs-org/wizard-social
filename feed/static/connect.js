'use strict';
// Connect your networks (humanitylabs-org/wizard-social#11, app switch wizard-social:connect-screen, off by default).
// One tile per network says its state in plain words and a tap runs that network's best path on the box
// (feed/connect.py): YouTube through the Google app, X through SocialData by the username Messenger already knows,
// Bluesky/Mastodon from the public API, Instagram/TikTok/Reddit by a sign-in the owner does themselves and their agent
// reading the following page once, read-only. Uploads, pasted handles, intervals and keys sit under "More ways and settings".
// Uses app.js globals at call time: api, toast, esc, safe, icon, SocialUI.
window.ConnectUI=(()=>{
  let on=false,st=null,host=null,sheet=null,poll=null,pollUntil=0,busy=new Set(),opts={};
  const NOTE={google:'Through your Google account',socialdata:'By your username, no sign-in',public:'From the public follows list',signin:'You sign in, Wizard Social reads it once',paste:'Paste channel links'};
  async function load(){try{st=await api('connect');on=!!st.switch}catch{st=null;on=false}return on}
  function tile(n){const state=n.state==='connected'?'ok':n.state==='found'?'warn':'off',wait=busy.has(n.id);
    return `<button class="social-connect-tile" data-connect="tap" data-id="${esc(n.id)}" aria-busy="${wait}"><span class="social-connect-copy"><strong>${esc(n.name)}</strong><span class="social-connect-label">${esc(wait?'Importing…':n.label)}${n.state==='connected'&&n.posts?` · ${n.posts} post${n.posts===1?'':'s'}`:''}</span><small>${esc(n.error||n.note||NOTE[n.path]||'')}</small></span><span class="wz-pill ${state}">${n.state==='connected'?'on':n.state==='found'?'found':'off'}</span></button>`}
  function html(){if(!st)return `<section class="wz-empty" aria-busy="true"><p>Loading…</p></section>`;
    const any=st.networks.some(n=>n.state==='connected');
    return `<section class="social-connect" aria-labelledby="connect-h"><h2 class="wz-sec-h" id="connect-h">Connect your networks</h2><p class="social-note">Tap a network. Your Wizard uses what it already knows${st.messenger?' from Messenger':''}${st.google?' and your Google account':''}, and only reads who you follow. It never posts, likes or follows.</p>
      ${any&&opts.feed?`<button class="wz-button" data-connect="feed">See your feed</button>`:''}
      <div class="social-connect-tiles">${st.networks.map(tile).join('')}</div>
      <p class="social-note">Or ask your agent: “connect my socials”. <button class="link-button" data-connect="agent">Ask now</button></p>
      <details class="wz-more social-connect-more"${opts.more?' open':''}><summary>More ways and settings</summary><div class="social-following-host"></div><div class="social-connect-keys"></div></details></section>`}
  function paint(el,o){if(el){host=el;opts=o||{}}if(!host||!host.isConnected)return;const more=host.querySelector('.social-connect-more');if(more)opts.more=more.open;host.innerHTML=html();bind();if(opts.more)fillMore()}
  function fillMore(){const f=host?.querySelector('.social-following-host');if(f&&!f.childElementCount)SocialUI.sources(f);const k=host?.querySelector('.social-connect-keys');if(k&&opts.keys)opts.keys(k)}
  function bind(){host.querySelectorAll('[data-connect]').forEach(b=>b.onclick=e=>{e.preventDefault();act(b.dataset.connect,b.dataset.id).catch(err=>toast(err.message))});
    const more=host.querySelector('.social-connect-more');if(more)more.ontoggle=()=>{opts.more=more.open;if(more.open)fillMore()}}
  // After an import the box fetches at once: refresh the tiles for a minute so the post counts fill in while the screen is open.
  function watch(){pollUntil=Date.now()+60000;if(poll)return;poll=setInterval(async()=>{if(Date.now()>pollUntil||!host?.isConnected){clearInterval(poll);poll=null;return}await load();paint()},4000)}
  const added=r=>`${r.added} added${r.kept?`, ${r.kept} already there`:''} · ${r.total} in ${name(r.network)}`;
  const name=id=>st?.networks.find(n=>n.id===id)?.name||id;
  async function run(id,body){if(busy.has(id))return;busy.add(id);paint();let r;try{r=await api('connect/import',{network:id,...body},{timeout:120000})}finally{busy.delete(id);paint()}
    if(r.needs)return needs(r);closeSheet();toast(added(r));await load();paint();watch();return r}
  async function act(what,id){
    if(what==='tap')return run(id,{});
    if(what==='feed')return opts.feed?.();
    if(what==='read'){closeSheet();return ask(`Read who I follow on ${name(id)} for Wizard Social: call social_signin_link {"network":"${id}"}, send me the link if I need to sign in, then read the page once (read-only) and call social_import_following with the accounts.`)}
    if(what==='agent')return ask('Connect my socials in Wizard Social: call social_connect_status, import each network with social_import_following, and send me at most one sign-in link per network that needs one.');
  }
  function ask(message){try{if(window.WizardApp?.nav?.openContextDraft){WizardApp.nav.openContextDraft({id:'wizard-social-connect',title:'Wizard Social',message});return}}catch{}
    navigator.clipboard?.writeText(message).catch(()=>{});toast('Copied. Paste it to your agent in a chat.')}
  // ----- the one sheet: username once, Allow once, or the sign-in handoff -----
  function openSheet(title,body,id){closeSheet();sheet=document.createElement('dialog');sheet.className='wz-sheet social-connect-sheet';sheet.setAttribute('aria-labelledby','connect-sheet-h');
    sheet.innerHTML=`<h2 id="connect-sheet-h">${esc(title)}</h2>${body}`;document.body.appendChild(sheet);const d=sheet;d.addEventListener('close',()=>{d.remove();if(sheet===d){sheet=null;clearInterval(openSheet.t)}});
    sheet.querySelectorAll('[data-connect]').forEach(b=>b.onclick=e=>{e.preventDefault();act(b.dataset.connect,b.dataset.id||id).catch(err=>toast(err.message))});
    const f=sheet.querySelector('form');if(f)f.onsubmit=e=>{e.preventDefault();const v=String(new FormData(f).get('username')||'').trim();if(!v)return toast('Type your username');run(id,{username:v}).catch(err=>toast(err.message))};
    WzSheet.open(sheet);sheet.querySelector('input')?.focus()}
  function closeSheet(){const d=sheet;if(!d)return;sheet=null;clearInterval(openSheet.t);WzSheet.close(d);d.remove()}
  function needs(r){const n=name(r.network);
    if(r.needs==='username')return openSheet(`Your ${n} username`,`<p class="social-note">Once. Your Wizard reads who you follow from the public list and remembers it.</p><form class="social-import"><input class="wz-field" name="username" autocomplete="username" spellcheck="false" placeholder="${r.network==='mastodon'?'you@mastodon.social':r.network==='bluesky'?'you.bsky.social':'@username'}" aria-label="Your ${esc(n)} username"><button class="wz-button" type="submit">Import</button></form>`,r.network);
    if(r.needs==='key'){toast(r.message);opts.more=true;return paint()}
    if(r.needs==='google')return openSheet('Connect Google first',`<p class="social-note">${esc(r.message)} Then tap YouTube again.</p>`,r.network);
    if(r.needs==='allow')return allow(r);
    if(r.needs==='signin')return signin(r);
    toast(r.message||'Could not import')}
  // Instagram, TikTok, Reddit: the Browser app's signed-in browser inside this sheet (its owner handoff). The owner
  // signs in and taps Done there; this sheet then sees the Done and Wizard Social reads the page once and imports it.
  function signin(r){const n=name(r.network),link=safe(r.handoff_url),page=safe(r.page);
    if(!link)return openSheet(`Sign in to ${n}`,`<p class="social-note">${esc(n)} shows who you follow only to you. Sign in on ${esc(n)} yourself; your agent then reads your following page once. Read-only: no likes, follows or posts.</p><div class="wz-actions">${page?`<a class="wz-button quiet" href="${esc(page)}" target="_blank" rel="noopener noreferrer">Open ${esc(n)}</a>`:''}<button class="wz-button" data-connect="read">Ask your agent to read it</button></div>`,r.network);
    if(r.waiting&&sheet)return;
    openSheet(`Sign in to ${n}`,`<p class="social-note">${r.handle?`Found you as ${esc(r.network==='reddit'?r.handle:'@'+r.handle)}. `:''}Sign in below, then tap <strong>Done, give it back</strong>. Wizard Social reads who you follow once. Read-only: no likes, follows or posts.</p>${new URL(link).origin===location.origin?`<iframe class="social-signin-frame" src="${esc(link)}" title="${esc(n)} sign-in in your Wizard's browser" allow="clipboard-read; clipboard-write"></iframe><p class="social-note"><a href="${esc(link)}" target="_blank" rel="noopener">Open full screen</a></p>`:`<div class="wz-actions"><a class="wz-button" href="${esc(link)}" target="_blank" rel="noopener">Sign in</a></div>`}`,r.network);
    clearInterval(openSheet.t);let tries=0,asking=false;openSheet.t=setInterval(async()=>{if(!sheet||++tries>300){clearInterval(openSheet.t);return}if(asking)return;asking=true;
      try{const x=await api('connect/finish',{network:r.network},{timeout:120000});asking=false;if(x.waiting){if(x.reading)note(`Reading who you follow on ${n}…`);return}clearInterval(openSheet.t);closeSheet();
        if(x.gone)return toast(`The ${n} sign-in ended. Tap ${n} to start again.`);toast(added(x));await load();paint();watch()}
      catch(e){asking=false;clearInterval(openSheet.t);closeSheet();toast(e.message)}},3000)}
  function note(text){const p=sheet?.querySelector('.social-note');if(p)p.textContent=text}
  // YouTube's permission: Wizard's own Allow sheet over this app (WizardApp.access.allow, still inside the tile's tap);
  // the import then runs at once. An older Wizard has no such sheet: the owner allows it in the Google app and the
  // import comes in by itself while this sheet is open.
  async function allow(r){const v=await (window.WizardApp?.access?.allow?.({app:'wizard-google'})||Promise.resolve('unavailable')).catch(()=>'unavailable');
    if(v==='allowed')return run('youtube',{});
    if(v==='not_now')return toast('Not allowed. Tap YouTube to ask again.');
    openSheet('Allow YouTube',`<p class="social-note">Wizard Social reads only the list of channels you subscribe to, through your Google app. It asked the Google app for this once; allow it there and your subscriptions come in here by themselves.</p>`,r.network);
      clearInterval(openSheet.t);let tries=0;openSheet.t=setInterval(async()=>{if(!sheet||++tries>40){clearInterval(openSheet.t);return}try{const x=await api('connect/import',{network:'youtube'},{timeout:60000});if(!x.needs){clearInterval(openSheet.t);closeSheet();toast(added(x));await load();paint();watch()}}catch{}},3000);return}
  return {load,paint,get on(){return on},get status(){return st}}
})();
