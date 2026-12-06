"""Allowlisted, lossless link-preview presentation for MC editorial catalogs."""
import re
from pathlib import Path
from urllib.parse import urlsplit
from bs4 import NavigableString

_GUIDES=frozenset('official wiki mods tools clients server find dev community videos'.split())
_ICON='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none"><path d="M4 5h6l2 2h8v12H4zM8 11h8M8 15h5" fill="none" stroke="currentColor" stroke-width="2"/></svg>'
_GRID='<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M2 2h6v6H2zm10 0h6v6h-6zM2 12h6v6H2zm10 0h6v6h-6z"/></svg>'
_LIST='<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M2 3h3v3H2zm5 0h11v3H7zM2 9h3v3H2zm5 0h11v3H7zM2 15h3v3H2zm5 0h11v3H7z"/></svg>'
_HOST_ICONS={'github.com':'github','minecraft.net':'minecraft','minecraft.wiki':'minecraft','minecraft.fandom.com':'minecraft','minebbs.com':'minebbs','fabricmc.net':'fabric','neoforged.net':'neoforge','minecraftforge.net':'forge','papermc.io':'papermc','purpurmc.org':'purpur','geysermc.org':'geyser','mcpelife.com':'mcpelife','mcappx.com':'mcappx','spectrollay.com':'spectro','archive.org':'archive'}

def eligible(source):
 if source=='minecraft/launchers/index.md':return True
 match=re.fullmatch(r'minecraft/guide/([a-z-]+)/index\.md',source)
 return bool(match and match[1] in _GUIDES)

def _svg(soup,source):
 from bs4 import BeautifulSoup
 return BeautifulSoup(source,'html.parser').svg

def _icon(soup,host):
 icon=soup.new_tag('span',attrs={'class':'ore-resource-icon','aria-hidden':'true'})
 root=Path(__file__).resolve().parents[2]/'docs/img/logos'
 key=next((key for domain,key in _HOST_ICONS.items() if host==domain or host.endswith('.'+domain)),None)
 files=sorted(root.glob(key+'.*')) if key else []
 if files:
  img=soup.new_tag('img',src='/gamelib/img/logos/'+files[0].name,attrs={'width':'28','height':'28','alt':'','loading':'lazy','decoding':'async'})
  icon.append(img)
 else:icon.append(_svg(soup,_ICON))
 return icon

_ENTRY_DESCRIPTIONS={
 '进入 MC 版本库':'Java、基岩版与教育版的最新发布、历史版本和下载入口。',
 'Java 运行库下载':'按系统、架构和 Java 版本选择运行环境。',
 'FCL 历史版本下载':'Fold Craft Launcher 的历史发行与工具下载。',
 '模组加载器':'Fabric、Forge、NeoForge 等加载器版本与下载。',
 '模组与资源导航':'寻找模组、整合包、光影、材质与地图资源。',
 '服务端核心':'选择 Java 与基岩生态的服务端实现。',
 'BDS · 基岩版官方服务端':'Windows 与 Linux 的基岩版官方服务端。',
 '服务端与开服资料':'开服工具、面板、文档与运维资料入口。',
 '服务器与找服':'浏览服务器列表、联机服务与找服平台。',
 '官方与购买':'Minecraft 官方站点、商店与游戏服务。',
 '百科与资料':'各语种 Wiki、中文百科与机制资料。',
 '工具箱':'命令生成、皮肤编辑、地图画与查询工具。',
 '客户端与 PVP':'客户端、性能优化与 PVP 相关资源。',
 '开发与文档':'模组、插件、附加包与技术文档。',
 '社区与论坛':'中文与国际论坛、创作组织和交流社区。',
 '视频与教程':'视频创作者、教学频道与教程入口。',
 '用前必读':'下载前的来源、安装、升级与文件信息说明。',
 '使用帮助':'上游来源对照、下载与安装常见问题。',
}

def present_home(soup,page):
 if page.source_rel!='minecraft/index.md':return
 grid=soup.select_one('.mc-entry-grid')
 if not grid or grid.has_attr('data-ore-home'):return
 grid['data-ore-home']=''
 for group in grid.select('.mc-entry-group'):
  group['class']=list(group.get('class',[]))+['ore-entry-section']
  for a in group.select('a.entry-btn'):
   label=a.get_text(' ',strip=True)
   a['class']=[x for x in a.get('class',[]) if x != 'entry-btn']+['ore-entry-link']
   title=soup.new_tag('span',attrs={'class':'ore-entry-name'});title.extend(list(a.contents));a.append(title)
   description=_ENTRY_DESCRIPTIONS.get(label)
   if description:
    sub=soup.new_tag('span',attrs={'class':'ore-entry-description'});sub.string=description;a.append(sub)
   arrow=soup.new_tag('span',attrs={'class':'ore-entry-arrow','aria-hidden':'true'});arrow.append(_svg(soup,'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m14 5-1.4 1.4 4.6 4.6H3v2h14.2l-4.6 4.6L14 19l7-7z"/></svg>'));a.append(arrow)

def present_catalog(soup,page):
 present_home(soup,page)
 if not eligible(page.source_rel) or soup.select_one('[data-ore-catalog]'):return
 groups=[]
 for group in soup.find_all(['ul','ol'],recursive=False):
  entries=[]
  for li in group.find_all('li',recursive=False):
   title=li.find(['strong','b'],recursive=False)
   if not title:
    p=li.find('p',recursive=False);title=p.find(['strong','b'],recursive=False) if p else None
   primary=title.find('a',href=True) if title else None
   if not primary:continue
   parsed=urlsplit(str(primary['href']))
   if parsed.scheme not in {'http','https'} or not parsed.hostname:continue
   entries.append((li,title,parsed.hostname))
  if entries:groups.append((group,entries))
 if not groups:return
 catalog=soup.new_tag('div',attrs={'class':'ore-catalog','data-ore-catalog':'','data-catalog-view':'cards'})
 # Keep headings, heading IDs and source ordering in exactly the same sequence.
 for child in list(soup.contents):catalog.append(child.extract())
 soup.append(catalog)
 toolbar=soup.new_tag('div',attrs={'class':'ore-catalog-toolbar','hidden':'','data-catalog-toolbar':''})
 label=soup.new_tag('span',attrs={'class':'ore-catalog-label'});label.string='浏览方式';toolbar.append(label)
 choices=soup.new_tag('div',attrs={'class':'ore-catalog-switch','role':'group','aria-label':'资源浏览方式'})
 for value,text,svg in [('cards','卡片',_GRID),('list','紧凑列表',_LIST)]:
  button=soup.new_tag('button',type='button',attrs={'data-catalog-view':value,'aria-pressed':'true' if value=='cards' else 'false'})
  button.append(_svg(soup,svg));caption=soup.new_tag('span');caption.string=text;button.append(caption);choices.append(button)
 toolbar.append(choices)
 first=next((x for x in catalog.find_all(['h2','ul','ol'],recursive=False)),None)
 if first:first.insert_before(toolbar)
 else:catalog.append(toolbar)
 for group,entries in groups:
  group['class']=list(group.get('class',[]))+['ore-resource-grid']
  for li,title,host in entries:
   li['class']=list(li.get('class',[]))+['ore-resource-card']
   head=soup.new_tag('div',attrs={'class':'ore-resource-head'})
   recommendation=li.find(string=lambda text:isinstance(text,NavigableString) and str(text).strip()=='⭐',recursive=False)
   if recommendation:
    marker=soup.new_tag('span',attrs={'class':'ore-resource-recommendation','title':'原清单推荐','aria-label':'原清单推荐'});recommendation.extract();marker.append(_svg(soup,'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m12 3 2.8 5.8 6.4.9-4.6 4.5 1.1 6.4-5.7-3-5.7 3 1.1-6.4-4.6-4.5 6.4-.9z"/></svg>'));head.append(marker)
   head.append(_icon(soup,host))
   identity=soup.new_tag('div',attrs={'class':'ore-resource-identity'})
   name=soup.new_tag('div',attrs={'class':'ore-resource-title'});name.extend(list(title.contents));title.extract();identity.append(name)
   domain=soup.new_tag('span',attrs={'class':'ore-resource-host'});domain.string=host;identity.append(domain);head.append(identity)
   nested=[n.extract() for n in li.find_all(['ul','ol'],recursive=False)]
   tags=[n.extract() for n in li.select('.wtags')]
   description=soup.new_tag('div',attrs={'class':'ore-resource-description'})
   for n in list(li.contents):description.append(n.extract())
   # The existing recommendation mark stays text, not a new quality claim.
   for n in list(description.contents):
    if isinstance(n,NavigableString):
     value=str(n)
     value=re.sub(r'^\s*[—–-]\s*','',value)
     n.replace_with(value)
   li.append(head);li.append(description)
   if tags:
    bar=soup.new_tag('div',attrs={'class':'ore-resource-tags'})
    for tag in tags:
     for text in tag.get_text(' ',strip=True).split('·'):
      if text.strip():
       item=soup.new_tag('span',attrs={'class':'ore-resource-tag'});item.string=text.strip();bar.append(item)
    li.append(bar)
   if nested:
    foot=soup.new_tag('div',attrs={'class':'ore-resource-links'})
    for n in nested:foot.append(n)
    li.append(foot)
