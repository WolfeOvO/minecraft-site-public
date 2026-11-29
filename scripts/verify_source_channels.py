"""Read-only per-version source audit against exact rendered tab ancestry."""
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import argparse
import io
import json
import re
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from minecraft.channel_contract import extract_channels
from minecraft.config import SOURCE_LABEL
from minecraft.directory_links import digest

DEVICES = ('java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32')


def page_channels(text):
    """Ignore anchor-free object tables, not download controls or source tabs."""
    def compact(match):
        return match[0] if re.search(r'<a\b|data-k=', match[0], re.I) else ''
    text = re.sub(r'<table\b[^>]*class=["\'][^"\']*mc-file-facts-table[^"\']*["\'][^>]*>.*?</table>',
                  compact, text, flags=re.S | re.I)
    start = re.search(r'<h2\b[^>]*>\s*下载(?:<|\s)', text)
    if start:
        end = re.search(r'<h2\b', text[start.end():])
        text = text[start.start():start.end() + end.start()] if end else text[start.start():]
    return extract_channels(text)


def matching_channels(offer, actual):
    """Reject a correct href placed beneath a conflicting selectable dimension.

    Single-option dimensions may be collapsed by the approved renderer. Their
    absence is not a mismatch; an explicit conflicting tab never satisfies one.
    """
    from minecraft.model import split_provider
    from minecraft.config import ARCH_LABEL
    source = offer.get('source') or ''
    label = SOURCE_LABEL.get(source, source)
    provider, variant = split_provider(source, offer)
    compact = lambda text: re.sub(r'\s+', '', text)
    providers = {compact(x) for x in ('夸克网盘', '百度网盘', '123云盘', '猫盘', '光鸭网盘',
                                    '迅雷网盘', 'OneDrive', 'OneDrive世纪互联')}
    variants = {'原版', '去验证版', '多架构版', '精简版', '中文译名修正', '完整'}
    arch = ARCH_LABEL.get(offer.get('arch') or '', offer.get('arch') or '')
    matches = []
    for row in actual:
        if row['source'] != label or row['href'] != offer.get('url'):
            continue
        ancestors = [compact(x) for x in row.get('ancestors', [])[1:]]
        shown_arch = set(ancestors) & {'ARMv7', 'ARMv8', 'ARM64', 'x64', 'x86'}
        shown_provider = set(ancestors) & providers
        shown_variant = set(ancestors) & variants
        if arch and shown_arch and arch not in shown_arch:
            continue
        if compact(provider) in providers and shown_provider and compact(provider) not in shown_provider:
            continue
        if variant in variants and shown_variant and variant not in shown_variant:
            continue
        matches.append(row)
    return matches


def retained_mcdl_targets(document, redirects):
    """Keep saved evidence separate from freshly resolved or unresolved lanes."""
    records = (document.get('source_records') or {}).get('mcdl', [])
    by_resource = {}
    for token, target in redirects.items():
        if not isinstance(target, str) or not target.startswith(('https://', 'http://')):
            continue
        if token.startswith('redacted:mcdl:'):
            parts = token.split(':')
            ids = parts[2:3] if len(parts) == 4 else []
        else:
            parsed = urlsplit(token)
            ids = (parse_qs(parsed.query).get('id') or []) if (
                parsed.hostname == 'api.mc.minebbs.com' and parsed.path == '/api/v1/redirect') else []
        if len(ids) == 1 and ids[0].isdigit():
            by_resource.setdefault(ids[0], set()).add(target)
    for record in records:
        raw = record.get('raw') or {}
        resource = str(record.get('resource_id', raw.get('id', '')))
        lanes = []
        for ordinal, token in enumerate(raw.get('downloadlinks') or [], 1):
            destination = redirects.get(token)
            state = 'no_exact_token_evidence'
            if isinstance(destination, str):
                parsed = urlsplit(destination)
                if (parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username
                        and not parsed.password and destination == destination.strip()
                        and not any(ord(c) < 32 for c in destination)):
                    state = 'resolved'
                elif destination.startswith('dead:'):
                    state = 'previous_resolution_failed'
                else:
                    state = 'invalid_destination'
            lanes.append({'lane': ordinal, 'token_evidence_id': digest(token), 'status': state,
                          'destination': destination if state == 'resolved' else None})
        yield {'resource_id': resource, 'raw_version': record.get('raw_version', raw.get('version', '')),
               'declared_channels': len(raw.get('downloadlinks') or []),
               'retained_targets': sorted(by_resource.get(resource, set())),
               'lane_observations': lanes,
               'unresolved_channel_count': sum(x['status'] != 'resolved' for x in lanes),
               'evidence_scope': 'retained_redirect_evidence_not_fresh_network'}


def catalog_owners(versions, evidence):
    """Locate existing same-source offers, never infer version equivalence.

    A Windows resource may use a package number unlike the catalog label. An
    exact unique complete retained URL set can locate its existing channels;
    this is an audit association, not a new version or artifact identity claim.
    """
    owners = []
    for version in versions:
        offers = [o for o in version.get('offers', []) if o.get('source') == 'mcdl']
        if not offers:
            continue
        meta = (version.get('meta') or {}).get('mcdl') or {}
        if (str(meta.get('id', '')) == evidence['resource_id']
                or any(str(r.get('resource_id', '')) == evidence['resource_id']
                       for r in meta.get('records', []))
                or version['v'] == evidence['raw_version']):
            owners.append(version['v'])
    if owners:
        return sorted(set(owners))
    targets = set(evidence['retained_targets'])
    matches = [v['v'] for v in versions if targets and targets <= {
        o.get('url') for o in v.get('offers', []) if o.get('source') == 'mcdl'}]
    return matches if len(matches) == 1 else []


def audit(data, site, redirects=None, devices=DEVICES, progress=None):
    from minecraft import model, config, file_metadata
    from minecraft.pages import raw_version_slugs
    data, site = Path(data), Path(site)
    model.DATA = config.DATA = data
    file_metadata.cache.cache_clear()
    rows, upstream, inventory = [], [], []
    for dev in devices:
        raw = json.loads((data / (dev + '.json')).read_text())
        with redirect_stdout(io.StringIO()):
            doc = model.load(dev)
        if doc is None:
            raise ValueError('missing platform ' + dev)
        slugs = raw_version_slugs(doc['versions'])
        for record in raw.get('versions', []):
            inventory.append({'platform': dev, 'owner': record['v'],
                              'sources': list(record.get('sources', [])),
                              'offers': len(record.get('offers', []))})
        upstream_rows = list(retained_mcdl_targets(raw, redirects or {}))
        for evidence in upstream_rows:
            evidence['platform'] = dev
            owners = catalog_owners(doc['versions'], evidence)
            evidence['catalog_owners'] = owners
            catalog_urls = {o.get('url') for version in doc['versions'] if version['v'] in owners
                            for o in version.get('offers', []) if o.get('source') == 'mcdl'}
            evidence['missing_catalog_targets'] = [u for u in evidence['retained_targets'] if u not in catalog_urls]

            evidence['status'] = ('missing_catalog_targets' if evidence['missing_catalog_targets'] else
                                  'unresolved_lanes' if evidence['unresolved_channel_count'] else 'retained_targets_accounted')
            upstream.append(evidence)
        checked_pages = 0
        for version in doc['versions']:
            selected = [o for o in version.get('offers', []) if o.get('source') in ('spectro', 'mcdl')]
            if not selected:
                continue
            rel = f"download/{dev}/{model.major_slug(model.major_for(dev, version['v']))}/{slugs[version['v']]}/index.html"
            path = site / rel
            actual = page_channels(path.read_text()) if path.is_file() else []
            for offer in selected:
                label, href = SOURCE_LABEL[offer['source']], offer['url']
                found = matching_channels(offer, actual)
                row = {'platform': dev, 'owner': version['v'], 'source': offer['source'],
                       'provider': offer.get('provider'), 'scope': offer.get('scope'),
                       'arch': offer.get('arch', ''), 'href': href, 'route': rel,
                       'status': 'displayed' if found else ('missing_page' if not path.exists() else 'missing_source_href'),
                       'actual_ancestors': [a['ancestors'] for a in found],
                       'binding_basis': (offer.get('directory_match') or {}).get('basis') or 'retained_catalog_offer'}
                rows.append(row)
            checked_pages += 1
            if progress is not None and checked_pages % 100 == 0:
                progress(dev, checked_pages, rows)
    return {'schema': 1, 'scope': 'selected-platform records; spectro/mcdl catalog-to-static audit; retained upstream evidence',
            'platforms_checked': list(devices),
            'rows': rows, 'upstream': upstream, 'inventory': inventory,
            'counts': dict(Counter(r['status'] for r in rows)),
            'unadapted_sources': sorted({s for r in inventory for s in r['sources']} - {'spectro', 'mcdl'}),
            'inputs': {p.name: digest(json.loads(p.read_text())) for p in data.glob('*.json')
                       if p.name in {d + '.json' for d in DEVICES} | {'release_identity_entries.json', 'download_file_metadata.json'}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--site', type=Path, required=True)
    parser.add_argument('--redirects', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--devices', nargs='+', choices=DEVICES, default=list(DEVICES))
    args = parser.parse_args()
    redirects = json.loads(args.redirects.read_text()) if args.redirects else {}
    def progress(device, pages, rows):
        snapshot = {'phase': 'in_progress', 'platform': device, 'pages': pages,
                    'counts': dict(Counter(row['status'] for row in rows))}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.with_suffix('.progress.json').write_text(json.dumps(snapshot))
        print('AUDIT_PROGRESS', device, pages, flush=True)
    result = audit(args.data, args.site, redirects, args.devices, progress)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_name('.' + args.output.name + '.new')
    temp.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
    temp.replace(args.output)
    print(json.dumps({'scope': result['scope'], 'rows': len(result['rows']),
                      'counts': result['counts'], 'upstream_resources': len(result['upstream']),
                      'unadapted_sources': result['unadapted_sources']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
