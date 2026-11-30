"""Deterministic, manifest-last JSON shards from a run-private record spool.

Only one encoded record and the current output stream are retained. Lookup
buckets split by SHA-256 prefixes; directory and summary files have hard caps.
The spool remains temporary compiler state, never part of the public snapshot.
"""
from pathlib import Path
import hashlib
import json
import os
import sqlite3
import re

from .compile import digest, revision_for
from .grouping import POLICIES, group_for
from .snapshot_io import INDEX_LIMIT, PART_LIMIT, canonical_bytes, safe_relative
from .validate import validate_document


class SnapshotWriter:
    def __init__(self, root, spool, *, target_bytes=16 * 1024**2, hard_bytes=PART_LIMIT):
        self.root = Path(root)
        if (self.root.is_symlink() or self.root.exists() and any(self.root.iterdir())
                or not 0 < target_bytes <= hard_bytes <= PART_LIMIT):
            raise ValueError('Fresh snapshot and valid part byte budgets required')
        self.root.mkdir(parents=True, exist_ok=True)
        self.spool = spool
        self.target_bytes = target_bytes
        self.hard_bytes = hard_bytes
        self.platforms = {}
        self.payloads = {}
        self.committed = False
        self.failed = False
        self.spool.connection.executescript('''
            CREATE TABLE IF NOT EXISTS shard_assignment (
                namespace TEXT, id TEXT, series TEXT, part TEXT, hash TEXT,
                PRIMARY KEY(namespace,id)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS assignment_series ON shard_assignment(namespace,series,id);
            CREATE INDEX IF NOT EXISTS assignment_hash ON shard_assignment(namespace,hash);
            CREATE TABLE IF NOT EXISTS shard_offer_ids (
                namespace TEXT, id TEXT, PRIMARY KEY(namespace,id)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS shard_written_files (
                path TEXT PRIMARY KEY, sha TEXT, bytes INTEGER) WITHOUT ROWID;
        ''')

    def _write(self, relative, value, *, limit=INDEX_LIMIT):
        body = canonical_bytes(value)
        if len(body) > limit:
            raise ValueError('Snapshot index exceeds byte budget: ' + relative)
        return self._bytes(relative, body)

    def _inventory_identity(self):
        """Hash the disk inventory, never a Python list of all part contents."""
        sha = hashlib.sha256()
        for row in self.spool.connection.execute(
                'SELECT path,sha,bytes FROM shard_written_files ORDER BY path'):
            sha.update(canonical_bytes(row))
        return sha.hexdigest()

    def checkpoint(self):
        """Persist a namespace-complete, root-bound checkpoint in the private spool."""
        if self.failed or self.committed or (self.root/'manifest.json').exists():
            raise ValueError('Only a successful uncommitted writer can checkpoint')
        self._verify_written_files()
        stat = self.root.stat(follow_symlinks=False)
        state = {'root': str(self.root.absolute()), 'device': stat.st_dev, 'inode': stat.st_ino,
                 'target_bytes': self.target_bytes, 'hard_bytes': self.hard_bytes,
                 'platforms': self.platforms, 'payloads': self.payloads,
                 'inventory_sha256': self._inventory_identity()}
        body = canonical_bytes(state)
        if len(body) > INDEX_LIMIT:
            raise ValueError('Writer checkpoint exceeds index byte budget')
        db = self.spool.connection
        db.execute('CREATE TABLE IF NOT EXISTS shard_writer_checkpoint '
                   '(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
        db.execute('INSERT OR REPLACE INTO shard_writer_checkpoint VALUES (1,?)', (body.decode('utf-8'),))
        self.spool.checkpoint()

    @classmethod
    def resume(cls, root, spool):
        """Resume only the exact namespace checkpoint; partial attempts stay rejected."""
        root = Path(root)
        if not root.is_dir() or root.is_symlink() or (root/'manifest.json').exists():
            raise ValueError('Uncommitted snapshot root required for resume')
        try:
            row = spool.connection.execute('SELECT body FROM shard_writer_checkpoint WHERE id=1').fetchone()
        except sqlite3.OperationalError as error:
            raise ValueError('Writer checkpoint is absent') from error
        if row is None or len(row[0].encode('utf-8')) > INDEX_LIMIT:
            raise ValueError('Writer checkpoint is absent or oversized')
        state = json.loads(row[0]);stat = root.stat(follow_symlinks=False)
        if (state['root'] != str(root.absolute()) or state['device'] != stat.st_dev
                or state['inode'] != stat.st_ino
                or not 0 < state['target_bytes'] <= state['hard_bytes'] <= PART_LIMIT):
            raise ValueError('Writer checkpoint belongs to another root or budget')
        writer = cls.__new__(cls)
        writer.root, writer.spool = root, spool
        writer.target_bytes, writer.hard_bytes = state['target_bytes'], state['hard_bytes']
        writer.platforms, writer.payloads = state['platforms'], state['payloads']
        writer.failed = writer.committed = False
        if writer._inventory_identity() != state['inventory_sha256']:
            raise ValueError('Uncheckpointed namespace output differs')
        writer._verify_written_files()
        return writer

    def _bytes(self, relative, body):
        safe_relative(relative)
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(body)
        self.spool.connection.execute('INSERT INTO shard_written_files VALUES (?,?,?)',
                                      (relative,hashlib.sha256(body).hexdigest(),len(body)))
        return {'file':relative, 'bytes':len(body), 'sha256':hashlib.sha256(body).hexdigest()}

    def _descriptor(self, relative):
        path = self.root/relative
        with path.open('rb') as stream:
            sha = hashlib.file_digest(stream, 'sha256').hexdigest()
        return {'file':relative, 'bytes':path.stat().st_size, 'sha256':sha}

    def _lookups(self, namespace, prefix, base):
        """Build one bounded hash bucket; recurse before materializing a big one."""
        db = self.spool.connection
        size = db.execute('SELECT COALESCE(SUM(length(CAST(id AS BLOB))+length(part)+20),0) '
                          'FROM shard_assignment WHERE namespace=? AND hash LIKE ?',
                          (namespace, prefix+'%')).fetchone()[0]
        if size > INDEX_LIMIT - 128:
            if len(prefix) >= 64:
                raise ValueError('Unrepresentable lookup hash collision')
            children = {}
            for digit in '0123456789abcdef':
                if db.execute('SELECT 1 FROM shard_assignment WHERE namespace=? AND hash LIKE ? LIMIT 1',
                              (namespace,prefix+digit+'%')).fetchone():
                    children[digit] = self._lookups(namespace,prefix+digit,base)
            return {'children':children}
        values = {key:part for key,part in db.execute(
            'SELECT id,part FROM shard_assignment WHERE namespace=? AND hash LIKE ? ORDER BY id',
            (namespace,prefix+'%'))}
        # JSON escaping can make the exact bytes larger than the SQL estimate.
        body = canonical_bytes({'entries':values})
        if len(body) > INDEX_LIMIT:
            if len(prefix) >= 64:
                raise ValueError('Lookup exceeds byte budget')
            children = {}
            for digit in '0123456789abcdef':
                if db.execute('SELECT 1 FROM shard_assignment WHERE namespace=? AND hash LIKE ? LIMIT 1',
                              (namespace,prefix+digit+'%')).fetchone():
                    children[digit] = self._lookups(namespace,prefix+digit,base)
            return {'children':children}
        return {'bucket':self._bytes(base+'/lookup/'+(prefix or 'root')+'.json',body)}

    def write_platform(self, platform):
        try:
            return self._write_platform(platform)
        except BaseException:
            self.failed=True
            raise

    def _write_platform(self, platform):
        if self.committed or platform in self.platforms or platform not in POLICIES:
            raise ValueError('Duplicate or unregistered platform writer')
        metadata = self.spool.get('platform-meta',platform)
        if metadata.get('device') != platform or not isinstance(metadata.get('source_registry'),dict):
            raise ValueError('Invalid platform metadata')
        namespace = 'platform:'+platform
        db = self.spool.connection
        count = 0
        for key,row in self.spool.iter_items(namespace):
            if row.get('version_id') != key:
                raise ValueError('Spool key differs from version identity')
            single = {'schema_version':1,'catalog_kind':'canonical-downloads',
                      'device':platform,'source_registry':metadata['source_registry'],'versions':[row]}
            single['revision'] = revision_for(single)
            validate_document(single)
            series = group_for(platform,row,evidence=metadata.get('grouping_evidence') or {})
            safe_relative(series)
            db.execute('INSERT INTO shard_assignment VALUES (?,?,?,?,?)',
                       (namespace,key,series,'',hashlib.sha256(key.encode()).hexdigest()))
            for offer in row['offers']:
                try:
                    db.execute('INSERT INTO shard_offer_ids VALUES (?,?)',(namespace,offer['offer_id']))
                except sqlite3.IntegrityError as error:
                    raise ValueError('Duplicate offer identity across records') from error
            count += 1
        parts = []
        series_rows = []
        for series, in db.execute('SELECT DISTINCT series FROM shard_assignment WHERE namespace=? ORDER BY series',
                                  (namespace,)):
            series_parts, total = self._platform_series(platform,series)
            parts.extend(series_parts)
            series_rows.append({'id':series,'count':total,'parts':[p['file'] for p in series_parts]})
        base = 'platforms/'+platform
        lookup = self._lookups(namespace,'',base)
        summary = self._write(base+'/summary.json',{'device':platform,'count':count,'series':series_rows})
        meta = self._write(base+'/meta.json',metadata)
        index = {'schema_version':2,'kind':'platform-index','device':platform,
                 'policy':POLICIES[platform],'count':count,'parts':parts,'lookup':lookup,
                 'summary':summary,'meta':meta}
        descriptor = self._write(base+'/index.json',index)
        self.platforms[platform] = descriptor
        return descriptor

    def write_payload(self, namespace, document):
        if not isinstance(document,dict):
            raise ValueError('Payload root must be an object')
        root_key = next((key for key in ('entries','routes','controls','groups','pages','adapters') if key in document),None)
        if root_key is None or not isinstance(document[root_key],(dict,list)):
            raise ValueError('Payload requires a registered keyed collection')
        collection=document[root_key]
        records=collection.items() if isinstance(collection,dict) else (
            (str(index),value) for index,value in enumerate(collection))
        return self.write_payload_records(namespace,records,
            metadata={key:value for key,value in document.items() if key!=root_key},
            root_key=root_key,collection_type='object' if isinstance(collection,dict) else 'array')

    def write_tree_payload(self, namespace, tree, node, *, leaf_bytes=64*1024):
        from .tree_payload import write_tree
        try:
            return write_tree(self,namespace,tree,node,leaf_bytes=leaf_bytes)
        except BaseException:
            self.failed=True
            raise

    def write_small_payload(self, namespace, document):
        """Explicit small namespace, never a fallback for an oversized payload."""
        try:
            if (self.committed or namespace in self.payloads or not isinstance(namespace,str)
                    or not re.fullmatch(r'[a-zA-Z0-9_.-]+\.json',namespace) or namespace.startswith('.')):
                raise ValueError('Duplicate or unsafe payload namespace')
            base='payloads/'+namespace.removesuffix('.json')
            value=self._write(base+'/value.json',document)
            descriptor=self._write(base+'/index.json',{'schema_version':2,'kind':'small-payload-index',
                'namespace':namespace,'value':value,'budget_bytes':INDEX_LIMIT})
            self.payloads[namespace]=descriptor
            return descriptor
        except BaseException:
            self.failed=True
            raise

    def write_payload_records(self, namespace, records, *, metadata, root_key=None, collection_type='object'):
        """Consume a one-shot record stream; input enumeration never decides output.

        The caller extracts the declared collection and small noncollection
        metadata before entering this interface. No complete payload is needed.
        """
        try:
            return self._write_payload_records(namespace,records,metadata=metadata,
                root_key=root_key,collection_type=collection_type)
        except BaseException:
            self.failed=True
            raise

    def _write_payload_records(self, namespace, records, *, metadata, root_key, collection_type):
        if (self.committed or namespace in self.payloads or
                not isinstance(namespace,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]+\.json',namespace)
                or namespace.startswith('.') or collection_type not in ('object','array')):
            raise ValueError('Duplicate or unsafe payload namespace')
        if not isinstance(metadata,dict):
            raise ValueError('Payload metadata must be an object')
        namespace_key='payload:'+namespace
        db=self.spool.connection
        for key,value in records:
            if not isinstance(key,str):
                raise ValueError('Payload record requires a literal string key')
            if collection_type=='array' and not re.fullmatch(r'0|[1-9][0-9]*',key):
                raise ValueError('Array payload requires exact ordinal keys')
            encoded=canonical_bytes([key,value])
            if len(encoded)>self.spool.max_record_bytes:
                raise ValueError('Payload record byte budget exceeded')
            self.spool.put(namespace_key,key,value)
        base='payloads/'+namespace.removesuffix('.json')
        parts=[];stream=None;size=0;count=0;part_no=0;relative='';total=0
        def header(number):
            return ('{"kind":"payload-part","namespace":'+json.dumps(namespace)
                    +',"part":'+str(number)+',"records":[').encode('utf-8')
        def close_part():
            nonlocal stream,size,count,part_no
            if stream is None:return
            stream.write(b']}\n')
            stream.flush();os.fsync(stream.fileno());stream.close()
            descriptor=self._descriptor(relative)
            db.execute('INSERT INTO shard_written_files VALUES (?,?,?)',
                       (relative,descriptor['sha256'],descriptor['bytes']))
            parts.append({**descriptor,'part':part_no,'count':count});part_no+=1;stream=None;size=count=0
        try:
            if collection_type=='array':
                cursor=db.execute('SELECT key,body FROM records WHERE namespace=? ORDER BY length(key),key',
                                  (namespace_key,))
                items=((key,json.loads(body)) for key,body in cursor)
            else:
                items=self.spool.iter_items(namespace_key)
            for key,value in items:
                if collection_type=='array' and key!=str(total):
                    raise ValueError('Noncontiguous array payload ordinals')
                body=canonical_bytes([key,value])[:-1]
                if stream is not None and size+len(body)+4>self.target_bytes:
                    close_part()
                if stream is None:
                    initial=header(part_no)
                    if len(initial)+len(body)+3>self.hard_bytes:
                        raise ValueError('Payload record byte budget exceeded (key and envelope included)')
                    relative=f'{base}/part-{part_no:04}.json';path=self.root/relative
                    path.parent.mkdir(parents=True,exist_ok=True);stream=path.open('xb')
                    stream.write(initial);size=len(initial)
                if size+len(body)+(1 if count else 0)+3>self.hard_bytes:
                    raise ValueError('Payload part byte budget exceeded')
                if count:stream.write(b',');size+=1
                stream.write(body);size+=len(body);count+=1;total+=1
                db.execute('INSERT INTO shard_assignment VALUES (?,?,?,?,?)',
                           (namespace_key,key,'',relative,hashlib.sha256(key.encode()).hexdigest()))
            close_part()
        finally:
            if stream is not None:stream.close()
        lookup=self._lookups(namespace_key,'',base)
        meta=self._write(base+'/meta.json',metadata)
        index=self._write(base+'/index.json',{'schema_version':2,'kind':'payload-index','namespace':namespace,
            'record_count':total,'parts':parts,'root_key':root_key,'lookup':lookup,
            'collection_type':collection_type,'meta':meta})
        self.payloads[namespace]=index
        return index

    def _platform_series(self, platform, series):
        namespace = 'platform:'+platform
        db = self.spool.connection
        base = 'platforms/'+platform+'/series/'+series
        result = []
        stream = None
        relative = None
        size = total = part_count = 0
        def finish():
            nonlocal stream, relative, part_count
            if stream is None:
                return
            stream.write(b']}\n')
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            descriptor = self._descriptor(relative)
            db.execute('INSERT INTO shard_written_files VALUES (?,?,?)',
                       (relative,descriptor['sha256'],descriptor['bytes']))
            result.append({**descriptor,'series':series,'part':len(result),'count':part_count})
            stream = None
        try:
            cursor = db.execute('SELECT r.key,r.body FROM records AS r JOIN shard_assignment AS a '
                                'ON a.namespace=r.namespace AND a.id=r.key '
                                'WHERE r.namespace=? AND a.series=? ORDER BY r.key',(namespace,series))
            for key,encoded in cursor:
                body = canonical_bytes(json.loads(encoded))[:-1]
                if stream is not None and size+len(body)+4 > self.target_bytes:
                    finish()
                if stream is None:
                    number = len(result)
                    relative = base+'/part-'+str(number).zfill(4)+'.json'
                    header = ('{"device":'+json.dumps(platform)+',"kind":"platform-part","part":'
                              +str(number)+',"series":'+json.dumps(series)+',"versions":[').encode()
                    if len(header)+len(body)+3 > self.hard_bytes:
                        raise ValueError('Platform record exceeds part byte budget')
                    path = self.root/relative
                    path.parent.mkdir(parents=True,exist_ok=True)
                    stream = path.open('xb')
                    stream.write(header)
                    size = len(header)
                    part_count = 0
                if size+len(body)+(1 if part_count else 0)+3 > self.hard_bytes:
                    raise ValueError('Platform part exceeds byte budget')
                if part_count:
                    stream.write(b',')
                    size += 1
                stream.write(body)
                size += len(body)
                part_count += 1
                total += 1
                db.execute('UPDATE shard_assignment SET part=? WHERE namespace=? AND id=?',
                           (relative,namespace,key))
            finish()
            # A single series part keeps the documented logical filename.
            if len(result) == 1:
                previous = result[0]['file']
                final = base+'.json'
                os.replace(self.root/previous,self.root/final)
                (self.root/previous).parent.rmdir()
                result[0]['file'] = final
                db.execute('UPDATE shard_written_files SET path=? WHERE path=?',(final,previous))
                db.execute('UPDATE shard_assignment SET part=? WHERE namespace=? AND series=?',
                           (final,namespace,series))
            return result,total
        finally:
            if stream is not None:
                stream.close()

    def _verify_written_files(self):
        db = self.spool.connection
        total = 0
        for parent,directories,names in os.walk(self.root,followlinks=False):
            if any((Path(parent)/name).is_symlink() for name in directories):
                raise ValueError('Symlinked snapshot directory')
            for name in names:
                path = Path(parent)/name
                relative = path.relative_to(self.root).as_posix()
                row = db.execute('SELECT sha,bytes FROM shard_written_files WHERE path=?',
                                 (relative,)).fetchone()
                if path.is_symlink() or row is None:
                    raise ValueError('Unindexed snapshot file')
                descriptor = self._descriptor(relative)
                if (descriptor['sha256'],descriptor['bytes']) != row:
                    raise ValueError('Snapshot changed before commit')
                total += 1
        if total != db.execute('SELECT COUNT(*) FROM shard_written_files').fetchone()[0]:
            raise ValueError('Missing snapshot file')

    def commit(self):
        if self.failed:
            raise ValueError('Snapshot writer failed; fresh attempt required')
        if self.committed:
            raise ValueError('Snapshot already committed')
        db = self.spool.connection
        for platform in self.platforms:
            namespace = 'platform:'+platform
            for _key,row in self.spool.iter_items(namespace):
                for ident in (row.get('catalog_view') or {}).get('member_ids') or []:
                    if db.execute('SELECT 1 FROM shard_assignment WHERE namespace=? AND id=?',
                                  (namespace,ident)).fetchone() is None:
                        raise ValueError('Dangling release member identity')
        self._verify_written_files()
        manifest = {'schema_version':2,'kind':'canonical-catalog-snapshot',
                    'platforms':dict(sorted(self.platforms.items())),
                    'payloads':dict(sorted(self.payloads.items()))}
        manifest['revision'] = digest(manifest)
        self._write('manifest.json',manifest)
        self.committed = True
        return manifest
