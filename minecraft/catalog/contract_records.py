"""Freeze route/control/latest/search projections through private disk indices."""
from copy import deepcopy
from typing import Any
import json

from .compile import version_identity
from .contracts import PLATFORM_ROUTES, ancillary_location
from .views import CompiledReleaseView
from ..latest import select_published
from ..model import major_for, major_slug, version_slug, version_tuple


def spool_detail(spool, platform, original):
    ids=(original.get('catalog_view') or {}).get('member_ids') or []
    if not ids:return original
    members=[];size=0
    for ident in ids:
        value=spool.get('platform:'+platform,ident)
        size+=len(spool.encode(value).encode('utf-8'))
        if size>32*1024**2:raise ValueError('Release detail exceeds working-set budget')
        members.append(value)
    return CompiledReleaseView(platform,members,detached=False).detail(original)


def prepare_contracts(platforms,spool,*,index,declared,aliases=None):
    from .projections import prepare_listings
    db=spool.connection
    db.execute('CREATE TABLE IF NOT EXISTS contract_route_controls '
               '(route TEXT, ordinal INTEGER, id TEXT, PRIMARY KEY(route,ordinal)) WITHOUT ROWID')
    def add(route,row):
        if declared and row['source_id'] not in declared:
            raise ValueError('Unregistered rendered reference source')
        ident=row['presentation_id']
        if spool.contains('contract-controls',ident):
            if spool.get('contract-controls',ident)!=row:
                raise ValueError('Conflicting control identity across projections')
        else:spool.put('contract-controls',ident,row)
        ordinal=db.execute('SELECT COUNT(*) FROM contract_route_controls WHERE route=?',(route,)).fetchone()[0]
        db.execute('INSERT INTO contract_route_controls VALUES (?,?,?)',(route,ordinal,ident))
    for platform in platforms:
        namespace='platform:'+platform
        site='svdl' if platform=='stardew' else 'mc'
        listing_exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='display_listing'").fetchone()
        if not listing_exists or not db.execute('SELECT 1 FROM display_candidates WHERE platform=? LIMIT 1',(platform,)).fetchone():
            prepare_listings(platform,spool)
        for route,raw in db.execute('SELECT route,raw FROM compile_routes WHERE platform=? ORDER BY route',(platform,)):
            original=spool.get(namespace,version_identity(platform,{'v':raw}))
            detail=spool_detail(spool,platform,original)
            if not (detail.get('meta') or {}).get('wiki_only'):
                for row in detail.get('presentation',{}).get('entries',[]):add(site+'/'+route,row)
            for row in detail.get('catalog_metadata_controls') or []:
                if row.get('catalog_visible'):add(site+'/'+route,row)
            alias=(original.get('meta') or {}).get('renamed_from')
            if alias and alias!=raw:
                former='download/'+platform+'/'+major_slug(major_for(platform,alias))+'/'+version_slug(alias)+'/index.html'
                if not db.execute('SELECT 1 FROM compile_routes WHERE platform=? AND route=?',(platform,former)).fetchone():
                    for ident, in db.execute('SELECT id FROM contract_route_controls WHERE route=? ORDER BY ordinal',(site+'/'+route,)):
                        add(site+'/'+former,spool.get('contract-controls',ident))
            overlay=original.get('catalog_view') or {}
            if overlay.get('group_id'):
                representative=overlay.get('representative')
                target=db.execute('SELECT route FROM compile_routes WHERE platform=? AND raw=?',(platform,representative)).fetchone()
                if target is None:raise ValueError('Search representative missing')
                spool.put('search-projections',route,{'identity_id':overlay['group_id'],
                    'canonical_location':target[0].removesuffix('index.html'),
                    'aliases':[spool.get(namespace,ident)['v'] for ident in overlay['member_ids']]})
        # Contract arrays preserve the legacy canonical-record enumeration,
        # independently of the UI's display sort. Both are ordered contracts.
        db.execute('CREATE TEMP TABLE contract_seen_groups (id TEXT PRIMARY KEY) WITHOUT ROWID')
        def major_details():
            for _,original in spool.iter_items(namespace):
                overlay=original.get('catalog_view') or {}
                group=overlay.get('group_id')
                if group:
                    if db.execute('SELECT 1 FROM contract_seen_groups WHERE id=?',(group,)).fetchone():continue
                    db.execute('INSERT INTO contract_seen_groups VALUES (?)',(group,))
                    owner=db.execute('SELECT owner FROM display_candidates WHERE platform=? AND raw=?',
                                     (platform,overlay.get('representative'))).fetchone()
                    selected=spool.get(namespace,owner[0]) if owner else original
                    detail=spool_detail(spool,platform,selected)
                else:detail=original
                name=(detail.get('meta') or {}).get('display_name') or detail['v']
                if platform=='java':
                    from ..java_versions import display_major
                    major=display_major({**detail,'v':name})
                else:major=major_for(platform,name)
                yield major,detail
        for major,detail in major_details():
            reference=detail.get('catalog_detail_reference')
            if reference and not (detail.get('meta') or {}).get('wiki_only'):
                add(site+'/download/'+platform+'/'+major_slug(major)+'/index.html',reference)
        db.execute('DROP TABLE contract_seen_groups')
        latest={}
        for branch,release in (('release',True),('development',False)):
            if platform in ('java','android','ios','windows'):
                evidence=((index.get('devices') or {}).get(platform) or {}).get(branch) or {}
                def candidates():
                    for raw in evidence.get('keys') or []:
                        ident=version_identity(platform,{'v':raw})
                        if spool.contains(namespace,ident):yield spool.get(namespace,ident)
                selected=select_published(candidates(),platform,release,index)
            else:
                selected=None;best: Any=None
                for _,row in spool.iter_items(namespace):
                    if row.get('channel') not in (('release',) if release else ('beta','preview','snapshot')):
                        continue
                    if (row.get('meta') or {}).get('wiki_only'):continue
                    key=(-int((row.get('meta') or {}).get('idx',0)) if platform=='stardew'
                         else (version_tuple(row['v']),row.get('released') or ''))
                    if best is None or key>best:selected,best=row,key
            if selected is None:latest[branch]=None;continue
            selected=deepcopy(spool_detail(spool,platform,selected))
            selected['catalog_latest_projection']=True
            latest[branch]=selected
            reference=selected.get('catalog_detail_reference')
            if reference and not (selected.get('meta') or {}).get('wiki_only'):
                add(site+'/'+PLATFORM_ROUTES[platform],reference)
            if not (selected.get('meta') or {}).get('wiki_only'):
                for row in selected.get('presentation',{}).get('entries',[]):
                    add(site+'/'+PLATFORM_ROUTES[platform],row)
        spool.put('latest-projections',platform,latest)
    ancillary='ancillary-observations' if spool.count('ancillary-observations') else 'ancillary-controls'
    for _,row in spool.iter_items(ancillary):
        if row.get('catalog_visible') is False or row['namespace']=='mcdwei-metadata':continue
        add(ancillary_location(row),row)
    for route, in db.execute('SELECT DISTINCT route FROM contract_route_controls ORDER BY route'):
        values=[];size=2
        for ident, in db.execute('SELECT id FROM contract_route_controls WHERE route=? ORDER BY ordinal',(route,)):
            size+=len(ident)+4
            if size>2*1024**2:raise ValueError('Route control index exceeds byte budget')
            values.append(ident)
        spool.put('contract-routes',route,values)
    if aliases is not None:
        from .route_aliases import checked_routes
        for row in checked_routes(aliases):
            platform=row['platform']
            if platform not in platforms:continue
            target=db.execute('SELECT raw FROM compile_routes WHERE platform=? AND route=?',
                              (platform,row['target'])).fetchone()
            if target is None or db.execute('SELECT 1 FROM compile_routes WHERE platform=? AND route=?',
                                           (platform,row['route'])).fetchone():
                raise ValueError('Alias needs exactly one current JSON owner')
            site='svdl' if platform=='stardew' else 'mc'
            source,location=site+'/'+row['target'],site+'/'+row['route']
            expected=spool.get('contract-routes',source) if spool.contains('contract-routes',source) else []
            if spool.contains('contract-routes',location):
                if spool.get('contract-routes',location)!=expected:
                    raise ValueError('Alias control route already owned')
            else:spool.put('contract-routes',location,expected)
            value={'identity_id':version_identity(platform,{'v':target[0]}),
                   'canonical_location':row['target'].removesuffix('index.html'),
                   'aliases':row['search_aliases']}
            if spool.contains('search-projections',row['route']):
                spool.replace('search-projections',row['route'],value)
            else:spool.put('search-projections',row['route'],value)
    return {'success':True,'controls':spool.count('contract-controls'),'routes':spool.count('contract-routes')}
