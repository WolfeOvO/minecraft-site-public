"""Render-only MCAPKS full-version directories; never exact APK/ABI offers."""
from collections import OrderedDict
from copy import deepcopy
from urllib.parse import urlsplit


def directory_offers(version):
    rows = [version] + list((version.get('meta') or {}).get('release_members') or [])
    found = OrderedDict()
    for row in rows:
        for record in ((row.get('meta') or {}).get('mcapks') or {}).get('records') or []:
            for item in record.get('web') or []:
                if item.get('scope') != 'directory':
                    continue
                url = item.get('url') or ''
                parsed = urlsplit(url)
                if (url != url.strip() or any(ord(c) < 32 for c in url)
                        or parsed.scheme not in ('http', 'https') or not parsed.hostname
                        or parsed.username or parsed.password):
                    raise ValueError('invalid MCAPKS directory URL')
                key = (item.get('provider') or '网盘', url)
                offer = found.setdefault(key, {
                    'source': 'mcapks', 'provider': key[0], 'url': url,
                    'scope': 'directory', 'kind': 'directory', 'arch': '',
                    'password': item.get('password') or '', 'source_records': [],
                })
                evidence = {'version': record.get('version'), 'web': deepcopy(item)}
                if evidence not in offer['source_records']:
                    offer['source_records'].append(evidence)
    return list(found.values())


def render_directories(version):
    from . import logos
    from .md import button, tabs
    providers = OrderedDict()
    for offer in directory_offers(version):
        providers.setdefault(offer['provider'], []).append(offer)
    if not providers:
        return ''
    pairs = []
    for provider, offers in providers.items():
        blocks = []
        for i, offer in enumerate(offers, 1):
            from .download_labels import offer_caption
            label = offer_caption(version, offer)
            blocks.append(button(offer['url'], label, kind='site', metadata_caption=True))
            if offer['password']:
                from html import escape
                blocks.append('提取码：<code>' + escape(offer['password']) + '</code>')
        pairs.append((logos.netdisk_logo('mcapks', provider) + provider, '\n\n'.join(blocks)))
    return ('**全版本目录**\n\n'
            '以下为 MCAPKS 提供的全版本分享目录，**不保证包含当前版本**；'
            '不代表该版本存在额外架构安装包，请以目录实际内容及上游权限为准。\n\n' + tabs(pairs, collapse=True))
