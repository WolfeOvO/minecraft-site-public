"""Render with the production Zensical/native postprocessing, then Ore.

This module has no publisher import; admission is CI or the explicit HK-A runner.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import time
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud.build import project_search

from cloud.public_state import sanitize_bytes


class ConfigLoader(yaml.SafeLoader):
    pass


def native_name(loader, suffix, node):
    if suffix not in {'material.extensions.emoji.twemoji', 'material.extensions.emoji.to_svg'}:
        raise ValueError('Unapproved YAML reference')
    from importlib import import_module
    module, name = suffix.rsplit('.', 1)
    return getattr(import_module(module), name)


ConfigLoader.add_multi_constructor('tag:yaml.org,2002:python/name:', native_name)


def native_inputs(run, manifest,*,docs):
    from minecraft.ore.scope import canonical_url
    docs=Path(docs)
    destination = run / 'native-docs'
    destination.mkdir()
    excluded = {p.source_rel for p in manifest.pages}
    for p in docs.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(docs).as_posix()
        if rel in excluded or rel.startswith(('superpowers/', 'assets/ore/')):
            continue
        q = destination / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, q)
    config = yaml.load((ROOT / 'mkdocs.zpreview.gen.yml').read_text(), Loader=ConfigLoader)
    def convert(value):
        if isinstance(value, str):
            return canonical_url(value, manifest.base) if value in excluded else value
        if isinstance(value, list):
            return [convert(v) for v in value]
        if isinstance(value, dict):
            return {k: convert(v) for k, v in value.items()}
        return value
    config['nav'] = convert(config.get('nav', []))
    config.update(docs_dir='native-docs', site_dir='native-site')
    config.pop('hooks', None)
    target = run / 'native.yml'
    target.write_text(yaml.dump(config, allow_unicode=True, sort_keys=False))
    return target


def document_commands():
    from minecraft.config import DEVICES
    return [('-m','minecraft.build','--shared')]+[
        ('-m','minecraft.build','--platform',dev) for dev in DEVICES]


def build(catalog):
    from cloud.execution import require_build_host
    require_build_host(ROOT)
    os.chdir(ROOT)
    work = ROOT / 'build/full'
    work.mkdir(parents=True, exist_ok=False)
    from cloud.document_inputs import prepare_documents
    docs=prepare_documents(ROOT,work/'docs')
    from minecraft.catalog.store import CatalogStore
    store=CatalogStore(catalog)
    store.verify_files()
    from minecraft.catalog.store import clear_read_cache
    clear_read_cache()
    import gc
    gc.collect()
    os.environ.update(MINECRAFT_DATA=str(Path(catalog).resolve()/'payloads'),
                      MINECRAFT_CATALOG=str(Path(catalog).resolve()),MINECRAFT_DOCS=str(docs),SITE_BASE='/gamelib',
                      MINECRAFT_COUNTS_DB=str(work / 'no-production-db'))
    # Module-level DATA bindings must see the sealed input before import.
    stages=[]
    def command(*args, timeout=3600):
        print('CLOUD_STAGE', *args, flush=True)
        started = time.monotonic()
        code=1
        try:
            subprocess.run([sys.executable, *args], cwd=ROOT, check=True, timeout=timeout)
            code=0
        except subprocess.TimeoutExpired as error:
            code=124
            raise TimeoutError(f"Build stage timed out after {timeout}s: {' '.join(map(str, args))}") from error
        finally:
            stages.append({'command':list(args),'returncode':code,
                           'elapsed':round(time.monotonic()-started,3),
                           'catalog_revision':store.revision})
            temporary=work/'.stages.json'
            temporary.write_text(json.dumps(stages,indent=2)+'\n')
            os.replace(temporary,work/'stages.json')
        print('CLOUD_STAGE_DONE', round(time.monotonic() - started, 3), *args, flush=True)
    document_timeout=int(os.environ.get('MC_BUILD_DOC_TIMEOUT') or 3600)
    for invocation in document_commands():command(*invocation,timeout=document_timeout)
    command('scripts/apply_tags.py', timeout=900)
    command('scripts/gen_nav.py', timeout=900)
    return render_documents(work,docs,command,store.revision)


def render_documents(work,docs,command,catalog_revision):
    """Render a prepared document tree; admission/checkpoint checks stay upstream."""
    from minecraft.ore.scope import discover
    from minecraft.ore.build import build_ore
    from minecraft.projection.projector import project,Projector
    manifest = discover(docs)
    config = native_inputs(work, manifest,docs=docs)
    command('-m', 'zensical', 'build', '-f', str(config), '-c', timeout=3600)
    for script in ('inject_tags.py', 'postbuild.py'):
        command('scripts/' + script, str(work / 'native-site'), timeout=900)
    ore = work / 'ore-site'
    receipt = build_ore(docs, ore, ROOT / 'inputs/baseline', work / 'ore-evidence',source_root=ROOT)
    if not receipt.success:
        raise RuntimeError(receipt.errors)
    combined = work / 'combined'
    shutil.copytree(work / 'native-site', combined)
    for p in ore.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(ore)
        target = combined / rel
        if target.exists() and target.read_bytes() != p.read_bytes() and rel.as_posix() != 'search/ore-index.json':
            raise RuntimeError('Native/Ore collision: ' + str(rel))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    apex = work / 'internal-only-apex'
    apex.write_text('Existing apex is not changed by cloud generation')
    projected = work / 'projected'
    project(combined, projected, apex)
    source_index = json.loads((combined / 'search/ore-index.json').read_text())
    env = Projector([p.relative_to(combined).as_posix() for p in combined.rglob('*.html')])
    index = project_search(source_index, env)
    dest = projected / 'mc'
    existing = json.loads((dest / 'search/ore-index.json').read_text())
    known = {r['location'] for r in index}
    index.extend(r for r in existing if r['location'] not in known)
    (dest / 'search/ore-index.json').write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')))
    from cloud.embedded_inputs import install
    install(ROOT,dest)
    # Historical compatibility inputs have the same public redaction policy.
    # Never publish a refreshed opaque redirect token in generated markup.
    for p in dest.rglob('*'):
        if p.is_file() and p.suffix in {'.html', '.json', '.js', '.css'}:
            body, report = sanitize_bytes(p.name, p.read_bytes())
            if report['redactions']:
                p.write_bytes(body)

    # Every existing production article/opaque download key must remain usable.
    # Browser/API authorization stays in the unchanged edge worker and HK-A backend.
    for p in dest.rglob('*'):
        if p.is_file() and p.stat().st_size >= 25 * 1024**2:
            raise RuntimeError('Pages 25MiB asset limit: ' + str(p))
    return projected, {'success': True, 'phase': 'catalog-rendered-not-published',
                       'ore_pages': receipt.pages, 'catalog_revision':catalog_revision}


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--catalog', required=True, type=Path)
    a = ap.parse_args()
    output, receipt = build(a.catalog)
    (ROOT / 'build/verification.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    print('CLOUD_BUILD_READY', output)
