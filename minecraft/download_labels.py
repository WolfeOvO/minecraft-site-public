"""Exact, source-proven download captions.

Rules: never invent a version. Prefer, in order:
1. offer.source_identity (written by the source sync);
2. MCAPKS web record for the same literal URL/arch;
3. xiaobu raw records for the same literal URL;
4. MCARC static bindings compiled from the current API cache;
5. MCDownload provider text that already names the build;
6. File-name / path variants that the upstream itself encodes;
7. otherwise an empty caption; the caller uses the action label "下载".
"""
from functools import lru_cache
from pathlib import Path
import json
import os
import re
from urllib.parse import unquote, urlsplit, parse_qs

WIDTH = {'armeabi-v7a': '32 位', 'ARMv7': '32 位', 'arm64-v8a': '64 位', 'ARMv8': '64 位',
         'x86': 'x86 · 32 位', 'x64': 'x64 · 64 位', 'x86_64': 'x86_64 · 64 位'}
GENERIC_NOTES = {'MCARC 动态库 · ARMv7', 'MCARC 动态库 · ARMv8', 'MCAPKS armeabi-v7a',
                 'MCAPKS arm64-v8a', 'MCDownload 渠道', '小布 CDN 直链', '档案保存副本'}


@lru_cache(maxsize=1)
def _bindings():
    path = Path(__file__).with_name('download_label_bindings.json')
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get('schema') != 1:
        raise ValueError('unsupported download label bindings schema')
    return {tuple(row['key']): row['identities'] for row in data['bindings']}


def _identity(identity, arch):
    raw = str(identity.get('raw_version') or '').strip()
    display = str(identity.get('display_version') or raw).strip()
    if not display:
        return ''
    architecture = arch or identity.get('architecture') or ''
    caption = display
    width = WIDTH.get(architecture)
    if width:
        caption += ' · ' + width
    if raw and raw != display:
        caption += '（来源原编号 ' + raw + '）'
    return caption


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _meta_rows(version):
    yield version
    for member in ((version.get('meta') or {}).get('release_members') or []):
        yield member


def _record_caption(version, offer):
    """Identity recorded next to the same literal URL by any source."""
    url = offer.get('url') or ''
    arch = offer.get('arch') or ''
    for row in _meta_rows(version):
        meta = row.get('meta') or {}
        if offer.get('source') == 'mcapks':
            for record in (meta.get('mcapks') or {}).get('records') or []:
                for item in record.get('web') or []:
                    if item.get('url') == url and item.get('scope') == 'file' and (item.get('arch') or '') == arch:
                        return _identity({'raw_version': record.get('version')}, arch)
        if offer.get('source') == 'xiaobu':
            for record in (meta.get('xiaobu') or {}).get('records') or []:
                if url in set(_strings(record.get('raw') or {})):
                    return '小布 · ' + str(record.get('raw_version') or '')
    return ''


def _mcdwei_caption(offer, version=None):
    """Provider text or the stored MCDownload record names the build."""
    url = offer.get('url') or ''
    if version:
        for row in _meta_rows(version):
            for record in ((row.get('meta') or {}).get('mcdwei') or {}).get('records') or []:
                for arch_block in (record.get('details') or {}).values():
                    for item in (arch_block or {}).get('downloads') or []:
                        if item.get('url') != url:
                            continue
                        name = str(item.get('name') or '')
                        match = re.search(r'(\d+(?:\.\d+)+)\s*(?:\((=?[^)]+)\))?', name)
                        if match:
                            raw = match.group(1)
                            build = (match.group(2) or '').strip()
                            return raw + ('（' + build + '）' if build else '')
    provider = str(offer.get('provider') or '')
    match = re.search(r'(\d+(?:\.\d+)+)\s*(?:\((=?[^)]+)\))?', provider)
    if not match:
        return ''
    raw = match.group(1)
    build = (match.group(2) or '').strip()
    return raw + ('（' + build + '）' if build else '')


def _mcpelife_caption(offer):
    name = unquote(urlsplit(offer.get('url') or '').path.rsplit('/', 1)[-1])
    if not name.lower().endswith('.apk'):
        return ''
    stem = re.sub(r'\.apk$', '', name, flags=re.I)
    clone = '-clone' in stem
    compressed = '-compressed' in stem
    if clone and compressed:
        return '文件名标记：clone · compressed'
    if clone:
        return '文件名标记：clone'
    if compressed:
        return '文件名标记：compressed'
    return '文件名未标注变体'


def _nullatom_caption(offer):
    path = unquote(urlsplit(offer.get('url') or '').path)
    name = path.rsplit('/', 1)[-1]
    filename = ('来源文件名：' + name) if re.fullmatch(r'[^/\\\x00-\x1f]+\.(?:apk|apks|ipa|appx|msix|msixvc|appxbundle|msixbundle)', name, re.I) else ''
    if '/x64_v8a/' in path:
        return (filename + ' · ' if filename else '') + '上游目录：x64_v8a（包内架构未验）'
    if '/Android/' in path:
        return (filename + ' · ' if filename else '') + '默认目录（架构未标注）'
    return filename


def _floatingtrees_caption(offer):
    path = urlsplit(offer.get('url') or '').path.lower()
    if '/google_play/' in path:
        return 'Google Play 版'
    if '/amazon/' in path:
        return 'Amazon 版'
    return ''


def _legacy_caption(version, offer):
    identity = offer.get('source_identity')
    if identity:
        caption = _identity(identity, offer.get('arch'))
        if caption:
            return caption
    url = offer.get('url') or ''
    proven = _bindings().get((offer.get('source'), url, offer.get('arch') or ''))
    if proven:
        captions = list(dict.fromkeys(_identity(item, offer.get('arch')) for item in proven))
        captions = [c for c in captions if c]
        if len(captions) == 1:
            return captions[0]
        if len(captions) > 1:
            return '来源共用链接：' + ' / '.join(captions)
    caption = _record_caption(version, offer)
    if caption:
        return caption
    source = offer.get('source')
    if source == 'mcdwei':
        caption = _mcdwei_caption(offer, version)
        if caption:
            return caption
    if source == 'mcpelife':
        caption = _mcpelife_caption(offer)
        if caption:
            return caption
    if source == 'nullatom':
        caption = _nullatom_caption(offer)
        if caption:
            return caption
    if source == 'floatingtrees':
        caption = _floatingtrees_caption(offer)
        if caption:
            return caption
    note = str(offer.get('access_label') or offer.get('note') or '').strip()
    if re.fullmatch(r'(?:(?:MCDL|下载)\s*)?(?:通道|线路)\s*\d+', note):
        return ''
    if note and note not in GENERIC_NOTES:
        return note
    return ''


def _owned_rows(version, offer):
    """Keep merged package metadata in its original source/URL/ABI context."""
    members = (version.get('meta') or {}).get('release_members') or []
    for row in members or [version]:
        if any(o.get('source') == offer.get('source') and o.get('url') == offer.get('url')
               and (o.get('arch') or '') == (offer.get('arch') or '')
               for o in row.get('offers') or []):
            yield row


def _source_record_identity(version, offer):
    """Retained source records can prove a version without fetching the file."""
    source = offer.get('source')
    if source not in ('xiaobu', 'mcapks'):
        return ''
    names = set()
    for row in _owned_rows(version, offer):
        records = (((row.get('meta') or {}).get(source) or {}).get('records') or [])
        if source == 'xiaobu' and not records:
            parsed = urlsplit(offer.get('url') or '')
            fragment = parsed.fragment.split('?', 1)
            query = parse_qs(fragment[1]) if len(fragment) == 2 else {}
            versions = query.get('v') or []
            # This is the source's literal version permalink, not a version
            # inferred from the enclosing catalogue card or another platform.
            if (parsed.scheme == 'https' and parsed.hostname == 'mcdl.xbu.hk'
                    and not parsed.username and not parsed.password
                    and parsed.netloc == 'mcdl.xbu.hk' and parsed.path == '/'
                    and not parsed.query and fragment[0] in ('/stable', '/beta')
                    and set(query) == {'v'} and len(versions) == 1
                    and re.fullmatch(r'\d+(?:\.\d+)+', versions[0])):
                names.add(versions[0])
        for record in records:
            if source == 'xiaobu':
                raw = record.get('raw') or {}
                name = str(record.get('raw_version') or '').strip()
                platforms = {'android': ('v7a', 'v8a'), 'windows': ('win',), 'ios': ('ios',)}
                keys = platforms.get(row.get('device') or version.get('device'), ())
                available = any((raw.get('avail') or {}).get(k) or raw.get(k) or raw.get(k + 'Files') for k in keys)
                parsed = urlsplit(offer.get('url') or '')
                fragment = parsed.fragment.split('?', 1)
                linked = (parse_qs(fragment[1]).get('v') or [''])[0] if len(fragment) == 2 else ''
                if (available and name and raw.get('version') == name and linked == name
                        and record.get('page') == offer.get('url')
                        and parsed.scheme == 'https' and parsed.hostname == 'mcdl.xbu.hk'
                        and parsed.path == '/' and fragment[0] == '/' + str(record.get('bucket'))):
                    names.add(name)
            else:
                name = str(record.get('version') or '').strip()
                if not name or (row.get('device') or version.get('device')) != 'android':
                    continue
                arch = {'v7a': 'armeabi-v7a', 'v8a': 'arm64-v8a'}
                for call in record.get('api') or []:
                    response = call.get('response') or {}
                    data = response.get('data') or {}
                    if (response.get('success') is not True or data.get('version') != name
                            or data.get('type') != call.get('requested_type')
                            or arch.get(data.get('type')) != offer.get('arch')):
                        continue
                    if any(item.get('url') == offer.get('url') for item in data.get('downloads') or []):
                        names.add(name)
    return next(iter(names)) if len(names) == 1 else ''


@lru_cache(maxsize=1)
def _mcdl_bindings():
    """Source resource/redirect evidence compiled locally during normal sync."""
    from .config import DATA
    path = Path(os.environ.get('MINECRAFT_MCDL_IDENTITIES') or (DATA / 'mcdl_file_identities.json'))
    if not path.exists():
        return {}
    document = json.loads(path.read_text())
    if document.get('schema') != 1:
        raise ValueError('unsupported MineBBS file identity schema')
    return {(row['platform'], row['url']): row['identities'] for row in document.get('bindings', [])}


def _mcdl_identity(version, offer):
    """Use retained MineBBS resource evidence, never the enclosing card title."""
    if offer.get('source') != 'mcdl':
        return ''
    platform_ids = {'android': 1, 'ios': 2, 'windows': 3}
    names = set()
    for row in _owned_rows(version, offer):
        expected_platform = platform_ids.get(row.get('device') or version.get('device'))
        if expected_platform is None:
            continue
        source_meta = (row.get('meta') or {}).get('mcdl') or {}
        records = source_meta.get('records') or []
        candidates = set()
        for record in records:
            raw = record.get('raw') or {}
            name = str(record.get('raw_version') or '').strip()
            resource_id = record.get('resource_id')
            if (not name or raw.get('platform') != expected_platform
                    or str(raw.get('version') or '').strip() != name
                    or resource_id is None or raw.get('id') != resource_id
                    or record.get('page') != 'https://mc.minebbs.com/#/resources/' + str(resource_id)):
                continue
            candidates.add((resource_id, name))
        if len(candidates) == 1:
            names.add(next(iter(candidates))[1])
        elif candidates:
            # Multiple resources without an offer-level binding are ambiguous.
            return ''
        elif (not records and source_meta.get('platform') == expected_platform
              and source_meta.get('id') is not None and source_meta.get('raw')):
            names.add(str(source_meta['raw']))
    if not names and (offer.get('provider') or '').startswith('猫盘'):
        parsed = urlsplit(offer.get('url') or '')
        note = str(offer.get('note') or '')
        if parsed.hostname == 'cloud.nyan.run' and parsed.path.startswith('/s/'):
            match = re.fullmatch(r'MCDL 猫盘分享 · Minecraft (\d+(?:\.\d+)+)\.ipa', note)
            if match and version.get('device') == 'ios':
                names.add(match[1])
    if not names and any(_owned_rows(version, offer)):
        identities = _mcdl_bindings().get((version.get('device'), offer.get('url') or ''), [])
        names.update(row['raw_version'] for row in identities if row.get('raw_version'))
    return next(iter(names)) if len(names) == 1 else ''


def _object_file_number(version, offer, source_number):
    """Expose an exact object's retained raw number without replacing source identity."""
    if (not source_number or not version.get('device') or not offer.get('arch')
            or offer.get('scope') not in ('file', 'package')
            or offer.get('kind') not in ('share', 'direct')):
        return source_number
    numbers = set()
    members = (version.get('meta') or {}).get('release_members') or [version]
    for row in members:
        if (row.get('device') or version.get('device')) != version['device']:
            continue
        for peer in row.get('offers') or []:
            if (peer.get('url') != offer.get('url') or peer.get('arch') != offer.get('arch')
                    or peer.get('scope') not in ('file', 'package')
                    or peer.get('kind') not in ('share', 'direct')):
                continue
            identity = peer.get('source_identity') or peer.get('identity') or {}
            raw = identity.get('raw_version')
            shown = identity.get('display_version') or identity.get('normalized_version')
            if raw and shown == source_number and raw != shown:
                numbers.add(raw)
    if len(numbers) == 1:
        return next(iter(numbers)) + '（来源编号 ' + source_number + '）'
    return source_number


def offer_caption(version, offer):
    """MC file captions contain only proven version/file metadata, no actions."""
    if offer.get('source') == 'stardew':
        return _legacy_caption(version, offer)
    from .file_metadata import caption
    from .mcdwei_downloads import archive_caption
    identity = offer.get('source_identity') or offer.get('identity') or {}
    value = (archive_caption(offer) or identity.get('raw_version')
             or identity.get('display_version') or identity.get('normalized_version') or '')
    if not value:
        proven = _bindings().get((offer.get('source'), offer.get('url') or '', offer.get('arch') or '')) or []
        values = {x.get('raw_version') or x.get('display_version') for x in proven} - {None, ''}
        if len(values) == 1:
            value = next(iter(values))
    if not value:
        value = (offer.get('source_ref') or {}).get('raw_version') or (offer.get('upstream') or {}).get('raw_version') or ''
    if not value:
        value = offer.get('rawVersion') or ''
    if not value:
        value = _mcdl_identity(version, offer)
    if not value:
        value = _source_record_identity(version, offer)
    if not value and offer.get('kind') == 'direct' and offer.get('scope') in ('file', 'package'):
        value = version.get('v') or ''
    if not value:
        old = _record_caption(version, offer)
        if old:
            match = re.search(r'\d+(?:\.\d+)+', old)
            value = match.group() if match else ''
    return caption(offer, _object_file_number(version, offer, value), with_time=False)
