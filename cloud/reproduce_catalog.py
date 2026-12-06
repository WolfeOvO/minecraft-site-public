"""Two independent clean hosted builds must produce identical business bytes."""
from pathlib import Path
import argparse,json,os,shutil,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.seal_catalog import file_map
from minecraft.catalog.compile import digest
from minecraft.catalog.store import CatalogStore


def _remove_worktree(path):
    """Remove a failed/finished checkout without leaving a large residue."""
    shutil.rmtree(path, ignore_errors=True)


def _fresh_directory(path):
    """Refuse stale output instead of mixing it into a new reproducibility run."""
    if path.exists():
        raise ValueError(f"Fresh reproducibility workspace required: {path}")
    path.mkdir(parents=True)


def compare(first,second,revision):
    first=Path(first);second=Path(second)
    before={s:file_map(first/s) for s in ('mc','game','svdl')}
    after={s:file_map(second/s) for s in before}
    differences={s:sorted(k for k in set(before[s])|set(after[s]) if before[s].get(k)!=after[s].get(k)) for s in before}
    return {'success':before==after,'revision':revision,'sites_sha256':digest(after),
            'first_sites_sha256':digest(before),'differences':differences,
            'files':{s:len(after[s]) for s in after},'comparison':'exact SHA256; no content normalization'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path,required=True)
    args=parser.parse_args()
    from cloud.execution import require_build_host
    require_build_host(ROOT)
    catalog=args.catalog.resolve();store=CatalogStore(catalog)
    work=ROOT/'build/repro';_fresh_directory(work)
    for number in (1,2):
        checkout=work/('checkout-'+str(number))
        finished=False
        subprocess.run(['git','clone','--no-local','--no-hardlinks',str(ROOT),str(checkout)],check=True)
        try:
            head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
            subprocess.run(['git','checkout','--detach',head],cwd=checkout,check=True)
            private=checkout/'build/canonical';shutil.copytree(catalog,private)
            subprocess.run([sys.executable,'cloud/full_build.py','--catalog',str(private)],cwd=checkout,check=True)
            subprocess.run([sys.executable,'cloud/assemble_publication.py'],cwd=checkout,check=True)
            projected=checkout/'build/full/projected'
            shutil.move(str(projected),work/('output-'+str(number)))
            finished=True
        finally:
            # A failed stage retains its exact inputs, completed pages and
            # receipts for diagnosis; never destroy the only useful checkpoint.
            if finished:_remove_worktree(checkout)
    report=compare(work/'output-1',work/'output-2',store.revision)
    (ROOT/'build/reproducibility.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['success']:raise ValueError('Clean builds differ; publication blocked')
    destination=ROOT/'build/full/projected'
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():raise ValueError('Fresh final candidate required')
    shutil.move(str(work/'output-2'),destination)
    print('CLEAN_DOUBLE_BUILD_IDENTICAL',report['sites_sha256'],flush=True)


if __name__=='__main__':main()
