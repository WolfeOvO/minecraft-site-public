"""Allowlisted MC version-entry picture cards; no version/download mutations."""
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit
import json, re

PLATFORMS=frozenset({'java','android','ios','windows','edu_uwp','edu_win32'})
_ARROW='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m14 5-1.4 1.4 4.6 4.6H3v2h14.2l-4.6 4.6L14 19l7-7z"/></svg>'

@lru_cache(maxsize=1)
def navigation_assets():
    path=Path(__file__).resolve().parents[2]/'data/wiki_navigation_logos.json'
    data=json.loads(path.read_text())
    if not isinstance(data,dict) or not isinstance(data.get('history_files'),dict) or not data['history_files']:
        raise ValueError(f'Navigation artwork requires non-empty history_files: {path}')
    return data

def _safe_asset(asset):
    if not isinstance(asset,dict):return False
    url=asset.get('url')
    if not isinstance(url,str) or any(ord(c)<=32 for c in url) or '\\' in url:return False
    try:
        u=urlsplit(url)
        return u.scheme=='https' and u.hostname in {'zh.minecraft.wiki','minecraft.wiki'} and not u.username and not u.password and u.port in {None,443} and type(asset.get('width')) is int and type(asset.get('height')) is int and asset['width']>0 and asset['height']>0
    except ValueError:return False

def entry_asset(dev,href,label,metadata,artwork,updates):
    assets=metadata.get('assets',{})
    family='java' if dev=='java' else 'education' if dev.startswith('edu_') else 'bedrock'
    default=assets.get(family+'_logo',{})

    if '/groups/' not in urlsplit(href).path:
        from ..model import major_slug
        slug=urlsplit(href).path.rstrip('/').rsplit('/',1)[-1]
        majors=artwork.get('devices',{}).get(dev,{})
        major=next((m for m in majors if major_slug(m)==slug),None)
        proof=updates.get('devices',{}).get(dev,{}).get(major,{})
        update_page=(proof.get('update') or {}).get('page')
        if update_page:
            for group in majors.get(major,{}).get('groups',[]):
                if group.get('update_page')==update_page and _safe_asset(group.get('logo')):
                    return group['logo'],str(group.get('title') or update_page)+' · 更新徽标','logo'
    return default,{'java':'Java 版徽标','bedrock':'基岩版徽标','education':'教育版徽标'}[family],'logo'

def app_icon_choices(dev,href,label,metadata):
    """Use explicit per-major evidence, or clearly labelled edition/channel identity."""
    assets=metadata.get('assets',{});path=urlsplit(href).path
    slug=path.rstrip('/').rsplit('/',1)[-1]
    choices=metadata.get('major_app_icons',{}).get(dev,{}).get(slug,[]) if '/groups/' not in path else []
    if not choices:
        if dev=='java' and ('快照' in label or '/snapshots' in path):
            choices=[{'asset':'java_snapshot_icon','caption':'Java 版快照应用图标（渠道标识）','scope':'channel'}]
        else:
            family='java' if dev=='java' else 'education' if dev.startswith('edu_') else 'bedrock'
            choices=[{'asset':family+'_icon','caption':{'java':'Java 版','education':'教育版','bedrock':'基岩版'}[family]+'应用图标（版别标识）','scope':'edition'}]
    return [(assets.get(row['asset'],{}),row) for row in choices if _safe_asset(assets.get(row['asset']))]

def _card_thumb(asset,target=480):
    """Wide update logos: use the Wiki's own thumbnail service instead of a multi-MB original."""
    url=str(asset.get('url') or '');thumb=str(asset.get('thumburl') or '')
    if int(asset.get('width') or 0)<=512:return url
    if '/thumb/' in thumb:
        stepped=re.sub(r'/\d+px-',f'/{target}px-',thumb)
        if stepped!=thumb:return stepped
    match=re.match(r'^(https://[^/]+/images/)([^?]+)(\?.*)?$',url)
    if not match:return url
    name=match[2];query=match[3] or ''
    return f'{match[1]}thumb/{name}/{target}px-{name}{query}'

def _thumb_size(asset,target=480):
    width=int(asset.get('width') or 0);height=int(asset.get('height') or 0)
    if width<=0 or height<=0:return (target,target*3//4)
    if width<=512:return (width,height)
    return (target,max(1,round(target*height/width)))

def update_logo(dev,href,artwork,updates):
    """The major version's own verified update logo, never an inferred substitute."""
    if not artwork or not updates:return None
    path=urlsplit(href).path
    if '/groups/' in path:return None
    from ..model import major_slug
    slug=path.rstrip('/').rsplit('/',1)[-1]
    majors=(artwork.get('devices') or {}).get(dev,{})
    major=next((m for m in majors if major_slug(m)==slug),None)
    if not major:return None
    proof=(updates.get('devices') or {}).get(dev,{}).get(major,{})
    update_page=(proof.get('update') or {}).get('page')
    if not update_page:return None
    for group in majors.get(major,{}).get('groups',[]):
        if group.get('update_page')!=update_page:continue
        title=str(group.get('title') or '').strip()
        # A bare version number is not an update name; never present it as one.
        if not title or title==major:return None
        asset=group.get('logo')
        if not _safe_asset(asset):return None
        return asset,title
    return None

def navigation_media(soup,dev,href,title,metadata,artwork,updates):
    """Preserve historical app icons; prefer the major's verified update wordmark."""
    from .history_media import render_history_media
    wrap=render_history_media(soup,dev,href,metadata)
    found=update_logo(dev,href,artwork,updates)
    if not found:return wrap
    asset,caption=found
    # The app-icon timeline is a separate role, not replaced by update artwork.
    for wordmarks in list(wrap.select('.ore-history-wordmarks')):wordmarks.decompose()
    wrap['class']=list(wrap.get('class',[]))+['ore-update-media']
    wrap['data-image-kind']='update-logo'
    width,height=_thumb_size(asset)
    wrap.append(soup.new_tag('img',src=_card_thumb(asset),alt=caption+' 更新徽标',attrs={'class':'ore-update-logo','width':str(width),'height':str(height),'loading':'lazy','decoding':'async','title':caption+' 更新徽标','data-history-role':'update_logo','data-wiki-source':asset.get('descriptionurl','')}))
    return wrap


def _card(soup,a,dev,metadata,artwork,updates):
    original=a.get_text(' ',strip=True)
    match=re.search(r'\s*·\s*(\d+ 个大版本\s*·\s*\d+ 个版本)\s*$',original)
    title=original[:match.start()].strip() if match else original
    count=match[1] if match else ''
    count_in_source=bool(match)
    if not count and a.get('data-major-count') and a.get('data-version-count'):
        count=f'{a["data-major-count"]} 个大版本 · {a["data-version-count"]} 个版本'
    elif not count and a.get('data-version-count'):
        count=f'{a["data-version-count"]} 个版本'

    a['class']=[c for c in a.get('class',[]) if c not in {'button-all','button-group'}]+['ore-version-card']
    a['data-version-entry']='';a.clear()
    a.append(navigation_media(soup,dev,str(a['href']),title,metadata,artwork,updates))
    text=soup.new_tag('span',attrs={'class':'ore-version-card-copy'})
    name=soup.new_tag('span',attrs={'class':'ore-version-card-title'});name.string=title;text.append(name)
    if count:
        if count_in_source:
            separator=soup.new_tag('span',attrs={'class':'ore-version-card-separator','aria-hidden':'true'});separator.string=' · ';text.append(separator)
        stats=soup.new_tag('span',attrs={'class':'ore-version-card-count'})
        if not count_in_source:stats['data-ore-ui']=''
        stats.string=count;text.append(stats)
    a.append(text)
    arrow=soup.new_tag('span',attrs={'class':'ore-version-card-arrow','aria-hidden':'true','data-ore-ui':''})
    from bs4 import BeautifulSoup
    arrow.append(BeautifulSoup(_ARROW,'html.parser').svg);a.append(arrow)
    return a

def present_navigation(soup,page,*,metadata=None,artwork=None,updates=None):
    if page.platform not in PLATFORMS or page.kind not in {'platform','group'}:return
    if soup.select_one('[data-version-browser]'):return
    metadata=navigation_assets() if metadata is None else metadata
    if artwork is None or updates is None:
        from ..model import loads
        if artwork is None:artwork=loads('wiki_artwork.json') or {}
        if updates is None:updates=loads('wiki_update_links.json') or {}
    if soup.select_one('[data-version-grid]'):
        _present_browser(soup,page,updates)
        return
    if page.kind=='platform':
        heading=next((h for h in soup.find_all('h2') if h.get_text(' ',strip=True).replace('¶','').strip()=='全部大版本'),None)
        if not heading:return
        rows=[];node=heading.find_next_sibling()
        while node and node.name!='h2':
            if node.name=='h3':
                p=node.find_next_sibling()
                a=p.find('a',recursive=False) if p and p.name=='p' else None
                if a and set(a.get('class',[])).intersection({'button-all','button-group'}):rows.append((node,p,a))
            node=node.find_next_sibling()
        if not rows:return
        grid=soup.new_tag('div',attrs={'class':'ore-version-grid','data-version-grid':''})
        rows[0][0].insert_before(grid)
        for h,p,a in rows:
            entry=soup.new_tag('section',attrs={'class':'ore-version-grid-item'})
            h['class']=list(h.get('class',[]))+['ore-version-group-heading']
            entry.append(h.extract());entry.append(_card(soup,a.extract(),page.platform,metadata,artwork,updates));grid.append(entry)
            if not p.get_text(strip=True) and not p.find(True):p.decompose()
    else:
        for p in list(soup.find_all('p')):
            links=p.find_all('a',recursive=False)
            if not links or any('button-all' not in a.get('class',[]) for a in links):continue
            if p.get_text(' ',strip=True)!=' '.join(a.get_text(' ',strip=True) for a in links):continue
            grid=soup.new_tag('div',attrs={'class':'ore-version-grid','data-version-grid':''})
            for a in links:grid.append(_card(soup,a.extract(),page.platform,metadata,artwork,updates))
            p.replace_with(grid)
    _present_browser(soup,page,updates)


def group_browser_facts(soup,card):
    """Group existing nodes for wide lists without copying or changing facts."""
    copy=card.select_one('.ore-version-card-copy')
    if not copy or copy.select_one('.ore-version-card-primary'):return
    primary=soup.new_tag('span',attrs={'class':'ore-version-card-primary'})
    facts=soup.new_tag('span',attrs={'class':'ore-version-card-facts'})
    for node in list(copy.contents):
        classes=node.get('class',[]) if hasattr(node,'get') else []
        (facts if set(classes).intersection({'ore-version-card-range','ore-version-card-themes'}) else primary).append(node.extract())
    copy.append(primary)
    if facts.contents:copy.append(facts)


def _present_browser(soup,page,updates):
    """Upgrade generated or already published cards, preserving original media."""
    from ..model import major_slug,major_group,group_slug
    from .history_media import groups_for
    proofs=(updates.get('devices') or {}).get(page.platform,{})
    actual=groups_for(page.platform)
    for grid in soup.select('[data-version-grid]'):
        browser=soup.new_tag('div',attrs={'class':'ore-version-browser','data-version-browser':'','data-version-view':'list'})
        grid.wrap(browser)
        toolbar=soup.new_tag('div',attrs={'class':'ore-version-toolbar','data-version-toolbar':'','hidden':''})
        caption=soup.new_tag('span');caption.string='浏览方式';toolbar.append(caption)
        choices=soup.new_tag('div',attrs={'role':'group','aria-label':'版本浏览方式','class':'ore-version-switch ore-catalog-switch'})
        for value,label in [('list','紧凑列表'),('cards','卡片')]:
            button=soup.new_tag('button',type='button',attrs={'data-version-view':value,'aria-pressed':'true' if value=='list' else 'false'})
            button.string=label;choices.append(button)
        toolbar.append(choices);grid.insert_before(toolbar)
        for card in grid.select('a.ore-version-card'):
            href=str(card['href']);path=urlsplit(href).path
            slug=path.rstrip('/').rsplit('/',1)[-1]
            majors=[m for m in proofs if (major_slug(m) in actual and group_slug(major_group(m))==slug if '/groups/' in path else major_slug(m)==slug)]
            themes=[]
            for major in majors:
                proof=proofs[major]
                rows=proof.get('themes') or [proof]
                for row in rows:
                    name=row.get('name') or (row.get('update') or {}).get('page')
                    if name and name not in themes:themes.append(name)
            card.name='div'
            card.attrs.pop('href',None)
            card['class']=[c for c in card.get('class',[]) if c not in {'md-button','ore-button','button-all','button-group'}]
            copy=card.select_one('.ore-version-card-copy')
            if copy and majors:
                line=soup.new_tag('span',attrs={'class':'ore-version-card-range'})
                line.string='大版本：'+' · '.join(majors)
                copy.append(line)
            if copy and themes:
                line=soup.new_tag('span',attrs={'class':'ore-version-card-themes'})
                line.string='更新主题：'+' · '.join(themes)
                copy.append(line)
            for arrow in card.select('.ore-version-card-arrow'):arrow.decompose()
            link=soup.new_tag('a',href=href,attrs={'class':'ore-version-go','aria-label':'前往 '+card.select_one('.ore-version-card-title').get_text(strip=True)})
            link.string='前往 →'
            card.append(link)
            group_browser_facts(soup,card)
