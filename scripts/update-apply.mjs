#!/usr/bin/env node
import {join,resolve} from 'node:path';
import {args,readJson,required} from '../deployment/portable/lib.mjs';
import {activate} from '../deployment/portable/activate.mjs';
const a=args(),installDir=resolve(required(a,'install-dir')),state=readJson(join(installDir,'state.json'));
await activate({bundle:required(a,'bundle'),installDir,...state.config,runtime:a.runtime||state.config.runtime});
