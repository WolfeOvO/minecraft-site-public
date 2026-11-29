"""Fetch pinned public dependencies from GitHub and assemble all old consumers.

Used after normal generation or after restoring an exact producer; never reads
production servers. Unchanged sibling routes are an explicit compatibility input.
"""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cloud.public_assets import install

from cloud.runtime import unpack


def fetch(descriptor, work):
    descriptor = json.loads(Path(descriptor).read_text())
    work = Path(work)
    if work.is_symlink():
        raise ValueError('Pinned dependency workspace cannot be a symlink')
    work.mkdir(parents=True,exist_ok=True)
    expected=descriptor.get('archive_sha256') or descriptor['sha256']
    for name in (descriptor['archive'],descriptor['manifest']):
        if not name or Path(name).name!=name or name in {'.','..'}:
            raise ValueError('Unsafe pinned dependency name')
        target=work/name
        if target.is_symlink():
            raise ValueError('Pinned dependency cannot be a symlink')
        if not target.exists():
            subprocess.run(['gh','release','download',descriptor['release'],'--repo',os.environ['GITHUB_REPOSITORY'],
                            '--pattern',name,'--dir',str(work)],check=True)
        with target.open('rb') as stream:
            actual=hashlib.file_digest(stream,'sha256').hexdigest()
        required=expected if name==descriptor['archive'] else descriptor['manifest_sha256']
        if actual!=required:
            raise ValueError('Pinned dependency file differs: '+name)
    metadata = work/descriptor['manifest']
    if hashlib.sha256(metadata.read_bytes()).hexdigest() != descriptor['manifest_sha256']:
        raise ValueError('Pinned dependency manifest differs')
    manifest=json.loads(metadata.read_text())
    if manifest['sha256'] != expected:
        raise ValueError('Pinned dependency archive differs')
    return work/descriptor['archive'],manifest


def main():
    projected=ROOT/'build/full/projected'
    if not (projected/'mc/index.html').is_file():
        raise ValueError('Exact verified MC producer output required')
    archive,assets=fetch(ROOT/'inputs/shared-assets.json',ROOT/'build/presentation-inputs')
    install(archive,assets,projected/'mc')
    from cloud.published_assets import install as install_prior_assets
    legacy=install_prior_assets(ROOT,projected)
    receipt={}
    for name in ('game','svdl'):
        candidate=projected/name
        if not (candidate/'index.html').is_file():
            raise ValueError('Source-generated sibling output is required: '+name)
        receipt[name]={p.relative_to(candidate).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in candidate.rglob('*') if p.is_file()}
    # Carry sibling outputs durably, not only in an expiring Artifact.
    with tarfile.open(ROOT/'build/auxiliary.tar.gz','w:gz',compresslevel=1) as target:
        for name in ('game','svdl'):
            for path in sorted((projected/name).rglob('*')):
                if path.is_file():target.add(path,arcname=name+'/'+path.relative_to(projected/name).as_posix(),recursive=False)
    inputs={'shared_assets_sha256':assets['sha256'],'published_assets':legacy,
            'auxiliary_output_sha256':hashlib.sha256((ROOT/'build/auxiliary.tar.gz').read_bytes()).hexdigest(),
            'source_generated_siblings':receipt}
    (ROOT/'build/bundle-inputs.json').write_text(json.dumps(inputs,ensure_ascii=False,indent=2))
    print('GITHUB_DEPENDENCIES_ASSEMBLED',len(assets['files']),flush=True)


if __name__=='__main__':main()
