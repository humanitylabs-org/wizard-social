import {existsSync,mkdirSync,readFileSync,rmSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {args,atomicRelease,checkRuntime,copyData,lock,readJson,required,run,safeExtract,startNode,stopPid,verifyBundle,waitHealth,writeJson} from './lib.mjs';

export async function activate(options){
 const {bundle,installDir,dataDir,networkApi,port,publicOrigin,runtime='node'}=options; checkRuntime();
 const root=resolve(installDir),statePath=join(root,'state.json'),bootstrap=readJson(join(root,'bootstrap.json')),release=verifyBundle(bundle,bootstrap);
 if(runtime!=='node'&&runtime!=='docker')throw Error('--runtime must be node or docker');
 const releaseDir=join(root,'releases',release.version),unlock=lock(root); let previous,backup,started;
 try{
  if(!existsSync(releaseDir)){const extracted=safeExtract(bundle);try{run('npm',['ci','--omit=dev','--ignore-scripts'],{cwd:extracted.app});atomicRelease(extracted.app,releaseDir);rmSync(extracted.dest,{recursive:true,force:true});}catch(e){rmSync(extracted.dest,{recursive:true,force:true});throw e;}}
  previous=existsSync(statePath)?readJson(statePath):null;
  backup=join(root,'backups',`${Date.now()}-${previous?.current?.version||'none'}`);copyData(dataDir,backup);
  if(previous?.current)await stopRuntime(previous.current);
  const config={installDir:root,dataDir:resolve(dataDir),networkApi,port:Number(port),publicOrigin,runtime};
  started=await startRuntime(releaseDir,release.version,config);await waitHealth(config.port,release.version,started.child);
  writeJson(statePath,{bootstrap:{publisher:bootstrap.publisher,keyFingerprint:bootstrap.keyFingerprint},config,current:{version:release.version,releaseDir,runtime,id:started.id},previous:previous?.current||null,lastBackup:backup,updatedAt:new Date().toISOString()});
  console.log(JSON.stringify({ok:true,version:release.version,runtime,health:`http://127.0.0.1:${port}/health`}));
 }catch(error){
  if(started)await stopRuntime({runtime,id:started.id});
  if(backup){copyData(backup,dataDir);if(previous?.current){try{const recovered=await startRuntime(previous.current.releaseDir,previous.current.version,{installDir:root,dataDir:resolve(dataDir),networkApi,port:Number(port),publicOrigin,runtime:previous.current.runtime});await waitHealth(Number(port),previous.current.version,recovered.child);writeJson(statePath,{...previous,current:{...previous.current,id:recovered.id}}); }catch(recovery){throw Error(`Candidate failed (${error.message}); data restored but old release recovery failed: ${recovery.message}`);}}}
  throw Error(`Candidate failed and rollback was compensated: ${error.message}`);
 }finally{unlock();}
}
export async function rollback(installDir){
 const root=resolve(installDir),statePath=join(root,'state.json'),state=readJson(statePath),old=state.previous;
 if(!old)throw Error('No previous immutable release is available for rollback.');
 const unlock=lock(root),currentBackup=join(root,'backups',`${Date.now()}-before-manual-rollback`);let recovered;
 try{copyData(state.config.dataDir,currentBackup);await stopRuntime(state.current);copyData(state.lastBackup,state.config.dataDir);recovered=await startRuntime(old.releaseDir,old.version,{...state.config,runtime:old.runtime});await waitHealth(state.config.port,old.version,recovered.child);writeJson(statePath,{...state,current:{...old,id:recovered.id},previous:state.current,lastBackup:currentBackup,updatedAt:new Date().toISOString()});console.log(JSON.stringify({ok:true,version:old.version,rolledBackFrom:state.current.version}));
 }catch(error){if(recovered)await stopRuntime({runtime:old.runtime,id:recovered.id});copyData(currentBackup,state.config.dataDir);try{const restored=await startRuntime(state.current.releaseDir,state.current.version,{...state.config,runtime:state.current.runtime});await waitHealth(state.config.port,state.current.version,restored.child);writeJson(statePath,state);}catch(recovery){throw Error(`Rollback failed (${error.message}); current release recovery failed: ${recovery.message}`);}throw Error(`Rollback failed; current release and data were restored: ${error.message}`);
 }finally{unlock();}
}

async function startRuntime(releaseDir,version,config){
 if(config.runtime==='node'){const child=startNode(releaseDir,config);return {id:String(child.pid),child};}
 const name=`wizard-social-${version.replace(/[^A-Za-z0-9_.-]/g,'_')}`;run('docker',['build','--tag',`wizard-social:${version}`,'.'],{cwd:releaseDir});run('docker',['rm','-f',name],{stdio:'ignore'});run('docker',['run','-d','--name',name,'-p',`127.0.0.1:${config.port}:${config.port}`,'-v',`${config.dataDir}:/data`,'-e',`PUBLIC_ORIGIN=${config.publicOrigin}`,'-e',`NETWORK_API=${config.networkApi}`,'-e',`PORT=${config.port}`,'-e','DATA_DIR=/data','-e','BIND_HOST=0.0.0.0',`wizard-social:${version}`]);return {id:name,child:null};
}
async function stopRuntime(current){if(current.runtime==='docker'){try{run('docker',['rm','-f',current.id],{stdio:'ignore'});}catch{}}else{stopPid(Number(current.id));await new Promise(r=>setTimeout(r,250));}}

if(import.meta.url===new URL(process.argv[1],`file://${process.cwd()}/`).href){const a=args();activate({bundle:required(a,'bundle'),installDir:required(a,'install-dir'),dataDir:required(a,'data-dir'),publicOrigin:required(a,'public-origin'),networkApi:required(a,'network-api'),port:required(a,'port'),runtime:a.runtime||'node'}).catch(e=>{console.error(`ERROR: ${e.message}`);process.exitCode=1;});}
