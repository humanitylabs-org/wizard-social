#!/usr/bin/env node
import {resolve} from 'node:path';
import {args,required} from '../deployment/portable/lib.mjs';
import {rollback} from '../deployment/portable/activate.mjs';
await rollback(resolve(required(args(),'install-dir')));
