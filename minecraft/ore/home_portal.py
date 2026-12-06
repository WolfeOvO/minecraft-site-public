"""Wiki-inspired illustrated portals, scoped to the two MC entry pages.

Rearrange existing content, never select versions or reconstruct download data.
Keep original business IDs, download controls, counters and facts.
Remove duplicate navigation layers rather than hiding old content.
"""
from functools import lru_cache
from pathlib import Path
import json
import re
from bs4 import BeautifulSoup

_SOURCES = frozenset({'minecraft/index.md', 'minecraft/versions/index.md'})
@lru_cache(maxsize=1)
def _artwork():
    from minecraft.config import ROOT
    path = ROOT / 'data/mc_home_artwork.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 1 or len(data.get('features', [])) != 2:
        raise ValueError('MC portal illustration manifest is incomplete')
    return data


def _class(node, value):
    node['class'] = list(dict.fromkeys(list(node.get('class', [])) + [value]))


def _feature_pair(soup, data, public):
    section = soup.new_tag('div', attrs={'class': 'mc-portal-features', 'aria-label': 'Minecraft 更新插图与专题'})
    for index, item in enumerate(data['features']):
        figure = soup.new_tag('figure', attrs={'class': 'mc-portal-feature'})
        link = soup.new_tag('a', href=item['topic_url'], attrs={'class': 'mc-portal-picture', 'target': '_blank', 'rel': 'noopener'})
        src = item['local_path']
        if public:
            src = src.removeprefix('/gamelib')
        attrs = {'class': 'mc-portal-art', 'width': str(item['width']), 'height': str(item['height']),
                 'alt': item['alt'], 'decoding': 'async', 'loading': 'eager' if index == 0 else 'lazy'}
        if index == 0:
            attrs['fetchpriority'] = 'high'
        image = soup.new_tag('img', src=src, attrs=attrs)
        link.append(image)
        figure.append(link)
        caption = soup.new_tag('figcaption', attrs={'class': 'mc-portal-feature-caption'})
        title = soup.new_tag('a', href=item['topic_url'], attrs={'class': 'mc-portal-feature-title', 'target': '_blank', 'rel': 'noopener'})
        title.string = item['title']
        note = soup.new_tag('span', attrs={'class': 'mc-portal-feature-note'})
        note.string = item['description']
        caption.append(title)
        caption.append(note)
        figure.append(caption)
        section.append(figure)
    return section


def _credits(soup, data):
    details = soup.new_tag('details', attrs={'class': 'mc-portal-credits'})
    summary = soup.new_tag('summary')
    summary.string = '插图来源与使用说明'
    details.append(summary)
    for item in data['features']:
        p = soup.new_tag('p')
        p.append('《' + item['title'] + '》：' + item['credit'] + '。')
        a = soup.new_tag('a', href=item['source_url'], target='_blank', rel='noopener')
        a.string = '图片出处'
        p.append(a)
        p.append(' · ')
        license_link = soup.new_tag('a', href=item['license_url'], target='_blank', rel='noopener')
        license_link.string = item['license_label']
        p.append(license_link)
        details.append(p)
    p = soup.new_tag('p')
    p.string = '本站为非官方 Minecraft 资源索引，与 Mojang 或 Microsoft 无隶属关系。插图用于游戏主题介绍，不代表本站具有官方身份。'
    details.append(p)
    return details


def present_portal(soup, page, *, public=False, artwork=None, assets=None, latest=None):
    """Decorate only the repository home and versions entry; no global restyle."""
    if page.source_rel not in _SOURCES or soup.select_one('[data-mc-portal]'):
        return False
    data = artwork if artwork is not None else _artwork()
    mode = 'repository' if page.source_rel == 'minecraft/index.md' else 'versions'
    portal = soup.new_tag('div', attrs={'class': 'mc-portal', 'data-mc-portal': mode})
    for child in list(soup.contents):
        portal.append(child.extract())
    soup.append(portal)
    heading = portal.find('h1')
    lead = heading.find_next_sibling('p') if heading else None
    if not heading or not lead:
        raise ValueError('MC portal requires its real heading and introduction')
    _class(heading, 'mc-portal-heading')
    _class(lead, 'mc-portal-lead')
    lead.insert_after(_feature_pair(soup, data, public))
    grid = portal.select_one('.mc-entry-grid')
    if not grid:
        raise ValueError('MC portal entry grid missing')
    grid.attrs.pop('data-ore-home', None)
    _class(grid, 'mc-portal-entries')
    groups = grid.select(':scope > .mc-entry-group')
    for index, group in enumerate(groups):
        _class(group, 'mc-portal-panel')
        anchors = group.select('a.ore-entry-link, a.entry-btn')
        for a in anchors:
            a['class'] = [x for x in a.get('class', []) if x not in {'md-button', 'entry-btn', 'ore-entry-link'}]
            _class(a, 'mc-portal-link')
            if mode == 'versions':
                _class(a, 'mc-platform-link')
            if mode == 'repository' and index == 0:
                _class(group, 'mc-portal-main-entry')
                _class(a, 'md-button')
                _class(a, 'mc-portal-enter')
    if mode == 'versions':
        _class(grid, 'mc-portal-platforms')
        table = portal.find('table')
        if table:
            wrap = soup.new_tag('div', attrs={'class': 'mc-portal-latest', 'role': 'region', 'aria-label': '最新版本，窄屏可横向滚动', 'tabindex': '0'})
            table.wrap(wrap)
            device = portal.select_one('[data-device-panel]')
            if device:
                device.extract()
                wrap.insert_after(device)
        else:
            raise ValueError('MC versions portal latest-release table missing')
    portal.append(_credits(soup, data))
    upgrade_portal(soup, page, public=public, assets=assets, latest=latest)
    from .update_timeline import present_timeline
    present_timeline(soup, page, public=public)
    return True



_PLATFORMS = (
    ('overview', '版本总览', 'versions'),
    ('java', 'Java 版', 'java'),
    ('android', '基岩版 · Android', 'android'),
    ('ios', '基岩版 · iOS', 'ios'),
    ('windows', '基岩版 · Windows', 'windows'),
    ('edu-uwp', '教育版 · UWP', 'edu-uwp'),
    ('edu-win32', '教育版 · Win32', 'edu-win32'),
)
_PLATFORM_SOURCES = frozenset('minecraft/'+route+'/index.md' for _,_,route in _PLATFORMS[1:])


def _node(soup, tag, text=None, **attrs):
    node = soup.new_tag(tag, attrs=attrs)
    if text is not None:
        node.string = text
    return node


@lru_cache(maxsize=1)
def _assets():
    from minecraft.config import ROOT
    return json.loads((ROOT/'data/mc_portal_assets.json').read_text(encoding='utf-8'))


def _asset_map(assets):
    assets = _assets() if assets is None else assets
    if assets.get('schema') != 1 or not isinstance(assets.get('assets'), dict):
        raise ValueError('MC portal asset manifest is incomplete')
    return assets['assets']


def _image(soup, key, assets, public=False):
    item = _asset_map(assets)[key]
    src = item['src']
    if public:
        src = src.removeprefix('/gamelib')
    return _node(soup, 'img', src=src, alt=item.get('alt', ''),
                 width='60', height='60', decoding='async', loading='lazy',
                 **{'class':'mc-item-image'})


def platform_nav_html(page, *, public=False, assets=None):
    """Seven real document links, never local tab panels or JS filtering."""
    source = getattr(page, 'source_rel', page)
    soup = BeautifulSoup('', 'html.parser')
    nav = _node(soup, 'nav', **{'class':'mc-platform-nav',
        'data-mc-platform-nav':'', 'aria-label':'Minecraft 版本与平台门户'})
    for key, label, route in _PLATFORMS:
        attrs = {'class':'mc-portal-button', 'data-mc-platform':key, 'aria-label':label}
        if source == 'minecraft/'+route+'/index.md':
            attrs['aria-current'] = 'page'
        href = '/'+route+'/' if public else '/gamelib/minecraft/'+route+'/'
        anchor = _node(soup, 'a', href=href, **attrs)
        face = _node(soup, 'span', **{'class':'mc-button-face'})
        face.append(_image(soup,key,assets,public))
        face.append(_node(soup,'span',label,**{'class':'mc-platform-name'}))
        if key in ('edu-uwp','edu-win32'):
            face.append(_node(soup,'span','UWP' if key=='edu-uwp' else 'Win32',**{'class':'mc-platform-format','aria-hidden':'true'}))
        anchor.append(face)
        nav.append(anchor)
    return str(nav)


_ITEM_ROUTES = {
    '/runtime/java/':'runtime', '/launchers/fcl/':'fcl', '/resources/':'loaders',
    '/guide/mods/':'mods', '/server/':'server', '/server/bds/':'bds',
    '/guide/server/':'server-guide', '/guide/find/':'find',
    **{'/guide/'+key+'/':key for key in ('official','wiki','tools','clients','dev','community','videos')},
    '/preread/':'preread', '/help/':'help', '/launchers/':'clients',
    '/bbk/':'overview', '/spectrollay/':'overview',
}


def _route(href):
    return href.removeprefix('/gamelib/minecraft').removeprefix('/gamelib')


def _tile(soup, anchor, key, assets, public):
    name = anchor.select_one('.ore-entry-name')
    description = anchor.select_one('.ore-entry-description')
    label = name.get_text(' ',strip=True) if name else anchor.get_text(' ',strip=True)
    description = description.extract() if description else None
    anchor.clear()
    anchor['class'] = ['mc-item-entry']
    picture = _node(soup,'span',**{'class':'mc-item-picture','aria-hidden':'true'})
    picture.append(_image(soup,key,assets,public))
    anchor.append(picture)
    button = _node(soup,'span',**{'class':'mc-item-label mc-portal-button'})
    button.append(_node(soup,'span',label,**{'class':'mc-button-face'}))
    anchor.append(button)
    if description:
        anchor.append(description)


def upgrade_portal(soup, page, *, public=False, assets=None, latest=None):
    """Replace r3 UI only; keep all business nodes, facts, hrefs and IDs."""
    if page.source_rel not in _SOURCES:
        return False
    portal = soup.select_one('[data-mc-portal]')
    if portal is None or portal.get('data-mc-wiki') == '2':
        return False
    # Validate before making any changes.
    _asset_map(assets)
    required = ('.mc-portal-features','.mc-entry-grid','.mc-portal-heading','.mc-portal-lead')
    if any(portal.select_one(selector) is None for selector in required):
        raise ValueError('MC portal structure is incomplete')
    old_latest = portal.select_one('.mc-wiki-latest')
    release_rows = list(old_latest.select('[data-mc-release-system]')) if old_latest else []
    if not release_rows and portal['data-mc-portal']=='repository':
        if latest is None:
            from minecraft.model import loads
            latest=loads('latest_releases.json')
        if not isinstance(latest,dict) or not isinstance(latest.get('devices',{}),dict):
            raise ValueError('MC latest publication index is invalid')
        for key,label,_ in _PLATFORMS[1:]:
            device=latest.get('devices',{}).get(key.replace('-','_'),{}) or {}
            row=_node(soup,'div',**{'data-mc-release-system':key,'class':'mc-wiki-release-row'})
            row.append(_node(soup,'strong',label))
            for channel,caption in (('release','正式版'),('development','开发版')):
                evidence=device.get(channel,{}) or {}
                valid=evidence.get('scope')=='platform_exact' and evidence.get('channel') in (('release',) if channel=='release' else ('beta','preview','snapshot'))
                if valid and evidence.get('name'):
                    line=_node(soup,'p',caption+'：'+evidence['name'])
                    date=evidence.get('date','')
                    if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):
                        line.append(' · ')
                        line.append(_node(soup,'time',date,datetime=date))
                    row.append(line)
            if row.find('p'):
                release_rows.append(row)
    for selector in ('.mc-wiki-nav','.mc-wiki-switch','.mc-wiki-shortcuts','.mc-portal-quick'):
        for node in portal.select(selector):
            node.decompose()
    if old_latest:
        for row in release_rows:
            row.extract()
        old_latest.decompose()
    features = portal.select_one('.mc-portal-features').extract()
    intro = portal.select_one('.mc-wiki-intro')
    if intro:
        intro.extract()
    else:
        intro = _node(soup,'div',**{'class':'mc-wiki-intro'})
        for selector in ('.mc-portal-heading','.mc-portal-lead'):
            intro.append(portal.select_one(selector).extract())
    # Read channel evidence, not a guess from artwork titles or version digits.
    if latest is None:
        from minecraft.model import loads
        latest=loads('latest_releases.json')
    channel_values={}
    for key in ('java','android'):
        device=(latest.get('devices',{}).get(key,{}) or {})
        for channel in ('release','development'):
            evidence=device.get(channel,{}) or {}
            expected=('release',) if channel=='release' else ('beta','preview','snapshot')
            if evidence.get('scope')=='platform_exact' and evidence.get('channel') in expected and evidence.get('name'):
                channel_values[(key,channel)]=evidence['name']
    # A published r3 DOM is stronger evidence for that exact static overlay input.
    for row in release_rows:
        for span in row.select('[data-mc-channel]'):
            value=span.get_text(strip=True)
            if value and value!='未提供':
                channel_values[(row.get('data-mc-release-system'),span['data-mc-channel'])]=value
    # Retain real original image proportions; captions become part of one link.
    for index,figure in enumerate(features.select('.mc-portal-feature')):
        picture = figure.select_one('.mc-portal-picture')
        caption = figure.select_one('.mc-portal-feature-caption')
        title = caption.select_one('a')
        if title:
            title.name = 'span'
            for attr in ('href','target','rel'):
                title.attrs.pop(attr,None)
        caption.name = 'span'
        caption.extract()
        note = caption.select_one('.mc-portal-feature-note')
        status = '开发中' if note and '开发中' in note.get_text() else '更新专题'
        caption.insert(1,_node(soup,'span',status,**{'class':'mc-feature-status'}))
        version_box=_node(soup,'span',**{'class':'mc-feature-version'})
        channel='release' if index==0 else 'development'
        # Explicit platform/channel label avoids claiming that the artwork is a package.
        version_box.append('平台最新'+('正式版' if index==0 else '开发版')+'：')
        for key,label in (('java','Java'),('android','Android')):
            value=channel_values.get((key,channel))
            if value:
                version_box.append(_node(soup,'span',label+' '+value))
        if version_box.find('span'):
            caption.append(version_box)
        picture.append(caption)
    nav = BeautifulSoup(platform_nav_html(page,public=public,assets=assets),'html.parser').nav
    portal.insert(0,nav)
    layout = _node(soup,'div',**{'class':'mc-wiki-layout'})
    main = _node(soup,'div',**{'class':'mc-wiki-primary'})
    side = _node(soup,'div',**{'class':'mc-wiki-secondary'})
    layout.extend([main,side])
    nav.insert_after(layout)
    main.append(features)
    side.append(intro)
    details = _node(soup,'details',**{'class':'mc-native-latest'})
    details.append(_node(soup,'summary','最新发布 · 查看各平台版本信息',**{'class':'mc-portal-button'}))
    for row in release_rows:
        for a in row.find_all('a'):
            a.name='strong';a.attrs.pop('href',None)
        details.append(row)
    if release_rows:
        main.append(details)
    grid = portal.select_one('.mc-entry-grid')
    groups = list(grid.select('.mc-entry-group'))
    for group in groups:
        group.extract()
    grid.clear()
    grid['class']=['mc-entry-grid','mc-portal-entries']
    for icon in portal.select('.mc-portal-section-icon'):
        icon.decompose()
    # Extracted groups no longer belong to portal, so remove their old line icons too.
    for group in groups:
        for icon in group.select('.mc-portal-section-icon'):
            icon.decompose()
    if portal['data-mc-portal'] == 'repository':
        for group in groups:
            for anchor in list(group.select('a.mc-portal-link')):
                route = _route(anchor['href'])
                if route == '/versions/':
                    desc=anchor.select_one('.ore-entry-description')
                    if desc:
                        anchor.replace_with(desc.extract())
                    else:
                        anchor.replace_with(_node(soup,'span','Java、基岩版与教育版的最新发布、历史版本和下载入口。'))
                else:
                    _tile(soup,anchor,_ITEM_ROUTES[route],assets,public)
        # The original overview section becomes useful introduction, not an empty card.
        intro.append(groups[0])
        for group in groups[1:-1]:
            grid.append(group)
        side.append(groups[-1])
        heading = portal.find(id='mc-sections')
        if heading:
            main.append(heading.extract())
        main.append(grid.extract())
    else:
        # Transfer the counts actually present in this input DOM, never from sync data.
        labels = _node(soup,'div',**{'class':'mc-platform-groups'})
        for group in groups[:3]:
            heading = group.find(['h2','h3'],recursive=False)
            if heading:
                heading.extract()
                heading.name='span'
                labels.append(heading)
            for anchor in group.select('a.mc-portal-link'):
                route=_route(anchor['href'])
                match=re.search(r'(\d+) 个版本',anchor.get_text())
                target=nav.select_one('a[data-mc-platform="'+route.strip('/')+'"]')
                if match and target:
                    count=match[1]
                    target.select_one('.mc-button-face').append(_node(soup,'small',count,**{'class':'mc-platform-count'}))
                    target['aria-label'] += ' · '+count+' 个版本'
                    target['title'] = target['aria-label']
            # Preserve extra business IDs without leaving empty platform cards.
            for node in group.select('[id]'):
                if node.get('id'):
                    marker=_node(soup,'span',id=node['id'])
                    labels.append(marker)
        intro.append(labels)
        for group in groups[3:]:
            for anchor in group.select('a.mc-portal-link'):
                _tile(soup,anchor,_ITEM_ROUTES[_route(anchor['href'])],assets,public)
            grid.append(group)
        main.append(grid.extract())
        heading = portal.find(id='platform-entries')
        if heading:
            # Preserve old deep links, not a heading with no entries beneath it.
            marker=_node(soup,'span',id=heading['id'],**{'class':'ore-anchor-alias','aria-hidden':'true'})
            heading.replace_with(marker)
            intro.append(marker.extract())
        wrap = portal.select_one('.mc-portal-latest')
        if wrap:
            table=wrap.find('table')
            for row in table.select('tr'):
                cells=row.find_all(['th','td'],recursive=False)
                if len(cells)!=4:
                    raise ValueError('Unexpected original release-table shape')
                last=cells[-1]
                if last.name=='th':
                    last.decompose()
                    continue
                # Preserve size/status bytes as nodes in the existing version cell.
                for anchor in last.select('a'):
                    anchor.decompose()
                for br in last.select('br'):
                    br.decompose()
                for child in list(last.contents):
                    if str(child).strip():
                        cells[1].append(' ')
                        cells[1].append(child.extract())
                last.decompose()
            # Latest release facts appear only once, in the original native table.
            for row in release_rows:
                row.decompose()
            details.clear()
            latest_heading=wrap.find_previous_sibling(['h1','h2','h3'])
            summary=_node(soup,'summary','最新版本 · 发布与收录信息',**{'class':'mc-portal-button'})
            details.append(summary)
            if latest_heading:
                details.append(latest_heading.extract())
            details.append(wrap.extract())
            main.insert(1,details)
    old_front=portal.select_one('.mc-wiki-front')
    if old_front:
        old_front.decompose()
    portal['data-mc-wiki']='2'
    normalize_latest_disclosure(soup)
    decorate_latest_releases(soup, public=public, assets=assets)
    return True





def normalize_latest_disclosure(soup):
    """One native disclosure title, explicit chevron and preserved old anchors."""
    changed = False
    for details in soup.select('.mc-native-latest'):
        summary = details.find('summary', recursive=False)
        if summary is None or 'mc-latest-toggle' in summary.get('class', []):
            continue
        is_table = details.find('table') is not None
        for heading in list(details.find_all(['h1','h2','h3'], recursive=False)):
            if heading.get('id'):
                marker = _node(soup, 'span', id=heading['id'], **{'class':'ore-anchor-alias','aria-hidden':'true'})
                heading.replace_with(marker)
            else:
                heading.decompose()
        summary.clear()
        summary['class'] = ['mc-latest-toggle']
        face = _node(soup, 'span', **{'class':'mc-latest-face'})
        words = _node(soup, 'span', **{'class':'mc-latest-copy'})
        words.append(_node(soup, 'span', '最新版本' if is_table else '最新发布', **{'class':'mc-latest-label'}))
        words.append(_node(soup, 'span', '发布与收录信息' if is_table else '查看各平台版本信息', **{'class':'mc-latest-note'}))
        face.append(words)
        arrow = BeautifulSoup('<svg aria-hidden="true" class="mc-latest-arrow" focusable="false" viewBox="0 0 16 16" fill="none"><path d="m3 6 5 5 5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"/></svg>', 'html.parser').svg
        face.append(arrow)
        summary.append(face)
        changed = True
    return changed


def decorate_latest_releases(soup, *, public=False, assets=None):
    """Add quiet platform/channel cues without selecting or changing release facts."""
    changed = False
    for row in soup.select('.mc-native-latest .mc-wiki-release-row'):
        key = row.get('data-mc-release-system')
        title = row.find('strong', recursive=False)
        if key not in {item[0] for item in _PLATFORMS[1:]} or title is None:
            continue
        if not title.select_one('.mc-release-platform-icon'):
            icon = _image(soup, 'windows' if key.startswith('edu-') else key, assets, public)
            icon['class'] = ['mc-release-platform-icon']
            icon['alt'] = ''
            icon['aria-hidden'] = 'true'
            icon['width'] = icon['height'] = '26'
            name = _node(soup, 'span', **{'class':'mc-release-platform-name'})
            name.extend(list(title.contents))
            title.extend([icon, name])
            _class(title, 'mc-release-platform')
            changed = True
        for line in row.find_all('p', recursive=False):
            if line.select_one('.mc-release-channel-icon'):
                continue
            version = line.select_one('[data-mc-channel]')
            caption = re.match(r'^(正式版|开发版)：', line.get_text())
            channel = version.get('data-mc-channel') if version else (
                {'正式版':'release', '开发版':'development'}.get(caption[1]) if caption else None)
            if channel not in ('release', 'development'):
                continue
            if version is None and caption:
                # Fresh builds contain plain text here; published overlays already
                # have explicit channel spans. Preserve both forms' exact text.
                line.smooth()
                first = line.contents[0]
                text = str(first)
                if text.startswith(caption[0]):
                    value, separator, tail = text[len(caption[0]):].partition(' · ')
                    first.replace_with(caption[0])
                    version = _node(soup, 'span', value)
                    line.contents[0].insert_after(version)
                    if separator:
                        version.insert_after(separator + tail)
            if version is not None:
                _class(version, 'mc-release-version')
            for date in line.select('time'):
                _class(date, 'mc-release-date')
            copy = _node(soup, 'span', **{'class':'mc-release-copy'})
            copy.extend(list(line.contents))
            # Small hard-edged glyphs, not colored label backgrounds.
            path = ('M2 2h12v12H2z M4 8l3 3 5-6' if channel == 'release' else
                    'M6 2h4 M7 2v4l-4 6v2h10v-2L9 6V2 M5 10h6')
            icon = BeautifulSoup('<svg aria-hidden="true" class="mc-release-channel-icon" focusable="false" viewBox="0 0 16 16" fill="none"><path d="' + path + '" stroke="currentColor" stroke-width="1.5" stroke-linejoin="miter"/></svg>', 'html.parser').svg
            _class(line, 'mc-release-channel')
            line['data-mc-release-kind'] = channel
            line.extend([icon, copy])
            changed = True
    return changed


def present_platform_nav(soup, page, *, public=False, assets=None):
    """Append nothing except the shared nav on six exact platform index pages."""
    if page.source_rel not in _PLATFORM_SOURCES or soup.select_one('[data-mc-platform-nav]'):
        return False
    target = soup.select_one('article') or soup
    target.insert(0,BeautifulSoup(platform_nav_html(page,public=public,assets=assets),'html.parser').nav)
    return True
