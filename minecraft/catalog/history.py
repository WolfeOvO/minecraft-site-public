"""Read version/download JSON arrays as explicit compiler inputs.

The adapter preserves the existing compiler observation boundary, not a second
on-disk history authority. Download Markdown is generated output only.
"""
from pathlib import Path
import json
import re
from copy import deepcopy

PLATFORMS=('java','android','ios','windows','edu_uwp','edu_win32')


def merge_fcl_history(payloads,history,*,in_place=False):
    if history.get('schema_version')!=1 or history.get('kind')!='historical-fcl-releases':
        raise ValueError('Versioned FCL history required')
    result=payloads if in_place else deepcopy(payloads)
    versions=result.setdefault('mcdwei.json',{}).setdefault('fcl',{}).setdefault('versions',[])
    by_url={row['github_url']:row for row in versions}
    for old in history['releases']:
        if not re.fullmatch(r'[0-9a-f]{64}',old.get('publication_sha256') or ''):
            raise ValueError('Unbound historical FCL release')
        current=by_url.get(old['github_url'])
        if current is None:
            current=deepcopy(old);versions.append(current);by_url[current['github_url']]=current
        else:
            known={row['download_url']:row for row in current.get('assets_files') or []}
            for asset in old.get('assets_files') or []:
                own=known.get(asset['download_url'])
                if own is None:
                    current.setdefault('assets_files',[]).append(deepcopy(asset))
                elif own.get('count_key') not in (None,asset.get('count_key')):
                    raise ValueError('Historical FCL count identity conflict')
                elif asset.get('count_key'):own['count_key']=asset['count_key']
    return result


def load_history(root,*,platforms=PLATFORMS):
    root=Path(root)
    registry=json.loads((root/'source-registry.json').read_text())['platform_sources']
    result=[];seen=set()
    for platform in platforms:
        if not re.fullmatch(r'[a-z][a-z0-9_]*',platform):raise ValueError('Unsafe history namespace')
        for obj in _version_documents(root,platform):
            result.extend(_source_observations(obj,platform,registry,seen))
    return result


def iter_history(root, *, platforms=PLATFORMS, spool):
    """Yield validated history with file inventory and route uniqueness on disk."""
    from .streaming import read_metadata, iter_array
    root=Path(root)
    registry=read_metadata(root/'source-registry.json',exclude=())['platform_sources']
    class Seen:
        def __contains__(self, key):
            return spool.contains('history-seen-routes',key)
        def add(self, key):
            spool.put('history-seen-routes',key,True)
    seen=Seen()
    for platform in platforms:
        if not re.fullmatch(r'[a-z][a-z0-9_]*',platform):
            raise ValueError('Unsafe history namespace')
        index_path=root/'versions'/(platform+'.json')
        header=read_metadata(index_path,exclude=('files','versions'))
        indexed=header.get('kind')=='version-download-index'
        if indexed:
            if header.get('schema_version')!=1 or header.get('platform')!=platform:
                raise ValueError('Invalid version source index')
            namespace='history-files:'+platform
            for ordinal,name in enumerate(iter_array(index_path,('files',))):
                if (not isinstance(name,str) or not name.startswith(platform+'/') or not name.endswith('.json')
                        or any(part in ('','..','.') for part in name.split('/')) or '\\' in name):
                    raise ValueError('Unsafe version source shard')
                spool.put(namespace,name,ordinal)
            present=0
            for path in (root/'versions'/platform).rglob('*.json'):
                name=path.relative_to(root/'versions').as_posix()
                if path.is_symlink() or not spool.contains(namespace,name):
                    raise ValueError('Unindexed version source shard')
                present+=1
            if present!=spool.count(namespace):
                raise ValueError('Missing version source shard')
            cursor=spool.connection.execute('SELECT key FROM records WHERE namespace=? '
                                            'ORDER BY CAST(body AS INTEGER)',(namespace,))
            paths=(root/'versions'/row[0] for row in cursor)
        else:
            paths=iter((index_path,))
        for path in paths:
            if any(parent.is_symlink() for parent in (path,*path.parents)):
                raise ValueError('Version source must not be a symlink')
            metadata=read_metadata(path,exclude=('versions',))
            count=0
            for version in iter_array(path,('versions',)):
                count+=1
                if indexed and (count!=1 or version.get('route')!='download/'+path.relative_to(root/'versions').as_posix()[:-5]+'/index.html'):
                    raise ValueError('Version source route differs from shard path')
                yield from _source_observations({**metadata,'versions':[version]},platform,registry,seen)
            if indexed and count!=1:
                raise ValueError('Version source shard must contain exactly one record')


def _version_documents(root,platform):
    index=json.loads((root/'versions'/(platform+'.json')).read_text())
    if index.get('kind')!='version-download-index':return [index]
    files=index.get('files')
    if (index.get('schema_version')!=1 or index.get('platform')!=platform
            or not isinstance(files,list) or not all(isinstance(n,str)for n in files)
            or len(set(files))!=len(files)):
        raise ValueError('Invalid version source index')
    documents=[]
    for name in files:
        if (not name.startswith(platform+'/') or not name.endswith('.json')
                or any(part in ('','..','.')for part in name.split('/')) or '\\'in name):
            raise ValueError('Unsafe version source shard')
        path=root/'versions'/name
        parents=[root/'versions',*(root/'versions'/Path(*Path(name).parts[:i])
                  for i in range(1,len(Path(name).parts)+1))]
        if any(p.is_symlink()for p in parents):
            raise ValueError('Version source must not be a symlink')
        document=json.loads(path.read_text())
        if (not isinstance(document.get('versions'),list) or len(document['versions'])!=1
                or document['versions'][0].get('route')!='download/'+name[:-5]+'/index.html'):
            raise ValueError('Version source route differs from shard path')
        documents.append(document)
    present={p.relative_to(root/'versions').as_posix()
             for p in (root/'versions'/platform).rglob('*.json')}
    if present!=set(files):raise ValueError('Unindexed version source shard')
    return documents


def _source_observations(obj,platform,registry,seen):
    result=[]
    if (obj.get('schema_version')!=1 or obj.get('kind')!='version-download-sources'
            or obj.get('platform')!=platform
            or not re.fullmatch(r'[0-9a-f]{40}',obj.get('publication_commit') or '')
            or not isinstance(obj.get('versions'),list)):
        raise ValueError('Invalid version download source contract')
    for version in obj['versions']:
        route=version['route'];raw=version.get('v');channel=version.get('channel')
        if (not route.startswith('download/'+platform+'/') or route in seen
                or '..' in route.split('/') or not route.endswith('/index.html')
                or not re.fullmatch(r'[0-9a-f]{64}',version.get('publication_sha256') or '')
                or not isinstance(raw,str) or not raw
                or channel not in ('release','beta','preview','snapshot','old','special','unknown')):
            raise ValueError('Invalid literal version or publication evidence')
        if not isinstance(version.get('offers'),list):raise ValueError('offers must be an array')
        channels=[]
        for offer in version['offers']:
            source=offer.get('source_id');presentation=offer.get('presentation') or {}
            if source not in registry or presentation.get('source_label')!=registry[source]['label']:
                raise ValueError('Offer source identity differs from registry')
            ancestors=presentation.get('ancestors');label=presentation.get('label');url=offer.get('url')
            if (not isinstance(ancestors,list) or not ancestors
                    or not all(isinstance(value,str)for value in ancestors)
                    or ancestors[0]!=presentation['source_label'] or not isinstance(label,str)
                    or not isinstance(url,str) or not url
                    or not re.fullmatch(r'[0-9a-f]{16}',offer.get('count_key') or '')):
                raise ValueError('Invalid offer or literal presentation evidence')
            channel_row={'source':presentation['source_label'],'href':url,
                'count_key':offer['count_key'],'ancestors':list(ancestors),'label':label}
            proof=offer.get('publication_evidence')
            if proof is not None:
                if (not isinstance(proof,dict) or proof.get('route')!=route
                        or not re.fullmatch(r'[0-9a-f]{40}',proof.get('commit')or '')
                        or not re.fullmatch(r'[0-9a-f]{64}',proof.get('sha256')or '')):
                    raise ValueError('Unbound additional offer evidence')
                channel_row['publication_evidence']=deepcopy(proof)
            channels.append(channel_row)
        seen.add(route)
        result.append({'route':route,'sha256':version['publication_sha256'],
            'raw_version':raw,'channel':channel,'channels':channels})
    return result


def load_compatibility(root,*,platforms=PLATFORMS):
    result={}
    for platform in platforms:
        obj=json.loads((Path(root)/'compatibility'/(platform+'.json')).read_text())
        if (obj.get('schema_version')!=1 or obj.get('kind')!='historical-route-fragments'
                or obj.get('platform')!=platform):raise ValueError('Invalid compatibility contract')
        for row in obj['pages']:
            if row['route'] in result:raise ValueError('Duplicate compatibility route')
            result[row['route']]=row
    aliases=Path(root)/'route-aliases.json'
    if aliases.is_file():
        from .route_aliases import checked_routes
        for row in checked_routes(json.loads(aliases.read_text())):
            if row['platform']not in platforms:continue
            if row['route']in result:raise ValueError('Duplicate compatibility alias')
            result[row['route']]=deepcopy(row['compatibility'])
    return {'schema_version':1,'routes':result}


def load_editorial(root):
    result={}
    from .editorial import render_editorial
    for path in sorted((Path(root)/'editorial').rglob('*.json')):
        row=json.loads(path.read_text())
        route=row['route']
        if route in result:raise ValueError('Duplicate editorial route')
        if not re.fullmatch(r'[0-9a-f]{64}',row.get('publication_sha256') or ''):
            raise ValueError('Unbound editorial evidence')
        render_editorial(row)
        result[route]=row
    return result
