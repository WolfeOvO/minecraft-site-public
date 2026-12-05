"""Compile download controls as JSON data, independent of any HTML renderer."""
from collections import OrderedDict
from copy import deepcopy

from .compile import digest
from ..model import split_provider
from ..config import ARCH_LABEL


def plan_version(version,registry):
    """One explicit data owner for every visible control or excluded offer."""
    entries=OrderedDict();excluded=[]
    for offer in version['offers']:
        if not offer['catalog_visible']:
            excluded.append({'offer_id':offer['offer_id'],'reason':offer['catalog_status']})
            continue
        source=offer['source_id']
        label=registry[source]['label']
        legacy=offer.get('legacy_presentation') or {}
        provider,variant=split_provider(source,offer)
        provider=offer.get('catalog_provider',provider)
        variant=offer.get('catalog_variant',variant)
        arch=offer.get('catalog_arch',offer.get('arch') or '')
        path=list(legacy.get('ancestors') or [])
        if not path:
            path=[label]
            if arch:
                path.append(ARCH_LABEL.get(arch,arch))
            if offer.get('scope') in ('directory','folder'):
                path.append('全版本目录')
            if provider:path.append(provider)
            if variant:path.append(variant)
        if not path or path[0]!=label:
            raise ValueError('Presentation conflicts with source ownership')
        href=offer.get('catalog_target') or offer['url']
        key=(source,tuple(path),href,offer['count_key'],digest(offer.get('delivery_options') or []))
        text=(offer.get('catalog_label') or legacy.get('label') or offer.get('rawVersion')
              or (offer.get('source_identity') or {}).get('raw_version')
              or (version['v'] if offer.get('kind')=='direct' else '下载'))
        entry=entries.setdefault(key,{
            'presentation_id':'presentation:'+digest([version['version_id'],key]),
            'source_id':source,'path':path,'href':href,'count_key':offer['count_key'],
            'label':str(text),'kind':offer.get('catalog_kind') or offer.get('kind') or 'page',
            'scope':offer.get('catalog_scope') or offer.get('scope') or 'source_entry','arch':arch,
            'variant':offer.get('variant') or variant,'provider':offer.get('provider') or '',
            'access':offer.get('access') or 'unknown','offer_ids':[],
            'evidence_level':offer['evidence_level'],'evidence_refs':[],
            'delivery_options':deepcopy(offer.get('delivery_options') or []),
            'password':offer.get('password') or '',
            'file_facts':[],
        })
        entry['offer_ids'].append(offer['offer_id'])
        entry['evidence_refs'].extend(offer['evidence_refs'])
        facts=offer.get('catalog_file_facts')
        if facts and facts not in entry['file_facts']:entry['file_facts'].append(deepcopy(facts))
    for entry in entries.values():
        entry['offer_ids']=sorted(set(entry['offer_ids']))
        entry['evidence_refs']=sorted(set(entry['evidence_refs']))
    result={'version_id':version['version_id'],'entries':list(entries.values()),
            'excluded':sorted(excluded,key=lambda x:x['offer_id'])}
    return result


def clear_wiki_only(version):
    """A version that renders download controls is not a package-less wiki entry.

    Placeholders are marked wiki_only while the state still has no offers; a
    later directory/editorial source can attach real controls, and the page must
    render them instead of claiming 暂无安装包 (WOLFE-70).
    """
    if (version.get('presentation') or {}).get('entries'):
        meta=version.get('meta')
        if isinstance(meta,dict):
            meta.pop('wiki_only',None)
    return version
