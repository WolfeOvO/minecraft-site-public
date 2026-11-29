"""Bound a cutover CAS and confirm its exact deployment, or roll it back."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import json,os,sys,time,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.finalize_publication import api,finalize,rollback_ref,existing_ready


def timestamp(value):
    try:
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        if result.tzinfo is None:raise ValueError('Missing timezone')
        return result.astimezone(timezone.utc)
    except (AttributeError,TypeError,ValueError) as error:
        raise ValueError('Exact timezone-aware cutover timestamp required')from error


def require_forward_window(environment,*,now=None):
    value=environment.get('CATALOG_LATEST_CAS')
    if value and (now or datetime.now(timezone.utc))>=timestamp(value):
        raise ValueError('Cutover admission expired; no new serving write allowed')


def current_ref(repo):
    return api(repo,'git/ref/heads/pages-release')['object']['sha']


def completed_publication(repo,build):
    """Return a read-back immutable ready receipt, or None.

    This is deliberately a remote Release read, not trust in a local ready.json.
    It lets a finalizer that lost its last API acknowledgement observe that the
    candidate is already durable before the timeout path considers rollback.
    """
    from cloud.catalog_contract import require_transaction,sha
    from cloud.release_assets import release_by_tag
    from cloud.select_state import REQUIRED_ASSETS
    build=Path(build);pending=json.loads((build/'publication-result.json').read_text())
    tx=require_transaction(build)
    release=release_by_tag(repo,pending['tag'])
    if release.get('draft')or release.get('tag_name')!=pending['tag']:return None
    assets={row['name']:row for row in release['assets']}
    if len(assets)!=len(release['assets']):raise ValueError('Duplicate ready release assets')
    expected={name:sha(build/name)for name in REQUIRED_ASSETS}
    if any(assets.get(name,{}).get('state')!='uploaded'or
           assets[name].get('digest')!='sha256:'+value for name,value in expected.items()):
        raise ValueError('Existing completed release differs from the producer')
    return existing_ready(repo,pending['tag'],release,tx,pending,expected)


def confirm(repo,build,*,now=lambda:datetime.now(timezone.utc),sleep=time.sleep):
    build=Path(build);pending=json.loads((build/'publication-result.json').read_text())
    commit=pending['commit'];base=pending['base_publication']
    deadline=timestamp(pending['cas_started_at'])+timedelta(seconds=900)
    while True:
        current=None
        try:current=current_ref(repo)
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,TypeError):pass
        if current is not None and current!=commit:
            raise ValueError('Publication changed; never overwrite another writer')
        if now()>=deadline:
            try:
                ready=completed_publication(repo,build)
                if ready is not None:return ready
            except (subprocess.SubprocessError,OSError,ValueError,KeyError,TypeError):
                pass
        if now()>=deadline:
            receipt={'phase':'rollback-pending','failure':'deployment-confirmation-timeout',
                     'candidate_commit':commit,'ready_written':False}
            path=build/'publication-failure.json';path.write_text(json.dumps(receipt,indent=2)+'\n')
            try:restored=rollback_ref(build.parent,commit,base)
            except Exception:
                receipt['phase']='rollback-failed-manual-recovery-required'
                path.write_text(json.dumps(receipt,indent=2)+'\n');raise
            receipt.update(phase='publication-ref-restored-deployment-readback-required',rollback_commit=restored)
            path.write_text(json.dumps(receipt,indent=2)+'\n')
            raise ValueError('Deployment confirmation timed out; whole ref restored')
        try:
            if current is None:raise ValueError('Publication ref temporarily unreadable')
            checks=api(repo,'commits/'+commit+'/check-runs?per_page=100')
            rows=checks.get('check_runs')or []
            if checks.get('total_count')!=len(rows):raise ValueError('Incomplete deployment checks')
            pages=[r for r in rows if r.get('name')=='Cloudflare Pages'and r.get('head_sha')==commit
                   and (r.get('app')or {}).get('slug')=='cloudflare-workers-and-pages']
            if len(pages)>1:raise ValueError('Ambiguous exact deployment check')
            if now()>=deadline:continue
            if pages and pages[0].get('status')=='completed':
                return finalize(pending['tag'],build)
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,TypeError):
            # Reads and incomplete evidence can block readiness, not disarm the
            # already-owned CAS. A finalizer that actually attempted rollback
            # has a terminal receipt: do not retry or roll it back a second time.
            failure=build/'publication-failure.json'
            if failure.is_file():
                phase=json.loads(failure.read_text()).get('phase')
                if phase in ('publication-ref-restored-deployment-readback-required',
                              'rollback-failed-manual-recovery-required'):
                    raise
        sleep(min(15,max(0,(deadline-now()).total_seconds())))


if __name__=='__main__':
    if os.environ.get('GITHUB_ACTIONS')!='true':raise RuntimeError('Hosted publication confirmation only')
    result=confirm(os.environ['GITHUB_REPOSITORY'],ROOT/'build')
    print('EXACT_PUBLICATION_CONFIRMED',result['publication_commit'],flush=True)
