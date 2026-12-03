"""Disk-backed directory observations and exact owner indices for compilation."""
from collections.abc import Mapping
import json
import sqlite3

from .json_spool import JsonSpool
from .streaming import iter_array
from ..directory_links import CAPTURE_CLOCKS, digest


class MetadataEntries(Mapping):
    def __init__(self, spool, data):
        self.nodes = JsonSpool(spool)
        self.namespace = 'input:download_file_metadata.json'
        self.root = None
        path = data/'download_file_metadata.json'
        if path.is_file():
            if not self.nodes.contains(self.namespace):
                self.nodes.import_file(self.namespace, path)
            self.root = self.nodes.at(self.namespace, ('entries',))

    def __getitem__(self, key):
        if self.root is None:
            raise KeyError(key)
        node = self.nodes.child(self.root, key)
        return self.nodes.header(node, exclude=('descendant_files', 'files'))

    def __iter__(self):
        if self.root is not None:
            for key, _ in self.nodes.children(self.root):
                yield key

    def __len__(self):
        return self.nodes.db.execute('SELECT COUNT(*) FROM json_nodes WHERE parent=?',
                                     (self.root,)).fetchone()[0]

    def _tree_node(self, url):
        try:
            return self.nodes.child(self.nodes.child(self.root, url), 'descendant_files')
        except KeyError:
            return None

    def tree_info(self, url, entry):
        node = self._tree_node(url)
        rows = (() if node is None else (self.nodes.value(child) for _, child in self.nodes.children(node)))
        empty = node is None or not self.nodes.db.execute(
            'SELECT 1 FROM json_nodes WHERE parent=? LIMIT 1', (node,)).fetchone()
        error = self._tree_error(node, entry)
        sha = digest([]) if node is None else self.nodes.digest(node, omit_keys=CAPTURE_CLOCKS)
        return error, sha, rows, empty

    def _tree_error(self, node, entry):
        if (not entry.get('tree_complete') or not entry.get('listing_complete')
                or not entry.get('network_success') or entry.get('pending_folder_ids')):
            return 'incomplete_tree'
        if node is None:
            return ''
        db = self.nodes.db
        db.executescript('''
            CREATE TABLE IF NOT EXISTS directory_tree_rows (
                tree INTEGER, key TEXT, node INTEGER, PRIMARY KEY(tree,key)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS directory_tree_checked (tree INTEGER PRIMARY KEY, error TEXT);
            CREATE TABLE IF NOT EXISTS directory_tree_visit (key TEXT PRIMARY KEY) WITHOUT ROWID;
        ''')
        prior = db.execute('SELECT error FROM directory_tree_checked WHERE tree=?', (node,)).fetchone()
        if prior:
            return prior[0]
        def finish(error):
            db.execute('INSERT INTO directory_tree_checked VALUES (?,?)', (node, error))
            return error
        for _, child in self.nodes.children(node):
            row = self.nodes.value(child)
            oid = row.get('object_id')
            if not oid:
                return finish('duplicate_or_missing_object_id')
            try:
                db.execute('INSERT INTO directory_tree_rows VALUES (?,?,?)', (node, json.dumps(oid), child))
            except sqlite3.IntegrityError:
                return finish('duplicate_or_missing_object_id')
        for _, child in self.nodes.children(node):
            current = self.nodes.value(child)
            db.execute('DELETE FROM directory_tree_visit')
            while str(current.get('parent_id')) != '0':
                key = json.dumps(current.get('parent_id'))
                parent_id = db.execute('SELECT node FROM directory_tree_rows WHERE tree=? AND key=?',
                                       (node, key)).fetchone()
                if parent_id is None:
                    return finish('invalid_parent_chain')
                parent = self.nodes.value(parent_id[0])
                if parent.get('type') != 'folder':
                    return finish('invalid_parent_chain')
                try:
                    db.execute('INSERT INTO directory_tree_visit VALUES (?)', (key,))
                except sqlite3.IntegrityError:
                    return finish('invalid_parent_chain')
                if current.get('relative_path') != parent.get('relative_path', '')+'/'+current.get('name', ''):
                    return finish('invalid_parent_path')
                current = parent
            if current.get('relative_path') != current.get('name'):
                return finish('invalid_root_path')
        return finish('')


class _Names:
    def __init__(self, spool, namespace):
        self.spool, self.namespace = spool, namespace

    def get(self, key, default=None):
        if not self.spool.contains(self.namespace, key):
            return default
        return [self.spool.get(self.namespace, key)]


class _Evidence:
    def __init__(self, spool, platform, role):
        self.spool, self.platform, self.role = spool, platform, role

    def get(self, key, default=()):
        encoded = json.dumps(key, ensure_ascii=False, separators=(',', ':'))
        # The relation result itself is budgeted; its evidence must fit one
        # record, otherwise fail rather than accumulate an unlimited list.
        rows = []
        size = 2
        for body, in self.spool.connection.execute(
                'SELECT body FROM directory_identity WHERE platform=? AND role=? AND lookup=? ORDER BY ordinal',
                (self.platform, self.role, encoded)):
            size += len(body.encode('utf-8'))+1
            if size > self.spool.max_record_bytes:
                raise ValueError('Directory identity evidence exceeds byte budget')
            rows.append(json.loads(body))
        return rows or default


def identity_index(spool, platform, data):
    db = spool.connection
    db.execute('CREATE TABLE IF NOT EXISTS directory_identity '
               '(platform TEXT, role TEXT, lookup TEXT, ordinal INTEGER, body TEXT)')
    db.execute('CREATE INDEX IF NOT EXISTS directory_identity_lookup '
               'ON directory_identity(platform,role,lookup,ordinal)')
    path = data/'release_identity_entries.json'
    if path.is_file():
        for ordinal, entry in enumerate(iter_array(path)):
            if (entry.get('platform') != platform or not entry.get('revid')
                    or not entry.get('url') or not entry.get('wiki_title')):
                continue
            if (entry.get('role') in ('release_name', 'development_name')
                    and entry.get('basis') in ('exact_release_table', 'exact_development_list')):
                role, key = 'release', (entry.get('channel'), entry.get('raw'))
            elif entry.get('role') == 'internal' and entry.get('basis') == 'platform_infobox_internal':
                role, key = 'internal', tuple(entry.get(k) for k in ('channel', 'url', 'wiki_title', 'revid'))
            else:
                continue
            db.execute('INSERT INTO directory_identity VALUES (?,?,?,?,?)',
                       (platform, role, json.dumps(key, ensure_ascii=False, separators=(',', ':')),
                        ordinal, spool.encode(entry)))
    return (_Names(spool, 'directory-base:'+platform), _Evidence(spool, platform, 'release'),
            _Evidence(spool, platform, 'internal'))


def prepare_directories(platform, path, data, spool, source_rows, metadata):
    """Apply the existing pure rules with one directory, owner and tree row live."""
    from ..model import spread_directories
    from ..directory_links import iter_links, attach_links, owner_evidence
    namespace = 'source-versions:'+platform
    directories = 'source-directories:'+platform
    for ordinal, row in enumerate(iter_array(path, ('directories',))):
        spool.put(directories, str(ordinal).zfill(12), row)
    for _, directory in spool.iter_items(directories):
        # spread_directories itself only needs the exact release-list targets.
        import re
        covered = [re.sub(r'[（(][^）)]*[）)]', '', part).strip()
                   for part in re.split(r'[,，]', str(directory.get('release') or ''))]
        for raw in dict.fromkeys(covered):
            if not re.fullmatch(r'\d+(?:\.\d+)+', raw) or not spool.contains(namespace, raw):
                continue
            row = spool.get(namespace, raw)
            spread_directories(platform, {'directories': [directory], 'versions': [row]})
            spool.replace(namespace, raw, row)
    fingerprints = 'directory-fingerprints:'+platform
    for row in source_rows():
        spool.put('directory-base:'+platform, row['v'], row)
        spool.put(fingerprints, row['v'], digest(owner_evidence(row)))
    index = identity_index(spool, platform, data)
    for kind, row in iter_links(platform, (v for _, v in spool.iter_items(directories)), metadata,
                                index, tree_info=metadata.tree_info):
        if kind == 'binding':
            spool.put('directory-bindings:'+platform, row['id'], row)
        else:
            key = str(spool.count('directory-observations:'+platform)).zfill(12)
            spool.put('directory-observations:'+platform, key, row)
    for _, binding in spool.iter_items('directory-bindings:'+platform):
        owner = binding['owner']
        row = spool.get(namespace, owner)
        attach_links(platform, {'versions': [row]}, {'bindings': [binding]},
                     owner_fingerprints={owner: spool.get(fingerprints, owner)})
        spool.replace(namespace, owner, row)
