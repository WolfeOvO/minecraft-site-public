"""MCDownload BDS public metadata; never publish expiring mirror URLs."""
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import json,time,threading,urllib.request,urllib.error,os,re,tempfile
API='https://a.p.z.ruanhor.dpdns.org';SITE='https://mcd.wei.qzz.io/bds';SOURCE='mcdwei_bds';LABEL='MCDownload · BDS';OS={'Windows':'win','Linux':'linux'}

def parse_list(payload):
 if payload.get('code')!=200:raise ValueError('BDS list failed')
 data=payload.get('data') or {};rows=data.get('versions');total=data.get('total')
 if not isinstance(rows,list) or not rows or len(rows)!=total:raise ValueError('Partial or empty BDS list')
 seen=set()
 for row in rows:
  v=row.get('version','')
  if not isinstance(v,str) or not re.fullmatch(r'\d+(?:\.\d+){2,3}',v) or v in seen:raise ValueError('Duplicate or invalid BDS version')
  seen.add(v)
  if not isinstance(row.get('beta'),bool) or not isinstance(row.get('archs'),list) or any(x not in OS for x in row['archs']):raise ValueError('Invalid BDS platform/channel')
 return {'versions':deepcopy(rows),'total':total,'source':payload.get('__source',''),'url':API+'/mcdownload/download/bds/list'}

def parse_detail(payload,version,platform):
 if payload.get('code')!=200:raise ValueError('BDS detail failed')
 items=((payload.get('data') or {}).get('data') or {}).get('downloads')
 if not isinstance(items,list):raise ValueError('BDS detail schema')
 downloads=[];excluded=0
 for item in items:
  url=item.get('url','');u=urlsplit(url)
  if not isinstance(url,str) or url.strip()!=url or any(ord(c)<32 for c in url) or u.scheme not in ['http','https'] or not u.netloc:raise ValueError('Invalid BDS URL')
  if item.get('type')!='official':excluded+=1;continue
  expected={'/bedrockdedicatedserver/bin-'+OS[platform]+suffix+'/bedrock-server-'+version+'.zip' for suffix in ('','-preview')}
  if u.hostname not in ['www.minecraft.net','minecraft.net'] or u.path not in expected or u.query or u.fragment:raise ValueError('Wrong BDS platform/version URL')
  downloads.append({'name':item.get('name','Minecraft 官方源'),'url':url,'type':'official'})
 return {'downloads':downloads,'excluded_expiring':excluded,'source':payload.get('__source',''),'request_url':API+'/mcdownload/download/bds/download_link?'+urlencode({'version':version,'os':OS[platform]})}

def make_stores(snapshot):
 stores={}
 for row in snapshot['list']['versions']:
  v=row['version'];core='bds_preview' if row['beta'] else 'bds';entry={'v':v,'channel':'beta' if row['beta'] else 'release','released':row.get('date',''),'offers':[],'sources':[],'variants':[],'size':None,'note':''}
  for platform in row['archs']:
   detail=snapshot['details'].get(v+'|'+platform)
   if detail is None:raise ValueError('Incomplete BDS snapshot '+v+' '+platform)
   for download in detail['downloads']:
    entry['offers'].append({'source':SOURCE,'provider':LABEL+' · 官方源','url':download['url'],'kind':'direct','variant':platform,'size':None,'sha256':'','note':'MCDownload 公开接口列出的官方长期地址；文件大小见原站，未声称包内容校验'})
   if detail['downloads']:entry['variants'].append(platform)
  if entry['offers']:entry['sources']=[SOURCE];stores.setdefault(core,{})[v]=entry
 return stores

def merge_snapshot(previous,snapshot):
 import sync_server as sync
 out=deepcopy(previous);stores=make_stores(snapshot)
 for key,versions in stores.items():
  core=out.setdefault('cores',{}).setdefault(key,{**sync.CORES[key],'versions':[]});existing={e['v']:e for e in core['versions']}
  for v,new in versions.items():
   if v not in existing:core['versions'].append(new);existing[v]=new;continue
   old=existing[v];old['offers']=[x for x in old.get('offers',[]) if x.get('source')!=SOURCE]+deepcopy(new['offers']);old['sources']=list(dict.fromkeys([x for x in old.get('sources',[]) if x!=SOURCE]+[SOURCE]));old['variants']=list(dict.fromkeys(old.get('variants',[])+new['variants']));old['offer_count']=len(old['offers'])
  core['versions']=sync.sort_versions(core['versions'])
  for e in core['versions']:e['offer_count']=len(e.get('offers',[]))
  core['count']=len(core['versions']);core['offer_count']=sum(e['offer_count'] for e in core['versions']);core['latest']=next((e['v'] for e in core['versions'] if e.get('channel')=='release'),'')
 out.setdefault('source_label',{})[SOURCE]=LABEL
 out.setdefault('sources',{})[SOURCE]={'ok':True,'versions':snapshot['list']['total'],'files':sum(len(d['downloads']) for d in snapshot['details'].values()),'source_url':SITE}
 return out

_LOCK=threading.Lock();_LAST=0.0

def atomic_json(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);fd,name=tempfile.mkstemp(dir=path.parent,prefix='.bds-')
 try:
  with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=1);f.flush();os.fsync(f.fileno())
  os.chmod(name,0o644);os.replace(name,path)
 finally:
  if os.path.exists(name):os.unlink(name)

def collect(cache,force=False):
 global _LAST
 cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
 def request(url):
  global _LAST
  with _LOCK:
   delay=.4-(time.monotonic()-_LAST)
   if delay>0:time.sleep(delay)
   _LAST=time.monotonic()
  req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json',
   'Origin':'https://mcd.wei.qzz.io','Referer':'https://mcd.wei.qzz.io/'})
  # The upstream async handler intermittently answers 500 or code=-1 with a
  # dead promise; bounded retry is the documented behaviour, not a new claim.
  problem=None
  for attempt in range(4):
   try:
    with urllib.request.urlopen(req,timeout=35) as r:data=json.load(r)
    if data.get('code')==200:return data
    problem=RuntimeError('upstream code '+str(data.get('code')))
   except urllib.error.HTTPError as exc:
    if exc.code<500:raise
    problem=exc
   except (urllib.error.URLError,TimeoutError,ValueError) as exc:
    problem=exc
   time.sleep(3*(attempt+1))
  raise problem
 saved=cache/'complete.json'
 if not force and saved.exists() and time.time()-saved.stat().st_mtime<21600:return json.loads(saved.read_text())
 listing=parse_list(request(API+'/mcdownload/download/bds/list'));atomic_json(cache/'list.json',listing);jobs=[(r['version'],platform) for r in listing['versions'] for platform in r['archs']];details={}
 def job(pair):
  version,platform=pair;url=API+'/mcdownload/download/bds/download_link?'+urlencode({'version':version,'os':OS[platform]});path=cache/('detail-'+version+'-'+OS[platform]+'.json')
  if path.exists() and time.time()-path.stat().st_mtime<3*86400:return version+'|'+platform,json.loads(path.read_text())
  parsed=parse_detail(request(url),version,platform);atomic_json(path,parsed);return version+'|'+platform,parsed
 with ThreadPoolExecutor(max_workers=2) as pool:
  for i,(key,value) in enumerate(pool.map(job,jobs),1):
   details[key]=value
   if i%25==0:atomic_json(cache/'progress.json',{'done':i,'expected':len(jobs)});print('BDS_PROGRESS',i,len(jobs),flush=True)
 snapshot={'list':listing,'details':details};assert set(details)=={v+'|'+p for v,p in jobs};make_stores(snapshot);atomic_json(saved,snapshot);return snapshot

def sync_stores(cache):
 return make_stores(collect(cache))

if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--cache',required=True);ap.add_argument('--output',required=True);a=ap.parse_args();snapshot=collect(a.cache);atomic_json(a.output,snapshot);print(json.dumps({'success':True,'versions':snapshot['list']['total'],'platform_entries':len(snapshot['details']),'permanent_links':sum(len(x['downloads']) for x in snapshot['details'].values())}))
