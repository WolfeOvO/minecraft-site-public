"""Explicit shared-source layouts; no filename-guess fallback for large JSON."""
from pathlib import Path
import json

from .json_spool import JsonSpool
from .streaming import read_metadata


TREE_NAMES=frozenset(('wiki_content.json','wiki_changelog.json','wiki_version_images.json',
    'download_file_metadata.json','release_relations.json','release_identity_entries.json',
    'repair-report.json','source_contract.json','server.json','resources.json','mcdwei.json',
    'editorial-content.json','ancillary-catalog.json','render-contract.json','compatibility.json',
    'wiki_identity_bindings.json'))
SMALL_NAMES=frozenset(('atomlib.json','catalog-policy.json','catalog.json','catpan_stats.json',
    'download_file_metadata.coverage.json','download_file_metadata.progress.json',
    'download_file_metadata.status.json','editorial-links.json','editorial-templates.json',
    'game_history.json','java_archive_groups.json','latest-projections.json','latest_releases.json',
    'launchers-effective.json','launchers.json','launchers_extra.json','launchers_policy.json',
    'legacy_download_routes.json','logos.json','mcappx_landing.json','mcdl_file_identities.json',
    'mcdwei-coverage.json','published-routes.json','route-aliases.json','search-projections.json',
    'source-registry.json','spectro_platforms.json','update_names.json','wiki_article_bindings.json',
    'wiki_artwork.json','wiki_channels.json','wiki_content_retry.json','wiki_dates.json','wiki_dev.json',
    'wiki_history.json','wiki_identity_provenance.json','wiki_pages.json','wiki_record_dates.json',
    'wiki_release_builds.json','wiki_update_links.json','wolfe_mirrors.json'))


def write_shared_inputs(data,spool,writer,*,names):
    """Preserve declared raw source bytes semantically; no ancillary compilation.

    This importer does not claim that raw namespaces are ready for publication:
    download-owning namespaces must still run their control compilers. A caller
    chooses explicit input names rather than accidentally treating a directory
    glob of raw files as a completed canonical snapshot.
    """
    data=Path(data);tree=JsonSpool(spool);completed=[]
    wiki_index='wiki-normalized-owner'
    for name in names:
        if name not in TREE_NAMES|SMALL_NAMES:
            raise ValueError('Unregistered shared input: '+str(name))
        path=data/name
        if name in SMALL_NAMES:
            value=read_metadata(path,exclude=())
            writer.write_small_payload(name,value)
        else:
            namespace='shared-source:'+name
            node=tree.import_file(namespace,path)
            if name in ('wiki_content.json','wiki_changelog.json','wiki_version_images.json'):
                owners=tree.child(node,'pages') if name=='wiki_version_images.json' else node
                for key,_ in tree.children(owners):
                    normalized=' '.join(key.replace('_',' ').split())
                    token=json.dumps([name,normalized],ensure_ascii=False,separators=(',',':'))
                    if spool.contains(wiki_index,token):
                        # _index uses first owner; image normalization uses last.
                        if name=='wiki_version_images.json':spool.replace(wiki_index,token,key)
                    else:spool.put(wiki_index,token,key)
            writer.write_tree_payload(name,tree,node)
        completed.append(name)
    if any(name in names for name in ('wiki_content.json','wiki_changelog.json','wiki_version_images.json')):
        writer.write_payload_records('wiki-lookup.json',spool.iter_items(wiki_index),metadata={})
    return {'success':True,'scope':'declared shared input import only; not publication acceptance',
            'namespaces':completed}
