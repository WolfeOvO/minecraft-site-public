"""Independent, sequential static contracts against a bound real tree."""
from pathlib import Path
import collections,html,json,re,sys,time,hashlib
from functools import lru_cache
EXCLUDED_HOSTS=frozenset(['','docs.wolfeovo.top','nav.wolfeovo.top','mc.wolfeovo.top','mcdl.wolfeovo.top','svdl.wolfeovo.top','game.wolfeovo.top','games.wolfeovo.top'])
@lru_cache(maxsize=65536)
def is_external_url(value):return urlsplit(value).netloc not in EXCLUDED_HOSTS
from urllib.parse import urlsplit,urljoin,unquote
from .projector import ORIGINS,ATTR,KEY,VIRTUAL,page_url,page_file,sha,dump,Projector
TAG=re.compile(r'<(?:a|link|script|img|source|iframe|video|audio)\b[^>]*>',re.I)
def expected_article(text,env,source,site):
 """Apply only the declared URL projection, never shell modifications."""
 return env.html(text,source,site,source,fragment=True)
def verification_projector(receipt):
 env=Projector({x for x in receipt['source_files'] if x.endswith('.html')})
 for site,rows in receipt['changed_assets'].items():
  env.asset_maps[site]={'/'+old:'/'+info['target'] for old,info in rows.items()}
 return env
def verify(output,source=None):
 out=Path(output);r=json.loads((out/'projection-receipt.json').read_text());source=Path(source or r['source'])
 failures=[];checked=set();missing={};network_old=[];external=[];preservation=[]
 pages=r['pages'];represented={p['source'] for p in pages};source_pages={x for x in r['source_files'] if x.endswith('.html')};url_env=verification_projector(r)
 if represented!=source_pages:failures.append({'check':'source-coverage','missing':sorted(source_pages-represented)})
 hashes={};ids={};network_checks=0
 host_to_site={urlsplit(v).netloc:k for k,v in ORIGINS.items()}
 for i,row in enumerate(pages):
  site,target,rel=row['site'],row['target'],row['source'];p=out/site/target;s=p.read_text();original=(source/rel).read_text()
  if sha(s.encode())!=row['output_sha256']:failures.append({'check':'output-hash','path':str(p)})
  if sha(original.encode())!=row['source_sha256']:failures.append({'check':'source-hash','path':rel})
  if [m[2] for m in KEY.finditer(s)]!=[m[2] for m in KEY.finditer(original)]:preservation.append((site,target,'data-k'))
  # Preserve all original external download/source links and anchor IDs exactly.
  def external_values(text):
   return collections.Counter(html.unescape(m['value']) for tag in TAG.findall(text) for m in ATTR.finditer(tag) if m['name'].lower()=='href' and is_external_url(html.unescape(m['value'])))
  converted_shell=site=='mc' and (rel=='runtime/java/index.html' or rel.split('/')[0] in {'about','changelog','preread','tags'})
  if not converted_shell and external_values(original)!=external_values(s):preservation.append((site,target,'external-hrefs'))
  if converted_shell:
   article=lambda text:re.search(r'<article\b[^>]*>([\s\S]*?)</article>',text)[1]
   expected_body=expected_article(article(original),url_env,rel,site)
   actual_article=article(s)
   if external_values(expected_body)!=external_values(actual_article):preservation.append((site,target,'article-external-hrefs'))
   # This one route explicitly changes shells; only the content may retain IDs.
   if re.findall(r'\bid=["\']([^"\']+)',expected_body)!=re.findall(r'\bid=["\']([^"\']+)',actual_article):preservation.append((site,target,'article-ids'))
   strip_urls=lambda text:ATTR.sub(lambda m:m['name']+'='+m['q']+'__URL__'+m['q'],text)
   if strip_urls(expected_body)!=strip_urls(actual_article):preservation.append((site,target,'runtime-article-bytes'))
   if 'data-renderer="standalone-ore"' not in s:preservation.append((site,target,'runtime-ore-shell'))
  elif re.findall(r'\bid=["\']([^"\']+)',original)!=re.findall(r'\bid=["\']([^"\']+)',s):preservation.append((site,target,'ids'))
  if not converted_shell and re.findall(r'data-ore-action=["\']([^"\']+)',original)!=re.findall(r'data-ore-action=["\']([^"\']+)',s):preservation.append((site,target,'ore-actions'))
  canonical=re.search(r'<link\b[^>]*rel="canonical"[^>]*href="([^"]+)"',s)
  if not canonical or canonical[1]!=ORIGINS[site]+page_url(target):failures.append({'check':'canonical','site':site,'path':target})
  # Strip identifiers and code/pre text, not active element URL attributes.
  for tag in TAG.findall(s):
   for m in ATTR.finditer(tag):
    value=html.unescape(m['value']);u=urlsplit(value)
    if value.startswith(('#','data:','mailto:','javascript:','tel:')):continue
    if u.netloc=='docs.wolfeovo.top':network_old.append((site,target,value));continue
    if u.netloc and u.netloc not in host_to_site:continue
    if u.netloc:dest=host_to_site[u.netloc];path=u.path
    elif value.startswith('/'):
     import posixpath
     dest=site;path=posixpath.normpath(u.path)
     if u.path.endswith('/') and not path.endswith('/'):path+='/'
    else:
     resolved=urlsplit(urljoin(ORIGINS[site]+page_url(target),value));dest=host_to_site[resolved.netloc];path=resolved.path
    key=(dest,path)
    if key in checked:continue
    checked.add(key);network_checks+=1
    if path.startswith(VIRTUAL):external.append(key);continue
    if not (out/dest/page_file(path)).is_file():missing[key]=(site,target,value)
  if i and i%500==0:print('checked',i,flush=True)
 # Generated portal pages participate in the route/search collections.
 for site in ORIGINS:
  wanted={page_url(p.relative_to(out/site).as_posix()).lstrip('/') for p in (out/site).rglob('*.html')}
  for path,key in [('search/ore-index.json',None),('search/stardew-index.json',None),('search.json','items'),('search/search_index.json','docs')]:
   data=json.loads((out/site/path).read_text());entries=data[key] if key else data;actual={x['location'].split('#')[0] for x in entries}
   if actual!=wanted:failures.append({'check':'search-exact-routes','site':site,'path':path,'missing':sorted(wanted-actual),'extra':sorted(actual-wanted)})
  import xml.etree.ElementTree as ET
  actual={e.text for e in ET.parse(out/site/'sitemap.xml').getroot().iter() if e.tag.endswith('}loc')}
  expected={ORIGINS[site]+'/'+x for x in wanted if x!='404.html'}
  if actual!=expected:failures.append({'check':'sitemap-exact','site':site})
  if 'Sitemap: '+ORIGINS[site]+'/sitemap.xml' not in (out/site/'robots.txt').read_text():failures.append({'check':'robots','site':site})
  for old,info in r['changed_assets'][site].items():
   p=out/site/info['target']
   if sha(p.read_bytes())!=info['output_sha256']:failures.append({'check':'asset-output-hash','path':str(p)})
   if p.suffix in ('.js','.css') and info['target']==old:failures.append({'check':'immutable-asset-name','path':old})
 if missing:failures.append({'check':'missing-links','items':[{'target':list(k),'example':v} for k,v in sorted(missing.items())]})
 if network_old:failures.append({'check':'old-docs-network-href','items':network_old})
 if preservation:failures.append({'check':'preserved-content','items':preservation})
 result={'success':not failures,'source_page_count':len(source_pages),'represented_source_pages':len(represented),'source_instances':len(pages),'network_targets_checked':network_checks,'failures':failures,'declared_virtual_targets':sorted(external),'source':str(source),'output':str(out),'module_sha256':r['module_sha256']}
 dump(out/'regression-receipt.json',result);return result
if __name__=='__main__':
 r=verify(sys.argv[1]);print(json.dumps({k:v for k,v in r.items() if k!='failures'},ensure_ascii=False));print('failure checks',[(x['check'],len(x.get('items',[]))) for x in r['failures']]);raise SystemExit(0 if r['success'] else 1)
