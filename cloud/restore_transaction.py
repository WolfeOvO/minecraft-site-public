"""Restore an exact successful producer artifact without regenerating bytes."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud.runtime import unpack
from cloud.catalog_contract import require_transaction


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def restore(root, producer):
    root = Path(root)
    build = root / 'build'
    tx = require_transaction(build)
    manifest = json.loads((build / 'manifest.json').read_text())
    verification = json.loads((build / 'verification.json').read_text())
    if (producer.get('conclusion') != 'success' or not tx.get('success')
            or not verification.get('success') or tx.get('commit') != producer.get('head_sha')
            or str(tx.get('run_id')) != str(producer.get('id'))):
        raise ValueError('Artifact is not bound to the successful producer')
    if (digest(build / 'live.tar.gz') != tx['publication_sha256']
            or digest(build / 'live.tar.gz') != manifest['archive_sha256']
            or digest(build / 'source-state.tar.gz') != tx['source_state_sha256']):
        raise ValueError('Sealed archive digest mismatch')
    if tx.get('auxiliary_sha256') and digest(build/'auxiliary.tar.gz') != tx['auxiliary_sha256']:
        raise ValueError('Sealed sibling archive digest mismatch')
    projected=build/'full/projected'
    destination = projected/'mc'
    if projected.exists():
        raise ValueError('Fresh transaction destination required')
    unpack(build / 'live.tar.gz', destination)
    siblings=build/'restored-siblings'
    unpack(build/'auxiliary.tar.gz',siblings)
    for name in ('game','svdl'):
        (siblings/name).rename(projected/name)
    unpack(build/'catalog-state.tar.gz',build/'restored-catalog')
    actual = {p.relative_to(destination).as_posix(): digest(p)
              for p in destination.rglob('*') if p.is_file()}
    if actual != manifest['files_sha256'] or len(actual) != tx['files']:
        raise ValueError('Restored file manifest differs from the producer')
    for name,expected in tx['sites'].items():
        actual={p.relative_to(projected/name).as_posix():digest(p)
                for p in (projected/name).rglob('*') if p.is_file()}
        if actual!=expected:raise ValueError('Restored sibling differs from sealed producer')
    return tx


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--producer', type=Path, required=True)
    args = parser.parse_args()
    transaction = restore(ROOT, json.loads(args.producer.read_text()))
    with Path(os.environ['GITHUB_ENV']).open('a') as stream:
        stream.write('PRODUCER_COMMIT=' + transaction['commit'] + '\n')
        stream.write('PRODUCER_RUN=' + transaction['run_id'] + '\n')
    print('RESTORED_EXACT_TRANSACTION', transaction['run_id'], transaction['commit'], transaction['files'])
