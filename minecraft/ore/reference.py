"""Independent source contract: no render_body/template/post-render output inputs."""
from pathlib import Path
from html import escape
import re,markdown,json
from pymdownx import emoji
from bs4 import BeautifulSoup,Comment
from .scope import split_front
from .links import rewrite_url

import threading
_PARSERS=threading.local()
def _markdown():
 md=getattr(_PARSERS,'md',None)
 if md is None:
  md=markdown.Markdown(extensions=['tables','attr_list','md_in_html','admonition','pymdownx.details','pymdownx.tabbed','pymdownx.superfences','pymdownx.highlight','pymdownx.inlinehilite','pymdownx.tasklist','footnotes','toc','pymdownx.emoji'],extension_configs={'pymdownx.tabbed':{'alternate_style':True},'toc':{'permalink':True},'pymdownx.emoji':{'emoji_index':emoji.twemoji,'emoji_generator':emoji.to_svg,'title':'none','options':{'image_path':'https://cdn.jsdelivr.net/gh/jdecked/twemoji@16.0.1/assets/svg/'}}})
  _PARSERS.md=md
 return md.reset()

def reference_contract(page,docs,manifest):
 from .audit import signature
 meta,source=split_front((Path(docs)/page.source_rel).read_text())
 # Dedicated independent Markdown pass, without Ore icon/HTML transformations.
 md=_markdown()
 soup=BeautifulSoup(md.convert(source),'html.parser')
 for text in list(soup.find_all(string=True)):
  if isinstance(text,Comment) or ':material-' not in text:continue
  if text.parent.name not in ['code','pre'] and not text.find_parent(['pre','code']):text.replace_with(re.sub(r':material-[a-z0-9-]+:','',str(text)))
 for element in soup.find_all(lambda tag:tag.has_attr('href') or tag.has_attr('src')):
  for attr in ['href','src']:
   if element.has_attr(attr):element[attr]=rewrite_url(str(element[attr]),page,manifest)
 # Independent presentation expectation: strip only the approved generated
 # title metadata; preserve full version identities, all body fields and URLs.
 if page.kind in {'major','platform','group'}:
  nodes=soup.find_all(['h2','h3','h4','h5','h6'])
  if page.kind=='platform':nodes+=soup.select('details > summary')
  for node in nodes:
   label=node.get_text(' ',strip=True).replace('¶','').strip()
   match=re.match(r'^(.+?)\s*·\s*(正式版|测试版|预览版|预发布|快照|远古版本|渠道待核)(?=$|[\s（(·])',label)
   if not match or not re.search(r'\d',match[1]):continue
   link=node.find(class_='headerlink')
   if link:link.extract()
   node.clear();node.append(match[1].strip())
   node.append(' '+match[2])
   if link:node.append(link)
 def replace_label(node,version,badge):
  link=node.find(class_='headerlink')
  if link:link.extract()
  node.clear();node.append(version+' '+badge)
  if link:node.append(link)
 if page.kind=='version':
  h=soup.find('h1')
  if h:
   label=h.get_text(' ',strip=True).replace('¶','').strip()
   match=re.match(r'^(.+?)\s*·\s*(正式版|测试版|预览版|预发布|快照|远古版本|渠道待核)$',label)
   if match:replace_label(h,match[1].rsplit(' · ',1)[-1],match[2])
 if page.kind=='server' and page.source_rel!='server/index.md':
  for detail in soup.find_all('details'):
   if detail.find_parent('details'):continue
   summary=detail.find('summary',recursive=False);classes=set(detail.get('class',[]))
   if not summary or not classes.intersection({'success','warning','example'}):continue
   parts=summary.get_text(' ',strip=True).split(' · ');badge=next((x for x in parts[1:] if x in {'测试版','预览版','快照','预发布'}),None)
   badge=badge or ('正式版' if 'success' in classes else '测试版' if 'warning' in classes else '快照')
   replace_label(summary,parts[0],badge)
 if page.kind=='launcher' and page.source_rel.startswith('minecraft/launchers/fcl/'):
  evidence_path=Path(__file__).resolve().parents[2]/'data/presentation-channel-evidence.json'
  evidence=json.loads(evidence_path.read_text()).get('fcl',{}) if evidence_path.is_file() else {}
  for h in soup.find_all(['h1','h2']):
   label=h.get_text(' ',strip=True).replace('¶','').strip()
   if label.startswith('FCL · '):
    version=label.removeprefix('FCL · ');channel=evidence.get(version,{}).get('channel','unknown');replace_label(h,version,{'release':'正式版','beta':'测试版','unknown':'渠道待核'}[channel])
 if page.kind=='resource':
  h=soup.find('h1')
  if h and page.source_rel.startswith(('resources/forge/','resources/neoforge/')) and not page.source_rel.endswith('/index.md'):
   label=h.get_text(' ',strip=True).replace('¶','').strip()
   if ' · ' in label:
    version=label.split(' · ',1)[1];evidence_path=Path(__file__).resolve().parents[2]/'data/presentation-channel-evidence.json';evidence=json.loads(evidence_path.read_text()).get('java',{}) if evidence_path.is_file() else {};channel=evidence.get(version,{}).get('channel','unknown')
    replace_label(h,version,{'release':'正式版','beta':'测试版','preview':'预览版','snapshot':'快照','old':'远古版本','unknown':'渠道待核'}[channel])
  for tr in soup.select('tr'):
   cells=tr.find_all('td',recursive=False)
   if len(cells)==3 and cells[1].get_text(strip=True) in {'稳定','测试'}:
    value=cells[1].get_text(strip=True);cells[1].clear();cells[1].append('正式版' if value=='稳定' else '测试版')
 return signature(str(soup),'https://docs.wolfeovo.top'+page.url)
