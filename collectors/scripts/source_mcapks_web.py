"""MCAPKS full-DOM evidence parser, stdlib only; never executes JavaScript."""
import hashlib
import base64
import copy
import json
from pathlib import Path
import time
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

ARCH = {'v7a': 'armeabi-v7a', 'v8a': 'arm64-v8a'}
WEB_REQUEST_PROFILE = 'mobile-android-v1'
WEB_USER_AGENT = ('Mozilla/5.0 (Linux; Android 14; V2419A) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/132.0.0.0 Mobile Safari/537.36')
DIRECTORY_URLS = frozenset((
    'https://drive.uc.cn/s/a0911316432c4?public=1',
    'https://drive.uc.cn/s/ff05eab2ed784?public=1',
    'https://pan.baidu.com/s/1UHsMNkuiJZXOeYyaz6oZJw?pwd=KLPZ',
    'https://pan.quark.cn/s/26d1e54c93a4',
    'https://pan.quark.cn/s/d0b96832029e',
    'https://pan.xunlei.com/s/VO79Ia2GS7q5mdCfpjtM0bNTA1?pwd=deq7',
    'https://pan.xunlei.com/s/VO79LM2Bzm3yvCBXkZ-4CI7DA1?pwd=tqvw',
))


def provider_name(value):
    return {'光鸭云盘': '光鸭网盘', '迅雷云盘': '迅雷网盘', '移动网盘': '移动云盘'}.get(value, value)


def valid_url(value):
    if not isinstance(value, str) or value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    try:
        p = urlsplit(value)
        return p.scheme in ('http', 'https') and bool(p.hostname) and not any(c.isspace() for c in p.netloc)
    except ValueError:
        return False


class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []

    def has(self, cls):
        return cls in self.attrs.get('class', '').split()

    def descendants(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.descendants()

    def ancestor(self, cls):
        node = self.parent
        while node is not None:
            if node.has(cls):
                return node
            node = node.parent
        return None

    def text(self):
        def strings(node):
            for c in node.children:
                if isinstance(c, str):
                    if c.strip():
                        yield c.strip()
                else:
                    yield from strings(c)
        return ' '.join(strings(self))


class DOM(HTMLParser):
    VOID = frozenset('area base br col embed hr img input link meta param source track wbr'.split())

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.current = Node()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.current
        while node.parent is not None:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


def parse_html(version, info_key, raw, request_url):
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    dom = DOM()
    dom.feed(raw.decode('utf-8'))
    dom.close()
    nodes = list(dom.root.descendants())
    active = {n.attrs.get('data-bs-target', '').lstrip('#') for n in nodes if n.tag == 'button' and n.attrs.get('data-bs-toggle') == 'modal'}
    items = []
    for card in nodes:
        if not card.has('download-item'):
            continue
        modal = card.ancestor('modal')
        mid = modal.attrs.get('id', '') if modal else ''
        typ = next((t for t in ARCH if mid == t + 'download'), '')
        descendants = list(card.descendants())
        title_node = next((n for n in descendants if n.has('download-title')), None)
        anchor = next((n for n in descendants if n.tag == 'a' and 'href' in n.attrs), None)
        match = re.search(r'openCardModal\((.*)\)', card.attrs.get('onclick', ''), re.S)
        args = re.findall(r"'((?:\\.|[^'\\])*)'", match.group(1)) if match else []
        prov = args[0] if args else (title_node.text() if title_node else '')
        url = anchor.attrs['href'] if anchor else (args[1] if len(args) > 1 else '')
        if not valid_url(url):
            raise ValueError(f'invalid literal MCAPKS download-item URL: {url!r}')
        badges = [n.text() for n in title_node.descendants() if n.has('badge')] if title_node else []
        extra = card.ancestor('collapse') is not None
        enabled = bool(typ and mid in active)
        scope = 'directory' if url in DIRECTORY_URLS or any('全版本' in b for b in badges) else ('source_entry' if extra else ('file' if enabled else 'unknown'))
        desc = next((n for n in descendants if n.has('download-desc')), None)
        items.append({'provider': provider_name(prov), 'provider_raw': prov, 'url': url,
                      'password': args[2] if len(args) > 2 else '', 'arch': ARCH.get(typ, ''),
                      'scope': scope, 'description': desc.text() if desc else '', 'badges': badges,
                      'modal': mid, 'type': typ, 'active_architecture': enabled, 'extra_download': extra,
                      'scope_evidence': {'file': 'active architecture download card', 'directory': 'confirmed directory or upstream 全版本 badge', 'source_entry': 'extra collapse source entry', 'unknown': 'hidden or unlabelled modal'}[scope],
                      'onclick_arguments': args, 'title_text': title_node.text() if title_node else ''})
    supplemental = []
    for modal in nodes:
        if not modal.has('modal') or not modal.attrs.get('id'):
            continue
        mid = modal.attrs['id']
        for anchor in modal.descendants():
            if anchor.tag != 'a' or anchor.ancestor('download-item') or not valid_url(anchor.attrs.get('href', '')):
                continue
            supplemental.append({'modal': mid, 'text': anchor.text(), 'url': anchor.attrs['href'],
                                 'role': 'supplemental', 'scope': 'supplemental',
                                 'active_modal_trigger': mid in active,
                                 'visibility_evidence': 'modal has trigger' if mid in active else 'untriggered modal template; visibility unconfirmed'})
    title = next((n.text() for n in nodes if n.tag == 'title'), '')
    actual = title.split(' - ')[0]
    if actual != str(version):
        raise ValueError(f'MCAPKS page identity mismatch: requested={version!r} actual={actual!r}')
    if not items:
        raise ValueError('MCAPKS page has no valid download cards')
    return {'schema': 4, 'version': str(version), 'info_key': info_key, 'request_url': request_url,
            'html_sha256': hashlib.sha256(raw).hexdigest(), 'items': items,
            'supplemental_links': supplemental, 'title': title,
            'requested_identity': {'version': str(version), 'info_key': info_key},
            'actual_identity': {'version': actual},
            'active_architectures': sorted(t for t in ARCH if t + 'download' in active),
            'source_status': {'ok': True, 'state': 'parsed'}}


def validate_envelope(data, version, info_key):
    required = {'provider_raw', 'provider', 'url', 'password', 'arch', 'scope', 'description', 'badges', 'modal', 'active_architecture', 'extra_download'}
    if not isinstance(data, dict) or data.get('schema') != 4 or data.get('version') != str(version) or data.get('info_key') != info_key:
        raise ValueError('schema4 cache identity mismatch')
    if data.get('actual_identity', {}).get('version') != str(version) or data.get('requested_identity') != {'version': str(version), 'info_key': info_key}:
        raise ValueError('schema4 page identity missing')
    if not valid_url(data.get('request_url')) or not re.fullmatch('[0-9a-f]{64}', data.get('html_sha256', '')):
        raise ValueError('schema4 provenance missing')
    if not isinstance(data.get('items'), list) or not data['items'] or not isinstance(data.get('supplemental_links'), list):
        raise ValueError('schema4 incomplete evidence')
    for item in data['items']:
        if not required.issubset(item) or item['scope'] not in ('file', 'directory', 'source_entry', 'unknown') or not valid_url(item['url']):
            raise ValueError('schema4 invalid card')
        if item['scope'] == 'file' and (not item['active_architecture'] or item['extra_download'] or item['modal'] not in ('v7adownload', 'v8adownload')):
            raise ValueError('schema4 unproven file scope')
    for item in data['supplemental_links']:
        if not valid_url(item.get('url')) or item.get('role') != 'supplemental':
            raise ValueError('schema4 invalid supplemental link')
    return data


def load_page(version, info_key, cache_dir, lock, fetch, max_age=86400):
    """Fetch callback returns raw bytes; a failed refresh never overwrites evidence."""
    safe = re.sub(r'[^0-9A-Za-z._-]', '_', str(version))
    path = Path(cache_dir) / (safe + '.json')
    cached = None
    try:
        cached = validate_envelope(json.loads(path.read_text(encoding='utf-8')), version, info_key)
        if (cached.get('request_profile') == WEB_REQUEST_PROFILE
                and time.time() - path.stat().st_mtime < max_age):
            result = copy.deepcopy(cached)
            result['source_status'] = {'ok': True, 'state': 'fresh-cache'}
            return result
    except (OSError, ValueError, TypeError, KeyError):
        cached = None
    token = base64.b64encode(str(version).encode()).decode().rstrip('=')
    url = f'https://mcapks.net/info/{token}/{info_key}.html'
    try:
        result = validate_envelope(parse_html(version, info_key, fetch(url), url), version, info_key)
        result['request_profile'] = WEB_REQUEST_PROFILE
        result['retrieved_at'] = time.time()
        with lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            temp.replace(path)
        return result
    except Exception as error:
        if cached is None:
            raise RuntimeError(f'MCAPKS web refresh failed for {version}: {error}') from error
        result = copy.deepcopy(cached)
        result['source_status'] = {'ok': False, 'state': 'stale-evidence', 'error': str(error)}
        return result


def import_fresh(fresh_root, cache_root):
    """Offline import of a coherent, receipted full capture into isolated cache."""
    from collections import Counter
    import os
    fresh, target = Path(fresh_root).resolve(), Path(cache_root).resolve()
    if any(p == target or p in target.parents for p in (Path('/data/minecraft-sources'), Path('/data/minecraft-site'))):
        raise ValueError('importer is staging-only; refusing production destination')
    def verified(path):
        raw = path.read_bytes()
        receipt = json.loads(path.with_suffix(path.suffix + '.receipt.json').read_text())
        if receipt.get('success') is not True or receipt.get('sha256') != hashlib.sha256(raw).hexdigest():
            raise ValueError(f'invalid capture receipt: {path}')
        return raw, receipt
    def listing(label, kind):
        raw, receipt = verified(fresh / (label + '-' + kind + '.json'))
        return json.loads(raw), raw, receipt
    start_api, api_bytes, api_receipt = listing('start', 'api')
    start_web, web_bytes, web_receipt = listing('start', 'web')
    end_api = listing('end', 'api')[0]
    end_web = listing('end', 'web')[0]
    versions = start_api['data']['versions']
    vs = {x['version'] for x in versions}
    if not start_api.get('success') or len(vs) != len(versions) or len(vs) != start_api['data']['total']:
        raise ValueError('incomplete capture listing')
    if vs != {x['version'] for x in end_api['data']['versions']} or vs != {x['version'] for x in start_web['message']}:
        raise ValueError('capture version drift')
    keys = {(x['version'], x['info_key']) for x in start_web['message']}
    if len(keys) != len(vs) or keys != {(x['version'], x['info_key']) for x in end_web['message']}:
        raise ValueError('capture info-key drift')
    root = target / 'mcapks'
    root.mkdir(parents=True, exist_ok=True)
    def save(path, raw, stamp):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(path)
        os.utime(path, (stamp, stamp))
    counts, supplemental, api_count, diffs = Counter(), 0, 0, []
    digests = {}
    for entry in start_web['message']:
        ver, key = entry['version'], entry['info_key']
        record = json.loads((fresh / 'records' / (ver + '.json')).read_text())
        if record.get('success') is not True or record.get('version') != ver:
            raise ValueError('incomplete capture record: ' + ver)
        for typ in ARCH:
            raw, receipt = verified(fresh / 'raw' / ('api-' + ver + '-' + typ + '.json'))
            response = json.loads(raw)
            data = response.get('data') or {}
            if response.get('success') is not True or data.get('version') != ver or data.get('type') not in ARCH or not isinstance(data.get('downloads'), list):
                raise ValueError('API identity mismatch: ' + ver)
            if any(not valid_url(o.get('url')) for o in data['downloads']):
                raise ValueError('invalid literal API URL: ' + ver)
            save(root / (ver + '_' + typ + '.json'), raw, receipt['captured_at'])
            api_count += 1
        raw, receipt = verified(fresh / 'raw' / ('web-' + ver + '.html'))
        envelope = validate_envelope(parse_html(ver, key, raw, receipt['url']), ver, key)
        envelope['retrieved_at'] = receipt['captured_at']
        envelope['capture_receipt'] = receipt
        envelope['source_status'] = {'ok': True, 'state': 'offline-import', 'live_refresh_performed': False}
        reference = record['web']
        signature = lambda o: (o['scope'], o['arch'], provider_name(o['provider']), o['url'], o.get('password', ''))
        expected, actual = Counter(signature(o) for o in reference['download_items']), Counter(signature(o) for o in envelope['items'])
        if expected != actual:
            diffs.append({'version': ver, 'missing': list((expected - actual).elements()), 'extra': list((actual - expected).elements())})
        for item, ref in zip(envelope['items'], reference['download_items']):
            if signature(item) != signature(ref):
                raise ValueError('download card order/identity mismatch: ' + ver)
            for field in ('description', 'badges', 'modal', 'active_architecture', 'extra_download', 'title_text', 'onclick_arguments'):
                if item[field] != ref[field]:
                    raise ValueError(f'metadata mismatch: {ver}/{field}')
            if item['provider_raw'] != ref['provider_raw']:
                raise ValueError('provider_raw mismatch: ' + ver)
        anchor_sig = lambda o: (o['modal'], o['text'], o['url'])
        if Counter(map(anchor_sig, reference['supplemental_links'])) != Counter(map(anchor_sig, envelope['supplemental_links'])):
            raise ValueError('supplemental link mismatch: ' + ver)
        counts.update(o['scope'] for o in envelope['items'])
        supplemental += len(envelope['supplemental_links'])
        digests[ver] = envelope['html_sha256']
        save(root / 'info4' / (ver + '.json'), json.dumps(envelope, ensure_ascii=False).encode(), receipt['captured_at'])
    if diffs:
        raise ValueError('offline replay mismatches: ' + repr(diffs[:3]))
    # Commit lists last: incomplete imports cannot be mistaken for complete caches.
    save(root / 'list.json', api_bytes, api_receipt['captured_at'])
    save(root / 'vslist.json', web_bytes, web_receipt['captured_at'])
    return {'versions': len(vs), 'api_responses': api_count, 'scope_counts': dict(counts),
            'metadata_items': sum(counts.values()), 'supplemental_links': supplemental,
            'mismatches': diffs, 'listing_stable': True, 'html_sha256': digests,
            'source': str(fresh), 'cache_root': str(target), 'network_requests': 0}

