"""Retain upstream-declared Stardew file metadata without inventing downloads.

apply is pure: docs is a {device: document} mapping. No network or disk writes.
Metadata is package-level provenance, NOT a claim that a share is a single file.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re


def collect(cache_root):
    """Read the production sync cache, retaining raw JSONC and parsed snapshot.

    Call after sync has refreshed cache_root/stardew/versions.json. Never fetches
    or writes outside cache_root; callers own cache refresh/authentication.
    """
    root = Path(cache_root) / 'stardew'
    raw = (root / 'versions.json').read_bytes()
    # Match strings first so https:// and comment-like filenames survive intact.
    tokens = r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/'
    clean = re.sub(tokens, lambda m: m[0] if m[0].startswith('"') else ' ', raw.decode('utf-8-sig'))
    records = json.loads(clean)
    if not isinstance(records, list):
        raise ValueError('Stardew cache must contain a list of records')
    snapshot = {'schema': 1, 'source_url': SOURCE_URL,
                'raw_sha256': hashlib.sha256(raw).hexdigest(), 'records': records}
    (root / 'source-repair.raw.jsonc').write_bytes(raw)
    (root / 'source-repair.snapshot.json').write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return snapshot

PACKAGES = ('originalPackage', 'repackedPackage')
SOURCE_URL = 'https://data.stardewvalley.spectrollay.com/repository/database/versions.json'


def apply(docs, snapshot):
    result = deepcopy(docs)
    records = {row['version']: row for row in snapshot['records']}
    files = versions = 0
    shares = set()
    missing = []
    for version in result.get('stardew', {}).get('versions', []):
        upstream = records.get(version['v'])
        if upstream is None:
            missing.append(version['v'])
            continue
        packages = {key: deepcopy(upstream[key]) for key in PACKAGES if key in upstream}
        version.setdefault('source_meta', {})['stardew'] = {
            'version': upstream['version'],
            'source_url': snapshot.get('source_url', SOURCE_URL),
            'verification': 'upstream-declared; file bytes and share contents not verified',
            'packages': packages,
        }
        files += sum(len(p.get('files', [])) for p in packages.values())
        shares.update(o['url'] for o in version.get('offers', []) if o.get('source') == 'stardew')
        versions += 1
    return result, {'versions_matched': versions, 'files_retained': files,
                    'share_urls': len(shares), 'missing_versions': missing,
                    'offers_unchanged': True, 'invented_file_urls': 0}
