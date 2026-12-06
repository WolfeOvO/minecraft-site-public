"""Stage and install an audited server candidate, without GitHub serving writes."""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def file_map(root):
    from cloud.seal_catalog import file_map as sealed_map
    return sealed_map(root)


def compare_routes(previous, candidate):
    missing = {site: sorted(path for path in files if path.endswith('.html')
                            and path not in candidate.get(site, {}))
               for site, files in previous.items()}
    return {'success': not any(missing.values()), 'missing_html': missing,
            'files': {site: {'previous': len(previous.get(site, {})), 'candidate': len(files)}
                      for site, files in candidate.items()}}


def verify_candidate(candidate):
    candidate = Path(candidate)
    if candidate.is_symlink():
        raise ValueError('Candidate root cannot be a symlink')
    document = json.loads((candidate / 'publication.json').read_text())
    from cloud.catalog_contract import safe_map
    import re
    if (document.get('schema') != 1 or document.get('contract_version') != 2
            or not re.fullmatch(r'[0-9a-f]{40}', document.get('producer_commit') or '')
            or not str(document.get('producer_run') or '').isdigit()
            or not re.fullmatch(r'[0-9a-f]{64}', document.get('catalog_revision') or '')
            or not re.fullmatch(r'[0-9a-f]{40}', document.get('base_publication') or '')
            or not isinstance(document.get('sites'), dict)
            or set(document['sites']) != {'mc', 'game', 'svdl'}):
        raise ValueError('Invalid server publication')
    for site, files in document['sites'].items():
        safe_map(files)
        if 'index.html' not in files or file_map(candidate / 'sites' / site) != files:
            raise ValueError('Candidate file digest or file set differs: ' + site)
    return document


def stage_candidate(build, candidate, previous, *, hardlink=False):
    from cloud.catalog_contract import require_transaction
    build, candidate, previous = Path(build), Path(candidate), Path(previous)
    tx = require_transaction(build)
    maps = {site: file_map(build / 'full/projected' / site) for site in tx['sites']}
    if maps != tx['sites'] or 'download/index.html' not in maps['mc']:
        raise ValueError('Final tree differs from audited transaction or lacks download index')
    before = json.loads(previous.read_text())
    comparison = compare_routes(before['sites'], maps)
    if not comparison['success']:
        raise ValueError('Current production HTML route loss: ' + json.dumps(comparison['missing_html']))
    candidate.mkdir(parents=True, exist_ok=False)
    shutil.copytree(build / 'full/projected', candidate / 'sites',
                    copy_function=os.link if hardlink else shutil.copy2)
    publication = {'schema': 1, 'contract_version': 2, 'producer_commit': tx['commit'],
                   'producer_run': tx['run_id'], 'catalog_revision': tx['catalog_revision'],
                   'base_publication': tx['base_publication'], 'sites': maps,
                   'transaction_sha256': hashlib.sha256((build / 'transaction.json').read_bytes()).hexdigest(),
                   'previous_manifest_sha256': hashlib.sha256(previous.read_bytes()).hexdigest(),
                   'compatibility': comparison, 'phase': 'old-host-built-audited-local-publication'}
    (candidate / 'publication.json').write_text(json.dumps(publication, sort_keys=True, indent=2) + '\n')
    verify_candidate(candidate)
    return publication


def promote_candidate(candidate, publication, *, build=None, previous=None, hardlink=False):
    candidate, publication = Path(candidate).resolve(), Path(publication).resolve()
    document = verify_candidate(candidate)
    if not document.get('compatibility', {}).get('success') or not document.get('transaction_sha256'):
        raise ValueError('Run-bound compatibility and transaction evidence required')
    if build is None or previous is None:
        raise ValueError('Original sealed transaction and previous manifest required')
    from cloud.catalog_contract import require_transaction, sha
    build, previous = Path(build), Path(previous)
    transaction = require_transaction(build)
    if (sha(build / 'transaction.json') != document['transaction_sha256']
            or sha(previous) != document.get('previous_manifest_sha256')
            or transaction['sites'] != document['sites']
            or transaction['commit'] != document['producer_commit']
            or transaction['run_id'] != document.get('producer_run')
            or transaction['base_publication'] != document.get('base_publication')
            or transaction['catalog_revision'] != document.get('catalog_revision')):
        raise ValueError('Candidate is not bound to the original sealed transaction')
    comparison = compare_routes(json.loads(previous.read_text())['sites'], document['sites'])
    if not comparison['success'] or comparison != document['compatibility']:
        raise ValueError('Previous publication compatibility evidence differs')
    if publication in (Path('/'), Path('/data'), Path('/opt')) or publication.is_relative_to(candidate):
        raise ValueError('Unsafe publication root')
    publication.mkdir(parents=True, exist_ok=True)
    with (publication / '.install.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = publication / 'current'
        if not current.is_symlink() or not current.exists():
            raise ValueError('Verified current publication required before promotion')
        current_manifest = current / 'publication.json'
        if sha(current_manifest) != document['previous_manifest_sha256']:
            raise ValueError('Production publication changed since candidate audit')
        current_document = verify_candidate(current.resolve())
        if not compare_routes(current_document['sites'], document['sites'])['success']:
            raise ValueError('Candidate loses routes from current production')
        releases = publication / 'releases'
        releases.mkdir(exist_ok=True)
        digest = hashlib.sha256((candidate / 'publication.json').read_bytes()).hexdigest()
        target = releases / digest
        if target.exists():
            if target.is_symlink() or verify_candidate(target) != document:
                raise ValueError('Immutable release differs')
        else:
            stage = releases / ('.stage-' + digest)
            shutil.copytree(candidate, stage, copy_function=os.link if hardlink else shutil.copy2)
            verify_candidate(stage)
            os.replace(stage, target)
        if current.exists() and not current.is_symlink():
            raise ValueError('Refuse to replace a non-symlink current tree')
        if current.is_symlink():
            previous = publication / ('.previous-' + str(os.getpid()))
            previous.symlink_to(current.resolve())
            os.replace(previous, publication / 'previous')
        temporary = publication / ('.current-' + str(os.getpid()))
        temporary.symlink_to(target)
        os.replace(temporary, current)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['stage', 'promote', 'verify'])
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--build', type=Path)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--publication', type=Path)
    parser.add_argument('--hardlink', action='store_true',
                        help='Same-filesystem immutable staging; never edit a staged input afterwards')
    args = parser.parse_args()
    if args.action == 'stage':
        result = stage_candidate(args.build, args.candidate, args.previous, hardlink=args.hardlink)
    elif args.action == 'promote':
        result = {'target': str(promote_candidate(args.candidate, args.publication,
                                                 build=args.build, previous=args.previous,
                                                 hardlink=args.hardlink))}
    else:
        result = verify_candidate(args.candidate)
    print(json.dumps({k: v for k, v in result.items() if k != 'sites'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
