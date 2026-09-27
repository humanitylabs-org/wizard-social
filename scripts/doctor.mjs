#!/usr/bin/env node
import {existsSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {args,checkRuntime,readJson,required,waitHealth} from '../deployment/portable/lib.mjs';
const installDir=resolve(required(args(),'install-dir'));try{checkRuntime();const state=readJson(join(installDir,'state.json'));for(const p of ['bootstrap.json','publisher-public.pem',join('releases',state.current.version,'app','portal.mjs')])if(!existsSync(join(installDir,p)))throw Error(`Missing ${p}`);await waitHealth(state.config.port,state.current.version,null);console.log(JSON.stringify({ok:true,version:state.current.version,protocol:1,runtime:state.current.runtime,bind:'loopback health check passed'}));}catch(e){console.error(`ERROR: ${e.message}`);process.exitCode=1;}
