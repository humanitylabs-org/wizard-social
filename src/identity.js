import {generateSecretKey,getPublicKey,finalizeEvent,nip19,verifyEvent} from 'nostr-tools';
import * as nip49 from 'nostr-tools/nip49';

const hex=key=>Array.from(key,x=>x.toString(16).padStart(2,'0')).join('');
const bytes=secret=>{
 if(typeof secret!=='string'||!/^[0-9a-f]{64}$/i.test(secret))throw Error('This device key is invalid. Restore from a recovery backup instead.');
 return Uint8Array.from(secret.match(/../g).map(x=>parseInt(x,16)));
};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);

function checkedKey(key,expected){
 if(!(key instanceof Uint8Array)||key.length!==32)throw Error('That recovery key is not valid.');
 const pubkey=getPublicKey(key);
 if(expected&&pubkey!==expected)throw Error('This key does not match this identity. Nothing was changed.');
 return {key,pubkey};
}

export function assertExactSignedEvent(event,template,pubkey){
 if(!event||event.pubkey!==pubkey||!verifyEvent(event))throw Error('Your signer returned an invalid event.');
 for(const field of ['kind','content','created_at'])if(event[field]!==template[field])throw Error('Your signer changed the event. Nothing was sent.');
 if(!same(event.tags,template.tags))throw Error('Your signer changed the event tags. Nothing was sent.');
 return event;
}

function localAdapter(key,pubkey){
 return Object.freeze({type:'local',pubkey,async sign(template){return finalizeEvent(template,key)}});
}

export function createLocalIdentity(passphrase){
 if(typeof passphrase!=='string'||passphrase.length<8)throw Error('Use a passphrase with at least 8 characters.');
 const key=generateSecretKey(),pubkey=getPublicKey(key),ncryptsec=nip49.encrypt(key,passphrase);
 // Do not accept a record until the exact ciphertext reopens to the same key.
 const verified=checkedKey(nip49.decrypt(ncryptsec,passphrase),pubkey);
 return {identity:localAdapter(verified.key,pubkey),record:{type:'local',version:1,pubkey,ncryptsec}};
}

export function unlockLocalIdentity(record,passphrase){
 if(!record||record.type!=='local'||typeof record.ncryptsec!=='string')throw Error('This browser does not have an encrypted local identity.');
 try{const {key,pubkey}=checkedKey(nip49.decrypt(record.ncryptsec,passphrase),record.pubkey);return localAdapter(key,pubkey)}catch(error){if(error.message.includes('does not match'))throw error;throw Error('That passphrase could not unlock this identity.');}
}

export function importRecovery(ncryptsec,passphrase){
 if(typeof ncryptsec!=='string'||!nip19.NostrTypeGuard.isNcryptsec(ncryptsec.trim()))throw Error('Use an encrypted ncryptsec recovery backup.');
 try{const {key,pubkey}=checkedKey(nip49.decrypt(ncryptsec.trim(),passphrase));return {identity:localAdapter(key,pubkey),record:{type:'local',version:1,pubkey,ncryptsec:ncryptsec.trim()}}}catch{throw Error('That recovery backup or passphrase is not valid.');}
}

export function importLegacyNsec(nsec,passphrase){
 if(typeof nsec!=='string')throw Error('Use an encrypted ncryptsec recovery backup.');
 let decoded;try{decoded=nip19.decode(nsec.trim())}catch{throw Error('That recovery key is not valid.');}
 if(decoded.type!=='nsec')throw Error('That recovery key is not valid.');
 const {key,pubkey}=checkedKey(decoded.data);
 if(typeof passphrase!=='string'||passphrase.length<8)throw Error('Choose a passphrase with at least 8 characters to encrypt this device.');
 const ncryptsec=nip49.encrypt(key,passphrase);
 checkedKey(nip49.decrypt(ncryptsec,passphrase),pubkey);
 return {identity:localAdapter(key,pubkey),record:{type:'local',version:1,pubkey,ncryptsec}};
}

export function legacyIdentity(record){
 if(!record||record.type!=='local'||typeof record.secret!=='string')return null;
 const {key,pubkey}=checkedKey(bytes(record.secret),record.pubkey);
 return {pubkey,secret:hex(key)};
}

export function migrateLegacyIdentity(record,passphrase){
 const legacy=legacyIdentity(record);
 if(!legacy)throw Error('No legacy browser key needs migration.');
 if(typeof passphrase!=='string'||passphrase.length<8)throw Error('Choose a passphrase with at least 8 characters.');
 const key=bytes(legacy.secret),ncryptsec=nip49.encrypt(key,passphrase);
 checkedKey(nip49.decrypt(ncryptsec,passphrase),legacy.pubkey);
 return {identity:localAdapter(key,legacy.pubkey),record:{type:'local',version:1,pubkey:legacy.pubkey,ncryptsec}};
}

export async function connectNip07(nostr){
 if(!nostr?.getPublicKey||!nostr?.signEvent)throw Error('No NIP-07 browser signer was found. Install or unlock one, then try again.');
 const pubkey=await nostr.getPublicKey();
 if(typeof pubkey!=='string'||!/^[0-9a-f]{64}$/i.test(pubkey))throw Error('Your browser signer did not provide a valid public identity.');
 return Object.freeze({type:'nip07',pubkey,async sign(template){return assertExactSignedEvent(await nostr.signEvent(template),template,pubkey)}});
}

export function nip07Record(identity){return {type:'nip07',version:1,pubkey:identity.pubkey};}
export function recoveryExport(record){if(record?.type!=='local'||!nip19.NostrTypeGuard.isNcryptsec(record.ncryptsec))throw Error('Unlock a local identity before exporting it.');return record.ncryptsec;}
export function isLegacyRecord(record){return Boolean(record?.type==='local'&&typeof record.secret==='string'&&!record.ncryptsec);}
