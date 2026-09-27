import http from 'node:http';
import https from 'node:https';
import {lookup} from 'node:dns/promises';
import {gunzipSync,inflateSync,brotliDecompressSync} from 'node:zlib';
import ipaddr from 'ipaddr.js';
import {Parser} from 'htmlparser2';

export function publicAddress(address){try{return ipaddr.process(address).range()==='unicast'}catch{return false}}
export function publicUrl(raw){
 const u=new URL(raw);if(!['https:','http:'].includes(u.protocol)||u.username||u.password||u.href.length>2048||u.port&&!['80','443'].includes(u.port))throw Error('Unsupported URL');
 const h=u.hostname.replace(/^\[|\]$/g,'').toLowerCase();
 if(!h.includes('.')&&!h.includes(':')||/(^|\.)(localhost|local|internal|test|invalid|onion)$/.test(h)||ipaddr.isValid(h)&&!publicAddress(h))throw Error('Private address');
 u.hash='';return u;
}
export async function safeFetch(raw,{maxBytes=1200000,timeout=6500,resolveHost=lookup}={}){
 const deadline=Date.now()+timeout;
 async function hop(raw,n){
  if(n>3||Date.now()>=deadline)throw Error('Redirect/timeout limit');const u=publicUrl(raw),host=u.hostname.replace(/^\[|\]$/g,'');
  let timer;const addresses=await Promise.race([resolveHost(host,{all:true,verbatim:true}),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('DNS timeout')),Math.min(1800,deadline-Date.now()))})]).finally(()=>clearTimeout(timer));
  if(!addresses.length||addresses.some(x=>!publicAddress(x.address)))throw Error('Private DNS result');const chosen=addresses[0];
  const result=await new Promise((resolve,reject)=>{
   const req=(u.protocol==='https:'?https:http).request(u,{method:'GET',agent:false,headers:{'User-Agent':'WizardSocialPreview/1.0 (+https://social.wizard001.com)','Accept':'text/html,application/json,image/*;q=0.8','Accept-Encoding':'identity'},lookup:(_h,options,cb)=>cb(null,...(options.all?[[chosen]]:[chosen.address,chosen.family]))},res=>{
    if([301,302,303,307,308].includes(res.statusCode)){res.destroy();resolve({redirect:res.headers.location});return}
    if(res.statusCode!==200){res.destroy();reject(Error('Source unavailable'));return}
    if(Number(res.headers['content-length'])>maxBytes){res.destroy();reject(Error('Source too large'));return}
    let size=0;const chunks=[];res.on('data',b=>{size+=b.length;if(size>maxBytes){res.destroy(Error('Source too large'));return}chunks.push(b)});res.on('error',reject);res.on('end',()=>resolve({buffer:Buffer.concat(chunks),headers:res.headers,url:u.href}));
   });const t=setTimeout(()=>req.destroy(Error('Fetch timeout')),Math.max(1,deadline-Date.now()));req.on('error',reject);req.on('close',()=>clearTimeout(t));req.end();
  });
  if(result.redirect)return hop(new URL(result.redirect,u).href,n+1);
  const enc=result.headers['content-encoding'];if(enc&&enc!=='identity'){const f={gzip:gunzipSync,deflate:inflateSync,br:brotliDecompressSync}[enc];if(!f)throw Error('Unknown encoding');result.buffer=f(result.buffer,{maxOutputLength:maxBytes})}return result;
 }
 return hop(raw,0);
}
const clean=(s,max=400)=>String(s||'').replace(/\s+/g,' ').trim().slice(0,max);
export function articleMetadata(html,url){
 const meta={},parts={title:[],h1:[],p:[]};let capture=null,text='',skip=0;
 const parser=new Parser({onopentag(name,a){if(['script','style','nav','footer','header'].includes(name)){skip++;return}if(skip)return;if(name==='meta'){const k=(a.property||a.name||'').toLowerCase();if(k&&!meta[k])meta[k]=a.content||''}if(['title','h1','p'].includes(name)&&!capture){capture=name;text=''}},ontext(t){if(capture&&!skip)text+=t},onclosetag(name){if(['script','style','nav','footer','header'].includes(name)){skip=Math.max(0,skip-1);return}if(capture===name){parts[name].push(clean(text,1200));capture=null}}},{decodeEntities:true});parser.end(html);
 const title=clean(meta['og:title']||meta['twitter:title']||parts.h1[0]||parts.title[0],240);
 const description=clean(meta['og:description']||meta['twitter:description']||meta.description||parts.p.find(p=>p.length>80)||parts.p[0],420);
 let image;const imageUrl=meta['og:image:secure_url']||meta['og:image']||meta['twitter:image'];try{if(imageUrl)image=publicUrl(new URL(imageUrl,url).href).href}catch{}
 return {type:'article',title,description,site:clean(meta['og:site_name']||new URL(url).hostname.replace(/^www\./,''),80),image};
}
export function tweetId(raw){try{const u=new URL(raw);if(!['x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com','mobile.x.com'].includes(u.hostname))return null;return u.pathname.match(/^\/(?:[a-zA-Z0-9_]+|i\/web)\/status\/(\d{10,25})(?:\/|$)/)?.[1]||null}catch{return null}}
export async function imageData(raw,fetcher=safeFetch){if(!raw)return null;try{const r=await fetcher(raw,{maxBytes:800000,timeout:4000}),b=r.buffer;let type;if(b.subarray(0,3).equals(Buffer.from([255,216,255])))type='image/jpeg';else if(b.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])))type='image/png';else if(b.subarray(0,4).toString()==='RIFF'&&b.subarray(8,12).toString()==='WEBP')type='image/webp';if(!type)return null;return 'data:'+type+';base64,'+b.toString('base64')}catch{return null}}
export async function buildPreview(raw,fetcher=safeFetch){
 const url=publicUrl(raw).href,id=tweetId(url);let preview;
 if(id){
  try{const token=(Number(id)/1e15*Math.PI).toString(36).replace(/(0+|\.)/g,'');const r=await fetcher(`https://cdn.syndication.twimg.com/tweet-result?id=${id}&lang=en&token=${token}`);const j=JSON.parse(r.buffer.toString());if(j.id_str!==id||!j.text)throw Error('No tweet');const m=j.mediaDetails?.[0];preview={type:'tweet',tweetId:id,title:clean(j.user?.name,100),handle:clean(j.user?.screen_name,40),description:j.text.slice(0,6000),truncated:!!j.note_tweet,site:'X',image:m?.media_url_https||j.photos?.[0]?.url,video:m?.type==='video'||m?.type==='animated_gif',createdAt:j.created_at}}
  catch{const r=await fetcher('https://publish.twitter.com/oembed?omit_script=true&dnt=true&url='+encodeURIComponent('https://twitter.com/i/status/'+id));const j=JSON.parse(r.buffer.toString());const m=articleMetadata(j.html||'',url);if(!j.author_name)throw Error('No tweet');preview={type:'tweet',tweetId:id,title:clean(j.author_name,100),description:m.description||m.title,site:'X',truncated:true}}
 }else{const r=await fetcher(url);if(!/text\/html|application\/xhtml\+xml/i.test(r.headers['content-type']||''))throw Error('No HTML preview');preview=articleMetadata(r.buffer.toString(),r.url);if(!preview.title)throw Error('No title')}
 const image=await imageData(preview.image,fetcher);return {...preview,url,image,fetchedAt:Date.now()};
}
