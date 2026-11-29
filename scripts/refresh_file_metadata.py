"""Bounded anonymous file metadata enrichment. No login, downloads or link checks."""
from pathlib import Path
import argparse
from collections import Counter
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import time
from urllib.parse import parse_qs, urlsplit, unquote, urljoin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from minecraft.file_metadata import (from_123, from_quark, item, for_offer, cache,
                                   source_item, merge_source_items)
from minecraft.metadata_providers import provider, mobile_id, DIRECT_HOSTS, HTTP_HEAD_HOSTS
from metadata_history_queue import history_order, provider_scope

DEVICES = ('java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32')
QUARK = 'https://drive-pc.quark.cn/1/clouddrive/share/sharepage/'
UC = 'https://pc-api.uc.cn/1/clouddrive/share/sharepage/'
MOBILE = 'https://share-kd-njs.yun.139.com/yun-share/richlifeApp/devapp/IOutLink/getOutLinkInfoV6'
_network_budget = None


class MetadataError(Exception):
    pass


class RequestBudget:
    def __init__(self, limit, seconds):
        self.limit = max(0, limit)
        self.deadline = time.monotonic() + max(0, seconds)
        self.used = 0

    def spend(self):
        if self.used >= self.limit or time.monotonic() >= self.deadline:
            raise MetadataError('request_budget')
        self.used += 1


def spend_request():
    if _network_budget is not None:
        _network_budget.spend()


def request_json(method, url, **kwargs):
    import requests
    spend_request()
    headers = {'User-Agent': 'MCRepositoryMetadata/1.0', 'Accept': 'application/json'}
    if url == MOBILE:
        # The anonymous list accepts the ordinary Requests UA, not the custom
        # crawler UA. No account, signature or browser-impersonation headers.
        headers['User-Agent'] = requests.utils.default_user_agent()
    # Requests to these fixed public metadata endpoints never carry account auth.
    with requests.request(method, url, timeout=(4, 8), stream=True,
                          allow_redirects=False,
                          headers=headers,
                          **kwargs) as response:
        if response.status_code != 200:
            raise MetadataError('http_' + str(response.status_code))
        raw = bytearray()
        for chunk in response.iter_content(16384):
            raw.extend(chunk)
            if len(raw) > 512000:
                raise MetadataError('metadata_body_limit')
        try:
            return json.loads(raw)
        except ValueError:
            raise MetadataError('not_json') from None


def request_headers(url):
    """HEAD only to public, approved download hosts; never read file bodies."""
    import requests
    p = urlsplit(url)
    host = p.hostname or ''
    allowed = (provider(url) in ('onedrive', '123', 'quark', 'bbk', 'headers') or
               host in ('openlist.endyun.ltd', 'my.microsoftpersonalcontent.com') or
               host.endswith('.files.1drv.com'))
    literal_http = p.scheme == 'http' and host in HTTP_HEAD_HOSTS and p.port in (None, 80)
    if ((not literal_http and (p.scheme != 'https' or p.port not in (None, 443)))
            or p.username or p.password or not allowed):
        raise MetadataError('unapproved_redirect')
    addresses = socket.getaddrinfo(host, 80 if literal_http else 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
        raise MetadataError('non_public_address')
    spend_request()
    with requests.head(url, timeout=(4, 8), allow_redirects=False) as response:
        return response.status_code, dict(response.headers)


def file_headers(url):
    """Read at most four public hops; signed redirect URLs stay in memory."""
    from email.message import Message
    seen = set()
    for _hop in range(4):
        if url in seen:
            raise MetadataError('redirect_loop')
        seen.add(url)
        status, raw = request_headers(url)
        headers = {k.lower(): v for k, v in raw.items()}
        if status in (301, 302, 303, 307, 308):
            location = headers.get('location') or ''
            if not location:
                raise MetadataError('missing_redirect')
            target = urljoin(url, location)
            if any(x in target.lower() for x in ('login.', '/login', 'oauth', 'authorize', 'signin')):
                raise MetadataError('authentication_required')
            if provider(target) in ('123', 'quark'):
                return fetch(target)
            url = target
            continue
        if status != 200:
            raise MetadataError('http_' + str(status))
        if 'html' in headers.get('content-type', '').lower():
            raise MetadataError('landing_page_not_file')
        msg = Message()
        msg['Content-Disposition'] = headers.get('content-disposition') or ''
        name = msg.get_filename()
        if not name and urlsplit(url).hostname in DIRECT_HOSTS:
            candidate = unquote(urlsplit(url).path.rsplit('/', 1)[-1])
            if re.fullmatch(r'[^/\\\x00-\x1f]+\.(?:apk|jar|exe|msi|zip|msixvc|appx)', candidate, re.I):
                name = candidate
        if not name:
            raise MetadataError('missing_file_disposition')
        obj = item(name, 'file', headers.get('content-length'), headers.get('last-modified'))
        return {'item': obj, 'files': [obj], 'total': 1, 'complete': True}
    raise MetadataError('redirect_budget')


def selection(rows, title='', total=None):
    total = len(rows) if total is None else total
    if total == 1 and len(rows) == 1:
        return rows[0]
    # Several root entries are a collection, not one installation package.
    return {'type': 'collection', 'name': title, 'size': None, 'modified': '', 'created': ''}


def mobile_listing(url, password=''):
    """Anonymous share list; never the share's own creation/expiry timestamp."""
    from datetime import datetime
    from minecraft.file_metadata import TAIPEI
    p = urlsplit(url)
    password = password or (parse_qs(p.fragment.partition('?')[2]).get('pwd') or [''])[0]
    rows, identifiers, fingerprints = [], set(), set()
    total = None
    complete = False
    for page in range(3):
        result = request_json('POST', MOBILE, json={'getOutLinkInfoReq': {
            'linkID': mobile_id(url), 'passwd': password, 'pCaID': 'root',
            'bNum': page * 100 + 1, 'eNum': (page + 1) * 100,
            'srtDr': 1, 'caSrt': '', 'coSrt': ''}})
        data = result.get('data') or {}
        if str(result.get('resultCode')) != '0':
            raise MetadataError('mobile_' + str(result.get('resultCode', 'unknown')))
        if not isinstance(data.get('coLst'), list):
            raise MetadataError('mobile_missing_listing')
        block = [(row, False) for row in data['coLst']] + [(row, True) for row in data.get('caLst') or []]
        fingerprint = hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()
        if block and fingerprint in fingerprints:
            raise MetadataError('mobile_repeated_page')
        fingerprints.add(fingerprint)
        try:
            observed_total = int(data['coLength']) + int(data['caLength'])
        except (KeyError, ValueError, TypeError):
            raise MetadataError('mobile_missing_total') from None
        if total is not None and total != observed_total:
            raise MetadataError('mobile_listing_changed')
        total = observed_total
        for row, folder in block:
            identifier = row.get('caID' if folder else 'coID')
            if not identifier or identifier in identifiers:
                raise MetadataError('mobile_missing_or_duplicate_object')
            identifiers.add(identifier)
            stamp = row.get('udTime') or ''
            try:
                modified = datetime.strptime(stamp, '%Y%m%d%H%M%S').replace(tzinfo=TAIPEI).isoformat() if re.fullmatch(r'\d{14}', str(stamp)) else ''
            except ValueError:
                modified = ''
            obj = item(row.get('caName' if folder else 'coName'), 'folder' if folder else 'file', row.get('coSize'), modified)
            obj.update(object_id=identifier, parent_id='0')
            rows.append(obj)
        if len(rows) > total:
            raise MetadataError('mobile_listing_count_conflict')
        complete = len(rows) == total and not data.get('nextPageCursor')
        if complete or not block:
            break
    return {'item': selection(rows, '', total), 'files': rows, 'total': total,
            'complete': complete, 'provider': 'mobile', **listing_scope(rows, complete)}


def archive_metadata(url):
    """Use exact archive object identity and file mtime, never item dates."""
    p = urlsplit(url)
    parts = unquote(p.path).split('/', 3)
    if len(parts) != 4 or not parts[2] or not parts[3] or p.query or p.fragment:
        raise MetadataError('ambiguous_archive_object')
    from metadata_archive_index import archive_index
    files = archive_index(parts[2], request_json, MetadataError)
    rows = [row for row in files if row.get('name') == parts[3]]
    if len(rows) != 1:
        raise MetadataError('archive_object_missing_or_ambiguous')
    row = rows[0]
    obj = item(row['name'].rsplit('/', 1)[-1], 'file', row.get('size'), row.get('mtime'))
    return {'item': obj, 'files': [obj], 'total': 1, 'complete': True, 'provider': 'archive'}


def cloudreve_listing(url):
    """Read only the exact public share/subdirectory, not account share dates."""
    from urllib.parse import quote
    parsed = urlsplit(url)
    share_id = parsed.path.rsplit('/', 1)[1]
    subpath = (parse_qs(parsed.query).get('path') or [''])[0]
    if subpath and (not subpath.startswith('/') or '..' in subpath.split('/')):
        raise MetadataError('ambiguous_cloudreve_path')
    uri = 'cloudreve://' + share_id + '@share' + quote(subpath, safe='/')
    rows, cursor, seen = [], '', set()
    title = ''
    complete = False
    for _page in range(3):
        params = {'uri': uri, 'page_size': 100}
        if cursor:
            params['next_page_token'] = cursor
        result = request_json('GET', 'https://cloud.nyan.run/api/v4/file', params=params)
        data = result.get('data') or {}
        if result.get('code') != 0 or not isinstance(data.get('files'), list):
            raise MetadataError('cloudreve_' + str(result.get('code', 'unknown')))
        title = (data.get('parent') or {}).get('name') or title
        for row in data['files']:
            identifier = row.get('id')
            if not identifier or identifier in seen:
                raise MetadataError('cloudreve_missing_or_duplicate_object')
            seen.add(identifier)
            obj = item(row.get('name'), 'folder' if row.get('type') == 1 else 'file',
                       row.get('size'), row.get('updated_at'), row.get('created_at'))
            obj.update(object_id=identifier, parent_id='0')
            rows.append(obj)
        pagination = data.get('pagination')
        if not isinstance(pagination, dict):
            raise MetadataError('cloudreve_missing_pagination')
        cursor = pagination.get('next_token') or ''
        complete = not cursor
        if complete:
            break
    return {'item': item(title, 'folder'), 'files': rows,
            'total': len(rows) if complete else None, 'complete': complete,
            'provider': 'cloudreve', **listing_scope(rows, complete)}


def fetch(url, password=''):
    p = urlsplit(url)
    kind = provider(url)
    query = parse_qs(p.query)
    password = password or (query.get('pwd') or [''])[0]
    if kind == 'mobile':
        return mobile_listing(url, password)
    if kind == 'archive':
        return archive_metadata(url)
    if kind == 'cloudreve':
        return cloudreve_listing(url)
    if kind == 'guangya':
        from metadata_guangya import fetch_guangya
        return fetch_guangya(url, password, request_json, MetadataError)
    if kind == 'bbk':
        key = p.path.split('/s/', 1)[1]
        if not key or '/' in key or p.query or p.fragment:
            raise MetadataError('ambiguous_bbk_link')
        result = request_json('POST', 'https://bbk.endyun.ltd/api/get_link', json={'s_link': key})
        rows = result.get('message')
        if result.get('status') != 200 or not isinstance(rows, list) or len(rows) != 1:
            raise MetadataError('bbk_ambiguous_or_missing')
        row = rows[0]
        if row.get('s_link') != key or not row.get('o_link'):
            raise MetadataError('bbk_binding_mismatch')
        target = row['o_link']
        observed = fetch(target, password) if provider(target) in ('123', 'quark') else file_headers(target)
        observed['provider'] = 'bbk'
        return observed
    if kind in ('quark', 'uc'):
        endpoint = UC if kind == 'uc' else QUARK
        client = 'UCBrowser' if kind == 'uc' else 'ucpro'
        share_id = p.path.split('/s/', 1)[1].split('/')[0]
        token = request_json('POST', endpoint + 'token', params={'pr': client, 'fr': 'pc'},
                             json={'pwd_id': share_id, 'passcode': password})
        data = token.get('data') or {}
        if token.get('code') != 0 or not data.get('stoken'):
            raise MetadataError(kind + '_' + str(token.get('code', 'unknown')))
        rows = []
        total = None
        fingerprints = set()
        for page in range(1, 4):
            result = request_json('GET', endpoint + 'detail', params={
                'pr': client, 'fr': 'pc', 'pwd_id': share_id, 'stoken': data['stoken'],
                'pdir_fid': '0', 'force': '0', '_page': str(page), '_size': '100',
                '_fetch_share': '1', '_fetch_total': '1'})
            if result.get('code') != 0:
                raise MetadataError(kind + '_' + str(result.get('code', 'unknown')))
            block = (result.get('data') or {}).get('list') or []
            observed_total = (result.get('metadata') or {}).get('_total')
            if not isinstance(observed_total, int) or observed_total < 0:
                raise MetadataError('quark_missing_total')
            if total is not None and total != observed_total:
                raise MetadataError('quark_listing_changed')
            total = observed_total
            fingerprint = hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()
            if block and fingerprint in fingerprints:
                raise MetadataError('quark_repeated_page')
            fingerprints.add(fingerprint)
            rows.extend(from_quark(x) for x in block)
            if len(rows) >= total or not block:
                break
        return {'item': selection(rows, data.get('title') or '', total), 'files': rows,
                'total': total, 'complete': len(rows) == total, 'provider': kind,
                **listing_scope(rows, len(rows) == total)}
    if kind == '123':
        share_id = p.path.rstrip('/').rsplit('/', 1)[-1].removesuffix('.html')
        # Official public web share metadata endpoint. Do not forge signatures or log in.
        rows = []
        cursor = '0'
        seen = set()
        title = ''
        more = True
        object_ids = {}
        cursors = set()
        incomplete_reason = ''
        for page in range(1, 4):
            result = request_json('GET', 'https://yun.123pan.com/b/api/share/get', params={
                'limit': '100', 'next': cursor, 'orderBy': 'file_id', 'orderDirection': 'desc',
                'parentFileId': '0', 'Page': str(page), 'shareKey': share_id, 'SharePwd': password})
            data = result.get('data') or {}
            if result.get('code') != 0 or not isinstance(data.get('InfoList'), list):
                raise MetadataError('123_' + str(result.get('code', 'unknown')))
            block = data['InfoList']
            fingerprint = hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()
            if block and fingerprint in seen:
                raise MetadataError('123_repeated_page')
            seen.add(fingerprint)
            for raw in block:
                obj = from_123(raw)
                identifier = raw.get('FileId')
                if identifier is not None:
                    identifier = str(identifier)
                    if identifier in object_ids:
                        if object_ids[identifier] != obj:
                            raise MetadataError('123_object_conflict')
                        raise MetadataError('123_duplicate_object')
                    object_ids[identifier] = obj
                rows.append(obj)
            title = (data.get('ShareInfo') or {}).get('ShareName') or title
            if 'Next' not in data or data['Next'] is None:
                incomplete_reason = '123_missing_cursor'
                break
            cursor = str(data['Next'])
            more = cursor != '-1'
            if not more:
                break
            if cursor in cursors:
                raise MetadataError('123_repeated_cursor')
            cursors.add(cursor)
            if not block:
                incomplete_reason = '123_nonterminal_empty_page'
                break
        return {'item': selection(rows, title, None if not more else len(rows) + 1),
                'files': rows, 'total': None if more else len(rows), 'complete': not more, 'provider': kind,
                **listing_scope(rows, not more),
                **({'incomplete_reason': incomplete_reason or '123_page_budget', 'next_cursor': cursor} if more else {})}
    if kind in ('onedrive', 'headers'):
        return {**file_headers(url), 'provider': kind}
    raise MetadataError('unsupported')


def directory_page(url, folder_id, password='', cursor='0', page=1):
    """One public listing page. Ephemeral share tokens never leave this call."""
    import re
    kind = provider(url)
    if not isinstance(folder_id, str) or not folder_id or not isinstance(cursor, str):
        raise MetadataError('invalid_directory_cursor')
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise MetadataError('invalid_directory_page')
    p = urlsplit(url)
    password = password or (parse_qs(p.query).get('pwd') or [''])[0]
    if kind == '123':
        if not re.fullmatch(r'\d+', folder_id):
            raise MetadataError('invalid_123_parent_id')
        share_id = p.path.rstrip('/').rsplit('/', 1)[-1].removesuffix('.html')
        result = request_json('GET', 'https://yun.123pan.com/b/api/share/get', params={
            'limit': '100', 'next': cursor, 'orderBy': 'file_id', 'orderDirection': 'desc',
            'ParentFileId': folder_id, 'Page': str(page), 'shareKey': share_id, 'SharePwd': password})
        data = result.get('data') or {}
        if result.get('code') != 0 or not isinstance(data.get('InfoList'), list):
            raise MetadataError('123_' + str(result.get('code', 'unknown')))
        if 'Next' not in data or data['Next'] is None:
            raise MetadataError('123_missing_cursor')
        next_cursor = str(data['Next'])
        block = data['InfoList']
        empty_next_page_mode = next_cursor == ''
        if empty_next_page_mode:
            if len(block) != 100 or data.get('Len') != 100:
                raise MetadataError('123_empty_cursor_without_full_page')
            next_cursor = '0'
        complete = next_cursor == '-1'
        if not block and not complete:
            raise MetadataError('123_nonterminal_empty_page')
        rows = [from_123(row) for row in block]
        total = None
    elif kind == 'quark':
        if not re.fullmatch(r'[A-Za-z0-9_-]+', folder_id):
            raise MetadataError('invalid_quark_parent_id')
        share_id = p.path.split('/s/', 1)[1].split('/')[0]
        token = request_json('POST', QUARK + 'token', params={'pr': 'ucpro', 'fr': 'pc'},
                             json={'pwd_id': share_id, 'passcode': password})
        token_data = token.get('data') or {}
        if token.get('code') != 0 or not token_data.get('stoken'):
            raise MetadataError('quark_' + str(token.get('code', 'unknown')))
        result = request_json('GET', QUARK + 'detail', params={
            'pr': 'ucpro', 'fr': 'pc', 'pwd_id': share_id, 'stoken': token_data['stoken'],
            'pdir_fid': folder_id, 'force': '0', '_page': str(page), '_size': '100',
            '_fetch_share': '1', '_fetch_total': '1'})
        if result.get('code') != 0:
            raise MetadataError('quark_' + str(result.get('code', 'unknown')))
        block = (result.get('data') or {}).get('list')
        total = (result.get('metadata') or {}).get('_total')
        if not isinstance(block, list) or not isinstance(total, int) or isinstance(total, bool) or total < 0:
            raise MetadataError('quark_missing_total')
        if not block and (page - 1) * 100 < total:
            raise MetadataError('quark_nonterminal_empty_page')
        complete = (page - 1) * 100 + len(block) == total
        if (page - 1) * 100 + len(block) > total:
            raise MetadataError('quark_listing_count_conflict')
        rows = [from_quark(row) for row in block]
        next_cursor = '-1' if complete else str(page + 1)
    else:
        raise MetadataError('unsupported_directory_provider')
    identifiers = set()
    for row in rows:
        identifier = row.get('object_id')
        if not identifier:
            raise MetadataError(kind + '_missing_object_id')
        if identifier in identifiers:
            raise MetadataError(kind + '_duplicate_object')
        # Share root 0 is virtual; upstream parent is the owner's private tree.
        if folder_id == '0' and row.get('parent_id') not in (None, '0'):
            row['storage_parent_id'] = row['parent_id']
            row['parent_id'] = '0'
        if row.get('parent_id') not in (None, folder_id):
            raise MetadataError(kind + '_parent_binding_mismatch')
        row.setdefault('parent_id', folder_id)
        identifiers.add(identifier)
    return {'provider': kind, 'parent_id': folder_id, 'page': page, 'cursor': cursor,
            'next_cursor': next_cursor, 'complete': complete, 'total': total,
            'files': rows, **({'pagination_contract': '123_public_web_page_next_zero_fallback'} if kind == '123' else {}), 'response_sha256': hashlib.sha256(
                json.dumps(result, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}


def listing_scope(rows, complete):
    folders = [row for row in rows if row.get('type') == 'folder']
    return {'listing_complete': complete, 'tree_complete': bool(complete and not folders),
            'listing_scope': 'share_root',
            'pending_folder_ids': [row['object_id'] for row in folders if row.get('object_id')],
            'pending_folders_without_id': sum(not row.get('object_id') for row in folders)}


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_suffix('.new')
    stage.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    stage.replace(path)


def compile_mcdl_identities(data_dir, documents):
    """Recover exact source versions from owned redirect cache, never its tokens."""
    redirect_path = data_dir.parent / 'cache/mcdl_redirects.json'
    redirects = json.loads(redirect_path.read_text()) if redirect_path.exists() else {}
    resources = {}
    platforms = {1: 'android', 2: 'ios', 3: 'windows'}
    for device, doc in documents.items():
        records = list((doc.get('source_records') or {}).get('mcdl') or [])
        for version in doc.get('versions') or []:
            records.extend(((version.get('meta') or {}).get('mcdl') or {}).get('records') or [])
        for record in records:
            raw = record.get('raw') or {}
            name = str(record.get('raw_version') or '').strip()
            rid = record.get('resource_id')
            if (not name or rid is None or raw.get('id') != rid
                    or platforms.get(raw.get('platform')) != device
                    or str(raw.get('version') or '').strip() != name
                    or record.get('page') != 'https://mc.minebbs.com/#/resources/' + str(rid)):
                continue
            resources.setdefault((device, str(rid)), set()).add(name)
    bindings = {}
    for (device, rid), names in resources.items():
        target = 'https://mc.minebbs.com/#/resources/' + rid
        for name in names:
            bindings.setdefault((device, target), []).append({
                'resource_id': rid, 'raw_version': name, 'evidence': 'exact_source_resource_page'})
    for token, target in redirects.items():
        if not isinstance(target, str) or not target.startswith('https://'):
            continue
        public = re.fullmatch(r'redacted:mcdl:(\d+):[0-9a-f]{64}', token)
        if public:
            ids = [public[1]]
        else:
            parsed = urlsplit(token)
            ids = parse_qs(parsed.query).get('id') or []
            if (parsed.scheme not in ('', 'https') or parsed.hostname != 'api.mc.minebbs.com'
                    or parsed.path != '/api/v1/redirect' or len(ids) != 1):
                continue
        for device in ('android', 'ios', 'windows'):
            for name in resources.get((device, ids[0]), set()):
                row = {'resource_id': ids[0], 'raw_version': name,
                       'evidence': 'retained_redirect_target_and_source_resource'}
                values = bindings.setdefault((device, target), [])
                if row not in values:
                    values.append(row)
    document = {'schema': 1, 'bindings': [
        {'platform': device, 'url': url, 'identities': sorted(rows, key=lambda r: (r['raw_version'], r['resource_id']))}
        for (device, url), rows in sorted(bindings.items())]}
    atomic_json(data_dir / 'mcdl_file_identities.json', document)
    return document


def resume_directory(entry, url, password=''):
    """Advance one BFS page; root successes are reused, not fetched again."""
    from metadata_directory_tree import (seed_tree, next_task, apply_page, metadata_result,
                                         failed_leaf_task, revalidate_failed_folder, failed_123_task, revalidate_123_epoch)
    state = entry.get('directory_tree_state')
    if state is None:
        if not any(row.get('type') == 'folder' for row in entry.get('files', [])):
            return False
        state = seed_tree(url, provider(url), entry)
    if state.get('url') != url or state.get('provider') != provider(url):
        raise MetadataError('directory_state_binding_mismatch')
    task = next_task(state)
    revalidate = task is None
    if revalidate:
        task = failed_leaf_task(state)
    if task is None:
        task123 = failed_123_task(state)
        if task123 is None:
            return False
        pages = [directory_page(url, task123['parent_id'], password=password, cursor='0', page=number)
                 for number in (1, 2)]
        state = revalidate_123_epoch(state, pages)
        entry.update(metadata_result(state))
        entry['directory_tree_state'] = state
        return True
    page = directory_page(url, task['parent_id'], password=password,
                          cursor=task['cursor'], page=task['page'])
    try:
        state = revalidate_failed_folder(state, page) if revalidate else apply_page(state, page)
    except ValueError as error:
        if not revalidate and str(error) in ('listing_total_changed', 'terminal_listing_total_mismatch'):
            from copy import deepcopy
            failed = deepcopy(state)
            failed['folders'][task['parent_id']]['error'] = str(error)
            failed.setdefault('failed_page_receipts', []).append({
                'task': task, 'error': str(error), 'page': page})
            entry['directory_tree_state'] = failed
            entry.update(metadata_result(failed))
        raise
    entry.update(metadata_result(state))
    entry['directory_tree_state'] = state
    return True


def refresh(data_dir, limit=120, budget=240, cached_only=False):
    global _network_budget
    previous_budget = _network_budget
    _network_budget = RequestBudget(limit, budget)
    try:
        return _refresh(data_dir, limit, budget, cached_only)
    finally:
        _network_budget = previous_budget


def retain_object_times(old, observed):
    """A partial response must not erase verified dates of the SAME object."""
    before, after = old.get('item') or {}, observed.get('item') or {}
    if (before.get('type') != 'file' or after.get('type') != 'file'
            or not before.get('name') or before.get('name') != after.get('name')
            or before.get('size') != after.get('size')
            or (before.get('object_id') and after.get('object_id')
                and before['object_id'] != after['object_id'])):
        return observed
    after = dict(after)
    for field in ('modified', 'created'):
        if not after.get(field) and before.get(field):
            after[field] = before[field]
    result = dict(observed, item=after)
    if len(result.get('files') or []) == 1 and result['files'][0].get('type') == 'file':
        result['files'] = [dict(result['files'][0], modified=after.get('modified',''), created=after.get('created',''))]
    return result


def _refresh(data_dir, limit, budget, cached_only):
    path = data_dir / 'download_file_metadata.json'
    os.environ['MINECRAFT_FILE_METADATA'] = str(path)
    cache.cache_clear()
    prior = json.loads(path.read_text()) if path.exists() else {'schema': 1, 'entries': {}}
    entries = {url: dict(entry) for url, entry in (prior.get('entries') or {}).items()}
    offers = {}
    observations = {}
    versions = []
    documents = {}
    for device in DEVICES:
        doc = json.loads((data_dir / (device + '.json')).read_text())
        documents[device] = doc
        for version in doc['versions']:
            versions.append(version)
            for offer in version.get('offers') or []:
                url = offer.get('url') or ''
                if url:
                    offers.setdefault(url, offer)
                    # Shared exact URLs remain collectible when an active
                    # source also owns them; retain every source observation.
                    if offers[url].get('source') == 'mcarc_static' and offer.get('source') != 'mcarc_static':
                        offers[url] = offer
                    binding = {'source': offer.get('source') or '', 'platform': device,
                               'version': version.get('v') or '', 'arch': offer.get('arch') or ''}
                    observations.setdefault(url, []).append((binding, source_item(offer)))
            # Render-only MCAPKS directory URLs are part of the same caption policy.
            from minecraft.mcapks_directories import directory_offers
            for offer in directory_offers(version):
                url = offer['url']
                offers.setdefault(url, offer)
                # A render-only active directory must not be hidden behind a
                # stale mcarc_static representative for the same exact URL.
                if offers[url].get('source') == 'mcarc_static' and offer.get('source') != 'mcarc_static':
                    offers[url] = offer
                binding = {'source': offer.get('source') or '', 'platform': device,
                           'version': version.get('v') or '', 'arch': offer.get('arch') or ''}
                observations.setdefault(offer['url'], []).append((binding, source_item(offer)))
    compile_mcdl_identities(data_dir, documents)
    start = time.monotonic()
    attempts = 0
    statuses = Counter()
    blocked = set()
    progress_path = path.with_suffix('.progress.json')
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else {'schema': 1, 'last_urls': {}}
    # Source facts still visit every URL; only one exact mobile-share alias
    # consumes network. Priority is applied before cursor rotation, so refreshes
    # of known objects cannot hide the never-attempted historical tail.
    network_order = history_order(offers, entries, progress, time.time())
    network_urls = set(network_order)
    ordered = network_order + [u for u in offers if u not in network_urls]
    mobile_results = {}
    for url in ordered:
        offer = offers[url]
        old = entries.get(url) or {}
        entry = dict(old)
        local = merge_source_items(observations.get(url) or [])
        entry.update({key: value for key, value in local.items() if key != 'item'})
        if not entry.get('network_success'):
            entry['item'] = local['item']
            # Exact asset indexes are file evidence, not release timestamps.
            # Retain only missing source fields; fresh source values still win.
            if old.get('index_evidence') and old.get('local_evidence'):
                for field in ('name', 'size', 'modified', 'created'):
                    if entry['item'].get(field) in (None, '') and field not in local['conflicts'] and 'object_binding' not in local['conflicts']:
                        entry['item'][field] = (old.get('item') or {}).get(field)
        kind = provider(url)
        scope = provider_scope(url)
        if kind == 'mobile' and mobile_id(url) in mobile_results:
            entry.update(mobile_results[mobile_id(url)], binding='exact_mobile_share_id')
        now = time.time()
        due = now - old.get('attempted_at', 0) > (7 * 86400 if old.get('network_success') else 86400)
        tree_pending = kind in ('123', 'quark') and old.get('network_success') and not old.get('tree_complete') and any(row.get('type') == 'folder' for row in old.get('files', []))
        if kind and url in network_urls and not cached_only and (due or tree_pending) and attempts < limit and scope not in blocked and time.monotonic() - start < budget and _network_budget.used < limit:
            attempts += 1
            try:
                if tree_pending:
                    resume_directory(entry, url, offer.get('password') or '')
                    entry['directory_attempted_at'] = now
                else:
                    observed = fetch(url, offer.get('password') or '')
                    observed = retain_object_times(old, observed)
                    entry.update(observed, network_success=True, fetched_at=now, status='metadata_read')
                entry.pop('deferred_reason', None)
            except Exception as error:
                code = str(error) if isinstance(error, MetadataError) else type(error).__name__
                if code == 'request_budget':
                    entry['deferred_reason'] = 'request_budget'
                else:
                    entry.update(status=code, attempted_at=now)
                # Stop this provider on access/rate limits; no repeated challenges.
                if any(s in code for s in ('http_401', 'http_403', 'http_412', 'http_429', 'not_json', 'authentication', 'captcha')):
                    blocked.add(scope)
                    progress.setdefault('blocked_until', {})[scope] = now + 86400
            else:
                entry['attempted_at'] = now
            if entry.get('deferred_reason') != 'request_budget':
                progress['last_urls'][scope] = url
                progress['last_provider'] = scope
            if kind == 'mobile' and entry.get('network_success'):
                mobile_results[mobile_id(url)] = {k: entry[k] for k in ('item', 'files', 'total', 'complete', 'network_success', 'fetched_at', 'attempted_at', 'status', 'provider', 'listing_complete', 'tree_complete', 'listing_scope', 'pending_folder_ids', 'pending_folders_without_id') if k in entry}
            # A tool timeout must not discard an entire history batch.
            if attempts % 20 == 0:
                entries[url] = entry
                atomic_json(path, {'schema': 1, 'entries': entries})
                atomic_json(progress_path, progress)
            time.sleep(0.2)
        if entry.get('network_success') and entry.get('item', {}).get('type') == 'file':
            obj = dict(entry['item'])
            for field in ('name', 'size', 'modified', 'created'):
                if obj.get(field) in (None, '') and field not in local['conflicts'] and 'object_binding' not in local['conflicts']:
                    obj[field] = local['item'].get(field)
            entry['item'] = obj
        entry.setdefault('status', 'upstream_fields')
        statuses[entry['status']] += 1
        entries[url] = entry
    document = {'schema': 1, 'entries': entries}
    semantic_before = {u: (e.get('item'), e.get('files')) for u, e in prior.get('entries', {}).items()}
    semantic_after = {u: (e.get('item'), e.get('files')) for u, e in entries.items()}
    atomic_json(path, document)
    if not cached_only:
        atomic_json(progress_path, progress)
    cache.cache_clear()
    # URL cache contains only file facts. Source version identities belong to
    # offer_caption(version, offer), not to a single shared URL string.
    from minecraft.mcappx_entry import present_offers
    from minecraft.file_metadata import caption
    for version in versions:
        for offer in list(present_offers(version)) + directory_offers(version):
            url = offer.get('url') or ''
            if url not in entries:
                entries[url] = {'item': for_offer(offer), 'status': 'upstream_fields'}
    for url, entry in entries.items():
        entry['caption'] = str(caption({'url': url}))
    atomic_json(path, document)
    cache.cache_clear()
    coverage = Counter()
    provider_coverage = {}
    for url, entry in entries.items():
        kind = provider(url) or 'source_only'
        row = provider_coverage.setdefault(kind, Counter())
        if entry.get('conflicts'):
            state = 'field_conflict'
        elif entry.get('network_success'):
            state = 'parsed' if entry.get('complete', True) else 'partial_listing'
        elif entry.get('attempted_at'):
            state = ('authentication_limited' if any(x in entry.get('status', '') for x in
                     ('authentication', '401', '403', '412', '429', 'not_json')) else 'attempt_failed')
        elif kind == 'source_only':
            state = 'source_only_or_unadapted'
        else:
            state = 'not_attempted'
        coverage[state] += 1
        row[state] += 1
        row['total'] += 1
    report = {'success': True, 'urls': len(offers), 'caption_urls': len(entries),
              'named': sum(bool(e.get('caption')) for e in entries.values()),
              'file_dates': sum(bool((e.get('item') or {}).get('modified') or (e.get('item') or {}).get('created')) for e in entries.values()),
              'network_success': sum(bool(e.get('network_success')) for e in entries.values()),
              'attempts': attempts, 'requests': _network_budget.used,
              'elapsed': round(time.monotonic() - start, 2),
              'statuses': dict(statuses), 'coverage': dict(coverage),
              'provider_coverage': {k: dict(v) for k, v in provider_coverage.items()},
              'blocked_providers': sorted(blocked), 'semantic_changed': semantic_before != semantic_after}
    from file_metadata_coverage import write_coverage
    file_coverage = write_coverage(data_dir, documents, entries, provider)
    report['historical_metadata_complete'] = file_coverage['complete']
    report['pending_file_states'] = file_coverage['states']
    report['mcapks_channel_difference'] = file_coverage['mcapks_channels']
    atomic_json(path.with_suffix('.status.json'), report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', default='/data/minecraft-sources/data', type=Path)
    parser.add_argument('--limit', type=int, default=120)
    parser.add_argument('--budget', type=int, default=240)
    parser.add_argument('--cached-only', action='store_true')
    args = parser.parse_args()
    print(json.dumps(refresh(args.data_dir, args.limit, args.budget, args.cached_only), ensure_ascii=False))
