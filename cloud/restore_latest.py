"""Restore a complete durable Release, not an expiring Actions artifact."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.select_state import select,REQUIRED_ASSETS
from cloud.restore_transaction import restore


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':
        raise RuntimeError('Fresh hosted runner required')
    repo=os.environ['GITHUB_REPOSITORY']
    selected=select()
    release=json.loads(subprocess.check_output(['gh','api','repos/'+repo+'/releases/tags/'+selected['state_tag']],text=True))
    assets={a['name']:a for a in release['assets']}
    build=ROOT/'build';build.mkdir(exist_ok=True)
    for name in (*REQUIRED_ASSETS,'ready.json'):
        if name not in assets:
            raise ValueError('Incomplete durable transaction')
        subprocess.run(['gh','release','download',release['tag_name'],'--repo',repo,'--pattern',name,'--dir',str(build)],check=True)
        with (build/name).open('rb') as stream:
            actual=hashlib.file_digest(stream,'sha256').hexdigest()
        if assets[name].get('digest')!='sha256:'+actual:
            raise ValueError('Release asset differs from its immutable digest: '+name)
    transaction=json.loads((build/'transaction.json').read_text())
    ready=json.loads((build/'ready.json').read_text())
    if (ready!=selected['ready'] or ready['commit']!=transaction['commit']
            or str(ready['run_id'])!=str(transaction['run_id'])
            or ready['catalog_revision']!=transaction['catalog_revision']):
        raise ValueError('Ready receipt differs from the exact producer transaction')
    producer=json.loads(subprocess.check_output(['gh','api','repos/'+repo+'/actions/runs/'+str(transaction['run_id'])],text=True))
    if (producer['path'] not in {'.github/workflows/full-cloud-chain.yml','.github/workflows/refresh-embedded.yml'}
            or producer['head_repository']['full_name']!=repo):
        raise ValueError('Untrusted producer workflow or repository')
    restore(ROOT,producer)
    with Path(os.environ['GITHUB_ENV']).open('a') as stream:
        stream.write('PRODUCER_COMMIT='+transaction['commit']+'\n')
        stream.write('PRODUCER_RUN='+str(transaction['run_id'])+'\n')
        stream.write('AUXILIARY_SHA='+transaction.get('auxiliary_sha256','')+'\n')
    print('DURABLE_TRANSACTION_RESTORED',release['tag_name'],transaction['commit'],flush=True)


if __name__=='__main__':main()
