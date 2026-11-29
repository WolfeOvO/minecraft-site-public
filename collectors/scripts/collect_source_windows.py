"""可移植生产缓存 collector；仅元数据 GET，无安装包下载或 SOAP。

seed_cache(snapshot, cache) 引导冻结证据。collect(cache, offline=True) 完全离线。
在线由 sync 提供已有 http_json/curl_html/解析与长 TTL 页缓存。
"""
from copy import deepcopy
import json
from pathlib import Path
import re
from urllib.parse import unquote
import xml.etree.ElementTree as ET


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def _safe(value, edu=False):
    return re.sub(r'[^0-9A-Za-z._()-]' if edu else r'[^0-9A-Za-z._-]', '_', value)


def seed_cache(snapshot, cache):
    cache = Path(cache)
    _write(cache / 'mcappx/bedrock.json', snapshot['bedrock_manifest'])
    p = cache / 'mcappx/sitemap.xml'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(snapshot['sitemap_xml'], encoding='utf-8')
    for ver, page in snapshot['bedrock_pages'].items():
        _write(cache / f'mcappx/pages/{_safe(ver)}.json', page['cards'])
    for dev, data in snapshot['education'].items():
        _write(cache / f'mcappx/edu/{dev}/directory.json', data['directory'])
        for ver, page in data['pages'].items():
            _write(cache / f'mcappx/edu/{dev}/{_safe(ver, True)}.json', page['parsed'])
    _write(cache / 'gdklinks/urls.json', snapshot['gdklinks'])
    _write(cache / 'gdklinks/version_targets.json', snapshot.get('gdk_version_targets', {}))


def collect(cache, offline=True, sync=None, sources=('mcappx', 'mcappx_edu', 'gdklinks')):
    cache = Path(cache)
    result = {'schema_version': 1, 'bedrock_manifest': {}, 'bedrock_pages': {},
              'education': {}, 'gdklinks': {}, 'gdk_version_targets': {}}
    if 'mcappx' in sources:
        if not offline:
            sync.http_json('https://data.mcappx.com/v2/bedrock.json',
                           cache_key='mcappx/bedrock.json', max_age=1800)
            pages, _ = sync.mcappx_page_map()
        else:
            pages = {}
            for node in ET.fromstring((cache / 'mcappx/sitemap.xml').read_text()).iter():
                if node.tag.rsplit('}', 1)[-1] != 'loc':
                    continue
                url = unquote(node.text or '')
                if re.search(r'/bedrock/[^/]+/[^/]+/$', url):
                    pages[url.rstrip('/').rsplit('/', 1)[-1]] = url
        result['bedrock_manifest'] = _read(cache / 'mcappx/bedrock.json')
        result['sitemap_xml'] = (cache / 'mcappx/sitemap.xml').read_text()
        import threading
        lock = threading.Lock()
        for ver, url in pages.items():
            path = cache / f'mcappx/pages/{_safe(ver)}.json'
            cards = _read(path) if offline else sync.mcappx_page_offers(ver, url, lock)
            if not cards:
                raise ValueError(f'缺少版本页证据，拒绝部分成功: {ver}')
            result['bedrock_pages'][ver] = {'page': url, 'cards': cards}
    if 'mcappx_edu' in sources:
        for dev, plat in [('edu_uwp', 'education-uwp'), ('edu_win32', 'education-win32')]:
            directory_path = cache / f'mcappx/edu/{dev}/directory.json'
            if offline:
                directory = _read(directory_path)
            else:
                base = f'https://www.mcappx.com/{plat}/'
                majors = sync.mcappx_edu.major_links(sync.curl_html(base), base)
                records = []
                for url in majors:
                    records.extend({'version': ver, 'channel': ch, 'url': page, 'major_url': url}
                                   for ver, ch, page in sync.mcappx_edu.major_versions(sync.curl_html(url), url))
                if not records:
                    if not directory_path.exists():
                        raise ValueError(f'{dev}: 目录无证据')
                    directory = _read(directory_path)
                else:
                    directory = {'base': base, 'majors': majors, 'records': records}
                    _write(directory_path, directory)
            pages = {}
            for row in directory['records']:
                ver = row['version']
                path = cache / f'mcappx/edu/{dev}/{_safe(ver, True)}.json'
                info = _read(path) if offline else sync._edu_cached(dev, ver, row['url'])
                if not info or not info.get('cards'):
                    raise ValueError(f'{dev} {ver}: 缺页面证据')
                pages[ver] = {**row, 'parsed': info}
            result['education'][dev] = {'directory': directory, 'pages': pages}
    if 'gdklinks' in sources:
        if not offline:
            sync.http_json(sync.GDK_LINKS_URL, cache_key='gdklinks/urls.json', max_age=3600)
        result['gdklinks'] = _read(cache / 'gdklinks/urls.json')
        path = cache / 'gdklinks/version_targets.json'
        result['gdk_version_targets'] = _read(path) if path.exists() else {}
    return result


def source_stores(sync, source):
    from source_repair_windows import apply
    snapshot = collect(sync.CACHE, offline=False, sync=sync, sources=(source,))
    docs = {dev: {'device': dev, 'versions': []} for dev in ('windows', 'edu_uwp', 'edu_win32')}
    out, _ = apply(docs, snapshot)
    stores = {dev: {v['v']: v for v in doc['versions']} for dev, doc in out.items()}
    return stores if source == 'mcappx_edu' else stores['windows']


def repair_cached_file(sync, dry=False):
    """替代遗留 reconcile/backfill 写入路径；由父集成 runner 决定调用。"""
    from source_repair_windows import apply
    docs = {dev: _read(sync.DATA / f'{dev}.json') for dev in ('windows', 'edu_uwp', 'edu_win32')}
    out, report = apply(docs, collect(sync.CACHE, offline=True))
    if not dry:
        for dev, doc in out.items():
            _write(sync.DATA / f'{dev}.json', doc)
    return report
