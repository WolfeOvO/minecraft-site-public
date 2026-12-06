"""Anonymous Guangya share listings; no account auth or download URL APIs."""
from collections import deque
from urllib.parse import parse_qs, urlsplit
from minecraft.file_metadata import item

BASE = 'https://api.guangyapan.com/userres/v1/'


def fetch_guangya(url, password, request_json, error):
    parsed = urlsplit(url)
    share = parsed.path.rsplit('/', 1)[-1]
    code = password or (parse_qs(parsed.query).get('code') or [''])[0]

    def post(endpoint, payload):
        result = request_json('POST', BASE + endpoint, json=payload)
        if not isinstance(result, dict):
            raise error('guangya_invalid_response')
        business = result.get('code')
        # The observed successful public API omits code and returns msg=success.
        success = business == 0 or (business is None and result.get('msg') == 'success')
        if not success:
            if business in (200, 201, 202):
                raise error('guangya_share_unavailable_' + str(business))
            raise error('authentication_required_guangya_' + str(business or 'unknown'))
        data = result.get('data')
        if not isinstance(data, dict):
            raise error('guangya_missing_data')
        return data

    payload = {'shareId': share}
    if code:
        payload['code'] = code
    token = post('get_share_access_token', payload).get('accessToken')
    if not isinstance(token, str) or not token:
        raise error('authentication_required_guangya_token')
    identifiers = set()
    requests = 0

    def listing(parent, prefix):
        nonlocal requests
        rows = []
        total = None
        cursor = None
        cursors = set()
        for _page in range(3):
            if requests >= 8:
                return rows, False
            body = {'accessToken': token, 'pageSize': 100, 'parentId': parent,
                    'orderBy': 0, 'sortType': 0}
            if cursor is not None:
                body['cursor'] = cursor
            data = post('get_share_page_files_list', body)
            requests += 1
            block = data.get('list')
            observed_total = data.get('total')
            if (not isinstance(block, list) or not isinstance(observed_total, int)
                    or isinstance(observed_total, bool) or observed_total < 0):
                raise error('guangya_missing_total')
            if total is not None and total != observed_total:
                raise error('guangya_listing_changed')
            total = observed_total
            for raw in block:
                identifier = raw.get('fileId')
                if (not isinstance(identifier, str) or not identifier
                        or identifier in identifiers):
                    raise error('guangya_duplicate_or_missing_object')
                if parent and raw.get('parentId') not in (None, '', parent):
                    raise error('guangya_parent_binding_mismatch')
                if raw.get('resType') not in (1, 2):
                    raise error('guangya_unknown_object_type')
                identifiers.add(identifier)
                folder = raw['resType'] == 2
                obj = item(raw.get('fileName'), 'folder' if folder else 'file',
                           raw.get('fileSize'), None if folder else raw.get('utime'),
                           None if folder else raw.get('ctime'))
                obj.update(object_id=identifier, parent_id=parent or '0',
                           relative_path=prefix + obj['name'])
                rows.append(obj)
            if len(rows) > total:
                raise error('guangya_listing_count_conflict')
            if len(rows) == total:
                if data.get('hasMore') is True:
                    raise error('guangya_listing_count_conflict')
                return rows, True
            cursor = data.get('cursor')
            if not block or not isinstance(cursor, str) or not cursor or cursor in cursors:
                raise error('guangya_missing_or_repeated_cursor')
            cursors.add(cursor)
        return rows, False

    root, complete = listing('', '')
    if complete and len(root) == 1:
        selected = root[0]
    else:
        selected = item('', 'collection')
    descendants = [dict(row) for row in root if row['type'] == 'file']
    pending = deque(row for row in root if row['type'] == 'folder')
    tree_complete = complete
    if complete:
        while pending:
            if requests >= 8:
                tree_complete = False
                break
            folder = pending.popleft()
            children, done = listing(folder['object_id'], folder['relative_path'] + '/')
            descendants.extend(children)
            tree_complete = tree_complete and done
            pending.extend(row for row in children if row['type'] == 'folder')
    else:
        tree_complete = False
    # Anonymous share token remains call-local. Only exact storage-object facts
    # and public object identifiers leave the collector.
    return {'provider': 'guangya', 'item': selected, 'files': root,
            'descendant_files': descendants, 'total': len(root) if complete else None,
            'complete': complete, 'listing_complete': complete,
            'tree_complete': bool(tree_complete and not pending),
            'listing_scope': 'share_tree',
            'pending_folder_ids': [row['object_id'] for row in pending]}
