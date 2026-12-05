"""Compile source-local references for all non-platform JSON download lists.

The payload stays structured JSON. Its namespace and JSON pointer are retained;
no page HTML is used to synthesize these records.
"""
from copy import deepcopy
from .compile import digest,url_status,semantic
from ..counter import key_for

DOWNLOAD_KEYS=frozenset(('url','download','download_url','browser_download_url','direct_url','share_url'))


def inventory_payloads(payloads):
    records=[]
    def emit(value,namespace,path,source,url,owner):
        records.append({'offer_id':'payload-offer:'+digest([namespace,owner,source,url,
                            value.get('arch') or value.get('architecture') or '',value.get('variant') or '']),
            'namespace':namespace,'json_pointer':path,'source_id':source,
            'url':url,'status':url_status(url),'count_key':key_for(url),
            'scope':value.get('scope') or 'source_declared',
            'arch':value.get('arch') or value.get('architecture') or '',
            'variant':value.get('variant') or '',
            'evidence_ref':'payload:'+digest(semantic(value))})
    def visit(value,namespace,path,source,owner):
        if isinstance(value,list):
            for i,item in enumerate(value):visit(item,namespace,path+'/'+str(i),source,owner)
        elif isinstance(value,dict):
            if isinstance(value.get('source'),str):source=value['source']
            identity=[value.get(k) for k in ('v','version','mcversion','name','abbr','title','key')]
            if any(x is not None for x in identity):owner=owner+[identity]
            for key,item in value.items():
                pointer=path+'/'+key.replace('~','~0').replace('/','~1')
                if key in DOWNLOAD_KEYS and isinstance(item,str) and item:
                    emit(value,namespace,pointer,source,item,owner+[key])
                if key=='all_builds' and isinstance(item,dict):
                    for provider,builds in item.items():
                        for i,(label,url) in enumerate(builds):
                            emit({'variant':label},namespace,pointer+'/'+provider+'/'+str(i)+'/1',
                                 provider,url,owner+['all_builds',provider,label])
                else:visit(item,namespace,pointer,source,owner+[key])
    # Only download-owning namespaces participate; Wiki/metadata hyperlinks are
    # not inflated into independent package sources.
    for name in ('server.json','resources.json','atomlib.json','launchers.json',
                 'launchers_extra.json','mcdwei.json'):
        if name in payloads:visit(payloads[name],name,'',name.removesuffix('.json'),[])
    return sorted(records,key=lambda r:r['offer_id'])


def compile_payloads(payloads,registry,policy,*,in_place=False):
    """Normalize download-owning namespaces before their renderers run.

    Keep literal payload fields as provenance, but renderers consume only the
    compiled control. Metadata hyperlinks are not package download records.
    """
    from .delivery import compile_options
    result=payloads if in_place else deepcopy(payloads);controls=[]
    def attach(node,field,namespace,owner,source,label=None,*,counted=True):
        if source not in registry:
            raise ValueError('Unregistered ancillary source: '+source)
        url=node.get(field) or ''
        if not isinstance(url,str):raise ValueError('Download target must be a literal string')
        ident='payload-offer:'+digest([namespace,owner,source,
                node.get('source_record_id') or url,node.get('arch') or '',node.get('variant') or ''])
        status=url_status(url)
        if node.get('catalog_status') in ('withdrawn','unresolved'):
            if not node.get('catalog_policy'):raise ValueError('Explicit exclusion policy required')
            status=node['catalog_status']
        control={'presentation_id':'presentation:'+digest([ident]),'source_id':source,
            'offer_ids':[ident],'href':url,'count_key':node.get('count_key') or key_for(url),
            'label':str(label or node.get('variant') or node.get('version') or '下载'),
            'kind':node.get('kind') or 'source_entry','scope':node.get('scope') or 'source_declared',
            'arch':node.get('arch') or '', 'variant':node.get('variant') or '',
            'path':[registry[source]['label']], 'catalog_status':status,'catalog_visible':status=='eligible',
            'evidence_refs':['payload:'+digest(semantic(node))],
            'delivery_options':compile_options(url,policy) if counted else [],'namespace':namespace,'owner':owner}
        control['counted']=counted
        node['catalog_control']=control
        controls.append(deepcopy(control))
    for key,core in (result.get('server.json',{}).get('cores') or {}).items():
        for version in core.get('versions') or []:
            owner=[key,version['v'],version.get('channel') or 'release']
            for offer in version.get('offers') or []:
                attach(offer,'url','server.json',owner,offer.get('source') or '',offer.get('variant') or '下载')
            builds=[]
            for source,items in (version.get('all_builds') or {}).items():
                for label,url in items:
                    node={'url':url,'variant':label}
                    attach(node,'url','server.json',owner+['all_builds',label],source,label,counted=False)
                    builds.append(node)
            version['catalog_all_builds']=builds
    for row in controls:
        if row['namespace']=='server.json' and row['owner'][0]=='vanilla':
            row.update(catalog_visible=False,catalog_status='represented_in_java_catalog')
    for version in (result.get('server.json',{}).get('cores',{}).get('vanilla',{}).get('versions') or []):
        for offer in version.get('offers') or []:
            offer['catalog_control'].update(catalog_visible=False,catalog_status='represented_in_java_catalog')
        for node in version.get('catalog_all_builds') or []:
            node['catalog_control'].update(catalog_visible=False,catalog_status='represented_in_java_catalog')
    resources=result.get('resources.json') or {}
    for key,source in (('forge','bmclapi'),('neoforge','bmclapi'),('optifine','bmclapi'),
                       ('liteloader','bmclapi'),('iris','github')):
        for node in resources.get(key) or []:
            attach(node,'url','resources.json',[key,node.get('mcversion'),node.get('version'),
                   node.get('build'),node.get('filename') or node.get('file')],source)
    for key in ('fabric','quilt'):
        for kind in ('loader','installer'):
            for node in (resources.get(key) or {}).get(kind) or []:
                attach(node,'url','resources.json',[key,kind,node.get('version')],key)
    for key,library in (result.get('atomlib.json',{}).get('libraries') or {}).items():
        for group in library.get('groups') or library.get('products') or []:
            for node in group.get('files') or []:
                attach(node,'url','atomlib.json',[key,group.get('key') or group.get('label'),node.get('path') or node.get('name')],
                       'nullatom','原站页',counted=False)
    for name in ('launchers.json','launchers_extra.json'):
        for device,items in (result.get(name,{}).get('data') or {}).items():
            for node in items:
                if node.get('download'):
                    attach(node,'download',name,[device,node.get('abbr') or node.get('title')],
                           'mcisee' if name=='launchers.json' else 'editorial_launcher')
                backups=[]
                for url in node.get('cloud_urls') or []:
                    if not isinstance(url,str):raise ValueError('Launcher backup target must be literal')
                    backup={'url':url}
                    attach(backup,'url',name,[device,node.get('abbr') or node.get('title'),'backup',url],
                           'mcisee' if name=='launchers.json' else 'editorial_launcher','作者公开渠道',counted=False)
                    backups.append(backup)
                node['catalog_cloud_downloads']=backups
    from ..launchers import _merge
    result['launchers-effective.json']={'data':_merge(
        result.get('launchers.json',{}).get('data') or {},
        result.get('launchers_extra.json',{}).get('data') or {},
        policy=result.get('launchers_policy.json') or {})}
    active=set()
    for items in result['launchers-effective.json']['data'].values():
        for node in items:
            if node.get('catalog_control'):active.add(node['catalog_control']['presentation_id'])
            active.update(row['catalog_control']['presentation_id'] for row in node.get('catalog_cloud_downloads') or [])
    for row in controls:
        if row['namespace'] in ('launchers.json','launchers_extra.json') and row['presentation_id'] not in active:
            row.update(catalog_visible=False,catalog_status='launcher_policy_or_duplicate_exclusion')
    snapshot=result.get('mcdwei.json') or {}
    for release in (snapshot.get('fcl') or {}).get('versions') or []:
        for node in release.get('assets_files') or []:
            attach(node,'download_url','mcdwei.json',['fcl',release.get('github_url') or release.get('name'),node.get('name')],
                   'mcdwei',node.get('name'))
    # Axolotl releases are a second launcher surface of the same upstream
    # snapshot; every asset keeps its own control and original API URL.
    for release in (snapshot.get('axolotl') or {}).get('versions') or []:
        for node in release.get('assets_files') or []:
            attach(node,'download_url','mcdwei.json',['axolotl',release.get('github_url') or release.get('name'),node.get('name')],
                   'mcdwei',node.get('name'))
    for tool in (snapshot.get('static') or {}).get('tools') or []:
        for node in tool.get('downloads') or []:
            attach(node,'url','mcdwei.json',['tools',tool.get('name'),node.get('arch')],'mcdwei',node.get('arch'),counted=False)
    result['ancillary-catalog.json']={'schema_version':1,'kind':'ancillary-download-controls',
        'source_registry':deepcopy(registry),'controls':sorted(controls,key=lambda r:r['presentation_id'])}
    return result
