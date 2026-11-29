"""Export only hash-sealed GitHub output; no server snapshot/network dependency.

Cloudflare checks out pages-release. The publication receipt covers every static
byte. The mandatory fail-closed app and authenticated anchor are compiled from
versioned code; credentials are Cloudflare secret bindings only.
"""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud.publish import prepare


def verify(root):
    root = Path(root)
    receipt = json.loads((root / 'publication.json').read_text())
    if receipt.get('schema') != 1 or not isinstance(receipt.get('sites', {}).get('mc'), dict):
        raise ValueError('Missing sealed MC publication')
    source = root / 'sites/mc'
    paths = list(source.rglob('*'))
    if any(p.is_symlink() for p in paths):
        raise ValueError('Symlink in static publication')
    actual = {p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in paths if p.is_file()}
    if not actual or actual != receipt['sites']['mc']:
        raise ValueError('GitHub publication file manifest differs')
    return receipt


def main():
    receipt = verify(ROOT)
    result = prepare(ROOT / 'sites/mc', ROOT / 'public', ROOT / 'cloud/edge/worker.mjs')
    print('EXACT_GITHUB_PUBLICATION', receipt.get('source_commit'), result['static_files'])


if __name__ == '__main__':
    main()
