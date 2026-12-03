"""Wiki-evidenced named updates, independent of package availability."""
from datetime import date
from functools import lru_cache
from urllib.parse import quote
import re


def compile_updates(updates, dates, content, artwork):
    """Only dated releases enter history; never infer publication from artwork."""
    grouped={}
    devices=updates.get('devices') or {}
    art={}
    for dev,majors in (artwork.get('devices') or {}).items():
        for major,item in majors.items():
            for group in item.get('groups',[]):
                if group.get('update_page'):
                    art.setdefault(group['update_page'],group.get('artwork') or {})
    for dev,prefix,label in [('java','Java版','Java'),('android','基岩版','基岩版')]:
        for major,proof in (devices.get(dev) or {}).items():
            for theme in proof.get('themes') or [proof]:
                update=theme.get('update') or {}
                release=theme.get('release') or {}
                title=release.get('page','')
                if not update.get('page') or not title.startswith(prefix):continue
                version=title.removeprefix(prefix)
                published=(dates.get(dev) or {}).get(version,'')
                try:date.fromisoformat(published)
                except (ValueError,TypeError):continue
                key=update['page']
                row=grouped.setdefault((key,major),{'name':theme.get('name') or key,'url':update.get('url') or 'https://zh.minecraft.wiki/w/'+quote(key),'date':published,'releases':[],'summary':'','art':art.get(key,{})})
                row['date']=min(row['date'],published)
                if not any(r['page']==title for r in row['releases']):
                    row['releases'].append({'platform':dev,'label':label,'version':version,'page':title,'url':release.get('url') or 'https://zh.minecraft.wiki/w/'+quote(title),'major':major})
                intro=str((content.get(title) or {}).get('intro') or '')
                if intro and (dev=='java' or not row['summary']):
                    # Preserve a complete short sentence rather than cut at a character budget.
                    sentences=[x for x in re.split(r'(?<=[。！？])',intro) if x]
                    row['summary']=next((x for x in sentences if any(w in x for w in ['此次更新','这次更新','加入了','新增了','主要添加'])),sentences[-1] if sentences else '')
    return sorted(grouped.values(),key=lambda x:x['date'],reverse=True)


@lru_cache(maxsize=1)
def update_records():
    from minecraft.model import loads
    from ..catalog.wiki_queries import bounded_store
    store=bounded_store()
    content=store.payload_view('wiki_content.json') if store is not None else loads('wiki_content.json') or {}
    return compile_updates(loads('wiki_update_links.json') or {},loads('wiki_dates.json') or {},content,loads('wiki_artwork.json') or {})


def present_timeline(soup,page,*,records=None,public=False):
    if page.source_rel!='minecraft/versions/index.md':return False
    portal=soup.select_one('[data-mc-portal="versions"]')
    if portal is None or portal.select_one('[data-update-timeline]'):return False
    records=update_records() if records is None else records
    if not records:raise ValueError('Named-update timeline requires verified release dates')
    main=portal.select_one('.mc-wiki-primary');side=portal.select_one('.mc-wiki-secondary')
    if main is None or side is None:raise ValueError('Versions portal columns missing')
    def node(tag,text=None,**attrs):
        value=soup.new_tag(tag,attrs=attrs)
        if text is not None:value.string=text
        return value
    section=node('div',**{'class':'mc-update-history','data-update-timeline':''})
    section.append(node('h2','主题更新时间线',id='update-timeline'))
    section.append(node('p','按主题首发时间倒序，查看更新内容、首发版本与版本日志。',**{'class':'mc-timeline-lead'}))
    years={}
    for record in records:years.setdefault(record['date'][:4],[]).append(record)
    for index,(year,items) in enumerate(years.items()):
        group=node('section',**{'class':'mc-timeline-year'}) if index<2 else node('details',**{'class':'mc-timeline-year mc-timeline-older'})
        group.append(node('h3',year+' 年 · '+str(len(items))+' 次主题更新',id='updates-'+year) if index<2 else node('summary',year+' 年 · '+str(len(items))+' 次主题更新'))
        listing=node('ol',**{'class':'mc-update-list'})
        for record in items:
            item=node('li',**{'class':'mc-update-item'})
            head=node('div',**{'class':'mc-update-heading'})
            asset=record.get('art') or {}
            if asset.get('url'):
                from .version_navigation import _card_thumb
                head.append(node('img',src=_card_thumb(asset,target=96),alt='',loading='lazy',decoding='async',width='56',height='36',**{'class':'mc-update-thumb'}))
            title=node('a',record['name'],href=record['url'],target='_blank',rel='noopener',**{'class':'mc-update-name'})
            head.append(title);head.append(node('time',record['date'],datetime=record['date'],title='主题首发日期'))
            item.append(head)
            releases=node('div',**{'class':'mc-update-releases'})
            for release in record['releases']:
                releases.append(node('a',release['label']+' '+release['version'],href=release['url'],target='_blank',rel='noopener'))
            item.append(releases)
            if record['summary']:item.append(node('p',record['summary'],**{'class':'mc-update-summary'}))
            actions=node('div',**{'class':'mc-update-actions'})
            actions.append(node('a','更新介绍 ↗',href=record['url'],target='_blank',rel='noopener'))
            for release in record['releases']:
                actions.append(node('a',release['label']+'版本日志 ↗',href=release['url'],target='_blank',rel='noopener'))
                from minecraft.model import major_slug
                prefix='' if public else '/gamelib'
                href=prefix+'/download/'+release['platform']+'/'+major_slug(release['major'])+'/'
                actions.append(node('a',release['label']+'版本目录 →',href=href))
            item.append(actions);listing.append(item)
        group.append(listing);section.append(group)
    section.append(node('p','更新名称、日期和摘要来自 Minecraft Wiki；主题发布不代表本站已收录所有平台安装包。',**{'class':'mc-timeline-source'}))
    features=main.select_one('.mc-portal-features')
    latest=main.select_one('.mc-native-latest')
    main.insert(0,section)
    if latest:
        side.append(latest.extract())
    if features:
        features['aria-label']='最新主题与开发中专题'
        side.append(features.extract())
    portal['data-mc-timeline']='1'
    return True
