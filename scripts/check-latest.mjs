#!/usr/bin/env node
// Fetch release data through GitHub CLI, then verify with the already pinned publisher.
// Downloads are inert: this command never applies or executes the release.
import {mkdtempSync,renameSync,existsSync,rmSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {spawnSync} from 'node:child_process';
import {args,required,readJson,verifyBundle,compareVersions} from '../deployment/portable/lib.mjs';
const a=args(),root=resolve(required(a,'install-dir')),repo=required(a,'repository');
if(!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo))throw Error('Repository must be OWNER/REPO');
function gh(argv){const r=spawnSync('gh',argv,{encoding:'utf8',maxBuffer:2_000_000});if(r.status!==0)throw Error('GitHub request failed. Check repository access with gh auth status.');return r.stdout}
const release=JSON.parse(gh(['api',`repos/${repo}/releases/latest`]));
if(release.draft||release.prerelease||!/^v\d+\.\d+\.\d+$/.test(release.tag_name))throw Error('Latest release must be a stable vX.Y.Z tag');
const version=release.tag_name.slice(1),artifact=`wizard-social-${version}.tar.gz`,names=['manifest.json','manifest.sig',artifact];
for(const n of names)if(!release.assets.some(x=>x.name===n))throw Error('Release is missing '+n);
const dir=mkdtempSync(join(root,'.download-'));
try{
 gh(['release','download',release.tag_name,'--repo',repo,'--dir',dir,...names.flatMap(n=>['--pattern',n])]);
 const manifest=verifyBundle(dir,readJson(join(root,'bootstrap.json')));if(manifest.version!==version)throw Error('Signed version differs from GitHub tag');
 const current=readJson(join(root,'state.json')).current.version;
 const cmp=(x,y)=>{const aa=x.split('.').map(Number),bb=y.split('.').map(Number);for(let i=0;i<3;i++)if(aa[i]!==bb[i])return aa[i]-bb[i];return 0};
 const dest=join(root,'download-'+release.tag_name);if(existsSync(dest)){const prior=verifyBundle(dest,readJson(join(root,'bootstrap.json')));if(prior.sha256!==manifest.sha256)throw Error('Published tag changed its immutable artifact');rmSync(dir,{recursive:true});}else renameSync(dir,dest);
 console.log(JSON.stringify({ok:true,current,available:version,updateAvailable:compareVersions(version,current)>0,bundle:dest,release:release.html_url,apply:`node scripts/update-apply.mjs --install-dir ${JSON.stringify(root)} --bundle ${JSON.stringify(dest)}`}));
}catch(e){rmSync(dir,{recursive:true,force:true});throw e}
