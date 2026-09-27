#!/usr/bin/env node
import {join,resolve} from 'node:path';
import {args,compareVersions,readJson,required,verifyBundle} from '../deployment/portable/lib.mjs';
const a=args(),installDir=resolve(required(a,'install-dir')),bundle=required(a,'bundle'),state=readJson(join(installDir,'state.json')),bootstrap=readJson(join(installDir,'bootstrap.json')),candidate=verifyBundle(bundle,bootstrap);
console.log(JSON.stringify({ok:true,current:state.current.version,candidate:candidate.version,updateAvailable:compareVersions(candidate.version,state.current.version)>0,publisher:candidate.publisher,protocol:candidate.protocol}));
