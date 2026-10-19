#!/usr/bin/env python3
"""Deploy only the fixed-path Wizard Social edge; never prints secrets."""
import os,json,requests
from pathlib import Path
ACCOUNT='92b29f2f2f8c6d5e59594884ee852913'; ZONE='a1e001a44baa0acea77ebf6327460e57'
base='https://api.cloudflare.com/client/v4'
h={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN']}
upstream=os.environ['WIZARD_SOCIAL_UPSTREAM_ORIGIN'].rstrip('/')  # the portal origin this edge forwards to; no default
assert upstream.startswith('https://'),'WIZARD_SOCIAL_UPSTREAM_ORIGIN must be an https origin'
credentials=json.loads(Path('/home/telos/.config/cloudflared/apps-wizard001-pilot-service.json').read_text())
script=Path(__file__).resolve().parents[1]/'edge/worker.mjs'
metadata={'main_module':'worker.mjs','compatibility_date':'2025-01-01','bindings':[{'type':'plain_text','name':'UPSTREAM_ORIGIN','text':upstream},{'type':'secret_text','name':'ACCESS_ID','text':credentials['CF-Access-Client-Id']},{'type':'secret_text','name':'ACCESS_SECRET','text':credentials['CF-Access-Client-Secret']}]}
url=f'{base}/accounts/{ACCOUNT}/workers/scripts/wizard-social-edge'
r=requests.put(url,headers=h,files={'metadata':('metadata',json.dumps(metadata),'application/json'),'worker.mjs':('worker.mjs',script.read_bytes(),'application/javascript+module')},timeout=60).json()
assert r.get('success'),str(r.get('errors'))
print('Worker published',r.get('result',{}).get('id'))
for hostname in ['social.wizard001.com','social-embed.wizard001.com']:
 r=requests.put(f'{base}/accounts/{ACCOUNT}/workers/domains',headers=h,json={'hostname':hostname,'service':'wizard-social-edge','environment':'production','zone_id':ZONE},timeout=60).json()
 assert r.get('success'),str(r.get('errors'))
 print('Domain attached',r.get('result',{}).get('hostname'))
r=requests.get(f'{base}/accounts/{ACCOUNT}/workers/domains',headers=h,timeout=30).json()
assert r.get('success')
for hostname in ['social.wizard001.com','social-embed.wizard001.com']:
 d=[x for x in r['result'] if x['hostname']==hostname];assert len(d)==1 and d[0]['service']=='wizard-social-edge';print('Domain readback verified',hostname)
r=requests.get(url+'/settings',headers=h,timeout=30).json();assert r.get('success');assert {x['name'] for x in r['result']['bindings']}=={'UPSTREAM_ORIGIN','ACCESS_ID','ACCESS_SECRET'};print('Binding names verified')
r=requests.post(url+'/subdomain',headers=h,json={'enabled':False,'previews_enabled':False},timeout=30).json();assert r.get('success');
r=requests.get(url+'/subdomain',headers=h,timeout=30).json();assert r.get('success') and r['result']['enabled'] is False;print('Alternate preview ingress disabled and verified')
