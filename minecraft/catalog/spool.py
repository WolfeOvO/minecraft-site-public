"""Run-private SQLite records, ordering and dependency edges with bounded cache.

The spool is rebuildable compiler state, never an editable source of truth or a
published snapshot. JSON strings and numeric values retain their exact identity.
"""
from pathlib import Path
import json
import sqlite3


class RecordSpool:
    def __init__(self, path, *, cache_kib=32768, max_record_bytes=32 * 1024**2):
        path = Path(path)
        if path.is_symlink() or cache_kib < 1 or max_record_bytes < 1:
            raise ValueError('Unsafe spool path or cache budget')
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.max_record_bytes = max_record_bytes
        self.connection = sqlite3.connect(path)
        self.connection.execute('PRAGMA cache_size=' + str(-int(cache_kib)))
        self.connection.execute('PRAGMA temp_store=FILE')
        self.connection.execute('PRAGMA journal_mode=DELETE')
        self.connection.execute('PRAGMA synchronous=FULL')
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS records (
                namespace TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY(namespace,key)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS edges (
                kind TEXT NOT NULL, owner TEXT NOT NULL, target TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                PRIMARY KEY(kind,owner,target)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS edge_order ON edges(kind,owner,ordinal);
        ''')
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind is not None:
            self.connection.rollback()
        self.close()

    def close(self):
        if not self.closed:
            self.connection.commit()
            self.connection.close()
            self.closed = True

    def encode(self, value):
        # Object order can drive later list projections (e.g. architecture
        # controls). Canonical hashing sorts keys at its own explicit seam.
        body = json.dumps(value, ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False)
        if len(body.encode('utf-8')) > self.max_record_bytes:
            raise ValueError('Spool record exceeds byte budget')
        return body

    def put(self, namespace, key, value):
        if not isinstance(namespace, str) or not namespace or not isinstance(key, str):
            raise ValueError('Exact string namespace and record key required')
        try:
            self.connection.execute('INSERT INTO records VALUES (?,?,?)',
                                    (namespace, key, self.encode(value)))
        except sqlite3.IntegrityError as error:
            raise ValueError('Duplicate spool record identity: ' + namespace + '/' + key) from error

    def replace(self, namespace, key, value):
        """Explicit compiler stage transition; put() never silently overwrites."""
        cursor = self.connection.execute('UPDATE records SET body=? WHERE namespace=? AND key=?',
                                         (self.encode(value), namespace, key))
        if cursor.rowcount != 1:
            raise KeyError((namespace, key))

    def get(self, namespace, key):
        row = self.connection.execute('SELECT body FROM records WHERE namespace=? AND key=?',
                                      (namespace, key)).fetchone()
        if row is None:
            raise KeyError((namespace, key))
        return json.loads(row[0])

    def contains(self, namespace, key):
        return self.connection.execute('SELECT 1 FROM records WHERE namespace=? AND key=?',
                                        (namespace, key)).fetchone() is not None

    def iter_items(self, namespace):
        cursor = self.connection.execute('SELECT key,body FROM records WHERE namespace=? ORDER BY key',
                                         (namespace,))
        for key, body in cursor:
            yield key, json.loads(body)

    def iter_encoded(self, namespace):
        cursor = self.connection.execute('SELECT key,body FROM records WHERE namespace=? ORDER BY key',
                                         (namespace,))
        yield from cursor

    def count(self, namespace):
        return self.connection.execute('SELECT COUNT(*) FROM records WHERE namespace=?',
                                        (namespace,)).fetchone()[0]

    def add_edge(self, kind, owner, target):
        ordinal = self.connection.execute('SELECT COUNT(*) FROM edges WHERE kind=? AND owner=?',
                                          (kind, owner)).fetchone()[0]
        try:
            self.connection.execute('INSERT INTO edges VALUES (?,?,?,?)',
                                    (kind, owner, target, ordinal))
        except sqlite3.IntegrityError as error:
            raise ValueError('Duplicate spool relation') from error

    def iter_targets(self, kind, owner):
        cursor = self.connection.execute('SELECT target FROM edges WHERE kind=? AND owner=? ORDER BY ordinal',
                                         (kind, owner))
        for row in cursor:
            yield row[0]

    def validate_edges(self, kind, namespace):
        row = self.connection.execute('''
            SELECT owner,target FROM edges AS e WHERE kind=? AND (
                NOT EXISTS (SELECT 1 FROM records AS r WHERE r.namespace=? AND r.key=e.owner)
                OR NOT EXISTS (SELECT 1 FROM records AS r WHERE r.namespace=? AND r.key=e.target)) LIMIT 1
        ''', (kind, namespace, namespace)).fetchone()
        if row is not None:
            raise ValueError('Dangling spool relation: ' + repr(row))

    def checkpoint(self):
        self.connection.commit()
