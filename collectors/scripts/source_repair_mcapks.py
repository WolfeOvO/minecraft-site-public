"""MCAPKS evidence adapter. Offline, stdlib only, no sync.py import or side effects.

collect(cache_root) accepts the production CACHE root (containing mcapks/).
Raw API and info2 records are preserved; URLs are not rewritten or fetched.
"""
import copy
import hashlib
import html
import json
from pathlib import Path
from urllib.parse import quote

SOURCE = 'mcapks'
SCHEMA = 'mcapks-source-v1'
# Confirmed 全版本 catalog links, not per-version/ABI files. Source-local only.
DIRECTORY_URLS = (
    'https://drive.uc.cn/s/a0911316432c4?public=1',
    'https://drive.uc.cn/s/ff05eab2ed784?public=1',
    'https://pan.baidu.com/s/1UHsMNkuiJZXOeYyaz6oZJw?pwd=KLPZ',
    'https://pan.quark.cn/s/26d1e54c93a4',
    'https://pan.quark.cn/s/d0b96832029e',
    'https://pan.xunlei.com/s/VO79Ia2GS7q5mdCfpjtM0bNTA1?pwd=deq7',
    'https://pan.xunlei.com/s/VO79LM2Bzm3yvCBXkZ-4CI7DA1?pwd=tqvw',
)
ARCH = {'v7a': 'armeabi-v7a', 'v8a': 'arm64-v8a'}


def norm(v):
    parts = str(v).strip().split('.')
    if len(parts) > 1 and parts[0] == '1' and parts[1].isdigit() and int(parts[1]) >= 22:
        parts = parts[1:]
    return '.'.join(str(int(p)) if p.isdigit() else p for p in parts)


def collect(cache_root):
    """Fail closed on incomplete cache; never refresh or guess missing records."""
    root = Path(cache_root) / SOURCE
    def read(name):
        data = (root / name).read_bytes()
        return json.loads(data), hashlib.sha256(data).hexdigest()
    listing, list_hash = read('list.json')
    web_listing, web_hash = read('vslist.json')
    items = listing['data']['versions']
    if not listing.get('success') or len(items) != listing['data']['total']:
        raise ValueError('incomplete API listing')
    if {i['version'] for i in items} != {i['version'] for i in web_listing['message']}:
        raise ValueError('API/web version mismatch')
    records = []
    for item in items:
        ver = item['version']
        api = []
        for typ in ARCH:
            response, digest = read(f'{ver}_{typ}.json')
            d = response.get('data') or {}
            if not response.get('success') or d.get('version') != ver or d.get('type') not in ARCH:
                raise ValueError(f'invalid API response: {ver}/{typ}')
            api.append({'requested_type': typ, 'response': response, 'sha256': digest,
                        'request_url': f'https://mcapks.net/api/get-download.php?version={quote(ver)}&type={typ}'})
        if (root / f'info4/{ver}.json').exists():
            from source_mcapks_web import validate_envelope
            web_raw, digest = read(f'info4/{ver}.json')
            info_key = next(i['info_key'] for i in web_listing['message'] if i['version'] == ver)
            validate_envelope(web_raw, ver, info_key)
            web, web_schema = web_raw['items'], 'info4'
        elif (root / f'info3/{ver}.json').exists():
            web_raw, digest = read(f'info3/{ver}.json')
            info_key = next(i['info_key'] for i in web_listing['message'] if i['version'] == ver)
            if (not isinstance(web_raw, dict) or web_raw.get('schema') != 3
                    or web_raw.get('version') != ver or web_raw.get('info_key') != info_key
                    or not all(o.get('scope') in ('file', 'directory', 'unknown') for o in web_raw.get('items', []))):
                raise ValueError(f'invalid schema3 web cache: {ver}')
            web, web_schema = web_raw['items'], 'info3'
        else:
            web, digest = read(f'info2/{ver}.json')
            web_raw, web_schema = web, 'info2-legacy-unscoped'
            if not isinstance(web, list):
                raise ValueError(f'invalid legacy web cache: {ver}')
        records.append({'version': ver, 'list': item, 'api': api, 'web': web,
                        'web_cache_schema': web_schema, 'web_raw': web_raw, 'web_sha256': digest,
                        'supplemental_links': web_raw.get('supplemental_links', []) if isinstance(web_raw, dict) else []})
    return {'schema': SCHEMA, 'source': SOURCE, 'directory_urls': list(DIRECTORY_URLS),
            'directory_evidence': 'Confirmed 全版本 badges on 0.1.1 info page; UC/Quark directory titles. Hidden v8a modal is not ABI evidence.',
            'list': listing, 'web_list': web_listing,
            'list_sha256': list_hash, 'web_list_sha256': web_hash, 'records': records}


def exact_variants(snapshot):
    """Set of (normalized raw version, actual architecture, exact URL)."""
    blocked = set(snapshot['directory_urls'])
    keys = set()
    for record in snapshot['records']:
        ver = norm(record['version'])
        for a in record['api']:
            d = a['response']['data']
            if d['version'] != record['version'] or d['type'] not in ARCH:
                raise ValueError('API identity mismatch')
            for o in d.get('downloads', []):
                u = html.unescape(o.get('url') or '')
                if u and u not in blocked:
                    keys.add((ver, ARCH[d['type']], u))
        for o in record['web']:
            u = html.unescape(o.get('url') or '')
            if u and u not in blocked and o.get('scope', 'file') == 'file':
                keys.add((ver, o.get('arch', ''), u))
    return keys


def apply(docs, snapshot):
    """Pure source-local repair; retain unknown raw entries, never invent files.

    Requires complete correspondence of exact links. Missing/inconsistent input
    raises ValueError instead of silently emitting a partial repair.
    """
    if snapshot.get('schema') != SCHEMA:
        raise ValueError('unsupported source snapshot schema')
    newdocs = copy.deepcopy(docs)
    rows = newdocs['android']['versions']
    aliases = {}
    by_version = {r['v']: r for r in rows}
    for row in rows:
        meta = row.get('meta', {})
        for alias in [row['v']] + meta.get('aliases', []) + meta.get('merged_builds', []):
            aliases.setdefault(norm(alias), set()).add(row['v'])
    source_keys = {row['v']: {(o.get('arch', ''), html.unescape(o['url']))
                              for o in row.get('offers', [])
                              if o.get('source') == SOURCE
                              and html.unescape(o['url']) not in snapshot['directory_urls']}
                   for row in rows}
    records_by_row = {}
    expected = set()
    for record in snapshot['records']:
        raw = record['version']
        # Use literal MCAPKS provenance first: sync may have already attached
        # the exact raw record to a card, while another source preserves a
        # separate leading-zero identity. Never merge those source records.
        owners = {row['v'] for row in rows if any(
            item.get('version') == raw for item in
            row.get('meta', {}).get(SOURCE, {}).get('records', []))}
        # A stale meta binding can survive a partial-source re-sync: the old
        # card is restored from the previous document (meta included) while the
        # re-run source's offers are not. Bind the record to the unique card
        # that actually holds its complete (actual ABI, literal URL) evidence.
        variants = {(arch, url) for _, arch, url in exact_variants(
            dict(snapshot, records=[record]))}
        # Partial-source rebuilds can drop records AND aliases while retaining
        # this source's exact offers under a different literal card number.
        # Link evidence is source-local; never infer a release equivalence.
        link_owners = {candidate for candidate, keys in source_keys.items()
                       if variants and variants.issubset(keys)}
        if owners:
            holder = owners & link_owners
            if len(owners) == 1 and next(iter(owners)) in link_owners:
                v = next(iter(owners))
            elif len(holder) == 1:
                v = next(iter(holder))
            elif len(link_owners) == 1:
                v = next(iter(link_owners))
            elif len(owners) == 1:
                v = next(iter(owners))
            else:
                raise ValueError(f'ambiguous source provenance: {raw}: {sorted(owners)}')
        elif len(link_owners) > 1:
            raise ValueError(f'ambiguous source links: {raw}: {sorted(link_owners)}')
        elif link_owners:
            v = next(iter(link_owners))
        elif raw in by_version:
            v = raw
        else:
            candidates = aliases.get(norm(raw), set())
            if not candidates:
                raise ValueError(f'missing source version: {raw}')
            if len(candidates) != 1:
                raise ValueError(f'ambiguous source version: {raw}: {sorted(candidates)}')
            v = next(iter(candidates))
        records_by_row.setdefault(v, []).append(record)
        # Bind expected URLs to the same raw record, not an order-dependent
        # normalized-name map that may point at a different source-only row.
        expected.update((v, arch, url) for _, arch, url in exact_variants(
            dict(snapshot, records=[record])))
    blocked = set(snapshot['directory_urls'])
    before, after, removed_rows, remaining_rows, diffs = set(), set(), 0, 0, []
    cleared_sizes = 0
    for row in rows:
        old_offers = row.get('offers', [])
        source_offers = [o for o in old_offers if o.get('source') == SOURCE]
        if not source_offers and row['v'] not in records_by_row:
            continue
        old_keys = {(row['v'], o.get('arch', ''), o['url']) for o in source_offers}
        before.update(old_keys)
        kept = []
        for o in old_offers:
            if o.get('source') != SOURCE:
                kept.append(o)
            elif html.unescape(o['url']) in blocked:
                removed_rows += 1
            else:
                cleared_sizes += o.get('size') is not None
                o['size'] = None
                kept.append(o)
                remaining_rows += 1
        row['offers'] = kept
        # Preserve all existing metadata, including legacy mcapks fields.
        meta = row.setdefault('meta', {}).setdefault(SOURCE, {})
        meta['snapshot_schema'] = SCHEMA
        meta['records'] = copy.deepcopy(records_by_row.get(row['v'], []))
        meta['size_policy'] = 'list.size is version-level raw metadata, not file size'
        meta['directory_urls'] = sorted(blocked)
        row['offer_count'] = len(kept)
        row['sources'] = sorted({o['source'] for o in kept})
        row['providers'] = sorted({o['provider'] for o in kept})
        new_keys = {(row['v'], o.get('arch', ''), o['url']) for o in kept if o.get('source') == SOURCE}
        after.update(new_keys)
        diffs.append({'version': row['v'], 'before_unique': len(old_keys), 'after_unique': len(new_keys),
                      'removed': [list(k[1:]) for k in sorted(old_keys - new_keys)],
                      'added': [list(k[1:]) for k in sorted(new_keys - old_keys)]})
    missing, extra = sorted(expected - after), sorted(after - expected)
    if missing or extra:
        raise ValueError(f'exact variant mismatch: missing={missing[:5]} extra={extra[:5]}')
    report = {'source': SOURCE, 'schema': SCHEMA, 'removed_offer_rows': removed_rows,
              'cleared_file_sizes': cleared_sizes, 'remaining_offer_rows': remaining_rows,
              'remaining_unique_variants': len(after), 'version_count': len({v for v,a,u in after}),
              'missing_expected_variants': missing, 'extra_variants': extra,
              'removed_variants': [list(k) for k in sorted(before - after)],
              'added_variants': [list(k) for k in sorted(after - before)],
              'version_url_diffs': diffs}
    return newdocs, report


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache-root', type=Path, help='production cache root, contains mcapks/')
    ap.add_argument('--snapshot', type=Path, required=True)
    ap.add_argument('--input', type=Path, required=True, help='input android.json')
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--report', type=Path, required=True)
    args = ap.parse_args()
    if args.input.resolve() in {args.output.resolve(), args.snapshot.resolve(), args.report.resolve()}:
        ap.error('output paths must not overwrite input')
    if args.cache_root:
        snapshot = collect(args.cache_root)
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.snapshot.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2)+'\n')
    else:
        snapshot = json.loads(args.snapshot.read_text())
    docs = {'android': json.loads(args.input.read_text())}
    result, report = apply(docs, snapshot)
    report['idempotent'] = apply(result, snapshot)[0] == result
    for path, data in [(args.output, result['android']), (args.report, report)]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if not isinstance(v, list)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
