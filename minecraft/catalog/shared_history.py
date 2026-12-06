"""Merge reviewed FCL releases using URL owners on disk, not a payload copy."""
from pathlib import Path
import tempfile

from .history import merge_fcl_history
from .json_spool import JsonSpool
from .streaming import iter_array, read_metadata


def merge_fcl_nodes(spool, path):
    path = Path(path)
    if not path.is_file():
        return False
    header = read_metadata(path, exclude=('releases',))
    if header.get('schema_version') != 1 or header.get('kind') != 'historical-fcl-releases':
        raise ValueError('Versioned FCL history required')
    tree = JsonSpool(spool)
    namespace = 'source:mcdwei.json'
    if not tree.contains(namespace):
        with tempfile.TemporaryDirectory(prefix='fcl-input-', dir=spool.path.parent) as folder:
            empty = Path(folder)/'empty.json'
            empty.write_text('{}', encoding='utf-8')
            tree.import_file(namespace, empty)
    root = tree.at(namespace)
    try:
        fcl = tree.child(root, 'fcl')
    except KeyError:
        fcl = tree.add_child(root, 'fcl', {})
    try:
        versions = tree.child(fcl, 'versions')
    except KeyError:
        versions = tree.add_child(fcl, 'versions', [])
    if tree.kind(versions) != 'array':
        raise ValueError('FCL release collection must be an array')
    db = spool.connection
    db.execute('CREATE TABLE fcl_release_owners (url TEXT PRIMARY KEY, node INTEGER) WITHOUT ROWID')
    count = 0
    for _, current in tree.children(versions):
        url = tree.value(tree.child(current, 'github_url'), max_bytes=2*1024**2)
        # Match the legacy last-owner lookup without deleting an observation.
        db.execute('INSERT OR REPLACE INTO fcl_release_owners VALUES (?,?)', (url, current))
        count += 1
    for old in iter_array(path, ('releases',)):
        prior = db.execute('SELECT node FROM fcl_release_owners WHERE url=?', (old['github_url'],)).fetchone()
        current = [] if prior is None else [tree.value(prior[0])]
        merged = merge_fcl_history({'mcdwei.json': {'fcl': {'versions': current}}},
                                  {**header, 'releases': [old]}, in_place=True)
        value = merged['mcdwei.json']['fcl']['versions'][0]
        if prior is None:
            node = tree.add_child(versions, str(count), value)
            db.execute('INSERT INTO fcl_release_owners VALUES (?,?)', (old['github_url'], node))
            count += 1
        else:
            tree.replace(prior[0], value)
    return True
