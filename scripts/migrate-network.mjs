#!/usr/bin/env node
// Stop the old writer before --apply. Never re-sign or replay replacement/deletion state.
import {DatabaseSync} from 'node:sqlite';
import {readFileSync,writeFileSync} from 'node:fs';
import {verifyEvent} from 'nostr-tools';
import {args,required,stable,sha256} from '../deployment/portable/lib.mjs';
export const tables=['members','events','invites','tombstones','preferences','commands'];
export function snapshot(path){const db=new DatabaseSync(path,{readOnly:true});db.exec('BEGIN');try{const result={format:1,tables:Object.fromEntries(tables.map(t=>[t,db.prepare(`SELECT * FROM ${t}`).all()]))};for(const row of result.tables.events)if(!verifyEvent(JSON.parse(row.json)))throw Error('Invalid signed event in source');return result}finally{db.exec('ROLLBACK');db.close()}}
export function comparable(x){return stable(Object.fromEntries(Object.entries(x.tables).map(([k,rows])=>[k,rows.map(stable).sort()])))}
if(process.argv[1]&&import.meta.url===new URL(process.argv[1],`file://${process.cwd()}/`).href){
 const a=args(),source=snapshot(required(a,'source')),dest=new URL(required(a,'network-api')).origin;
 if(!dest.startsWith('https://')&&!dest.startsWith('http://127.0.0.1:'))throw Error('HTTPS network required');
 const prefs=source.tables.preferences;source.tables.preferences=[];
 if(prefs.length&&!a['preferences-output'])throw Error('Explicit private preference export destination is required');
 if(prefs.length)writeFileSync(a['preferences-output'],JSON.stringify(prefs),{mode:0o600});
 const token=readFileSync(required(a,'admin-token-file'),'utf8').trim();
 const request=async(path,body)=>{const r=await fetch(dest+path,{method:body?'POST':'GET',headers:{authorization:'Bearer '+token,'content-type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});if(!r.ok)throw Error('Migration endpoint failed: '+r.status);return r.json()};
 if(a.apply){await request('/admin/import',source)}
 const target=await request('/admin/export');if(comparable(target)!==comparable(source))throw Error('Exact source/target table comparison failed');
 const result={ok:true,network:dest,counts:Object.fromEntries(Object.entries(source.tables).map(([k,v])=>[k,v.length])),signedEventsPreserved:true,sourceDigest:sha256(comparable(source)),privatePreferencesExported:prefs.length};
 if(a.receipt)writeFileSync(a.receipt,JSON.stringify(result,null,2),{mode:0o600});console.log(JSON.stringify(result));
}
