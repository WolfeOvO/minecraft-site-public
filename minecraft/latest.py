"""Latest published evidence index, separate from package/archive records.

Offline CLI consumes the sync's exact-platform Wiki entries and Piston manifest.
No network, downloads, package mutation or historical URL rewriting.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re

DEVELOPMENT = ('beta', 'preview', 'snapshot')


def compile_index(entries, manifest):
    devices = {}
    for dev in ('android', 'ios', 'windows'):
        buckets = {}
        for branch, channels in (('release', ('release',)), ('development', DEVELOPMENT)):
            names = [e for e in entries if e.get('platform') == dev
                     and e.get('role') in ('release_name', 'development_name')
                     and e.get('channel') in channels and e.get('revid')
                     and re.fullmatch(r'\d{4}-\d{2}-\d{2}', e.get('date') or '')]
            if not names:
                continue
            # Dates are platform release dates, never upstream archive/update times.
            e = max(names, key=lambda e: (e['date'], tuple(map(int, re.findall(r'\d+', e['key'])))))
            related = [r for r in entries if r.get('platform') == dev
                       and r.get('wiki_title') == e['wiki_title']
                       and r.get('channel') == e['channel']]
            buckets[branch] = {
                'name': e['raw'], 'channel': e['channel'], 'date': e['date'],
                'keys': sorted({r[k] for r in related for k in ('key', 'raw') if r.get(k)}),
                'internal': sorted({r['raw'] for r in related if r.get('role') == 'internal'}),
                'url': e['url'], 'revid': e['revid'], 'scope': 'platform_exact',
                'revision_time': e.get('revision_time'), 'retrieved_at': e.get('retrieved_at')}
        devices[dev] = buckets
    by_id = {v['id']: v for v in manifest['versions']}
    java = {}
    for branch, pointer, kind in (('release', 'release', 'release'), ('development', 'snapshot', 'snapshot')):
        v = by_id[manifest['latest'][pointer]]
        if v['type'] != kind:
            raise ValueError('Piston latest pointer/type mismatch')
        java[branch] = {'name': v['id'], 'keys': [v['id']], 'channel': kind,
                        'date': v['releaseTime'][:10], 'releaseTime': v['releaseTime'],
                        'url': v['url'], 'sha1': v['sha1'], 'internal': [], 'scope': 'platform_exact'}
    devices['java'] = java
    # Wiki "Windows" is a family-level statement, not Win32/UWP distribution evidence.
    return {'schema': 1, 'devices': devices}


def select_published(versions, dev, release, index):
    evidence = ((index.get('devices') or {}).get(dev) or {}).get('release' if release else 'development')
    if not evidence:
        return None
    expected = ('release',) if release else DEVELOPMENT
    if evidence.get('scope') != 'platform_exact' or evidence.get('channel') not in expected:
        return None
    # Exact identity only: never borrow a prefix package, a sibling-platform build or directory.
    matches = [v for v in versions if v.get('device') == dev and v.get('v') in evidence['keys']
               and not (v.get('meta') or {}).get('wiki_only')]
    matches.sort(key=lambda v: (v['v'] != evidence['name'], v['v']))
    source = next((v for v in matches if v.get('offers')), None)
    result = deepcopy(source) if source else {
        'v': evidence['name'], 'device': dev, 'offers': [], 'sources': [], 'meta': {'wiki_only': True}}
    # v remains the source identity; display_name is presentation-only.
    result.update(channel=evidence['channel'], released=evidence['date'])
    result.setdefault('meta', {}).update(display_name=evidence['name'], latest=deepcopy(evidence))
    result['meta']['latest']['source_archive_released'] = (source or {}).get('released') or ''
    if dev != 'java':
        result['meta']['wiki_page'] = evidence['url']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entries', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = compile_index(json.loads(args.entries.read_text()), json.loads(args.manifest.read_text()))
    for dev in ('java', 'android', 'ios', 'windows'):
        if set(result['devices'][dev]) != {'release', 'development'}:
            raise ValueError(f'incomplete latest evidence: {dev}; previous index must be retained')
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + '.next')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(args.output)


if __name__ == '__main__':
    main()
