"""MCDownload public metadata integration; importing never writes or calls network.

The snapshot is PRIVATE: complete raw mcappxResponse may contain WAF HTML.
Only public_snapshot() is suitable for publication. No HTML is evaluated.
"""
import copy
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import re
import os
import time
import tempfile
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError

INDEX_TTL = 6 * 3600
DETAIL_TTL = 14 * 86400
MIN_DELAY = .35


class RateLimited(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    """Private atomic cache write with fsync. Success never exposes half JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _request_capture(url):
    """Only public API metadata GETs; never follows file/website redirects."""
    from urllib.request import HTTPRedirectHandler, build_opener
    parsed = urlsplit(url)
    allowed = {'/mcdownload/download/mcbe/list', '/mcdownload/download/mcpc/list',
               '/mcdownload/download/mcbe/download_link', '/mcdownload/download/mcpc/download_link',
               '/mcdownload/fcl/version_list', '/mcdownload/axolotl/version_list'}
    if parsed.scheme != 'https' or parsed.netloc != urlsplit(API_BASE).netloc or parsed.path not in allowed:
        raise ValueError('outside public metadata scope')
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'MCDownloadMetadata/2',
                                    'Origin': SITE.rstrip('/'), 'Referer': SITE})
    try:
        with build_opener(NoRedirect).open(request, timeout=50) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError('response exceeds metadata budget')
            status, headers = response.status, dict(response.headers)
    except HTTPError as exc:
        if exc.code in (403, 429):
            raise RateLimited('HTTP ' + str(exc.code)) from exc
        raise
    text = raw.decode('utf-8')
    if any(marker in text.lower() for marker in ('request_limit', 'daily limit reached')):
        raise RateLimited('upstream rate-limit payload')
    body = json.loads(text, strict=False)
    return {'request_url': url, 'captured_at': utc_now(), 'response': body,
            'status': status, 'headers': headers, 'bytes': len(raw),
            'response_sha256': hashlib.sha256(raw).hexdigest()}


def _fresh(captured_at, ttl):
    try:
        age = time.time() - datetime.fromisoformat(captured_at.replace('Z', '+00:00')).timestamp()
        return 0 <= age < ttl
    except (ValueError, TypeError, AttributeError):
        return False


def _catalog_rows(body, platform):
    rows = body['data']['versions']
    if body.get('code') != 200 or body['data']['total'] != len(rows) or not rows or len({r['version'] for r in rows}) != len(rows):
        raise ValueError('incomplete index: ' + platform)
    if any(not isinstance(r.get('archs'), list) for r in rows):
        raise ValueError('missing declared archs: ' + platform)
    return rows


def collect_snapshot(cache_path, force=False):
    """Refresh indexes/individual details on TTL, commit only complete snapshots.

    Deliberately serial (concurrency=1 <= 3), global request spacing >=.35s.
    Successful partial detail progress is private .pending.json and is never
    published as a new complete snapshot. 403/429 stops all new requests.
    Old complete snapshot is returned unchanged on any refresh failure.
    """
    path = Path(cache_path)
    old = None
    if path.exists():
        old = validate_snapshot(json.loads(path.read_text()))
    pending_path = path.with_suffix(path.suffix + '.pending.json')
    status_path = path.with_suffix(path.suffix + '.status.json')
    pending = {'details': {}}
    if pending_path.exists():
        try:
            pending = json.loads(pending_path.read_text())
        except (ValueError, OSError):
            pass
    result = {'schema_version': 2, 'site': SITE, 'api_base': API_BASE, 'details': {},
              'catalogs': {}, 'captures': {}, 'axolotl': {},
              'static': copy.deepcopy((old or {}).get('static', {}))}
    last_request = None
    attempts = 0
    def request(url):
        nonlocal last_request, attempts
        if last_request is not None:
            time.sleep(max(0, MIN_DELAY - (time.monotonic() - last_request)))
        last_request = time.monotonic()
        attempts += 1
        return _request_capture(url)
    try:
        for name, url in [('mcbe', API_BASE + '/mcdownload/download/mcbe/list?all=1'),
                          ('mcpc', API_BASE + '/mcdownload/download/mcpc/list'),
                          ('fcl', API_BASE + '/mcdownload/fcl/version_list'),
                          ('axolotl', API_BASE + '/mcdownload/axolotl/version_list')]:
            previous = (old or {}).get('captures', {}).get(name, {})
            timestamp = previous.get('captured_at', previous.get('fetched_at'))
            # A launcher index (FCL/Axolotl) is a top-level document; the game
            # indexes live under catalogs.
            stored = (old.get(name) if name in ('fcl', 'axolotl') else (old or {}).get('catalogs', {}).get(name))
            if not force and old and stored is not None and _fresh(timestamp, INDEX_TTL):
                body = copy.deepcopy(stored)
                capture = copy.deepcopy(previous)
            else:
                capture = request(url)
                body = capture['response']
                capture = {k: v for k, v in capture.items() if k != 'response'}
            if name == 'fcl':
                if not isinstance(body.get('versions'), list) or not body['versions']:
                    raise ValueError('incomplete FCL index')
                result['fcl'] = body
            elif name == 'axolotl':
                if not isinstance(body.get('versions'), list) or not body['versions']:
                    raise ValueError('incomplete Axolotl index')
                result['axolotl'] = body
            else:
                _catalog_rows(body, name)
                result['catalogs'][name] = body
            result['captures'][name] = capture
        for platform in DEVICES:
            for row in result['catalogs'][platform]['data']['versions']:
                for arch in row['archs']:
                    key = '|'.join((platform, row['version'], arch))
                    query = {'version': row['version'], 'type' if platform == 'mcbe' else 'arch': arch}
                    url = API_BASE + '/mcdownload/download/' + platform + '/download_link?' + urlencode(query)
                    candidates = [(old or {}).get('details', {}).get(key), pending.get('details', {}).get(key)]
                    candidates = [c for c in candidates if c and c.get('request_url') == url and _fresh(c.get('captured_at'), DETAIL_TTL)]
                    entry = max(candidates, key=lambda x: x['captured_at']) if candidates and not force else request(url)
                    response = entry['response']
                    if response.get('code') != 200 or not response['data']['data']['downloads']:
                        raise ValueError('incomplete detail: ' + key)
                    result['details'][key] = entry
                    pending['details'][key] = entry
                    # Flush each successful detail: interruption never loses progress.
                    # Reused details don't need disk IO unless cache is first seeded.
                    if not candidates or force:
                        atomic_json(pending_path, pending)
        if old is not None and attempts == 0 and result['details'] == old['details']:
            return old
        result['captured_at'] = utc_now()
        validate_snapshot(result)
        atomic_json(path, result)
        atomic_json(pending_path, pending)
        atomic_json(status_path, {'last_attempt_at': utc_now(), 'last_success_at': result['captured_at'],
                                  'ok': True, 'requests': attempts})
        return result
    except Exception as exc:
        atomic_json(status_path, {'last_attempt_at': utc_now(), 'last_success_at': (old or {}).get('captured_at'),
                                  'ok': False, 'error': str(exc), 'requests': attempts,
                                  'stopped_rate_limit': isinstance(exc, RateLimited)})
        if old is not None:
            return old
        raise

TYPES = {
    'onedrive': ('OneDrive', 'share'), 'uc': ('UC 网盘', 'share'),
    'pan123': ('123云盘', 'share'), 'pan123-od365': ('123云盘（原 OneDrive_365）', 'share'),
    'pan123-exe': ('123盘（exe）', 'share'), 'pan123-appx': ('123盘（appx）', 'share'),
    'quark': ('夸克网盘', 'share'), 'quark-od365': ('夸克网盘（原 OneDrive_365）', 'share'),
    'mobile-cloud': ('移动云盘', 'share'), 'xbox': ('Xbox Live 直链', 'direct'),
    'mcappx-page': ('MCAPPX 下载页', 'page'), 'mcappx-jp': ('MCAPPX 日本节点', 'direct'),
    'mcappx-us': ('MCAPPX 美国节点', 'direct')}
GUID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')

API_BASE = 'https://a.p.z.ruanhor.dpdns.org'
SITE = 'https://mcd.wei.qzz.io/'
DEVICES = {'mcbe': 'android', 'mcpc': 'windows'}


def snapshot_from_audit(path):
    """Import manifest-verified real audit files, never synthesize responses."""
    root = Path(path)
    manifest = json.loads((root / 'manifest.json').read_text())
    entries = {x['path']: x for x in manifest['files']}

    def verified(name):
        raw = (root / name).read_bytes()
        entry = entries[name]
        if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
            raise ValueError('audit integrity failure: ' + name)
        return json.loads(raw, strict=False)

    jobs = verified('detail-jobs.json')
    result = {'schema_version': 2, 'site': SITE, 'api_base': API_BASE,
              'catalogs': {}, 'details': {}, 'static': {}, 'captures': {}}
    for platform in DEVICES:
        result['catalogs'][platform] = verified(platform + '-list.response')
        result['captures'][platform] = verified(platform + '-list.meta.json')
    result['fcl'] = verified('fcl-list.response')
    result['captures']['fcl'] = verified('fcl-list.meta.json')
    expected = {(j['platform'], j['version'], j['arch']): j for j in jobs}
    for name in entries:
        if not name.startswith('details/') or not name.endswith('.json'):
            continue
        raw = verified(name)
        key = (raw['platform'], raw['version'], raw['arch'])
        job = expected[key]
        if raw['status'] != 200 or raw['url'] != job['url']:
            raise ValueError('audit request mismatch: ' + name)
        result['details']['|'.join(key)] = {
            'request_url': raw['url'], 'captured_at': raw['started_at'],
            'response': raw['body'], 'headers': raw['headers'], 'status': raw['status'],
            'bytes': raw['bytes'], 'audit_file_sha256': entries[name]['sha256']}
    if len(result['details']) != len(jobs):
        raise ValueError('incomplete audit details')
    result['captured_at'] = max(x['captured_at'] for x in result['details'].values())
    result['audit_verification'] = {'verified_details': len(jobs),
                                    'manifest_sha256': hashlib.sha256((root / 'manifest.json').read_bytes()).hexdigest()}
    validate_snapshot(result)
    return result


def validate_snapshot(snapshot):
    """Fail closed on partial/duplicate catalogs or missing successful details."""
    if snapshot.get('schema_version') != 2:
        raise ValueError('schema_version must be 2')
    for platform in DEVICES:
        body = snapshot['catalogs'][platform]
        rows = _catalog_rows(body, platform)
        for row in rows:
            for arch in row['archs']:
                entry = snapshot['details']['|'.join((platform, row['version'], arch))]
                query = {'version': row['version'], 'type' if platform == 'mcbe' else 'arch': arch}
                expected_url = API_BASE + '/mcdownload/download/' + platform + '/download_link?' + urlencode(query)
                if entry['request_url'] != expected_url or not entry.get('captured_at') or entry.get('status', 200) != 200:
                    raise ValueError('detail request identity mismatch')
                response = entry['response']
                if response.get('code') != 200 or not response['data']['data']['downloads']:
                    raise ValueError('incomplete detail: ' + entry['request_url'])
    if not isinstance(snapshot['fcl']['versions'], list) or not snapshot['fcl']['versions']:
        raise ValueError('missing FCL versions')
    # Axolotl is optional so a snapshot captured before the surface was wired
    # can still be loaded; once present it must be a complete index.
    axolotl = snapshot.get('axolotl')
    if axolotl is not None:
        if not isinstance(axolotl.get('versions'), list) or not axolotl['versions']:
            raise ValueError('missing Axolotl versions')
        for release in axolotl['versions']:
            if (not isinstance(release.get('name'), str) or not release['name']
                    or not isinstance(release.get('assets_files'), list)
                    or not release['assets_files']):
                raise ValueError('incomplete Axolotl release')
    return snapshot


def challenge_meta(text):
    raw = text.encode('utf-8')
    return {'status': 'challenge', 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def public_snapshot(snapshot):
    """Publish full API payloads EXCEPT executable/untrusted WAF HTML."""
    result = copy.deepcopy(snapshot)
    for entry in result['details'].values():
        data = entry['response']['data']['data']
        if isinstance(data.get('mcappxResponse'), str):
            data['mcappxResponse'] = challenge_meta(data['mcappxResponse'])
    return result


def valid_url(value):
    if not isinstance(value, str) or re.search(r'\s', value):
        return False
    try:
        p = urlsplit(value)
        return p.scheme in ('http', 'https') and bool(p.hostname) and not p.username and not p.password
    except ValueError:
        return False


def offer_key(o):
    return tuple(o.get(k, '') for k in ('source', 'arch', 'kind', 'url', 'provider', 'note'))


def record_from_row(snapshot, platform, row):
    record = copy.deepcopy(row)
    record['summary'] = copy.deepcopy(row)
    record['list_source'] = snapshot['catalogs'][platform].get('__source')
    record['date_is_sentinel'] = str(row.get('date', '')).startswith('1970-01-01')
    record['details'] = {}
    offers = []
    for arch in row['archs']:
        entry = snapshot['details']['|'.join((platform, row['version'], arch))]
        response = entry['response']
        data = response['data']['data']
        detail = {'downloads': copy.deepcopy(data['downloads']), 'source': response.get('__source'),
                  'cached': response.get('__cached'), 'request_url': entry['request_url'],
                  'captured_at': entry['captured_at'], 'identifiers': [], 'invalid_downloads': []}
        if isinstance(data.get('mcappxResponse'), str):
            detail['mcappx_response'] = challenge_meta(data['mcappxResponse'])
        for item in data['downloads']:
            url = item.get('url')
            if not valid_url(url):
                if isinstance(url, str) and GUID.fullmatch(url):
                    detail['identifiers'].append({'kind': 'xbox_update_id', 'value': url, 'item': copy.deepcopy(item)})
                else:
                    detail['invalid_downloads'].append(copy.deepcopy(item))
                continue
            provider, kind = TYPES.get(item.get('type'), (item.get('name') or urlsplit(url).hostname, 'site'))
            if 'download-netdist-files' in urlsplit(url).path:
                provider, kind = '移动云盘 · 本站解析页', 'page'
            if provider == 'OneDrive' and '365' in item.get('name', ''):
                provider = 'OneDrive_365'
            note = 'MCDownload 渠道'
            if provider in ('MCAPPX 日本节点', 'MCAPPX 美国节点'):
                note += ' · 服务器探测 403'
            offers.append({'source': 'mcdwei', 'provider': provider, 'kind': kind, 'url': url,
                           'arch': arch, 'size': None, 'checksum_type': '', 'checksum': '',
                           'scope': 'file', 'note': note, 'password': '',
                           'upstream': {'raw_version': row['version'], 'arch': arch,
                                        'item': copy.deepcopy(item), 'source': response.get('__source')}})
        record['details'][arch] = detail
    return record, offers


def source_store(snapshot, helpers=None):
    """Return sync-compatible stores keyed by EXACT upstream raw version.

    helpers is accepted for sync.py integration; no import of sync.py is needed
    (its import has live mkdir side effects). Do not normalize or infer aliases.
    """
    validate_snapshot(snapshot)
    store = {device: {} for device in DEVICES.values()}
    for platform, device in DEVICES.items():
        for row in snapshot['catalogs'][platform]['data']['versions']:
            if not row['archs']:
                continue
            record, offers = record_from_row(snapshot, platform, row)
            ch = 'beta' if row.get('beta') else 'release'
            seen = set()
            unique = []
            for offer in offers:
                key = offer_key(offer)
                if key not in seen:
                    seen.add(key)
                    unique.append(offer)
            date = '' if record['date_is_sentinel'] else row.get('date', '')
            store[device][row['version']] = {
                'v': row['version'], 'device': device, 'channel': ch, 'channels': [ch],
                'released': date, 'notes': '', 'fsrc': {'released': 'mcdwei'} if date else {},
                'sources': ['mcdwei'], 'offers': unique,
                'meta': {'mcdwei': {'raw_versions': [row['version']], 'records': [record]}}}
    return store


def apply_snapshot(doc, snapshot, device):
    """Source-targeted, immutable backfill. No whole-store alias recomputation."""
    validate_snapshot(snapshot)
    platform = next(k for k, value in DEVICES.items() if value == device)
    result = copy.deepcopy(doc)
    versions = result['versions']
    exact = {v['v']: v for v in versions}
    aliases = {}
    for v in versions:
        renamed = v.get('meta', {}).get('renamed_from')
        if renamed:
            if renamed in aliases and aliases[renamed] is not v and renamed not in exact:
                raise ValueError('ambiguous existing alias: ' + renamed)
            aliases[renamed] = v
        for field in ('aliases', 'merged_builds'):
            for name in v.get('meta', {}).get(field, []):
                if name in aliases and aliases[name] is not v and name not in exact:
                    raise ValueError('ambiguous existing alias: ' + name)
                aliases[name] = v
    groups = {}
    new_count = 0
    for row in snapshot['catalogs'][platform]['data']['versions']:
        raw = row['version']
        target = exact.get(raw)
        if target is None:
            target = aliases.get(raw)
        if target is None:
            if not row['archs']:
                continue  # snapshot retains no-arch row; no ghost card
            ch = 'beta' if row.get('beta') else 'release'
            date = row.get('date', '')
            if date.startswith('1970-01-01'):
                date = ''
            target = {'v': raw, 'device': device, 'channel': ch, 'channels': [ch],
                      'released': date, 'fsrc': {'released': 'mcdwei'} if date else {},
                      'notes': '', 'meta': {}, 'sources': [], 'offers': []}
            versions.append(target)
            exact[raw] = target
            new_count += 1
        groups.setdefault(target['v'], []).append(row)
    stale_count = 0
    for target in versions:
        old = [o for o in target.get('offers', []) if o.get('source') == 'mcdwei']
        rows = groups.get(target['v'], [])
        if not rows and not old:
            continue
        offers, records = [], []
        for row in rows:
            record, added = record_from_row(snapshot, platform, row)
            records.append(record)
            offers.extend(added)
        seen = set()
        unique = []
        for offer in offers:
            key = offer_key(offer)
            if key not in seen:
                unique.append(offer)
                seen.add(key)
        stale_invalid = copy.deepcopy(target.get('meta', {}).get('mcdwei', {}).get('stale_invalid_offers', []))
        for offer in old:
            if not valid_url(offer.get('url')):
                stale_invalid.append(copy.deepcopy(offer))
                continue
            key = offer_key(offer)
            if key in seen:
                continue
            # Historical links not in the complete new source remain usable but
            # must not claim freshly supplied per-file size/hash metadata.
            historical = copy.deepcopy(offer)
            historical['stale_snapshot'] = True
            historical['size'] = None
            historical['checksum_type'] = ''
            historical['checksum'] = ''
            unique.append(historical)
            seen.add(key)
            stale_count += 1
        target['offers'] = [o for o in target.get('offers', []) if o.get('source') != 'mcdwei'] + unique
        meta = target.setdefault('meta', {})
        old_meta = meta.get('mcdwei', {})
        if records:
            meta['mcdwei'] = {'raw_versions': [r['version'] for r in records], 'records': records}
            # Keep previous raw record data absent from the complete current list.
            historical_records = old_meta.get('stale_records', []) + [
                r for r in old_meta.get('records', []) if r['version'] not in {x['version'] for x in records}]
            if historical_records:
                meta['mcdwei']['stale_records'] = historical_records
        elif old_meta:
            meta['mcdwei'] = dict(old_meta, stale_snapshot=True)
        if stale_invalid:
            meta.setdefault('mcdwei', {})['stale_invalid_offers'] = stale_invalid
        if records or unique:
            sources = target.setdefault('sources', [])
            if 'mcdwei' not in sources:
                sources.append('mcdwei')
    before = [o for v in doc['versions'] for o in v.get('offers', []) if o.get('source') == 'mcdwei']
    after = [o for v in versions for o in v.get('offers', []) if o.get('source') == 'mcdwei']
    old_set, new_set = {offer_key(o) for o in before}, {offer_key(o) for o in after}
    old_card_keys = {(v['v'], offer_key(o)) for v in doc['versions'] for o in v.get('offers', []) if o.get('source') == 'mcdwei'}
    new_card_keys = {(v['v'], offer_key(o)) for v in versions for o in v.get('offers', []) if o.get('source') == 'mcdwei'}
    stats = {'device': device, 'old_versions': len(doc['versions']), 'new_total_versions': len(versions),
             'new_versions': new_count, 'raw_records': sum(len(v) for v in groups.values()),
             'old_offers': len(before), 'new_offers': len(after), 'stale_offers': stale_count,
             'added_offer_keys': len(new_set - old_set), 'removed_offer_keys': len(old_set - new_set),
             'added_card_offer_keys': len(new_card_keys - old_card_keys),
             'removed_card_offer_keys': len(old_card_keys - new_card_keys),
             'added_card_offers': [{'version': v, 'key': list(k)} for v, k in sorted(new_card_keys - old_card_keys)],
             'other_source_offers': sum(o.get('source') != 'mcdwei' for v in versions for o in v.get('offers', []))}
    return result, stats
