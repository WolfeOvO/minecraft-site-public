"""Fail publication when an expected audited source channel is not displayed."""
from collections import Counter
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def require_complete(result):
    counts = Counter(row['status'] for row in result['rows'])
    if not counts or set(counts) != {'displayed'}:
        raise ValueError('Source channel publication contract failed: ' + repr(dict(counts)))
    if any(row.get('missing_catalog_targets') for row in result.get('upstream', [])):
        raise ValueError('Resolved upstream source targets missing from catalog')
    return dict(counts)


def check(data, site, output):
    from scripts.verify_source_channels import audit
    data, site, output = Path(data), Path(site), Path(output)
    def progress(device, pages, rows):
        print('CHANNEL_GATE_PROGRESS', device, pages, flush=True)
    redirect_path = data.parent / 'cache/mcdl_redirects.json'
    redirects = json.loads(redirect_path.read_text()) if redirect_path.is_file() else {}
    result = audit(data, site, redirects=redirects,
                   devices=('java','android','ios','windows','edu_uwp','edu_win32'), progress=progress)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(',',':')))
    counts = require_complete(result)
    print('CHANNEL_GATE_VERIFIED', json.dumps(counts), flush=True)
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--site', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    check(args.data, args.site, args.output)
