"""Publish sealed MC output to GitHub for native Cloudflare Git deployment.

Cloudflare and host administration credentials never enter Actions. No host
puller, static installer, private server snapshot or server build is involved.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import hashlib
import tarfile
from datetime import datetime,timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.catalog_contract import require_transaction
from cloud.release_assets import release_by_tag
from cloud.publication_window import require_forward_window


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def stage_publication(working, expected):
    """An upstream .gitignore must never remove verified embedded metadata."""
    working = Path(working)
    run('git','add','--force','--','sites','cloud','publication.json',cwd=working)
    tree = subprocess.check_output(['git','write-tree'], cwd=working, text=True).strip()
    process = subprocess.Popen(['git','archive',tree,'sites'],cwd=working,stdout=subprocess.PIPE)
    actual = {name:{} for name in expected}
    assert process.stdout is not None
    with process.stdout, tarfile.open(fileobj=process.stdout,mode='r|') as archive:
        for member in archive:
            if member.isdir():
                continue
            parts = member.name.split('/', 2)
            if not member.isfile() or len(parts) != 3 or parts[0] != 'sites' or parts[1] not in expected:
                raise ValueError('Unsafe staged publication member')
            stream = archive.extractfile(member)
            assert stream is not None
            with stream:
                digest = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
            actual[parts[1]][parts[2]] = digest.hexdigest()
    if process.wait() or actual != expected:
        raise ValueError('Git index differs from the sealed producer file map')
    return tree


def push_and_confirm(repo,build,push,readback):
    """A lost push acknowledgement/readback must not skip the CAS owner guard."""
    from cloud.publication_window import confirm
    try:
        push()
        readback()
    except (subprocess.SubprocessError,OSError,ValueError,IndexError):
        # A push error is ambiguous: the remote may already own this candidate.
        # The guard reads the exact ref, never retries the push, and never
        # overwrites another writer. Admission failures happen before this seam.
        pass
    return confirm(repo,build)


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('Publisher requires GitHub Actions')
    require_forward_window(os.environ)
    tx = require_transaction(ROOT / 'build')
    branch, repo = 'pages-release', os.environ['GITHUB_REPOSITORY']
    source = ROOT / 'build/full/projected'
    working = ROOT / 'build/publication-branch'
    remote = 'https://github.com/' + repo + '.git'
    exists = subprocess.run(['git','ls-remote','--exit-code','--heads',remote,branch], capture_output=True).returncode == 0
    if exists:
        run('git','clone','--depth=1','--single-branch','--branch',branch,remote,str(working))
        current=subprocess.check_output(['git','rev-parse','HEAD'],cwd=working,text=True).strip()
        if current!=tx['base_publication']:
            raise ValueError('Publication base changed; candidate must be rebuilt from the new ready state')
    else:
        raise ValueError('Existing audited publication branch is required')
    run('git','config','user.name','github-actions[bot]',cwd=working)
    run('git','config','user.email','41898282+github-actions[bot]@users.noreply.github.com',cwd=working)
    target = working / 'sites'
    if target.exists():
        shutil.rmtree(target)
    target.mkdir()
    maps = {}
    for name in ('mc','game','svdl'):
        if not (source / name).is_dir():
            if name == 'mc':
                raise ValueError('MC publication missing')
            continue
        shutil.copytree(source / name, target / name)
        maps[name] = {p.relative_to(target / name).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (target/name).rglob('*') if p.is_file()}
    producer = os.environ.get('PRODUCER_COMMIT') or os.environ['GITHUB_SHA']
    assert tx['success'] and tx['commit'] == producer
    if maps!=tx['sites']:raise ValueError('Candidate differs from the audited three-site file maps')
    actual = maps['mc']
    manifest = json.loads((ROOT / 'build/manifest.json').read_text())
    if actual != manifest['files_sha256']:
        raise RuntimeError('Publication differs from the verified producer file map')
    # Cloudflare checks out this output branch, but all build/edge logic remains
    # source-controlled and copied from this exact publisher revision.
    for name in ('cloud',):
        if (working / name).exists():
            shutil.rmtree(working / name)
        shutil.copytree(ROOT / name, working / name, ignore=shutil.ignore_patterns('__pycache__'))
    # Transport schema remains compatible with the unchanged read-only relay;
    # normal publication validation is the separate catalog contract v2.
    publication = {'schema':1,'contract_version':2,'run_id':os.environ['GITHUB_RUN_ID'],'source_commit':os.environ['GITHUB_SHA'],
                   'producer_commit':producer,'producer_run':tx['run_id'],
                   'catalog_revision':tx['catalog_revision'],'base_publication':tx['base_publication'],
                   'sites':maps,'source_state_sha256':tx['source_state_sha256'],
                   'static_archive_sha256':tx['publication_sha256'],
                   'phase':'cloud-built-static-branch-not-published'}
    (working / 'publication.json').write_text(json.dumps(publication,ensure_ascii=False,sort_keys=True,indent=2))
    stage_publication(working, maps)
    run('git','commit','-m','Cloud publication from run '+os.environ['GITHUB_RUN_ID'],cwd=working)
    commit = subprocess.check_output(['git','rev-parse','HEAD'],cwd=working,text=True).strip()
    tag = 'public-state-' + os.environ['GITHUB_RUN_ID']
    # The artifact receipt binds the producer; the release tag belongs to the
    # current workflow revision. Token permissions must not tag an older
    # workflow-bearing commit that this run was not issued for.
    run('git','tag',tag,os.environ['GITHUB_SHA'])
    run('git','push','origin','refs/tags/'+tag)
    from cloud.select_state import REQUIRED_ASSETS
    assets = [ROOT/'build'/name for name in REQUIRED_ASSETS]
    run('gh','release','create',tag,'--repo',repo,'--verify-tag','--prerelease','--draft',
        '--title','Validated cloud transaction '+os.environ['GITHUB_RUN_ID'],'--notes',
        'Public source metadata and static compatibility artifact. No server snapshot dependency; public deployment readback tracked separately.',
        *map(str, assets))
    release=release_by_tag(repo,tag)
    uploaded={a['name']:a for a in release['assets']}
    digests={name:hashlib.file_digest((ROOT/'build'/name).open('rb'),'sha256').hexdigest()
             for name in REQUIRED_ASSETS}
    if any(uploaded.get(name,{}).get('digest')!='sha256:'+value for name,value in digests.items()):
        raise ValueError('Release asset integrity readback failed; release remains unready')
    result={'phase':'github-static-branch-pushed-not-deployment-verified','commit':commit,'tag':tag,
            'run':os.environ['GITHUB_RUN_ID'],'catalog_revision':tx['catalog_revision'],
            'base_publication':tx['base_publication'],
            'cas_started_at':datetime.now(timezone.utc).isoformat()}
    result_path=ROOT/'build/publication-result.json';result_path.write_text(json.dumps(result,indent=2))
    run('gh','release','upload',tag,str(result_path),'--repo',repo)
    receipt=release_by_tag(repo,tag)
    exact=next(a for a in receipt['assets'] if a['name']=='publication-result.json')
    if exact.get('digest')!='sha256:'+hashlib.sha256(result_path.read_bytes()).hexdigest():
        raise ValueError('Pending publication receipt integrity readback failed')
    # All durable bytes exist before this sole compare-and-swap serving write.
    require_forward_window(os.environ)
    def push():
        run('git','push','--force-with-lease=refs/heads/'+branch+':'+tx['base_publication'],
            'origin','HEAD:'+branch,cwd=working)
    def readback():
        remote_commit=subprocess.check_output(['git','ls-remote',remote,'refs/heads/'+branch],
                                               text=True,timeout=30).split()[0]
        if remote_commit!=commit:raise ValueError('Publication branch readback differs')
    confirmed=push_and_confirm(repo,ROOT/'build',push,readback)
    print('STATIC_BRANCH_CONFIRMED',json.dumps(result),confirmed['publication_commit'])


if __name__ == '__main__':
    main()
