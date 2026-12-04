"""Post-merge domain projection. Standard library only; never publishes."""
from pathlib import Path
ORIGINS={k:'https://'+k+'.wolfeovo.top' for k in ('mc','svdl','game')}
ORIGINS['svdl']='https://sv.wolfeovo.top'  # svdl 站点对外域名已改为 sv（内部 key 仍为 svdl）
MC_PLATFORMS={'java','android','ios','windows','edu_win32','edu_uwp'}
def route(rel):
 parts=rel.split('/')
 if rel=='download/index.html':return 'mc',rel
 if parts[0]=='minecraft':return 'mc','/'.join(parts[1:])
 if parts[0] in {'resources','server','runtime'}:return 'mc',rel
 if parts[0]=='stardew':return 'svdl','/'.join(parts[1:])
 if parts[0] in {'rustedwarfare','terraria'}:return 'game',('rw' if parts[0]=='rustedwarfare' else 'tr')+'/'+ '/'.join(parts[1:])
 if parts[0]=='download' and len(parts)>1:
  if parts[1] in MC_PLATFORMS:return 'mc',rel
  if parts[1].startswith('stardew'):return 'svdl',rel
  if parts[1].startswith(('rustedwarfare','terraria')):return 'game',rel
  raise ValueError('Unknown download platform: '+rel)
 return 'game',rel

import argparse,collections,fcntl,hashlib,html,json,os,posixpath,re,shutil,time
from functools import lru_cache
from urllib.parse import urlsplit,urlunsplit,urljoin,unquote
SHARED={'about','changelog','preread','tags'}
ATTR=re.compile(r'(?<![\w:-])(?P<name>(?:href|src|action|poster|data-src))\s*=\s*(?P<q>["\'])(?P<value>.*?)(?P=q)',re.I|re.S)
KEY=re.compile(r'\bdata-k\s*=\s*(["\'])(.*?)\1',re.S)
OLD_LITERAL=re.compile(r'(?:https?://docs\.wolfeovo\.top)?/gamelib/[^\s<>"\'`&\\;)]*')
TEXT_SUFFIXES={'.js','.css','.json','.svg','.txt','.map'}
VIRTUAL=('/api/','/go/','/fleet-fonts/','/spectrollay/','/bbk/')
def page_url(rel):return '/'+(rel[:-10] if rel.endswith('index.html') else rel)
def page_file(path):
 p=unquote(path).lstrip('/')
 return p+'index.html' if not p or p.endswith('/') else p

def sha(data):return hashlib.sha256(data).hexdigest()
def dump(path,value):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
class Projector:
 def __init__(self,pages):
  self.pages=set(pages);self.mapping={x:route(x) for x in self.pages};self.missing=collections.Counter();self.asset_maps={s:{} for s in ORIGINS}
  self.runtime_shell=None
 @lru_cache(maxsize=32768)
 def url(self,value,source,site,asset=False):
  raw=html.unescape(value);u=urlsplit(raw)
  if not raw or raw.startswith(('#','data:','mailto:','javascript:','tel:')):return value
  if u.netloc=='mcdl.wolfeovo.top':return urlunsplit((u.scheme or 'https','mc.wolfeovo.top',u.path,u.query,u.fragment))
  if u.netloc=='svdl.wolfeovo.top':return urlunsplit((u.scheme or 'https','sv.wolfeovo.top',u.path,u.query,u.fragment))
  if u.netloc=='games.wolfeovo.top':return urlunsplit((u.scheme or 'https','game.wolfeovo.top',u.path,u.query,u.fragment))
  if u.netloc=='docs.wolfeovo.top' and u.path.startswith('/bookmarks/'):
   return 'https://nav.wolfeovo.top'+u.path.removeprefix('/bookmarks')+('?' + u.query if u.query else '')+('#'+u.fragment if u.fragment else '')
  if u.netloc and u.netloc!='docs.wolfeovo.top':return value
  if u.netloc and not u.path.startswith('/gamelib'):return value
  if not u.netloc and u.path.startswith('/') and not u.path.startswith('/gamelib'):return value
  path=u.path
  if path in ('/gamelib','/gamelib/'):rel='index.html'
  elif path.startswith('/gamelib/'):rel=page_file(path[len('/gamelib/'):])
  else:rel=page_file(posixpath.normpath(posixpath.join(posixpath.dirname(source),path))+('/' if path.endswith('/') else ''))
  rel=rel.removeprefix('./')
  if rel.startswith('../'):return value
  if rel.startswith(('minecraft/spectrollay/','minecraft/bbk/')):
   target=rel.removeprefix('minecraft/');dest='mc'
  elif rel.startswith(('assets/','javascripts/','stylesheets/','img/')):dest,target=site,rel
  elif rel in self.mapping:
   dest,target=self.mapping[rel]
   if rel.split('/')[0] in SHARED:dest=site
  elif rel.endswith('.html'):
   self.missing[rel]+=1;dest,target=route(rel)
  else:dest,target=site,rel
  new=page_url(target) if target.endswith('.html') else '/'+target
  new=self.asset_maps[dest].get(new,new)
  return (ORIGINS[dest] if dest!=site else '')+new+('?' + u.query if u.query else '')+('#'+u.fragment if u.fragment else '')
 def literals(self,text,source,site):
  return OLD_LITERAL.sub(lambda m:self.url(m[0],source,site),text)
 def html(self,text,source,site,target,*,fragment=False):
  # Count keys are opaque identifiers. Never rewrite or decode them.
  keys=[]
  def protect(m):keys.append(m[0]);return f'__PROJECTION_KEY_{len(keys)-1}__'
  text=KEY.sub(protect,text)
  def attr(m):
   out=self.url(m['value'],source,site)
   if out==m['value']:return m[0]
   return m['name']+'='+m['q']+html.escape(out,quote=True)+m['q']
  text=ATTR.sub(attr,text);text=self.literals(text,source,site)
  # Native-search row.text is an HTML fragment, never a full page shell.
  if fragment:
   for old,new in self.asset_maps[site].items():text=text.replace(old,new)
   for i,key in enumerate(keys):text=text.replace(f'__PROJECTION_KEY_{i}__',key)
   return text
  text=re.sub(r'__md_scope=new URL\("[^"]*",location\)','__md_scope=new URL("/",location)',text)
  def config(m):
   d=json.loads(m[2]);d['base']='/'
   if d.get('search'):d['search']=self.url(d['search'],source,site)
   return m[1]+json.dumps(d,ensure_ascii=False,separators=(',',':'))+m[3]
  text=re.sub(r'(<script\b[^>]*id="__config"[^>]*>)(.*?)(</script>)',config,text,flags=re.S)
  canon=ORIGINS[site]+page_url(target)
  if 'rel="canonical"' not in text:text=text.replace('</head>',f'<link rel="canonical" href="{canon}"></head>',1)
  else:text=re.sub(r'(<link\b[^>]*rel="canonical"[^>]*href=")[^"]*',lambda m:m[1]+canon,text)
  for old,new in self.asset_maps[site].items():text=text.replace(old,new)
  for i,key in enumerate(keys):text=text.replace(f'__PROJECTION_KEY_{i}__',key)
  if site=='mc' and 'data-renderer="standalone-ore"' in text:
   marker='<ul class="ore-tree">'
   if marker in text and 'href="/runtime/java/"' not in text:
    text=text.replace(marker,marker+'<li class="ore-navrow"><a href="/runtime/java/">Java 运行库下载</a></li>',1)
   if target=='index.html' and text.count('href="/runtime/java/"')==1 and 'id="mc-entry-resources"' in text:
    marker='<section aria-labelledby="mc-entry-resources" class="mc-entry-group">'
    start=text.index(marker);pos=text.index('<p>',start)+3
    text=text[:pos]+'<a class="md-button entry-btn" href="/runtime/java/">Java 运行库下载</a>\n'+text[pos:]
   text=re.sub(r'(<a class="ore-brand" href=")[^"]*("[^>]*><img[^>]*>)[^<]*(</a>)',lambda m:m[1]+'/'+m[2]+'MC 仓库'+m[3],text,count=1)
  if site=='mc' and self.runtime_shell and (target=='runtime/java/index.html' or source.split('/')[0] in SHARED):
   text=self.runtime_page(text,target)
  if site=='game' and source=='index.html' and target=='index.html':
   text=re.sub(r'(<a\b[^>]*href="https://wolfeovo[.]top"[^>]*>)Wolfe(</a>)',r'\1返回主页\2',text)
  return text
 def runtime_page(self,text,target='runtime/java/index.html'):
  article=re.search(r'<article\b[^>]*>([\s\S]*?)</article>',text)
  if not article:raise ValueError('Java runtime article missing')
  shell=self.html(self.runtime_shell,'minecraft/index.html','mc','index.html')
  if 'data-renderer="standalone-ore"' not in shell:raise ValueError('Java runtime requires the actual standalone MC shell')
  target_url=page_url(target)
  shell=shell.replace(' aria-current="page"','').replace('href="'+target_url+'"','href="'+target_url+'" aria-current="page"',1)
  shell=re.sub(r'<article\b[^>]*>[\s\S]*?</article>',lambda m:'<article id="content" class="md-content__inner md-typeset" tabindex="-1">'+article[1]+'</article>',shell,count=1)
  title=re.search(r'<title>([\s\S]*?)</title>',text)
  shell=re.sub(r'<title>[\s\S]*?</title>',lambda m:title[0] if title else '<title>Java 运行库 - MC 版本库</title>',shell,count=1)
  shell=re.sub(r'(<link\b[^>]*rel="canonical"[^>]*href=")[^"]*',lambda m:m[1]+ORIGINS['mc']+page_url(target),shell,count=1)
  headings=[]
  for level,attrs,body in re.findall(r'<h([2-6])\b([^>]*)>([\s\S]*?)</h\1>',article[1]):
   anchor=re.search(r'\bid=["\']([^"\']+)',attrs)
   if not anchor:continue
   label=html.unescape(re.sub(r'<[^>]*>','',body)).removesuffix('¶').strip()
   ident=html.escape(anchor[1],quote=True)
   headings.append(f'<li class="ore-outline-level-{level}"><a href="#{ident}" data-heading-id="{ident}">{html.escape(label)}</a></li>')
  shell=re.sub(r'(<ul class="ore-outline-list">)[\s\S]*?(</ul>)',lambda m:m[1]+''.join(headings)+m[2],shell,count=1)
  shell=shell.replace('<body ','<body data-page="java-runtime" ',1)
  # Retain mobile table scrolling, but inherit MC outline geometry and DOM
  # placement unchanged: desktop sticky aside, narrow-screen floating trigger.
  style='<style data-runtime-layout>@media(max-width:719px){body[data-page="java-runtime"] .ore-table-wrap table{min-width:620px}body[data-page="java-runtime"] .ore-table-wrap :is(th,td):last-child{white-space:nowrap}body[data-page="java-runtime"] .ore-table-wrap td:first-child{max-width:340px;overflow-wrap:anywhere}}</style>'
  shell=shell.replace('</head>',style+'</head>',1)
  return shell
 def javascript(self,text,site):
  text=text.replace("'/gamelib/'","'/'").replace('"/gamelib/"','"/"')
  text=self.literals(text,'index.html',site)
  # Dynamic joins need a local root; cross-site constant links are rewritten above.
  text=text.replace("'/gamelib/'","'/'").replace('"/gamelib/"','"/"')
  text=text.replace("var gamePath = base + (stardew ? 'stardew/' : 'minecraft/');","var gamePath = '/';")
  text=text.replace(r'!/^\/gamelib(?:\/|$)/.test(location.pathname) || ','')
  if site=='svdl':text=text.replace(r'^\/gamelib\/stardew\/(?:android\/|history\/)?$',r'^\/(?:android\/|history\/)?$')
  if site=='svdl':text=text.replace("return link && new URL(link.href).pathname.replace(/\\/$/, '') === gamePath.replace(/\\/$/, '');","return Array.from(li.querySelectorAll('a[href]')).some(function (a) { var u = new URL(a.href); return u.origin === location.origin && u.pathname === '/android/'; });")
  return text


def asset_name(rel,data):
 p=Path(rel);stem=re.sub(r'\.[0-9a-f]{8,64}(?=\.min$|$)','',p.stem)
 if stem.endswith('.min'):stem=stem[:-4]+'.'+sha(data)[:8]+'.min'
 else:stem+='.'+sha(data)[:8]
 return (p.parent/(stem+p.suffix)).as_posix()

def assets(env,files,source,out,site):
 raw={rel:(source/rel).read_bytes() for rel in files}
 transformed={}
 for rel,data in raw.items():
  if Path(rel).suffix=='.js':data=env.javascript(data.decode(),site).encode()
  elif Path(rel).suffix in TEXT_SUFFIXES:
   try:data=env.literals(data.decode(),rel,site).encode()
   except UnicodeDecodeError:pass
  transformed[rel]=data
 # Resolve changed immutable asset references before naming dependent assets.
 for iteration in range(12):
  mapping={'/'+rel:'/'+asset_name(rel,data) for rel,data in transformed.items() if Path(rel).suffix in {'.js','.css'} and data!=raw[rel]}
  updated={}
  for rel,data in transformed.items():
   original=(env.javascript(raw[rel].decode(),site) if Path(rel).suffix=='.js' else env.literals(raw[rel].decode(),rel,site)) if Path(rel).suffix in {'.js','.css'} else None
   if original is not None:
    for old,new in mapping.items():original=original.replace(old,new).replace(old.lstrip('/'),new.lstrip('/'))
    data=original.encode()
   updated[rel]=data
  if updated==transformed:break
  transformed=updated
 else:raise RuntimeError('Cyclic asset dependency or nonconvergent hash rewrite')
 env.asset_maps[site]=mapping
 for rel,data in transformed.items():
  target=mapping.get('/'+rel,'/'+rel).lstrip('/');q=out/site/target;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(data)
 return {rel:{'target':mapping.get('/'+rel,'/'+rel).lstrip('/'),'source_sha256':sha(raw[rel]),'output_sha256':sha(data)} for rel,data in transformed.items() if data!=raw[rel]}

def preserve_search_identity(compact, original, site):
 if site!='mc':return compact
 index={e.get('location'):e for e in original}
 out=[]
 for item in compact:
  row=dict(item);before=index.get(item['location'],{})
  for key in ['identity_id','canonical_location','aliases']:
   if key in before:row[key]=before[key]
  out.append(row)
 return out


def project(source,out,apex):
 source=Path(source).resolve();out=Path(out).resolve();apex=Path(apex).resolve()
 if out==source or out.is_relative_to(source) or source.is_relative_to(out):raise ValueError('Output must be separate from input')
 if out.exists():raise FileExistsError('Use a fresh immutable output directory: '+str(out))
 started=time.time();files=sorted(p.relative_to(source).as_posix() for p in source.rglob('*') if p.is_file())
 if any((source/rel).is_symlink() for rel in files):raise ValueError('Symlink input is not supported; supply a real merged tree')
 source_before={r:sha((source/r).read_bytes()) for r in files}
 # HTML attribution under static asset namespaces is an asset, not a game
 # article: keep the exact licence URL available to every consuming site.
 pages={r for r in files if r.endswith('.html')and not r.startswith(('img/','assets/'))};env=Projector(pages)
 if 'runtime/java/index.html' in pages:env.runtime_shell=(source/'minecraft/index.html').read_text()
 # Shared help pages are emitted per site. Every original HTML has a provenance row.
 assignments=[]
 for rel in sorted(pages):
  site,target=route(rel)
  assignments.append((rel,site,target))
  if rel.split('/')[0] in SHARED or rel=='404.html':assignments.extend((rel,s,target) for s in ORIGINS if s!=site)
 targets=[(s,t) for _,s,t in assignments]
 if len(targets)!=len(set(targets)):raise ValueError('HTML route collision')
 out.mkdir(parents=True);asset_files=[r for r in files if r not in pages and r not in {'sitemap.xml','sitemap.xml.gz','robots.txt','search.json'} and not r.startswith('search/')]
 changed_assets={site:assets(env,asset_files,source,out,site) for site in ORIGINS}
 env.url.cache_clear()
 source_manifest={};page_manifest=[];titles={s:{} for s in ORIGINS}
 for rel,site,target in assignments:
  data=(source/rel).read_bytes();source_manifest[rel]=sha(data);text=data.decode()
  projected=env.html(text,rel,site,target);q=out/site/target;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(projected)
  title=re.search(r'<title>(.*?)</title>',text,re.S);title=html.unescape(title[1]) if title else rel
  titles[site][page_url(target).lstrip('/')]=title
  page_manifest.append({'source':rel,'site':site,'target':target,'source_sha256':sha(data),'output_sha256':sha(projected.encode())})
 search_receipts={}
 old_search=json.loads((source/'search.json').read_text()) if (source/'search.json').exists() else {'items':[]}
 identity_search=json.loads((source/'search/ore-index.json').read_text()) if (source/'search/ore-index.json').exists() else []
 for site in ORIGINS:
  valid=set(titles[site]);compact=[{'title':title,'location':loc} for loc,title in sorted(titles[site].items())]
  compact=preserve_search_identity(compact,identity_search,site)
  native=[]
  for entry in old_search.get('items',old_search.get('docs',[])):
   loc=entry.get('location','');u=urlsplit(loc);rel=page_file(u.path);dest,target=env.mapping.get(rel,route(rel))
   if dest!=site and rel.split('/')[0] not in SHARED:continue
   newloc=page_url(target).lstrip('/')+('#'+u.fragment if u.fragment else '')
   if newloc.split('#')[0] not in valid:continue
   row=dict(entry);row['location']=newloc
   if isinstance(row.get('text'),str):row['text']=env.html(row['text'],rel,site,target,fragment=True)
   native.append(row)
  covered={e['location'].split('#')[0] for e in native}
  native.extend({'location':loc,'title':title,'text':''} for loc,title in sorted(titles[site].items()) if loc not in covered)
  dump(out/site/'search.json',{'config':old_search.get('config',{'lang':['zh']}),'items':native})
  dump(out/site/'search/search_index.json',{'config':{'lang':['zh']},'docs':native})
  dump(out/site/'search/ore-index.json',compact);dump(out/site/'search/stardew-index.json',compact)
  urls=[ORIGINS[site]+'/'+loc for loc in sorted(valid) if loc!='404.html']
  (out/site/'sitemap.xml').write_text('<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+html.escape(u)+'</loc></url>' for u in urls)+'</urlset>\n')
  (out/site/'robots.txt').write_text('User-agent: *\nAllow: /\nSitemap: '+ORIGINS[site]+'/sitemap.xml\n')
  search_receipts[site]={'pages':len(valid),'native_entries':len(native),'compact_entries':len(compact)}
 # Hash every source file once, and verify the source HTML did not change mid-projection.
 source_files={r:sha((source/r).read_bytes()) for r in files}
 if source_files!=source_before:raise RuntimeError('Input changed during projection; discard this run and retry from stable merged tree')
 receipt={'success':True,'phase':'projected-not-published','source':str(source),'output':str(out),'started':started,'finished':time.time(),'pages':page_manifest,'source_files':source_files,'source_page_count':len(pages),'projected_source_instances':len(assignments),'site_search':search_receipts,'changed_assets':changed_assets,'unresolved_source_routes':dict(env.missing),'virtual_routes':list(VIRTUAL),'module_sha256':sha(Path(__file__).read_bytes()),'apex_sha256':sha(apex.read_bytes()),'limitations':['External same-origin API, fleet-font and mirror aliases must be installed by infrastructure before publication.','No browser execution performed.']}
 dump(out/'projection-receipt.json',receipt)
 return receipt


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--apex-template',required=True);a=p.parse_args()
 r=project(a.source,a.output,a.apex_template);print(json.dumps({k:r[k] for k in ['success','phase','source_page_count','site_search','output']},ensure_ascii=False))
if __name__=='__main__':main()
