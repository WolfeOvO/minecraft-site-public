"""Refresh only embedded upstream apps on a hosted runner, never on the server."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from html import escape, unescape
from urllib.parse import urljoin, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT/'cloud/embedded'
DATA_FILES = ('bedrock_main.json','bedrock_versions.json','reciprocal_links.json',
              'donors.json','database.xml','messages.xml')


def sha(body):
    return hashlib.sha256(body).hexdigest()


def refresh_component(site, name, inputs, builder,*,attest_output=False):
    """A failed candidate must not alter the prior published component."""
    site = Path(site)
    if name not in {'spectrollay','bbk'}:
        raise ValueError('Unknown embedded component')
    target = site/name
    prior = target/'.cloud-source.json'
    if prior.is_file():
        identity=json.loads(prior.read_text())
        if identity==inputs or (attest_output and identity.get('kind')=='refreshed-embedded-inputs'
                               and all(identity.get(k)==v for k,v in inputs.items())):
            from cloud.seal_catalog import file_map
            outputs={p:v for p,v in file_map(target).items()if p!='.cloud-source.json'}
            if not attest_output or identity.get('output_files')==outputs:
                return {'state':'unchanged','refreshed':False,'inputs':inputs,
                        **({'reference':identity}if attest_output else {})}
    stage = Path(tempfile.mkdtemp(prefix='.embedded-'+name+'-',dir=site))
    repeat = Path(tempfile.mkdtemp(prefix='.embedded-repeat-'+name+'-',dir=site))
    reference=None
    try:
        builder(stage)
        builder(repeat)
        from cloud.seal_catalog import file_map
        if file_map(stage)!=file_map(repeat):
            raise ValueError('Independent embedded builds differ')
        if not (stage/'index.html').is_file() or not (stage/'LICENSE').is_file():
            raise ValueError('Embedded app lacks its entry or original license')
        for path in stage.rglob('*'):
            if path.is_symlink() or (path.is_file() and path.stat().st_size >= 25*1024**2):
                raise ValueError('Unsafe embedded publication member')
        if attest_output:
            from cloud.embedded_inputs import attest
            reference=attest(repeat,{**inputs,'kind':'refreshed-embedded-inputs'})
            if attest(stage,{**inputs,'kind':'refreshed-embedded-inputs'})!=reference:
                raise ValueError('Embedded candidate differs from independent reference')
        else:
            (stage/'.cloud-source.json').write_text(json.dumps(inputs,sort_keys=True,indent=2))
        # This is a private candidate tree, not the live served filesystem.
        previous = site/('.embedded-previous-'+name)
        if target.exists():
            target.rename(previous)
        try:
            stage.rename(target)
        except BaseException:
            if previous.exists():
                previous.rename(target)
            raise
        if previous.exists():
            shutil.rmtree(previous)
        return {'state':'updated','refreshed':True,'inputs':inputs,'reproducible':True,
                **({'reference':reference}if attest_output else {})}
    except Exception as error:
        return {'state':'retained-previous','refreshed':False,'error':type(error).__name__+': '+str(error)[:300],
                'inputs':inputs}
    finally:
        if stage.exists():
            shutil.rmtree(stage)
        if repeat.exists():
            shutil.rmtree(repeat)


def get(url, limit):
    request = urllib.request.Request(url,headers={'User-Agent':'MCEmbeddedCloud/1.0'})
    with urllib.request.urlopen(request,timeout=35) as response:
        body=response.read(limit+1)
    if not body or len(body)>limit:
        raise ValueError('Embedded upstream response exceeds allowed size or is empty')
    return body


def revision(repository):
    result=subprocess.check_output(['git','ls-remote','https://github.com/'+repository+'.git','refs/heads/main'],
                                   text=True,timeout=45).split()
    if not result or not re.fullmatch(r'[0-9a-f]{40}',result[0]):
        raise ValueError('Missing exact upstream revision')
    return result[0]


def checkout(repository, commit, path):
    subprocess.run(['git','clone','--depth=1','https://github.com/'+repository+'.git',str(path)],check=True,timeout=120)
    actual=subprocess.check_output(['git','-C',str(path),'rev-parse','HEAD'],text=True).strip()
    if actual!=commit:
        raise ValueError('Upstream changed between discovery and checkout')


def needs_refresh(current, desired):
    return set(current)!=set(desired)or any(
        any(current[name].get(k)!=v for k,v in row.items())for name,row in desired.items())


def reproducibility_receipt(before,after,components,revision):
    from minecraft.catalog.compile import digest
    if set(before)!={'mc','game','svdl'} or set(after)!=set(before):
        raise ValueError('All three source publication maps are required')
    prefixes=tuple(name+'/' for name,row in components.items() if row.get('refreshed'))
    if any(name not in {'bbk','spectrollay'} or row.get('reproducible') is not True
           for name,row in components.items() if row.get('refreshed')):
        raise ValueError('Changed components require independent identical builds')
    def unchanged(files):return {p:v for p,v in files.items() if not p.startswith(prefixes)}
    if (before['game']!=after['game'] or before['svdl']!=after['svdl']
            or unchanged(before['mc'])!=unchanged(after['mc'])):
        raise ValueError('Embedded refresh changed unrelated audited publication bytes')
    return {'success':True,'revision':revision,'sites_sha256':digest(after),
            'comparison':'exact component SHA256 from two independent builds; all other bytes unchanged',
            'prior_sites_sha256':digest(before),'components':components}


def desired_inputs():
    return {
        'spectrollay':{'repository':'Spectrollay/minecraft_repository',
            'commit':revision('Spectrollay/minecraft_repository'),
            'data_repository':'Spectrollay/data','data_commit':revision('Spectrollay/data'),
            'patch_sha256':sha((PATCHES/'spectrollay-patch.py').read_bytes()),
            'projection_sha256':sha(Path(__file__).read_bytes()),
            'local_status_sha256':sha((PATCHES/'spectrollay-status.xml').read_bytes())},
        'bbk':{'repository':'zihao-il/bbk-web','commit':revision('zihao-il/bbk-web'),
            'patch_sha256':sha((PATCHES/'bbk-web-patch.py').read_bytes()),
            'projection_sha256':sha(Path(__file__).read_bytes()),
            'node':'24.22.2','pnpm':'10.20.0'}}


def probe():
    repo=os.environ['GITHUB_REPOSITORY']
    desired=desired_inputs()
    current={}
    commit=json.loads(subprocess.check_output(['gh','api','repos/'+repo+'/git/ref/heads/pages-release'],text=True))['object']['sha']
    for name in desired:
        result=subprocess.run(['gh','api','repos/'+repo+'/contents/sites/mc/'+name+'/.cloud-source.json?ref='+commit,
                               '-H','Accept: application/vnd.github.raw+json'],capture_output=True,text=True)
        if not result.returncode:
            current[name]=json.loads(result.stdout)
    changed=needs_refresh(current,desired)
    build=ROOT/'build';build.mkdir(exist_ok=True)
    (build/'embedded-desired.json').write_text(json.dumps(desired,indent=2))
    with Path(os.environ['GITHUB_OUTPUT']).open('a') as stream:
        stream.write('changed='+str(changed).lower()+'\n')
    print('EMBEDDED_UPSTREAM_PROBE',str(changed).lower(),flush=True)


def project(stage, name):
    # These imported patches intentionally target the preserved historical base.
    # Apply the existing approved projection, including opaque-key protection.
    from minecraft.projection.projector import Projector
    env=Projector([])
    for path in stage.rglob('*'):
        if not path.is_file():
            continue
        rel=name+'/'+path.relative_to(stage).as_posix()
        if path.suffix=='.html':
            body=path.read_text().replace('/gamelib/minecraft/'+name,'/'+name)
            # Upstream pages use <base href="../">. Resolve against that base,
            # not the document directory, and never route an embedded app to
            # the generic game namespace. Root-relative URLs work on both hosts.
            origin='https://mc.wolfeovo.top'
            base=re.search(r'<base\b[^>]*\bhref=(["\'])(.*?)\1[^>]*>',body,re.I)
            base_url=urljoin(origin+'/'+rel,unescape(base[2])) if base else origin+'/'+rel
            # Upstream template copies explicitly mean the project root even
            # when their ../ spelling is wrong at a second-level directory.
            if base and re.match(r'\s*<!--\s*项目根路径\s*-->',body[base.end():]):
                base_url=origin+'/'+name+'/'
            if name=='spectrollay':
                body=body.replace('src="../mclang_cn/KeyArt.jpg"','src="/spectrollay/mclang_cn/KeyArt.jpg"')
            def local_attribute(match):
                raw=unescape(match['value'])
                if not raw or raw.startswith(('#','/','data:','mailto:','javascript:','tel:')) or urlsplit(raw).netloc:
                    return match[0]
                resolved=urlsplit(urljoin(base_url,raw))
                value=urlunsplit(('', '', resolved.path, resolved.query, resolved.fragment))
                return match['name']+'='+match['q']+escape(value,quote=True)+match['q']
            if base:
                resolved=urlsplit(base_url)
                base_path=urlunsplit(('', '', resolved.path, resolved.query, resolved.fragment))
                body=body[:base.start()]+'<base href="'+escape(base_path,quote=True)+'">'+body[base.end():]
            from minecraft.projection.projector import ATTR
            body=ATTR.sub(local_attribute,body)
            body=body.replace('/gamelib/minecraft/','/')
            path.write_text(body)
        elif path.suffix in {'.js','.css','.json','.xml','.txt'}:
            body=path.read_text()
            normalized=body.replace('/gamelib/minecraft/'+name,'/'+name)
            updated=normalized if path.suffix=='.json' else env.javascript(normalized,'mc') if path.suffix=='.js' else env.literals(normalized,rel,'mc')
            if body!=updated:
                path.write_text(updated)
    # Compression artifacts contain old unprojected URLs; transport can compress
    # the canonical files itself instead of serving a mismatching sidecar.
    for suffix in ('*.gz','*.br'):
        for path in stage.rglob(suffix):
            path.unlink()


def spectrollay(site, work, inputs):
    code=inputs['commit']
    data_commit=inputs['data_commit']
    patch=PATCHES/'spectrollay-patch.py'
    status=PATCHES/'spectrollay-status.xml'

    def build(stage):
        source=work/('spectrollay-source-'+stage.name)
        checkout(inputs['repository'],code,source)
        shutil.copytree(source,stage,dirs_exist_ok=True,ignore=shutil.ignore_patterns('.git'))
        subprocess.run([sys.executable,str(patch),str(stage),code[:8]],check=True,timeout=60)
        data=stage/'data/minecraft_repository';data.mkdir(parents=True,exist_ok=True)
        for name in DATA_FILES:
            body=get('https://raw.githubusercontent.com/Spectrollay/data/'+data_commit+'/minecraft_repository/'+name,4*1024**2)
            if name.endswith('.json'):
                json.loads(re.sub(r' //.*|/\*[\s\S]*?\*/','',body.decode()))
            else:
                ET.fromstring(body)
            (data/name).write_bytes(body)
        (data/'status.xml').write_bytes(status.read_bytes())
        (data/'education_main.json').write_text('[]\n')
        from cloud.embedded_inputs import _read
        lock=json.loads((ROOT/'inputs/embedded/manifest.json').read_text())
        (stage/'mclang_cn/KeyArt.jpg').write_bytes(_read(ROOT,lock['artwork']))
        project(stage,'spectrollay')
    return refresh_component(site,'spectrollay',inputs,build,attest_output=True)


def bbk(site, work, inputs):
    code=inputs['commit']
    patch=PATCHES/'bbk-web-patch.py'

    def build(stage):
        source=work/('bbk-source-'+stage.name)
        checkout(inputs['repository'],code,source)
        package=json.loads((source/'package.json').read_text())
        if package.get('packageManager')!='pnpm@10.20.0':
            raise ValueError('BBK package manager changed; review required')
        subprocess.run([sys.executable,str(patch),str(source)],check=True,timeout=60)
        # Upstream dependency scripts and build code receive no repository token.
        environment={k:v for k,v in os.environ.items() if not any(s in k.upper() for s in ('TOKEN','SECRET','PASSWORD'))}
        environment['NODE_OPTIONS']='--max-old-space-size=1536'
        subprocess.run(['pnpm','install','--frozen-lockfile','--ignore-scripts','--network-concurrency=2',
                        '--child-concurrency=1'],cwd=source,env=environment,check=True,timeout=300)
        subprocess.run(['node','node_modules/vite/bin/vite.js','build'],cwd=source,env=environment,check=True,timeout=300)
        shutil.copytree(source/'dist',stage,dirs_exist_ok=True)
        shutil.copy2(source/'LICENSE',stage/'LICENSE')
        scripts=''.join(p.read_text() for p in (stage/'assets').glob('*.js'))
        if 'api.mcarc.top' in scripts:
            raise ValueError('BBK build bypasses same-origin API')
        project(stage,'bbk')
    return refresh_component(site,'bbk',inputs,build,attest_output=True)


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':
        raise RuntimeError('Embedded builds are confined to hosted Actions')
    sys.path.insert(0,str(ROOT))
    site=ROOT/'build/full/projected/mc'
    from cloud.catalog_contract import require_transaction
    from cloud.seal_catalog import file_map
    previous=require_transaction(ROOT/'build')
    before={name:file_map(ROOT/'build/full/projected'/name) for name in ('mc','game','svdl')}
    if before!=previous['sites']:raise ValueError('Restored candidate differs from the audited producer')
    from cloud.embedded_reference import preserve_prior
    prior=preserve_prior(ROOT/'build')
    # Capture unchanged identities while they are still covered by the sealed
    # prior transaction, before any candidate component can be replaced.
    references={name:json.loads((site/name/'.cloud-source.json').read_text())
                for name in ('spectrollay','bbk')}
    work=ROOT/'build/embedded-work';work.mkdir()
    receipts={}
    desired=json.loads((ROOT/'build/embedded-desired.json').read_text())
    for name,operation in (('spectrollay',spectrollay),('bbk',bbk)):
        try:
            receipts[name]=operation(site,work,desired[name])
        except Exception as error:
            receipts[name]={'state':'retained-previous','refreshed':False,'error':type(error).__name__+': '+str(error)[:300]}
        print('EMBEDDED_COMPONENT',name,json.dumps(receipts[name]),flush=True)
        if receipts[name].get('reference')is not None:
            references[name]=receipts[name]['reference']
    result={'components':receipts,'changed':any(r['refreshed'] for r in receipts.values()),
            'success':all(r['state']!='retained-previous' for r in receipts.values())}
    (ROOT/'build/embedded-refresh.json').write_text(json.dumps(result,indent=2))
    if os.environ.get('GITHUB_OUTPUT'):
        with Path(os.environ['GITHUB_OUTPUT']).open('a') as stream:
            stream.write('changed='+str(result['changed']).lower()+'\n')
    if not result['success']:
        raise RuntimeError('One or more embedded refreshes failed; prior publication retained')
    if result['changed']:
        from cloud.catalog_contract import sha as file_sha
        from minecraft.catalog.compile import digest
        reference={'schema_version':1,'kind':'independent-embedded-refresh',
            'commit':os.environ['GITHUB_SHA'],'run_id':os.environ['GITHUB_RUN_ID'],
            'prior_transaction_sha256':file_sha(prior/'transaction.json'),
            'prior_sites_sha256':digest(previous['sites']),
            'desired_sha256':file_sha(ROOT/'build/embedded-desired.json'),
            'components':references,
            'refreshed':[name for name,row in receipts.items()if row.get('refreshed')]}
        (ROOT/'build/embedded-reference.json').write_text(json.dumps(reference,sort_keys=True,indent=2)+'\n')
        after={name:file_map(ROOT/'build/full/projected'/name) for name in before}
        report=reproducibility_receipt(before,after,receipts,previous['catalog_revision'])
        (ROOT/'build/reproducibility.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')


if __name__=='__main__':
    if '--probe' in sys.argv:
        probe()
    else:
        main()
