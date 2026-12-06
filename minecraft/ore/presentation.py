"""Static MC channel capsules; never infer or change version identities."""
import re
import html as _html
import json
from pathlib import Path
from functools import lru_cache

_LABELS={'正式版':'release','测试版':'beta','预览版':'preview','预发布':'prerelease','快照':'snapshot','特殊版本':'special','远古版本':'old','渠道待核':'unknown'}
CHANNEL_BADGES={channel:label for label,channel in _LABELS.items()}
_PATTERN=re.compile(r'^(?P<version>.+?)\s*·\s*(?P<label>正式版|测试版|预览版|预发布|快照|特殊版本|远古版本|渠道待核)(?=$|[\s（(·])')

def version_label(text):
 """Read the existing generated channel, never infer it from version digits."""
 match=_PATTERN.match(text.strip())
 if not match:return None
 version=match['version'].strip()
 if not re.search(r'\d',version):return None
 return version,_LABELS[match['label']]

def present_version(node,soup,parsed=None):
 """Keep every channel as a real capsule, including release."""
 parsed=parsed or version_label(node.get_text(' ',strip=True).replace('¶','').strip())
 if not parsed:return None
 version,channel=parsed;link=node.find(class_='headerlink')
 if link:link.extract()
 node.clear();node['data-ore-version']=version;node['data-ore-channel']=channel
 name=soup.new_tag('span',attrs={'class':'ore-version-name'});name.string=version;node.append(name);node.append(' ')
 tag=soup.new_tag('span',attrs={'class':'ore-version-badge'});tag.string=CHANNEL_BADGES[channel];node.append(tag)
 if link:node.append(link)
 return channel

@lru_cache(maxsize=1)
def channel_evidence():
 path=Path(__file__).resolve().parents[2]/'data/presentation-channel-evidence.json'
 return json.loads(path.read_text()) if path.is_file() else {}

def leaf_label(text):
 """The first page H1 has platform prefixes; never edit embedded Wiki H1s."""
 parsed=version_label(text)
 if not parsed:return None
 version,channel=parsed
 return version.rsplit(' · ',1)[-1],channel

def fcl_label(text):
 if not text.startswith('FCL · '):return None
 version=text.removeprefix('FCL · ').strip()
 proof=channel_evidence().get('fcl',{}).get(version)
 return (version,proof['channel']) if proof and not proof.get('draft') else (version,'unknown')

def resource_label(text,page):
 if not page.source_rel.startswith(('resources/forge/','resources/neoforge/')) or page.source_rel.endswith('/index.md'):return None
 if ' · ' not in text:return None
 version=text.split(' · ',1)[1].strip();proof=channel_evidence().get('java',{}).get(version)
 return version,(proof or {}).get('channel','unknown')

def server_label(text,classes):
 """Existing generated detail class is explicit channel evidence, not a guess."""
 parsed=version_label(text)
 if parsed:return parsed
 classes=set(classes)
 channel='release' if 'success' in classes else 'beta' if 'warning' in classes else 'snapshot' if 'example' in classes else None
 if channel is None:return None
 # The generator appends optional size only. Preserve the original identifier.
 return text.split(' · ',1)[0].strip(),channel

def present_page(soup,page):
 """One allowlisted presentation pass shared by every actual Ore page kind."""
 from .resource_cards import present_catalog
 present_catalog(soup,page)
 from .version_navigation import present_navigation
 present_navigation(soup,page)
 from .home_portal import present_portal,present_platform_nav
 present_portal(soup,page)
 present_platform_nav(soup,page)
 if page.kind in {'major','platform','group'}:
  for h in soup.find_all(['h2','h3','h4','h5','h6']):present_version(h,soup)
 if page.kind=='version':
  h=soup.find('h1')
  if h:present_version(h,soup,leaf_label(h.get_text(' ',strip=True).replace('¶','').strip()))
 if page.kind=='platform':
  for summary in soup.select('details > summary'):present_version(summary,soup)
 if page.kind=='server' and page.source_rel!='server/index.md':
  for detail in soup.find_all('details'):
   if detail.find_parent('details'):continue
   summary=detail.find('summary',recursive=False)
   if summary:present_version(summary,soup,server_label(summary.get_text(' ',strip=True),detail.get('class',[])))
 if page.kind=='launcher' and page.source_rel.startswith('minecraft/launchers/fcl/'):
  for h in soup.find_all(['h1','h2']):
   parsed=fcl_label(h.get_text(' ',strip=True).replace('¶','').strip())
   if parsed:present_version(h,soup,parsed)
 if page.kind=='resource':
  h=soup.find('h1')
  if h:
   parsed=resource_label(h.get_text(' ',strip=True).replace('¶','').strip(),page)
   if parsed:present_version(h,soup,parsed)
  for row in soup.select('tr'):
   cells=row.find_all('td',recursive=False)
   if len(cells)==3 and cells[1].get_text(strip=True) in {'稳定','测试'}:
    channel='release' if cells[1].get_text(strip=True)=='稳定' else 'beta'
    cells[1].clear();cells[1]['data-ore-channel']=channel
    badge=soup.new_tag('span',attrs={'class':'ore-version-badge'});badge.string=CHANNEL_BADGES[channel];cells[1].append(badge)

 from .filters import present_filters
 present_filters(soup,page)

def _attr(attrs,name):
 match=re.search(r'(?<![\w:-])'+re.escape(name)+r'=["\']([^"\']*)["\']',attrs)
 return _html.unescape(match[1]) if match else ''

def _contents(version,channel):
 return '<span class="ore-version-name">'+_html.escape(version)+'</span> <span class="ore-version-badge">'+_html.escape(CHANNEL_BADGES[channel])+'</span>'

def patch_html(text,page=None):
 """Patch title/outline contents only, retaining all IDs, URLs and other bytes."""
 article=re.search(r'(<article\b[^>]*>)([\s\S]*?)(</article>)',text)
 if not article:return text
 versions={};body_before=article[2];servers={};root_h1=re.search(r'<h1\b',body_before)
 if page and page.kind=='server':
  for detail in re.finditer(r'<details\b([^>]*)>\s*(<summary\b[^>]*>([\s\S]*?)</summary>)',body_before):
   if 'data-ore-outline=' not in detail[1]:continue
   label=_html.unescape(re.sub(r'<[^>]*>','',detail[3])).strip()
   servers[detail.start(2)]=(_attr(detail[1],'id'),server_label(label,_attr(detail[1],'class').split()))
 def heading(match):
  tag,attrs,inner=match.group(1,2,3);version=_attr(attrs,'data-ore-version');channel=_attr(attrs,'data-ore-channel')
  outline_id=None
  if not version or channel not in CHANNEL_BADGES:
   label=_html.unescape(re.sub(r'<[^>]*>','',inner)).replace('¶','').strip();parsed=None
   if match.start() in servers:outline_id,parsed=servers[match.start()]
   elif page and page.kind=='version' and tag=='h1' and root_h1 and match.start()==root_h1.start():parsed=leaf_label(label)
   elif page and page.kind=='launcher' and page.source_rel.startswith('minecraft/launchers/fcl/') and tag in {'h1','h2'}:parsed=fcl_label(label)
   elif page and page.kind=='resource' and tag=='h1' and root_h1 and match.start()==root_h1.start():parsed=resource_label(label,page)
   elif page is None or page.kind in {'major','group','platform'}:parsed=version_label(label)
   if not parsed:return match[0]
   version,channel=parsed
   attrs+=' data-ore-version="'+_html.escape(version,quote=True)+'" data-ore-channel="'+channel+'"'
  ident=outline_id or _attr(attrs,'id')
  if match.start() in servers:ident=servers[match.start()][0]
  if ident:versions[ident]=(version,channel)
  permalink=re.search(r'<a\b[^>]*class=["\'][^"\']*headerlink[^"\']*["\'][^>]*>[\s\S]*?</a>',inner)
  return '<'+tag+attrs+'>'+_contents(version,channel)+(permalink[0] if permalink else '')+'</'+tag+'>'
 body=re.sub(r'<(h[1-6]|summary)\b([^>]*)>([\s\S]*?)</\1>',heading,body_before)
 if page and page.kind=='resource':
  def stable_row(match):
   row=match[0];cells=list(re.finditer(r'<td\b([^>]*)>([\s\S]*?)</td>',row))
   if len(cells)!=3:return row
   value=_html.unescape(re.sub(r'<[^>]*>','',cells[1][2])).strip()
   if value not in {'稳定','测试'}:return row
   channel='release' if value=='稳定' else 'beta';cell=cells[1]
   new='<td'+cell[1]+' data-ore-channel="'+channel+'"><span class="ore-version-badge">'+CHANNEL_BADGES[channel]+'</span></td>'
   return row[:cell.start()]+new+row[cell.end():]
  body=re.sub(r'<tr\b[^>]*>[\s\S]*?</tr>',stable_row,body)
 text=text[:article.start(2)]+body+text[article.end(2):]
 def outline(match):
  attrs,inner=match.group(1,2);ident=_attr(attrs,'data-heading-id');parsed=versions.get(ident)
  if not parsed:return match[0]
  version,channel=parsed
  if not _attr(attrs,'data-ore-channel'):attrs+=' data-ore-channel="'+channel+'"'
  if not _attr(attrs,'data-ore-version'):attrs+=' data-ore-version="'+_html.escape(version,quote=True)+'"'
  return '<a'+attrs+'>'+_contents(version,channel)+'</a>'
 return re.sub(r'<a\b([^>]*\bdata-heading-id=["\'][^"\']+["\'][^>]*)>([\s\S]*?)</a>',outline,text)
