"""MCAPKS upstream descriptions and supplementary entries, not APK proof."""
from html import escape
from urllib.parse import urlsplit


def _url(value):
    value = value or ''
    parsed = urlsplit(value)
    if (not value or value != value.strip() or any(ord(c) < 32 for c in value)
            or parsed.scheme not in ('http', 'https') or not parsed.hostname
            or parsed.username or parsed.password):
        raise ValueError('invalid MCAPKS source URL')
    return escape(value, quote=True)


def render_source_details(version):
    from .md import details
    rows = [version] + list((version.get('meta') or {}).get('release_members') or [])
    records = []
    seen = set()
    for row in rows:
        for record in ((row.get('meta') or {}).get('mcapks') or {}).get('records') or []:
            key = record.get('version')
            if key not in seen:
                records.append(record); seen.add(key)
    sections = []
    for record in records:
        items = record.get('web') or (record.get('web_raw') or {}).get('items') or []
        labelled = [item for item in items if item.get('description') or item.get('badges') or item.get('scope') == 'source_entry']
        extras = (record.get('web_raw') or {}).get('supplemental_links') or record.get('supplemental_links') or []
        if not labelled and not extras:
            continue
        content = ['<div class="mcapks-source-details">', '<p><strong>来源原版本：' + escape(str(record.get('version') or version.get('v') or '')) + '</strong></p>', '<ul>']
        for item in labelled:
            url = _url(item.get('url'))
            arch = item.get('arch') or ''
            role = {'arm64-v8a': '64 位 · arm64-v8a', 'armeabi-v7a': '32 位 · armeabi-v7a'}.get(arch, arch or '架构未标注')
            scope = item.get('scope')
            if scope == 'directory':
                role = '全版本目录（非当前版本单文件；不保证包含本版）'
            elif scope == 'source_entry':
                role += ' · 额外来源入口（非本版安装包）'
            elif scope != 'file':
                role += ' · 上游隐藏或未明确启用的入口'
            name = item.get('provider_raw') or item.get('provider') or '上游线路'
            badges = ' / '.join(str(x) for x in (item.get('badges') or []))
            description = item.get('description') or ''
            caption = escape(str(name)) + (' · ' + escape(badges) if badges else '')
            line = '<li><strong>' + caption + '</strong> — ' + escape(role)
            if description:
                line += '<br>' + escape(str(description))
            if item.get('password'):
                line += '<br>提取码：<code>' + escape(str(item['password'])) + '</code>'
            line += '<br><a href="' + url + '" target="_blank" rel="noopener noreferrer">查看上游入口</a></li>'
            content.append(line)
        content.append('</ul>')
        if extras:
            content.append('<p><strong>上游模板附加资源</strong>：以下入口见于页面模板，是否适用于当前版本、是否已启用，以上游说明为准；不计入本版安装包或架构覆盖。</p><ul>')
            seen_extra = set()
            for item in extras:
                key = (item.get('url'), item.get('modal'))
                if key in seen_extra:
                    continue
                seen_extra.add(key)
                content.append('<li><a href="' + _url(item.get('url')) + '" target="_blank" rel="noopener noreferrer">' + escape(str(item.get('text') or '附加资源')) + '</a> <small>（' + escape(str(item.get('modal') or '模板')) + '）</small></li>')
            content.append('</ul>')
        content.append('</div>')
        sections.append('\n'.join(content))
    if not sections:
        return ''
    intro = '以下保留 MCAPKS 上游的线路说明与标签，不代表本站验证了速度、免登录条件、文件签名或包内架构。\n\n'
    return details('MCAPKS 线路说明与附加入口', intro + '\n\n'.join(sections), kind='info', open_=False)
