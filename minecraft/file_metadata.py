"""File metadata bound to literal download URLs; never release dates or probes."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import math
import re
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path

TAIPEI = ZoneInfo('Asia/Taipei')


class Caption(str):
    """A text-only metadata caption, including the empty/unknown caption."""

    def __new__(cls, value='', file_facts=''):
        result = super().__new__(cls, value)
        result.file_facts = file_facts
        return result


def timestamp(value):
    """Normalize only real file timestamps; date-only values stay date-only."""
    if value is None or value == '' or isinstance(value, bool):
        return ''
    try:
        if isinstance(value, (int, float)) or re.fullmatch(r'\d{10,13}', str(value)):
            number = float(value)
            if number > 100000000000:
                number /= 1000
            dt = datetime.fromtimestamp(number, timezone.utc)
        else:
            value = str(value).strip()
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                return value if 1980 <= int(value[:4]) <= 2100 else ''
            try:
                dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError:
                dt = parsedate_to_datetime(value)
            if dt.tzinfo is None:
                # 123pan's documented web timestamps are local UTC+8.
                dt = dt.replace(tzinfo=TAIPEI)
        return dt.isoformat() if 1980 <= dt.year <= 2100 else ''
    except (ValueError, OverflowError, TypeError, OSError):
        return ''


def size_bytes(value):
    try:
        if isinstance(value, bool):
            return None
        n = float(value)
        return int(n) if math.isfinite(n) and n >= 0 and n.is_integer() else None
    except (ValueError, TypeError, OverflowError):
        return None


def clean_name(value):
    if not isinstance(value, str):
        return ''
    return re.sub(r'[\x00-\x1f\x7f]', '', value).strip()[:512]


def item(name='', type_='file', size=None, modified=None, created=None):
    return {'name': clean_name(name), 'type': type_, 'size': size_bytes(size) if type_ == 'file' else None,
            'modified': timestamp(modified), 'created': timestamp(created)}


def from_123(row):
    obj = item(row.get('FileName'), 'folder' if row.get('Type') == 1 else 'file',
               row.get('Size'), row.get('UpdateAt'), row.get('CreateAt'))
    for original, field in [('FileId', 'object_id'), ('ParentFileId', 'parent_id')]:
        if row.get(original) is not None:
            obj[field] = str(row[original])
    return obj


def from_quark(row):
    obj = item(row.get('file_name'), 'folder' if row.get('dir') else 'file',
               row.get('size'), row.get('updated_at'), row.get('created_at'))
    for original, field in [('fid', 'object_id'), ('pdir_fid', 'parent_id')]:
        if row.get(original) is not None:
            obj[field] = str(row[original])
    return obj


def from_onedrive(row):
    if not isinstance(row, dict) or not row.get('name') or not ('file' in row or 'folder' in row):
        return {}
    return item(row['name'], 'folder' if 'folder' in row else 'file', row.get('size'),
                row.get('lastModifiedDateTime'), row.get('createdDateTime'))


@lru_cache(maxsize=1)
def cache():
    from .config import DATA
    path = Path(os.environ.get('MINECRAFT_FILE_METADATA') or (DATA / 'download_file_metadata.json'))
    if not path.exists():
        return {}
    document = json.loads(path.read_text())
    if document.get('schema') != 1:
        raise ValueError('unsupported file metadata schema')
    return document.get('entries') or {}


def source_item(offer):
    """Only file-scoped fields already bound by the source adapter."""
    url = offer.get('url') or ''
    meta = offer.get('source_metadata') or {}
    extra = offer.get('metadata') or {}
    is_dir = offer.get('kind') == 'directory' or offer.get('scope') in ('directory', 'folder')
    if is_dir:
        share = extra.get('shareinfo') or {}
        path = unquote(urlsplit(url).query)
        # Cloudreve's explicit ?path= subfolder overrides the root share name.
        from urllib.parse import parse_qs
        sub = (parse_qs(path).get('path') or [''])[0].rstrip('/')
        name = sub.rsplit('/', 1)[-1] if sub else share.get('name') or meta.get('name') or ''
        return item(name, 'folder')
    asset = meta.get('asset') or {}
    if (isinstance(asset, dict) and asset.get('browser_download_url') == url
            and offer.get('scope') in ('file', 'package')):
        return item(asset.get('name'), 'file', asset.get('size'),
                    asset.get('updated_at'), asset.get('created_at'))
    archive_file = meta.get('file') or {}
    archive_item = meta.get('archive_item') or meta.get('item') or ''
    parsed = urlsplit(url)
    if (offer.get('source') == 'iaarchive' and isinstance(archive_file, dict)
            and parsed.hostname == 'archive.org' and parsed.path.startswith('/download/')
            and unquote(parsed.path) == '/download/' + str(archive_item) + '/' + str(archive_file.get('name') or '')):
        return item(str(archive_file.get('name') or '').rsplit('/', 1)[-1], 'file',
                    archive_file.get('size'), archive_file.get('mtime'))
    name = meta.get('name') or offer.get('filename_raw') or (offer.get('identity') or {}).get('raw_filename') or ''
    if not name and offer.get('scope') in ('file', 'package') and offer.get('kind') == 'direct':
        basename = unquote(urlsplit(url).path.rsplit('/', 1)[-1])
        if re.fullmatch(r'[^/\\\x00-\x1f]+\.(?:apk|apks|ipa|appx|appxbundle|msix|msixbundle|msixvc|jar|exe|msi|zip)', basename, re.I):
            name = basename
    return item(name, 'file', meta.get('size', offer.get('size')),
                meta.get('modified_at') or meta.get('updated_at'), meta.get('created_at'))


def for_offer(offer):
    """Read shared file facts, keeping source identity outside the URL cache."""
    from .mcappx_entry import valid_page
    if valid_page(offer.get('url') or ''):
        return item()
    own = source_item(offer)
    entry = cache().get(offer.get('url') or '') or {}
    if not (entry.get('network_success') or entry.get('local_evidence')):
        return own
    if not entry.get('network_success') and 'object_binding' in entry.get('conflicts', []):
        return own
    saved = entry.get('item') or {}
    if saved.get('type') in ('folder', 'collection'):
        return saved
    if own.get('type') != 'file':
        return own
    if saved.get('type') == 'file':
        for field in ('name', 'size', 'modified', 'created'):
            value = saved.get(field)
            if (entry.get('network_success') or field not in entry.get('conflicts', [])) and value not in (None, ''):
                own[field] = value
    return own


def merge_source_items(observations):
    """Merge exact-URL observations; never choose the first conflicting fact."""
    result = item()
    evidence = {}
    conflicts = []
    types = {obj['type'] for _binding, obj in observations}
    arches = {binding.get('arch') for binding, _obj in observations if binding.get('arch')}
    platforms = {binding.get('platform') for binding, _obj in observations if binding.get('platform')}
    if len(types) != 1 or len(arches) > 1 or len(platforms) > 1:
        return {'item': item(), 'local_evidence': True,
                'conflicts': ['object_binding'], 'field_evidence': {}}
    result['type'] = next(iter(types)) if types else 'file'
    for field in ('name', 'size', 'modified', 'created'):
        values = {}
        for binding, obj in observations:
            value = obj.get(field)
            if value in (None, ''):
                continue
            key = json.dumps(value, ensure_ascii=False, sort_keys=True)
            values.setdefault(key, value)
            record = {**binding, 'value': value, 'precision': 'source_reported'}
            if record not in evidence.setdefault(field, []):
                evidence[field].append(record)
        if len(values) == 1:
            result[field] = next(iter(values.values()))
        elif len(values) > 1:
            conflicts.append(field)
    if result['type'] != 'file':
        result['size'] = None
        result['modified'] = result['created'] = ''
    for rows in evidence.values():
        rows.sort(key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False))
    return {'item': result, 'local_evidence': True, 'field_evidence': evidence,
            'conflicts': conflicts}


def format_size(size):
    size = size_bytes(size)
    if size is None:
        return ''
    n = float(size)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return f'{n:.2f}'.rstrip('0').rstrip('.') + ' ' + unit
        n /= 1024


def format_date(value):
    value = timestamp(value)
    if not value:
        return ''
    if len(value) == 10:
        return value.replace('-', '/')
    return datetime.fromisoformat(value).astimezone(TAIPEI).strftime('%Y/%m/%d %H:%M')


def caption(offer, version='', with_time=True):
    """按钮文案：版本 · 大小（with_time=False，2026-11-20 用户定稿的全站统一口径）。

    文件时间不进按钮文案——它仍然逐条写在按钮下方的 .mc-file-facts 块、
    按钮 title 和文件详情卡里，只是不再把按钮撑成三段。传 with_time=True
    保留旧的三段形态，供数据记录（refresh_file_metadata 的 caption 字段）使用。
    """
    meta = for_offer(offer)
    if meta.get('type') in ('folder', 'collection'):
        return Caption(clean_name(meta.get('name')), visible_facts(offer))
    name = clean_name(version) or clean_name(meta.get('name'))
    stamp = format_date(meta.get('modified') or meta.get('created')) if with_time else ''
    parts = [name, format_size(meta.get('size')), stamp]
    return Caption(' · '.join(p for p in parts if p), visible_facts(offer))


def visible_facts(offer):
    """Accessible object facts beside their exact button; never hover-only."""
    # Keep the retired archive's original download identity, but do not display
    # stale object details or promise future collection for its dead storage.
    if offer.get('source') == 'mcarc_static':
        return ''
    parsed = urlsplit(offer.get('url') or '')
    source_page = (parsed.hostname == 'mcdl.xbu.hk' and parsed.path in ('', '/')
                   or parsed.hostname == 'mc.minebbs.com' and parsed.path in ('', '/'))
    # A source resource page is not a storage object. Keep any explicitly bound
    # per-file records, but do not invent a missing file-time field for its URL.
    if source_page and not offer.get('source_file_offers'):
        return ''
    obj = for_offer(offer)
    if obj.get('type') in ('folder', 'collection'):
        from html import escape
        entry = cache().get(offer.get('url') or '') or {}
        files = entry.get('descendant_files') or entry.get('files') or []
        if not files:
            return _fact_wrapper('文件时间：目录入口，不代表单文件时间；目录内文件时间尚未取得')
        blocks = []
        for row in files:
            name = escape(clean_name(row.get('relative_path') or row.get('name')))
            name = re.sub(r'([\\\[\]_*`|])', lambda m: '&#' + str(ord(m[0])) + ';', name)
            parts = [('目录：' if row.get('type') == 'folder' else '文件：') + (name or '名称未知')]
            if row.get('type') == 'file':
                if row.get('size') is not None:
                    parts.append(str(row['size']) + ' 字节（' + format_size(row['size']) + '）')
            for key, label in [('modified', '修改时间'), ('created', '创建时间')]:
                value = format_date(row.get(key))
                if value:
                    parts.append(label + '：' + value + ('（台北时间）' if len(timestamp(row[key])) > 10 else '（日期精度）'))
            if row.get('type') == 'file' and not (format_date(row.get('modified')) or format_date(row.get('created'))):
                parts.append('文件时间：尚未取得')
            blocks.append(' · '.join(parts))
        status = '已记录的分享列表；目录尚未完整展开' if not entry.get('tree_complete') else '分享目录列表已完整记录'
        return _fact_wrapper(directory_match_note(offer) + escape(status) + '<br>' + '<br>'.join(blocks))
    records = offer.get('source_file_offers') or []
    if records:
        from html import escape
        blocks = []
        for record in records:
            # These are the raw objects explicitly retained by present_offers;
            # source-page dates are never read as storage-object timestamps.
            facts = _visible_fact_lines(record)
            if not facts:
                continue
            raw = (record.get('source_ref') or {}).get('raw_version') or ''
            arch = record.get('arch') or ''
            provider = record.get('provider') or ''
            header = ' · '.join(x for x in [('来源原编号：' + raw) if raw else '',
                                          ('架构：' + arch) if arch else '',
                                          ('交付渠道：' + provider) if provider else ''] if x)
            blocks.append(([escape(header)] if header else []) + facts)
        if not blocks:
            return ''
        return _fact_wrapper('<br><br>'.join('<br>'.join(rows) for rows in blocks))
    return _fact_wrapper('<br>'.join(_visible_fact_lines(offer)))


def _fact_wrapper(body):
    if not body:
        return ''
    from .file_facts_layout import structure_legacy_facts
    return ('<div class="mc-file-facts" role="note" aria-label="文件信息">'
            + structure_legacy_facts(body) + '</div>')


def _visible_fact_lines(offer):
    from html import escape
    obj = for_offer(offer)
    if obj.get('type') != 'file':
        return []
    entry = cache().get(offer.get('url') or '') or {}
    rows = []
    if obj.get('name'):
        filename = escape(clean_name(obj['name']))
        filename = re.sub(r'([\\\[\]_*`|])', lambda m: '&#' + str(ord(m[0])) + ';', filename)
        rows.append('文件名：' + filename)
    size = size_bytes(obj.get('size'))
    if size is not None:
        label = '文件大小：' if entry.get('network_success') else '来源标注大小：'
        rows.append(label + str(size) + ' 字节（' + format_size(size) + '）')
    for key, label in [('modified', '修改时间'), ('created', '创建时间')]:
        value = format_date(obj.get(key))
        if value:
            rows.append(label + '：' + value + ('（台北时间）' if len(timestamp(obj[key])) > 10 else '（日期精度）'))
    if not (format_date(obj.get('modified')) or format_date(obj.get('created'))):
        rows.append('文件时间：' + missing_time_reason(offer, entry))
    if not rows:
        return []
    return rows


def missing_time_reason(offer, entry):
    """Explain missing evidence without borrowing a release or mirror date."""
    if entry.get('network_success'):
        return '公开元数据未提供'
    status = entry.get('status') or ''
    if entry.get('attempted_at'):
        if any(code in status for code in ('authentication', '401', '403', '412', 'password', 'not_json')):
            return '上游需认证或限制读取，暂未取得'
        if '429' in status or 'rate_limit' in status:
            return '上游限流，暂未取得'
        return '本次读取未取得，保留原下载入口'
    from .metadata_providers import provider
    if provider(offer.get('url') or ''):
        return '待采集（尚未取得）'
    if offer.get('kind') in ('page', 'site') and offer.get('scope') not in ('file', 'package'):
        return '源站页面，未绑定单文件时间'
    return '该渠道尚未接入文件时间采集'


def file_title(url):
    """Expose file names without putting access tokens or action copy in text."""
    entry = cache().get(url) or {}
    obj = entry.get('item') or {}
    if obj.get('type') != 'file':
        return ''
    rows = entry.get('files') or [obj]
    return '\n'.join(' · '.join(p for p in [clean_name(row.get('name')),
                      format_size(row.get('size')), format_date(row.get('modified') or row.get('created'))] if p)
                     for row in rows if row.get('type') == 'file')[:4096]


def directory_match_note(offer):
    from html import escape
    matches = offer.get('directory_matches') or [offer.get('directory_match') or {}]
    if not any(matches):
        return ''
    path = '；'.join(str(match.get('relative_path') or match.get('filename') or '') for match in matches)
    text = escape('本版匹配文件：' + path + '；目录入口，包内版本未验证')
    text = re.sub(r'([\\\[\]_*`|])', lambda m: '&#' + str(ord(m[0])) + ';', text)
    return '<strong>' + text + '</strong><br>'
