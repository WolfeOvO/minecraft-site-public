"""Locally verified Wolfe mirrors; no network or source guessing at render time."""
from collections import OrderedDict
from functools import lru_cache
from html import escape
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .config import DATA, ARCH_LABEL
from .file_metadata import Caption
from .md import render_urls, tabs
from .model import fmt_size


@lru_cache(maxsize=1)
def records(data=None):
    path = (DATA if data is None else Path(data)) / 'wolfe_mirrors.json'
    if not path.exists():
        return []
    document = json.loads(path.read_text())
    rows = document.get('items') or []
    ids = [row['source_id'] for row in rows]
    if len(ids) != len(set(ids)) or len(rows) != document.get('verified_count'):
        raise ValueError('Wolfe verified mirror scope is inconsistent')
    for row in rows:
        direct = urlsplit(row['direct_url'])
        share = urlsplit(row['share_url'])
        if (direct.scheme != 'https' or direct.netloc != 'pan.cdn.ad' or
                not direct.path.startswith('/f/') or direct.query or
                share.scheme != 'https' or share.netloc != 'pan.cdn.ad' or
                not share.path.startswith('/s/') or not row.get('owner_version') or
                not row.get('sha256') or not row.get('size')):
            raise ValueError('Wolfe mirror has an invalid public identity')
    return rows


def offer(row):
    return {'source': 'wolfe', 'provider': '香港节点', 'kind': 'direct',
            'url': row['direct_url'], 'arch': row['arch'], 'size': row['size'],
            'checksum_type': 'sha256', 'checksum': row['sha256'], 'scope': 'file',
            'source_identity': {'raw_version': row['raw_version'], 'source': 'wolfe'},
            'wolfe': dict(row)}


def attach(dev, document, data=None):
    if dev != 'android':
        return
    versions = {row['v']: row for row in document.get('versions') or []}
    source_urls = {}
    for version in versions.values():
        for source_offer in version.get('offers') or []:
            if source_offer.get('source') == 'mcarc' and source_offer.get('url'):
                source_urls.setdefault(source_offer['url'], []).append((version, source_offer))
    for row in records(data):
        if row['owner_version'] not in versions:
            raise ValueError('Verified Wolfe owner is absent: ' + row['owner_version'])
        targets = {row['owner_version']: versions[row['owner_version']]}
        binding = row.get('source_binding') or {}
        if (binding.get('platform') == dev and binding.get('source') == 'mcarc'
                and binding.get('raw_version') == row['raw_version']
                and binding.get('arch') == row['arch']):
            for url in binding.get('urls') or []:
                for version, source_offer in source_urls.get(url, []):
                    raw = ((source_offer.get('source_identity') or {}).get('raw_version')
                           or ((version.get('meta') or {}).get('mcarc') or {}).get('raw'))
                    if source_offer.get('arch') == row['arch'] and raw == row['raw_version']:
                        targets[version['v']] = version
        for version in targets.values():
            offers = version.setdefault('offers', [])
            previous = [o for o in offers if (o.get('wolfe') or {}).get('source_id') == row['source_id']]
            expected = offer(row)
            if previous:
                if previous != [expected]:
                    raise ValueError('Conflicting Wolfe mirror identity')
                continue
            offers.append(expected)
            if 'wolfe' not in version.setdefault('sources', []):
                version['sources'].append('wolfe')
            version['offer_count'] = len(offers)
            version.setdefault('providers', [])
            if '香港节点' not in version['providers']:
                version['providers'].append('香港节点')


def _file(row):
    filename = row.get('filename') or unquote(urlsplit(row['direct_url']).path.rsplit('/', 1)[-1])
    facts = [f"文件名：{filename}", f"大小：{fmt_size(row['size'])}",
             f"来源原编号：{row['raw_version']}"]
    if row.get('package_version'):
        facts.append('APK 版本：' + row['package_version'])
    if row.get('package_code'):
        facts.append('版本码：' + row['package_code'])
    if row.get('variant_note'):
        facts.append(row['variant_note'])
    facts.append('SHA-256：' + row['sha256'])
    from .file_facts_layout import structure_legacy_facts
    metadata = ('<div class="mc-file-facts" data-wolfe-source-id="' + escape(row['source_id'], quote=True) +
                '" aria-label="Wolfe 香港镜像文件信息">' +
                structure_legacy_facts('<br>'.join(escape(value, quote=False) for value in facts)) + '</div>')
    label = Caption(row['raw_version'] + ' · ' + fmt_size(row['size']), metadata)
    button = render_urls([(label, row['direct_url'], 'direct')], metadata_caption=True)
    return button + '\n[分享页](' + row['share_url'] + '){ target=_blank rel=noopener }\n'


def render(version):
    rows = OrderedDict()
    for entry in version.get('offers') or []:
        row = entry.get('wolfe') if entry.get('source') == 'wolfe' else None
        if row:
            rows.setdefault(row['source_id'], row)
    if not rows:
        return ''
    architectures = OrderedDict()
    for row in rows.values():
        architectures.setdefault(row.get('arch') or '', []).append(row)
    pairs = []
    for arch in sorted(architectures, key=lambda a: (a != 'arm64-v8a', a != 'armeabi-v7a', a)):
        content = '\n'.join(_file(row) for row in architectures[arch])
        if arch:
            pairs.append((ARCH_LABEL.get(arch, arch), content))
        else:
            pairs.append(('', content))
    body = tabs(pairs) if all(label for label, _body in pairs) else '\n'.join(body for _label, body in pairs)
    # The node is meaningful even when only one node/ABI is currently available.
    return tabs([('香港节点', body)])
