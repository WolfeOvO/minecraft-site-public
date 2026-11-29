"""Explicit immutable archive evidence adapter. No numeric owner guess or IO."""
from copy import deepcopy
from urllib.parse import urlsplit,unquote
import re

def validate(row):
    dev=row['platform'];key=row['target_raw_card'];o=row['offer'];raw=o.get('source_metadata')or{};art=raw.get('artifact')or{}
    if dev not in ('java','ios')or not key or o.get('rawVersion')!=raw.get('version') or key not in (raw.get('version'), str(raw.get('version'))+' [Omniarchive]'):
        raise ValueError('raw_identity_mismatch')
    if o.get('source')!=('omniarchive'if dev=='java'else 'iaarchive'):
        raise ValueError('source_contract_mismatch')
    if (not isinstance(o.get('size'),int)or isinstance(o['size'],bool)or o['size']<=0
        or o.get('checksum_type')!='sha1'or not re.fullmatch('[0-9a-f]{40}',o.get('checksum',''))
        or art.get('url')!=o.get('url')or art.get('size')!=o['size']or art.get('sha1')!=o['checksum']):
        raise ValueError('artifact_metadata_mismatch')
    u=urlsplit(o['url'])
    if u.scheme!='https'or u.hostname!=('vault.omniarchive.uk'if dev=='java'else 'archive.org'):
        raise ValueError('unapproved_archive_host')
    if dev=='java':
        if unquote(u.path).rsplit('/',1)[-1]!=raw.get('source_file_name')or not raw.get('metadata_url')or not raw.get('listing_page'):
            raise ValueError('missing_inventory_binding')
    elif (raw.get('package')!='com.mojang.minecraftpe'or raw.get('info_plist',{}).get('CFBundleShortVersionString')!=key
          or not raw.get('central_directory_complete')or not raw.get('range_calls')):
        raise ValueError('missing_ios_package_identity')
    if raw not in row.get('source_records',[]):raise ValueError('raw_record_missing')
    return dev,key,o,raw

def apply(docs,snapshot):
    out=deepcopy(docs);added=0;cards=0;seen=set()
    for row in snapshot['rows']:
        dev,key,o,raw=validate(row);token=(dev,key,o['source'],o['url'])
        if token in seen:raise ValueError('duplicate_increment_identity')
        seen.add(token);versions=out[dev]['versions'];matches=[v for v in versions if v['v']==key]
        if len(matches)>1:raise ValueError('duplicate_target_raw_card')
        if not matches:
            if not row.get('create_card')or dev!='java':raise ValueError('explicit_target_missing')
            channel='special'if raw.get('type')=='april-fools'else 'old'if raw.get('phase')in ['alpha','beta','classic','indev','infdev']else raw.get('type')
            if channel not in ['special','old','snapshot','release']:raise ValueError('unsupported_archive_channel')
            v={'v':key,'device':dev,'channel':channel,'channels':[channel],'released':'','notes':'','meta':{},'sources':[],'offers':[],'size':o['size']}
            v['meta']['archive_contract']={'source':'omniarchive','raw_version':raw['version'],'phase':raw['phase'],'type':raw['type'],'independent_of_mojang_manifest':True,'evidence':deepcopy(raw)}
            versions.append(v);cards+=1
        else:v=matches[0]
        existing=[x for x in v.get('offers',[])if x.get('source')==o['source']and x.get('url')==o['url']]
        if existing:
            if len(existing)!=1 or existing[0]!=o:raise ValueError('existing_archive_offer_conflict')
            continue
        if row.get('create_card')and matches:
            raise ValueError('existing_raw_card_conflict')
        v.setdefault('offers',[]).append(deepcopy(o));added+=1
        if o['source']not in v.setdefault('sources',[]):v['sources'].append(o['source'])
        meta=v.setdefault('meta',{}).setdefault(o['source'],{});records=meta.setdefault('records',[])
        for record in row['source_records']:
            if record not in records:records.append(deepcopy(record))
        v['offer_count']=len(v['offers']);v['providers']=sorted({x.get('provider','')for x in v['offers']})
    return out,{'added_offers':added,'added_java_cards':cards,'evidence_policy':'public inventory/metadata or recorded IPA range identity; no full hash/signature/runtime assertion'}


def update_catalog(catalog, docs, snapshot):
    """Retained evidence only: adjust counts, never invent source health/freshness."""
    out=deepcopy(catalog)
    rows=out.setdefault('sources',[])
    for key in ('iaarchive','omniarchive'):
        count=sum(any(o.get('source')==key for o in v.get('offers',[]))
                  for doc in docs.values() for v in doc.get('versions',[]))
        old=next((r for r in rows if r.get('key')==key),None)
        if old is None:
            if key=='iaarchive':raise ValueError('missing_existing_iaarchive_catalog_source')
            rows.append({'key':key,'name':'Omniarchive 历史保存库','homepage':'https://omniarchive.net/',
                         'count':count,'ok':None,'error':'','last_sync':None,
                         'snapshot_policy':'retained_public_evidence_snapshot_not_live_sync'})
        else:old['count']=count
    return out
