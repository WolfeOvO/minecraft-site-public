"""Full generated MC route/search/key contract. No network or publishing."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote,urljoin
import json,collections,posixpath,re

def local_file(path):
 directory=unquote(path).endswith('/')
 path=posixpath.normpath(unquote(path)).lstrip('/')
 if path in {'','.','/'}:return 'index.html'
 return path+'/index.html' if directory or not Path(path).suffix else path

class Scan(HTMLParser):
 def __init__(self,text):
  super().__init__(convert_charrefs=True);self.ids=[];self.keys=[];self.actions=[];self.urls=[];self.feed(text)
 def handle_starttag(self,tag,attrs):
  d=dict(attrs)
  if 'id' in d:self.ids.append(d['id'])
  if 'data-k' in d:self.keys.append(d['data-k'])
  if 'data-ore-action' in d:self.actions.append(d['data-ore-action'])
  for k in ['href','src','poster','data-src']:
   if d.get(k):self.urls.append(d[k])

VIRTUAL=('/api/','/go/','/__ts/','/fleet-fonts/','/site-assets/','/bbk/api/','/gamelib/minecraft/bbk/api/')
def verify(dest,combined,manifest,source_index):
 from minecraft.projection.projector import Projector,route
 failures=[];dynamic=collections.Counter();broken=collections.Counter();pages=0
 env=Projector([p.relative_to(combined).as_posix() for p in combined.rglob('*.html')])
 for page in manifest.pages:
  site,target=route(page.output_rel)
  if site!='mc':failures.append({'check':'ownership','source':page.source_rel});continue
  p=dest/target
  if not p.exists():failures.append({'check':'missing-page','target':target});continue
  before=Scan((combined/page.output_rel).read_text());after=Scan(p.read_text());pages+=1
  if before.keys!=after.keys:failures.append({'check':'opaque-count-keys','target':target})
  if before.ids!=after.ids:failures.append({'check':'anchor-sequence','target':target})
  if before.actions!=after.actions:failures.append({'check':'action-tokens','target':target})
  old_external=collections.Counter(u for u in before.urls if urlsplit(u).netloc and urlsplit(u).netloc not in {'docs.wolfeovo.top','mc.wolfeovo.top','mcdl.wolfeovo.top','games.wolfeovo.top'})
  new_external=collections.Counter(u for u in after.urls if urlsplit(u).netloc and urlsplit(u).netloc not in {'docs.wolfeovo.top','mc.wolfeovo.top','mcdl.wolfeovo.top','games.wolfeovo.top','nav.wolfeovo.top','svdl.wolfeovo.top','game.wolfeovo.top'})
  # nav links are expected self-owned cross-domain projections, not downloads.
  old_external=collections.Counter({k:v for k,v in old_external.items() if urlsplit(k).netloc not in {'nav.wolfeovo.top','svdl.wolfeovo.top','game.wolfeovo.top'}})
  if old_external!=new_external:failures.append({'check':'external-url-multiset','target':target})
  for raw in after.urls:
   u=urlsplit(raw)
   if u.scheme not in {'','http','https'} or raw.startswith('#') or (u.netloc and u.netloc!='mc.wolfeovo.top'):continue
   path=urlsplit(urljoin('https://mc.wolfeovo.top/'+target.removesuffix('index.html'),raw)).path
   if any(path.startswith(x) for x in VIRTUAL):dynamic[path.split('?')[0]]+=1;continue
   rel=local_file(path)
   if not (dest/rel).is_file():broken[rel]+=1
 # Existing local broken URLs are explicit acceptance failures, not fabricated files.
 failures.extend({'check':'local-target','target':k,'references':v} for k,v in sorted(broken.items()))
 index=json.loads((dest/'search/ore-index.json').read_text());byloc={x['location']:x for x in index}
 aliases=0
 for row in source_index:
  loc=env.url('/gamelib/'+row['location'],'index.html','mc').lstrip('/')
  actual=byloc.get(loc)
  if actual is None:failures.append({'check':'search-route','location':loc});continue
  for key in ['identity_id','aliases']:
   if key in row and actual.get(key)!=row[key]:failures.append({'check':'search-'+key,'location':loc})
  if row.get('aliases'):aliases+=len(row['aliases'])
 for row in index:
  if not (dest/local_file('/'+row['location'])).is_file():failures.append({'check':'search-target','location':row['location']})
 java=(dest/'runtime/java/index.html').read_text()
 if 'data-renderer="standalone-ore"' not in java:failures.append({'check':'java-ore-shell'})
 for rel in ['index.html','versions/index.html','runtime/java/index.html','search.json','search/search_index.json','404.html','spectrollay/index.html','bbk/index.html']:
  if not (dest/rel).is_file():failures.append({'check':'required-file','target':rel})
 files=[p for p in dest.rglob('*') if p.is_file()]
 oversized=[str(p.relative_to(dest)) for p in files if p.stat().st_size>=25*1024*1024]
 if oversized:failures.append({'check':'pages-25MiB-limit','files':oversized})
 return {'success':not failures,'failures':failures,'summary':{'ore_pages_checked':pages,'mc_files':len(files),'mc_bytes':sum(p.stat().st_size for p in files),'search_entries':len(index),'raw_aliases_preserved':aliases,'missing_local_targets':len(broken),'dynamic_paths':len(dynamic)},'dynamic_dependencies':sorted(dynamic),'limitations':['No browser execution or live gate validation.','Frozen embedded snapshots; dynamic APIs and font/injection middleware required before hosting.','No domain, DNS or production state changed.']}
