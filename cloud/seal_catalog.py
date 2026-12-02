"""Seal a fully audited three-site candidate. No network or publisher writes."""
from pathlib import Path
import argparse,gzip,json,os,re,shutil,sys,tarfile,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.catalog_contract import REQUIRED_AUDITS,require_audits,require_transaction,sha
from minecraft.catalog.compile import digest
from minecraft.catalog.store import CatalogStore,clear_read_cache


def file_map(root):
    root=Path(root);paths=sorted(root.rglob('*'))
    if not root.is_dir() or any(p.is_symlink() for p in paths):
        raise ValueError('Fresh non-symlink candidate tree required')
    return {p.relative_to(root).as_posix():sha(p) for p in paths if p.is_file()}


def pack(path,members):
    with Path(path).open('wb') as raw,gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=1) as zipped,tarfile.open(fileobj=zipped,mode='w|') as archive:
        for name,file in sorted(members.items()):
            file=Path(file)
            if file.is_symlink() or not file.is_file():raise ValueError('Unsafe archive source')
            item=tarfile.TarInfo(name);item.size=file.stat().st_size;item.mode=0o644
            with file.open('rb') as stream:archive.addfile(item,stream)


def seal(root,catalog,*,commit,run_id,base):
    root=Path(root);build=root/'build';catalog=Path(catalog)
    if not all(re.fullmatch(r'[0-9a-f]{40}',value or '') for value in (commit,base)) or not str(run_id).isdigit():
        raise ValueError('Exact producer, run and publication base required')
    store=CatalogStore(catalog);revision=store.revision
    maps={name:file_map(build/'full/projected'/name) for name in ('mc','game','svdl')}
    if any('index.html' not in files for files in maps.values()):raise ValueError('Incomplete site')
    audits=require_audits(build,revision)
    for name in REQUIRED_AUDITS:
        if json.loads((build/name).read_text()).get('sites_sha256')!=digest(maps):
            raise ValueError('Audits do not cover the final candidate: '+name)
    if store.manifest.get('schema_version')==2:
        # The sharded reader proves every declared part and the manifest chain
        # without materializing a platform or payload document.
        store.verify_all()
    else:
        for name in store.manifest['platforms']:store.platform(name,detached=False)
        for name in store.manifest.get('payloads',{}):store.payload(name)
    clear_read_cache()
    if not (build/'source-state.tar.gz').is_file():raise ValueError('Sealed source transaction missing')
    # Validate the complete new transaction in a private staging directory first.
    with tempfile.TemporaryDirectory(prefix='.catalog-seal-',dir=build) as folder:
        stage=Path(folder)
        os.link(build/'source-state.tar.gz',stage/'source-state.tar.gz')
        for name in REQUIRED_AUDITS:shutil.copyfile(build/name,stage/name)
        shutil.copyfile(catalog/'manifest.json',stage/'catalog-manifest.json')
        pack(stage/'catalog-state.tar.gz',{name:catalog/name for name in file_map(catalog)})
        pack(stage/'live.tar.gz',{name:build/'full/projected/mc'/name for name in maps['mc']})
        pack(stage/'auxiliary.tar.gz',{site+'/'+name:build/'full/projected'/site/name
             for site in ('game','svdl') for name in maps[site]})
        manifest={'catalog_revision':revision,'sites':maps,'files':len(maps['mc']),
                  'files_sha256':maps['mc'],'archive_sha256':sha(stage/'live.tar.gz'),
                  'archive_bytes':(stage/'live.tar.gz').stat().st_size}
        transaction={'contract_version':2,'success':True,'phase':'audited-catalog-not-published',
            'commit':commit,'run_id':str(run_id),'base_publication':base,'catalog_revision':revision,
            'sites':maps,'files':len(maps['mc']),'source_state_sha256':sha(stage/'source-state.tar.gz'),
            'catalog_state_sha256':sha(stage/'catalog-state.tar.gz'),
            'publication_sha256':manifest['archive_sha256'],'auxiliary_sha256':sha(stage/'auxiliary.tar.gz')}
        verification={'success':True,'catalog_revision':revision,'audits':audits}
        for name,value in (('manifest.json',manifest),('transaction.json',transaction),('verification.json',verification)):
            (stage/name).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
        require_transaction(stage)
        if maps!={name:file_map(build/'full/projected'/name) for name in maps}:
            raise ValueError('Candidate changed while sealing')
        for name in ('catalog-state.tar.gz','catalog-manifest.json','live.tar.gz','auxiliary.tar.gz',
                     'manifest.json','verification.json','transaction.json'):
            os.replace(stage/name,build/name)
    return transaction


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path,required=True)
    parser.add_argument('--base',required=True)
    args=parser.parse_args()
    result=seal(ROOT,args.catalog,commit=os.environ['GITHUB_SHA'],run_id=os.environ['GITHUB_RUN_ID'],base=args.base)
    print('CATALOG_TRANSACTION_SEALED',result['catalog_revision'],result['publication_sha256'],flush=True)
