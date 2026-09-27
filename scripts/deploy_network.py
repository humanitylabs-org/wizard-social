#!/usr/bin/env python3
"""Deploy Cloudflare-native network. Credentials come only from environment.
Run after: npx esbuild network/worker.mjs --bundle --format=esm --outfile=artifacts/network-worker.mjs
"""
import argparse,json,os,secrets
from pathlib import Path
import requests
p=argparse.ArgumentParser();p.add_argument('--hostname',required=True);p.add_argument('--script',required=True);p.add_argument('--portal-origins',required=True);p.add_argument('--state-dir',required=True);p.add_argument('--zone',required=True);p.add_argument('--replace-domain',action='store_true');a=p.parse_args()
base='https://api.cloudflare.com/client/v4';h={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN']}
def call(method,path,**kwargs):
 r=requests.request(method,base+path,headers=h,timeout=90,**kwargs);d=r.json()
 if not d.get('success'):raise RuntimeError(str(d.get('errors')))
 return d.get('result')
accounts=call('GET','/accounts');account=os.environ.get('CLOUDFLARE_ACCOUNT_ID')
if not account:
 if len(accounts)!=1:raise RuntimeError('Set CLOUDFLARE_ACCOUNT_ID explicitly')
 account=accounts[0]['id']
zones=call('GET','/zones',params={'name':a.zone});assert len(zones)==1;zone=zones[0]['id']
state=Path(a.state_dir);state.mkdir(parents=True,exist_ok=True,mode=0o700);key=state/'admin-token'
if not key.exists():
 fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as f:f.write(secrets.token_hex(32))
url=f'/accounts/{account}/workers/scripts/{a.script}'
existing=requests.get(base+url+'/settings',headers=h,timeout=30).json()
metadata={'main_module':'worker.mjs','compatibility_date':'2025-01-01','compatibility_flags':['nodejs_compat'],'bindings':[{'type':'durable_object_namespace','name':'NETWORK','class_name':'SocialNetwork'},{'type':'plain_text','name':'NETWORK_ORIGIN','text':'https://'+a.hostname},{'type':'plain_text','name':'PORTAL_ORIGINS','text':a.portal_origins},{'type':'secret_text','name':'ADMIN_TOKEN','text':key.read_text().strip()}]}
if not existing.get('success'):metadata['migrations']={'new_tag':'v1','new_sqlite_classes':['SocialNetwork']}
script=Path(__file__).resolve().parents[1]/'artifacts/network-worker.mjs'
call('PUT',url,files={'metadata':('metadata',json.dumps(metadata),'application/json'),'worker.mjs':('worker.mjs',script.read_bytes(),'application/javascript+module')})
call('PUT',f'/accounts/{account}/workers/domains',json={'hostname':a.hostname,'service':a.script,'environment':'production','zone_id':zone,'override_existing_origin':a.replace_domain})
call('POST',url+'/subdomain',json={'enabled':False,'previews_enabled':False})
settings=call('GET',url+'/settings');assert any(b['name']=='NETWORK' and b['type']=='durable_object_namespace' for b in settings['bindings'])
domains=call('GET',f'/accounts/{account}/workers/domains');assert any(d['hostname']==a.hostname and d['service']==a.script for d in domains)
receipt={'hostname':a.hostname,'script':a.script,'account':account,'storage':'durable-object-sqlite','portal_origins':a.portal_origins.split(',')}
(state/'deployment.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
