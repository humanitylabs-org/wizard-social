import {existsSync,rmSync,mkdirSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {homedir} from 'node:os';
import {spawnSync} from 'node:child_process';
import {args,atomicRelease,checkRuntime,copyData,compareVersions,lock,readJson,required,run,safeExtract,startNode,stopPid,verifyBundle,waitHealth,writeJson,sha256} from './lib.mjs';

export async function activate(options){
 const {bundle,installDir,dataDir,networkApi,port,publicOrigin,runtime='node',embedOrigin='',privateOrigin='',basePath=''}=options;checkRuntime();
 const root=resolve(installDir),statePath=join(root,'state.json'),bootstrap=readJson(join(root,'bootstrap.json')),release=verifyBundle(bundle,bootstrap);
 if(!['node','docker','systemd'].includes(runtime))throw Error('Runtime must be node, systemd or docker');
 if(resolve(dataDir)===root||root.startsWith(resolve(dataDir)+'/')||['releases','backups'].some(x=>resolve(dataDir).startsWith(join(root,x)+'/')))throw Error('Data directory must be separate from release code and backups');
 const releaseDir=join(root,'releases',release.version),unlock=lock(root);let previous,backup,started,stopped=false,backupReady=false;
 try{
  previous=existsSync(statePath)?readJson(statePath):null;
  if(previous&&compareVersions(release.version,previous.current.version)<=0)throw Error('Normal updates require a newer signed version; use explicit rollback');
  if(!existsSync(releaseDir)){const extracted=safeExtract(bundle);try{atomicRelease(extracted.app,releaseDir)}finally{rmSync(extracted.dest,{recursive:true,force:true})}}
  const config={installDir:root,dataDir:resolve(dataDir),networkApi,port:Number(port),publicOrigin,runtime,embedOrigin,privateOrigin,basePath};
  // Build before interrupting the healthy installation; all app dependencies are in the signed bundle.
  const imageId=runtime==='docker'?buildImage(releaseDir,release.version,root):undefined;
  backup=join(root,'backups',`${Date.now()}-${previous?.current?.version||'none'}`);
  if(previous?.current){await stopRuntime(previous.current);stopped=true}
  copyData(dataDir,backup);backupReady=true;
  started=await startRuntime(releaseDir,release.version,config,imageId);await waitHealth(config.port,release.version,started.child);
  writeJson(statePath,{bootstrap:{publisher:bootstrap.publisher,keyFingerprint:bootstrap.keyFingerprint},config,current:{version:release.version,releaseDir,runtime,id:started.id,imageId:started.imageId||null,artifactSha256:release.sha256},previous:previous?.current||null,lastBackup:backup,updatedAt:new Date().toISOString()});
  console.log(JSON.stringify({ok:true,version:release.version,runtime,health:`http://127.0.0.1:${port}/health`}));
 }catch(error){
  if(started)await stopRuntime({runtime,id:started.id});
  if(backupReady)copyData(backup,dataDir);
  if(stopped&&previous?.current){try{const recovered=await startRuntime(previous.current.releaseDir,previous.current.version,previous.config,previous.current.imageId);await waitHealth(previous.config.port,previous.current.version,recovered.child);writeJson(statePath,{...previous,current:{...previous.current,id:recovered.id,imageId:recovered.imageId||null}})}catch(recovery){throw Error(`Update failed (${error.message}); old runtime recovery failed: ${recovery.message}`)}}
  throw Error(`Update not applied; existing data retained${stopped?' and previous runtime restored':''}: ${error.message}`);
 }finally{unlock()}
}
export async function rollback(installDir){
 const root=resolve(installDir),statePath=join(root,'state.json'),state=readJson(statePath),old=state.previous;
 if(!old)throw Error('No previous immutable release is available');
 if(!existsSync(state.lastBackup))throw Error('Verified rollback backup is missing');
 const unlock=lock(root),currentBackup=join(root,'backups',`${Date.now()}-before-manual-rollback`);let recovered,stopped=false,backupReady=false;
 try{
  await stopRuntime(state.current);stopped=true;copyData(state.config.dataDir,currentBackup);backupReady=true;
  copyData(state.lastBackup,state.config.dataDir);
  recovered=await startRuntime(old.releaseDir,old.version,{...state.config,runtime:old.runtime},old.imageId);await waitHealth(state.config.port,old.version,recovered.child);
  writeJson(statePath,{...state,current:{...old,id:recovered.id,imageId:recovered.imageId||null},previous:state.current,lastBackup:currentBackup,updatedAt:new Date().toISOString()});console.log(JSON.stringify({ok:true,version:old.version,rolledBackFrom:state.current.version}));
 }catch(error){
  if(recovered)await stopRuntime({runtime:old.runtime,id:recovered.id});if(backupReady)copyData(currentBackup,state.config.dataDir);
  if(stopped){try{const restored=await startRuntime(state.current.releaseDir,state.current.version,state.config,state.current.imageId);await waitHealth(state.config.port,state.current.version,restored.child);writeJson(statePath,{...state,current:{...state.current,id:restored.id,imageId:restored.imageId||null}})}catch(recovery){throw Error(`Rollback failed (${error.message}); current runtime recovery failed: ${recovery.message}`)}}
  throw Error(`Rollback not applied; current data retained: ${error.message}`);
 }finally{unlock()}
}
function dockerOutput(args){const r=spawnSync('docker',args,{encoding:'utf8'});if(r.status!==0)throw Error('Docker operation failed: '+args.slice(0,2).join(' '));return r.stdout.trim()}
function buildImage(releaseDir,version,root){const tag=`wizard-social-${sha256(root).slice(0,12)}:${version}`;run('docker',['build','--tag',tag,'.'],{cwd:releaseDir});const id=dockerOutput(['image','inspect',tag,'--format','{{.Id}}']);if(!/^sha256:[a-f0-9]{64}$/.test(id))throw Error('Docker image ID was not valid');return id}
async function startRuntime(releaseDir,version,config,imageId){
 if(config.runtime==='systemd'){const name='wizard-social-'+sha256(config.installDir).slice(0,12);const unitDir=join(homedir(),'.config/systemd/user');mkdirSync(unitDir,{recursive:true});const launcher=join(config.installDir,'launcher.mjs');writeJson(join(config.installDir,'run.json'),{releaseDir,config});writeFileSync(launcher,`import{readFileSync}from'node:fs';import{pathToFileURL}from'node:url';const {releaseDir,config}=JSON.parse(readFileSync(new URL('./run.json',import.meta.url)));const {createPortal}=await import(pathToFileURL(releaseDir+'/app/portal.mjs'));const p=createPortal({origin:config.publicOrigin,networkApi:config.networkApi,embedOrigin:config.embedOrigin||'',privateOrigin:config.privateOrigin||'',basePath:config.basePath||'',dataDir:config.dataDir,port:config.port});await p.listen();for(const s of ['SIGTERM','SIGINT'])process.on(s,async()=>{await p.close();process.exit(0)});`,{mode:0o600});const quote=s=>'"'+s.replaceAll('\\','\\\\').replaceAll('"','\\"').replaceAll('%','%%')+'"';writeFileSync(join(unitDir,name+'.service'),`[Unit]\nDescription=Wizard Social personal portal\nAfter=network-online.target\n[Service]\nExecStart=${quote(process.execPath)} ${quote(launcher)}\nRestart=on-failure\nRestartSec=3\nTimeoutStopSec=45\nUMask=0077\nNoNewPrivileges=true\n[Install]\nWantedBy=default.target\n`);run('systemctl',['--user','daemon-reload']);run('systemctl',['--user','enable','--now',name+'.service']);return{id:name,child:null}}
 if(config.runtime==='node'){const child=startNode(releaseDir,config);return{id:String(child.pid),child}}
 const name=`wizard-social-${sha256(config.installDir).slice(0,12)}`;imageId=imageId||buildImage(releaseDir,version,config.installDir);
 run('docker',['run','-d','--restart','unless-stopped','--security-opt','no-new-privileges','--cap-drop','ALL','--name',name,'-p',`127.0.0.1:${config.port}:${config.port}`,'-v',`${config.dataDir}:/data`,'-e',`PUBLIC_ORIGIN=${config.publicOrigin}`,'-e',`NETWORK_API=${config.networkApi}`,'-e',`EMBED_ORIGIN=${config.embedOrigin||''}`,'-e',`PRIVATE_ORIGIN=${config.privateOrigin||''}`,'-e',`BASE_PATH=${config.basePath||''}`,'-e',`PORT=${config.port}`,'-e','DATA_DIR=/data','-e','BIND_HOST=0.0.0.0',imageId]);return{id:name,imageId,child:null};
}
async function stopRuntime(current){
 if(current.runtime==='systemd'){run('systemctl',['--user','stop',current.id+'.service']);return}
 if(current.runtime==='docker'){const q=spawnSync('docker',['inspect',current.id],{encoding:'utf8'});if(q.status!==0){if(q.stderr.includes('No such object'))return;throw Error('Cannot verify current Docker runtime')}run('docker',['stop','--time','40',current.id],{stdio:'ignore'});run('docker',['rm',current.id],{stdio:'ignore'})}
 else {const q=spawnSync('ps',['-p',String(current.id),'-o','args='],{encoding:'utf8'});if(q.stdout.trim()&&current.releaseDir&&!q.stdout.includes(join(current.releaseDir,'app','portal.mjs')))throw Error('PID no longer belongs to this installation');await stopPid(Number(current.id))}
}
if(process.argv[1]&&import.meta.url===new URL(process.argv[1],`file://${process.cwd()}/`).href){const a=args();activate({bundle:required(a,'bundle'),installDir:required(a,'install-dir'),dataDir:required(a,'data-dir'),publicOrigin:required(a,'public-origin'),networkApi:required(a,'network-api'),port:required(a,'port'),runtime:a.runtime||'node',embedOrigin:a['embed-origin']||'',privateOrigin:a['private-origin']||'',basePath:a['base-path']||''}).catch(e=>{console.error(`ERROR: ${e.message}`);process.exitCode=1})}
