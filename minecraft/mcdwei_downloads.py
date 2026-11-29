"""Presentation of MCDownload's retained archive item, not its query version."""
from urllib.parse import urlsplit
import re


def archive_item(offer):
    """Only use the original item bound to this exact source URL and ABI."""
    if offer.get('source') != 'mcdwei' or offer.get('scope') not in ('file', 'package'):
        return {}
    upstream = offer.get('upstream') or {}
    item = upstream.get('item') or {}
    if item.get('url') != offer.get('url') or upstream.get('arch') != offer.get('arch'):
        return {}
    parsed = urlsplit(item.get('url') or '')
    if parsed.scheme != 'https' or parsed.username or parsed.password:
        return {}
    share = parsed.hostname == 'yun.139.com' and item.get('type') == 'mcpe-archive'
    resolver = (parsed.hostname == 'ruanhor.dpdns.org'
                and parsed.path.startswith('/a/g/download-netdist-files/')
                and upstream.get('source') == 'R2:mcdownload.data.json#legacy(https://archive.org/metadata/mcpe-apk)')
    return item if share or resolver else {}


def archive_caption(offer):
    """A literal item name outranks a broad API query returning several builds."""
    name = str(archive_item(offer).get('name') or '')
    match = re.fullmatch(
        r'移动云盘(?:\(archive\.org\s*存档\)|-本站解析直链)\s+'
        r'(\d+(?:\.\d+)+(?:\.b\d+)?(?: build \d+)?)'
        r'(?:\s+\((=[^()\r\n]+)\))?', name)
    if not match:
        return ''
    return match[1] + ('（' + match[2] + '）' if match[2] else '')


def archive_note(version):
    """Retain upstream attribution without claiming a verified file transfer."""
    if any(archive_item(offer) for offer in version.get('offers') or []):
        return ('<p class="mc-archive-provenance">下载存储：移动云盘；'
                '归档出处（上游标注）：archive.org。</p>')
    return ''
