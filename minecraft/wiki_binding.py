"""Exact platform/build-to-article bindings with saved revision evidence.

Only presentation is changed. No version normalization, prefix fallback, source
record mutation, download union, or binary-equivalence claim is permitted here.
"""
from .config import DATA as CLOUD_DATA
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit
import json

DATA = (CLOUD_DATA / 'wiki_article_bindings.json')

@lru_cache(maxsize=1)
def load_bindings():
    try:
        return json.loads(DATA.read_text()).get('bindings', [])
    except (OSError, ValueError):
        return []

def article_binding(version, bindings=None):
    for row in load_bindings() if bindings is None else bindings:
        if (row.get('platform') != version.get('device')
                or row.get('raw_version') != version.get('v')
                or row.get('status') != 'verified_platform_internal'):
            continue
        evidence = row.get('evidence') or {}
        en = evidence.get('platform_infobox') or {}
        zh = evidence.get('article') or {}
        if (en.get('platform') != 'Windows 10'
                or en.get('internal') != version['v']
                or row.get('platform') != 'windows'
                or not en.get('revid') or not zh.get('revid')
                or en.get('zh_title') != row.get('title')):
            continue
        try:
            p = urlsplit(row.get('url') or '')
            if (p.scheme != 'https' or p.hostname != 'zh.minecraft.wiki'
                    or p.username or p.password or p.fragment or p.query
                    or not p.path.startswith('/w/')
                    or unquote(p.path[3:]).replace('_', ' ') != row.get('title')):
                continue
        except (ValueError, TypeError):
            continue
        return row
    return None

def article_note(version):
    row = article_binding(version)
    if not row:
        return ''
    return (f"**发布版**：`{row['release_name']}`；**Windows 包内部版本号**：`{version['v']}`。"
            f"更新正文与配图均对应 [{row['title']}]({row['url']})；"
            '保留来源原编号，不代表不同来源的安装包字节相同。')

def internal_release_description(dev, major, release_name):
    verified = []
    for row in load_bindings():
        v = {'device': dev, 'v': row.get('raw_version')}
        if (row.get('release_name') == release_name
                and '.'.join(str(row.get('raw_version', '')).split('.')[:2]) == str(major)
                and article_binding(v, [row])):
            verified.append(row['raw_version'])
    if verified:
        return ('Windows 包内部版本号 ' + '、'.join(sorted(set(verified)))
                + f' 对应发布版 {release_name}（词条以发布版命名）')
    return (f'Windows 包版本组 {major} 的发布版参考：{release_name}；'
            '具体安装包对应关系以单版本页已核验信息为准')
