"""离线、纯函数 MCAPPX / 教育版 / GdkLinks 元数据修复。无网络和文件 I/O。"""
from copy import deepcopy
from collections import Counter
import re
from urllib.parse import urlsplit, unquote


def _size(value):
    if isinstance(value, int):
        return value
    m = re.fullmatch(r'\s*([0-9.]+)\s*(B|KB|MB|GB)\s*', str(value), re.I)
    return int(float(m[1]) * 1024 ** ('B', 'KB', 'MB', 'GB').index(m[2].upper())) if m else None


def _offer(source, card, raw, page, kind='page-node'):
    sha, md5 = card.get('sha256', ''), card.get('md5', '')
    return {'source': source, 'provider': card.get('provider') or
            ('MCAPPX · 123云盘' if '123pan' in card['url'] else 'MCAPPX 加速节点 · ' + card.get('node', '')),
            'kind': 'share' if '123pan' in card['url'] else 'direct', 'url': card['url'],
            'arch': card.get('arch', ''), 'size': _size(card.get('size')),
            'size_text': card.get('size_text', '') or (card.get('size') if isinstance(card.get('size'), str) else ''),
            'md5': md5, 'sha256': sha, 'checksum_type': 'sha256' if sha else 'md5' if md5 else '',
            'checksum': sha or md5, 'scope': 'package', 'note': card.get('node', ''), 'password': '',
            'artifact': card.get('pkg_type', ''), 'min_os': card.get('min_os', ''),
            'package': card.get('pkg_id', ''), 'package_id': card.get('pkg_id', ''),
            'node': card.get('node', ''), 'released': card.get('date', ''),
            'source_ref': {'raw_version': raw, 'page': page, 'evidence_kind': kind,
                           'raw_card': deepcopy(card)}}


def _replace_known(doc, source, replacements):
    """Only authoritative known URLs move; other source objects remain byte-for-byte."""
    urls = {o['url'] for _, o in replacements}
    by_target = {}
    for version, offer in replacements:
        by_target.setdefault(id(version), []).append(offer)
    for v in doc['versions']:
        old = v.get('offers', [])
        known = lambda offer: offer.get('source') == source and offer.get('url') in urls
        # Replace in the original source slot. Appending after all other
        # sources reorders a new GDK card once the mobile adapter adds offers.
        position = next((i for i, offer in enumerate(old) if known(offer)), len(old))
        kept = [offer for offer in old if not known(offer)]
        additions = by_target.get(id(v), [])
        v['offers'] = kept[:position] + additions + kept[position:]


def _recompute(v):
    offers = v.get('offers', [])
    v['offer_count'] = len(offers)
    v['providers'] = sorted({o['provider'] for o in offers if o.get('provider')})
    v['sources'] = sorted(set(v.get('sources', [])) | {o['source'] for o in offers if o.get('source')})
    sizes = Counter(o['size'] for o in offers if isinstance(o.get('size'), int) and o['size'] > 0)
    v['size'] = max(sizes, key=lambda s: (sizes[s], s)) if sizes else v.get('size')
    if 'major' not in v:
        parts = v['v'].split('.')
        v['major'] = parts[0] + '.x' if int(parts[0]) >= 26 else '.'.join(parts[:2])

SCHEMA = 'source_repair_windows'


def _version(doc, raw, channel='release', released=''):
    for version in doc['versions']:
        if version['v'] == raw:
            return version
    version = {'v': raw, 'device': doc['device'], 'channel': channel,
               'channels': [channel], 'released': released, 'notes': '',
               'meta': {}, 'fsrc': {}, 'sources': [], 'offers': []}
    doc['versions'].append(version)
    return version


def apply(docs, snapshot):
    """Return (newdocs, report); retain other sources and all original version objects."""
    out = deepcopy(docs)
    raw = snapshot.get('bedrock_manifest', {}).get('From_mcappx.com', {})
    report = {'schema_version': 1, 'mcappx': {'raw_versions': len(raw),
              'unavailable': 0, 'downloadable': 0, 'update_ids': 0, 'variations': 0}}
    for name, ent in raw.items():
        v = _version(out['windows'], name, ent.get('Type', 'Release').lower(), ent.get('Date', ''))
        variants = ent.get('Variations', [])
        unavailable = bool(variants) and all(x.get('ArchivalStatus') in (0, 1) for x in variants)
        meta = {'raw_version': name, 'raw': deepcopy(ent),
                'version_relation': {'raw_version': name, 'target': name,
                                     'basis': 'source-exact-version-page-or-manifest',
                                     'platform_mapping_verified': False},
                'availability': 'unavailable' if unavailable else 'available',
                'variations': deepcopy(variants), 'update_ids': []}
        for index, var in enumerate(variants):
            report['mcappx']['variations'] += 1
            for token in var.get('MetaData', []):
                if isinstance(token, str) and not token.startswith('http'):
                    meta['update_ids'].append({'raw_version': name, 'arch': var.get('Arch', ''),
                                              'id': token, 'archive_state': var.get('ArchivalStatus'),
                                              'variation_index': index})
        report['mcappx']['update_ids'] += len(meta['update_ids'])
        report['mcappx']['unavailable' if unavailable else 'downloadable'] += 1
        v.setdefault('meta', {}).setdefault(SCHEMA, {})['mcappx'] = meta
        if 'mcappx' not in v.setdefault('sources', []):
            v['sources'].append('mcappx')
        if unavailable:
            v['offers'] = [o for o in v.get('offers', []) if o.get('source') != 'mcappx']
            v['meta']['mcappx_lost' if all(x.get('ArchivalStatus') == 0 for x in variants)
                      else 'mcappx_unconfirmed'] = True
    replacements = []
    for name, page in snapshot.get('bedrock_pages', {}).items():
        v = _version(out['windows'], name)
        v.setdefault('meta', {}).setdefault(SCHEMA, {}).setdefault('mcappx', {})['page_evidence'] = deepcopy(page)
        for card in page['cards']:
            replacements.append((v, _offer('mcappx', card, name, page['page'])))
    report['mcappx']['page_nodes'] = len(replacements)
    raw_count = 0
    for name, ent in raw.items():
        v = _version(out['windows'], name)
        for index, var in enumerate(ent.get('Variations', [])):
            if var.get('ArchivalStatus') in (0, 1):
                continue
            for url in var.get('MetaData', []):
                if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
                    continue
                card = {'url': url, 'provider': 'Xbox CDN · MSIXVC', 'arch': var.get('Arch', ''),
                        'md5': var.get('MD5', ''), 'min_os': var.get('OSbuild', ''),
                        'pkg_type': 'msixvc' if ent.get('BuildType') == 'GDK' else ent.get('BuildType', ''),
                        'pkg_id': ent.get('ID', ''), 'date': ent.get('Date', '')}
                o = _offer('mcappx', card, name, '', 'raw-variation')
                o['source_ref'].update(variation_index=index, raw_variation=deepcopy(var))
                replacements.append((v, o))
                raw_count += 1
    report['mcappx']['raw_links'] = raw_count
    _replace_known(out['windows'], 'mcappx', replacements)
    report['education'] = {}
    for dev, data in snapshot.get('education', {}).items():
        replacements = []
        for name, record in data['pages'].items():
            info = record['parsed']
            v = _version(out[dev], name, record.get('channel', 'Release').lower())
            v.setdefault('meta', {}).setdefault(SCHEMA, {})['mcappx_edu'] = deepcopy(record)
            for card in info.get('cards', []):
                replacements.append((v, _offer('mcappx_edu', card, name, record['url'])))
        _replace_known(out[dev], 'mcappx_edu', replacements)
        report['education'][dev] = {'versions': len(data['pages']), 'page_nodes': len(replacements)}
    replacements = []
    for channel, versions in snapshot.get('gdklinks', {}).items():
        for name, urls in versions.items():
            relation = snapshot.get('gdk_version_targets', {}).get(name, {
                'target': name, 'basis': 'unmapped-source-exact', 'platform_mapping_verified': False})
            v = _version(out['windows'], relation['target'], channel)
            meta = v.setdefault('meta', {}).setdefault(SCHEMA, {}).setdefault('gdklinks', {})
            meta[name] = {'raw_version': name, 'channel': channel, 'relation': deepcopy(relation), 'urls': deepcopy(urls)}
            for i, url in enumerate(urls):
                filename = unquote(urlsplit(url).path.rsplit('/', 1)[-1])
                arch = re.search(r'_(x64|x86|arm64|arm)__', filename, re.I)
                card = {'url': url, 'provider': 'GDK 直链' if i == 0 else f'GDK 直链 · CDN {i + 1}',
                        'arch': arch[1].lower() if arch else '', 'pkg_type': 'msixvc'}
                o = _offer('gdklinks', card, name, '', 'url-manifest')
                o['arch_evidence'] = {'basis': 'filename', 'filename': filename, 'package_abi_verified': False}
                o['source_ref']['version_relation'] = deepcopy(relation)
                replacements.append((v, o))
    _replace_known(out['windows'], 'gdklinks', replacements)
    report['gdklinks'] = {'versions': sum(len(v) for v in snapshot.get('gdklinks', {}).values()),
                          'links': len(replacements), 'architecture_basis': 'filename-not-package-ABI'}
    for dev, doc in out.items():
        old_by = {v['v']: v for v in docs.get(dev, {}).get('versions', [])}
        for v in doc['versions']:
            if v != old_by.get(v['v']):
                _recompute(v)
    return out, report
