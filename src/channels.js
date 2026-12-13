// Channels on Wizard Social (humanitylabs-org/wizard-os#1089, build step 3): link your Wizard Signal agent,
// see the channels your people published, and subscribe so your agent pools finds into them.
// Nothing here shows until a member has linked an agent (kind 10090). Signal offers that link only while its
// off-by-default `channels` switch is on, so with the switch off this portal looks and behaves as before.
// Protocol: docs/CHANNELS.md.
export const KIND={LINK:10090,CHANNEL:30090,SUB:30091,FIND:4090};
const HEX=/^[a-f0-9]{64}$/;
const tag=(e,k)=>e.tags.filter(t=>t[0]===k).map(t=>t[1]);
const newest=(a,b)=>b.created_at-a.created_at||a.id.localeCompare(b.id);
export function pendingLinkFromHash(params){const k=params.get('link-agent')||'';return HEX.test(k)?k:''}
export function createChannels({events,mine,isMember,person,esc,short,sign,publish,toast,render}){
 let pending=sessionStorage.getItem('ws:link-agent')||'';
 const all=kind=>[...events.values()].filter(e=>e.kind===kind);
 function latestLink(pk){return all(KIND.LINK).filter(e=>e.pubkey===pk).sort(newest)[0]}
 const myAgents=()=>{const e=latestLink(mine());return e?tag(e,'p').filter(k=>HEX.test(k)):[]};
 function ownerOf(pk){
  if(isMember(pk)||pk===mine())return pk;
  const links=all(KIND.LINK).sort(newest),seen=new Set();
  for(const e of links){if(seen.has(e.pubkey))continue;seen.add(e.pubkey);if(tag(e,'p').includes(pk))return e.pubkey}
  return null;
 }
 const address=e=>`${KIND.CHANNEL}:${e.pubkey}:${tag(e,'d')[0]}`;
 function definitions(){
  const best=new Map();
  for(const e of all(KIND.CHANNEL)){const a=address(e),old=best.get(a);if(!old||newest(e,old)<0)best.set(a,e)}
  return [...best.entries()].map(([a,e])=>{let c={};try{c=JSON.parse(e.content)}catch{}return {address:a,event:e,def:c,owner:ownerOf(e.pubkey)}})
   .filter(x=>!x.def.retired&&x.owner&&typeof x.def.name==='string').sort((a,b)=>b.event.created_at-a.event.created_at);
 }
 function subscriptions(addr){
  const best=new Map();
  for(const e of all(KIND.SUB)){if(tag(e,'d')[0]!==addr)continue;const old=best.get(e.pubkey);if(!old||newest(e,old)<0)best.set(e.pubkey,e)}
  return [...best.values()].filter(e=>tag(e,'status')[0]==='on').map(e=>e.pubkey);
 }
 const mySubscription=addr=>all(KIND.SUB).filter(e=>e.pubkey===mine()&&tag(e,'d')[0]===addr).sort(newest)[0];
 const active=()=>!!pending||myAgents().length>0;
 async function signReplacing(kind,tags,last){const t=Math.floor(Date.now()/1000);return sign({kind,content:'',tags,created_at:last?Math.max(t,last.created_at+1):t})}
 // Each key keeps the app it was linked for (third tag value); a new one is the app that asked (#link-app).
 async function setAgents(keys,added=pending,app=linkApp()){const last=latestLink(mine()),label=k=>(last?.tags.find(t=>t[0]==='p'&&t[1]===k)||[])[2]||(k===added?app:'wizard-signal');await publish(await signReplacing(KIND.LINK,keys.map(k=>['p',k,label(k)]),last))}
 // The Wizard Social app on a Wizard links its own key once its owner is signed in there (wizard-social#7): no
 // separate step. Call it only after the owner's current link list has loaded (EOSE), so no other link is lost.
 async function ensureAgent(pk){if(!HEX.test(pk)||pk===mine()||myAgents().includes(pk))return false;await setAgents([...new Set([...myAgents(),pk])].slice(-4),pk,'wizard-social');return true}
 const linkApp=()=>sessionStorage.getItem('ws:link-app')==='wizard-social'?'wizard-social':'wizard-signal';
 function linkCard(){
  if(!pending)return '';
  const already=myAgents().includes(pending);
  // Wizard Social's own app on a Wizard (wizard-social#7) reads the people you follow for its feed.
  if(linkApp()==='wizard-social')return `<section class="settings-section channel-link"><div class="eyebrow">LINK WIZARD SOCIAL ON YOUR WIZARD</div>${already?`<h2>Your Wizard is linked.</h2><p>Posts from the people you follow here now show in Wizard Social on your Wizard.</p><button class="quiet" data-action="channel-link-done">Done</button>`:`<h2>Show your people in Wizard Social on your Wizard?</h2><p>The Wizard Social app on your Wizard (<span class="mono">${esc(short(pending))}</span>) will read the posts of the people you follow, with its own key on your behalf. Your own key stays here. You can unlink it any time.</p><button class="primary" data-action="channel-link">Link my Wizard</button><button class="quiet" data-action="channel-link-done">Not now</button>`}</section>`;
  return `<section class="settings-section channel-link"><div class="eyebrow">LINK WIZARD SIGNAL</div>${already?`<h2>Signal is linked.</h2><p>Your Signal agent can now publish your channels and pool finds for you.</p><button class="quiet" data-action="channel-link-done">Done</button>`:`<h2>Let Signal curate with you?</h2><p>Your Wizard Signal agent (<span class="mono">${esc(short(pending))}</span>) will publish the channels you share and the posts it admits to them, signed with its own key on your behalf. Your own key stays here. You can unlink it any time.</p><button class="primary" data-action="channel-link">Link Signal</button><button class="quiet" data-action="channel-link-done">Not now</button>`}</section>`;
 }
 function content(loaded){
  if(!loaded)return `<div class="loading"><span class="spinner"></span><h2>Loading channels</h2></div>`;
  const agents=myAgents(),list=definitions();
  const rows=list.map(x=>{const own=x.owner===mine(),subs=subscriptions(x.address),on=subs.includes(mine()),d=x.def;
   const finders=new Set(all(KIND.FIND).filter(f=>tag(f,'a')[0]===x.address).map(f=>ownerOf(f.pubkey)).filter(Boolean));
   return `<div class="person-row channel-row" data-address="${esc(x.address)}"><span class="channel-info"><strong>${esc(d.name)}</strong><span>${esc(d.focus||'')}</span><small>by ${esc(own?'you':person(x.owner).name)} · ${d.visibility==='public'?'Public':'Friends'} · ${subs.length} ${subs.length===1?'subscriber':'subscribers'}${finders.size?` · finds from ${finders.size} ${finders.size===1?'person':'people'}`:''}</small></span>${own?'<span class="follow following">Yours</span>':`<button class="follow ${on?'following':''}" data-action="${on?'channel-unsub':'channel-sub'}" data-id="${esc(x.address)}" aria-label="${on?'Unsubscribe from':'Subscribe to'} ${esc(d.name)}">${on?'Subscribed':'Subscribe'}</button>`}</div>`}).join('');
  return linkCard()+`<div class="section-intro"><h2>Channels from your people.</h2><p>Subscribe and your own Signal agent fills your feed’s share from that channel, pooling what it finds back in, credited to you. Each person’s agent does its own curating; the network operator can read these events.</p></div><section class="people-list">${rows||'<p class="end-note">No one has published a channel yet. Share one from Signal: edit a channel and set it to Friends or Public.</p>'}</section><section class="settings-section"><div class="eyebrow">YOUR LINKED AGENTS</div>${agents.length?agents.map(k=>`<div class="setting-row"><span class="address">${esc(short(k))}</span><button class="quiet" data-action="channel-unlink" data-id="${k}">Unlink</button></div>`).join(''):'<p class="note">No agent is linked. In Signal, open Sources and use “Link in Wizard Social”.</p>'}</section>`;
 }
 async function act(action,id){
  if(action==='channel-link'){if(!pending)return;const keys=[...new Set([...myAgents(),pending])].slice(-4);await setAgents(keys);toast(linkApp()==='wizard-social'?'Linked. Your Wizard shows your people in Wizard Social.':'Signal linked. It can now publish your channels and finds.');return render()}
  if(action==='channel-link-done'){pending='';sessionStorage.removeItem('ws:link-agent');sessionStorage.removeItem('ws:link-app');return render()}
  if(action==='channel-unlink'){await setAgents(myAgents().filter(k=>k!==id));toast('Agent unlinked.');return render()}
  if(action==='channel-sub'||action==='channel-unsub'){
   if(!/^30090:[a-f0-9]{64}:[a-z0-9_-]{1,64}$/.test(id||''))throw Error('Unknown channel.');
   await publish(await signReplacing(KIND.SUB,[['d',id],['a',id],['status',action==='channel-sub'?'on':'off']],mySubscription(id)));
   toast(action==='channel-sub'?'Subscribed. Your Signal agent picks it up on its next sync.':'Unsubscribed.');return render();
  }
 }
 return {active,content,act,ensureAgent,filters:()=>[{kinds:[KIND.CHANNEL],limit:500},{kinds:[KIND.SUB],limit:500},{kinds:[KIND.FIND],limit:500}],hasPending:()=>!!pending};
}
