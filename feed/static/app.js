'use strict';
// Wizard Social (humanitylabs-org/wizard-social#7): opens on the network switcher and your agent-ranked feed.
// Feed = SocialUI.open, Following = who you follow per network (SocialUI.sources) plus this app's provider keys.
// Looks come from the Wizard UI kit (wizard-ui.css, wizard-sheet.js); feed.css only arranges the feed.
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],base=new URL('.',location.href);
const icons={arrow:'M7 17 17 7M7 7h10v10',close:'m6 6 12 12M6 18 18 6',check:'m5 12 4 4L19 6',refresh:'M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-2l2 3M4 16l2 3a7 7 0 0 0 12-2',play:'m9 5 11 7-11 7z',alert:'M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z',spark:'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z',repost:'M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3',up:'M12 19V5M5 12l7-7 7 7',comment:'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z'};
const icon=n=>`<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[n]||icons.home}"/></svg>`;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function safe(raw){if(typeof raw!=='string'||!raw.trim())return '';try{let u=new URL(raw,base);return ['https:','http:'].includes(u.protocol)?u.href:''}catch{return ''}}
function ago(raw){let t=new Date(raw);if(!raw||isNaN(t))return 'Undated';let d=Math.max(0,(Date.now()-t)/1000);return d<60?'now':d<3600?Math.floor(d/60)+'m':d<86400?Math.floor(d/3600)+'h':t.toLocaleDateString(undefined,{month:'short',day:'numeric',...(d>300*86400?{year:'numeric'}:{})})}
function when(raw){if(!raw)return 'Not checked yet';let t=new Date(raw),d=Math.max(0,(Date.now()-t)/1000);return d<60?'just now':d<3600?Math.floor(d/60)+'m ago':d<86400?Math.floor(d/3600)+'h ago':t.toLocaleDateString(undefined,{month:'short',day:'numeric'})}
function full(raw){let t=new Date(raw);return raw&&!isNaN(t)?t.toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):''}
function toast(t){$('#toast').textContent=t;$('#toast').classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('show'),5000)}
// A button that waits on the box shows it at once (wizard-social#17): disabled, a spinner and a short label (icon
// buttons: the spinner alone), double taps ignored; it comes back as it was when the work ends, also on an error
// (the caller shows the message). Anything else (a file label) gets the spinner beside its content.
function working(el,label,fn){if(!el)return Promise.resolve().then(fn);if(el.getAttribute('aria-busy')==='true')return Promise.resolve();
  const was=el.innerHTML,btn=el.tagName==='BUTTON',spin='<span class="social-spinner" aria-hidden="true"></span>';el.setAttribute('aria-busy','true');
  if(btn){el.disabled=true;el.innerHTML=spin+(label&&!el.classList.contains('wz-icon-button')?`<span>${esc(label)}</span>`:'')}else el.insertAdjacentHTML('afterbegin',spin);
  return Promise.resolve().then(fn).finally(()=>{if(btn){el.innerHTML=was;el.disabled=false}else el.querySelector(':scope>.social-spinner')?.remove();el.removeAttribute('aria-busy')})}
async function api(path,body,{timeout=20000}={}){const ctrl=new AbortController(),timer=setTimeout(()=>{ctrl.timedOut=true;ctrl.abort()},timeout);
  try{const r=await fetch(new URL('api/'+path,base),{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:ctrl.signal});let d={};try{d=await r.json()}catch{}if(!r.ok)throw Error(d.error||'Unable to connect');return d}
  catch(e){if(ctrl.timedOut)throw Error('Your Wizard took too long to answer.');throw e}finally{clearTimeout(timer)}}
let route='feed',keys=null,net=null;
const ROUTES={feed:'Feed',following:'Following',network:'Network'};
function tabs(){return `<nav class="social-tabs" aria-label="Social">${Object.entries(ROUTES).map(([r,l])=>`<button class="social-tab-button" data-action="nav" data-id="${r}"${route===r?' aria-current="page"':''}>${l}</button>`).join('')}<span class="spacer"></span>${route==='feed'?`<button class="wz-icon-button" data-action="fetch" aria-label="Check for new posts" title="Check for new posts">${icon('refresh')}</button>`:''}</nav>`}
function keysPanel(){if(!keys)return `<section class="wz-sec social-keys"><p class="social-note">Loading keys…</p></section>`;
  return `<section class="wz-sec social-keys" aria-labelledby="keys-h"><h2 class="wz-sec-h" id="keys-h">Keys</h2><p class="social-note">Paid providers use your own keys. They stay on your Wizard and are never shown again here.</p><form data-form="keys">${keys.keys.map(k=>`<label class="social-key"><span>${esc(k.label)} ${k.set?`<span class="wz-pill ok">set${k.from==='install'?' at install':''}</span>`:'<span class="wz-pill off">not set</span>'}</span><span class="social-key-row"><input class="wz-field" type="password" name="${esc(k.id)}" autocomplete="off" spellcheck="false" placeholder="${k.set?'Paste a new key to replace it':'Paste key'}" aria-label="${esc(k.label)}">${k.from==='settings'?`<button class="wz-button quiet" type="button" data-action="clear-key" data-id="${esc(k.id)}">Remove</button>`:''}</span></label>`).join('')}<button class="wz-button" type="submit">Save keys</button></form><p class="social-note">YouTube subscriptions come through the Google app: ${keys.google?'connected, use Import from Google under YouTube.':'install the Google app to import them from there.'}</p></section>`}
// Network: the invite-only Wizard Social network, inside the app (network/: people, invites, your posts, identity).
// Your key stays in this browser, encrypted; once you are signed in there the app links its own key for the feed.
function networkPanel(){if(!net)return `<section class="wz-sec"><p class="social-note">Loading…</p></section>`;
  const link=safe(net.link_url),portal=safe(net.portal);
  return `<section class="wz-sec social-network" aria-labelledby="net-h"><h2 class="wz-sec-h" id="net-h">Wizard Social network</h2>
    <div class="wz-conn"><div class="wz-main"><b>${net.linked?'In your feed'+(net.owner_name?' as '+esc(net.owner_name):''):'Not in your feed yet'}</b><small>${net.linked?'Posts from the people you follow show under Wizard Social and in All.':'Open Wizard Social and sign in once (or join with an invite). The people you follow then show in your feed.'}${net.error?' · '+esc(net.error):''}</small></div><span class="wz-pill ${net.linked?'ok':'off'}">${net.linked?'on':'off'}</span></div>
    <div class="wz-actions"><a class="wz-button" href="network/">Open Wizard Social</a>${net.linked?'':'<button class="wz-button quiet" data-action="network-check">Check again</button>'}</div>
    <p class="social-note">Your people, invites, your posts and your identity. Your key stays in this browser, encrypted; your Wizard reads the feed with a key of its own.</p>
    <details class="wz-more"><summary>Use your own portal instead</summary>${portal&&!net.changing?`<p class="social-note">${esc(net.portal)}</p><div class="wz-actions">${!net.linked&&link?`<a class="wz-button quiet" href="${esc(link)}" target="_blank" rel="noopener noreferrer">Link in your portal</a>`:''}<a class="wz-button quiet" href="${esc(portal)}/" target="_blank" rel="noopener noreferrer">Open your portal</a><button class="wz-button quiet" data-action="network-change">Change portal</button></div>`:`<form class="social-import" data-form="portal"><input class="wz-field" name="portal" inputmode="url" autocomplete="url" placeholder="Your portal, like https://social.example.com" aria-label="Your Wizard Social portal address"><button class="wz-button quiet" type="submit">Connect</button></form>`}</details></section>`}
async function loadNetwork(){try{net=await api('network?check=1',undefined,{timeout:30000})}catch(e){toast(e.message);net={portal:''}}if(route==='network')render()}
async function connectPortal(f){const portal=String(new FormData(f).get('portal')||'').trim();if(!portal)return toast('Enter your portal address');toast('Asking your portal…');net=await api('network',{portal},{timeout:40000});render()}
function render(){
  const connect=route==='following'&&ConnectUI.on; // wizard-social#11: Following opens on the Connect screen, today's list under its fold
  $('#app').innerHTML=`<div class="wz-app"><header class="wz-head"><h1>Social</h1></header>${tabs()}<main class="wz-scroll" id="content">${route==='post'?'<div class="social-post-host"></div>':route==='feed'?'<div class="social-host"></div>':route==='network'?networkPanel():connect?'<section class="wz-sec social-connect-host"></section>':'<section class="wz-sec social-following-host"></section>'+keysPanel()}</main></div>`;
  bind();if(route==='post')SocialUI.post($('.social-post-host'),postLink());else if(route==='feed')SocialUI.open($('.social-host'));else if(route==='network'){SocialUI.close();if(!net)loadNetwork()}else if(connect){SocialUI.close();ConnectUI.paint($('.social-connect-host'),{keys:window.ConnectKeys,feed:()=>navigate('feed')})}else{SocialUI.close();SocialUI.sources($('.social-following-host'));if(!keys)loadKeys()}}
// The keys inside the Connect screen's "More ways and settings" fold.
window.ConnectKeys=el=>{const show=()=>{if(!el.isConnected)return;el.innerHTML=keysPanel();const f=el.querySelector('form[data-form="keys"]');if(f)f.onsubmit=submitWith(f,'Saving…',saveKeys);el.querySelectorAll('[data-action]').forEach(b=>b.onclick=pressAct(b))};if(keys)show();else loadKeys().then(show)}
async function loadKeys(){try{keys=await api('settings')}catch(e){toast(e.message);keys={keys:[],google:false}}if(route==='following'){const el=$('.social-keys');if(el){el.outerHTML=keysPanel();bind()}}}
const BUSY={'network-check':'Checking…','clear-key':'Removing…'}; // the actions that wait on the box (fetch keeps SocialUI.busy until it settles)
const pressAct=el=>e=>{e.preventDefault();working(BUSY[el.dataset.action]!==undefined&&el,BUSY[el.dataset.action],()=>act(el.dataset.action,el.dataset.id,el)).catch(err=>toast(err.message))};
const submitWith=(f,label,fn)=>e=>{e.preventDefault();working(f.querySelector('button[type=submit],button:not([type])'),label,()=>fn(f)).catch(err=>toast(err.message))};
function bind(){$$('#app [data-action]').forEach(el=>el.onclick=pressAct(el));
  const f=$('form[data-form="keys"]');if(f)f.onsubmit=submitWith(f,'Saving…',saveKeys);
  const n=$('form[data-form="portal"]');if(n)n.onsubmit=submitWith(n,'Asking…',connectPortal)}
async function saveKeys(f){const changes={};for(const inp of f.querySelectorAll('input[type=password]'))if(inp.value.trim())changes[inp.name]=inp.value.trim();if(!Object.keys(changes).length)return toast('Paste a key first');keys=await api('settings',{keys:changes});toast('Keys saved');render()}
async function act(action,id,el){
  if(action==='nav')return navigate(id);
  // Busy at once (wizard-social#17's standard): the button spins and ignores taps until the Feed says the check is done.
  if(action==='fetch'){if(el?.getAttribute('aria-busy')==='true')return;SocialUI.busy(el,true);try{await api('social-feed/fetch',{});toast('Checking for new posts…');await SocialUI.reload()}catch(e){SocialUI.busy(el,false);throw e}return}
  if(action==='network-check'){net=await api('network/check',{},{timeout:30000});toast(net.linked?'Your people are in your feed':'Not yet: sign in in Wizard Social first');return render()}
  if(action==='network-change'){net=Object.assign({},net,{portal:'',changing:true});return render()}
  if(action==='clear-key'){keys=await api('settings',{keys:{[id]:''}});toast('Key removed');return render()}
}
// Screens are hash routes; Back goes Following -> Feed and never leaves the app (WizardApp.back.useHistory when hosted).
function navigate(next){if(!ROUTES[next])next='feed';if(next===route)return;route=next;history.pushState({route},'',location.pathname+hashOf(next));window.scrollTo(0,0);render()}
// The feed's address is #social (#social/<network>), Following is #following.
const hashOf=r=>r==='feed'?'#social':'#'+r;
// One X post opened from its link: /?post=<link> (wizard-social#39), the address a link tap in Wizard opens.
const postLink=()=>new URLSearchParams(location.search).get('post')||'';
function fromHash(){if(postLink()){route='post';return}const [r,n]=location.hash.slice(1).split('/');route=r==='following'||r==='network'?r:'feed';if(route==='feed'&&n)SocialUI.setNetwork(n)}
addEventListener('popstate',e=>{SocialUI.closeOverlay();const before=route;const r=e.state?.route;if(r&&ROUTES[r]&&!postLink())route=r;else fromHash();if(route!==before)render()});
try{if(window.WizardApp?.version===1){WizardApp.ready({name:'wizard-social'});WizardApp.back.useHistory({isRoot:()=>route==='feed'||route==='post'})}}catch{}
fromHash();history.replaceState({route},'',location.hash||(route==='post'?location.href:hashOf(route)));ConnectUI.load().finally(render);
