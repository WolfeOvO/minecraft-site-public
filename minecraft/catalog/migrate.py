"""One-time structured import of frozen historical download observations.

Input is an audited extraction, not HTML. The renderer never imports this module.
A historical observation proves only prior publication, never package equality.
"""
from copy import deepcopy
import re
from urllib.parse import urlsplit

from .compile import digest,url_status
from ..model import major_for,major_slug,version_slug

_ARCH={'ARMv7':'armeabi-v7a','ARMv8':'arm64-v8a','ARM64':'arm64','x64':'x64','x86':'x86'}


def raw_routes(document):
    buckets={};platform=document['device']
    for version in document['versions']:
        buckets.setdefault(version_slug(version['v']),[]).append(version['v'])
    slugs={}
    import hashlib
    for base,names in buckets.items():
        names=sorted(set(names),key=lambda n:(not bool(re.fullmatch(r'[0-9A-Za-z._+-]+',n)),len(n),n))
        for n,name in enumerate(names):
            slugs[name]=base if n==0 else base+'--raw-'+hashlib.sha256(name.encode()).hexdigest()[:10]
    return {'download/'+platform+'/'+major_slug(major_for(platform,v['v']))+'/'+slugs[v['v']]+'/index.html':v
            for v in document['versions']}


def merge_history(document,observations,registry,*,in_place=False,route_owners=None,contains_raw=None):
    """Return a detached document plus an explicit, fail-closed disposition ledger."""
    result=document if in_place else deepcopy(document);platform=result['device']
    routes=raw_routes(result) if route_owners is None else route_owners
    source_names={row['label']:name for name,row in registry.items()}
    if len(source_names)!=len(registry):
        raise ValueError('Source labels must identify a unique registry member')
    receipt={'observations':0,'already_owned':0,'added':0,'unresolved':[],'versions_added':[]}
    for page in observations:
        route=page['route']
        if not route.startswith('download/'+platform+'/'):
            continue
        version=routes.get(route)
        if version is None:
            # Only an explicit extraction from the historical title can create an
            # identity. Never reverse a slug or infer a package from a neighbor.
            raw=page.get('raw_version')
            channel=page.get('channel')
            if not raw or channel not in ('release','beta','preview','snapshot','old','special','unknown'):
                receipt['unresolved'].append({'route':route,'reason':'historical_owner_unresolved'})
                continue
            if (contains_raw(raw) if contains_raw is not None else any(v['v']==raw for v in result['versions'])):
                receipt['unresolved'].append({'route':route,'reason':'historical_route_identity_collision'})
                continue
            version={'v':raw,'device':platform,'channel':channel,'channels':[channel],
                     'released':'','meta':{'legacy_publication_only':True},'sources':[],'offers':[],
                     'catalog_route':route,'historical_evidence':{'route':route,'sha256':page['sha256']}}
            result['versions'].append(version);routes[route]=version
            receipt['versions_added'].append(raw)
        for row in page['channels']:
            if not row.get('count_key'):
                continue  # A navigation button is not a historical download.
            receipt['observations']+=1
            source=source_names.get(row['source'])
            if source is None:
                receipt['unresolved'].append({'route':route,'reason':'unregistered_historical_source',
                                              'source_label':row['source']})
                continue
            ancestry=row.get('ancestors') or []
            arches={_ARCH[name] for name in ancestry if name in _ARCH}
            if len(arches)>1:
                receipt['unresolved'].append({'route':route,'reason':'conflicting_historical_architecture'})
                continue
            arch=next(iter(arches),'')
            candidates=[o for o in version['offers'] if o.get('source')==source and o.get('url')==row['href']
                        and (not arch or o.get('arch','')==arch)
                        and (not o.get('legacy_presentation') or
                             o['legacy_presentation'].get('ancestors')==list(ancestry))]
            existing=next((o for o in candidates if o.get('count_key')==row['count_key']),None)
            if existing is None and len(candidates)==1 and not candidates[0].get('count_key'):
                existing=candidates[0]
            proof=row.get('publication_evidence') or {}
            evidence_sha=proof.get('sha256')or page['sha256']
            witness={'route':route,'publication_sha256':evidence_sha,
                     'ancestors':list(ancestry),'count_key':row['count_key']}
            if proof:witness['publication_commit']=proof['commit']
            if existing is not None:
                existing['count_key']=row['count_key']
                existing.setdefault('legacy_presentation',{'ancestors':list(ancestry),
                    'label':re.sub(r'\s+[\d,]+$','',row.get('label',''))})
                proofs=existing.setdefault('historical_observations',[])
                if witness not in proofs:proofs.append(witness)
                receipt['already_owned']+=1
                continue
            directory=any(x in ('全版本目录','整分支目录') for x in ancestry)
            source_entry={'source':source,'url':row['href'],'count_key':row['count_key'],
                'kind':'directory' if directory else 'page','scope':'directory' if directory else 'source_entry',
                'arch':'' if directory else arch,'provider':ancestry[-1] if len(ancestry)>1 else row['source'],
                'evidence_level':'legacy_publication_only','source_record_id':'legacy:'+digest(
                    [route,source,row['href'],ancestry,row['count_key']]),
                'historical_observations':[witness],
                'evidence_refs':['publication:'+evidence_sha],
                'legacy_presentation':{'ancestors':list(ancestry),'label':re.sub(r'\s+[\d,]+$','',row.get('label',''))}}
            # No extension/URL-shape guess changes unknown scope into file scope.
            version['offers'].append(source_entry)
            receipt['added']+=1
        version['sources']=sorted({o['source'] for o in version['offers']})
        version['offer_count']=len(version['offers'])
    return result,receipt
