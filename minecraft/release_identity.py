"""Read-only release presentation. No token normalization or artifact equality claim.

The version pool remains authoritative for all original identities and historical URLs.
Only explicit, platform-local verified relations may alter the listing presentation.
"""
from copy import deepcopy
import hashlib
import json


def _ordinary(version):
    meta = version.get('meta') or {}
    static = meta.get('mcarc_static') or {}
    records = static.get('source_records') or []
    variants = {static.get('variant', 'ordinary')} | {r.get('variant', 'ordinary') for r in records}
    rel = ((meta.get('wiki_repair') or {}).get('evidence') or {}).get('source_relationship') or {}
    editions = {version.get('edition'), meta.get('edition')} | {r.get('edition') for r in records}
    return variants <= {'ordinary', '', None} and editions <= {'pocket','bedrock','',None} and all(
        r.get('branch') == 'main' for a in rel.get('artifacts', []) for r in a.get('rows', []))


class ReleaseView:
    def __init__(self, platform, versions, mapping):
        self.platform = platform
        self.by_name = {v['v']: v for v in versions}
        self.groups = {}
        for group in mapping.get('groups', []):
            if (group.get('platform') != platform or
                    group.get('status') != 'verified_same_release'):
                continue
            members = [self.by_name.get(n) for n in group['members']]
            if (platform == 'java' or not all(members) or
                    not group.get('evidence') or any(not _ordinary(v) for v in members) or
                    any(v.get('device') != platform or v.get('channel') not in ('release','beta','preview')
                        for v in members) or len({v.get('channel') for v in members}) != 1):
                continue
            fingerprints = group.get('source_metadata_sha256') or {}
            if any(name not in self.by_name or hashlib.sha256(json.dumps(
                    (self.by_name[name].get('meta') or {}).get('mcarc_static'),
                    sort_keys=True, ensure_ascii=False).encode()).hexdigest() != digest
                   for name, digest in fingerprints.items()):
                continue
            for name in group['members']:
                self.groups[name] = group

    def detail(self, version):
        group = self.groups.get(version['v'])
        if not group:
            return version
        out = deepcopy(version)
        members = [self.by_name[n] for n in group['members'] if n in self.by_name]
        out['offers'] = [deepcopy(o) for v in members for o in v.get('offers', [])]
        out['sources'] = sorted({s for v in members for s in v.get('sources', [])})
        out['providers'] = sorted({o.get('provider') or '' for o in out['offers']})
        out['offer_count'] = len(out['offers'])
        meta = out.setdefault('meta', {})
        meta['display_name'] = group['display_name']
        meta['release_identity'] = deepcopy(group)
        # Only explicit, platform-specific Wiki entries opt in to fixing a source's
        # misleading wiki/date presentation. Preserve every raw version and offer.
        verified = [e for proof in group.get('evidence', []) for e in proof.get('entries', [])
                    if e.get('presentation_verified') and e.get('platform') == self.platform
                    and e.get('role') in ('release_name', 'development_name') and e.get('key') == group['display_name']]
        if verified:
            entry = verified[0]
            if entry.get('url'):
                meta['wiki_page'] = entry['url']
            repair = meta.setdefault('wiki_repair', {})
            repair.setdefault('original', {'released': version.get('released'), 'wiki': (version.get('meta') or {}).get('wiki')})
            repair['evidence'] = deepcopy(entry)
            repair['evidence']['source_rawVersion'] = entry.get('rawVersion', entry.get('raw'))
            repair['evidence']['rawVersion'] = version['v']
            if entry.get('date'):
                out['released'] = entry['date']
        meta['release_members'] = [deepcopy({k: value for k, value in member.items()
            if k not in ('catalog_view', 'catalog_detail_reference')}) for member in members]
        meta['release_offer_owners'] = [v['v'] for v in members for _ in v.get('offers', [])]
        # A previous placeholder becomes a real download page only when the union has offers.
        if out['offers']:
            meta.pop('wiki_only', None)
        return out

    def listings(self, versions):
        out, seen = [], set()
        present = {v['v'] for v in versions}
        for version in versions:
            group = self.groups.get(version['v'])
            if not group:
                out.append(version)
                continue
            if group['id'] in seen:
                continue
            seen.add(group['id'])
            representative = group['representative']
            if representative not in present:
                representative = version['v']
            out.append(self.detail(self.by_name[representative]))
        return out


def identity_note(version):
    group = (version.get('meta') or {}).get('release_identity')
    if not group:
        return ''
    names = '、'.join(f'`{name}`' for name in group['members'])
    internals = '、'.join(f'`{name}`' for name in group.get('internals', []))
    text = (f"**同次发布**：`{group['display_name']}`；来源原版本号：{names}。"
            '下载来源合并展示，原条目与历史链接保留；不同来源或内部构建不代表安装包字节一致。')
    if internals:
        text += f' 平台内部编号：{internals}。'
    return text
