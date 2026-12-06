"""Bind object metadata to source records before presentation is compiled.

These are source/local observations, not network reachability or package-content
verification. No HTML is stored in the catalog and no mutable global cache is
read by this adapter.
"""
from copy import deepcopy
from ..file_metadata import source_item,clean_name


def attach_facts(document,metadata,*,in_place=False):
    result=document if in_place else deepcopy(document)
    entries=metadata.get('entries',metadata)
    for version in result['versions']:
        for offer in version.get('offers') or []:
            own=source_item(offer)
            saved=entries.get(offer.get('url') or '') or {}
            conflicts=saved.get('conflicts') or []
            if (saved.get('network_success') or saved.get('local_evidence')) and not (
                    not saved.get('network_success') and 'object_binding' in conflicts):
                observed=saved.get('item') or {}
                if observed.get('type') in ('folder','collection'):
                    own=deepcopy(observed)
                elif own.get('type')=='file' and observed.get('type')=='file':
                    for field in ('name','size','modified','created'):
                        value=observed.get(field)
                        if value not in (None,'') and (saved.get('network_success') or field not in conflicts):
                            own[field]=deepcopy(value)
            identity=offer.get('source_identity') or offer.get('identity') or {}
            raw=(identity.get('raw_version') or (offer.get('source_ref') or {}).get('raw_version')
                 or (offer.get('upstream') or {}).get('raw_version') or offer.get('rawVersion') or '')
            offer['catalog_file_facts']={'item':own,'raw_version':raw,
                'files_ref':{'payload':'download_file_metadata.json','url':offer.get('url') or ''},
                'tree_complete':bool(saved.get('tree_complete')),
                'status':saved.get('status') or '',
                'network_observed':bool(saved.get('network_success')),
                'conflicts':deepcopy(conflicts),
                'directory_matches':deepcopy(offer.get('directory_matches') or
                                             ([offer['directory_match']] if offer.get('directory_match') else []))}
    return result
