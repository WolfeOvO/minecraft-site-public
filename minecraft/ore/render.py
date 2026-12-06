from pathlib import Path
from collections import defaultdict
import re
import markdown
from pymdownx import emoji
from bs4 import BeautifulSoup
from .scope import split_front
from .icons import Icons
from .links import rewrite_url
from .model import Heading,RenderedBody
from .presentation import present_page,CHANNEL_BADGES

import threading
_PARSERS=threading.local()
def _markdown():
 md=getattr(_PARSERS,'md',None)
 if md is None:
  md=markdown.Markdown(extensions=['tables','attr_list','md_in_html','admonition','pymdownx.details','pymdownx.tabbed','pymdownx.superfences','pymdownx.highlight','pymdownx.inlinehilite','pymdownx.tasklist','footnotes','toc','pymdownx.emoji',Icons()],extension_configs={'pymdownx.tabbed':{'alternate_style':True},'toc':{'permalink':True},'pymdownx.emoji':{'emoji_index':emoji.twemoji,'emoji_generator':emoji.to_svg,'title':'none','options':{'image_path':'https://cdn.jsdelivr.net/gh/jdecked/twemoji@16.0.1/assets/svg/'}}})
  _PARSERS.md=md
 return md.reset()

def render_body(page,docs,manifest,legacy_headings=()):
 meta,source=split_front((Path(docs)/page.source_rel).read_text())
 md=_markdown()
 from .inert_tables import mask_tables,restore_tables
 html,saved_tables=mask_tables(md.convert(source));s=BeautifulSoup(html,'html.parser')
 for a in s.find_all(lambda tag:tag.has_attr('href') or tag.has_attr('src')):
  for attr in ['href','src']:
   if a.has_attr(attr):a[attr]=rewrite_url(str(a[attr]),page,manifest)
 # Explicit source ids win. Legacy generated heading ids are restored as primary ids.
 explicit=set(re.findall(r'\{#([^}\s]+)',source))|set(re.findall(r'\bid=["\']([^"\']+)',source))
 old=defaultdict(list)
 for h in legacy_headings:
  if isinstance(h,dict):old[(int(h['level']),str(h['text']).replace('¶','').strip())].append(h['id'])
  else:old[(h.level,h.text.replace('¶','').strip())].append(h.id)
 used=set(str(e.get('id')) for e in s.find_all(attrs={'id':True}) if e.name not in ['h1','h2','h3','h4','h5','h6']);heads=[]
 for h in s.find_all(['h1','h2','h3','h4','h5','h6']):
  link=h.find(class_='headerlink');text=h.get_text(' ',strip=True).replace('¶','').strip();level=int(h.name[1]);current=str(h.get('id',''));candidates=old.get((level,text),[])
  desired=candidates.pop(0) if candidates else current
  if current in explicit:
   if desired and desired!=current and desired not in used:
    alias=s.new_tag('span',attrs={'id':desired,'class':'ore-anchor-alias','aria-hidden':'true'});h.insert_before(alias);used.add(desired)
   desired=current
  if not desired:desired='section-'+str(len(heads)+1)
  if desired in used:desired=current if current not in used else desired+'-'+str(len(heads)+1)
  h['id']=desired;used.add(desired)
  if link:link['href']='#'+desired
  heads.append(Heading(desired,level,text))
 # Version details are page-local navigation, never global sidebar children.
 if page.kind=='server' and page.source_rel!='server/index.md':
  for n,detail in enumerate(s.find_all('details'),1):
   classes=set(detail.get('class',[]))
   if not classes.intersection({'success','warning','example'}) or detail.find_parent('details'):continue
   summary=detail.find('summary',recursive=False)
   if not summary:continue
   anchor='server-version-'+str(n)
   while anchor in used:anchor+='-v'
   detail['id']=anchor;detail['data-ore-outline']='';used.add(anchor)
 present_page(s,page)
 # 每个版本的下载链接条数：给页面大纲显示（用户 2026-11-17 要求）
 links_by_heading={}
 if page.kind=='major':
  current=''
  for node in s.find_all(['h2','h3','h4','h5','h6','p']):
   if node.name!='p':
    current=str(node.get('id') or '');continue
   if not current or current in links_by_heading:continue
   match=re.search(r'(\d+)\s*条链接',node.get_text(' ',strip=True))
   if match:links_by_heading[current]=match.group(1)
 heads=[]
 for h in s.find_all(['h1','h2','h3','h4','h5','h6']):
  channel=h.get('data-ore-channel','');text=h.get_text(' ',strip=True).replace('¶','').strip()
  heads.append(Heading(h['id'],int(h.name[1]),text,channel,h.get('data-ore-version',''),CHANNEL_BADGES.get(channel,''),links_by_heading.get(h['id'],'')))
 for detail in s.select('details[data-ore-outline]'):
  summary=detail.find('summary',recursive=False);channel=summary.get('data-ore-channel','')
  heads.append(Heading(detail['id'],3,summary.get_text(' ',strip=True),channel,summary.get('data-ore-version',''),CHANNEL_BADGES.get(channel,'')))
 # MCAPPX referrer policy is an existing download requirement.
 for a in s.find_all('a',href=True):
  from urllib.parse import urlsplit
  host=urlsplit(str(a['href'])).hostname or ''
  if host=='mcappx.com' or host.endswith('.mcappx.com'):a['referrerpolicy']='no-referrer'
 for labels in s.find_all(class_='tabbed-labels'):
  for i,label in enumerate(labels.find_all('label',recursive=False)):
   # Retained source blocks may already contain the tab's anchor. Wrapping
   # it again creates invalid nested links and a padded empty link in Chrome.
   for existing in list(label.find_all('a')):existing.unwrap()
   a=s.new_tag('a',href='#'+str(label.get('for','')));a.extend(list(label.contents));label.append(a)
 for pre in s.find_all('pre'):
  button=s.new_tag('button',type='button',attrs={'class':'ore-copy','data-ore-ui':'','aria-label':'复制代码'});button.string='复制';pre.insert(0,button)
 import os
 if os.environ.get('MINECRAFT_CATALOG'):
  from ..catalog.store import CatalogStore
  contract=CatalogStore(os.environ['MINECRAFT_CATALOG']).compatibility(page.output_rel)
  if contract:
   from ..catalog.compatibility import attach_aliases
   attach_aliases(s,contract)
 rendered=restore_tables(str(s),saved_tables)
 return RenderedBody(rendered,tuple(heads),tuple(str(t) for t in meta.get('tags',[])))
