#!/usr/bin/env node
import {join,resolve} from 'node:path';
import {args,readJson,required} from '../deployment/portable/lib.mjs';
import {activate} from '../deployment/portable/activate.mjs';
const a=args(),installDir=resolve(required(a,'install-dir')),state=readJson(join(installDir,'state.json'));const config={...state.config,privateOrigin:a['private-origin']??state.config.privateOrigin??'',basePath:a['base-path']??state.config.basePath??''};
await activate({bundle:required(a,'bundle'),installDir,...config,runtime:a.runtime||config.runtime});
