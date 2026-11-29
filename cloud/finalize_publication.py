"""Mark a durable transaction ready only after exact deployment readback.

This is a separate, one-shot promotion step: no waiting/polling, page repair,
credentials for Cloudflare, or backend changes. Failed readback leaves the
release unselectable; an operator can retry this same immutable candidate.
"""
from pathlib import Path
import argparse,json,os,re,subprocess,sys
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.select_state import REQUIRED_ASSETS
from cloud.release_assets import release_by_tag


def verify_targets(commit,checks,relay):
    if not re.fullmatch(r'[0-9a-f]{40}',commit or ''):
        raise ValueError('Exact publication commit required')
    rows=checks.get('check_runs') or []
    if checks.get('total_count')!=len(rows):raise ValueError('Incomplete deployment check list')
    pages=[row for row in rows if row.get('name')=='Cloudflare Pages'
           and (row.get('app') or {}).get('slug')=='cloudflare-workers-and-pages']
    if (len(pages)!=1 or pages[0].get('head_sha')!=commit
            or pages[0].get('status')!='completed' or pages[0].get('conclusion')!='success'
            or not isinstance(pages[0].get('id'),int) or not pages[0].get('details_url')):
        raise ValueError('Exact successful Cloudflare Pages deployment required')
    if relay.get('status')!=200 or relay.get('hosting')!='github-readonly-relay' or relay.get('commit')!=commit:
        raise ValueError('Backup relay does not serve the exact candidate publication')
    return {'pages':{'publication_commit':commit,'check_run_id':pages[0]['id'],
                     'details_url':pages[0]['details_url'],'success':True},
            'relay':{'publication_commit':commit,'scope':'shared three-site relay publication pointer',
                     'probes':relay.get('probes') or [],'success':True}}


def api(repo,path):
    return json.loads(subprocess.check_output(['gh','api','repos/'+repo+'/'+path],text=True,timeout=30))


def rollback_ref(working,expected,base):
    """Restore the complete previous tree only while this candidate owns the ref."""
    if not all(re.fullmatch(r'[0-9a-f]{40}',value or '') for value in (expected,base)):
        raise ValueError('Exact rollback identities required')
    ref='refs/heads/pages-release'
    def current():
        rows=subprocess.check_output(['git','ls-remote','origin',ref],cwd=working,text=True).split()
        if len(rows)!=2 or rows[1]!=ref:raise ValueError('Publication ref is not readable')
        return rows[0]
    if current()!=expected:raise ValueError('Publication moved; rollback cannot overwrite another writer')
    present=subprocess.run(['git','cat-file','-e',base+'^{commit}'],cwd=working,capture_output=True)
    if present.returncode:
        subprocess.run(['git','fetch','--no-tags','--depth=1','origin',base],cwd=working,check=True)
        subprocess.run(['git','cat-file','-e',base+'^{commit}'],cwd=working,check=True)
    subprocess.run(['git','push','--force-with-lease='+ref+':'+expected,
                    'origin',base+':'+ref],cwd=working,check=True)
    if current()!=base:raise ValueError('Whole-publication rollback readback differs')
    return base


def confirm_or_rollback(commit,checks,relay,build,rollback):
    """Handle a terminal deployment result without ever creating ``ready``.

    Pending checks are left untouched. A terminal failure or a terminal target
    mismatch restores the complete previous publication through the caller's
    CAS callback, then writes only a failure receipt.
    """
    rows=checks.get('check_runs') or []
    if checks.get('total_count')!=len(rows):
        raise ValueError('Incomplete deployment check list')
    pages=[row for row in rows if row.get('name')=='Cloudflare Pages'
           and (row.get('app') or {}).get('slug')=='cloudflare-workers-and-pages'
           and row.get('head_sha')==commit]
    if len(pages)!=1:
        raise ValueError('Exact deployment check is absent')
    page=pages[0]
    if page.get('status')!='completed':
        raise ValueError('Deployment check is still pending')
    failure=None
    if page.get('conclusion')!='success':
        failure='cloudflare_pages:'+str(page.get('conclusion') or 'unknown')
    elif relay.get('status') in (301,302,303,307,308,401,403):
        raise ValueError('Authenticated backup relay readback is required; readiness remains blocked')
    elif relay.get('status')!=200 or relay.get('hosting')!='github-readonly-relay' or relay.get('commit')!=commit:
        failure='backup_relay_mismatch'
    if failure is None:
        return verify_targets(commit,checks,relay)
    build=Path(build);build.mkdir(parents=True,exist_ok=True)
    receipt={'phase':'rollback-pending',
             'failure':failure,'candidate_commit':commit,
             'ready_written':False}
    path=build/'publication-failure.json'
    path.write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    try:
        restored=rollback()
    except Exception as error:
        receipt.update(phase='rollback-failed-manual-recovery-required',error_type=type(error).__name__)
        path.write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
        raise
    receipt.update(phase='publication-ref-restored-deployment-readback-required',rollback_commit=restored)
    path.write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    raise ValueError('Deployment failed; complete publication restored: '+failure)


def relay_state():
    # All three sites share the same read-only relay publication pointer. Probe
    # its public sibling routes without copying MC cookies/secrets into Actions.
    # This attests the pointer only; MC's protected visitor path needs public QA.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(NoRedirect());probes=[]
    for url in ('https://game.wolfeovo.top/','https://svdl.wolfeovo.top/'):
        request=urllib.request.Request(url,method='HEAD',headers={'User-Agent':'MCCatalogPublicationReadback/2'})
        with opener.open(request,timeout=25) as response:
            probes.append({'url':url,'status':response.status,
                           'hosting':response.headers.get('X-MC-Hosting'),
                           'commit':response.headers.get('X-MC-Publication')})
    first=probes[0]
    if any((row['status'],row['hosting'],row['commit'])!=
           (first['status'],first['hosting'],first['commit']) for row in probes[1:]):
        raise ValueError('Sibling relay publication pointers disagree')
    return {**{key:first[key] for key in ('status','hosting','commit')},'probes':probes}


def existing_ready(repo,tag,release,tx,pending,expected):
    """Read the immutable attestation before any repeat probe can roll it back."""
    if release.get('tag_name')!=tag:raise ValueError('Existing ready release tag differs')
    asset=next((row for row in release['assets']if row['name']=='ready.json'),None)
    if asset is None:return None
    if asset.get('state')!='uploaded' or not isinstance(asset.get('id'),int):
        raise ValueError('Existing ready asset is incomplete')
    body=subprocess.check_output(['gh','api','repos/'+repo+'/releases/assets/'+str(asset['id']),
                                  '-H','Accept: application/octet-stream'],timeout=30)
    import hashlib
    if asset.get('digest')!='sha256:'+hashlib.sha256(body).hexdigest():
        raise ValueError('Existing ready asset integrity differs')
    ready=json.loads(body);commit=pending['commit'];targets=ready.get('targets')or {}
    if (ready.get('contract_version')!=2 or ready.get('success')is not True
            or ready.get('tag')!=tag or ready.get('assets')!=expected
            or any(ready.get(name)!=tx[name]for name in ('commit','run_id','catalog_revision'))
            or ready.get('publication_commit')!=commit or set(targets)!={'pages','relay'}
            or any(targets[name].get('success')is not True or
                   targets[name].get('publication_commit')!=commit for name in ('pages','relay'))
            or not isinstance(targets['pages'].get('check_run_id'),int)
            or not targets['pages'].get('details_url')):
        raise ValueError('Existing ready belongs to another or incomplete transaction')
    return ready


def finalize(tag,build):
    repo=os.environ['GITHUB_REPOSITORY'];build=Path(build)
    from cloud.catalog_contract import require_transaction,sha
    tx=require_transaction(build)
    release=release_by_tag(repo,tag)
    assets={row['name']:row for row in release['assets']}
    if len(assets)!=len(release['assets']):raise ValueError('Duplicate release asset')
    expected={name:sha(build/name) for name in REQUIRED_ASSETS}
    if any(assets.get(name,{}).get('state')!='uploaded' or
           assets[name].get('digest')!='sha256:'+value for name,value in expected.items()):
        raise ValueError('Release assets differ from the exact producer')
    pending=json.loads((build/'publication-result.json').read_text())
    commit=pending.get('commit')
    if (pending.get('tag')!=tag or pending.get('catalog_revision')!=tx['catalog_revision']
            or pending.get('base_publication')!=tx['base_publication']):
        raise ValueError('Publication result belongs to another transaction')
    base=api(repo,'git/ref/heads/pages-release')['object']['sha']
    if base!=commit:raise ValueError('Publication advanced before readiness check')
    ready=existing_ready(repo,tag,release,tx,pending,expected)
    if ready is not None:
        # A completed attestation is not a new health check. In particular, a
        # transient relay outage on a queued duplicate cannot undo ready C.
        if release.get('draft'):
            subprocess.run(['gh','api','--method','PATCH','repos/'+repo+'/releases/'+str(release['id']),
                            '-F','draft=false'],check=True)
            promoted=api(repo,'releases/'+str(release['id']))
            if promoted.get('draft')or promoted.get('tag_name')!=tag:
                raise ValueError('Existing ready promotion readback failed')
        return ready
    checks=api(repo,'commits/'+commit+'/check-runs?per_page=100')
    try:
        relay=relay_state()
    except urllib.error.HTTPError as error:
        relay={'status':error.code,'hosting':None,'commit':None}
    except (OSError,ValueError):
        relay={'status':503,'hosting':None,'commit':None}
    def rollback():
        return rollback_ref(ROOT,commit,pending.get('base_publication'))
    targets=confirm_or_rollback(commit,checks,relay,build,rollback)
    ready={'contract_version':2,'success':True,'tag':tag,'commit':tx['commit'],'run_id':tx['run_id'],
           'catalog_revision':tx['catalog_revision'],'publication_commit':commit,
           'assets':expected,'targets':targets}
    path=build/'ready.json';path.write_text(json.dumps(ready,sort_keys=True,indent=2)+'\n')
    if 'ready.json' in assets:
        if assets['ready.json'].get('digest')!='sha256:'+sha(path):
            raise ValueError('An immutable different ready receipt already exists')
    else:
        subprocess.run(['gh','release','upload',tag,str(path),'--repo',repo],check=True)
    uploaded=api(repo,'releases/'+str(release['id']))
    exact=next(row for row in uploaded['assets'] if row['name']=='ready.json')
    if exact.get('digest')!='sha256:'+sha(path):raise ValueError('Ready upload integrity readback failed')
    # Ready remains hidden from selectors while the release is draft.
    if api(repo,'git/ref/heads/pages-release')['object']['sha']!=commit:
        raise ValueError('Publication advanced before final promotion')
    subprocess.run(['gh','api','--method','PATCH','repos/'+repo+'/releases/'+str(release['id']),
                    '-F','draft=false'],check=True)
    final=api(repo,'releases/'+str(release['id']))
    if final.get('draft') or final.get('tag_name')!=tag:raise ValueError('Release promotion readback failed')
    return ready


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag',required=True)
    parser.add_argument('--build',type=Path,default=ROOT/'build')
    args=parser.parse_args()
    if not re.fullmatch(r'public-state-\d+',args.tag):raise ValueError('Exact publication tag required')
    result=finalize(args.tag,args.build)
    print('EXACT_DEPLOYMENT_READY',result['publication_commit'],result['catalog_revision'],flush=True)
