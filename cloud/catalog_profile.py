"""Run-bound stage evidence; unsuccessful commands never sign success receipts."""
from pathlib import Path
import hashlib
import json
import os
import time


class MissingCountPolicy(ValueError):
    pass


def instrumented_environment(env, output, roots):
    """Activate per-Python-child counters without altering its source modules."""
    output = Path(output).absolute()
    hook = output / 'bootstrap'
    hook.mkdir(parents=True, exist_ok=True)
    probe = Path(__file__).with_name('catalog_read_probe.py').resolve()
    content = ('import importlib.util\n'
               + 'spec = importlib.util.spec_from_file_location("mc_json_probe", ' + repr(str(probe)) + ')\n'
               + 'probe = importlib.util.module_from_spec(spec)\n'
               + 'spec.loader.exec_module(probe)\nprobe.install()\n')
    (hook / 'sitecustomize.py').write_text(content, encoding='utf-8')
    return dict(env, MC_JSON_PROFILE_DIR=str(output),
                MC_JSON_PROFILE_ROOTS=json.dumps([str(Path(r).absolute()) for r in roots]),
                PYTHONPATH=os.pathsep.join(filter(None, [str(hook), env.get('PYTHONPATH', '')])))


def file_identity(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Input missing or symlinked')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def record_counts(path):
    """Explicit business units; never count schema keys as business records."""
    from minecraft.catalog.streaming import collection_counts
    path = Path(path)
    policies = {
        'server.json': {'cores':('cores',),'versions':('cores','*','versions'),
                        'offers':('cores','*','versions','*','offers'),
                        'all_build_references':('cores','*','versions','*','all_builds','*')},
        'render-contract.json': {'controls':('controls',),'routes':('routes',),
                                 'route_control_references':('routes','*')},
        'download_file_metadata.json': {'entries':('entries',),
                                         'descendants':('entries','*','descendant_files')},
        'editorial-content.json': {'routes':('routes',)},
        'ancillary-catalog.json': {'controls':('controls',)},
        'release_relations.json': {'groups':('groups',),'members':('groups','*','members')},
        'metadata.json': {'records':()},
        'markdown-style-headings.json': {'routes':(), 'headings':('*',)},
        'pages.json': {'routes':(), 'headings':('*','headings')},
        'wiki_content.json': {'pages':(), 'blocks':('*','blocks')},
        'wiki_version_images.json': {'pages':('pages',)},
        'compatibility.json': {'routes':('routes',)},
        'mcdwei.json': {'details':('details',),'fcl_versions':('fcl','versions'),
                        'axolotl_versions':('axolotl','versions'),'tools':('static','tools')},
        'source_contract.json': {'platforms':('platforms',),'bindings':('platforms','*','bindings'),
                                 'observations':('platforms','*','observations')},
        'resources.json': {'forge':('forge',),'neoforge':('neoforge',),
                           'fabric_loader':('fabric','loader'),'fabric_installer':('fabric','installer'),
                           'quilt_loader':('quilt','loader'),'quilt_installer':('quilt','installer'),
                           'iris':('iris',),'liteloader':('liteloader',),'optifine':('optifine',)},
    }
    if path.name == 'mcdl-upstream-20261026.json' and 'cache' in path.parts:
        policies[path.name] = {'resources':('*',)}
    elif path.name == 'snapshot.json.pending.json' and 'mcdwei-v2' in path.parts:
        policies[path.name] = {'details':('details',)}
    elif path.parent.name == 'snapshots' and path.parent.parent.name == 'repairs':
        snapshots = {
            'mcapks.json': {'records':('records',)},
            'static.json': {'pages':('pages',),'records':('records',)},
            'wiki.json': {'pages':('pages',),'entries':('entries',),
                          'source_inventory':('source_inventory',),'source_bindings':('source_bindings',)},
            'mobile.json': {'mcdl_records':('mcdl',),'mcpelife_records':('mcpelife',),
                            'mcdl_targets':('mcdl_targets',),'catpan_shares':('catpan','shares')},
        }
        if path.name in snapshots:policies[path.name]=snapshots[path.name]
    elif path.name == 'snapshot.json' and 'mcdwei-v2' in path.parts:
        policies[path.name] = {'details':('details',),'fcl_versions':('fcl','versions'),
                               'axolotl_versions':('axolotl','versions')}
    elif path.name == 'snapshot.json' and 'mcarc_static' in path.parts:
        policies[path.name] = {'pages':('pages',),'records':('records',)}
    elif path.name == 'files.json' and 'wiki-version-images' in path.parts:
        policies[path.name] = {'files':()}
    elif path.name == 'pages.json' and 'mcdl_probe' in path.parts:
        policies[path.name] = {'pages':()}
    elif path.name == 'pages.json' and 'wiki_builds' in path.parts:
        policies[path.name] = {'pages':()}
    elif path.name.startswith('github_') and 'server' in path.parts:
        policies[path.name] = {'records':()}
    elif ('cache' in path.parts or 'repairs' in path.parts) and path.name not in policies:
        policies[path.name] = {'top_level_container_items':()}
    for platform in ('java','android','ios','windows','edu_uwp','edu_win32','stardew'):
        policies[platform+'.json'] = {'versions':('versions',),'offers':('versions','*','offers'),
                                     'directories':('directories',)}
        if path.parent.name == 'compatibility':
            policies[platform+'.json'] = {'routes':('pages',)}
    policies['repair-report.json'] = {'adapters':('adapters',),
                                     'disposition_items':('adapters','*','*')}
    rules = policies.get(path.name)
    if rules is None:
        raise MissingCountPolicy('No registered record-count policy: '+path.name)
    counts = collection_counts(path,rules.values())
    if path.name == 'repair-report.json':
        pointer = rules['disposition_items']
        counts[pointer] = collection_counts(path,[pointer],container_type='array')[pointer]
    return {name:counts[pointer] for name,pointer in rules.items()
            if counts[pointer] or name!='all_build_references'}


def inventory_manifest(source, sources, catalog):
    """Yield a stable, value-free inventory with counts where a policy exists."""
    for row in inventory_inputs(source, sources, catalog):
        path = {'repository':Path(source), 'source-state':Path(sources),
                'canonical':Path(catalog)}[row['namespace']] / row['file']
        enriched = dict(row)
        if (path.suffix.lower() in ('.jsonc', '.xml') or
                (row['namespace'],row['file']) in {
                    ('repository','docs/assets/mcdwei/metadata.json'),
                    ('source-state','cache/stardew/versions.json')}):
            # The authored mcdwei asset is an old generated template, replaced
            # by build_mcdwei. Its quote grammar is not standard JSON. Preserve
            # and identify it as input evidence; never repair it in inventory.
            enriched.update(layout='opaque-preserved', record_counts=None,
                            format_policy='source bytes; no standard-JSON validity claim')
            yield enriched
            continue
        try:
            enriched['record_counts'] = record_counts(path)
        except MissingCountPolicy as error:
            if row['bytes'] > 2 * 1024**2:
                raise ValueError('Large inventory input lacks count policy: '
                                 + row['namespace'] + '/' + row['file']) from error
            enriched['record_counts'] = None
        yield enriched


def dependency_identity(files, policy):
    entries = {name: {'sha256': file_identity(path), 'bytes': Path(path).stat().st_size}
               for name, path in sorted(files.items())}
    return hashlib.sha256(_canonical({'files': entries, 'policy': policy}).encode()).hexdigest()


def reusable_receipt(receipt, dependency):
    if not receipt.get('success') or receipt.get('dependency_sha256') != dependency:
        return False
    outputs = receipt.get('outputs')
    if not isinstance(outputs, list) or not outputs:
        return False
    for row in outputs:
        path = Path(row['path'])
        try:
            if path.stat().st_size != row['bytes'] or file_identity(path) != row['sha256']:
                return False
        except (OSError, ValueError):
            return False
    return True


def inventory_inputs(source, sources, catalog):
    """Yield exact file identities. Unclassified large inputs fail closed.

    Values are never emitted. JSONC/XML are opaque fixed protocol bytes; JSON
    collection counts are delegated to the strict streaming inventory pass.
    """
    platforms = {'java', 'android', 'ios', 'windows', 'edu_uwp', 'edu_win32', 'stardew'}
    known = {
        'wiki_content.json': ('page', 'wiki/editorial', 'page'),
        'editorial-content.json': ('route', 'editorial/acceptance', 'route'),
        'compatibility.json': ('route', 'history/ore/audit', 'route'),
        'download_file_metadata.json': ('exact-url', 'metadata/facts/render', 'entries'),
        'render-contract.json': ('route+control-id', 'contracts/acceptance', 'controls'),
        'ancillary-catalog.json': ('namespace+owner', 'ancillary/contracts/audit', 'controls'),
        'repair-report.json': ('owner+disposition', 'repair/audit-evidence', 'evidence'),
        'server.json': ('core+version+offer', 'sync_server/server/audit', 'cores'),
        'resources.json': ('loader+owner', 'sync/resources', 'records'),
        'mcdwei.json': ('platform+literal-version', 'mcdwei/ancillary', 'details'),
        'source_contract.json': ('platform+record', 'source_refresh/audit', 'platforms'),
        'release_relations.json': ('group+member-id', 'release_identity/views', 'groups'),
        'release_identity_entries.json': ('platform+literal-identity', 'identity/adapters', 'records'),
        'wiki_version_images.json': ('page', 'wiki/version_images', 'pages'),
        'wiki_changelog.json': ('page', 'wiki/wikicontent', 'page'),
        'wolfe_mirrors.json': ('platform+identity', 'mirror/adapters', 'items'),
        'pages.json': ('route', 'legacy-heading-map/ore', 'routes'),
        'markdown-style-headings.json': ('route', 'markdown-style', 'routes'),
        'download_label_bindings.json': ('source-record', 'download-labels', 'bindings'),
    }
    for namespace, root in (('repository', Path(source)), ('source-state', Path(sources)),
                            ('canonical', Path(catalog))):
        if root.is_symlink() or not root.is_dir():
            raise ValueError('Inventory root must be a real directory')
        for parent, directories, names in os.walk(root, followlinks=False):
            if any((Path(parent) / d).is_symlink() for d in directories):
                raise ValueError('Symlinked inventory directory')
            excluded = {'.git', '.venv', '__pycache__'}
            if namespace == 'repository':
                excluded.add('build')
            directories[:] = sorted(d for d in directories if d not in excluded)
            for name in sorted(names):
                path = Path(parent) / name
                if path.suffix.lower() not in ('.json', '.jsonc', '.xml'):
                    continue
                if path.is_symlink():
                    raise ValueError('Symlinked inventory input')
                size = path.stat().st_size
                relative = path.relative_to(root).as_posix()
                policy = known.get(name)
                if path.stem in platforms:
                    policy = ('platform+version-id', 'platform compiler/renderer/audit', 'versions')
                if namespace == 'repository' and relative.startswith(('catalog/versions/', 'catalog/editorial/', 'catalog/compatibility/')):
                    policy = ('route+literal-identity', 'reviewed history/compiler', 'records')
                if namespace == 'repository' and relative == 'docs/assets/mcdwei/metadata.json':
                    policy = ('embedded application key', 'mcdwei asset generator/browser fetch', 'application records')
                if namespace == 'repository' and relative == 'inputs/baseline/pages.json':
                    policy = ('route+legacy-heading', 'Ore baseline/page audit', 'routes')
                if namespace == 'source-state':
                    snapshots = {
                        'cache/mcdl-upstream-20261026.json': ('resource_id', 'source_refresh/mcdl evidence', 'resources'),
                        'cache/mcdwei-v2/snapshot.json': ('platform+version', 'mcdwei collector/repair', 'versions'),
                        'cache/mcdwei-v2/snapshot.json.pending.json': ('platform+version', 'mcdwei pending validation', 'versions'),
                        'cache/wiki-version-images/files.json': ('wiki filename', 'wiki image collector', 'files'),
                        'cache/wiki_builds/pages.json': ('wiki page', 'wiki identity collector', 'pages'),
                        'cache/mcdl_probe/pages.json': ('resource_id', 'mcdl probe/repair', 'resources'),
                        'cache/mcarc_static/snapshot.json': ('platform+literal-version', 'source_refresh/static collector', 'versions'),
                        'repairs/snapshots/wiki.json': ('platform+wiki identity', 'source_repair/wiki_resolve', 'versions'),
                        'repairs/snapshots/static.json': ('platform+source identity', 'source_repair/static', 'versions'),
                        'repairs/snapshots/mobile.json': ('platform+source identity', 'source_repair/mobile', 'versions'),
                        'repairs/snapshots/mcapks.json': ('platform+literal-version', 'source_repair/mcapks', 'versions'),
                    }
                    policy = snapshots.get(relative, policy)
                    if relative.startswith('cache/server/'):
                        policy = ('provider+upstream exact key', 'sync_server response cache', 'provider records')
                if policy is None and size > 2 * 1024**2:
                    raise ValueError('Unclassified large JSON input: ' + namespace + '/' + relative)
                policy = policy or ('registered-small-namespace', 'requires consumer classification', 'schema-dependent')
                yield {'namespace': namespace, 'file': relative, 'bytes': size,
                       'sha256': file_identity(path), 'query_key': policy[0],
                       'producer_consumer': policy[1], 'count_unit': policy[2],
                       'record_count': None, 'parse_peak_rss_kib': None,
                       'runtime_read_count': None,
                       'layout': 'opaque-preserved' if path.suffix != '.json' else
                                 'keyed-parts' if size > 2 * 1024**2 else 'budgeted-single-candidate',
                       'classified': policy[1] != 'requires consumer classification'}


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def profile_command(command, *, cwd, env, output, timeout, cgroup_root, identity):
    from cloud.server_stage import run_stage
    started = time.monotonic()
    metrics = {}
    code = run_stage(command, cwd=cwd, env=env, timeout=timeout,
                     cgroup_root=cgroup_root, metrics=metrics)
    result = {'schema': 1, 'success': code == 0, 'returncode': code,
              'wall_seconds': round(time.monotonic() - started, 6),
              'identity': dict(identity),
              'dependency_sha256': hashlib.sha256(_canonical(identity).encode()).hexdigest(),
              'command': list(map(str, command)), 'metrics': metrics}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + '.next-' + str(os.getpid()))
    temporary.write_text(_canonical(result) + '\n', encoding='utf-8')
    os.replace(temporary, output)
    return result
