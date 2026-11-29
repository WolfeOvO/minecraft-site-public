"""Prepare or atomically install a version-browser-only presentation overlay.

Run on the deployment host. Preserve the immutable content producer and every
non-browser file; record the presentation revision separately from that producer.
"""
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.server_candidate import verify_candidate
from cloud.seal_catalog import file_map
from minecraft.ore.version_browser_upgrade import group_published_facts


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n')


def prepare(publication,output,commit):
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Exact source commit required')
    publication=Path(publication).resolve()
    current=(publication/'current').resolve(strict=True)
    before=verify_candidate(current)
    before_sha=sha(current/'publication.json')
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    candidate=output/'candidate'
    shutil.copytree(current,candidate,copy_function=os.link)
    css=(ROOT/'docs/assets/ore/versions.css').read_bytes()
    css_path='assets/ore/versions.'+hashlib.sha256(css).hexdigest()[:8]+'.css'
    target=candidate/'sites/mc'/css_path
    if target.exists() and target.read_bytes()!=css:raise ValueError('Asset collision')
    if not target.exists():target.write_bytes(css)
    rows=[]
    from bs4 import BeautifulSoup
    for rel in before['sites']['mc']:
        if not rel.endswith('.html'):continue
        path=current/'sites/mc'/rel
        raw=path.read_bytes()
        if b'data-version-browser'not in raw:continue
        text=raw.decode('utf-8')
        styles=set(re.findall(r'assets/ore/versions\.[0-9a-f]+\.css',text))
        if len(styles)!=1:raise ValueError('Expected one version stylesheet: '+rel)
        old_css=styles.pop()
        upgraded=group_published_facts(text)
        if group_published_facts(upgraded)!=upgraded:raise ValueError('Upgrade is not idempotent: '+rel)
        # Compare the complete DOM after unwrapping only our newly inserted tags.
        original=BeautifulSoup(text,'html.parser')
        check=BeautifulSoup(upgraded,'html.parser')
        for wrapper in check.select('.ore-version-card-primary,.ore-version-card-facts'):wrapper.unwrap()
        if check!=original:raise ValueError('Original content changed: '+rel)
        upgraded=upgraded.replace(old_css,css_path)
        destination=candidate/'sites/mc'/rel
        destination.unlink()  # Break the shared inode before writing.
        destination.write_text(upgraded,encoding='utf-8')
        rows.append({'path':rel,'before':sha(path),'after':sha(destination),
            'cards':len(original.select('.ore-version-card')),'old_css':old_css})
    if not rows:raise ValueError('No version browsers found')
    after={site:file_map(candidate/'sites'/site) for site in before['sites']}
    allowed={row['path'] for row in rows}|{css_path}
    changed={name for name in set(before['sites']['mc'])|set(after['mc'])
        if before['sites']['mc'].get(name)!=after['mc'].get(name)}
    if changed!=allowed or any(after[site]!=files for site,files in before['sites'].items() if site!='mc'):
        raise ValueError('Overlay changed files outside the version browser')
    result={'schema':1,'success':True,'phase':'prepared-not-published','source_commit':commit,
        'previous_manifest_sha256':before_sha,'previous_root':str(current),'css_path':css_path,
        'css_sha256':hashlib.sha256(css).hexdigest(),'pages':rows,'candidate':str(candidate.resolve())}
    document={**before,'sites':after,'phase':'server-presentation-overlay',
        'presentation':{'issue':'WOLFE-25','source_commit':commit,'content_producer':before['producer_commit'],
            'previous_manifest_sha256':before_sha,'changed_paths':sorted(allowed)}}
    (candidate/'publication.json').unlink()
    write_json(candidate/'publication.json',document)
    verify_candidate(candidate)
    result['manifest_sha256']=sha(candidate/'publication.json')
    write_json(output/'prepared.json',result)
    return result


def promote(publication,output):
    publication,output=Path(publication).resolve(),Path(output).resolve()
    result=json.loads((output/'prepared.json').read_text())
    candidate=Path(result['candidate'])
    verify_candidate(candidate)
    if sha(candidate/'publication.json')!=result['manifest_sha256']:raise ValueError('Candidate drift')
    with (publication/'.install.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        current=publication/'current'
        if current.resolve()!=Path(result['previous_root']) or sha(current/'publication.json')!=result['previous_manifest_sha256']:
            raise ValueError('Publication changed since preparation')
        verify_candidate(current.resolve())
        target=publication/'releases'/result['manifest_sha256']
        if target.exists():raise ValueError('Release already exists; inspect before retrying')
        os.replace(candidate,target)
        next_link=publication/('.current-wolfe25-'+str(os.getpid()))
        next_link.symlink_to(target)
        os.replace(next_link,current)
        try:
            if sha(current/'publication.json')!=result['manifest_sha256']:raise ValueError('Pointer readback differs')
            verify_candidate(current.resolve())
        except BaseException:
            rollback=publication/('.rollback-wolfe25-'+str(os.getpid()))
            rollback.symlink_to(result['previous_root']);os.replace(rollback,current)
            raise
    result.update(phase='published-readback-verified',target=str(target))
    write_json(output/'publication-result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','promote'])
    parser.add_argument('--publication-root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--source-commit')
    args=parser.parse_args()
    result=prepare(args.publication_root,args.output,args.source_commit) if args.action=='prepare' else promote(args.publication_root,args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='pages'},ensure_ascii=False))
