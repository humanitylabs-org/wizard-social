import assert from 'node:assert/strict';
import test from 'node:test';
import {latestSignedRelease} from '../deployment/portable/lib.mjs';

const signed=(v,extra={})=>({tag_name:`v${v}`,draft:false,prerelease:false,assets:['manifest.json','manifest.sig',`wizard-social-${v}.tar.gz`].map(name=>({name})),...extra});

test('the portal updater takes the newest signed portal release, not a newer Wizard app release (wizard-social#37)',()=>{
  const app={tag_name:'v0.4.11',draft:false,prerelease:false,assets:[]};
  assert.equal(latestSignedRelease([app,signed('0.2.1'),signed('0.2.0')]).tag_name,'v0.2.1');
  assert.equal(latestSignedRelease([signed('0.2.0'),signed('0.2.10'),signed('0.2.9')]).tag_name,'v0.2.10');
  assert.equal(latestSignedRelease([signed('0.3.0',{draft:true}),signed('0.3.1',{prerelease:true}),signed('0.2.1')]).tag_name,'v0.2.1');
  const half=signed('0.2.5');half.assets=half.assets.filter(a=>a.name!=='manifest.sig');
  assert.equal(latestSignedRelease([half,signed('0.2.1')]).tag_name,'v0.2.1');
  assert.equal(latestSignedRelease([app]),null);
  assert.equal(latestSignedRelease([]),null);
});
