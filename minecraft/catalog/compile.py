"""Pure canonical record compilation; callers own input and publication I/O."""
from copy import deepcopy
import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit

from ..counter import key_for

SCHEMA=1
# Capture clocks are provenance, not identity. No version/file fact is removed.
CLOCKS=frozenset(('generated','generated_at','captured_at','retrieved_at','fetched_at',
                 'last_attempt_at','last_success_at','duration_s','elapsed_s'))
SIGNED_QUERY=frozenset(('auth_key','signature','x-amz-signature','x-goog-signature',
                       'p1','p2','p3','p4','expires'))


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def semantic(value):
    if isinstance(value,dict):
        return {k:semantic(v) for k,v in value.items() if k not in CLOCKS}
    if isinstance(value,list):
        return [semantic(v) for v in value]
    return value


def url_status(value):
    if not isinstance(value,str) or not value or value!=value.strip() or any(ord(c)<33 for c in value) or '\\' in value:
        return 'invalid'
    try:
        parsed=urlsplit(value)
        if parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username or parsed.password:
            return 'invalid'
        parsed.port
        query={k.lower() for k in parse_qs(parsed.query,keep_blank_values=True)}
    except ValueError:
        return 'invalid'
    if query & SIGNED_QUERY:
        return 'temporary_signed'
    return 'eligible'


def version_identity(platform,version):
    """A raw identity is platform-local, never a display-normalized version."""
    raw=version.get('v')
    if not isinstance(raw,str) or not raw:
        raise ValueError('Missing literal version identity')
    if version.get('device',platform)!=platform:
        raise ValueError('Cross-platform version identity')
    return 'version:'+digest([platform,raw])


def offer_identity(platform,raw,offer):
    """Explicit upstream IDs survive target changes; fallback locators are frozen.

    A source without a primary key cannot prove a new URL is the same record.
    Such a change is a new observation until reviewed identity mapping says so.
    """
    source=offer['source']
    declared=offer.get('source_record_id')
    own=offer.get('source_identity') or {}
    reference=offer.get('source_ref') or {}
    primary=declared or own.get('record_id') or reference.get('record_id')
    dimensions=[offer.get('provider',''),offer.get('arch',''),offer.get('variant',''),
                offer.get('artifact',''),offer.get('scope',''),offer.get('note','')]
    locator=['upstream',primary,dimensions] if primary else ['locator',offer.get('url'),dimensions]
    return 'offer:'+digest([platform,raw,source,locator])


def revision_for(document):
    """Canonical sorting makes independent input enumeration deterministic."""
    # Serialize one top-level array element at a time with the C JSON encoder.
    # This retains legacy bytes without either copying the full platform tree or
    # invoking json.dumps separately for every scalar in millions of records.
    def clean(value):
        if isinstance(value,dict):
            changed=False;result={}
            for key,item in value.items():
                if key in CLOCKS:
                    changed=True
                    continue
                cleaned=clean(item)
                changed|=cleaned is not item
                result[key]=cleaned
            return result if changed else value
        if isinstance(value,list):
            result=[];changed=False
            for item in value:
                cleaned=clean(item)
                changed|=cleaned is not item
                result.append(cleaned)
            return result if changed else value
        return value
    def chunks():
        yield '{'
        first=True
        for key in sorted(document):
            if key in CLOCKS or key=='revision':continue
            if not first:yield ','
            first=False
            yield canonical(key)
            yield ':'
            value=document[key]
            if isinstance(value,list):
                yield '['
                for index,item in enumerate(value):
                    if index:yield ','
                    yield canonical(clean(item))
                yield ']'
            else:
                yield canonical(clean(value))
        yield '}'
    result=hashlib.sha256()
    buffer=[];size=0
    for chunk in chunks():
        buffer.append(chunk);size+=len(chunk)
        if size>=65536:
            result.update(''.join(buffer).encode());buffer=[];size=0
    if buffer:result.update(''.join(buffer).encode())
    return result.hexdigest()


def compile_document(document,registry,*,in_place=False):
    """Return a standalone catalog without mutating a source document.

    Raw fields remain available for evidence and source-specific editorial facts.
    Only catalog_visible records are eligible for a later presentation compiler;
    eligibility is metadata, not a network/file verification claim.
    """
    if document.get('catalog_kind')=='canonical-downloads':
        from .validate import validate_document
        validate_document(document)
        if any(name not in registry or registry[name]!=entry
               for name,entry in document['source_registry'].items()):
            raise ValueError('Catalog source registry changed')
        return document if in_place else deepcopy(document)
    result=document if in_place else deepcopy(document)
    platform=result.get('device')
    if not isinstance(platform,str) or not platform:
        raise ValueError('Missing platform namespace')
    if not isinstance(result.get('versions'),list):
        raise ValueError('versions must be an array')
    versions=[];seen_versions=set()
    for version in result['versions']:
        ident=version_identity(platform,version)
        if ident in seen_versions:
            raise ValueError('Duplicate literal version identity')
        seen_versions.add(ident)
        version['version_id']=ident
        version['device']=platform
        offers=[];seen_offers={}
        for original in version.get('offers') or []:
            offer=deepcopy(original)
            source=offer.get('source')
            if source not in registry:
                raise ValueError('Unregistered source: '+str(source))
            ident_offer=offer_identity(platform,version['v'],offer)
            status=url_status(offer.get('url'))
            if status=='eligible' and offer.get('catalog_status') in ('unresolved','withdrawn','duplicate_source_landing'):
                if not offer.get('catalog_policy'):
                    raise ValueError('Excluded source target requires an explicit policy')
                status=offer['catalog_status']
            # Existing published keys are opaque, even if target projection differs.
            count_key=offer.get('count_key') or key_for(offer.get('count_url') or offer.get('url') or '')
            if not re.fullmatch(r'[0-9a-f]{16}',count_key):
                raise ValueError('Invalid opaque count key')
            offer.update(offer_id=ident_offer,version_id=ident,source_id=source,
                         source_record_id=offer.get('source_record_id') or 'record:'+digest(
                             [platform,version['v'],source,ident_offer]),
                         count_key=count_key,catalog_status=status,
                         catalog_visible=status=='eligible' and offer.get('catalog_visible',True),
                         evidence_level=offer.get('evidence_level') or 'retained_source_metadata')
            proof=offer.get('evidence_refs') or ['evidence:'+digest(semantic(original))]
            if not isinstance(proof,list) or not proof or not all(isinstance(x,str) and x for x in proof):
                raise ValueError('Missing evidence references')
            offer['evidence_refs']=sorted(set(proof))
            previous=seen_offers.get(ident_offer)
            if previous is not None:
                # Exact duplicate observations are represented explicitly, not lost.
                if semantic(previous['record'])!=semantic(offer):
                    raise ValueError('Conflicting observations for stable offer identity')
                previous['count']+=1
                continue
            seen_offers[ident_offer]={'record':offer,'count':1}
            offers.append(offer)
        for offer in offers:
            offer['observation_count']=seen_offers[offer['offer_id']]['count']
        version['offers']=sorted(offers,key=lambda o:o['offer_id'])
        version['sources']=sorted({o['source_id'] for o in offers})
        version['offer_count']=len(offers)
        version['providers']=sorted({o.get('provider') or '' for o in offers})
        versions.append(version)
    result['schema_version']=SCHEMA
    result['catalog_kind']='canonical-downloads'
    result['versions']=sorted(versions,key=lambda v:v['version_id'])
    result['source_registry']={name:deepcopy(registry[name]) for name in sorted(
        {o['source_id'] for v in versions for o in v['offers']})}
    result['revision']=revision_for(result)
    return result
