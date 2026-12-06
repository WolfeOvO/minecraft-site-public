"""Reseal a verified producer plus separately pinned public dependencies.

No rendering happens here. derived_from retains the original producer identity;
this run owns only the explicitly recorded bundling and its new file manifest.
"""
from pathlib import Path
import hashlib
import json
import os
import sys
import tarfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cloud.catalog_contract import require_transaction


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def seal(root, commit, run_id, inputs):
    build = Path(root)/'build'
    original = require_transaction(build)
    verification = json.loads((build/'verification.json').read_text())
    if not original.get('success') or not verification.get('success'):
        raise ValueError('Successful exact producer required')
    if sha(build/'source-state.tar.gz') != original['source_state_sha256']:
        raise ValueError('Bundling cannot change sealed producer source state')
    for name,expected in original['sites'].items():
        site=build/'full/projected'/name;paths=sorted(site.rglob('*'))
        if any(p.is_symlink() for p in paths):raise ValueError('Symlink in bundled publication')
        actual={p.relative_to(site).as_posix():sha(p) for p in paths if p.is_file()}
        if actual!=expected:
            raise ValueError('Changed output requires new complete audits, not rebundling: '+name)
    # Provenance may change; already audited bytes and their archives may not.
    transaction = {**original,'phase':'cloud-bundled-not-deployment-verified',
                   'run_id':str(run_id),'commit':commit,'derived_from':original,'bundle_inputs':inputs}
    (build/'transaction.json').write_text(json.dumps(transaction,ensure_ascii=False,indent=2))
    verification['bundling'] = {'commit':commit,'run_id':str(run_id),'inputs':inputs,'producer_preserved':True}

    (build/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2))
    require_transaction(build)
    return transaction


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs',type=Path,required=True)
    args=parser.parse_args()
    result=seal(Path(__file__).resolve().parents[1],os.environ['GITHUB_SHA'],os.environ['GITHUB_RUN_ID'],json.loads(args.inputs.read_text()))
    # A derived artifact belongs to this run, not to the original renderer.
    with Path(os.environ['GITHUB_ENV']).open('a') as stream:
        stream.write('PRODUCER_COMMIT='+result['commit']+'\n')
        stream.write('PRODUCER_RUN='+result['run_id']+'\n')
    print('BUNDLED_TRANSACTION_SEALED',result['files'],result['publication_sha256'])
