"""四源定向修复；apply 无 IO，私有 snapshot 不可随 data 公开发布。"""
from copy import deepcopy
from urllib.parse import urlencode, quote, unquote, urlsplit
import re


def norm_version(value):
    parts = str(value).strip().split('.')
    if len(parts) >= 2 and parts[0] == '1' and parts[1].isdigit() and int(parts[1]) >= 22:
        parts = parts[1:]
    return '.'.join(str(int(p)) if p.isdigit() else p for p in parts)


def nullatom_records(directories):
    records = {}
    excluded = []
    for folder, listing in directories.items():
        for item in listing.get('list', []):
            if not item.get('is_file'):
                continue
            name = item['name']
            low = name.lower()
            size = int(item.get('size') or 0)
            if low.endswith(('.pfx', '.pvk')):
                excluded.append({'path': item['path'], 'reason': 'private_key'})
                continue
            role = 'public_certificate' if low.endswith('.cer') else 'installer'
            if role == 'installer' and (not low.endswith(('.apk', '.ipa', '.appx', '.eappx', '.msix', '.msixvc')) or 0 < size < 1000000):
                excluded.append({'path': item['path'], 'reason': 'placeholder_stub' if 0 < size < 1000000 else 'non_install_attachment'})
                continue
            raw = re.sub(r'\.(apk|ipa|appx|eappx|msix|msixvc|cer)$', '', name, flags=re.I)
            raw = re.sub(r'^beta[_\-\s]+', '', raw, flags=re.I)
            raw = re.sub(r'_nomusic$', '', raw, flags=re.I)
            raw = re.sub(r'_(64|32)$', '', raw)
            if '/UWP' in folder:
                m = re.match(r'^1\.(\d+)\.(\d{3,})\.\d+$', raw)
                normalized = norm_version(f'1.{m[1]}.{int(m[2]) // 100}.{int(m[2]) % 100}') if m else norm_version(raw)
            else:
                normalized = norm_version(raw)
            records[unquote(item['path'])] = dict(item, role=role, raw_version=raw, normalized_version=normalized, directory=folder)
    return records, excluded


def spectro_origin(platform, major, branch):
    return 'https://www.spectrollay.com/minecraft_repository/download/bedrock/versions.html?' + urlencode({'version': major, 'platform': platform}) + '#' + quote(branch)


def apply(docs, snapshot):
    out = deepcopy(docs)
    report = {'spectro': {'original_share_directories': 0, 'version_directory_references': 0}}
    groups = snapshot.get('spectro', {}).get('groups', [])
    bindings = []
    for group in groups:
        for major in group.get('major_versions', []):
            for child in major.get('child_versions', []):
                for platform, pdata in child.get('platforms', {}).items():
                    for channel_key, channel in pdata.get('channels', {}).items():
                        if channel.get('name') != 'OneDrive':
                            continue
                        for variant, url in channel.items():
                            if variant == 'name' or not isinstance(url, str) or not url.startswith('http'):
                                continue
                            parsed = urlsplit(url)
                            if (url != url.strip() or any(ord(c) < 32 for c in url)
                                    or parsed.scheme not in ('http', 'https') or not parsed.hostname
                                    or parsed.username or parsed.password):
                                raise ValueError('invalid Spectrollay source URL')
                            bindings.append({'platform': platform, 'major': major['main_version'],
                                             'branch': child['id'], 'channel': channel_key,
                                             'provider': 'OneDrive', 'variant': variant, 'url': url})

    def restore(offer, device, branch=None):
        if offer.get('source') != 'spectro' or not offer.get('provider', '').startswith('OneDrive'):
            return False
        previous = offer.get('source_binding') or {}
        origin = offer.get('upstream_page') or offer.get('url') or ''
        parsed = urlsplit(origin)
        if branch is None:
            branch = previous.get('branch') or unquote(parsed.fragment)
        provider_variant = offer.get('provider', '').partition(' · ')[2]
        variant = previous.get('variant') or provider_variant or offer.get('note')
        matches = [x for x in bindings if x['platform'] == device
                   and (not branch or x['branch'] == branch)
                   and (not variant or x['variant'] == variant)
                   and (x['url'] == offer.get('url')
                        or (branch and x['branch'] == branch and x['variant'] == variant))]
        if len(matches) != 1:
            raise ValueError(f'ambiguous/missing Spectrollay binding: {device}/{branch}/{variant}: {len(matches)}')
        binding = matches[0]
        page = spectro_origin(device, binding['major'], binding['branch'])
        offer.update(url=binding['url'], kind='directory', scope='directory',
                     access='upstream_auth_unknown', public_download=False, upstream_page=page,
                     source_binding=deepcopy(binding),
                     access_label='OneDrive 分享目录 · 访问权限以上游为准',
                     access_evidence={'status': 'not_verified', 'scope': 'sharepoint_acl',
                                      'note': 'Original source-list URL retained; no authentication bypass or public-file claim'},
                     frontend_policy={'status': 'donation_required', 'scope': 'upstream_frontend_only',
                                      'function': 'checkIfDonate', 'page': page,
                                      'source': 'Spectrollay/minecraft_repository/javascript/download_index_version.js'})
        return True

    for device, doc in out.items():
        for branch in doc.get('directories', []):
            for offer in branch.get('offers', []):
                if restore(offer, device, branch['v']):
                    report['spectro']['original_share_directories'] += 1
        for version in doc.get('versions', []):
            for offer in version.get('offers', []):
                if restore(offer, device):
                    report['spectro']['version_directory_references'] += 1
    records, excluded = nullatom_records(snapshot.get('nullatom', {}).get('directories', {}))
    report['nullatom'] = {'matched_files': 0, 'ambiguous': 0, 'identity_gaps_traced': [], 'excluded': excluded, 'public_certificates': 0}
    for doc in out.values():
        known = {norm_version(v['v']) for v in doc.get('versions', [])}
        for version in doc.get('versions', []):
            for key in ['aliases', 'merged_builds']:
                known.update(norm_version(x) for x in version.get('meta', {}).get(key, []) if isinstance(x, str))
        for version in doc.get('versions', []):
            clean = []
            for offer in version.get('offers', []):
                if offer['source'] != 'nullatom':
                    clean.append(offer)
                    continue
                path = unquote(urlsplit(offer['url']).path)
                item = records.get(path)
                if item is None:
                    if any(unquote(e['path']) == path for e in excluded):
                        continue
                    clean.append(offer)
                    continue
                offer['source_metadata'] = deepcopy(item)
                offer['identity'] = {'raw_version': item['raw_version'], 'raw_filename': item['name'],
                                     'normalized_version': item['normalized_version'], 'catalog_version': version['v'],
                                     'relation': 'same_url', 'equivalence_proven': False, 'path': path}
                report['nullatom']['matched_files'] += 1
                if item['role'] == 'public_certificate':
                    report['nullatom']['public_certificates'] += 1
                elif item['normalized_version'] not in known:
                    report['nullatom']['identity_gaps_traced'].append(deepcopy(offer['identity']))
                if '/x64_v8a/' in path:
                    offer['arch'] = ''
                    offer['architecture'] = {'status': 'ambiguous', 'raw_directory': 'x64_v8a',
                                             'raw_filename': item['name'], 'evidence': 'directory and filename only; no binary ABI inspection',
                                             'binary_verified': False, 'claimed_bitness': '64' if '_64' in item['name'] else None}
                    report['nullatom']['ambiguous'] += 1
                clean.append(offer)
            version['offers'] = clean
    ia_files = {f['name']: f for f in snapshot.get('iaarchive', {}).get('metadata', {}).get('files', []) if f.get('name', '').lower().endswith('.apk')}
    report['iaarchive'] = {'dual_hash_files': 0}
    for doc in out.values():
        for version in doc.get('versions', []):
            for offer in version.get('offers', []):
                if offer['source'] != 'iaarchive':
                    continue
                prefix = '/download/minecraft-bedrock-edition/'
                path = unquote(urlsplit(offer['url']).path)
                if not path.startswith(prefix) or urlsplit(offer['url']).hostname != 'archive.org':
                    continue
                file = ia_files.get(path[len(prefix):])
                if file is None:
                    continue
                offer.update(md5=file.get('md5', ''), sha1=file.get('sha1', ''),
                             checksum_type='sha1', checksum=file.get('sha1', ''), size=int(file.get('size') or 0),
                             source_metadata={'item': 'minecraft-bedrock-edition', 'file': deepcopy(file),
                                              'verification': 'upstream_metadata_not_rehashed'})
                if file.get('md5') and file.get('sha1'):
                    report['iaarchive']['dual_hash_files'] += 1
    ipa = snapshot.get('ipaarchive', {})
    if ipa.get('complete') and ipa.get('terminal_confirmed'):
        from collect_archives import validate_ipa
        try:
            validate_ipa(ipa)
            assets = {a['browser_download_url']: (r, a) for r in ipa['releases'] for a in r['assets'] if a.get('name', '').lower().endswith('.ipa')}
        except (RuntimeError, KeyError, TypeError):
            assets = None
    else:
        assets = None
    report['ipaarchive'] = {'status': 'kept_old_incomplete_snapshot' if assets is None else 'complete', 'assets': 0}
    if assets is not None:
        for doc in out.values():
            for version in doc.get('versions', []):
                for offer in version.get('offers', []):
                    if offer['source'] == 'ipaarchive' and offer['url'] in assets:
                        release, asset = assets[offer['url']]
                        offer.update(size=asset.get('size'), note='GitHub 发布资产（包体来源未经核验）',
                                     source_metadata={'release_id': release['id'], 'tag': release.get('tag_name'),
                                                      'release': deepcopy({k: v for k, v in release.items() if k != 'assets'}),
                                                      'asset': deepcopy(asset)})
                        report['ipaarchive']['assets'] += 1
    return out, report
