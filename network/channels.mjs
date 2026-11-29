// Channels on Wizard Social (humanitylabs-org/wizard-os#1089, build step 3): publishing, subscribing and pooling.
// The protocol is described in docs/CHANNELS.md. These checks run on the relay; nothing here changes the
// existing kinds, so a portal or Signal that never uses channels sees the network exactly as before.
export const KIND_AGENT_LINK=10090;     // replaceable, signed by a member: which agent keys act for them
export const KIND_CHANNEL=30090;        // parameterized replaceable (d = channel id): a published channel definition
export const KIND_SUBSCRIPTION=30091;   // parameterized replaceable (d = channel address), signed by a member
export const KIND_FIND=4090;            // regular: "admitted to channel X", signed by the finder (usually their agent)
export const CHANNEL_KINDS=[KIND_AGENT_LINK,KIND_CHANNEL,KIND_SUBSCRIPTION,KIND_FIND];
export const AGENT_KINDS=[KIND_CHANNEL,KIND_FIND,5];  // what a linked agent key may publish for its member
export const PARAM_REPLACEABLE=[KIND_CHANNEL,KIND_SUBSCRIPTION];
export const MAX_AGENTS=4;
const hex=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const ADDRESS=/^30090:[a-f0-9]{64}:[a-z0-9_-]{1,64}$/;
const tags=(e,k)=>e.tags.filter(t=>t[0]===k);
const one=(e,k)=>{const t=tags(e,k);return t.length===1?t[0][1]:null};
export const dTag=e=>one(e,'d');
export const isAddress=s=>typeof s==='string'&&ADDRESS.test(s);
export const agentKeys=e=>tags(e,'p').map(t=>t[1]);
const bad=(fail,message)=>{throw fail(400,message)};
// Returns nothing; throws fail(400, ...) for an event a channel-aware client could not have made.
export function checkChannelEvent(e,fail,isMember){
 if(e.kind===KIND_AGENT_LINK){
  const keys=agentKeys(e);
  if(keys.length>MAX_AGENTS||new Set(keys).size!==keys.length||keys.some(k=>!hex(k)||k===e.pubkey||isMember(k)))bad(fail,'An agent link names up to four agent keys that are not members.');
  return;
 }
 if(e.kind===KIND_CHANNEL){
  const d=dTag(e);if(!d||!/^[a-z0-9_-]{1,64}$/.test(d))bad(fail,'A channel needs one d tag (its id).');
  let c;try{c=JSON.parse(e.content)}catch{bad(fail,'Invalid channel definition')}
  if(!c||typeof c!=='object'||Array.isArray(c)||typeof c.name!=='string'||!c.name.trim()||c.name.length>120)bad(fail,'A channel needs a name.');
  if(!c.retired&&!['friends','public'].includes(c.visibility))bad(fail,'A published channel is friends or public.');
  return;
 }
 if(e.kind===KIND_SUBSCRIPTION){
  const d=dTag(e),a=tags(e,'a');
  if(!isAddress(d)||a.length!==1||a[0][1]!==d||!['on','off'].includes(one(e,'status')))bad(fail,'A subscription names one channel address and a status.');
  return;
 }
 if(e.kind===KIND_FIND){
  const a=tags(e,'a'),i=one(e,'i');
  if(a.length!==1||!isAddress(a[0][1])||!i||i.length>200)bad(fail,'A find names one channel and one item.');
  let c;try{c=JSON.parse(e.content)}catch{bad(fail,'Invalid find')}
  if(!c||typeof c!=='object'||!c.item||typeof c.item!=='object'||c.item.id!==i||!c.scores||typeof c.scores!=='object')bad(fail,'A find carries the item and its scores.');
 }
}
