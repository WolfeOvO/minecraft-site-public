"""Java 官方补全候选；纯 apply 与生产 collector 共用原始字节验证。"""
import copy
import hashlib
import json
import re

LABELS = {'client': '客户端 JAR', 'server': '服务端 JAR',
          'windows_server': '旧版 Windows 服务端 EXE'}
CHANNEL_NAMES = {'release': '正式版', 'snapshot': '快照',
                 'old_beta': '旧版 Beta', 'old_alpha': '旧版 Alpha'}
MANIFEST_URL = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'


def validate_detail(item, raw):
    if not isinstance(raw, bytes):
        raise ValueError('detail must be original bytes')
    if not re.fullmatch(r'[0-9a-f]{40}', item.get('sha1', '')):
        raise ValueError('invalid manifest sha1')
    if hashlib.sha1(raw).hexdigest() != item['sha1']:
        raise ValueError('manifest SHA1 mismatch: ' + item['id'])
    detail = json.loads(raw)
    if detail.get('id') != item['id']:
        raise ValueError('detail id mismatch')
    for art in LABELS:
        entry = (detail.get('downloads') or {}).get(art)
        if entry is not None and (not isinstance(entry.get('size'), int)
                or isinstance(entry['size'], bool) or entry['size'] <= 0
                or not re.fullmatch(r'[0-9a-f]{40}', entry.get('sha1', ''))
                or not entry.get('url', '').startswith(('https://', 'http://'))):
            raise ValueError('invalid download metadata: ' + art)
    return detail


def official_offer(item, art, download):
    return {'source': 'mojang', 'provider': 'Mojang 官方 · ' + LABELS[art],
            'kind': 'direct', 'url': download['url'], 'arch': '',
            'size': download['size'], 'checksum_type': 'sha1',
            'checksum': download['sha1'], 'scope': 'file',
            'note': '官方 ' + CHANNEL_NAMES.get(item['type'], item['type']),
            'password': '', 'artifact': art}


def apply(docs, snapshot):
    """无 IO，无输入修改；不完整/不可信快照直接拒绝，不产空快照。"""
    manifest = snapshot['manifest']
    items = {x['id']: x for x in manifest['versions']}
    if not items or len(items) != len(manifest['versions']):
        raise ValueError('empty or duplicate manifest')
    details = {key: validate_detail(item, snapshot['details'][key])
               for key, item in items.items()}
    newdocs = copy.deepcopy(docs)
    report = {'added_windows_server': 0, 'manifest_updated': 0,
              'verified_details': len(details)}
    for version in newdocs['java']['versions']:
        owns_official = ('mojang' in version.get('sources', []) or
                         any(offer.get('source') == 'mojang'
                             for offer in version.get('offers', [])))
        if not owns_official:
            continue
        key = version['v']
        if key not in items:
            raise ValueError('version absent from snapshot: ' + key)
        item = items[key]
        meta = version.setdefault('meta', {}).setdefault('mojang', {})
        if any(meta.get(k) != v for k, v in item.items()):
            report['manifest_updated'] += 1
        meta.update(copy.deepcopy(item))
        meta['manifest'] = item['url']  # 兼容既有 UI 文件详情入口
        exe = (details[key].get('downloads') or {}).get('windows_server')
        if exe:
            old = [o for o in version['offers'] if o.get('source') == 'mojang'
                   and o.get('artifact') == 'windows_server']
            want = official_offer(item, 'windows_server', exe)
            if old:
                if len(old) != 1 or any(old[0].get(k) != want[k]
                        for k in ('url', 'size', 'checksum', 'checksum_type', 'provider')):
                    raise ValueError('conflicting existing windows_server: ' + key)
            else:
                version['offers'].append(want)
                report['added_windows_server'] += 1
        version['offer_count'] = len(version['offers'])
        version['providers'] = sorted({o['provider'] for o in version['offers']})
    return newdocs, report


# IO 与 apply 分离；缓存按 URL + manifest SHA1 定位，内容逐次验 SHA1。
def detail_cache_path(item, cache_dir):
    from pathlib import Path
    key = hashlib.sha256((item['url'] + '\n' + item['sha1']).encode()).hexdigest()
    return Path(cache_dir) / 'mojang-raw' / (key + '.json')


def _atomic_bytes(path, raw):
    import os
    import uuid
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_detail(item, cache_dir, get_bytes):
    path = detail_cache_path(item, cache_dir)
    if path.exists():
        try:
            raw = path.read_bytes()
            validate_detail(item, raw)
            return raw
        except (ValueError, OSError):
            pass
    raw = get_bytes(item['url'])
    validate_detail(item, raw)
    _atomic_bytes(path, raw)
    return raw


def network_get(url):
    """仅小型 JSON GET；硬限 8 MiB、30秒，不下载游戏包。"""
    from urllib.request import Request, urlopen
    with urlopen(Request(url, headers={'User-Agent': 'Gamelib-Java-Metadata/1.0'}),
                 timeout=30) as response:
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('metadata response exceeds 8 MiB')
    return raw


def collect(cache_dir, get_bytes=None, manifest_raw=None, max_requests=1000):
    """生产入口；源失败抛异常，不返回缺详情/空清单。"""
    get_bytes = get_bytes or network_get
    used = 0
    def bounded_get(url):
        nonlocal used
        if used >= max_requests:
            raise RuntimeError('request budget exhausted')
        used += 1
        return get_bytes(url)
    if manifest_raw is None:
        manifest_raw = bounded_get(MANIFEST_URL)
    manifest = json.loads(manifest_raw)
    items = manifest['versions']
    if not items or len({x['id'] for x in items}) != len(items):
        raise ValueError('empty or duplicate manifest')
    details = {x['id']: load_detail(x, cache_dir, bounded_get) for x in items}
    return {'manifest': manifest, 'manifest_raw': manifest_raw, 'details': details,
            'requests': used}


def save_snapshot(snapshot, directory):
    """原始字节内容寻址，最后原子替换 index；失败不覆盖旧完整索引。"""
    from pathlib import Path
    directory = Path(directory)
    entries = snapshot['manifest']['versions']
    if not entries:
        raise ValueError('empty manifest')
    for item in entries:
        validate_detail(item, snapshot['details'][item['id']])
    manifest_raw = snapshot['manifest_raw']
    if json.loads(manifest_raw) != snapshot['manifest']:
        raise ValueError('manifest raw mismatch')
    def blob(raw):
        digest = hashlib.sha256(raw).hexdigest()
        relative = 'raw/' + digest + '.json'
        _atomic_bytes(directory / relative, raw)
        return {'path': relative, 'sha256': digest}
    index = {'schema': 1, 'manifest': blob(manifest_raw), 'details': {
        item['id']: blob(snapshot['details'][item['id']]) for item in entries}}
    _atomic_bytes(directory / 'snapshot.json',
                  json.dumps(index, ensure_ascii=False, indent=2).encode())


def load_snapshot(directory):
    from pathlib import Path
    directory = Path(directory)
    index = json.loads((directory / 'snapshot.json').read_bytes())
    if index['schema'] != 1:
        raise ValueError('unsupported snapshot schema')
    def blob(entry):
        path = (directory / entry['path']).resolve()
        if not path.is_relative_to(directory.resolve()):
            raise ValueError('unsafe snapshot path')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry['sha256']:
            raise ValueError('snapshot SHA256 mismatch')
        return raw
    manifest_raw = blob(index['manifest'])
    manifest = json.loads(manifest_raw)
    if not manifest['versions']:
        raise ValueError('empty manifest')
    details = {item['id']: blob(index['details'][item['id']])
               for item in manifest['versions']}
    for item in manifest['versions']:
        validate_detail(item, details[item['id']])
    return {'manifest': manifest, 'manifest_raw': manifest_raw, 'details': details}
