"""Freeze route ownership, latest cards and search identities before rendering."""
from collections import defaultdict
from copy import deepcopy
from pathlib import PurePosixPath
from urllib.parse import urlsplit
import hashlib,re
from .compile import digest
from .migrate import raw_routes
from .views import CompiledReleaseView
from ..latest import select_published
from ..model import major_for,major_slug,version_slug,newest

PLATFORM_ROUTES={'java':'java/index.html','android':'android/index.html','ios':'ios/index.html',
    'windows':'windows/index.html','edu_uwp':'edu-uwp/index.html','edu_win32':'edu-win32/index.html',
    'stardew':'android/index.html'}


def ancillary_location(row):
    namespace=row['namespace'];owner=row['owner']
    if namespace=='server.json':return 'mc/server/'+str(owner[0])+'/index.html'
    if namespace=='resources.json':
        key=owner[0]
        if key in ('forge','neoforge'):
            mc=re.sub(r'[^0-9A-Za-z._-]','-',str(owner[1] or '其他'))
            return 'mc/resources/'+key+'/'+mc+'/index.html'
        return 'mc/resources/'+key+('/index.html' if key in ('fabric','quilt') else '/index.html')
    if namespace=='atomlib.json':
        return {'java':'mc/runtime/java/index.html','terraria':'game/tr/index.html',
                'rustedwarfare':'game/rw/index.html'}[owner[0]]
    if namespace in ('launchers.json','launchers_extra.json'):return 'mc/java/index.html'
    if namespace=='editorial-links.json':
        return 'mc/launchers/index.html' if owner[0]=='download' else 'mc/guide/'+owner[0]+'/index.html'
    if namespace=='mcdwei.json':
        if owner[0]=='tools':return 'mc/help/mcdownload/index.html'
        identity=str(owner[1]);name=urlsplit(identity).path.rsplit('/',1)[-1] if identity.startswith('http') else identity
        slug=re.sub(r'[^a-zA-Z0-9_-]+','-',name).strip('-')[:70] or 'release'
        return 'mc/launchers/fcl/'+slug+'-'+hashlib.sha256(identity.encode()).hexdigest()[:10]+'/index.html'
    raise ValueError('Ancillary control has no declared route: '+namespace)


def compile_contracts(documents,payloads):
    controls={};routes=defaultdict(list);latest={};search={}
    declared={**payloads.get('source-registry.json',{}).get('platform_sources',{}),
              **payloads.get('source-registry.json',{}).get('ancillary_sources',{})}
    for document in documents.values():declared.update(document['source_registry'])
    def add(route,row):
        if declared and row['source_id']not in declared:raise ValueError('Unregistered rendered reference source')
        ident=row['presentation_id'];prior=controls.get(ident)
        if prior is not None and prior!=row:raise ValueError('Conflicting control identity across projections')
        controls[ident]=deepcopy(row);routes[route].append(ident)
    index=payloads.get('latest_releases.json') or {}
    for platform,document in documents.items():
        site='svdl' if platform=='stardew' else 'mc'
        view=CompiledReleaseView(platform,document['versions']);by_id={v['version_id']:v for v in document['versions']}
        raw=raw_routes(document);path_by_id={v['version_id']:path for path,v in raw.items()}
        for path,version in raw.items():
            detail=view.detail(version)
            if not (detail.get('meta') or {}).get('wiki_only'):
                for row in detail.get('presentation',{}).get('entries',[]):add(site+'/'+path,row)
            for row in detail.get('catalog_metadata_controls') or []:
                if row.get('catalog_visible'):add(site+'/'+path,row)
            alias=(version.get('meta') or {}).get('renamed_from')
            if alias and alias!=version['v']:
                former='download/'+platform+'/'+major_slug(major_for(platform,alias))+'/'+version_slug(alias)+'/index.html'
                if former not in raw:
                    for ident in routes.get(site+'/'+path,[]):routes[site+'/'+former].append(ident)
            overlay=version.get('catalog_view') or {}
            if overlay.get('group_id'):
                representative=view.by_name.get(overlay.get('representative'))
                if representative is None:raise ValueError('Search representative missing')
                search[path]={'identity_id':overlay['group_id'],'canonical_location':path_by_id[representative['version_id']].removesuffix('index.html'),
                    'aliases':[by_id[ident]['v'] for ident in overlay['member_ids']]}
        # Major-page file-info references can themselves target packages. They
        # are explicit noncounted projections, not unowned renderer fallbacks.
        from ..pages import presentation_majors
        for major,versions in presentation_majors(platform,view.listings(document['versions'])).items():
            route=site+'/download/'+platform+'/'+major_slug(major)+'/index.html'
            for version in versions:
                reference=version.get('catalog_detail_reference')
                if reference and not (version.get('meta')or {}).get('wiki_only'):add(route,reference)
        latest[platform]={}
        for branch,release in (('release',True),('development',False)):
            if platform in ('java','android','ios','windows'):
                selected=select_published(document['versions'],platform,release,index)
            else:
                selected=newest(document['versions'],release,platform=='stardew')
            if selected is None:latest[platform][branch]=None;continue
            selected=deepcopy(view.detail(selected));selected['catalog_latest_projection']=True
            latest[platform][branch]=selected
            reference=selected.get('catalog_detail_reference')
            if reference and not (selected.get('meta')or {}).get('wiki_only'):
                add(site+'/'+PLATFORM_ROUTES[platform],reference)
            if not (selected.get('meta') or {}).get('wiki_only'):
                for row in selected.get('presentation',{}).get('entries',[]):
                    add(site+'/'+PLATFORM_ROUTES[platform],row)
    for row in payloads.get('ancillary-catalog.json',{}).get('controls',[]):
        if row.get('catalog_visible') is False:continue
        if row['namespace']=='mcdwei-metadata':continue  # Bound through its exact version above.
        add(ancillary_location(row),row)
    return {'render-contract.json':{'schema_version':1,'controls':controls,'routes':dict(sorted(routes.items()))},
            'latest-projections.json':latest,'search-projections.json':{'schema_version':1,'routes':search}}
