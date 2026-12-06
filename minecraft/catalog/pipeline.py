"""Explicit source snapshot -> sealed JSON directory. No page generation."""
from copy import deepcopy
from pathlib import Path
import json

from .adapters import prepare_platform
from .compile import compile_document,revision_for
from .migrate import merge_history
from .presentation import plan_version,clear_wiki_only
from .store import write_snapshot
from .validate import validate_document
from .targets import resolve_targets
from .views import attach_views
from .delivery import attach_options,load_policy
from .ancillary import compile_payloads
from .facts import attach_facts
from .bounded_pipeline import compile_snapshot_v2

PLATFORMS=('java','android','ios','windows','edu_uwp','edu_win32','stardew')


def compile_summary(source,documents,*,in_place=False):
    result=source if in_place else deepcopy(source)
    for platform,document in documents.items():
        groups=set();display=0
        for version in document['versions']:
            group=(version.get('catalog_view') or {}).get('group_id')
            if not group or group not in groups:display+=1
            if group:groups.add(group)
        result.setdefault('devices',{}).setdefault(platform,{}).update(
            count=len(document['versions']),display_count=display)
    return result


def compile_snapshot(data,destination,registry,*,platforms=PLATFORMS,history=(),compatibility=None,editorial=None):
    """Commit a fully validated catalog; source files are never modified.

    The caller must use a fresh destination. A failed platform leaves no manifest,
    so an incomplete candidate cannot be opened as a usable CatalogStore.
    """
    data=Path(data);destination=Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError('Fresh catalog destination required')
    documents={};receipts={}
    from .editorial import compile_editorial
    from ..wiki_private_fixes import repair_cache
    wiki_path=data/'wiki_content.json'
    wiki_content=repair_cache(json.loads(wiki_path.read_text()))if wiki_path.is_file()else {}
    editorial={route:compile_editorial(document,wiki_content)for route,document in (editorial or {}).items()}
    del wiki_content
    landing_path=data/'mcappx_landing.json'
    landing=json.loads(landing_path.read_text()) if landing_path.is_file() else {}
    for platform in platforms:
        print('CATALOG_STAGE',platform,'prepare',flush=True)
        source=json.loads((data/(platform+'.json')).read_text())
        prepared=prepare_platform(platform,source,data,in_place=True)
        del source
        merged,migration=merge_history(prepared,history,registry,in_place=True)
        del prepared
        if migration['unresolved']:
            raise ValueError('Unresolved historical catalog records: '+str(migration['unresolved'][:5]))
        from .migrate import raw_routes
        for route,version in raw_routes(merged).items():
            if editorial and route in editorial:
                version['catalog_editorial']=deepcopy(editorial[route])
            if compatibility and route in compatibility.get('routes',{}):
                version['catalog_compatibility']=deepcopy(compatibility['routes'][route])
        merged['versions']=[resolve_targets(v,landing,in_place=True) for v in merged['versions']]
        merged=attach_options(merged,load_policy(),in_place=True)
        metadata=data/'download_file_metadata.json'
        merged=attach_facts(merged,json.loads(metadata.read_text()) if metadata.is_file() else {},in_place=True)
        canonical=compile_document(merged,registry,in_place=True)
        del merged
        from .metadata_controls import attach_metadata_controls
        canonical['versions']=[attach_metadata_controls(version,landing,in_place=True)
                               for version in canonical['versions']]
        print('CATALOG_STAGE',platform,'records',len(canonical['versions']),flush=True)
        for version in canonical['versions']:
            version['presentation']=plan_version(version,canonical['source_registry'])
            clear_wiki_only(version)
        attach_views(canonical,data,compute_revision=False)
        canonical['revision']=revision_for(canonical)
        validate_document(canonical,revision=canonical['revision'])
        documents[platform]=canonical
        print('CATALOG_STAGE',platform,'validated',flush=True)
        receipts[platform]={'versions':len(canonical['versions']),
            'offers':sum(len(v['offers']) for v in canonical['versions']),
            'presentations':sum(len(v['presentation']['entries']) for v in canonical['versions']),
            'excluded':sum(len(v['presentation']['excluded']) for v in canonical['versions']),
            'revision':canonical['revision'],'migration':migration}
    payloads={p.name:json.loads(p.read_text()) for p in sorted(data.glob('*.json'))
              if p.stem not in PLATFORMS}
    payloads['catalog.json']=compile_summary(payloads.get('catalog.json') or {},documents,in_place=True)
    from .history import merge_fcl_history
    # Payloads were just loaded into this compiler and are not shared with the
    # caller. Reuse that owned tree instead of copying hundreds of MB at every
    # transformation; the default APIs remain non-mutating for other callers.
    payloads=merge_fcl_history(payloads,json.loads((Path(__file__).resolve().parents[2]/'catalog/fcl-history.json').read_text()),in_place=True)
    declared=json.loads((Path(__file__).resolve().parents[2]/'catalog/source-registry.json').read_text())
    payloads=compile_payloads(payloads,declared['ancillary_sources'],load_policy(),in_place=True)
    for document in documents.values():
        for version in document['versions']:
            payloads['ancillary-catalog.json']['controls'].extend(version.get('catalog_metadata_controls') or [])
    payloads['catalog-policy.json']=load_policy()
    payloads['source-registry.json']=declared
    from .editorial_links import compile_links,render_links
    # All editorial targets are frozen before generation. The text template
    # contains references only; no renderer reads a mutable target from prose.
    templates={}
    editorial_links=compile_links(json.loads((Path(__file__).resolve().parents[2]/'catalog/editorial-links.json').read_text()))
    for path in sorted((Path(__file__).resolve().parents[2]/'content/minecraft/catalog').glob('*.md')):
        text=path.read_text()
        render_links(text,path.stem,editorial_links)
        templates[path.stem]=text
    payloads['editorial-links.json']=editorial_links
    payloads['ancillary-catalog.json']['controls'].extend(row['catalog_control'] for row in editorial_links['records'] if 'catalog_control' in row)
    payloads['editorial-templates.json']={'schema_version':1,'templates':templates}
    payloads['editorial-content.json']={'schema_version':1,'routes':editorial or {}}
    if compatibility is not None:payloads['compatibility.json']=compatibility
    from .contracts import compile_contracts
    payloads.update(compile_contracts(documents,payloads))
    from .route_aliases import compile_aliases
    aliases=json.loads((Path(__file__).resolve().parents[2]/'catalog/route-aliases.json').read_text())
    payloads=compile_aliases(aliases,documents,payloads,in_place=True)
    payloads['published-routes.json']=json.loads((Path(__file__).resolve().parents[2]/'catalog/published-routes.json').read_text())
    manifest=write_snapshot(destination,documents,payloads=payloads)
    return {'success':True,'revision':manifest['revision'],'platforms':receipts}
