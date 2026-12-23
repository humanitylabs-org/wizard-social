'use strict';
// Connect your networks (humanitylabs-org/wizard-social#11, on for everyone).
// One tile per network says its state in plain words and a tap runs that network's best path on the box
// (feed/connect.py): YouTube through the Google app, X through SocialData by the username Messenger already knows
// (without a SocialData key: a sheet with both ways, signing in to X in the Wizard's browser or adding a key, #40),
// Bluesky/Mastodon from the public API, Instagram/TikTok/Reddit by a sign-in the owner does themselves and their agent
// reading the following page once, read-only. Uploads, pasted handles, intervals and keys sit under "More ways and settings".
// Uses app.js globals at call time: api, toast, esc, safe, icon, SocialUI.
window.ConnectUI=(()=>{
  let on=false,st=null,host=null,sheet=null,poll=null,pollUntil=0,busy=new Set(),opts={};
  const SPIN='<span class="social-spinner" aria-hidden="true"></span>';
  const NOTE={google:'Through your Google account',socialdata:'By your username, no sign-in',twitterapi:'By your username, through your TwitterAPI.io app',public:'From the public follows list',signin:'You sign in, Social reads it once',paste:'Paste channel links'};
  async function load(){try{st=await api('connect');on=!!st.switch}catch{st=null;on=false}return on}
  // Groups, in order (wizard-os#1816): what works right away on this Wizard comes first, then what needs one more thing,
  // then the networks whose sign-in can't work here, greyed, each tap opening the way that does.
  const GROUPS=[['connected','Connected'],['ready','Ready now'],['step','Needs one more thing'],['unavailable','Not on this Wizard']];
  function tile(n){const state=n.state==='connected'?'ok':n.state==='found'||n.state==='blocked'?'warn':'off',wait=busy.has(n.id);
    return `<button class="social-connect-tile${n.group==='unavailable'?' is-unavailable':''}" data-connect="tap" data-id="${esc(n.id)}" aria-busy="${wait}"${wait?' disabled':''}><span class="social-connect-copy"><strong>${esc(n.name)}</strong><span class="social-connect-label">${wait?SPIN:''}${esc(wait?'Importing…':n.label)}${n.state==='connected'&&n.posts?` · ${n.posts} post${n.posts===1?'':'s'}`:''}</span><small>${esc(n.error||n.note||NOTE[n.path]||'')}</small></span><span class="wz-pill ${state}">${n.state==='connected'?'on':n.state==='found'?'found':n.state==='blocked'?'blocked':n.group==='unavailable'?'not here':n.group==='ready'?'ready':'off'}</span></button>`}
  function groups(){return GROUPS.map(([g,h])=>{const ns=st.networks.filter(n=>(n.group||'step')===g);return ns.length?`<h3 class="social-connect-group" data-group="${g}">${esc(h)}</h3><div class="social-connect-tiles">${ns.map(tile).join('')}</div>`:''}).join('')}
  function html(){if(!st)return `<section class="wz-empty" aria-busy="true"><p>Loading…</p></section>`;
    const any=st.networks.some(n=>n.state==='connected');
    return `<section class="social-connect" aria-labelledby="connect-h"><h2 class="wz-sec-h" id="connect-h">Connect your networks</h2><p class="social-note">Start with a network under Ready now. Your Wizard uses what it already knows${st.messenger?' from Messenger':''}${st.google?' and your Google account':''}, and only reads who you follow. It never posts, likes or follows.</p>
      ${any&&opts.feed?`<button class="wz-button" data-connect="feed">See your feed</button>`:''}
      ${groups()}
      <p class="social-note">Or ask your agent: “connect my socials”. <button class="link-button" data-connect="agent">Ask now</button></p>
      <details class="wz-more social-connect-more"${opts.more?' open':''}><summary>More ways and settings</summary><div class="social-following-host"></div><div class="social-connect-keys"></div></details></section>`}
  function paint(el,o){if(el){host=el;opts=o||{}}if(!host||!host.isConnected)return;const more=host.querySelector('.social-connect-more');if(more)opts.more=more.open;host.innerHTML=html();bind();if(opts.more)fillMore()}
  function fillMore(){const f=host?.querySelector('.social-following-host'),open=opts.open;opts.open=null;if(f&&!f.childElementCount)SocialUI.sources(f,open).then(()=>open&&f.querySelector(`.social-source[data-network="${open}"]`)?.scrollIntoView({block:'center'})).catch(()=>{});const k=host?.querySelector('.social-connect-keys');if(k&&opts.keys)opts.keys(k)}
  const WAIT={feed:'Opening…',allow:'Allowing…'}; // the tiles show their own busy state (busy, tile())
  const press=(b,id)=>e=>{e.preventDefault();working(WAIT[b.dataset.connect]!==undefined&&b,WAIT[b.dataset.connect],()=>act(b.dataset.connect,b.dataset.id||id)).catch(err=>toast(err.message))};
  function bind(){host.querySelectorAll('[data-connect]').forEach(b=>b.onclick=press(b));
    const more=host.querySelector('.social-connect-more');if(more)more.ontoggle=()=>{opts.more=more.open;if(more.open)fillMore()}}
  // After an import the box fetches at once: refresh the tiles for a minute so the post counts fill in while the screen is open.
  function watch(){pollUntil=Date.now()+60000;if(poll)return;poll=setInterval(async()=>{if(Date.now()>pollUntil||!host?.isConnected){clearInterval(poll);poll=null;return}await load();paint()},4000)}
  const added=r=>`${r.added} added${r.kept?`, ${r.kept} already there`:''} · ${r.total} in ${name(r.network)}`;
  const name=id=>st?.networks.find(n=>n.id===id)?.name||id;
  async function run(id,body){if(busy.has(id))return;busy.add(id);paint();let r;try{r=await api('connect/import',{network:id,...body},{timeout:120000})}finally{busy.delete(id);paint()}
    if(r.needs)return needs(r);closeSheet();await landed(r);return r}
  // After an import: the count, fresh tiles, and the first feed as soon as the first network that brings posts is in (wizard-os#1816).
  async function landed(r){const first=!st?.networks.some(n=>n.state==='connected');toast(added(r));await load();paint();watch();
    if(first&&st?.networks.some(n=>n.state==='connected'&&n.fetches))opts.feed?.()}
  async function act(what,id){
    const net=st?.networks.find(n=>n.id===id);
    if(what==='tap'){if(net?.state==='unavailable')return act('download',id); // its sign-in can't work here: the way that does
      if(id==='x'&&net?.path==='signin'&&net.state!=='connected'&&net.state!=='blocked')return st.handoff?xWays():act('key',id);
      return id==='youtube'&&net?.needs==='allow'?allow({network:id}):run(id,{})}
    if(what==='xsignin'){closeSheet();return run('x',{})}
    if(what==='key'){closeSheet();opts.more=true;paint();host?.querySelector('.social-connect-keys')?.scrollIntoView({block:'center'});return}
    if(what==='allow')return allowAgain();
    if(what==='feed')return opts.feed?.();
    // A sign-in page blocked from this server (#27): the network's own download file under More ways, its steps open.
    if(what==='download'){closeSheet();opts.open=id;paint();const m=host?.querySelector('.social-connect-more');if(m&&!m.open)m.open=true;return}
    if(what==='read'){closeSheet();return ask(`Read who I follow on ${name(id)} for Social: call social_signin_link {"network":"${id}"}, send me the link if I need to sign in, then read the page once (read-only) and call social_import_following with the accounts.`)}
    if(what==='agent')return ask('Connect my socials in Social: call social_connect_status, import each network with social_import_following, and send me at most one sign-in link per network that needs one.');
  }
  function ask(message){try{if(window.WizardApp?.nav?.openContextDraft){WizardApp.nav.openContextDraft({id:'wizard-social-connect',title:'Social',message});return}}catch{}
    navigator.clipboard?.writeText(message).catch(()=>{});toast('Copied. Paste it to your agent in a chat.')}
  // ----- the one sheet: username once, Allow once, or the sign-in handoff -----
  function openSheet(title,body,id){closeSheet();sheet=document.createElement('dialog');sheet.className='wz-sheet social-connect-sheet';sheet.setAttribute('aria-labelledby','connect-sheet-h');
    sheet.innerHTML=`<h2 id="connect-sheet-h">${esc(title)}</h2>${body}`;document.body.appendChild(sheet);const d=sheet;d.addEventListener('close',()=>{d.remove();if(sheet===d){sheet=null;clearInterval(openSheet.t)}});
    sheet.querySelectorAll('[data-connect]').forEach(b=>b.onclick=press(b,id));
    const f=sheet.querySelector('form');if(f)f.onsubmit=e=>{e.preventDefault();const v=String(new FormData(f).get('username')||'').trim();if(!v)return toast('Type your username');working(f.querySelector('button[type=submit]'),'Importing…',()=>run(id,{username:v})).catch(err=>toast(err.message))};
    WzSheet.open(sheet);sheet.querySelector('input')?.focus()}
  function closeSheet(){const d=sheet;if(!d)return;sheet=null;clearInterval(openSheet.t);WzSheet.close(d);d.remove()}
  function needs(r){const n=name(r.network);
    if(r.needs==='username')return openSheet(`Your ${n} username`,`<p class="social-note">Once. Your Wizard reads who you follow from the public list and remembers it.</p><form class="social-import"><input class="wz-field" name="username" autocomplete="username" spellcheck="false" placeholder="${r.network==='mastodon'?'you@mastodon.social':r.network==='bluesky'?'you.bsky.social':'@username'}" aria-label="Your ${esc(n)} username"><button class="wz-button" type="submit">Import</button></form>`,r.network);
    if(r.needs==='key'){toast(r.message);opts.more=true;return paint()}
    if(r.needs==='google')return openSheet('Connect Google first',`<p class="social-note">${esc(r.message)} Then tap YouTube again.</p>`,r.network);
    if(r.needs==='allow')return allow(r);
    if(r.needs==='google_scope')return scope(r);
    if(r.needs==='signin')return signin(r);
    if(r.needs==='blocked'||r.needs==='unavailable')return r.network==='x'&&r.needs==='unavailable'?act('key','x'):blocked(r);
    toast(r.message||'Could not import')}
  // The network refuses its sign-in page to this Wizard's connection (Instagram answers data-center servers with HTTP 429,
  // wizard-social#27): a plain message and one way that works from here, never the browser framing Chrome's error page.
  // X with no SocialData key (#40): both ways side by side, the free sign-in first, with X's risk said plainly.
  function xWays(){openSheet('Connect X',`<p class="social-note">Two ways to read who you follow on X and their posts. Read-only: Social never posts, likes or follows.</p><div class="wz-actions"><button class="wz-button" data-connect="xsignin">Sign in to X · free</button><button class="wz-button quiet" data-connect="key">Add a SocialData key · paid</button></div><p class="social-note"><strong>Sign in to X</strong>: your Wizard's own browser reads a few X pages every couple of hours. X may block or lock accounts it sees reading automatically, more likely when Wizard runs on a server (VPS) than on a computer at home.</p><p class="social-note"><strong>SocialData</strong>: a few cents a month for a normal follow list, and the most reliable. With both, SocialData comes first.</p>`,'x')}
  function blocked(r){const n=name(r.network),file=r.network!=="reddit";load().then(()=>paint()).catch(()=>{});
    openSheet(r.needs==='unavailable'?`${n} sign-in isn’t available here`:`${n} blocks sign-in here`,`<p class="social-note" role="status">${esc(r.message||n+' blocks sign-in from servers in data centers, which is where this Wizard runs. It works when Wizard runs on a computer at home.')}</p><div class="wz-actions">${r.network==='x'?'<button class="wz-button" data-connect="key">Add a SocialData key instead</button>':`<button class="wz-button" data-connect="download">${file?`Use ${esc(n)}’s download file instead`:'Paste your subreddits instead'}</button>`}</div>`,r.network)}
  // Instagram, TikTok, Reddit: the Browser app's signed-in browser inside this sheet (its owner handoff). The owner
  // signs in and taps Done there; this sheet then sees the Done and Wizard Social reads the page once and imports it.
  function signin(r){const n=name(r.network),link=safe(r.view_url||r.handoff_url),page=safe(r.page);
    if(!link)return openSheet(`Sign in to ${n}`,`<p class="social-note">${esc(n)} shows who you follow only to you. Sign in on ${esc(n)} yourself; your agent then reads your following page once. Read-only: no likes, follows or posts.</p><div class="wz-actions">${page?`<a class="wz-button quiet" href="${esc(page)}" target="_blank" rel="noopener noreferrer">Open ${esc(n)}</a>`:''}<button class="wz-button" data-connect="read">Ask your agent to read it</button></div>`,r.network);
    if(r.waiting&&sheet)return;
    openSheet(`Sign in to ${n}`,`<p class="social-note">${r.handle?`Found you as ${esc(r.network==='reddit'?r.handle:'@'+r.handle)}. `:''}Sign in below, then tap <strong>Done, give it back</strong>. Social reads who you follow once. Read-only: no likes, follows or posts.</p>${new URL(link).origin===location.origin?`<iframe class="social-signin-frame" src="${esc(link)}" title="${esc(n)} sign-in in your Wizard's browser" allow="clipboard-read; clipboard-write"></iframe><p class="social-note"><a href="${esc(link)}" target="_blank" rel="noopener">Open full screen</a></p>`:`<div class="wz-actions"><a class="wz-button" href="${esc(link)}" target="_blank" rel="noopener">Sign in</a></div>`}`,r.network);
    clearInterval(openSheet.t);let tries=0,asking=0;openSheet.t=setInterval(async()=>{if(!sheet||++tries>300){clearInterval(openSheet.t);return}
      // Waiting answers in a moment; an ask that runs longer is the read after the owner's Done (up to 2 minutes).
      if(asking){if(Date.now()-asking>6000)note(`Reading who you follow on ${n}…`,true,true);return}asking=Date.now();
      try{const x=await api('connect/finish',{network:r.network},{timeout:120000});asking=0;if(x.waiting){if(x.reading)note(`Reading who you follow on ${n}…`,true);return}clearInterval(openSheet.t);closeSheet();
        if(x.gone)return toast(`The ${n} sign-in ended. Tap ${n} to start again.`);await landed(x)}
      catch(e){asking=0;clearInterval(openSheet.t);closeSheet();toast(e.message)}},3000)}
  // Progress in the open sheet; busy: a spinner, and the finished sign-in view makes room for it.
  function note(text,busy,keep){const p=sheet?.querySelector('.social-note');if(!p)return;p.innerHTML=(busy?SPIN:'')+esc(text);p.setAttribute('role','status');if(busy&&!keep)sheet.querySelectorAll('.social-signin-frame,.social-signin-frame+.social-note').forEach(x=>x.remove())}
  // YouTube's permission: Wizard's own Allow sheet over this app (WizardApp.access.allow), which opens only right after
  // a tap. Once the box knows the Google app waits for an Allow (status needs:'allow'), the tile's tap asks it first.
  // When it can't open (the tap went stale during the round trip, an older Wizard, a plain browser tab) this sheet's
  // one Allow button asks again with a fresh tap, else opens the Google app's own "Waiting for you" inside Wizard;
  // the import then comes in by itself while the sheet is open (wizard-social#17: never a dead end).
  // Where the Google app is: only the Wizard shell knows (an owner route like /google/, /wizard-google/ or a port of its
  // own; this app may itself be at /social/, /wizard-social/ or its own port, wizard-social#24), so the shell opens it
  // by id at the step asked for (`?open=wizard-google&page=<step>`, wizard-ux#2891). With no shell known (a bare local
  // run) it is beside this one on a path gateway.
  const google=(start='')=>st?.shell?st.shell+'/wizard-os-home/?open=wizard-google'+(start?'&page='+encodeURIComponent(start):''):new URL('../wizard-google/'+start,location.href).href;
  const askAllow=()=>(window.WizardApp?.access?.allow?.({app:'wizard-google'})||Promise.resolve('unavailable')).catch(()=>'unavailable');
  async function allow(r){const v=await askAllow();
    if(v==='allowed'||v==='nothing_waiting')return run('youtube',{}); // nothing_waiting: already allowed, or a new request
    if(v==='not_now')return toast('Not allowed. Tap YouTube to ask again.');
    openSheet('Allow YouTube',`<p class="social-note">Social reads only the list of channels you subscribe to, through your Google app. Tap Allow once; your subscriptions then come in here by themselves.</p><div class="wz-actions"><button class="wz-button" data-connect="allow">Allow</button></div>`,r.network);
    importWhileOpen()}
  // Google has not been allowed YouTube on the owner's account yet: the button opens the Google app straight at its
  // one "Switch on YouTube" step (?start=service, wizard-google), which runs Google's consent; the import then runs here.
  function scope(r){openSheet('Switch on YouTube',`<p class="social-note">Your Google account has not allowed YouTube yet. Tap the button, then allow YouTube once; your subscriptions then come in here by themselves.</p><div class="wz-actions"><a class="wz-button" href="${esc(google('?start=service&service=youtube'))}" target="_blank" rel="noopener">Switch on YouTube</a></div>`,r.network);importWhileOpen()}
  function importWhileOpen(){clearInterval(openSheet.t);let tries=0;openSheet.t=setInterval(async()=>{if(!sheet||++tries>100){clearInterval(openSheet.t);return}try{const x=await api('connect/import',{network:'youtube'},{timeout:60000});if(!x.needs){clearInterval(openSheet.t);closeSheet();await landed(x)}}catch{}},3000)}
  async function allowAgain(){const v=await askAllow();
    if(v==='allowed'||v==='nothing_waiting'){closeSheet();return run('youtube',{})}
    if(v==='not_now')return toast('Not allowed yet. Tap Allow when you are ready.');
    const a=document.createElement('a');a.href=google();a.target='_blank';a.rel='noopener';document.body.appendChild(a);a.click();a.remove(); // Wizard opens it as its app
    note('The Google app is open: tap Allow under Waiting for you, at the top. Your subscriptions then come in here by themselves.',true)}
  return {load,paint,google,get on(){return on},get status(){return st}}
})();
