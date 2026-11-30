"""Run-private, strict JSON node index for collections inside large records.

Container children stay in SQLite with their literal keys and original ordinal.
Callers may materialize only a budgeted subtree or header; iteration never turns
an entire source file or descendant tree into an in-memory Python object.
"""
from pathlib import Path
from typing import Any
import hashlib
import json
import sqlite3

from .streaming import DEFAULT_RECORD_BYTES, _scalar


class JsonSpool:
    def __init__(self, spool):
        self.db = spool.connection
        self.max_scalar_bytes = spool.max_record_bytes
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS json_documents (
                namespace TEXT PRIMARY KEY, root INTEGER, bytes INTEGER, sha256 TEXT) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS json_nodes (
                id INTEGER PRIMARY KEY, namespace TEXT NOT NULL, parent INTEGER,
                key TEXT NOT NULL, ordinal INTEGER NOT NULL, kind TEXT NOT NULL,
                scalar TEXT, bytes INTEGER NOT NULL, UNIQUE(namespace,parent,key));
            CREATE INDEX IF NOT EXISTS json_child_order ON json_nodes(parent,ordinal);
            CREATE INDEX IF NOT EXISTS json_child_key ON json_nodes(parent,key);
        ''')

    def contains(self, namespace):
        return self.db.execute('SELECT 1 FROM json_documents WHERE namespace=?',
                               (namespace,)).fetchone() is not None

    def import_file(self, namespace, path, *, backend=None):
        import ijson
        path = Path(path)
        if not isinstance(namespace, str) or not namespace or self.contains(namespace):
            raise ValueError('Duplicate or invalid JSON spool namespace')
        if path.is_symlink() or not path.is_file():
            raise ValueError('JSON input missing or symlinked')
        parser = ijson.get_backend(backend) if backend else ijson
        self.db.execute('SAVEPOINT json_import')
        try:
            self.db.execute('INSERT INTO json_documents VALUES (?,NULL,0,?)', (namespace, ''))
            root = None
            stack = []
            with path.open('rb') as stream:
                before = stream.fileno()
                import os
                identity = os.fstat(before)
                sha_before = hashlib.file_digest(stream, 'sha256').hexdigest()
                stream.seek(0)
                for event, value in parser.basic_parse(stream, use_float=False):
                    if event == 'map_key':
                        if not stack or stack[-1]['kind'] != 'object' or stack[-1]['key'] is not None:
                            raise ValueError('Unexpected JSON object key')
                        if len(json.dumps(value, ensure_ascii=False).encode('utf-8')) > self.max_scalar_bytes:
                            raise ValueError('JSON key exceeds scalar byte budget')
                        stack[-1]['key'] = value
                        continue
                    if event in ('end_map', 'end_array'):
                        kind = 'object' if event == 'end_map' else 'array'
                        if not stack or stack[-1]['kind'] != kind or stack[-1]['key'] is not None:
                            raise ValueError('Unexpected JSON container end')
                        frame = stack.pop()
                        self.db.execute('UPDATE json_nodes SET bytes=? WHERE id=?', (frame['bytes'], frame['id']))
                        if stack:
                            stack[-1]['bytes'] += frame['bytes']
                        continue
                    if event not in ('start_map', 'start_array', 'string', 'number', 'boolean', 'null'):
                        raise ValueError('Unexpected JSON event')
                    parent = stack[-1] if stack else None
                    if parent:
                        key = parent['key'] if parent['kind'] == 'object' else str(parent['count'])
                        if key is None:
                            raise ValueError('JSON object key expected')
                        ordinal = parent['count']
                        parent['bytes'] += bool(ordinal)
                        if parent['kind'] == 'object':
                            parent['bytes'] += len(json.dumps(key, ensure_ascii=False).encode('utf-8')) + 1
                        parent['count'] += 1
                        parent['key'] = None
                    else:
                        if root is not None:
                            raise ValueError('Extra JSON document data')
                        key, ordinal = '', 0
                    kind = 'object' if event == 'start_map' else 'array' if event == 'start_array' else 'scalar'
                    encoded = None if kind != 'scalar' else json.dumps(
                        _scalar(value), ensure_ascii=False, separators=(',', ':'), allow_nan=False)
                    size = 0 if encoded is None else len(encoded.encode('utf-8'))
                    if size > self.max_scalar_bytes:
                        raise ValueError('JSON scalar exceeds byte budget')
                    try:
                        cursor = self.db.execute('INSERT INTO json_nodes '
                            '(namespace,parent,key,ordinal,kind,scalar,bytes) VALUES (?,?,?,?,?,?,?)',
                            (namespace, parent['id'] if parent else None, key, ordinal, kind, encoded, size))
                    except sqlite3.IntegrityError as error:
                        raise ValueError('Duplicate JSON object key') from error
                    node = cursor.lastrowid
                    if root is None:
                        root = node
                    if kind != 'scalar':
                        stack.append({'id': node, 'kind': kind, 'key': None, 'count': 0, 'bytes': 2})
                    elif parent:
                        parent['bytes'] += size
                if root is None or stack:
                    raise ValueError('Truncated JSON document')
                stream.seek(0)
                sha_after = hashlib.file_digest(stream, 'sha256').hexdigest()
                final = os.fstat(stream.fileno())
                if sha_before != sha_after or (identity.st_dev, identity.st_ino, identity.st_size,
                        identity.st_mtime_ns, identity.st_ctime_ns) != (final.st_dev, final.st_ino,
                        final.st_size, final.st_mtime_ns, final.st_ctime_ns):
                    raise ValueError('JSON input changed while indexing')
                self.db.execute('UPDATE json_documents SET root=?,bytes=?,sha256=? WHERE namespace=?',
                                (root, final.st_size, sha_after, namespace))
            self.db.execute('RELEASE json_import')
            return self.at(namespace)
        except BaseException as error:
            self.db.execute('ROLLBACK TO json_import')
            self.db.execute('RELEASE json_import')
            if isinstance(error, (ijson.JSONError, UnicodeError, OverflowError)):
                raise ValueError('Invalid streaming JSON input') from error
            raise

    def at(self, namespace, pointer=()):
        if not isinstance(pointer, tuple) or not all(isinstance(key, str) for key in pointer):
            raise ValueError('JSON pointer must be a tuple of literal keys')
        row = self.db.execute('SELECT root FROM json_documents WHERE namespace=?', (namespace,)).fetchone()
        if row is None or row[0] is None:
            raise KeyError(namespace)
        node = row[0]
        for key in pointer:
            node = self.child(node, key)
        return node

    def child(self, node, key):
        row = self.db.execute('SELECT id FROM json_nodes WHERE parent=? AND key=?', (node, key)).fetchone()
        if row is None:
            raise KeyError(key)
        return row[0]

    def children(self, node):
        yield from self.db.execute('SELECT key,id FROM json_nodes WHERE parent=? ORDER BY ordinal', (node,))

    def kind(self, node):
        row = self.db.execute('SELECT kind FROM json_nodes WHERE id=?', (node,)).fetchone()
        if row is None:
            raise KeyError(node)
        return row[0]

    def byte_size(self, node):
        row = self.db.execute('SELECT bytes FROM json_nodes WHERE id=?', (node,)).fetchone()
        if row is None:
            raise KeyError(node)
        return row[0]

    def value(self, node, *, max_bytes=DEFAULT_RECORD_BYTES) -> Any:
        if max_bytes < 1 or self.byte_size(node) > max_bytes:
            raise ValueError('JSON subtree exceeds byte budget')
        def read(current):
            kind, scalar = self.db.execute('SELECT kind,scalar FROM json_nodes WHERE id=?', (current,)).fetchone()
            if kind == 'scalar':
                return json.loads(scalar)
            if kind == 'array':
                return [read(child) for _, child in self.children(current)]
            return {key: read(child) for key, child in self.children(current)}
        return read(node)

    def add_child(self, parent, key, value):
        """Append one bounded child, retaining container order and atomic sizes."""
        if not isinstance(key, str):
            raise ValueError('Literal string child key required')
        row = self.db.execute('SELECT namespace,kind FROM json_nodes WHERE id=?', (parent,)).fetchone()
        if row is None:
            raise KeyError(parent)
        namespace, kind = row
        if kind not in ('object', 'array'):
            raise ValueError('Child requires a JSON container')
        ordinal = self.db.execute('SELECT COUNT(*) FROM json_nodes WHERE parent=?', (parent,)).fetchone()[0]
        if kind == 'array' and key != str(ordinal):
            raise ValueError('Array append requires the next contiguous ordinal')
        if self.db.execute('SELECT 1 FROM json_nodes WHERE parent=? AND key=?', (parent, key)).fetchone():
            raise ValueError('Duplicate JSON child key')
        overhead = bool(ordinal)
        if kind == 'object':
            overhead += len(json.dumps(key, ensure_ascii=False).encode('utf-8')) + 1
        self.db.execute('SAVEPOINT json_add')
        try:
            cursor = self.db.execute('INSERT INTO json_nodes '
                '(namespace,parent,key,ordinal,kind,scalar,bytes) VALUES (?,?,?,?,?,?,?)',
                (namespace, parent, key, ordinal, 'scalar', None, 0))
            child = cursor.lastrowid
            current = parent
            while current is not None:
                self.db.execute('UPDATE json_nodes SET bytes=bytes+? WHERE id=?', (overhead, current))
                current = self.db.execute('SELECT parent FROM json_nodes WHERE id=?', (current,)).fetchone()[0]
            self.replace(child, value)
            self.db.execute('RELEASE json_add')
            return child
        except BaseException:
            self.db.execute('ROLLBACK TO json_add')
            self.db.execute('RELEASE json_add')
            raise

    def replace(self, node, value):
        """Replace one budgeted compiler-owned record, retaining its ordinal."""
        body=json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        size=len(body.encode('utf-8'))
        if size>self.max_scalar_bytes:
            raise ValueError('JSON replacement exceeds record byte budget')
        original=self.db.execute('SELECT namespace,parent,bytes FROM json_nodes WHERE id=?',(node,)).fetchone()
        if original is None:raise KeyError(node)
        namespace,parent,previous=original
        self.db.execute('SAVEPOINT json_replace')
        try:
            self.db.execute('WITH RECURSIVE descendants(id) AS '
                '(SELECT id FROM json_nodes WHERE parent=? UNION ALL '
                'SELECT n.id FROM json_nodes n JOIN descendants d ON n.parent=d.id) '
                'DELETE FROM json_nodes WHERE id IN (SELECT id FROM descendants)',(node,))
            def store(current,item):
                kind='object' if isinstance(item,dict) else 'array' if isinstance(item,list) else 'scalar'
                encoded=None if kind!='scalar' else json.dumps(item,ensure_ascii=False,separators=(',',':'),allow_nan=False)
                total=2 if encoded is None else len(encoded.encode('utf-8'))
                if kind!='scalar':
                    entries=item.items() if isinstance(item,dict) else ((str(i),v) for i,v in enumerate(item))
                    for ordinal,(key,child) in enumerate(entries):
                        if not isinstance(key,str):raise ValueError('Literal string object key required')
                        cursor=self.db.execute('INSERT INTO json_nodes '
                            '(namespace,parent,key,ordinal,kind,scalar,bytes) VALUES (?,?,?,?,?,NULL,0)',
                            (namespace,current,key,ordinal,'scalar'))
                        total+=store(cursor.lastrowid,child)+bool(ordinal)
                        if kind=='object':total+=len(json.dumps(key,ensure_ascii=False).encode('utf-8'))+1
                self.db.execute('UPDATE json_nodes SET kind=?,scalar=?,bytes=? WHERE id=?',
                                (kind,encoded,total,current))
                return total
            store(node,value)
            delta=size-previous
            while parent is not None:
                self.db.execute('UPDATE json_nodes SET bytes=bytes+? WHERE id=?',(delta,parent))
                parent=self.db.execute('SELECT parent FROM json_nodes WHERE id=?',(parent,)).fetchone()[0]
            self.db.execute('RELEASE json_replace')
        except BaseException:
            self.db.execute('ROLLBACK TO json_replace');self.db.execute('RELEASE json_replace')
            raise

    def digest(self, node, *, omit_keys=()):
        """Hash sorted compact JSON using only a cursor and the current scalar."""
        omitted=frozenset(omit_keys)
        def chunks(current):
            kind,scalar=self.db.execute('SELECT kind,scalar FROM json_nodes WHERE id=?',(current,)).fetchone()
            if kind=='scalar':
                yield scalar
                return
            yield '{' if kind=='object' else '['
            first=True
            order='key' if kind=='object' else 'ordinal'
            for key,child in self.db.execute('SELECT key,id FROM json_nodes WHERE parent=? ORDER BY '+order,(current,)):
                if kind=='object' and key in omitted:continue
                if not first:yield ','
                first=False
                if kind=='object':
                    yield json.dumps(key,ensure_ascii=False)
                    yield ':'
                yield from chunks(child)
            yield '}' if kind=='object' else ']'
        result=hashlib.sha256()
        buffer=[];size=0
        for chunk in chunks(node):
            buffer.append(chunk);size+=len(chunk)
            if size>=65536:
                result.update(''.join(buffer).encode('utf-8'));buffer=[];size=0
        if buffer:result.update(''.join(buffer).encode('utf-8'))
        return result.hexdigest()

    def header(self, node, *, exclude, max_bytes=2 * 1024**2):
        if self.kind(node) != 'object':
            raise ValueError('JSON header must be an object')
        result = {}
        size = 2
        for key, child in self.children(node):
            if key in exclude:
                continue
            size += len(json.dumps(key, ensure_ascii=False).encode('utf-8')) + 1 + self.byte_size(child) + bool(result)
            if size > max_bytes:
                raise ValueError('JSON header exceeds byte budget')
            result[key] = self.value(child, max_bytes=max_bytes)
        return result
