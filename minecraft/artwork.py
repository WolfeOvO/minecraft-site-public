"""Optional Minecraft Wiki artwork; never reads download data or counters."""
from html import escape
import re
from urllib.parse import unquote, urlsplit


def image_language(asset):
    """Use explicit Wiki file naming, never gallery order or edition guesses."""
    title = str(asset.get('file_title') or asset.get('requested') or '')
    if not title:
        title = unquote(urlsplit(asset.get('url') or '').path.rsplit('/', 1)[-1])
    title = title.replace('_', ' ')
    if re.search(r'\bTraditional\s+(?:HK|Hong Kong)\b', title, re.I):
        return '繁体中文（香港）'
    if re.search(r'\bTraditional\b|繁體|繁体', title, re.I):
        return '繁体中文'
    if re.search(r'\bSimplified\b|简体|簡體', title, re.I):
        return '简体中文'
    if re.search(r'\bEnglish\b', title, re.I):
        return '英语'
    return ''


def image_label(asset, label):
    language = image_language(asset)
    return label + ' · ' + language if language and language not in label else label


def _http_url(value):
    if not isinstance(value, str) or any(ord(c) <= 32 or ord(c) == 127 for c in value) or '\\' in value:
        return ''
    try:
        parsed = urlsplit(value)
        if (parsed.scheme.lower() in ('http', 'https') and parsed.hostname and
                parsed.username is None and parsed.password is None):
            parsed.port  # Reject malformed ports rather than repairing the source token.
            return value
    except ValueError:
        pass
    return ''


def _figure(asset, label, logo=False):
    if not isinstance(asset, dict) or not _http_url(asset.get('url')):
        return ''
    cls = 'wiki-artwork__logo' if logo else 'wiki-artwork__figure'
    url = escape(asset['url'], quote=True)
    src = url
    label = _tab_label(image_label(asset, label))
    source = _http_url(asset.get('descriptionurl'))
    source_link = f' · <a href="{escape(source, quote=True)}">Wiki 来源</a>' if source else ''
    raw_rights = asset.get('rights')
    if isinstance(raw_rights, dict):
        rights = ('图片版权归 Mojang Studios。' if 'License Mojang' in raw_rights.get('license_templates', []) else '')
    else:
        rights = ' '.join(str(raw_rights or '').split())
    rights = _tab_label(rights[:159] + '…' if len(rights) > 160 else rights)
    rights = f'<small>{rights}</small>' if rights else ''
    width, height = asset.get('width'), asset.get('height')
    dimensions = (f' width="{width}" height="{height}"' if
                  type(width) is int and type(height) is int and width > 0 and height > 0 else '')
    return (f'<figure class="{cls}">'
            f'<a class="wiki-artwork__image" href="{url}">'
            f'<img src="{src}" alt="{label}"{dimensions} '
            f'loading="lazy" decoding="async"></a>'
            f'<figcaption><span>{label}</span>{source_link}'
            f'{rights}</figcaption></figure>')


def _tab_label(value):
    # Encode Markdown punctuation too: labels pass through pymdownx/Markdown.
    value = ' '.join(str(value).split())
    return ''.join(c if c.isalnum() or c.isspace() else
                   escape(c, quote=True) if c in '<>&\"\'' else f'&#{ord(c)};' for c in value)


def render_artwork(dev, major, metadata):
    """Return HTML for one update, native md.tabs Markdown for multiple updates.

    Input: {devices: {dev: {str(major): {groups: [...]}}}}. Empty/invalid
    assets are omitted. No I/O or metadata mutation; originals remain link
    targets and image src always use the exact external original URL.
    Duplicate file titles/original URLs are removed within each update, not
    across tabs (each tab remains self-contained). Rights are untrusted text.
    """
    node = metadata
    for key in ('devices', dev, str(major), 'groups'):
        if not isinstance(node, dict):
            return ''
        node = node.get(key)
    if not isinstance(node, list):
        return ''
    output = []
    for group in node:
        if not isinstance(group, dict):
            continue
        seen_files, seen_urls = set(), set()
        figures = {}
        for key, caption in [('logo', '更新徽标'), ('artwork', '主视觉'), ('screenshot', '游戏界面')]:
            asset = group.get(key)
            figure = _figure(asset, caption, key == 'logo')
            if not figure:
                continue
            file_title = str(asset.get('file_title') or '')
            url = asset['url']
            if (file_title and file_title in seen_files) or url in seen_urls:
                continue
            if file_title:
                seen_files.add(file_title)
            seen_urls.add(url)
            figures[key] = figure
        if not figures:
            continue
        title = str(group.get('title') or group.get('wiki_title') or '更新图片')
        wiki = _http_url(group.get('wiki_url'))
        safe_title = _tab_label(title)
        heading = (f'<a href="{escape(wiki, quote=True)}">{safe_title}</a>' if wiki else safe_title)
        grid = ''.join(figures.get(key, '') for key in ('artwork', 'screenshot'))
        body = ('<div class="wiki-artwork" role="region" aria-label="更新图片">'
                f'<p class="wiki-artwork__title">{heading}</p>' + figures.get('logo', '') +
                (f'<div class="wiki-artwork__grid">{grid}</div>' if grid else '') + '</div>')
        output.append((_tab_label(title), body))
    if len(output) == 1:
        return output[0][1]
    if output:
        from .md import tabs
        # Do not nest tab syntax in md_in_html: its HTML preprocessor can split
        # one native tabset at inner closing divs. Plain md.tabs stays native.
        return '<p class="wiki-artwork__hint">多个更新：横向滑动标签查看其余更新。</p>\n\n' + tabs(output)
    return ''
