from pathlib import Path
from .model import NavNode
from ..config import GAMES,PLATFORM_PATH,SHORT_LABEL
from ..model import grouped_majors,major_slug,group_slug,load,ordered_majors

def build_navigation(manifest,config_path=None):
 from ..catalog.wiki_queries import bounded_store
 store=bounded_store()
 pages=manifest.by_source;nodes=[NavNode('MC 仓库',manifest.base+'/minecraft/')]
 for dev in GAMES['minecraft']['devices']:
  majors={p.source_rel.split('/')[2]:p for p in manifest.pages if p.platform==dev and p.kind=='major'}
  # Existing generation supplies the real major names in page titles.
  if store is not None:
   values=([row['id'] for row in store.payload_metadata('listings.'+dev+'.json')['majors']]
           if dev in store.manifest['platforms'] else [])
  else:
   versions=(load(dev,detached=False) or {}).get('versions') or []
   values=ordered_majors(dev,versions)
  names={major_slug(v):v for v in values if major_slug(v) in majors}
  grouped=grouped_majors(dev,list(names.values()));children=[]
  for group,values in grouped.items():
   ms=[]
   for value in values:
    slug=major_slug(value);p=majors.get(slug)
    if p:ms.append(NavNode(value[:-1]+'X' if value.endswith('.x') else value,p.url))
   source=f'download/{dev}/groups/{group_slug(group)}/index.md';index=pages.get(source)
   children.extend([NavNode(group,index.url,tuple(ms))] if index and len(ms)>1 else ms)
  platform=pages.get(PLATFORM_PATH[dev])
  if platform:nodes.append(NavNode(SHORT_LABEL[dev],platform.url,tuple(children)))
 for label,prefix in [('下载与启动器大全','minecraft/launchers/'),('模组加载器','resources/'),('使用帮助','minecraft/help/')]:
  index=pages.get(prefix+'index.md');children=[]
  for p in manifest.pages:
   if p.source_rel.startswith(prefix) and p!=index:
    # FCL has one dedicated resource entry, not a duplicate child.
    if prefix=='minecraft/launchers/' and (not p.source_rel.endswith('/index.md') or p.source_rel==prefix+'fcl/index.md'):continue
    if prefix=='resources/':
     parts=Path(p.source_rel).parts
     # Site navigation names loaders, never every supported MC release.
     if not (len(parts)==2 or (len(parts)==3 and parts[-1]=='index.md')):continue
    children.append(NavNode(p.title,p.url))
  nodes.append(NavNode(label,index.url if index else None,tuple(children)))
 server=pages.get('server/index.md')
 if server:
  core_pages=[p for p in manifest.pages if p.kind=='server' and p.source_rel!='server/index.md']
  nodes.insert(7,NavNode('服务端核心',server.url,tuple(NavNode(p.title,p.url) for p in core_pages)))
 nodes[-1:-1]=[NavNode('星月 Minecraft 版本库 · 自部署',manifest.base+'/minecraft/spectrollay/'),NavNode('zihao_il 版本库 · 自部署',manifest.base+'/minecraft/bbk/')]
 return group_navigation(nodes,manifest.base)

from ..mc_repository import SECTION_ENTRIES
NAV_GROUPS=SECTION_ENTRIES

def group_navigation(nodes,base):
 """Keep expansion trees, but share homepage ordering and visible sections."""
 by_url={n.url:n for n in nodes if n.url};result=[]
 home=by_url.get(base+'/minecraft/')
 if home:result.append(home)
 for section,entries in NAV_GROUPS:
  result.append(NavNode(section,None,section=True))
  for label,path in entries:
   url=base+'/'+path;node=by_url.get(url)
   result.append(NavNode(label,url,node.children if node else ()))
 return tuple(result)


def prune_resource_versions_html(text,public=False):
 """Remove only resource subversion leaves from the global tree, byte-for-byte."""
 import re,html
 from urllib.parse import urlsplit
 marker='<ul class="ore-tree">'
 if marker not in text:return text
 start=text.index(marker)+len(marker);depth=1;end=None
 for token in re.finditer(r'</?ul\b[^>]*>',text[start:]):
  depth+=-1 if token[0].startswith('</') else 1
  if depth==0:end=start+token.start();break
 if end is None:raise ValueError('Unclosed Ore navigation')
 raw=text[start:end];stack=[];cuts=[];prefix='/resources/' if public else '/gamelib/resources/'
 for token in re.finditer(r'</?li\b[^>]*>',raw):
  if not token[0].startswith('</'):
   if stack:stack[-1][1]=True
   stack.append([token.start(),False])
  else:
   if not stack:raise ValueError('Unbalanced Ore navigation rows')
   begin,nested=stack.pop()
   if nested:continue
   row=raw[begin:token.end()];a=re.search(r'<a\b[^>]*(?<![\w:-])href=["\']([^"\']+)["\']',row)
   if not a:continue
   target=urlsplit(html.unescape(a[1]))
   if target.scheme or target.netloc or not target.path.startswith(prefix):continue
   parts=target.path[len(prefix):].strip('/').split('/')
   if len(parts)>1:cuts.append((begin,token.end()))
 if stack:raise ValueError('Unclosed Ore navigation row')
 for a,b in reversed(cuts):raw=raw[:a]+raw[b:]
 return text[:start]+raw+text[end:]


def patch_navigation_html(text,public=False):
 """Reorder top-level rows, retaining non-resource-version nested navigation."""
 text=prune_duplicate_fcl_html(prune_resource_versions_html(text,public),public)
 import re,html
 marker='<ul class="ore-tree">'
 if marker not in text:return text
 start=text.index(marker)+len(marker);depth=1;end=None
 for token in re.finditer(r'</?ul\b[^>]*>',text[start:]):
  depth+=-1 if token[0].startswith('</') else 1
  if depth==0:end=start+token.start();break
 if end is None:raise ValueError('Unclosed Ore navigation')
 raw=text[start:end];rows=[];depth=0;row_start=None
 for token in re.finditer(r'</?li\b[^>]*>',raw):
  if token[0].startswith('</'):
   depth-=1
   if depth==0 and row_start is not None:rows.append(raw[row_start:token.end()])
  else:
   if depth==0:row_start=token.start()
   depth+=1
 by_url={}
 for row in rows:
  a=re.search(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>',row)
  if a:by_url[html.unescape(a[1])]=row
 base='' if public else '/gamelib'
 def url(path):return base+'/'+(path.removeprefix('minecraft/') if public and path.startswith('minecraft/') else path)
 home=url('minecraft/');result=[by_url[home]] if home in by_url else []
 for section,entries in NAV_GROUPS:
  result.append('<li class="ore-nav-section"><span>'+html.escape(section)+'</span></li>')
  for label,path in entries:
   target=url(path);row=by_url.get(target)
   if row is None:
    row='<li class="ore-navrow"><a href="'+target+'">'+html.escape(label)+'</a></li>'
   result.append(row)
 return text[:start]+''.join(result)+text[end:]


def prune_duplicate_fcl_html(text,public=False):
 """Drop only nested FCL leaves when the dedicated top-level entry exists."""
 import re,html
 from urllib.parse import urlsplit
 marker='<ul class="ore-tree">'
 if marker not in text:return text
 start=text.index(marker)+len(marker);depth=1;end=None
 for token in re.finditer(r'</?ul\b[^>]*>',text[start:]):
  depth+=-1 if token[0].startswith('</') else 1
  if depth==0:end=start+token.start();break
 if end is None:raise ValueError('Unclosed Ore navigation')
 raw=text[start:end];stack=[];cuts=[];dedicated=False
 target='/launchers/fcl/' if public else '/gamelib/minecraft/launchers/fcl/'
 for token in re.finditer(r'</?li\b[^>]*>',raw):
  if not token[0].startswith('</'):
   if stack:stack[-1][1]=True
   stack.append([token.start(),False])
  else:
   if not stack:raise ValueError('Unbalanced Ore navigation rows')
   begin,nested=stack.pop()
   if nested:continue
   row=raw[begin:token.end()]
   a=re.search(r'<a\b[^>]*(?<![\w:-])href=["\']([^"\']+)["\']',row)
   if not a:continue
   u=urlsplit(html.unescape(a[1]))
   if u.scheme or u.netloc or u.path!=target:continue
   if stack:cuts.append((begin,token.end()))
   else:dedicated=True
 if stack:raise ValueError('Unclosed Ore navigation row')
 if not dedicated:return text
 for a,b in reversed(cuts):raw=raw[:a]+raw[b:]
 # A launcher branch with no remaining children is a plain link, not a dead toggle.
 launcher='/launchers/' if public else '/gamelib/minecraft/launchers/'
 def collapse(m):
  link=m[1];a=re.search(r'(?<![\w:-])href=["\']([^"\']+)["\']',link)
  return '<li class="ore-navrow">'+link+'</li>' if a and html.unescape(a[1])==launcher else m[0]
 raw=re.sub(r'<li><details\b[^>]*><summary>(<a\b[^>]*>[^<]*</a>)</summary><ul>\s*</ul></details></li>',collapse,raw)
 return text[:start]+raw+text[end:]
