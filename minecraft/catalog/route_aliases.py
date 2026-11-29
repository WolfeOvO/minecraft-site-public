"""Explicit, evidenced route aliases reuse a current sealed JSON owner."""
from copy import deepcopy
from pathlib import PurePosixPath
import re


def checked_routes(document):
    if document.get('schema_version')!=1 or not isinstance(document.get('routes'),list):
        raise ValueError('Versioned route aliases required')
    seen=set()
    for row in document['routes']:
        platform=row.get('platform');route=row.get('route');target=row.get('target')
        if not isinstance(platform,str)or not re.fullmatch(r'[a-z][a-z0-9_]*',platform):
            raise ValueError('Invalid alias platform')
        for value in (route,target):
            if (not isinstance(value,str)or not value.startswith('download/'+platform+'/')
                    or not value.endswith('/index.html')or str(PurePosixPath(value))!=value
                    or '..'in value.split('/')or '\\'in value):
                raise ValueError('Unsafe route alias')
        if route==target or route in seen:
            raise ValueError('Duplicate or self-owned alias')
        if (not re.fullmatch(r'[0-9a-f]{40}',row.get('publication_commit')or '')
                or not re.fullmatch(r'[0-9a-f]{64}',row.get('publication_sha256')or '')
                or row.get('compatibility',{}).get('route')!=route
                or row.get('compatibility',{}).get('sha256')!=row['publication_sha256']
                or not isinstance(row.get('search_aliases'),list)
                or not all(isinstance(s,str)and s for s in row['search_aliases'])):
            raise ValueError('Unbound alias evidence')
        seen.add(route)
    return document['routes']


def alias_pages(platform,pages,document):
    result=list(pages);by_path=dict(result)
    for row in checked_routes(document):
        if row['platform']!=platform:continue
        source=row['target'].removesuffix('/index.html')+'.md'
        target=row['route'].removesuffix('/index.html')+'.md'
        if source not in by_path:raise ValueError('Alias target is absent from this generation')
        if target in by_path:
            if by_path[target]!=by_path[source]:raise ValueError('Alias collides with another generated page')
            continue
        result.append((target,by_path[source]));by_path[target]=by_path[source]
    return result


def compile_aliases(document,documents,payloads,*,in_place=False):
    from .migrate import raw_routes
    result=payloads if in_place else deepcopy(payloads);routes=result['render-contract.json']['routes']
    search=result['search-projections.json']['routes']
    for row in checked_routes(document):
        platform=row['platform'];route=row['route'];target=row['target']
        if platform not in documents:continue
        owners=raw_routes(documents[platform])
        if target not in owners or route in owners:
            raise ValueError('Alias needs exactly one current JSON owner')
        site='svdl'if platform=='stardew'else 'mc'
        source=site+'/'+target;location=site+'/'+route
        expected=routes.get(source,[])
        if location in routes and routes[location]!=expected:
            raise ValueError('Alias control route already owned')
        routes[location]=deepcopy(expected)
        own=owners[target]
        search[route]={'identity_id':own['version_id'],
                       'canonical_location':target.removesuffix('index.html'),
                       'aliases':list(row['search_aliases'])}
    result['route-aliases.json']=deepcopy(document)
    return result
