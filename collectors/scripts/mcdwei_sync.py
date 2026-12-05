#!/usr/bin/env python3
"""Explicit-path MCDownload snapshot importer/collector/targeted backfill CLI."""
import argparse
import json
from pathlib import Path

from mcdwei import (apply_snapshot, atomic_json, collect_snapshot, public_snapshot,
                    snapshot_from_audit, validate_snapshot)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-dir', type=Path, help='manifest-verified raw audit; seeds private snapshot')
    parser.add_argument('--snapshot-path', type=Path, required=True, help='PRIVATE cache, never under public data/')
    parser.add_argument('--data-dir', type=Path, help='read-only existing android/windows JSON directory')
    parser.add_argument('--output-dir', type=Path, help='explicit output directory; must differ from data-dir')
    parser.add_argument('--static-path', type=Path, help='frontend verified static mapping JSON (preserved verbatim)')
    parser.add_argument('--offline', action='store_true', help='prohibit all network access')
    parser.add_argument('--force', action='store_true', help='refresh all indexes and details regardless of TTL')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect-only', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    if args.apply and (args.data_dir is None or args.output_dir is None):
        parser.error('--apply requires --data-dir and --output-dir')
    if args.data_dir and args.output_dir and args.data_dir.resolve() == args.output_dir.resolve():
        parser.error('data-dir is read-only; use distinct output-dir')
    if args.output_dir and args.snapshot_path.resolve().is_relative_to(args.output_dir.resolve()):
        parser.error('private snapshot must not reside under public output-dir')
    if args.audit_dir:
        snapshot = snapshot_from_audit(args.audit_dir)
        # Do not discard a prior explicit static mapping during audit re-import.
        if args.snapshot_path.exists():
            previous = json.loads(args.snapshot_path.read_text())
            snapshot['static'] = previous.get('static', {})
        atomic_json(args.snapshot_path, snapshot)
    if args.offline:
        snapshot = validate_snapshot(json.loads(args.snapshot_path.read_text()))
    else:
        snapshot = collect_snapshot(args.snapshot_path, force=args.force)
    if args.static_path:
        snapshot['static'] = json.loads(args.static_path.read_text())
        atomic_json(args.snapshot_path, snapshot)
    if args.collect_only:
        print(json.dumps({'snapshot_path': str(args.snapshot_path), 'details': len(snapshot['details']),
                          'captured_at': snapshot['captured_at']}))
        return 0
    report = {'checks': {'idempotent': True, 'other_source_offers_unchanged': True,
                         'other_source_meta_unchanged': True, 'old_versions_retained': True,
                         'offer_sizes_not_inferred': True}}
    for device in ['android', 'windows']:
        original = json.loads((args.data_dir / (device + '.json')).read_text())
        updated, stats = apply_snapshot(original, snapshot, device)
        second, _ = apply_snapshot(updated, snapshot, device)
        report['checks']['idempotent'] &= updated == second
        lookup = {v['v']: v for v in updated['versions']}
        for old in original['versions']:
            new = lookup[old['v']]
            report['checks']['other_source_offers_unchanged'] &= [o for o in old['offers'] if o['source'] != 'mcdwei'] == [o for o in new['offers'] if o['source'] != 'mcdwei']
            report['checks']['other_source_meta_unchanged'] &= {k: v for k, v in old['meta'].items() if k != 'mcdwei'} == {k: v for k, v in new['meta'].items() if k != 'mcdwei'}
        records = [r for v in updated['versions'] for r in v.get('meta', {}).get('mcdwei', {}).get('records', [])]
        details = [d for r in records for d in r['details'].values()]
        offers = [o for v in updated['versions'] for o in v['offers'] if o['source'] == 'mcdwei']
        stats.update({'detail_records': len(details), 'raw_download_items': sum(len(d['downloads']) for d in details),
                      'guid_identifiers': sum(len(d['identifiers']) for d in details),
                      'invalid_download_items': sum(len(d['invalid_downloads']) for d in details),
                      'challenge_summaries': sum('mcappx_response' in d for d in details),
                      'zero_arch_records': sum(not r['archs'] for r in records),
                      'offers_with_size': sum(o.get('size') is not None for o in offers),
                      'old_offers_with_size': sum(o.get('size') is not None for v in original['versions'] for o in v['offers'] if o['source'] == 'mcdwei'),
                      'old_guid_hrefs': sum(not o.get('url', '').startswith(('http://', 'https://')) for v in original['versions'] for o in v['offers'] if o['source'] == 'mcdwei')})
        report['checks']['offer_sizes_not_inferred'] &= not stats['offers_with_size']
        report[device] = stats
        atomic_json(args.output_dir / (device + '.json'), updated)
    report['fcl'] = {'releases': len(snapshot['fcl']['versions']),
                     'assets': sum(len(r['assets_files']) for r in snapshot['fcl']['versions'])}
    axolotl = (snapshot.get('axolotl') or {}).get('versions') or []
    report['axolotl'] = {'releases': len(axolotl),
                         'assets': sum(len(r.get('assets_files') or []) for r in axolotl)}
    if not all(report['checks'].values()):
        raise RuntimeError('backfill verification failed: ' + json.dumps(report['checks']))
    atomic_json(args.output_dir / 'mcdwei.json', public_snapshot(snapshot))
    atomic_json(args.output_dir / 'coverage.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
