"""V2 snapshot queries: bounded index/part reads, with no platform reassembly."""
from copy import deepcopy
from collections import OrderedDict
from pathlib import Path
import hashlib
import json

PAYLOAD_CACHE_LIMIT = 64 * 1024**2
INDEX_CACHE_LIMIT = 8 * 1024**2

from .compile import digest, revision_for
from .grouping import POLICIES, group_for
from .snapshot_io import INDEX_LIMIT, PART_LIMIT
from .validate import validate_document
from .read_metrics import BoundIdentities


def strict_json(body):
    def pairs(rows):
        result = {}
        for key,value in rows:
            if key in result:
                raise ValueError('Duplicate snapshot JSON key')
            result[key] = value
        return result
    return json.loads(body,object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Invalid JSON number')))


class ShardedReader:
    def __init__(self, root, manifest, *, manifest_bytes=None):
        self.root = Path(root)
        self.manifest = manifest
        self.revision = manifest['revision']
        self.stats = {'physical_opens':0,'bytes_read':0,'json_parses':0,
                      'detail_parts_opened':0,'resident_parts':0,'max_resident_parts':0,
                      'resident_bytes':0,'max_resident_bytes':0,'cache_hits':0,
                      'cached_part_bytes':0,
                      'unrelated_parts_parsed':0}
        self._cached_part=None
        self._cached_indexes={}
        self._cached_index_bytes=0
        self._payload_cache=OrderedDict()
        self._payload_cache_bytes=0
        self._identities=BoundIdentities()
        path = self.root/'manifest.json'
        body = manifest_bytes if manifest_bytes is not None else path.read_bytes()
        if strict_json(body)!=manifest:
            raise ValueError('Manifest identity differs from pinned bytes')
        self.marker = {'file':'manifest.json','bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}
        self._identities.read(self.root,self.marker,max_bytes=INDEX_LIMIT,stats=self.stats)

    def _read(self, descriptor, *, part=False, payload=False):
        self._identities.read(self.root,self.marker,max_bytes=INDEX_LIMIT,stats=self.stats,allow_cached=True)
        key=(descriptor['file'],descriptor['bytes'],descriptor['sha256'])
        if part and payload:
            # Shared payload parts are queried by many independent keys per
            # page. Keep a byte-budgeted LRU so one version page does not
            # re-parse the same 16 MiB part for every download fact.
            cached=self._payload_cache.get(key)
            if cached is not None:
                self._payload_cache.move_to_end(key)
                self.stats['cache_hits']+=1
                return cached[1]
            body=self._identities.read(self.root,descriptor,max_bytes=PART_LIMIT,stats=self.stats,
                                       allow_cached=False)
            assert body is not None
            self.stats['json_parses']+=1
            self.stats['detail_parts_opened']+=1
            value=strict_json(body)
            records=value.get('records') if isinstance(value,dict) else None
            mapping={row[0]:row[1] for row in records} if isinstance(records,list) else {}
            self._payload_cache[key]=(len(body),value,mapping)
            self._payload_cache_bytes+=len(body)
            while self._payload_cache_bytes>PAYLOAD_CACHE_LIMIT and len(self._payload_cache)>1:
                _,evicted=self._payload_cache.popitem(last=False)
                self._payload_cache_bytes-=evicted[0]
            return value
        cached=(part and self._cached_part is not None and self._cached_part[0]==key) or (not part and key in self._cached_indexes)
        body=self._identities.read(self.root,descriptor,max_bytes=PART_LIMIT if part else INDEX_LIMIT,
                                   stats=self.stats,allow_cached=cached)
        if cached and part:
            self.stats['cache_hits']+=1
            assert self._cached_part is not None
            return self._cached_part[1]
        if cached and not part:
            self.stats['cache_hits']+=1
            return self._cached_indexes[key]
        if part:
            # Evict before parsing: a suspended iterator may still own the
            # previous part, but the reader never keeps another detached copy.
            self._cached_part=None
            self.stats['cached_part_bytes']=0
        self.stats['json_parses'] += 1
        if part:
            self.stats['detail_parts_opened'] += 1
        assert body is not None
        value=strict_json(body)
        if part:
            self._cached_part=(key,value)
            self.stats['cached_part_bytes']=len(body)
        elif len(body)<=INDEX_LIMIT:
            if self._cached_index_bytes+len(body)>INDEX_CACHE_LIMIT:
                self._cached_indexes.clear();self._cached_index_bytes=0
            self._cached_indexes[key]=value
            self._cached_index_bytes+=len(body)
        return value

    def _index(self, platform):
        if platform not in self.manifest['platforms'] or platform not in POLICIES:
            raise ValueError('Catalog platform is absent: '+str(platform))
        descriptor = self.manifest['platforms'][platform]
        if descriptor['file'] != 'platforms/'+platform+'/index.json':
            raise ValueError('Conflicting platform index path')
        index = self._read(descriptor)
        if (index.get('schema_version') != 2 or index.get('kind') != 'platform-index'
                or index.get('device') != platform or index.get('policy') != POLICIES[platform]):
            raise ValueError('Conflicting platform index identity')
        return index

    def summary(self, platform):
        result = deepcopy(self._read(self._index(platform)['summary']))
        if result.get('device') != platform:
            raise ValueError('Conflicting summary platform')
        return result

    def list_series(self, platform):
        return tuple(self.summary(platform)['series'])

    def metadata(self, platform):
        result = deepcopy(self._read(self._index(platform)['meta']))
        if result.get('device') != platform:
            raise ValueError('Conflicting platform metadata')
        return result

    def _lookup(self, tree, key):
        hashed = hashlib.sha256(key.encode('utf-8')).hexdigest()
        level = 0
        while 'children' in tree:
            if level >= len(hashed):
                raise ValueError('Invalid lookup prefix depth')
            tree = tree['children'].get(hashed[level])
            if tree is None:
                raise KeyError(key)
            level += 1
        values = self._read(tree['bucket'])['entries']
        if key not in values:
            raise KeyError(key)
        return values[key]

    def _part(self, platform, descriptor):
        self.stats['resident_parts'] += 1
        self.stats['resident_bytes'] += descriptor['bytes']
        self.stats['max_resident_parts'] = max(self.stats['max_resident_parts'],self.stats['resident_parts'])
        self.stats['max_resident_bytes'] = max(self.stats['max_resident_bytes'],self.stats['resident_bytes'])
        try:
            if self.stats['resident_parts'] > 2 or self.stats['resident_bytes'] > 2*PART_LIMIT:
                raise ValueError('Catalog part working-set byte budget exceeded')
            part = self._read(descriptor,part=True)
            if (part.get('kind') != 'platform-part' or part.get('device') != platform
                    or part.get('series') != descriptor['series']
                    or part.get('part') != descriptor['part']
                    or len(part.get('versions',[])) != descriptor['count']):
                raise ValueError('Conflicting platform part identity')
            yield part
        finally:
            self.stats['resident_parts'] -= 1
            self.stats['resident_bytes'] -= descriptor['bytes']

    def iter_versions(self, platform, *, series=None):
        index = self._index(platform)
        for descriptor in index['parts']:
            if series is not None and descriptor['series'] != series:
                continue
            for part in self._part(platform,descriptor):
                for row in part['versions']:
                    yield deepcopy(row)

    def version(self, platform, ident):
        index = self._index(platform)
        relative = self._lookup(index['lookup'],ident)
        descriptor = next((row for row in index['parts'] if row['file'] == relative),None)
        if descriptor is None:
            raise ValueError('Lookup points to an undeclared part')
        for part in self._part(platform,descriptor):
            found = None
            for row in part['versions']:
                if row.get('version_id') == ident:
                    if found is not None:
                        raise ValueError('Duplicate record identity in part')
                    found = row
            if found is None:
                raise ValueError('Lookup record missing from part')
            return deepcopy(found)
        raise KeyError(ident)

    def _payload_index(self, namespace):
        descriptor=self.manifest.get('payloads',{}).get(namespace)
        if descriptor is None or descriptor.get('file')!='payloads/'+namespace.removesuffix('.json')+'/index.json':
            raise ValueError('Payload is absent from sealed snapshot: '+namespace)
        index=self._read(descriptor)
        if (index.get('schema_version')!=2 or index.get('kind') not in ('payload-index','small-payload-index')
                or index.get('namespace')!=namespace):
            raise ValueError('Conflicting payload index identity')
        return index

    def small_payload(self, namespace):
        index=self._payload_index(namespace)
        if index['kind']!='small-payload-index' or index.get('budget_bytes')!=INDEX_LIMIT:
            raise ValueError('Use bounded queries; namespace is not a declared small payload')
        return deepcopy(self._read(index['value']))

    def _payload_part(self, namespace, descriptor):
        self.stats['resident_parts']+=1
        self.stats['resident_bytes']+=descriptor['bytes']
        self.stats['max_resident_parts']=max(self.stats['max_resident_parts'],self.stats['resident_parts'])
        self.stats['max_resident_bytes']=max(self.stats['max_resident_bytes'],self.stats['resident_bytes'])
        try:
            if self.stats['resident_parts']>2 or self.stats['resident_bytes']>2*PART_LIMIT:
                raise ValueError('Payload part working-set byte budget exceeded')
            part=self._read(descriptor,part=True,payload=True)
            if (part.get('kind')!='payload-part' or part.get('namespace')!=namespace
                    or part.get('part')!=descriptor['part']
                    or not isinstance(part.get('records'),list)
                    or len(part['records'])!=descriptor['count']):
                raise ValueError('Conflicting payload part identity')
            yield part
        finally:
            self.stats['resident_parts']-=1
            self.stats['resident_bytes']-=descriptor['bytes']

    def iter_payload(self, namespace):
        index=self._payload_index(namespace)
        for descriptor in index['parts']:
            for part in self._payload_part(namespace,descriptor):
                for row in part['records']:
                    if not isinstance(row,list) or len(row)!=2 or not isinstance(row[0],str):
                        raise ValueError('Invalid payload record')
                    yield row[0],deepcopy(row[1])

    def payload_metadata(self, namespace):
        return deepcopy(self._read(self._payload_index(namespace)['meta']))

    def payload_item(self, namespace, key):
        if not isinstance(key,str):
            raise KeyError(key)
        index=self._payload_index(namespace)
        relative=self._lookup(index['lookup'],key)
        descriptor=next((row for row in index['parts'] if row['file']==relative),None)
        if descriptor is None:
            raise ValueError('Payload lookup points to an undeclared part')
        for part in self._payload_part(namespace,descriptor):
            keyed=self._payload_cache.get((descriptor['file'],descriptor['bytes'],descriptor['sha256']))
            if keyed is not None and key in keyed[2]:
                return deepcopy(keyed[2][key])
            for row in part['records']:
                if not isinstance(row,list) or len(row)!=2:
                    raise ValueError('Invalid payload record')
                if row[0]==key:
                    return deepcopy(row[1])
        raise KeyError(key)

    def verify_all(self):
        # Global uniqueness and references live on disk, not growing Python sets.
        import sqlite3
        import tempfile
        with tempfile.TemporaryDirectory(prefix='mc-verify-') as folder:
            db = sqlite3.connect(str(Path(folder)/'identities.sqlite'))
            try:
                db.execute('PRAGMA cache_size=-2048')
                db.execute('CREATE TABLE ids (namespace TEXT, id TEXT, PRIMARY KEY(namespace,id)) WITHOUT ROWID')
                db.execute('CREATE TABLE members (namespace TEXT, owner TEXT, target TEXT)')
                db.execute('CREATE TABLE lookup (namespace TEXT, id TEXT, part TEXT, '
                           'PRIMARY KEY(namespace,id)) WITHOUT ROWID')
                expected = {'manifest.json'}
                verified = []
                def register(descriptor):
                    relative = descriptor['file']
                    if relative in expected:
                        raise ValueError('Duplicate snapshot file descriptor')
                    expected.add(relative)
                def lookup_files(tree, namespace, prefix=''):
                    if 'children' in tree:
                        for digit,child in tree['children'].items():
                            if digit not in '0123456789abcdef' or len(digit)!=1 or len(prefix)>=64:
                                raise ValueError('Invalid lookup prefix')
                            lookup_files(child,namespace,prefix+digit)
                    else:
                        register(tree['bucket'])
                        values=self._read(tree['bucket'])['entries']
                        for key,part in values.items():
                            if not hashlib.sha256(key.encode('utf-8')).hexdigest().startswith(prefix):
                                raise ValueError('Lookup entry belongs to another bucket')
                            try:
                                db.execute('INSERT INTO lookup VALUES (?,?,?)',(namespace,key,part))
                            except sqlite3.IntegrityError as error:
                                raise ValueError('Duplicate lookup key') from error
                for platform in self.manifest['platforms']:
                    register(self.manifest['platforms'][platform])
                    index = self._index(platform)
                    for key in ('summary','meta'):
                        register(index[key])
                    summary = self.summary(platform)
                    metadata = self.metadata(platform)
                    registry = metadata['source_registry']
                    lookup_files(index['lookup'],platform)
                    count = 0
                    for descriptor in index['parts']:
                        register(descriptor)
                        for part in self._part(platform,descriptor):
                            for row in part['versions']:
                                single = {'schema_version':1,'catalog_kind':'canonical-downloads',
                                          'device':platform,'source_registry':registry,'versions':[row]}
                                single['revision'] = revision_for(single)
                                validate_document(single)
                                if group_for(platform,row,evidence=metadata.get('grouping_evidence') or {})!=descriptor['series']:
                                    raise ValueError('Record is stored in the wrong series')
                                try:
                                    db.execute('INSERT INTO ids VALUES (?,?)',(platform,row['version_id']))
                                    for offer in row['offers']:
                                        db.execute('INSERT INTO ids VALUES (?,?)',(platform+':offers',offer['offer_id']))
                                except sqlite3.IntegrityError as error:
                                    raise ValueError('Duplicate snapshot record identity') from error
                                for target in (row.get('catalog_view') or {}).get('member_ids') or []:
                                    db.execute('INSERT INTO members VALUES (?,?,?)',
                                               (platform,row['version_id'],target))
                                owner=db.execute('SELECT part FROM lookup WHERE namespace=? AND id=?',
                                                 (platform,row['version_id'])).fetchone()
                                if owner!=(descriptor['file'],):
                                    raise ValueError('Lookup owner differs from record part')
                                count += 1
                        verified.append(descriptor['file'])
                    if count != index['count'] or count != summary['count']:
                        raise ValueError('Snapshot count differs from records')
                if db.execute('SELECT 1 FROM members AS m WHERE NOT EXISTS '
                              '(SELECT 1 FROM ids AS i WHERE i.namespace=m.namespace AND i.id=m.target) LIMIT 1').fetchone():
                    raise ValueError('Dangling snapshot release member')
                for namespace in self.manifest.get('payloads',{}):
                    register(self.manifest['payloads'][namespace])
                    index=self._payload_index(namespace)
                    if index['kind']=='small-payload-index':
                        register(index['value'])
                        self.small_payload(namespace)
                        continue
                    lookup_files(index['lookup'],'payload:'+namespace)
                    register(index['meta'])
                    self._read(index['meta'])
                    count=0

                    for descriptor in index['parts']:
                        register(descriptor)
                        for part in self._payload_part(namespace,descriptor):
                            for row in part['records']:
                                if not isinstance(row,list) or len(row)!=2 or not isinstance(row[0],str):
                                    raise ValueError('Invalid payload record')
                                try:
                                    db.execute('INSERT INTO ids VALUES (?,?)',('payload:'+namespace,row[0]))
                                except sqlite3.IntegrityError as error:
                                    raise ValueError('Duplicate payload key') from error
                                if index['collection_type']=='array' and row[0]!=str(count):
                                    raise ValueError('Payload ordinal differs from original array order')
                                count+=1
                                owner=db.execute('SELECT part FROM lookup WHERE namespace=? AND id=?',
                                                 ('payload:'+namespace,row[0])).fetchone()
                                if owner!=(descriptor['file'],):
                                    raise ValueError('Payload lookup owner differs from record part')
                        verified.append(descriptor['file'])
                    if count!=index['record_count']:
                        raise ValueError('Payload count differs from records')
                if db.execute('SELECT 1 FROM lookup AS l WHERE NOT EXISTS '
                              '(SELECT 1 FROM ids AS i WHERE i.namespace=l.namespace AND i.id=l.id) LIMIT 1').fetchone():
                    raise ValueError('Lookup declares a missing record')
                present = set()
                for path in self.root.rglob('*'):
                    if path.is_symlink():
                        raise ValueError('Symlinked snapshot path')
                    if path.is_file():
                        present.add(path.relative_to(self.root).as_posix())
                if present != expected:
                    raise ValueError('Snapshot file set differs from sealed descriptors')
                return {'success':True,'revision':self.revision,'verified_parts':verified}
            finally:
                db.close()
