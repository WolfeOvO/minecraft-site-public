"""Receipt-bound BFS state for anonymous file lists, never package downloads."""
from copy import deepcopy
import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def seed_tree(url, provider, observed):
    tree = {'schema': 1, 'url': url, 'provider': provider, 'root_evidence_sha256': digest(observed),
            'objects': {}, 'folders': {'0': {'page': 1, 'cursor': '0', 'complete': False,
                                            'path': '', 'depth': 0, 'total': None, 'cursors': []}},
            'tree_complete': False, 'pages_read': 0}
    rows = deepcopy(observed.get('files') or [])
    for row in rows:
        if row.get('parent_id') not in (None, '0'):
            row.setdefault('storage_parent_id', row['parent_id'])
        row['parent_id'] = '0'
    if observed.get('complete') and all(row.get('object_id') for row in rows):
        page = {'parent_id': '0', 'page': 1, 'cursor': '0', 'next_cursor': '-1', 'complete': True,
                'files': rows, 'total': len(rows)}
        tree = apply_page(tree, page)
        tree['pages_read'] = 0  # reused observation, not a new request
    else:
        tree['root_refresh_reason'] = ('legacy_observation_missing_object_ids'
                                       if any(not r.get('object_id') for r in rows) else 'incomplete_root')
    return tree


def next_task(tree):
    if tree.get('blocked'):
        return None
    for parent_id, folder in sorted(tree['folders'].items(), key=lambda pair: (pair[1]['depth'], pair[0])):
        if not folder['complete'] and not folder.get('error'):
            return {'parent_id': parent_id, 'page': folder['page'], 'cursor': folder['cursor']}
    return None


def apply_page(original, page):
    tree = deepcopy(original)
    parent = page['parent_id']
    folder = tree['folders'][parent]
    if folder['complete'] or folder['page'] != page['page'] or folder['cursor'] != page['cursor']:
        raise ValueError('unexpected_page_cursor')
    observed_total = page.get('total')
    if folder['total'] is not None and observed_total != folder['total']:
        raise ValueError('listing_total_changed')
    folder['total'] = observed_total
    pair = [page['page'], page['cursor']]
    if pair in folder.get('page_cursors', []):
        raise ValueError('repeated_page_cursor')
    page_mode = (tree['provider'] == '123'
                 and page.get('provider') == '123'
                 and page.get('pagination_contract') == '123_public_web_page_next_zero_fallback'
                 and page['cursor'] == '0' and page['next_cursor'] == '0'
                 and isinstance(page['page'], int) and not isinstance(page['page'], bool)
                 and len(page['files']) == 100)
    if not page['complete'] and (not page['files'] or
            (page['next_cursor'] in folder['cursors'] + [folder['cursor']] and not page_mode)):
        raise ValueError('nonterminal_empty_or_repeated_cursor')
    for row in page['files']:
        oid = row.get('object_id')
        if not oid or oid in tree['objects'] or oid == '0':
            raise ValueError('duplicate_or_missing_object')
        if row.get('parent_id') not in (None, parent):
            raise ValueError('object_parent_mismatch')
        obj = {**row, 'parent_id': parent, 'relative_path': folder['path'] + row['name']}
        tree['objects'][oid] = obj
        if row.get('type') == 'folder':
            tree['folders'][oid] = {'page': 1, 'cursor': '0', 'complete': False,
                                     'depth': folder['depth'] + 1, 'path': obj['relative_path'] + '/',
                                     'total': None, 'cursors': []}
    folder.setdefault('page_cursors', []).append(pair)
    folder['cursors'].append(folder['cursor'])
    folder['complete'] = bool(page['complete'])
    if folder['complete'] and observed_total is not None:
        actual = sum(obj['parent_id'] == parent for obj in tree['objects'].values())
        if actual != observed_total:
            raise ValueError('terminal_listing_total_mismatch')
    folder['cursor'] = page['next_cursor']
    folder['page'] += 1
    tree['pages_read'] += 1
    tree['tree_complete'] = bool(tree['folders']) and all(f['complete'] for f in tree['folders'].values())
    return tree


def metadata_result(tree):
    root = [obj for obj in tree['objects'].values() if obj['parent_id'] == '0']
    return {'files': root, 'descendant_files': list(tree['objects'].values()),
            'listing_scope': 'share_root_with_recursive_descendants',
            'listing_complete': tree['folders']['0']['complete'],
            'complete': tree['folders']['0']['complete'], 'tree_complete': tree['tree_complete'],
            'pending_folder_ids': [oid for oid, folder in tree['folders'].items() if not folder['complete']],
            'directory_tree_sha256': digest(tree)}


def revalidate_failed_folder(original, page):
    """New single-page epoch for failed leaf listings; retain prior receipt state.

    Never continue an inconsistent epoch or drop an already observed object.
    Callers must retain the fresh raw response and old tree as separate receipts.
    """
    parent = page.get('parent_id')
    folder = original['folders'].get(parent)
    if (not folder or folder.get('complete') or not folder.get('error')
            or page.get('provider') != original['provider']
            or page.get('page') != 1 or page.get('cursor') != '0'
            or page.get('complete') is not True or page.get('next_cursor') != '-1'
            or not page.get('response_sha256')
            or not isinstance(page.get('total'), int) or isinstance(page.get('total'), bool)
            or page['total'] != len(page.get('files') or [])):
        raise ValueError('invalid_revalidation_epoch')
    rows = page.get('files') or []
    if any(row.get('type') != 'file' for row in rows):
        raise ValueError('revalidation_requires_leaf_listing')
    prior = {oid: row for oid, row in original['objects'].items() if row['parent_id'] == parent}
    current = {}
    for row in rows:
        oid = row.get('object_id')
        if not oid or oid in current or row.get('parent_id') != parent:
            raise ValueError('revalidation_duplicate_or_parent_conflict')
        current[oid] = {**row, 'relative_path': folder['path'] + row['name']}
    if any(oid not in current or current[oid] != row for oid, row in prior.items()):
        raise ValueError('revalidation_would_drop_or_change_evidence')
    tree = deepcopy(original)
    for oid in prior:
        del tree['objects'][oid]
    tree['folders'][parent] = {**deepcopy(folder), 'page': 1, 'cursor': '0',
                              'complete': False, 'total': None, 'cursors': []}
    tree['folders'][parent].pop('error', None)
    tree = apply_page(tree, page)
    tree.setdefault('revalidation_history', []).append({
        'parent_id': parent, 'prior_tree_sha256': digest(original),
        'prior_folder': deepcopy(folder), 'new_response_sha256': page['response_sha256'],
        'policy': 'fresh_terminal_epoch_old_objects_exact_subset'})
    return tree


def failed_leaf_task(tree):
    # Only exact count-conflict receipts; access, rate and contract errors stay failed.
    if tree.get('blocked') or tree.get('provider') != 'quark':
        return None
    allowed = {'quark_listing_count_conflict', 'terminal_listing_total_mismatch', 'listing_total_changed'}
    for parent, folder in sorted(tree['folders'].items(), key=lambda pair: (pair[1]['depth'], pair[0])):
        children = [o for o in tree['objects'].values() if o['parent_id'] == parent]
        if (not folder.get('complete') and folder.get('error') in allowed
                and children and all(o.get('type') == 'file' for o in children)):
            return {'parent_id': parent, 'page': 1, 'cursor': '0'}
    return None


def failed_123_task(tree):
    if tree.get('blocked') or tree.get('provider') != '123':
        return None
    for parent, folder in sorted(tree['folders'].items(), key=lambda pair: (pair[1]['depth'], pair[0])):
        children = [o for o in tree['objects'].values() if o['parent_id'] == parent]
        if (not folder.get('complete') and folder.get('error') == '123_empty_cursor'
                and all(o.get('type') == 'file' for o in children)):
            return {'parent_id': parent, 'page': 1, 'cursor': '0'}
    return None


def revalidate_123_epoch(original, pages):
    """Two-page bounded official zero-next epoch; terminal commit only."""
    if len(pages) != 2:
        raise ValueError('123_revalidation_requires_two_pages')
    parent = pages[0].get('parent_id')
    task = failed_123_task(original)
    if not task or task['parent_id'] != parent:
        raise ValueError('invalid_123_revalidation_target')
    for number, page in enumerate(pages, 1):
        if (page.get('provider') != '123' or page.get('parent_id') != parent
                or page.get('page') != number or page.get('cursor') != '0'
                or page.get('pagination_contract') != '123_public_web_page_next_zero_fallback'
                or not page.get('response_sha256')
                or any(row.get('type') != 'file' for row in page.get('files', []))):
            raise ValueError('invalid_123_revalidation_contract')
    if (pages[0].get('complete') is not False or pages[0].get('next_cursor') != '0'
            or len(pages[0].get('files', [])) != 100
            or pages[1].get('complete') is not True or pages[1].get('next_cursor') != '-1'
            or not 0 < len(pages[1].get('files', [])) <= 100):
        raise ValueError('123_revalidation_not_terminal_in_bound')
    prior = {oid: row for oid, row in original['objects'].items() if row['parent_id'] == parent}
    tree = deepcopy(original);folder = tree['folders'][parent]
    for oid in prior:
        del tree['objects'][oid]
    tree['folders'][parent] = {**deepcopy(folder), 'page': 1, 'cursor': '0',
                              'complete': False, 'total': None, 'cursors': [], 'page_cursors': []}
    tree['folders'][parent].pop('error', None)
    for page in pages:
        tree = apply_page(tree, page)
    if any(tree['objects'].get(oid) != row for oid, row in prior.items()):
        raise ValueError('revalidation_would_drop_or_change_evidence')
    tree.setdefault('revalidation_history', []).append({
        'parent_id': parent, 'prior_tree_sha256': digest(original),
        'prior_folder': deepcopy(folder),
        'new_response_sha256': [p['response_sha256'] for p in pages],
        'policy': '123_fresh_two_page_terminal_epoch_old_objects_exact_subset'})
    return tree
