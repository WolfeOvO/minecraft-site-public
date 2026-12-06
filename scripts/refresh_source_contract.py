"""Compile directory links from public GitHub-managed metadata inputs."""
from collections import Counter
from pathlib import Path
import argparse
import json
import os
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from minecraft.directory_links import compile_links, digest

DEVICES = ('java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32')


def compile_contract(data):
    data = Path(data)
    metadata = json.loads((data / 'download_file_metadata.json').read_text())['entries']
    entries = json.loads((data / 'release_identity_entries.json').read_text())
    platforms = {}
    for device in DEVICES:
        document = json.loads((data / (device + '.json')).read_text())
        compiled = compile_links(device, document, metadata, entries)
        compiled['counts'] = dict(Counter(x['status'] for x in compiled['observations']))
        platforms[device] = compiled
    return {'schema': 1, 'platforms': platforms,
            'semantic_sha256': digest({k: v['semantic_sha256'] for k, v in platforms.items()})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--fingerprint', action='store_true')
    args = parser.parse_args()
    result = compile_contract(args.data)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        info = args.output.stat() if args.output.exists() else args.output.parent.stat()
        fd, name = tempfile.mkstemp(prefix='.' + args.output.name + '.', dir=args.output.parent)
        try:
            with os.fdopen(fd, 'w') as stream:
                os.fchmod(stream.fileno(), 0o640)
                if os.geteuid() == 0:
                    os.fchown(stream.fileno(), info.st_uid, info.st_gid)
                json.dump(result, stream, ensure_ascii=False, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, args.output)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    print(result['semantic_sha256'] if args.fingerprint else json.dumps({
        'semantic_sha256': result['semantic_sha256'],
        'platforms': {k: {'bindings': len(v['bindings']), 'counts': v['counts']}
                      for k, v in result['platforms'].items()}}, ensure_ascii=False))


if __name__ == '__main__':
    main()
