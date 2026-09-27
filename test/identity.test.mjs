import test from 'node:test';
import assert from 'node:assert/strict';
import {generateSecretKey,getPublicKey,finalizeEvent,verifyEvent} from 'nostr-tools';
import {createLocalIdentity,unlockLocalIdentity,importRecovery,migrateLegacyIdentity,connectNip07,isLegacyRecord} from '../src/identity.js';

const template=()=>({kind:1,created_at:1_700_000_000,tags:[['t','identity']],content:'a human message'});

test('encrypted local identity rejects a wrong passphrase',()=>{
 const {record}=createLocalIdentity('correct horse battery staple');
 assert.throws(()=>unlockLocalIdentity(record,'wrong passphrase'),/could not unlock/);
});

test('encrypted NIP-49 recovery round trip preserves the exact public key',async()=>{
 const {identity,record}=createLocalIdentity('correct horse battery staple');
 const restored=importRecovery(record.ncryptsec,'correct horse battery staple');
 assert.equal(restored.identity.pubkey,identity.pubkey);
 assert.equal(unlockLocalIdentity(record,'correct horse battery staple').pubkey,identity.pubkey);
 assert.equal((await restored.identity.sign(template())).pubkey,identity.pubkey);
});

test('legacy raw-secret migration verifies ciphertext before caller replaces storage',async()=>{
 const key=generateSecretKey(),legacy={type:'local',pubkey:getPublicKey(key),secret:Array.from(key,x=>x.toString(16).padStart(2,'0')).join('')};
 assert.equal(isLegacyRecord(legacy),true);
 const migrated=migrateLegacyIdentity(legacy,'migration passphrase');
 assert.equal(migrated.record.pubkey,legacy.pubkey);
 assert.equal(typeof migrated.record.ncryptsec,'string');
 assert.equal('secret' in migrated.record,false);
 assert.equal(unlockLocalIdentity(migrated.record,'migration passphrase').pubkey,legacy.pubkey);
 assert.equal(legacy.secret.length,64,'caller still owns old storage until save is confirmed');
});

test('NIP-07 accepts only an exact, valid returned event',async()=>{
 const key=generateSecretKey(),pubkey=getPublicKey(key),nostr={getPublicKey:async()=>pubkey,signEvent:async e=>finalizeEvent(e,key)};
 const identity=await connectNip07(nostr),event=await identity.sign(template());
 assert.equal(verifyEvent(event),true);
 assert.equal(event.pubkey,pubkey);
 const altered={getPublicKey:async()=>pubkey,signEvent:async e=>finalizeEvent({...e,content:'changed'},key)};
 await assert.rejects(connectNip07(altered).then(i=>i.sign(template())),/changed the event/);
});
