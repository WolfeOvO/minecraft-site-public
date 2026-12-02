"""Run-private SQLite records, ordering and dependency edges with bounded cache.

The spool is rebuildable compiler state, never an editable source of truth or a
published snapshot. JSON strings and numeric values retain their exact identity.
"""
from pathlib import Path
import json
import sqlite3


class RecordSpool:
    _PROTECTED_NAMESPACES = frozenset({
        'compilation-state', 'compilation-complete', 'cleanup-state',
    })
    _PLATFORM_STAGING_TABLES = frozenset({
        'compile_order','compile_slugs','compile_routes','compile_donors','directory_identity',
        'display_candidates','display_listing','display_seen','display_summary',
        'directory_identity','media_seen','projected_routes',
    })
    _GLOBAL_STAGING_TABLES = frozenset({
        'directory_tree_rows','directory_tree_checked','directory_tree_visit',
        'fcl_release_owners','compile_mcarc_sources','compile_mirrors',
        'contract_route_controls',
    })
    _PLATFORM_NAMESPACE_TABLES = frozenset({'shard_offer_ids'})

    def __init__(self, path, *, cache_kib=32768, max_record_bytes=32 * 1024**2):
        path = Path(path)
        if path.is_symlink() or cache_kib < 1 or max_record_bytes < 1:
            raise ValueError('Unsafe spool path or cache budget')
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        self.path = path
        self.max_record_bytes = max_record_bytes
        self.connection = sqlite3.connect(path)
        if not existed:
            # Reclaimable pages are part of the run lifecycle.  This pragma
            # must be set before the first table is created; an old database
            # is therefore never silently converted in place.
            self.connection.execute('PRAGMA auto_vacuum=INCREMENTAL')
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
            CREATE TABLE IF NOT EXISTS cleanup_progress (
                receipt_key TEXT NOT NULL, kind TEXT NOT NULL, namespace TEXT NOT NULL,
                total INTEGER NOT NULL, remaining INTEGER NOT NULL, scope TEXT NOT NULL,
                PRIMARY KEY(receipt_key,kind,namespace)) WITHOUT ROWID;
        ''')
        self.auto_vacuum = self.connection.execute('PRAGMA auto_vacuum').fetchone()[0]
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

    def _check_reclaim_names(self, names, *, prefixes=False):
        values = tuple(dict.fromkeys(names))
        if any(not isinstance(name, str) or not name or name in self._PROTECTED_NAMESPACES
               or name.startswith('compilation-') for name in values):
            raise ValueError('Compilation identity and receipts are not reclaimable')
        if prefixes and any(name.startswith('compilation') or any(
                reserved.startswith(name) or name.startswith(reserved)
                for reserved in self._PROTECTED_NAMESPACES) for name in values):
            raise ValueError('Namespace prefix overlaps protected compiler state')
        return values

    def release_namespaces(self, namespaces=(), *, namespace_prefixes=(),
                           json_namespaces=(), json_namespace_prefixes=(), receipt_key):
        """Delete sealed rebuildable state in resumable, bounded transactions."""
        if not isinstance(receipt_key, str) or not receipt_key:
            raise ValueError('Durable reclamation receipt key required')
        if self.auto_vacuum != 2:
            raise ValueError('Reclaim requires a new incremental-vacuum spool')
        records = self._check_reclaim_names(namespaces)
        documents = self._check_reclaim_names(json_namespaces)
        record_prefixes = self._check_reclaim_names(namespace_prefixes, prefixes=True)
        document_prefixes = self._check_reclaim_names(json_namespace_prefixes, prefixes=True)
        db = self.connection
        db.commit()
        scope = json.dumps({'records': sorted(records), 'record_prefixes': sorted(record_prefixes),
                            'json': sorted(documents), 'json_prefixes': sorted(document_prefixes)},
                           sort_keys=True, separators=(',', ':'))
        # Serialize receipt lookup, prefix expansion and progress setup. Without
        # this write reservation, concurrent callers can choose different stale
        # batches before either one owns the deletion transaction.
        db.execute('BEGIN IMMEDIATE')
        try:
            prior = db.execute('SELECT body FROM records WHERE namespace=? AND key=?',
                               ('cleanup-state', receipt_key)).fetchone()
            if prior is not None:
                receipt = json.loads(prior[0])
                if receipt.get('scope') != scope:
                    raise ValueError('Reclamation receipt key belongs to another namespace scope')
                db.commit()
                return {**receipt, 'already_released': True, 'compacted': self.compact()}
            for prefix in record_prefixes:
                records += tuple(row[0] for row in db.execute(
                    'SELECT DISTINCT namespace FROM records WHERE substr(namespace,1,?)=? '
                    'ORDER BY namespace', (len(prefix), prefix)))
            has_json = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='json_documents'").fetchone()
            if has_json:
                for prefix in document_prefixes:
                    documents += tuple(row[0] for row in db.execute(
                        'SELECT namespace FROM json_documents WHERE substr(namespace,1,?)=? '
                        'ORDER BY namespace', (len(prefix), prefix)))
            records = tuple(dict.fromkeys(records))
            documents = tuple(dict.fromkeys(documents))
            if documents and not has_json:
                raise ValueError('JSON spool namespaces requested without a JSON spool')
            changed = db.execute('SELECT 1 FROM cleanup_progress WHERE receipt_key=? AND scope<>? LIMIT 1',
                                 (receipt_key, scope)).fetchone()
            if changed:
                raise ValueError('In-progress reclamation scope changed')
            # Setup is durable before the first delete. A killed worker resumes
            # from these rows instead of guessing which part was removed.
            for namespace in records:
                total = db.execute('SELECT COUNT(*) FROM records WHERE namespace=?',
                                   (namespace,)).fetchone()[0]
                db.execute('INSERT OR IGNORE INTO cleanup_progress VALUES (?,?,?,?,?,?)',
                           (receipt_key, 'records', namespace, total, total, scope))
            for namespace in documents:
                total = db.execute('SELECT COUNT(*) FROM json_nodes WHERE namespace=?',
                                   (namespace,)).fetchone()[0]
                db.execute('INSERT OR IGNORE INTO cleanup_progress VALUES (?,?,?,?,?,?)',
                           (receipt_key, 'json_nodes', namespace, total, total, scope))
            db.commit()
        except BaseException:
            db.rollback()
            raise

        # Continue any progress rows left by an interrupted invocation, even if
        # a prefix no longer matches because its final rows were already deleted.
        prior_progress = tuple(db.execute(
                'SELECT kind,namespace FROM cleanup_progress WHERE receipt_key=? '
                'ORDER BY kind,namespace', (receipt_key,)))
        for kind, namespace in prior_progress:
            if kind == 'records':
                records += (namespace,)
            elif kind == 'json_nodes':
                documents += (namespace,)
            else:
                raise ValueError('Unknown reclamation progress kind')
        records = tuple(dict.fromkeys(records))
        documents = tuple(dict.fromkeys(documents))
        document_counts = {name: db.execute(
            'SELECT COUNT(*) FROM json_documents WHERE namespace=?', (name,)).fetchone()[0]
            for name in documents} if has_json else {}
        for kind, namespace in prior_progress:
            table = 'records' if kind == 'records' else 'json_nodes'
            key_column = 'key' if kind == 'records' else 'id'
            while True:
                db.execute('BEGIN IMMEDIATE')
                try:
                    # Select the bounded batch only after obtaining the SQLite
                    # writer reservation; its rows and progress delta then form
                    # one serialized unit with no stale cross-connection reads.
                    if kind == 'records':
                        rows = db.execute(
                            'SELECT key,length(CAST(body AS BLOB)) FROM records '
                            'WHERE namespace=? ORDER BY key LIMIT 4096', (namespace,))
                    else:
                        rows = db.execute(
                            "SELECT id,length(CAST(COALESCE(scalar,'') AS BLOB)), "
                            'length(CAST(key AS BLOB)) FROM json_nodes WHERE namespace=? '
                            'LIMIT 4096', (namespace,))
                    selected = []
                    size = 0
                    for row in rows:
                        key, body_bytes = row[0], sum(row[1:])
                        if selected and size + body_bytes > 8 * 1024**2:
                            break
                        selected.append(key)
                        size += body_bytes
                        if size >= 8 * 1024**2:
                            break
                    rows.close()
                    if not selected:
                        db.commit()
                        break
                    deleted = db.executemany('DELETE FROM '+table+' WHERE '+key_column+'=?'
                                             +' AND namespace=?',
                                             ((key, namespace) for key in selected)).rowcount
                    if deleted != len(selected):
                        raise ValueError('Reclamation batch changed under its write reservation')
                    updated = db.execute('UPDATE cleanup_progress SET remaining=remaining-? '
                                         'WHERE receipt_key=? AND kind=? AND namespace=? AND remaining>=?',
                                         (deleted, receipt_key, kind, namespace, deleted)).rowcount
                    if updated != 1:
                        raise ValueError('Reclamation progress no longer matches its batch')
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise
                if not selected:
                    break
                self._incremental_vacuum(256)

        # JSON documents are the namespace roots. Remove their descriptors only
        # after every node chunk has committed; a retry remains unambiguous.
        db.execute('BEGIN IMMEDIATE')
        try:
            prior = db.execute('SELECT body FROM records WHERE namespace=? AND key=?',
                               ('cleanup-state', receipt_key)).fetchone()
            if prior is not None:
                receipt = json.loads(prior[0])
                if receipt.get('scope') != scope:
                    raise ValueError('Reclamation receipt key belongs to another namespace scope')
                db.commit()
                return {**receipt, 'already_released': True, 'compacted': self.compact()}
            for kind, namespace in prior_progress:
                table = 'records' if kind == 'records' else 'json_nodes'
                remaining = db.execute('SELECT remaining FROM cleanup_progress '
                                       'WHERE receipt_key=? AND kind=? AND namespace=?',
                                       (receipt_key, kind, namespace)).fetchone()
                actual = db.execute('SELECT COUNT(*) FROM '+table+' WHERE namespace=?',
                                    (namespace,)).fetchone()[0]
                if remaining is None or remaining[0] != 0 or actual != 0:
                    raise ValueError('Namespace reclamation did not reach a sealed empty state')
            if has_json:
                for namespace in documents:
                    db.execute('DELETE FROM json_documents WHERE namespace=?', (namespace,))
            record_counts = {name: total for name, total in db.execute(
                'SELECT namespace,total FROM cleanup_progress WHERE receipt_key=? AND kind=?',
                (receipt_key, 'records'))}
            json_count = sum(total for total, in db.execute(
                'SELECT total FROM cleanup_progress WHERE receipt_key=? AND kind=?',
                (receipt_key, 'json_nodes')))
            receipt = {'receipt_key': receipt_key, 'records': record_counts,
                       'json_documents': document_counts,
                       'json_nodes': json_count, 'scope': scope}
            db.execute('INSERT INTO records VALUES (?,?,?)',
                       ('cleanup-state', receipt_key, self.encode(receipt)))
            db.execute('DELETE FROM cleanup_progress WHERE receipt_key=?', (receipt_key,))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return {**receipt, 'already_released': False, 'compacted': self.compact()}

    def release_platform_indices(self, platform, *, receipt_key, tables=None):
        """Release explicitly registered platform staging rows after their consumers.

        WITHOUT ROWID tables retain the platform in every row; ordinary tables
        either carry the platform column or are composite tree-key indices.
        Never infer identifiers from a caller-provided SQL fragment.
        """
        if not isinstance(platform,str) or not platform or not isinstance(receipt_key,str) or not receipt_key:
            raise ValueError('Platform and durable cleanup receipt required')
        selected=tuple(sorted(self._PLATFORM_STAGING_TABLES if tables is None else set(tables)))
        allowed=self._PLATFORM_STAGING_TABLES|self._PLATFORM_NAMESPACE_TABLES
        if not selected or any(name not in allowed for name in selected):
            raise ValueError('Platform staging table is not reclaimable')
        db=self.connection
        prior=db.execute('SELECT body FROM records WHERE namespace=? AND key=?',
                         ('cleanup-state',receipt_key)).fetchone()
        identity={'platform':platform,'tables':list(selected)}
        if prior:
            receipt=json.loads(prior[0])
            if receipt.get('identity')!=identity:
                raise ValueError('Platform cleanup receipt belongs to another scope')
            return {**receipt,'already_released':True}
        counts={}
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        try:
            available={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in selected:
                if name not in available:continue
                columns={row[1] for row in db.execute('PRAGMA table_info('+name+')')}
                if 'platform' in columns:
                    counts[name]=db.execute('SELECT COUNT(*) FROM '+name+' WHERE platform=?',
                                             (platform,)).fetchone()[0]
                    db.execute('DELETE FROM '+name+' WHERE platform=?',(platform,))
                elif name in self._PLATFORM_NAMESPACE_TABLES and 'namespace' in columns:
                    namespace='platform:'+platform
                    counts[name]=db.execute('SELECT COUNT(*) FROM '+name+' WHERE namespace=?',
                                             (namespace,)).fetchone()[0]
                    db.execute('DELETE FROM '+name+' WHERE namespace=?',(namespace,))
                else:
                    raise ValueError('Platform index lacks a platform key: '+name)
            receipt={'receipt_key':receipt_key,'identity':identity,'rows':counts}
            db.execute('INSERT INTO records VALUES (?,?,?)',
                       ('cleanup-state',receipt_key,self.encode(receipt)))
            db.commit()
        except BaseException:
            db.rollback();raise
        compacted=self.compact()
        return {**receipt,'already_released':False,'compacted':compacted}

    def release_global_indices(self, tables, *, receipt_key):
        """Drop exact global temporary index tables after all consumers finish."""
        selected=tuple(sorted(set(tables)))
        if (not isinstance(receipt_key,str) or not receipt_key or not selected
                or any(name not in self._GLOBAL_STAGING_TABLES for name in selected)):
            raise ValueError('Global staging table is not reclaimable')
        db=self.connection
        prior=db.execute('SELECT body FROM records WHERE namespace=? AND key=?',
                         ('cleanup-state',receipt_key)).fetchone()
        identity={'tables':list(selected)}
        if prior:
            receipt=json.loads(prior[0])
            if receipt.get('identity')!=identity:
                raise ValueError('Global cleanup receipt belongs to another scope')
            return {**receipt,'already_released':True}
        counts={}
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        try:
            available={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in selected:
                if name not in available:
                    counts[name]=0
                    continue
                counts[name]=db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0]
                db.execute('DROP TABLE '+name)
            receipt={'receipt_key':receipt_key,'identity':identity,'rows':counts}
            db.execute('INSERT INTO records VALUES (?,?,?)',
                       ('cleanup-state',receipt_key,self.encode(receipt)))
            db.commit()
        except BaseException:
            db.rollback();raise
        return {**receipt,'already_released':False,'compacted':self.compact()}

    def compact(self):
        """Release free pages without the temporary space required by VACUUM."""
        db = self.connection
        db.commit()
        before = {
            'page_count': db.execute('PRAGMA page_count').fetchone()[0],
            'freelist_count': db.execute('PRAGMA freelist_count').fetchone()[0],
        }
        self._incremental_vacuum()
        after = {
            'page_count': db.execute('PRAGMA page_count').fetchone()[0],
            'freelist_count': db.execute('PRAGMA freelist_count').fetchone()[0],
        }
        return {'auto_vacuum': self.auto_vacuum, 'before': before, 'after': after}

    def _incremental_vacuum(self, maximum=None):
        if self.auto_vacuum != 2:
            return
        db = self.connection
        free = db.execute('PRAGMA freelist_count').fetchone()[0]
        if free:
            count = free if maximum is None else min(free, maximum)
            # SQLite returns one row for each reclaimed page. execute() alone
            # steps only the first page; consume the cursor without retaining it.
            for _ in db.execute('PRAGMA incremental_vacuum(' + str(count) + ')'):
                pass
            db.commit()
