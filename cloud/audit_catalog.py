"""Read-only acceptance of a complete canonical candidate, never page repair."""
from pathlib import Path
import argparse,json,sys,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.seal_catalog import file_map
from minecraft.catalog.compile import digest
from minecraft.catalog.store import CatalogStore
from minecraft.catalog.audit import audit_site


def run(catalog,projected,output,*,embedded_reference=None):
    catalog=Path(catalog);projected=Path(projected);output=Path(output)
    store=CatalogStore(catalog);maps={s:file_map(projected/s) for s in ('mc','game','svdl')}
    identity={'revision':store.revision,'sites_sha256':digest(maps)}
    output.mkdir(parents=True,exist_ok=True)
    platforms={}
    for name in store.manifest['platforms']:
        document=store.platform(name)
        platforms[name]={'versions':len(document['versions']),
            'offers':sum(len(v['offers']) for v in document['versions']),
            'sources':sorted(document['source_registry'])}
    for name in store.manifest.get('payloads',{}):store.payload(name)
    (output/'catalog-validation.json').write_text(json.dumps({**identity,'success':True,'platforms':platforms},ensure_ascii=False,indent=2))
    platform=audit_site(catalog,projected/'mc')
    # This receipt is deliberately not all-source-audit: other namespaces and
    # editorial controls are a required independent gate, not an exemption.
    (output/'platform-dom-audit.json').write_text(json.dumps({**platform,**identity},ensure_ascii=False,indent=2))
    from minecraft.catalog.acceptance import audit_all
    reports=audit_all(store,projected,progress=lambda row:print('ACCEPTANCE_PROGRESS',json.dumps(row),flush=True))
    from cloud.embedded_inputs import audit
    reference=None
    if embedded_reference is not None:
        from cloud.embedded_reference import load
        reference=load(embedded_reference,output)
    embedded=audit(projected/'mc',root=ROOT,reference=reference)
    reports['static-audit.json']['embedded_runtime']=embedded
    reports['static-audit.json']['success'] &= embedded['success']
    executed=subprocess.run(['node',str(ROOT/'cloud/embedded_runtime.mjs'),str(projected/'mc')],
                            capture_output=True,text=True,timeout=30)
    runtime=json.loads(executed.stdout)
    reports['static-audit.json']['embedded_javascript']=runtime
    reports['static-audit.json']['success'] &= executed.returncode==0 and runtime.get('success')is True
    from cloud.published_assets import audit as audit_prior_assets
    legacy=audit_prior_assets(ROOT,projected)
    reports['static-audit.json']['published_assets']=legacy
    reports['static-audit.json']['success'] &= legacy['success']
    reports['all-source-audit.json']['platforms']=platform
    reports['all-source-audit.json']['success'] &= platform['success']
    for name,report in reports.items():
        (output/name).write_text(json.dumps({**report,**identity},ensure_ascii=False,indent=2))
    failed=[name for name,row in reports.items() if row.get('success') is not True]
    if failed:raise ValueError('Candidate acceptance failed: '+', '.join(failed))
    return identity


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path,required=True)
    parser.add_argument('--projected',type=Path,default=ROOT/'build/full/projected')
    parser.add_argument('--output',type=Path,default=ROOT/'build')
    parser.add_argument('--embedded-reference',type=Path)
    args=parser.parse_args()
    result=run(args.catalog,args.projected,args.output,embedded_reference=args.embedded_reference)
    print('CATALOG_ACCEPTANCE',result['revision'],flush=True)
