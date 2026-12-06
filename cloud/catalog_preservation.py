"""Read-only v1/v2 preservation checks with record and literal-tree disk indices.

Only current records, bounded leaves and container frames stay in memory. The
Merkle encoding is deliberately independent of the writer's JSON serialization:
object key order is insignificant, array ordinals and scalar types are not.
This checker does not replace DOM or original-source evidence acceptance.
"""
from pathlib import Path
import hashlib
import json
import math
import sqlite3
import tempfile

from minecraft.catalog.store import CatalogStore
from minecraft.catalog.streaming import iter_array, read_metadata, _scalar


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _container(kind, children):
    sha = hashlib.sha256((kind + '\n').encode())
    count = 0
    for key, child in children:
        if kind == 'array' and key != str(count):
            raise ValueError('Noncontiguous preservation array ordinal')
        sha.update((_encoded(key) + ':' + child + '\n').encode('utf-8'))
        count += 1
    sha.update(('end:' + str(count)).encode())
    return sha.hexdigest()


def _value(value):
    if isinstance(value, dict):
        return _container('object', ((key, _value(value[key])) for key in sorted(value)))
    if isinstance(value, list):
        return _container('array', ((str(n), _value(item)) for n, item in enumerate(value)))
    if value is not None and not isinstance(value, (str, bool, int, float)):
        raise ValueError('Not a JSON scalar')
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Nonfinite preservation scalar')
    return hashlib.sha256(('scalar:' + _encoded(value)).encode('utf-8')).hexdigest()


def _sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _v1_path(store, name, *, platform=False):
    field = 'platforms' if platform else 'payloads'
    descriptor = store.manifest[field].get(name)
    if descriptor is None:
        raise ValueError('Requested preservation namespace is absent: ' + name)
    relative = name + '.json' if platform else 'payloads/' + name
    path = store.root/relative
    if (descriptor['file'] != relative or path.is_symlink() or not path.is_file()
            or path.stat().st_size != descriptor['bytes'] or _sha(path) != descriptor['sha256']):
        raise ValueError('Legacy preservation input differs from manifest: ' + name)
    return path


def _raw_digest(path, db):
    """Strict event ingestion; fold children on disk, not in a Python tree."""
    import ijson
    db.execute('DROP TABLE IF EXISTS preservation_nodes')
    db.execute('CREATE TABLE preservation_nodes (id INTEGER PRIMARY KEY, parent INTEGER, '
               'key TEXT, ordinal INTEGER, kind TEXT, sha TEXT, UNIQUE(parent,key))')
    db.execute('CREATE INDEX preservation_order ON preservation_nodes(parent,ordinal)')
    stack = [];root = None
    with Path(path).open('rb') as stream:
        for event, value in ijson.basic_parse(stream, use_float=False):
            if event == 'map_key':
                if not stack or stack[-1]['kind'] != 'object' or stack[-1]['pending'] is not None:
                    raise ValueError('Unexpected preservation object key')
                stack[-1]['pending'] = value
                continue
            if event in ('end_map', 'end_array'):
                frame = stack.pop()
                kind = 'object' if event == 'end_map' else 'array'
                if frame['kind'] != kind or frame['pending'] is not None:
                    raise ValueError('Conflicting preservation container')
                order = 'key' if kind == 'object' else 'ordinal'
                sha = _container(kind, db.execute('SELECT key,sha FROM preservation_nodes '
                    'WHERE parent=? ORDER BY ' + order, (frame['id'],)))
                db.execute('UPDATE preservation_nodes SET sha=? WHERE id=?', (sha, frame['id']))
                continue
            if event not in ('start_map', 'start_array', 'string', 'number', 'boolean', 'null'):
                raise ValueError('Unexpected preservation event')
            parent = stack[-1] if stack else None
            if parent is None and root is not None:
                raise ValueError('Extra preservation JSON document')
            ordinal = parent['count'] if parent else 0
            key = (parent['pending'] if parent['kind'] == 'object' else str(ordinal)) if parent else ''
            if key is None:
                raise ValueError('Missing preservation object key')
            kind = 'object' if event == 'start_map' else 'array' if event == 'start_array' else 'scalar'
            sha = _value(_scalar(value)) if kind == 'scalar' else None
            cursor = db.execute('INSERT INTO preservation_nodes VALUES (NULL,?,?,?,?,?)',
                (parent['id'] if parent else None, key, ordinal, kind, sha))
            node = cursor.lastrowid
            if root is None:root = node
            if parent:
                parent['count'] += 1;parent['pending'] = None
            if kind != 'scalar':
                stack.append({'id': node, 'kind': kind, 'pending': None, 'count': 0})
    if root is None or stack:
        raise ValueError('Incomplete preservation document')
    result = db.execute('SELECT sha FROM preservation_nodes WHERE id=?', (root,)).fetchone()[0]
    db.execute('DROP TABLE preservation_nodes')
    return result


def _tree_digest(store, namespace, db):
    """Compare every expanded node/key block, including unreachable extras."""
    db.execute('CREATE TABLE preservation_tree (path TEXT PRIMARY KEY, body TEXT, visited INTEGER) WITHOUT ROWID')
    db.execute('CREATE TABLE preservation_keys (parent TEXT, ordinal INTEGER, key TEXT, '
               'PRIMARY KEY(parent,ordinal), UNIQUE(parent,key)) WITHOUT ROWID')
    try:
        for key, row in store.iter_payload(namespace):
            if key.startswith('node:'):
                pointer = json.loads(key[5:])
                if not isinstance(pointer, list) or not all(isinstance(k, str) for k in pointer):
                    raise ValueError('Invalid tree node pointer')
                db.execute('INSERT INTO preservation_tree VALUES (?,?,0)', (_encoded(pointer), _encoded(row)))
            elif key.startswith('keys:'):
                pointer, number = key[5:].rsplit(':', 1)
                pointer = json.loads(pointer)
                if not isinstance(pointer, list) or not all(isinstance(k, str) for k in pointer):
                    raise ValueError('Invalid tree key pointer')
                if not number.isdigit() or str(int(number)) != number:
                    raise ValueError('Invalid tree key block ordinal')
                keys = row['keys']
                if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
                    raise ValueError('Invalid tree key block')
                for offset, child in enumerate(keys):
                    if not isinstance(child, str):raise ValueError('Nonliteral tree key')
                    db.execute('INSERT INTO preservation_keys VALUES (?,?,?)',
                               (_encoded(pointer), int(number)*128+offset, child))
            else:
                raise ValueError('Unregistered literal-tree record')
        def visit(pointer):
            path = _encoded(pointer)
            found = db.execute('SELECT body,visited FROM preservation_tree WHERE path=?', (path,)).fetchone()
            if found is None or found[1]:raise ValueError('Missing or repeated literal-tree node')
            db.execute('UPDATE preservation_tree SET visited=1 WHERE path=?', (path,))
            row = json.loads(found[0]);kind = row.get('kind')
            count, minimum, maximum = db.execute('SELECT COUNT(*),MIN(ordinal),MAX(ordinal) '
                                                'FROM preservation_keys WHERE parent=?', (path,)).fetchone()
            if kind == 'value':
                if count:raise ValueError('Value node owns expanded keys')
                return _value(row['value'])
            if (kind not in ('object', 'array') or type(row.get('count')) is not int
                    or row['count'] < 0 or row.get('key_block_size') != 128
                    or count != row['count'] or count and (minimum != 0 or maximum != count-1)):
                raise ValueError('Incomplete literal-tree keys')
            order = 'key' if kind == 'object' else 'ordinal'
            return _container(kind, ((key, visit(pointer+[key])) for key, in db.execute(
                'SELECT key FROM preservation_keys WHERE parent=? ORDER BY ' + order, (path,))))
        result = visit([])
        if db.execute('SELECT 1 FROM preservation_tree WHERE visited=0 LIMIT 1').fetchone():
            raise ValueError('Unreachable literal-tree node')
        if db.execute('SELECT 1 FROM preservation_keys AS k WHERE NOT EXISTS '
                      '(SELECT 1 FROM preservation_tree AS t WHERE t.path=k.parent) LIMIT 1').fetchone():
            raise ValueError('Unreachable literal-tree keys')
        return result
    finally:
        db.execute('DROP TABLE preservation_keys');db.execute('DROP TABLE preservation_tree')


def _payload_digest(store, name, db):
    index = store._v2()._payload_index(name)
    if index['kind'] == 'small-payload-index':return _value(store.small_payload(name))
    metadata = store.payload_metadata(name)
    if metadata.get('layout') == 'literal-tree-v1':return _tree_digest(store, name, db)
    db.execute('CREATE TABLE preservation_records (key TEXT PRIMARY KEY, ordinal INTEGER, sha TEXT) WITHOUT ROWID')
    try:
        total = 0
        for key, value in store.iter_payload(name):
            if index['collection_type'] == 'array' and key != str(total):
                raise ValueError('Preservation payload array ordinal mismatch')
            db.execute('INSERT INTO preservation_records VALUES (?,?,?)', (key, total, _value(value)))
            total += 1
        order = 'ordinal' if index['collection_type'] == 'array' else 'key'
        collection = _container(index['collection_type'], db.execute(
            'SELECT key,sha FROM preservation_records ORDER BY ' + order))
        if index['root_key'] is None:
            if metadata:raise ValueError('Unregistered record-only payload metadata')
            return collection
        fields = {key: _value(value) for key, value in metadata.items()}
        if index['root_key'] in fields:raise ValueError('Conflicting payload root key')
        fields[index['root_key']] = collection
        return _container('object', ((key, fields[key]) for key in sorted(fields)))
    finally:
        db.execute('DROP TABLE preservation_records')


def compare_catalogs(before, after, *, output, platforms=None, payloads=None, verify=True):
    """Compare exact version records and shared payloads; never recreate v1 trees.

    Explicit subsets are reported as subsets. Platform envelopes and external
    platform evidence are a separate acceptance scope, not implicitly certified.
    """
    old, new = CatalogStore(before), CatalogStore(after)
    if old.manifest['schema_version'] != 1 or new.manifest['schema_version'] != 2:
        raise ValueError('Preservation requires explicit v1 -> v2 snapshots')
    chosen_platforms = tuple(old.manifest['platforms']) if platforms is None else tuple(platforms)
    chosen_payloads = tuple(old.manifest.get('payloads', {})) if payloads is None else tuple(payloads)
    if len(set(chosen_platforms)) != len(chosen_platforms) or len(set(chosen_payloads)) != len(chosen_payloads):
        raise ValueError('Duplicate preservation namespace')
    for names, field in ((chosen_platforms, 'platforms'), (chosen_payloads, 'payloads')):
        for name in names:
            if name not in old.manifest.get(field, {}) or name not in new.manifest.get(field, {}):
                raise ValueError('Requested preservation namespace is absent: ' + name)
    output = Path(output);output.mkdir(parents=True, exist_ok=False)
    result = {'success': True, 'scope': 'exact canonical version records and requested shared payloads',
              'not_covered': ['platform envelopes/external evidence', 'DOM/rendering', 'publication'],
              'before_revision': old.revision, 'after_revision': new.revision,
              'verifier_sha256': _sha(__file__), 'platforms': {}, 'payloads': {}}
    if verify:
        checked = new.verify_all()
        result['integrity'] = {'success': checked['success'], 'verified_parts': len(checked['verified_parts'])}
    with tempfile.TemporaryDirectory(prefix='catalog-preservation-', dir=output.parent) as folder:
        db = sqlite3.connect(str(Path(folder)/'comparison.sqlite'))
        try:
            db.execute('PRAGMA cache_size=-2048');db.execute('PRAGMA temp_store=FILE')
            db.execute('CREATE TABLE compared (id TEXT PRIMARY KEY, sha TEXT, seen INTEGER) WITHOUT ROWID')
            with (output/'differences.jsonl').open('x', encoding='utf-8') as differences:
                def emit(row):differences.write(_encoded(row)+'\n')
                for platform in chosen_platforms:
                    path = _v1_path(old, platform, platform=True)
                    counters = {'count': 0, 'missing': 0, 'extra': 0, 'different': 0}
                    for row in iter_array(path, ('versions',)):
                        db.execute('INSERT INTO compared VALUES (?,?,0)', (row['version_id'], _value(row)))
                        counters['count'] += 1
                    for row in new.iter_versions(platform):
                        ident = row['version_id'];actual = _value(row)
                        expected = db.execute('SELECT sha FROM compared WHERE id=?', (ident,)).fetchone()
                        if expected is None:
                            counters['extra'] += 1;emit({'platform': platform, 'id': ident, 'extra': True})
                        else:
                            db.execute('UPDATE compared SET seen=1 WHERE id=?', (ident,))
                            if expected[0] != actual:
                                counters['different'] += 1
                                emit({'platform': platform, 'id': ident, 'v': row['v'],
                                      'before': expected[0], 'after': actual})
                    for ident, in db.execute('SELECT id FROM compared WHERE seen=0'):
                        counters['missing'] += 1;emit({'platform': platform, 'id': ident, 'missing': True})
                    counters['success'] = not any(counters[k] for k in ('missing', 'extra', 'different'))
                    result['platforms'][platform] = counters
                    result['success'] &= counters['success']
                    db.execute('DELETE FROM compared');db.commit()
                for name in chosen_payloads:
                    expected = _raw_digest(_v1_path(old, name), db)
                    actual = _payload_digest(new, name, db)
                    row = {'success': expected == actual, 'before': expected, 'after': actual}
                    result['payloads'][name] = row;result['success'] &= row['success']
                    if not row['success']:emit({'payload': name, **row})
                    db.commit()
        finally:
            db.close()
    result['read_stats'] = new.read_stats()
    (output/'summary.json').write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)+'\n', encoding='utf-8')
    return result
