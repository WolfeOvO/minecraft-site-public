"""Expose exact raw source records on an existing literal Android leaf.

This is render-time projection, not version merging. Historical source owners,
raw JSON, offers and leaf names remain untouched. Only source-local evidence
can carry that source's offers; a numeric normalization is never evidence.
"""
from copy import deepcopy
from collections import defaultdict
import json
from urllib.parse import urlsplit

from .release_identity import _ordinary

_ARCH = {'v7a': 'armeabi-v7a', 'v8a': 'arm64-v8a'}


def _url(value):
    if not isinstance(value, str) or value != value.strip() or any(ord(c) < 32 for c in value):
        return False
    parsed = urlsplit(value)
    return parsed.scheme in ('http', 'https') and bool(parsed.hostname) and not parsed.username and not parsed.password


def _records(version):
    """Yield source/raw/records with exact file ownership witnesses."""
    meta = version.get('meta') or {}
    mcapks = meta.get('mcapks') or {}
    blocked = set(mcapks.get('directory_urls') or [])
    for record in mcapks.get('records') or []:
        raw = record.get('version')
        if not isinstance(raw, str) or not raw:
            continue
        keys = {(item.get('arch') or '', item.get('url'))
                for item in record.get('web') or [] if item.get('scope') == 'file'}
        for api in record.get('api') or []:
            response = api.get('response') or {}
            data = response.get('data') or {}
            if response.get('success') is True and data.get('version') == raw and data.get('type') in _ARCH:
                keys.update((_ARCH[data['type']], item.get('url')) for item in data.get('downloads') or [])
        offers = [offer for offer in version.get('offers') or []
                  if offer.get('source') == 'mcapks' and offer.get('scope') in ('file', 'package')
                  and _url(offer.get('url')) and offer['url'] not in blocked
                  and (offer.get('arch') or '', offer['url']) in keys]
        if offers:
            yield 'mcapks', raw, offers, [record]
    raw = (meta.get('mcarc') or {}).get('raw')
    if isinstance(raw, str) and raw:
        offers = [offer for offer in version.get('offers') or []
                  if offer.get('source') == 'mcarc' and offer.get('scope') in ('file', 'package')
                  and _url(offer.get('url'))
                  and (offer.get('source_identity') or {}).get('raw_version') == raw]
        if offers:
            yield 'mcarc', raw, offers, []


def attach(platform, document):
    """Attach only to an exact existing ordinary raw identity, once per offer."""
    if platform != 'android':
        return []
    versions = document.get('versions') or []
    destinations = {}
    for version in versions:
        destinations.setdefault(version['v'], []).append(version)
    # Plan before mutation: appended source records cannot become new donors.
    plans = []
    for donor in versions:
        if donor.get('device') != platform or not _ordinary(donor):
            continue
        for source, raw, offers, records in _records(donor):
            targets = destinations.get(raw) or []
            if len(targets) != 1:
                continue
            target = targets[0]
            if (target is donor or target.get('device') != platform or not _ordinary(target)
                    or target.get('channel') not in ('release', 'beta', 'preview')
                    or target.get('channel') != donor.get('channel')):
                continue
            plans.append((target, donor, source, raw, offers, records))
    owners = defaultdict(set)
    for target, donor, source, raw, offers, records in plans:
        owners[(target['v'], source, raw)].add(donor['v'])
    report = []
    canonical = lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False)
    for target, donor, source, raw, offers, records in plans:
        if len(owners[(target['v'], source, raw)]) != 1:
            continue
        existing = {canonical(o) for o in target.get('offers') or []}
        added = 0
        for offer in offers:
            if canonical(offer) in existing:
                continue
            target.setdefault('offers', []).append(deepcopy(offer))
            existing.add(canonical(offer)); added += 1
        meta = target.setdefault('meta', {})
        if source == 'mcapks':
            own = meta.setdefault('mcapks', {})
            for record in records:
                if record not in own.setdefault('records', []):
                    own['records'].append(deepcopy(record))
            for url in (donor.get('meta') or {}).get('mcapks', {}).get('directory_urls') or []:
                if url not in own.setdefault('directory_urls', []):
                    own['directory_urls'].append(url)
        else:
            # Offer source_identity carries the raw/display pair. Never replace
            # a receiver's version-level release date, Wiki or foreign metadata.
            own = meta.setdefault('mcarc', {})
            own.setdefault('raw', raw)
        target['sources'] = sorted(set(target.get('sources') or []) | {source})
        target['providers'] = sorted({o.get('provider') or '' for o in target['offers']})
        target['offer_count'] = len(target['offers'])
        witness = {'source': source, 'raw_version': raw, 'record_owner': donor['v'],
                   'kind': 'literal_source_raw_attachment', 'binary_equivalence': False}
        if witness not in meta.setdefault('raw_source_attachments', []):
            meta['raw_source_attachments'].append(witness)
        if added:
            report.append({**witness, 'target': target['v'], 'added_offer_records': added})
    return report
