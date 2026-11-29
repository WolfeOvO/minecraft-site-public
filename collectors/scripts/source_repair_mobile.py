"""Evidence-only mobile metadata repair. apply performs no I/O or clock reads."""
from copy import deepcopy
from urllib.parse import quote, urlsplit, parse_qs


def append_unique(items, value):
    if value not in items:
        items.append(deepcopy(value))


def exact_card(doc, identity):
    return next((c for c in doc.get('versions', []) if identity in
                 [c['v'], *c.get('aliases', []), *c.get('merged_builds', [])]), None)


def new_card(doc, dev, identity, source, channel='release'):
    card = {'v': identity, 'device': dev, 'channel': channel, 'channels': [channel],
            'released': '', 'notes': '', 'meta': {}, 'fsrc': {}, 'sources': [source],
            'offers': [], 'major': '26.x' if identity.startswith(('26.', '1.26.')) else '.'.join(identity.split('.')[:2]),
            'size': None, 'offer_count': 0, 'providers': []}
    doc.setdefault('versions', []).append(card)
    return card


def records(card, source):
    return card.setdefault('meta', {}).setdefault(source, {}).setdefault('records', [])


def mcdl_owner(doc, row):
    """Bind only an exact raw identity or this resource's retained source data."""
    raw = str(row.get('version') or '')
    exact = exact_card(doc, raw)
    if exact is not None:
        return exact
    found = []
    for card in doc.get('versions', []):
        meta = (card.get('meta') or {}).get('mcdl') or {}
        evidence = list(meta.get('records') or [])
        if (str(meta.get('id')) == str(row.get('id')) and meta.get('raw') == raw
                and meta.get('platform') == row.get('platform')):
            found.append(card)
            continue
        if any(str(r.get('resource_id')) == str(row.get('id'))
               and r.get('raw_version') == raw
               and (r.get('raw') or {}).get('platform') == row.get('platform')
               for r in evidence):
            found.append(card)
    return found[0] if len(found) == 1 else None


def mcdl_channels(card, row, targets):
    """Restore stable destinations, never signed redirect endpoint strings."""
    names = {'cloud.nyan.run': '猫盘', 'pan.quark.cn': '夸克网盘',
             'www.guangyapan.com': '光鸭网盘', 'pan.xunlei.com': '迅雷网盘'}
    for target in targets:
        if (str(target.get('resource_id')) != str(row.get('id'))
                or target.get('platform') != row.get('platform')
                or target.get('raw_version') != str(row.get('version') or '')):
            continue
        url = target.get('url') or ''
        p = urlsplit(url)
        host = p.hostname or ''
        if p.scheme != 'https' or p.username or p.password:
            continue
        provider = names.get(host)
        if host in ('www.123pan.com', 'www.123912.com', 'www.123865.com') or host.endswith('.share.123pan.cn'):
            provider = '123云盘'
        elif host.endswith('.sharepoint.cn'):
            provider = 'OneDrive 世纪互联'
        elif host.endswith('.sharepoint.com'):
            provider = 'OneDrive'
        if not provider or any(o.get('source') == 'mcdl' and o.get('url') == url for o in card.get('offers', [])):
            continue
        # The list size is version-level, not proof of this object's bytes.
        card.setdefault('offers', []).append({
            'source': 'mcdl', 'provider': provider, 'url': url, 'kind': 'share',
            'scope': 'source_entry', 'arch': '', 'size': None, 'password': '',
            'checksum_type': '', 'checksum': '', 'note': 'MineBBS 原资源下载渠道',
            'source_identity': {'platform': {1: 'android', 2: 'ios', 3: 'windows'}[row['platform']],
                                'raw_version': row['version'], 'resource_id': row['id'],
                                'evidence': 'retained_redirect_target_and_source_resource'}})
        card['offer_count'] = len(card['offers'])
        card['providers'] = sorted({o.get('provider', '') for o in card['offers']})


def apply(docs, snapshot):
    """Return new documents and deterministic coverage report, without mutation."""
    out = deepcopy(docs)
    report = {'xiaobu_records': 0, 'scope_repairs': 0, 'mcpelife_records': 0}
    # Only client release channels belong here; BDS is a separate nested server feed.
    buckets = snapshot.get('xiaobu', {}).get('versions', {})
    for bucket in ('stable', 'beta'):
        for row in buckets.get(bucket, []):
            raw = row.get('version')
            if not raw:
                continue
            page = 'https://mcdl.xbu.hk/#/' + bucket + '?v=' + quote(raw, safe='')
            for dev, platforms in [('android', ['v7a', 'v8a']), ('windows', ['win']), ('ios', ['ios'])]:
                if dev not in out or not any((row.get('avail') or {}).get(k) or row.get(k) or row.get(k + 'Files') for k in platforms):
                    continue
                # Only exact identities/previous aliases; no prefix or Wiki URL guessing.
                norm = '.'.join(str(int(p)) for p in raw.split('.'))
                if norm.startswith('1.26.'):
                    norm = norm[2:]
                card = exact_card(out[dev], raw) or exact_card(out[dev], norm)
                unresolved = card is None and dev == 'ios'
                if card is None:
                    card = new_card(out[dev], dev, raw, 'xiaobu', 'release' if bucket == 'stable' else 'beta')
                rec = {'raw_version': raw, 'bucket': bucket, 'page': page, 'raw': deepcopy(row),
                       'identity_status': 'awaiting_explicit_platform_mapping' if unresolved or
                       any(r.get('identity_status') == 'awaiting_explicit_platform_mapping' for r in records(card, 'xiaobu'))
                       else 'exact_identity'}
                append_unique(records(card, 'xiaobu'), rec)
                append_unique(card.setdefault('sources', []), 'xiaobu')
                if not any(o.get('source') == 'xiaobu' and o.get('url') == page for o in card.setdefault('offers', [])):
                    card['offers'].append({'source': 'xiaobu', 'provider': '小布 · 源站下载', 'kind': 'site',
                                           'url': page, 'scope': 'source_entry', 'arch': '', 'size': None,
                                           'note': '公开可用性与变体标签；非已验证安装包', 'password': '',
                                           'checksum_type': '', 'checksum': ''})
                    card['offer_count'] = len(card['offers'])
                    card['providers'] = sorted({o.get('provider', '') for o in card['offers']})
                report['xiaobu_records'] += 1
    for row in snapshot.get('mcdl', []):
        dev = {1: 'android', 2: 'ios', 3: 'windows'}.get(row.get('platform'))
        if dev not in out:
            continue
        raw = str(row.get('version', ''))
        rec = {'resource_id': row.get('id'), 'raw_version': raw, 'raw': deepcopy(row),
               'page': 'https://mc.minebbs.com/#/resources/' + str(row.get('id')),
               'version_verification': 'not_package_verified'}
        append_unique(out[dev].setdefault('source_records', {}).setdefault('mcdl', []), rec)
        norm = '.'.join(str(int(p)) if p.isdigit() else p for p in raw.split('.'))
        if norm.startswith('1.26.'):
            norm = norm[2:]
        owner = mcdl_owner(out[dev], row)
        card = owner or exact_card(out[dev], norm)
        if card:
            append_unique(records(card, 'mcdl'), rec)
        if owner:
            mcdl_channels(owner, row, snapshot.get('mcdl_targets') or [])
    catpan = snapshot.get('catpan', {})
    shares = {str(s['id']): s for s in catpan.get('shares', [])}
    for doc in out.values():
        for card in doc.get('versions', []):
            for off in card.get('offers', []):
                if off.get('source') != 'mcdl':
                    continue
                url = off.get('url', '')
                parts = urlsplit(url)
                sid = parts.path.split('/s/', 1)[-1].split('/')[0] if parts.hostname == 'cloud.nyan.run' and '/s/' in parts.path else ''
                share = shares.get(sid, {})
                children = catpan.get('trees', {}).get(sid, [])
                directory = (parts.hostname or '').endswith('sharepoint.com') and '/:f:/' in parts.path
                directory = directory or share.get('source_type') == 1 or (share.get('source_type') is None and
                    any(f.get('type') == 0 and '/' in f.get('path', '').strip('/') for f in children))
                if not directory:
                    continue
                md = off.setdefault('metadata', {})
                if off.get('scope') == 'file':
                    md.setdefault('original_file_claim', {k: deepcopy(off.get(k)) for k in ('scope', 'kind', 'size', 'arch')})
                md['scope_evidence'] = 'sharepoint_folder_path' if '/:f:/' in parts.path else 'catpan_public_metadata'
                if share:
                    md['shareinfo'] = deepcopy(share)
                parent = parse_qs(parts.query).get('path', [''])[0].rstrip('/')
                if children:
                    md['child_files'] = deepcopy([f for f in children if f.get('type') == 0 and
                                                 (not parent or f.get('path', '').startswith(parent + '/'))])
                off.update(scope='directory', kind='directory', size=None)
                report['scope_repairs'] += 1
    android = out.get('android')
    if android is not None:
        by_url = {}
        for card in android.get('versions', []):
            for off in card.get('offers', []):
                if off.get('source') == 'mcpelife':
                    by_url.setdefault(off.get('url'), []).append(card)
        for page in snapshot.get('mcpelife', []):
            rec = deepcopy(page)
            rec.setdefault('raw_name', page.get('version', ''))
            rec['download_status'] = 'upstream_apk_links_unverified' if page.get('apk_urls') else 'no_android_apk'
            rec['version_verification'] = 'not_package_verified'
            conflict = page.get('version') == '0.1.0' and any('/0-1-1/' in u for u in page.get('apk_urls', []))
            if conflict:
                rec['version_verification'] = 'source_conflict_unverified'
                rec['conflict'] = '0.1.0 source page points to 0.1.1 filename; bytes/version not verified'
            append_unique(android.setdefault('source_records', {}).setdefault('mcpelife', []), rec)
            targets = {}
            for url in page.get('apk_urls', []):
                for card in by_url.get(url, []):
                    targets.setdefault(id(card), (card, []))[1].append(url)
            for card, urls in targets.values():
                linked = {**rec, 'association': 'same_known_url', 'matched_urls': sorted(set(urls))}
                append_unique(records(card, 'mcpelife'), linked)
                if conflict:
                    for off in card['offers']:
                        if off.get('source') == 'mcpelife' and off.get('url') in urls:
                            append_unique(off.setdefault('metadata', {}).setdefault('source_conflicts', []),
                                          {'page': page['page'], 'raw_name': rec['raw_name'], 'status': rec['version_verification']})
            report['mcpelife_records'] += 1
    return out, report
