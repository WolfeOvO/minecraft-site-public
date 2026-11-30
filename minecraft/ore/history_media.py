"""Aggregate historical navigation media from real current version identities."""
from functools import lru_cache
from urllib.parse import urlsplit
from .logo_history import select

def groups_for(dev):
    from ..catalog.wiki_queries import bounded_store
    store=bounded_store()
    if store is not None:
        from collections.abc import Mapping
        class Groups(Mapping):
            def __getitem__(self,key):return store.payload_item('history-media.'+dev+'.json',key)
            def __iter__(self):
                for key,_ in store.iter_payload('history-media.'+dev+'.json'):yield key
            def __len__(self):return sum(1 for _ in self)
        return Groups()
    return _legacy_groups_for(dev)


@lru_cache(maxsize=6)
def _legacy_groups_for(dev):
    from ..model import load,major_for,major_slug,major_group,group_slug
    from ..catalog.views import CompiledReleaseView
    doc=load(dev,detached=False) or {};versions=doc.get('versions') or []
    versions=CompiledReleaseView(dev,versions,detached=False).listings(versions)
    groups={}
    for record in versions:
        major=major_for(dev,record['v']);keys=[major_slug(major),'groups/'+group_slug(major_group(major))]
        item={**record,'type':(record.get('meta') or {}).get('type')}
        media=select(dev,item)
        for key in keys:
            entry=groups.setdefault(key,{'wordmarks':[],'app_icons':[],'unresolved_wordmarks':0,'unresolved_icons':0,'versions':0})
            entry['versions']+=1
            for role in ['wordmarks','app_icons']:
                for a in media[role]:
                    if not any(v['file']==a['file'] and v['confidence']==a['confidence'] for v in entry[role]):entry[role].append(a)
            if not media['wordmarks']:entry['unresolved_wordmarks']+=1
            if not media['app_icons']:entry['unresolved_icons']+=1
    for entry in groups.values():
        for role in ['wordmarks','app_icons']:entry[role].sort(key=lambda x:(min(x['history_indices']) if x['history_indices'] else 1000,x['file']))
    return groups

setattr(groups_for,'cache_clear',_legacy_groups_for.cache_clear)

def historical_entry(dev,href):
    path=urlsplit(href).path
    marker='/download/'+dev+'/'
    if marker not in path:return None
    rel=path.split(marker,1)[1].strip('/')
    return groups_for(dev).get(rel)

def render_history_media(soup,dev,href,metadata):
    entry=historical_entry(dev,href)
    wrap=soup.new_tag('span',attrs={'class':'ore-version-card-image ore-history-media','data-ore-ui':'','data-image-kind':'history'})
    assets=metadata.get('history_files',{})
    from .version_navigation import _safe_asset
    if entry is None:
        note=soup.new_tag('span',attrs={'class':'ore-history-note'});note.string='历史标识待核';wrap.append(note);return wrap
    for role,groupclass,imgclass in [('app_icons','ore-version-app-icons','ore-version-app-icon'),('wordmarks','ore-history-wordmarks','ore-version-card-logo')]:
        rows=[];seen=set()
        for a in entry[role]:
            asset=assets.get(a['file'].replace('_',' '),{})
            if not _safe_asset(asset) or asset['url'] in seen:continue
            seen.add(asset['url']);rows.append((a,asset))
        if not rows:continue
        group=soup.new_tag('span',attrs={'class':groupclass+(' ore-history-multiple' if len(rows)>1 else ''),'data-history-count':str(len(rows)),'style':'--history-count:'+str(len(rows))})
        for index,(a,asset) in enumerate(rows):
            item=soup.new_tag('span',attrs={'class':'ore-history-figure','style':'--history-index:'+str(index),'title':a['caption'],'data-wiki-source':asset.get('descriptionurl',''),'data-history-role':a['role'],'data-history-confidence':a['confidence']})
            item.append(soup.new_tag('img',src=asset['url'],alt=a['caption'],attrs={'class':imgclass,'width':str(asset['width']),'height':str(asset['height']),'loading':'lazy','decoding':'async'}))
            label=soup.new_tag('span',attrs={'class':'ore-history-caption'});label.string=a['caption'];item.append(label);group.append(item)
        wrap.append(group)
    if entry['unresolved_wordmarks']:
        note=soup.new_tag('span',attrs={'class':'ore-history-note'});note.string=f'另有 {entry["unresolved_wordmarks"]} 个版本的标题标识待核';wrap.append(note)
    if not entry['app_icons']:
        note=soup.new_tag('span',attrs={'class':'ore-history-note'});note.string='应用图标历史待核';wrap.append(note)
    elif entry['unresolved_icons']:
        note=soup.new_tag('span',attrs={'class':'ore-history-note'});note.string=f'另有 {entry["unresolved_icons"]} 个版本的应用图标待核';wrap.append(note)
    return wrap
