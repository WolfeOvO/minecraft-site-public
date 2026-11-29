"""Re-apply the frozen archive increment after every daily source repair.

The 225 Omniarchive/iOS-archive records live in an evidence snapshot, not in a
live collector, so `sync.py` drops them on the next full run. This step merges
that snapshot back into java.json/ios.json and recomputes only the derived
catalog fields, with the same assertions the candidate build used. It is
idempotent, offline, and bounded to the two device documents.
"""
from __future__ import annotations

import argparse
import copy
import collections
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = Path('/data/minecraft-site')
if PROJECT.is_dir() and str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))
DEFAULT_SNAPSHOT = Path('/data/minecraft-sources/repairs/snapshots/archive-increment-explicit-targets.json')


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _load(path):
    return json.loads(Path(path).read_bytes())


def _atomic_write(path, obj):
    from repair_pipeline import atomic_json
    atomic_json(Path(path), obj)


def rebuild_catalog(catalog, docs, all_docs):
    """Recompute only counts/derived sets; every other field is preserved."""
    cat = copy.deepcopy(catalog)
    for dev in ('java', 'ios'):
        doc = docs[dev]
        entry = cat['devices'][dev]
        entry['count'] = len(doc['versions'])
        majors = {}
        for v in doc['versions']:
            from minecraft.model import major_for
            majors.setdefault(major_for(dev, v['v']), []).append(v)
        by_major = {x['major']: x for x in entry['majors']}
        for major, versions in majors.items():
            target = by_major.get(major)
            if target is None:
                target = {'major': major, 'count': 0, 'latest': '', 'latest_release': '', 'sources': []}
                entry['majors'].append(target)
                by_major[major] = target
            target['count'] = len(versions)
            target['sources'] = sorted({s for v in versions for s in v.get('sources', [])})
    for source in cat['sources']:
        if source.get('key') in ('iaarchive', 'omniarchive'):
            source['count'] = sum(
                any(o.get('source') == source['key'] for o in v.get('offers', []))
                for document in all_docs.values() for v in document.get('versions', []))
    if not any(x.get('key') == 'omniarchive' for x in cat['sources']):
        cat['sources'].append({'key': 'omniarchive', 'name': 'Omniarchive 历史保存库',
                               'homepage': 'https://omniarchive.net/', 'count': 0,
                               'ok': None, 'error': '', 'last_sync': None,
                               'snapshot_policy': 'retained_public_evidence_snapshot_not_live_sync'})
    return cat


def apply_increment(data_dir, snapshot_path=DEFAULT_SNAPSHOT, devices=('java', 'ios'), dry_run=False):
    data_dir = Path(data_dir)
    snapshot_path = Path(snapshot_path)
    if not snapshot_path.is_file():
        return {'applied': 0, 'skipped': 'snapshot_missing', 'snapshot': str(snapshot_path)}
    sys.path.insert(0, str(HERE))
    import source_repair_archive_increment as adapter

    payload = _load(snapshot_path)
    docs = {dev: _load(data_dir / (dev + '.json')) for dev in devices}
    all_docs = {dev: _load(data_dir / (dev + '.json')) for dev in
                ('java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32', 'stardew')}
    baseline = {dev: _canon(docs[dev]) for dev in devices}
    catalog_before = _load(data_dir / 'catalog.json')

    out, report = adapter.apply(docs, payload)
    assert all(_canon(docs[dev]) == baseline[dev] for dev in devices), 'adapter mutated its input'
    again, report2 = adapter.apply(out, payload)
    assert _canon(again) == _canon(out), 'archive increment is not idempotent'
    assert report2.get('added_offers') == 0

    if report.get('added_offers', 0) == 0 and all(_canon(out[d]) == baseline[d] for d in devices):
        merged = {**all_docs, **out}
        if _canon(rebuild_catalog(catalog_before, out, merged)) == _canon(catalog_before):
            return {'applied': 0, 'idempotent': True, 'added_offers': 0}

    # Every previously present offer/source record must survive.
    for dev in devices:
        old = {v['v']: v for v in docs[dev]['versions']}
        new = {v['v']: v for v in out[dev]['versions']}
        assert set(old) <= set(new)
        for key, before in old.items():
            lost = (collections.Counter(_canon(o) for o in before.get('offers', []))
                    - collections.Counter(_canon(o) for o in new[key].get('offers', [])))
            assert not lost, ('offers lost', dev, key)
        assert {k: v for k, v in docs[dev].items() if k != 'versions'} == \
               {k: v for k, v in out[dev].items() if k != 'versions'}

    merged_all = {**all_docs, **out}
    catalog_after = rebuild_catalog(catalog_before, out, merged_all)
    for old in catalog_before['sources']:
        new = next(x for x in catalog_after['sources'] if x['key'] == old['key'])
        assert {k: v for k, v in old.items() if k != 'count'} == \
               {k: v for k, v in new.items() if k != 'count'}, ('source metadata changed', old['key'])
    for dev in ('android', 'windows', 'edu_uwp', 'edu_win32', 'stardew'):
        assert catalog_after['devices'][dev] == catalog_before['devices'][dev], ('collateral catalog change', dev)
    assert {k: v for k, v in catalog_before.items() if k not in ('devices', 'sources')} == \
           {k: v for k, v in catalog_after.items() if k not in ('devices', 'sources')}

    changed = [dev for dev in devices if _canon(out[dev]) != baseline[dev]]
    result = {'applied': report.get('added_offers', 0), 'devices_changed': changed,
              'java_cards_added': report.get('added_java_cards', 0)}
    if dry_run:
        result['dry_run'] = True
        return result
    for dev in changed:
        _atomic_write(data_dir / (dev + '.json'), out[dev])
    if _canon(catalog_after) != _canon(catalog_before):
        _atomic_write(data_dir / 'catalog.json', catalog_after)
        result['catalog_written'] = True
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data-dir', type=Path, default=Path('/data/minecraft-sources/data'))
    ap.add_argument('--snapshot', type=Path, default=DEFAULT_SNAPSHOT)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    print(json.dumps(apply_increment(args.data_dir, args.snapshot, dry_run=args.dry_run),
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
