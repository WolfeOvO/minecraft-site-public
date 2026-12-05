"""Offline MCDownload renderers. Never request upstream pages or resolve files."""
from html import escape
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import quote, urlsplit

from .md import button, details
from .config import bjt
import hashlib
import json


def _sanitize(value):
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in ('mcappxResponse', 'mcappx_response') and isinstance(item, str):
            raw = item.encode('utf-8')
            result[key] = {'status': 'challenge' if ('Just a moment' in item or 'cloudflare' in item.lower()) else 'unparsed',
                           'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
        else:
            result[key] = _sanitize(item)
    return result


def build_mcdwei(snapshot):
    """Return generated Markdown + sanitized public JSON; no I/O or network."""
    if not snapshot:
        return {}
    if snapshot.get('schema_version') != 2:
        raise ValueError('MCDownload snapshot schema_version must be 2')
    public = _sanitize(snapshot)
    pages = build_fcl_pages(public.get('fcl') or {})
    if (public.get('axolotl') or {}).get('versions'):
        pages.update(build_axolotl_pages(public['axolotl']))
    pages['minecraft/help/mcdownload.md'] = help_page(public)
    pages['assets/mcdwei/metadata.json'] = json.dumps(public, ensure_ascii=False, indent=2) + '\n'
    return pages


def build_fcl_pages(fcl):
    """One index plus one release page per upstream release; no giant tab set."""
    releases = fcl.get('versions') or []
    total = sum(len(r.get('assets_files') or []) for r in releases)
    root = 'minecraft/launchers/fcl'
    index = ['# FCL 历史版本', '', f'当前快照：{len(releases)} 个发布 · {total} 个资产。', '',
             '[来源与字段说明](../../help/mcdownload.md) · [Java 启动器](../../java/index.md)', '']
    pages = {}
    for release in releases:
        # Stable path identity: prepending a release must not change old URLs.
        identity = str(release.get('github_url') or release.get('name') or '')
        slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', str(release.get('name', ''))).strip('-')[:70] or 'release'
        suffix = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:10]
        rel = f'{root}/{slug}-{suffix}.md'
        # Match major-version indexes: a heading, native non-collapsible
        # file-info admonition, then a wide link to the existing release page.
        assets = release.get('assets_files') or []
        info = [f'- 资产数量：{len(assets)} 个资产',
                '- ' + _link('GitHub 原发布', release.get('github_url', '')),
                '- 源 created_at：' + _text(bjt(release.get('created_at'))),
                '- 源 updated_at：' + _text(bjt(release.get('updated_at')))]
        for asset in assets:
            info.append('- 原文件名：' + _code(asset.get('name', '')) +
                        '；字节大小：' + _code(asset.get('size', '未知')) + ' B' +
                        '；content_type：' + _code(asset.get('content_type', '')))
        index += ['## FCL · ' + _text(release.get('name', '')), '',
                  '!!! info "文件详情"', '',
                  '\n'.join('    ' + line for line in info), '',
                  f'[查看下载页 · {len(assets)} 个资产 :material-download:]({PurePosixPath(rel).name})'
                  '{ .md-button .button-wide }', '']
        body = ['# FCL · ' + _text(release.get('name', '')), '',
                '[← 历史总览](index.md)', '',
                '- ' + _link('GitHub 原发布', release.get('github_url', '')),
                '- 源 created_at：' + _text(bjt(release.get('created_at'))),
                '- 源 updated_at：' + _text(bjt(release.get('updated_at'))), '',
                '## 下载文件', '']
        for asset in release.get('assets_files') or []:
            name = str(asset.get('name', ''))
            match = re.search(r'-(arm64-v8a|armeabi-v7a|x86_64|x86|all)\.apk$', name, re.I)
            arch = match.group(1) if match else '未知'
            if 'catalog_control' in asset:
                from .catalog.render import render_control
                download=render_control(asset['catalog_control'])
            elif __import__('os').environ.get('MINECRAFT_CATALOG'):
                raise ValueError('FCL asset has no compiled catalog control')
            else:
                download=(button(_http(asset.get('download_url', '')))
                          if _http(asset.get('download_url', '')) else '_上游未提供有效下载地址。_')
            lines = ['- 原文件名：' + _code(name),
                     '- 架构（从文件名派生）：' + _code(arch),
                     '- 字节大小：' + _code(asset.get('size', '未知')) + ' B',
                     '- content_type：' + _code(asset.get('content_type', '')), '',
                     download]
            body += [details(_text(name),
                             '\n'.join(lines), open_=False), '']
        pages[rel] = '\n'.join(body) + '\n'
    pages[f'{root}/index.md'] = '\n'.join(index) + '\n'
    return pages


def build_axolotl_pages(axolotl):
    """Axolotl launcher history: one index plus one page per upstream release."""
    releases = axolotl.get('versions') or []
    total = sum(len(r.get('assets_files') or []) for r in releases)
    root = 'minecraft/launchers/axolotl'
    index = ['# Axolotl 启动器历史版本', '',
             f'当前快照：{len(releases)} 个发布 · {total} 个资产。', '',
             '[来源与字段说明](../../help/mcdownload.md) · [Java 启动器](../../java/index.md)', '']
    pages = {}
    for release in releases:
        identity = str(release.get('github_url') or release.get('name') or '')
        slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', str(release.get('name', ''))).strip('-')[:70] or 'release'
        suffix = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:10]
        rel = f'{root}/{slug}-{suffix}.md'
        assets = release.get('assets_files') or []
        info = [f'- 资产数量：{len(assets)} 个资产',
                '- ' + _link('GitHub 原发布', release.get('github_url', '')),
                '- 源 created_at：' + _text(bjt(release.get('created_at'))),
                '- 源 updated_at：' + _text(bjt(release.get('updated_at')))]
        for asset in assets:
            info.append('- 原文件名：' + _code(asset.get('name', '')) +
                        '；字节大小：' + _code(asset.get('size', '未知')) + ' B' +
                        '；content_type：' + _code(asset.get('content_type', '')))
        index += ['## Axolotl · ' + _text(release.get('name', '')), '',
                  '!!! info "文件详情"', '',
                  '\n'.join('    ' + line for line in info), '',
                  f'[查看下载页 · {len(assets)} 个资产 :material-download:]({PurePosixPath(rel).name})'
                  '{ .md-button .button-wide }', '']
        body = ['# Axolotl · ' + _text(release.get('name', '')), '',
                '[← 历史总览](index.md)', '',
                '- ' + _link('GitHub 原发布', release.get('github_url', '')),
                '- 源 created_at：' + _text(bjt(release.get('created_at'))),
                '- 源 updated_at：' + _text(bjt(release.get('updated_at'))), '',
                '## 下载文件', '']
        for asset in assets:
            name = str(asset.get('name', ''))
            arch = _asset_arch(name)
            body += [details(_text(name),
                             '\n'.join(['- 原文件名：' + _code(name),
                                        '- 架构（从文件名派生）：' + _code(arch),
                                        '- 包类型（从扩展名派生）：' + _code(_asset_kind(name)),
                                        '- 字节大小：' + _code(asset.get('size', '未知')) + ' B',
                                        '- content_type：' + _code(asset.get('content_type', '')), '',
                                        _asset_download(asset)]), open_=False), '']
        pages[rel] = '\n'.join(body) + '\n'
    pages[f'{root}/index.md'] = '\n'.join(index) + '\n'
    return pages


def _asset_arch(name):
    for pattern, label in ((r'aarch64|arm64', 'ARM64'), (r'x86_64|amd64|x64', 'x86_64'),
                           (r'\bi686\b|\bx86\b', 'x86'), (r'universal', '通用'), (r'\barm\b', 'ARM')):
        if re.search(pattern, name, re.I):
            return label
    return '未知'


def _asset_kind(name):
    return re.sub(r'.*\.', '', name).lower() or '未知'


def _asset_download(asset):
    if 'catalog_control' in asset:
        from .catalog.render import render_control
        return render_control(asset['catalog_control'])
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        raise ValueError('Axolotl asset has no compiled catalog control')
    return (button(_http(asset.get('download_url', '')))
            if _http(asset.get('download_url', '')) else '_上游未提供有效下载地址。_')


def help_page(snapshot):
    """Single home for source limitations, tools and official/fallback links."""
    static = snapshot.get('static') or {}
    tools = static.get('tools') or []
    releases = (snapshot.get('fcl') or {}).get('versions') or []
    assets = sum(len(r.get('assets_files') or []) for r in releases)
    axolotl = (snapshot.get('axolotl') or {}).get('versions') or []
    axolotl_assets = sum(len(r.get('assets_files') or []) for r in axolotl)
    lines = ['# MCDownload · 元数据、工具与外链', '',
             '[FCL 历史总览](../launchers/fcl/index.md) · [元数据 JSON](../../assets/mcdwei/metadata.json)', '',
             '## 字段与来源口径', '',
             '- Android / Windows 精确版本页的折叠区保留原版本、beta 渠道、架构、原 item 名、type、来源与请求地址。',
             '- 源展示日期不是官方发布日期；1970-01-01 为未知占位。列表参考体积不是各架构、各文件的准确字节数。',
             '- UpdateID 是 Xbox 标识，不是可点击下载地址。Windows 未声明架构的条目仍保留在元数据中，不造安装包。',
             '- 游戏条目未提供逐文件体积或哈希；FCL 资产有各自字节大小与 content_type，但未提供哈希，不补造校验值。',
             '- FCL 架构从文件名派生，不代表已检验 APK 内容。created_at / updated_at 和根时间戳保留各自源语义。',
             f'- 当前 FCL 接口快照含 {len(releases)} 个发布、{assets} 个资产，并非官方完整历史；请在原 GitHub 发布页查询其余历史。',
             *([f'- 当前 Axolotl 接口快照含 {len(axolotl)} 个发布、{axolotl_assets} 个资产；资产地址是上游接口给出的 gh-proxy 前缀地址，未改写也未转存。']
               if axolotl else []),
             '- 下载保留 API 返回的原始 URL，不按上游 notice 改写镜像。链接未执行文件下载或内容校验，不能视为已验证可下载。',
             '', '## 工具与组件', '',
             f'{len(tools)} 类工具 · {sum(len(t.get("downloads") or []) for t in tools)} 个架构入口。', '',
             _link('原工具栏目', static.get('tools_page', '')) + ' · ' + _link('MCAPPX 来源页面', static.get('tools_source', '')),
             '', '以下是上游静态入口，不是版本 API；无版本、日期、体积或哈希，不把 dindex 当稳定文件 ID。']
    for tool in tools:
        lines += ['', '### ' + _text(tool.get('name', '')), '']
        for entry in tool.get('downloads') or []:
            if 'catalog_control' in entry:
                from .catalog.render import render_link
                link=render_link(entry['catalog_control'])
            elif __import__('os').environ.get('MINECRAFT_CATALOG'):
                raise ValueError('Tool download has no compiled catalog control')
            else:link=_link(entry.get('arch', ''),entry.get('url', ''))
            lines.append('- '+link)
    empty = [r for r in snapshot.get('catalogs', {}).get('mcpc', {}).get('data', {}).get('versions', []) if not r.get('archs')]
    if empty:
        lines += ['', '## Windows 无架构记录', '', f'{len(empty)} 个未声明架构的原始版本；仅保留记录，不提供下载按钮。', '']
        lines += ['- ' + _code(row.get('version', '')) for row in empty]
    lines += ['', '## 官方网站与备用入口', '']
    for item in static.get('official_links') or []:
        lines.append('- ' + _link(item.get('name', ''), item.get('url', '')) + '：' + _text(item.get('kind', '')) + '；仅外链，不托管安装包。')
    pcl = static.get('pcl') or {}
    lines += ['- ' + _link('PCL 备用入口的原页面', pcl.get('upstream_page', '')) + '：' + _text(pcl.get('restriction', '')) + '。' + _text(pcl.get('version_note', '')),
              '', '## 使用边界', '',
              '- MCDownload 为社区站点，与 Mojang / Microsoft 无隶属关系。公开 API 可读取不等于数据库、游戏或备用包再分发授权。',
              '- 上游网页 robots 禁止爬取；本页基于已存审计快照及公开 API 元数据，不扩抓网页、不转载正文。长期批量接入须确认上游许可与缓存政策。',
              '- 未执行移动云盘列目录或换直链；这些操作涉及登录与游客配额，不在构建期间访问。',
              '- 公开接口文档：' + _link('MCDownload API', 'https://developers.ruanhor.dpdns.org/zh/api/mcdownload.html')]
    return '\n'.join(lines) + '\n'


def _text(value):
    # Encode Markdown metacharacters as entities after HTML escaping. This also
    # prevents table/admonition injection, including hostile multiline strings.
    value = escape(str(value if value is not None else ''), quote=True)
    return ''.join(f'&#{ord(char)};' if char in '\\`*_{}[]()|#!\r\n' else char for char in value)


def _code(value):
    return '<code>' + _text(value) + '</code>'


def _http(value):
    if not isinstance(value, str) or any(ord(c) < 33 for c in value) or '\\' in value:
        return ''
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            return ''
        parsed.port
    except ValueError:
        return ''
    return value


def _link(label, url):
    from .mcappx_entry import is_node, landing_for, valid_page, canonical_page
    if is_node(url):
        url = landing_for(url) or ''
        label = 'MCAPPX 下载页'
    elif valid_page(url):
        url = canonical_page(url)
    safe = _http(url)
    if not safe:
        return _text(label)
    return f'<a href="{escape(safe, quote=True)}">{_text(label)}</a>'


def _relative(page_path, target):
    return posixpath.relpath(target, str(PurePosixPath(page_path).parent))


def attach_metadata(doc, snapshot):
    """Overlay exact source records on rendered cards, including Wiki placeholders."""
    import copy
    platform = {'android': 'mcbe', 'windows': 'mcpc'}.get(doc.get('device'))
    if not platform or not snapshot:
        return
    exact = {v['v']: v for v in doc.get('versions', [])}
    aliases = {}
    for version in doc.get('versions', []):
        for field in ('aliases', 'merged_builds'):
            for name in version.get('meta', {}).get(field, []):
                aliases.setdefault(name, version)
    for row in snapshot.get('catalogs', {}).get(platform, {}).get('data', {}).get('versions', []):
        target = exact.get(row['version']) or aliases.get(row['version'])
        if target is None:
            continue
        meta = target.setdefault('meta', {}).setdefault('mcdwei', {'raw_versions': [], 'records': []})
        if any(record.get('version') == row['version'] for record in meta.get('records', [])):
            continue
        record = copy.deepcopy(row)
        record.update(summary=copy.deepcopy(row), list_source=snapshot['catalogs'][platform].get('__source'), details={})
        for arch in row.get('archs', []):
            entry = snapshot['details'].get('|'.join((platform, row['version'], arch)))
            if not entry:
                continue
            response = entry['response']
            record['details'][arch] = {'downloads': copy.deepcopy(response['data']['data']['downloads']),
                                       'source': response.get('__source'), 'cached': response.get('__cached'),
                                       'request_url': entry['request_url']}
        meta.setdefault('raw_versions', []).append(row['version'])
        meta.setdefault('records', []).append(record)


def metadata_notes(version, page_path=None):
    """Collapsed provenance for one precise version, never the latest summary."""
    meta = (version.get('meta') or {}).get('mcdwei') or {}
    records = meta.get('records') or []
    if not records:
        return ''
    page_path = page_path or 'download/unknown/unknown/version.md'
    asset = _relative(page_path, 'assets/mcdwei/metadata.json')
    help_url = _relative(page_path, 'minecraft/help/mcdownload.md')
    lines = [f'[元数据 JSON]({asset}) · [字段说明]({help_url})', '',
             '- 原始版本名单：' + '、'.join(_code(x) for x in meta.get('raw_versions', [])),
             '- ' + _link('MCDownload 首页', 'https://mcd.wei.qzz.io/') + '（仅作元数据来源，不是逐版本下载页）']
    for record in records:
        date = str(record.get('date') or '')
        date = '未知' if not date or date.startswith('1970-01-01') else date
        lines += ['', '- 原始版本：' + _code(record.get('version', '')),
                  '    - 原始渠道：' + ('测试版' if record.get('beta') else '正式版'),
                  '    - 源展示日期：' + _text(date),
                  '    - 列表参考体积：' + _text(record.get('size') or '未知'),
                  '    - 列表来源：' + _code(record.get('list_source', '')),
                  '    - 声明架构：' + ('、'.join(_code(a) for a in record.get('archs', [])) or '未声明架构')]
        for arch, detail in (record.get('details') or {}).items():
            lines += ['    - 架构：' + _code(arch),
                      '        - 详情来源：' + _code(detail.get('source', '')),
                      '        - 缓存标记：' + _code(detail.get('cached', '未知')),
                      '        - 请求：' + _link(detail.get('request_url', ''), detail.get('request_url', ''))]
            for item in detail.get('downloads') or []:
                from .mcappx_entry import is_node
                value = item.get('url', '')
                if is_node(value) or item.get('type') in ('mcappx-jp', 'mcappx-us'):
                    continue  # Raw nodes remain in JSON, not visitor-facing entries.
                prefix = 'UpdateID' if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', str(value)) else '原始标识'
                if item.get('catalog_control'):
                    from .catalog.render import render_link
                    dest=render_link(item['catalog_control'],'原始链接')
                elif __import__('os').environ.get('MINECRAFT_CATALOG') and _http(value):
                    raise ValueError('Metadata download reference has no compiled control')
                else:dest = _link('原始链接', value) if _http(value) else prefix + '：' + _code(value)
                lines.append('        - 原 item 名：' + _code(item.get('name', '')) +
                             '；type：' + _code(item.get('type', '')) + '；' + dest)
    return details('MCDownload 原始元数据', '\n'.join(lines), open_=False)
