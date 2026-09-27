#!/usr/bin/env node
import {chmodSync,cpSync,existsSync,mkdirSync,readFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {args,publisherFingerprint,required,verifyBundle,writeJson} from '../deployment/portable/lib.mjs';
import {activate} from '../deployment/portable/activate.mjs';
const a=args(),bundle=required(a,'bundle'),installDir=resolve(required(a,'install-dir')),key=resolve(required(a,'publisher-key')),publisher=required(a,'publisher');
for(const name of ['public-origin','network-api','port','data-dir'])required(a,name);
if(existsSync(join(installDir,'bootstrap.json')))throw Error('Install directory already has a trusted bootstrap; use update-apply.mjs, not install.');
if(!existsSync(key))throw Error('Pinned publisher public key does not exist.');
mkdirSync(installDir,{recursive:true,mode:0o700});const localKey=join(installDir,'publisher-public.pem');cpSync(key,localKey);chmodSync(localKey,0o600);
const bootstrap={publisher,publicKeyPath:localKey,keyFingerprint:publisherFingerprint(readFileSync(localKey)),createdAt:new Date().toISOString()};
try{verifyBundle(bundle,bootstrap);writeJson(join(installDir,'bootstrap.json'),bootstrap);await activate({bundle,installDir,dataDir:required(a,'data-dir'),publicOrigin:required(a,'public-origin'),networkApi:required(a,'network-api'),port:required(a,'port'),runtime:a.runtime||'node'});}catch(e){if(!existsSync(join(installDir,'state.json')))throw e;throw e;}
