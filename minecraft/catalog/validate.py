"""Schema plus independent semantic validation; no network or renderer imports."""
from pathlib import Path
import json
from functools import lru_cache

from .compile import revision_for,url_status,version_identity


@lru_cache(maxsize=1)
def validator():
    from jsonschema import Draft202012Validator
    path=Path(__file__).resolve().parents[2]/'schemas/catalog-v1.schema.json'
    schema=json.loads(path.read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_document(document,*,revision=None):
    errors=sorted(validator().iter_errors(document),key=lambda e:str(list(e.absolute_path)))
    if errors:
        error=errors[0]
        raise ValueError('Catalog schema '+str(list(error.absolute_path))+': '+error.message)
    if (revision if revision is not None else revision_for(document))!=document['revision']:
        raise ValueError('Catalog revision differs from its contents')
    versions=set();offers=set();registry=document['source_registry']
    for version in document['versions']:
        ident=version['version_id']
        if ident in versions or ident!=version_identity(document['device'],version):
            raise ValueError('Duplicate or conflicting version identity')
        versions.add(ident)
        for offer in version['offers']:
            if offer['offer_id'] in offers:
                raise ValueError('Duplicate offer identity')
            offers.add(offer['offer_id'])
            if offer['version_id']!=ident:
                raise ValueError('Offer belongs to another version')
            if offer['source_id']!=offer['source'] or offer['source_id'] not in registry:
                raise ValueError('Unregistered source ownership')
            if offer['catalog_visible'] and url_status(offer['url'])!='eligible':
                raise ValueError('Visible download has an invalid or temporary target')
            for option in offer.get('delivery_options') or []:
                if (not isinstance(option,dict) or not option.get('label')
                        or url_status(option.get('url'))!='eligible'):
                    raise ValueError('Invalid declared delivery option')
        plan=version.get('presentation')
        if plan is not None:
            by_id={o['offer_id']:o for o in version['offers']}
            accounted=[];presentation_ids=set()
            if plan.get('version_id')!=ident:
                raise ValueError('Presentation belongs to another version')
            for row in plan.get('entries',[]):
                if not row.get('offer_ids') or row.get('presentation_id') in presentation_ids:
                    raise ValueError('Missing or duplicate presentation ownership')
                presentation_ids.add(row.get('presentation_id'))
                for owner in row['offer_ids']:
                    offer=by_id.get(owner)
                    if (offer is None or not offer['catalog_visible'] or row.get('source_id')!=offer['source_id']
                            or row.get('href')!=(offer.get('catalog_target') or offer['url'])
                            or row.get('count_key')!=offer['count_key']):
                        raise ValueError('Presentation target or identity has no matching offer')
                    if (row.get('delivery_options') or [])!=(offer.get('delivery_options') or []):
                        raise ValueError('Presentation has undeclared delivery options')
                    if not row.get('path') or row['path'][0]!=registry[offer['source_id']]['label']:
                        raise ValueError('Presentation has conflicting source ancestry')
                    accounted.append(owner)
            for row in plan.get('excluded',[]):
                offer=by_id.get(row.get('offer_id'))
                if offer is None or offer['catalog_visible'] or row.get('reason')!=offer['catalog_status']:
                    raise ValueError('Invalid excluded offer disposition')
                accounted.append(offer['offer_id'])
            if len(accounted)!=len(set(accounted)) or set(accounted)!=set(by_id):
                raise ValueError('Presentation does not account for every offer exactly once')
    return document
