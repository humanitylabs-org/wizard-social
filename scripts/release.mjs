#!/usr/bin/env node
import {cpSync,existsSync,mkdirSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {sign} from 'node:crypto';
import {args,listFiles,required,run,sha256,stable} from '../deployment/portable/lib.mjs';

const a=args(),source=resolve(a.source||'.'),out=resolve(required(a,'out')),version=required(a,'version'),publisher=required(a,'publisher'),keyPath=required(a,'signing-key');
if(!/^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/.test(version))throw Error('Version must be semver');
if(!existsSync(keyPath))throw Error('Signing key must already exist; this command never generates publisher keys.');
for(const f of ['portal.mjs','package.json','package-lock.json','Dockerfile'])if(!existsSync(join(source,f)))throw Error(`Release source lacks ${f}`);
if(!existsSync(join(source,'dist')))throw Error('Release source lacks built dist/. Run the application build before packaging.');
if(existsSync(out))throw Error(`Refusing to replace immutable bundle directory: ${out}`);
const stage=join(dirnameOf(out),'.release-stage-'+process.pid);rmSync(stage,{recursive:true,force:true});mkdirSync(join(stage,`wizard-social-${version}`,'app'),{recursive:true,mode:0o700});
const app=join(stage,`wizard-social-${version}`,'app');
for(const f of ['portal.mjs','package.json','package-lock.json'])cpSync(join(source,f),join(app,f));
cpSync(join(source,'Dockerfile'),join(stage,`wizard-social-${version}`,'Dockerfile'));
cpSync(join(source,'dist'),join(app,'dist'),{recursive:true});
for(const f of listFiles(source).filter(f=>/^preview(?:\/|[-_].*\.mjs$)/.test(f))) {const dest=join(app,f);mkdirSync(dirnameOf(dest),{recursive:true});cpSync(join(source,f),dest);}
writeFileSync(join(app,'release.json'),stable({version,protocol:1,apiCompatibility:'protocol 1; same-protocol adjacent product releases',entry:'portal.mjs'})+'\n',{mode:0o644});
run('npm',['ci','--omit=dev','--ignore-scripts'],{cwd:app});
mkdirSync(out,{recursive:true,mode:0o700});const artifact=`wizard-social-${version}.tar.gz`;run('tar',['--sort=name','--mtime=@0','--owner=0','--group=0','--numeric-owner','-czf',join(out,artifact),'-C',stage,`wizard-social-${version}`]);
const manifest={artifact,dockerBase:'node:22-alpine@sha256:0a7108bf6c7bf5de370ffb1a3ed6be93d405b43ff159f681a8d18c0e2bc2e402',apiCompatibility:'protocol 1; same-protocol adjacent product releases',files:listFiles(app).map(path=>({path,sha256:sha256(readFileSync(join(app,path)))})),protocol:1,publisher,sha256:sha256(readFileSync(join(out,artifact))),version};
writeFileSync(join(out,'manifest.json'),stable(manifest)+'\n',{mode:0o644});
writeFileSync(join(out,'manifest.sig'),sign(null,Buffer.from(stable(manifest)),readFileSync(keyPath)).toString('base64')+'\n',{mode:0o644});
rmSync(stage,{recursive:true,force:true});console.log(JSON.stringify({ok:true,bundle:out,artifact,version,protocol:1}));
function dirnameOf(path){return path.slice(0,path.lastIndexOf('/'))||'.';}
