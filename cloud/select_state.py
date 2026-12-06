"""Select a complete immutable state from this repository, never cache defaults."""
import json
import os
import subprocess
import re,hashlib
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cloud.catalog_contract import REQUIRED_AUDITS

REQUIRED_ASSETS=('source-state.tar.gz','live.tar.gz','auxiliary.tar.gz','manifest.json',
                 'transaction.json','verification.json','catalog-state.tar.gz','catalog-manifest.json',
                 *REQUIRED_AUDITS)


def select():
    repo = os.environ['GITHUB_REPOSITORY']
    pages=json.loads(subprocess.check_output(['gh','api','--paginate','--slurp',
                     f'repos/{repo}/releases?per_page=100'],text=True))
    rows=[row for page in pages for row in page]
    def ready(row):
        asset=next(a for a in row['assets'] if a['name']=='ready.json')
        body=subprocess.check_output(['gh','api',f'repos/{repo}/releases/assets/{asset["id"]}',
                                     '-H','Accept: application/octet-stream'])
        if asset['digest']!='sha256:'+hashlib.sha256(body).hexdigest():
            raise ValueError('Ready receipt differs from immutable asset')
        return json.loads(body)
    selected=select_rows(rows,ready)
    row=next(row for row in rows if row['tag_name']==selected['state_tag'])
    asset=next(a for a in row['assets'] if a['name']=='transaction.json')
    body=subprocess.check_output(['gh','api',f'repos/{repo}/releases/assets/{asset["id"]}',
                                 '-H','Accept: application/octet-stream'])
    if asset['digest']!='sha256:'+hashlib.sha256(body).hexdigest():
        raise ValueError('Producer transaction differs from its immutable digest')
    verify_producer(selected['ready'],json.loads(body))
    return selected


def verify_producer(ready,transaction):
    if (transaction.get('contract_version')!=2 or transaction.get('success') is not True
            or any(transaction.get(name)!=ready.get(name) for name in ('commit','run_id','catalog_revision'))):
        raise ValueError('Ready receipt belongs to another producer transaction')
    fields={'source_state_sha256':'source-state.tar.gz','publication_sha256':'live.tar.gz',
            'catalog_state_sha256':'catalog-state.tar.gz','auxiliary_sha256':'auxiliary.tar.gz'}
    if any(transaction.get(field)!=ready['assets'].get(name) for field,name in fields.items()):
        raise ValueError('Ready producer archive identities differ')
    return transaction


def select_rows(rows,load_ready=None):
    valid = []
    for row in rows:
        if not row['tag_name'].startswith('public-state-') or row.get('draft'):
            continue
        assets = {a['name']:a for a in row['assets']}
        if len(assets)!=len(row['assets']):raise ValueError('Duplicate release asset name')
        if all(n in assets and assets[n]['state']=='uploaded' and
               re.fullmatch(r'sha256:[0-9a-f]{64}',assets[n].get('digest') or '')
               for n in (*REQUIRED_ASSETS,'ready.json')):
            valid.append((row,assets))
    if valid:
        row,assets=max(valid,key=lambda x:x[0]['published_at'])
        if load_ready is None:raise ValueError('A verified ready receipt is required')
        ready=load_ready(row)
        expected={name:assets[name]['digest'].removeprefix('sha256:') for name in REQUIRED_ASSETS}
        targets=ready.get('targets') or {}
        if (ready.get('contract_version')!=2 or ready.get('success') is not True
                or ready.get('tag')!=row['tag_name'] or ready.get('assets')!=expected
                or not re.fullmatch(r'[0-9a-f]{40}',ready.get('commit') or '')
                or not str(ready.get('run_id') or '').isdigit()
                or not re.fullmatch(r'[0-9a-f]{40}',ready.get('publication_commit') or '')
                or not re.fullmatch(r'[0-9a-f]{64}',ready.get('catalog_revision') or '')
                or set(targets)!={'pages','relay'}
                or any(targets[name].get('success') is not True or
                       targets[name].get('publication_commit')!=ready.get('publication_commit')
                       for name in ('pages','relay'))):
            raise ValueError('Incomplete or foreign ready catalog release')
        return {'state_tag':row['tag_name'],'state_sha256':assets['source-state.tar.gz']['digest'].removeprefix('sha256:'),
                'previous_tag':row['tag_name'],'previous_sha256':assets['live.tar.gz']['digest'].removeprefix('sha256:'),
                'auxiliary_sha256':expected['auxiliary.tar.gz'],'catalog_revision':ready['catalog_revision'],
                'ready':ready}
    raise ValueError('No complete ready catalog-v2 release; explicit migration is required')


if __name__ == '__main__':
    row=select()
    mode=os.environ.get('REFRESH_MODE') or ('full' if os.environ.get('SOURCE_SCHEDULE')=='0 1 * * *' else 'hot')
    values={'STATE_TAG':row['state_tag'],'STATE_SHA':row['state_sha256'],'PREVIOUS_TAG':row['previous_tag'],'PREVIOUS_SHA':row['previous_sha256'],'AUXILIARY_SHA':row.get('auxiliary_sha256',''),'REFRESH_MODE':mode}
    with Path(os.environ['GITHUB_ENV']).open('a') as f:
        for k,v in values.items():f.write(k+'='+v+'\n')
    print('COMPLETE_IMMUTABLE_STATE',row['state_tag'],mode)
