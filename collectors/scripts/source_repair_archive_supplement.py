"""Replay evidence-bound archive additions; preserve original version identities."""
from copy import deepcopy
import re
from urllib.parse import unquote, urlsplit

SOURCE_KEYS = {'Internet Archive': 'iaarchive', 'Floating Trees': 'floatingtrees',
               'GitHub / FreezzeYT': 'github_mcpe_archive',
               'Effently public R2 mirror': 'effently_archive'}
NEW_KEYS = {'floatingtrees', 'github_mcpe_archive'}


def _source(candidate):
    label = candidate['source']
    if label not in SOURCE_KEYS:
        raise ValueError('Unknown archive source')
    value = candidate['url']
    if not isinstance(value, str) or value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Invalid literal archive URL')
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Invalid archive URL components')
    name = candidate['name']
    if not isinstance(name, str) or not name.endswith('.apk'):
        raise ValueError('APK file path required')
    if label == 'Internet Archive':
        item = candidate.get('item') or candidate.get('archive_item')
        allowed=('mcpe-apk','mcpe-archive','minecraft-pe-1.2.02-beta','minecraft-apk-archive',
                 'minecraft-pe-betacoll-from-1.2.13.11','com.mojang.minecraftpe-1.12.1.1',
                 'minecraft-version-1.19.20.24','minecraft-version-1.19.20.22','minecraft-version-1.19.20.20',
                 'minecraft-bedrock-edition-beta-by-mojang','minecraft-pe-v-1.19.30.23-beta',
                 'minecraft-1.18.10.04_202204')
        if item not in allowed or parsed.hostname != 'archive.org':
            raise ValueError('Unapproved Internet Archive item')
        if unquote(parsed.path) != '/download/' + item + '/' + name:
            raise ValueError('Archive file path mismatch')
    elif label == 'Floating Trees':
        if parsed.hostname != 'download.floatingtrees.stary.pc.pl' or unquote(parsed.path) != '/minecraft/bedrock/' + name:
            raise ValueError('Floating Trees path mismatch')
    elif label == 'Effently public R2 mirror':
        if parsed.hostname != 'pub-972799f299f348e882a2d0171f4478a9.r2.dev' or unquote(parsed.path) != '/versions/' + name:
            raise ValueError('Effently public inventory path mismatch')
    else:
        if parsed.hostname != 'raw.githubusercontent.com' or unquote(parsed.path) != '/FreezzeYT/McpeArchive/main/' + name:
            raise ValueError('GitHub file path mismatch')
    size = candidate.get('size')
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise ValueError('Missing exact file size')
    for key, width in (('sha1', 40), ('md5', 32), ('sha256', 64)):
        digest = candidate.get(key)
        if digest and (not isinstance(digest, str) or not re.fullmatch('[a-fA-F0-9]{' + str(width) + '}', digest)):
            raise ValueError('Invalid literal ' + key)
    return SOURCE_KEYS[label]


def apply(docs, snapshot):
    if snapshot.get('schema') != 1 or not isinstance(snapshot.get('records'), list):
        raise ValueError('Invalid archive supplement schema')
    out = deepcopy(docs)
    report = {'added_offers': 0, 'matched_version_records': 0, 'matched_artifacts': 0,
              'skipped_missing_versions': [], 'skipped_stale_bindings': [], 'sources': {}}
    by_version = {v['v']: v for v in out.get('android', {}).get('versions', [])}
    matched_versions = set()
    seen_records = set()
    for row in snapshot['records']:
        key = (row['raw_version'], row['internal_code'], row['arch'], row['variant'])
        if key in seen_records:
            raise ValueError('Duplicate bound archive artifact')
        seen_records.add(key)
        version = by_version.get(row['raw_version'])
        if version is None:
            report['skipped_missing_versions'].append(row['raw_version'])
            continue
        offers = version.get('offers', [])
        bound = [o for o in offers if o.get('source') == 'mcarc_static'
                 and o.get('url') in row['original_urls']
                 and str((o.get('artifact') or {}).get('内部版本号', '')) == row['internal_code']
                 and o.get('arch', '') == row['arch']
                 and o.get('variant', 'ordinary') == row['variant']]
        if not bound:
            report['skipped_stale_bindings'].append(list(key))
            continue
        matched_versions.add(version['v'])
        report['matched_artifacts'] += 1
        for candidate in row['candidates']:
            source = _source(candidate)
            size = candidate['size']
            code = row['internal_code']
            meta = {k: deepcopy(v) for k, v in candidate.items() if k not in ('arch',)}
            meta.update(verification=candidate.get('verification', 'archive_metadata_only'),
                        source_raw_version=row['raw_version'], source_internal_code=code,
                        source_variant=row['variant'], source_arch=row['arch'],
                        original_urls=sorted(o['url'] for o in bound),
                        full_apk_hash_verified=False, signature_verified=False)
            sha1 = candidate.get('sha1') or ''
            minimum = (bound[0].get('artifact') or {}).get('最低安卓版本', '')
            provider = ('Internet Archive · ' + (candidate.get('item') or candidate.get('archive_item'))
                        if source == 'iaarchive' else 'Floating Trees' if source == 'floatingtrees'
                        else 'Effently' if source == 'effently_archive' else 'GitHub · FreezzeYT')
            provider += ' · ' + code
            offer = {'source': source, 'provider': provider, 'kind': 'direct', 'url': candidate['url'],
                     'arch': row['arch'], 'size': size, 'checksum_type': 'sha1' if sha1 else '',
                     'checksum': sha1, 'sha1': sha1, 'md5': candidate.get('md5') or '',
                     'sha256': candidate.get('sha256') or '', 'scope': 'file', 'password': '',
                     'note': '档案保存副本', 'variant': row['variant'], 'rawVersion': row['raw_version'],
                     'filename_raw': candidate['name'],
                     'artifact': {'内部版本号': code, **({'最低安卓版本': minimum} if minimum else {})},
                     'sourceURL': candidate['provenance_url'], 'source_metadata': meta,
                     'identity_status': 'manifest_checked' if 'manifest_abi_checked' in meta['verification'] else 'source_code_matched'}
            existing = next((o for o in offers if o.get('source') == source and o.get('url') == offer['url']
                             and o.get('arch', '') == offer['arch'] and o.get('variant', 'ordinary') == row['variant']), None)
            if existing is None:
                offers.append(offer)
                report['added_offers'] += 1
            elif existing.get('source_metadata', {}).get('source_internal_code') == code:
                existing.update(offer)
            else:
                raise ValueError('Archive URL already bound to a different identity')
            report['sources'].setdefault(source, set()).add(version['v'])
        version['offers'] = offers
    report['matched_version_records'] = len(matched_versions)
    report['sources'] = {k: len(v) for k, v in report['sources'].items()}
    report['skipped_missing_versions'] = sorted(set(report['skipped_missing_versions']))
    return out, report


def update_catalog(catalog, docs, snapshot):
    """Register actual fetched source snapshots without inventing refresh success."""
    result = deepcopy(catalog)
    rows = result.setdefault('sources', [])
    for item in snapshot.get('sources', []):
        if item.get('key') not in ('floatingtrees', 'github_mcpe_archive', 'effently_archive'):
            raise ValueError('Unexpected archive source catalog entry')
        source = next((x for x in rows if x.get('key') == item['key']), None)
        value = deepcopy(item)
        value['count'] = len({v['v'] for v in docs.get('android', {}).get('versions', [])
                              if any(o.get('source') == item['key'] for o in v.get('offers', []))})
        if source is None:
            rows.append(value)
        else:
            source.update(value)
    return result
