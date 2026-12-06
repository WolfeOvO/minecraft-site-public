"""Prepare reviewed static output with the existing mandatory edge worker."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

CONTROL = {'_worker.js', '_routes.json', '_headers', '.git'}


def prepare(source, output, worker):
    source, output, worker = Path(source), Path(output), Path(worker)
    if output.exists() or source == output or output.is_relative_to(source):
        raise ValueError('Fresh separate publication output required')
    files = [p for p in source.rglob('*') if p.is_file()]
    if any(p.relative_to(source).parts[0] in CONTROL or p.is_symlink() for p in files):
        raise ValueError('Untrusted output contains edge controls or symlinks')
    shutil.copytree(source, output)
    (output / '_worker.js').write_bytes(worker.read_bytes())
    (output / '_routes.json').write_text(json.dumps({'version': 1, 'include': ['/*'], 'exclude': []}))
    (output / '_headers').write_text('/*\n  Cache-Control: private, no-store, max-age=0, no-transform\n  X-Robots-Tag: noindex, nofollow\n')
    return {'static_files': len(files), 'worker_sha256': hashlib.sha256(worker.read_bytes()).hexdigest(),
            'files_sha256': {p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in output.rglob('*') if p.is_file()}}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    result = prepare(a.source, a.output, Path(__file__).parent / 'edge/worker.mjs')
    print(json.dumps({k:v for k,v in result.items() if k != 'files_sha256'}))
