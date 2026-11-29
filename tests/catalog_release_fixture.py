"""Small, real sealed artifacts for publication-boundary tests."""
from pathlib import Path
import hashlib,json,tarfile,io
from minecraft.catalog.compile import compile_document,digest
from minecraft.catalog.store import write_snapshot
from cloud.catalog_contract import REQUIRED_AUDITS


def write_json(path,value):
    Path(path).write_text(json.dumps(value,sort_keys=True))


def fixture(root):
    root=Path(root);build=root/'build';build.mkdir(parents=True,exist_ok=True)
    catalog=build/'canonical'
    document=compile_document({'device':'ios','versions':[{'v':'1.0','offers':[
        {'source':'known','url':'https://example.test/a.ipa'}]}]}, {'known':{'label':'Known'}})
    manifest=write_snapshot(catalog,{'ios':document})
    (build/'catalog-manifest.json').write_bytes((catalog/'manifest.json').read_bytes())
    with tarfile.open(build/'catalog-state.tar.gz','w:gz') as archive:
        for path in sorted(catalog.rglob('*')):
            if path.is_file():archive.add(path,arcname=path.relative_to(catalog).as_posix(),recursive=False)
    (build/'source-state.tar.gz').write_bytes(b'sealed source state')
    maps={}
    for name in ('mc','game','svdl'):
        site=build/'full/projected'/name;site.mkdir(parents=True)
        body=b'real' if name=='mc' else name.encode()
        (site/'index.html').write_bytes(body)
        maps[name]={'index.html':hashlib.sha256(body).hexdigest()}
    with tarfile.open(build/'live.tar.gz','w:gz') as archive:
        archive.add(build/'full/projected/mc/index.html',arcname='index.html',recursive=False)
    with tarfile.open(build/'auxiliary.tar.gz','w:gz') as archive:
        for name in ('game','svdl'):
            archive.add(build/'full/projected'/name/'index.html',arcname=name+'/index.html',recursive=False)
    sha=lambda name:hashlib.sha256((build/name).read_bytes()).hexdigest()
    revision=manifest['revision'];audits={}
    for name in REQUIRED_AUDITS:
        write_json(build/name,{'success':True,'revision':revision,'sites_sha256':digest(maps)})
        audits[name]={'sha256':sha(name)}
    write_json(build/'verification.json',{'success':True,'catalog_revision':revision,'audits':audits})
    tx={'contract_version':2,'success':True,'commit':'a'*40,'run_id':'123',
        'base_publication':'b'*40,'catalog_revision':revision,'sites':maps,'files':1,
        'catalog_state_sha256':sha('catalog-state.tar.gz'),
        'source_state_sha256':sha('source-state.tar.gz'),'publication_sha256':sha('live.tar.gz'),
        'auxiliary_sha256':sha('auxiliary.tar.gz')}
    write_json(build/'transaction.json',tx)
    write_json(build/'manifest.json',{'archive_sha256':tx['publication_sha256'],
        'catalog_revision':revision,'sites':maps,'files_sha256':maps['mc'],'files':1})
    return root,tx
