"""Record-at-a-time source compilation backed by a private SQLite spool.

This module never returns a platform document. The legacy pure record functions
remain the semantic authority; cross-record ownership is indexed on disk before
any mutation. Publishing and page emission are separate consumers.
"""
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import re

from .compile import compile_document, version_identity
from .delivery import attach_options, load_policy
from .directory_records import MetadataEntries, prepare_directories
from .facts import attach_facts
from .metadata_controls import attach_metadata_controls, compile_detail_reference
from .presentation import plan_version,clear_wiki_only
from .streaming import iter_array, iter_object, read_metadata
from .targets import resolve_targets
from .views import merge_member_presentation


class SpoolMapping(Mapping):
    """Exact-key point lookup; iteration is a SQLite cursor, not a loaded dict."""
    def __init__(self, spool, namespace):
        self.spool = spool
        self.namespace = namespace

    def __getitem__(self, key):
        return self.spool.get(self.namespace, key)

    def __iter__(self):
        for key, _ in self.spool.iter_encoded(self.namespace):
            yield key

    def __len__(self):
        return self.spool.count(self.namespace)


def _small(path, default, *, budget=2 * 1024**2):
    if not path.is_file():
        return default
    if path.is_symlink() or path.stat().st_size > budget:
        raise ValueError('Unbounded or symlinked compiler configuration: ' + path.name)
    return json.loads(path.read_text(encoding='utf-8'))


def _raw_namespace(platform):
    return 'source-versions:' + platform


def _put_names(spool, platform, row, ordinal):
    spool.put(_raw_namespace(platform), row['v'], row)
    spool.connection.execute('INSERT INTO compile_order VALUES (?,?,?)',
                             (platform, row['v'], ordinal))


def _source_rows(spool, platform):
    cursor = spool.connection.execute('SELECT key FROM compile_order WHERE platform=? ORDER BY ordinal',
                                      (platform,))
    for key, in cursor:
        yield spool.get(_raw_namespace(platform), key)


def _add_placeholders(platform, data, spool, ordinal):
    from ..model import major_of
    from urllib.parse import quote
    namespace=_raw_namespace(platform)
    if platform in ('android','windows'):
        builds=_small(data/'wiki_dev.json',{}).get('builds') or {}
        folded='folded-build:'+platform
        for row in _source_rows(spool,platform):
            for raw in (row.get('meta') or {}).get('merged_builds') or []:
                if not spool.contains(folded,raw):spool.put(folded,raw,True)
        for raw,info in builds.items():
            if spool.contains(namespace,raw) or spool.contains(folded,raw):continue
            info=info or {}
            row={'v':raw,'device':platform,'channel':'beta','channels':['beta'],
                 'released':'','notes':'','meta':{'wiki_only':True,'wiki_parent':info.get('parent',''),
                    'wiki_page':'https://zh.minecraft.wiki/w/'+quote(str(info['page']).replace(' ','_')) if info.get('page') else ''},
                 'sources':[],'offers':[],'major':major_of(raw),'size':None,'offer_count':0,'providers':[]}
            _put_names(spool,platform,row,ordinal);ordinal+=1
    elif platform=='ios':
        dates=_small(data/'wiki_record_dates.json',{}).get('dates') or {}
        for raw,info in dates.items():
            if not isinstance(info,dict) or not info.get('ios'):continue
            if spool.contains(namespace,raw) or spool.connection.execute(
                    'SELECT 1 FROM records WHERE namespace=? AND substr(key,1,?)=? LIMIT 1',
                    (namespace,len(raw)+1,raw+'.')).fetchone():continue
            row={'v':raw,'device':platform,'channel':'release','channels':['release'],
                 'released':info['ios'],'notes':'','meta':{'wiki_only':True,
                    'wiki_page':'https://zh.minecraft.wiki/w/'+quote('基岩版'+raw)},
                 'sources':[],'offers':[],'major':major_of(raw),'size':None,'offer_count':0,'providers':[]}
            _put_names(spool,platform,row,ordinal);ordinal+=1
    return ordinal


def _mcdwei_metadata(platform, data, spool):
    source_platform={'android':'mcbe','windows':'mcpc'}.get(platform)
    path=data/'mcdwei.json'
    if not source_platform or not path.is_file():return
    from ..mcdwei import attach_metadata
    namespace=_raw_namespace(platform)
    aliases='source-alias:'+platform
    for version in _source_rows(spool,platform):
        for field in ('aliases','merged_builds'):
            for name in (version.get('meta') or {}).get(field,[]):
                if not spool.contains(aliases,name):spool.put(aliases,name,version['v'])
    details='mcdwei-details'
    if not spool.count(details):
        for key,value in iter_object(path,('details',)):spool.put(details,key,value)
    catalog_namespace='mcdwei-catalog:'+source_platform
    catalog_pointer=('catalogs',source_platform)
    header=read_metadata(path,catalog_pointer,exclude=('data',))
    spool.put(catalog_namespace,'header',header)
    for item in iter_array(path,catalog_pointer+('data','versions')):
        raw=item['version']
        owner=raw if spool.contains(namespace,raw) else (
            spool.get(aliases,raw) if spool.contains(aliases,raw) else None)
        if owner is None:continue
        version=spool.get(namespace,owner)
        snapshot={'catalogs':{source_platform:{**header,'data':{'versions':[item]}}},
                  'details':SpoolMapping(spool,details)}
        attach_metadata({'device':platform,'versions':[version]},snapshot)
        spool.replace(namespace,owner,version)


def _routes(spool, platform):
    from ..model import major_for, major_slug, version_slug
    db = spool.connection
    db.execute('DELETE FROM compile_routes WHERE platform=?', (platform,))
    for row in _source_rows(spool, platform):
        raw = row['v']
        db.execute('INSERT INTO compile_slugs VALUES (?,?,?,?,?)',
                   (platform, version_slug(raw), raw,
                    int(not bool(re.fullmatch(r'[0-9A-Za-z._+-]+', raw))), len(raw)))
    for base, in db.execute('SELECT DISTINCT base FROM compile_slugs WHERE platform=? ORDER BY base',
                            (platform,)):
        for ordinal, (raw,) in enumerate(db.execute('SELECT raw FROM compile_slugs WHERE platform=? '
                                                   'AND base=? ORDER BY special,chars,raw', (platform, base))):
            slug = base if not ordinal else base + '--raw-' + hashlib.sha256(raw.encode()).hexdigest()[:10]
            route = 'download/' + platform + '/' + major_slug(major_for(platform, raw)) + '/' + slug + '/index.html'
            db.execute('INSERT INTO compile_routes VALUES (?,?,?)', (platform, route, raw))
    db.execute('DELETE FROM compile_slugs WHERE platform=?', (platform,))


def _raw_attachments(spool, platform):
    if platform != 'android':
        return
    from ..raw_source_attachment import _records
    from ..release_identity import _ordinary
    db = spool.connection
    namespace = _raw_namespace(platform)
    plans = 'raw-attachment-plans:' + platform
    for donor in _source_rows(spool, platform):
        if donor.get('device') != platform or not _ordinary(donor):
            continue
        for source, raw, offers, records in _records(donor):
            if raw == donor['v'] or not spool.contains(namespace, raw):
                continue
            target = spool.get(namespace, raw)
            if (target.get('device') != platform or not _ordinary(target)
                    or target.get('channel') not in ('release', 'beta', 'preview')
                    or target.get('channel') != donor.get('channel')):
                continue
            plan = {'target': raw, 'donor': donor['v'], 'source': source, 'offers': offers,
                    'records': records, 'directory_urls': (donor.get('meta') or {}).get('mcapks', {}).get('directory_urls') or []}
            key = str(spool.count(plans)).zfill(12)
            spool.put(plans, key, plan)
            db.execute('INSERT INTO compile_donors VALUES (?,?,?,?)', (platform, raw, source, donor['v']))
    for _, plan in spool.iter_items(plans):
        raw, source = plan['target'], plan['source']
        if db.execute('SELECT COUNT(DISTINCT donor) FROM compile_donors WHERE platform=? AND raw=? AND source=?',
                      (platform, raw, source)).fetchone()[0] != 1:
            continue
        target = spool.get(namespace, raw)
        encode = lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False)
        existing = {encode(o) for o in target.get('offers') or []}
        for offer in plan['offers']:
            if encode(offer) not in existing:
                target.setdefault('offers', []).append(deepcopy(offer))
                existing.add(encode(offer))
        meta = target.setdefault('meta', {})
        if source == 'mcapks':
            own = meta.setdefault('mcapks', {})
            for record in plan['records']:
                if record not in own.setdefault('records', []):
                    own['records'].append(deepcopy(record))
            for url in plan['directory_urls']:
                if url not in own.setdefault('directory_urls', []):
                    own['directory_urls'].append(url)
        else:
            meta.setdefault('mcarc', {}).setdefault('raw', raw)
        target['sources'] = sorted(set(target.get('sources') or []) | {source})
        target['providers'] = sorted({o.get('provider') or '' for o in target['offers']})
        target['offer_count'] = len(target['offers'])
        witness = {'source': source, 'raw_version': raw, 'record_owner': plan['donor'],
                   'kind': 'literal_source_raw_attachment', 'binary_equivalence': False}
        if witness not in meta.setdefault('raw_source_attachments', []):
            meta['raw_source_attachments'].append(witness)
        spool.replace(namespace, raw, target)


def _wolfe_mirrors(platform, data, spool):
    if platform != 'android' or not (data/'wolfe_mirrors.json').is_file():
        return
    from urllib.parse import urlsplit
    from ..wolfe_mirror import offer
    path=data/'wolfe_mirrors.json'
    header=read_metadata(path,exclude=('items',))
    namespace=_raw_namespace(platform)
    db=spool.connection
    db.executescript('''
        CREATE TABLE compile_mcarc_sources (url TEXT, arch TEXT, raw TEXT, owner TEXT);
        CREATE INDEX compile_mcarc_urls ON compile_mcarc_sources(url,arch,raw);
        CREATE TABLE compile_mirrors (id TEXT PRIMARY KEY) WITHOUT ROWID;
    ''')
    for version in _source_rows(spool,platform):
        for original in version.get('offers') or []:
            if original.get('source')=='mcarc' and original.get('url'):
                raw=((original.get('source_identity') or {}).get('raw_version')
                     or ((version.get('meta') or {}).get('mcarc') or {}).get('raw'))
                db.execute('INSERT INTO compile_mcarc_sources VALUES (?,?,?,?)',
                           (original['url'],original.get('arch'),raw,version['v']))
    count=0
    for row in iter_array(path,('items',)):
        if db.execute('SELECT 1 FROM compile_mirrors WHERE id=?',(row['source_id'],)).fetchone():
            raise ValueError('Wolfe verified mirror scope is inconsistent')
        db.execute('INSERT INTO compile_mirrors VALUES (?)',(row['source_id'],))
        direct,share=urlsplit(row['direct_url']),urlsplit(row['share_url'])
        if (direct.scheme!='https' or direct.netloc!='pan.cdn.ad' or not direct.path.startswith('/f/')
                or direct.query or share.scheme!='https' or share.netloc!='pan.cdn.ad'
                or not share.path.startswith('/s/') or not row.get('owner_version')
                or not row.get('sha256') or not row.get('size')):
            raise ValueError('Wolfe mirror has an invalid public identity')
        if not spool.contains(namespace,row['owner_version']):
            raise ValueError('Verified Wolfe owner is absent: '+row['owner_version'])
        targets='mirror-targets:'+str(count)
        spool.put(targets,row['owner_version'],True)
        binding=row.get('source_binding') or {}
        if (binding.get('platform')==platform and binding.get('source')=='mcarc'
                and binding.get('raw_version')==row['raw_version'] and binding.get('arch')==row['arch']):
            for url in binding.get('urls') or []:
                for owner, in db.execute('SELECT owner FROM compile_mcarc_sources WHERE url=? AND arch=? AND raw=?',
                                         (url,row['arch'],row['raw_version'])):
                    if not spool.contains(targets,owner):spool.put(targets,owner,True)
        for owner,_ in spool.iter_items(targets):
            version=spool.get(namespace,owner)
            offers=version.setdefault('offers',[])
            prior=[o for o in offers if (o.get('wolfe') or {}).get('source_id')==row['source_id']]
            expected=offer(row)
            if prior:
                if prior!=[expected]:raise ValueError('Conflicting Wolfe mirror identity')
                continue
            offers.append(expected)
            if 'wolfe' not in version.setdefault('sources',[]):version['sources'].append('wolfe')
            version['offer_count']=len(offers)
            if '香港节点' not in version.setdefault('providers',[]):version['providers'].append('香港节点')
            spool.replace(namespace,owner,version)
        count+=1
    if count!=header.get('verified_count'):
        raise ValueError('Wolfe verified mirror scope is inconsistent')


def _release_overlays(platform, data, spool):
    from ..release_identity import ReleaseView
    namespace = 'platform:' + platform
    by_name = SpoolMapping(spool, 'compiled-name:' + platform)
    relation = data / 'release_relations.json'
    for key, row in spool.iter_items(namespace):
        spool.put('compiled-name:' + platform, row['v'], row)
    if relation.is_file():
        for group in iter_array(relation, ('groups',)):
            if group.get('platform') != platform:
                continue
            # Membership validation reads only this relation's records. The
            # serialised union has a separate, explicit record budget.
            members = []
            size = 0
            for raw in group.get('members') or []:
                if raw in by_name:
                    row = by_name[raw]
                    size += len(spool.encode(row).encode('utf-8'))
                    if size > 32 * 1024**2:
                        raise ValueError('Release relation working-set byte budget exceeded')
                    members.append(row)
            view = ReleaseView(platform, members, {'groups': [group]})
            for raw, own in view.groups.items():
                spool.put('release-group:' + platform, raw, own)
    for key, original in spool.iter_items(namespace):
        group = spool.get('release-group:' + platform, original['v']) if spool.contains(
            'release-group:' + platform, original['v']) else None
        if group:
            members = [by_name[raw] for raw in group['members']]
            detail = ReleaseView(platform, members, {'groups': [group]}).detail(original)
        else:
            detail = original
        reference = compile_detail_reference(detail)
        original['catalog_detail_reference'] = compile_detail_reference(original)
        members = (detail.get('meta') or {}).get('release_members') or []
        original['catalog_view'] = {
            'member_ids': [v['version_id'] for v in members],
            'presentation': {'version_id': original['version_id'],
                             'entries': merge_member_presentation(members),
                             'excluded': [deepcopy(entry) for v in members for entry in v['presentation']['excluded']]},
            'meta': {k: deepcopy(v) for k, v in (detail.get('meta') or {}).items()
                     if k in ('display_name', 'release_identity', 'wiki_page', 'wiki_repair')},
            'released': detail.get('released') or '', 'detail_reference': reference,
            'group_id': (detail.get('meta') or {}).get('release_identity', {}).get('id'),
            'representative': (detail.get('meta') or {}).get('release_identity', {}).get('representative')}
        spool.replace(namespace, key, original)


def _merge_history(platform, spool, observations, registry, ordinal):
    from .migrate import merge_history
    namespace=_raw_namespace(platform)
    receipt={'observations':0,'already_owned':0,'added':0,'unresolved':[],'versions_added':[]}
    for page in observations:
        route=page['route']
        if not route.startswith('download/'+platform+'/'):continue
        owner=spool.connection.execute('SELECT raw FROM compile_routes WHERE platform=? AND route=?',
                                       (platform,route)).fetchone()
        rows=[] if owner is None else [spool.get(namespace,owner[0])]
        document,part=merge_history({'device':platform,'versions':rows},[page],registry,in_place=True,
            route_owners={} if owner is None else {route:rows[0]},
            contains_raw=lambda raw:spool.contains(namespace,raw))
        if part['unresolved']:
            raise ValueError('Unresolved historical catalog records: '+repr(part['unresolved']))
        for field in ('observations','already_owned','added'):receipt[field]+=part[field]
        for raw in part['versions_added']:
            # The published route and literal identity remain independent.
            spool.connection.execute('INSERT INTO compile_routes VALUES (?,?,?)',(platform,route,raw))
            receipt['versions_added'].append(raw)
        if rows:
            if owner is None:
                _put_names(spool,platform,rows[0],ordinal);ordinal+=1
            else:
                spool.replace(namespace,rows[0]['v'],rows[0])
    return ordinal,receipt


def compile_platform_records(platform, data, spool, *, registry, history=(), editorial=None, compatibility=None):
    """Compile source records into the writer namespace; return counters only.

    The current vertical implementation rejects unhandled cross-record inputs
    rather than silently falling back to whole-platform materialisation.
    """
    data = Path(data)
    db = spool.connection
    db.executescript('''
        CREATE TABLE IF NOT EXISTS compile_order (platform TEXT, key TEXT, ordinal INTEGER,
            PRIMARY KEY(platform,key)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS compile_slugs (platform TEXT, base TEXT, raw TEXT, special INTEGER, chars INTEGER);
        CREATE TABLE IF NOT EXISTS compile_routes (platform TEXT, route TEXT, raw TEXT,
            PRIMARY KEY(platform,route)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS compile_donors (platform TEXT, raw TEXT, source TEXT, donor TEXT);
    ''')
    path = data / (platform + '.json')
    metadata = read_metadata(path, exclude=('versions', 'directories', 'source_records'))
    if metadata.get('device') != platform:
        raise ValueError('Source platform identity mismatch')
    ordinal = 0
    for row in iter_array(path, ('versions',)):
        meta=row.setdefault('meta',{})
        if (meta.get('mcappx_lost') or meta.get('mcappx_unconfirmed')) and not row.get('offers'):
            meta['wiki_only']=True
        _put_names(spool, platform, row, ordinal)
        ordinal += 1
    # Optional source collections are never silently discarded.
    counts = __import__('minecraft.catalog.streaming', fromlist=['collection_counts']).collection_counts(
        path, [('directories',), ('source_records',)])
    facts = MetadataEntries(spool,data)
    if counts[('directories',)]:
        prepare_directories(platform,path,data,spool,lambda: _source_rows(spool,platform),facts)
    if counts[('source_records',)]:
        for source, value in iter_object(path, ('source_records',)):
            spool.put('source-records:' + platform, source, value)
    ordinal=_add_placeholders(platform,data,spool,ordinal)
    _mcdwei_metadata(platform,data,spool)
    _raw_attachments(spool, platform)
    _wolfe_mirrors(platform,data,spool)
    _routes(spool, platform)
    ordinal,migration=_merge_history(platform,spool,history,registry,ordinal)
    landing = _small(data / 'mcappx_landing.json', {})

    policy = load_policy()
    used = set()
    offers = 0
    for row in _source_rows(spool, platform):
        route=spool.connection.execute('SELECT route FROM compile_routes WHERE platform=? AND raw=?',
                                       (platform,row['v'])).fetchone()
        if route:
            if editorial is not None:
                prose=editorial.get(route[0])
                if prose is not None:row['catalog_editorial']=deepcopy(prose)
            if compatibility is not None:
                fragments=compatibility.get(route[0])
                if fragments is not None:row['catalog_compatibility']=deepcopy(fragments)
        row = resolve_targets(row, landing, in_place=True)
        document = {'device': platform, 'versions': [row]}
        attach_options(document, policy, in_place=True)
        attach_facts(document, {'entries': facts}, in_place=True)
        compiled = compile_document(document, registry, in_place=True)
        current = compiled['versions'][0]
        attach_metadata_controls(current, landing, in_place=True)
        current['presentation'] = plan_version(current, compiled['source_registry'])
        clear_wiki_only(current)
        used.update(compiled['source_registry'])
        spool.put('platform:' + platform, current['version_id'], current)
        offers += len(current['offers'])
    _release_overlays(platform, data, spool)
    metadata.update(source_registry={source: deepcopy(registry[source]) for source in sorted(used)})
    spool.put('platform-meta', platform, metadata)
    return {'success': True, 'platform': platform, 'versions': ordinal, 'offers': offers,'migration':migration,
            'phase': 'records-compiled-not-published'}
