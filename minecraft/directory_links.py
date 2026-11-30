"""Pure, evidence-bound directory associations; no file-byte identity claims."""
from copy import deepcopy
import hashlib
import json
import re
from urllib.parse import urlsplit

SCHEMA = 1
RULE = 'spectro-directory-v1'
CAPTURE_CLOCKS = {'generated', 'generated_at', 'captured_at', 'retrieved_at', 'fetched_at',
                  'last_attempt_at', 'last_success_at', 'duration_s', 'elapsed_s'}


def digest(value):
    def semantic(item):
        if isinstance(item, dict):
            return {k: semantic(v) for k, v in item.items() if k not in CAPTURE_CLOCKS}
        if isinstance(item, list):
            return [semantic(v) for v in item]
        return item
    return hashlib.sha256(json.dumps(semantic(value), ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()


def owner_evidence(version):
    meta = version.get('meta') or {}
    return {k: deepcopy(version.get(k)) for k in ('v', 'device', 'channel', 'edition')} | {
        'source_meta': {k: deepcopy(v) for k, v in meta.items()
                        if k not in ('directory_links', 'raw_source_attachments')}}


def tree_error(entry):
    if (not entry.get('tree_complete') or not entry.get('listing_complete')
            or not entry.get('network_success') or entry.get('pending_folder_ids')):
        return 'incomplete_tree'
    rows = entry.get('descendant_files') or []
    by_id = {}
    for row in rows:
        oid = row.get('object_id')
        if not oid or oid in by_id:
            return 'duplicate_or_missing_object_id'
        by_id[oid] = row
    for row in rows:
        seen = set()
        current = row
        while str(current.get('parent_id')) != '0':
            parent = by_id.get(current.get('parent_id'))
            if parent is None or parent.get('type') != 'folder' or parent['object_id'] in seen:
                return 'invalid_parent_chain'
            if current.get('relative_path') != parent.get('relative_path', '') + '/' + current.get('name', ''):
                return 'invalid_parent_path'
            seen.add(parent['object_id'])
            current = parent
        if current.get('relative_path') != current.get('name'):
            return 'invalid_root_path'
    return ''


def parsed_file(platform, file):
    name, path = file.get('name', ''), file.get('relative_path', '')
    if any(ord(c) < 32 for c in name + path):
        return None
    if platform == 'ios':
        if any(part.casefold() in ('beta', 'preview', 'trial', 'demo', 'education') for part in path.split('/')):
            return None
        match = re.fullmatch(r'Minecraft (\d+(?:\.\d+)+)\.ipa', name)
        return (match[1], 'release') if match else None
    if platform == 'android':
        match = re.fullmatch(r'Minecraft (\d+(?:\.\d+)+)(?: (?:armv7|armv8|x86|x86_64|universal))?(?: (release|beta))?\.(apk|apks)', name)
        if match:
            channel = 'beta' if 'Beta' in path.split('/') or match[2] == 'beta' else 'release'
            return match[1], channel
    return None


def ordinary(version, platform, channel):
    meta = version.get('meta') or {}
    static = meta.get('mcarc_static') or {}
    variants = {static.get('variant', 'ordinary')} | {r.get('variant', 'ordinary')
                for r in static.get('source_records', [])}
    return (version.get('device') == platform and version.get('channel') == channel
            and variants <= {'ordinary', '', None}
            and version.get('edition', meta.get('edition', 'bedrock')) in ('', 'bedrock', 'pocket')
            and not re.search(r'\[(?:MCARC )?(?:trial|education|rtx)', version.get('v', ''), re.I))


def find_owners(platform, versions, name, channel, entries, index=None):
    if index is None:
        index = identity_index(platform, versions, entries)
    by_name, releases_by_name, internals_by_wiki = index
    exact = [v for v in by_name.get(name, []) if ordinary(v, platform, channel)]
    releases = releases_by_name.get((channel, name), [])
    related = []
    for release in releases:
        key = tuple(release.get(k) for k in ('channel', 'url', 'wiki_title', 'revid'))
        for internal in internals_by_wiki.get(key, []):
            for token in dict.fromkeys((internal.get('raw'), internal.get('key'))):
                for version in by_name.get(token, []):
                    if ordinary(version, platform, channel):
                        related.append((version, [release, internal]))
    if len(exact) > 1:
        return [], 'ambiguous'
    # A literal owner and explicitly proven internal owners share one release,
    # but retain their independent raw records, routes and binary identity.
    owners = [(v, [], 'exact_source_filename') for v in exact]
    for version, proof in related:
        if not any(v['v'] == version['v'] for v, _p, _b in owners):
            owners.append((version, proof, 'exact_platform_release_internal'))
    if not owners:
        return [], 'identity_pending'
    if len({v['v'] for v, _p, _b in owners}) != len(owners):
        return [], 'ambiguous'
    return owners, ''


def identity_index(platform, versions, entries):
    by_name, releases, internals = {}, {}, {}
    for version in versions:
        by_name.setdefault(version.get('v'), []).append(version)
    for entry in entries:
        if (entry.get('platform') != platform or not entry.get('revid')
                or not entry.get('url') or not entry.get('wiki_title')):
            continue
        if (entry.get('role') in ('release_name', 'development_name')
                and entry.get('basis') in ('exact_release_table', 'exact_development_list')):
            releases.setdefault((entry.get('channel'), entry.get('raw')), []).append(entry)
        elif entry.get('role') == 'internal' and entry.get('basis') == 'platform_infobox_internal':
            key = tuple(entry.get(k) for k in ('channel', 'url', 'wiki_title', 'revid'))
            internals.setdefault(key, []).append(entry)
    return by_name, releases, internals


def compile_links(platform, document, metadata, identity_entries):
    bindings, observations = [], []
    index = identity_index(platform, document.get('versions', []), identity_entries)
    for kind, row in iter_links(platform, document.get('directories', []), metadata, index):
        (bindings if kind == 'binding' else observations).append(row)
    bindings.sort(key=lambda row: row['id'])
    observations.sort(key=digest)
    result = {'schema': SCHEMA, 'rule': RULE, 'platform': platform,
              'bindings': bindings, 'observations': observations}
    result['semantic_sha256'] = digest(result)
    return result


def iter_links(platform, directories, metadata, index, *, tree_info=None):
    """Yield exact associations with optional disk-backed identity/tree indices.

    tree_info returns (validation_error, semantic_sha, files, empty), where files
    is a one-pass iterator. No collection-sized cache is retained by this path.
    """
    for directory in directories:
        directory_sha = digest(directory)
        for original in directory.get('offers', []):
            if original.get('source') != 'spectro':
                continue
            url = original.get('url', '')
            entry = metadata.get(url, {})
            p = urlsplit(url)
            source_binding = original.get('source_binding') or {}
            source_error = ''
            if (p.scheme not in ('https', 'http') or not p.hostname or p.username or p.password
                    or url != url.strip() or any(ord(c) < 32 for c in url)):
                source_error = 'invalid_url'
            elif source_binding and (source_binding.get('platform') != platform
                                     or source_binding.get('url') != url
                                     or source_binding.get('branch') != directory.get('branch')
                                     or source_binding.get('variant') not in (None, original.get('note'))
                                     or source_binding.get('provider') not in (None, original.get('provider'))):
                source_error = 'source_binding_conflict'
            elif platform == 'ios' and (original.get('note') != '完整' or directory.get('type') != 'IPA(原版)'):
                source_error = 'unsupported_variant'
            elif platform == 'android' and original.get('note') not in ('原版', '去验证版', '多架构版', '精简版', '中文译名修正', '完整'):
                source_error = 'unsupported_variant'
            if tree_info is None:
                files = entry.get('descendant_files', [])
                tree_problem, tree_sha, empty = tree_error(entry), digest(files), not files
            else:
                tree_problem, tree_sha, files, empty = tree_info(url, entry)
            if empty:
                yield 'observation', {'source': 'spectro', 'platform': platform, 'url': url,
                                      'branch': directory.get('branch', ''),
                                      'status': entry.get('status') or 'not_observed'}
            for file in files:
                if file.get('type') != 'file':
                    continue
                row = {'source': 'spectro', 'platform': platform, 'url': url,
                       'branch': directory.get('branch', ''), 'file': deepcopy(file),
                       'status': 'unmatched'}
                parsed = parsed_file(platform, file)
                if source_error or tree_problem or not parsed:
                    row['status'] = source_error or tree_problem or 'unsupported_filename'
                    yield 'observation', row
                    continue
                version, channel = parsed
                branch = str(directory.get('branch') or '')
                declared = re.findall(r'(?<![\d.])\d+(?:\.\d+)+(?![\d.])',
                                      str(directory.get('release', '')) + ',' + str(directory.get('build', '')))
                if not branch or not (version == branch or version.startswith(branch + '.') or version in declared):
                    row['status'] = 'branch_conflict'
                    yield 'observation', row
                    continue
                if (file.get('identity_conflict') or entry.get('conflicts')
                        or file.get('package_version') not in (None, '', version)):
                    row['status'] = 'identity_conflict'
                    yield 'observation', row
                    continue
                owners, error = find_owners(platform, (), version, channel, (), index)
                if error:
                    row['status'] = error
                    yield 'observation', row
                    continue
                ids = []
                for owner, proof, basis in owners:
                    offer = deepcopy(original)
                    variant = original.get('note', '')
                    if variant:
                        offer['provider'] = original.get('provider', '星月') + ' · ' + variant
                    match_info = {'release': version, 'filename': file['name'],
                                  'relative_path': file.get('relative_path', ''),
                                  'object_id': file.get('object_id', ''), 'parent_id': file.get('parent_id', ''),
                                  'package_verified': False, 'basis': basis}
                    offer.update(kind='directory', scope='directory', size=None, arch='',
                                 note='整分支目录（非单文件）', directory_match=match_info)
                    binding = {'source': 'spectro', 'platform': platform, 'owner': owner['v'],
                               'owner_sha256': digest(owner_evidence(owner)), 'channel': channel,
                               'rule': RULE, 'observation': deepcopy(file), 'offer': offer,
                               'identity_evidence': deepcopy(proof), 'directory_sha256': directory_sha,
                               'tree_sha256': tree_sha}
                    binding['id'] = digest(binding)
                    yield 'binding', binding
                    ids.append(binding['id'])
                row.update(status='bound', owners=[v['v'] for v, _p, _b in owners], binding_ids=ids)
                yield 'observation', row


def attach_links(platform, document, compiled, *, owner_fingerprints=None):
    """Append only derived directory offers; never mutate saved raw records."""
    added = 0
    targets_by_name = {}
    evidence = {} if owner_fingerprints is None else owner_fingerprints
    for version in document.get('versions', []):
        targets_by_name.setdefault(version.get('v'), []).append(version)
    for binding in compiled.get('bindings', []):
        if binding.get('platform') != platform:
            continue
        targets = targets_by_name.get(binding['owner'], [])
        if len(targets) != 1:
            continue
        target = targets[0]
        if binding['owner'] not in evidence:
            evidence[binding['owner']] = digest(owner_evidence(target))
        if evidence[binding['owner']] != binding['owner_sha256']:
            continue
        offer = binding['offer']
        existing = next((o for o in target.get('offers', [])
                         if o.get('source') == offer['source'] and o.get('url') == offer['url']
                         and o.get('provider') == offer.get('provider')), None)
        if existing is not None:
            if existing.get('directory_match'):
                matches = existing.setdefault('directory_matches', [deepcopy(existing['directory_match'])])
                if offer['directory_match'] not in matches:
                    matches.append(deepcopy(offer['directory_match']))
            continue
        derived = deepcopy(offer)
        derived['directory_matches'] = [deepcopy(offer['directory_match'])]
        target.setdefault('offers', []).append(derived)
        if offer['source'] not in target.setdefault('sources', []):
            target['sources'].append(offer['source'])
        target['offer_count'] = len(target['offers'])
        target['providers'] = sorted({o.get('provider', '') for o in target['offers']})
        added += 1
    return added
