"""Daily MC file/channel coverage ledger; no network or package probes.

A successful sync step is not complete historical metadata. This module always
keeps pending/unadapted/partial/conflicting objects visible in a resumable JSONL.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

DEVICES=('java','android','ios','windows','edu_uwp','edu_win32')


def object_state(offer, entry, handler):
    conflicts=entry.get('conflicts') or []
    if conflicts and not entry.get('network_success'):
        return 'object_conflict' if 'object_binding' in conflicts else 'field_conflict'
    if entry.get('network_success'):
        if not entry.get('complete', True):
            return 'pagination_incomplete'
        if (entry.get('item') or {}).get('type') in ('folder', 'collection') and not entry.get('tree_complete'):
            return 'directory_tree_pending'
        return 'parsed' if entry.get('complete',True) else 'pagination_incomplete'
    if entry.get('attempted_at'):
        code=entry.get('status','')
        if '429' in code or 'rate_limit' in code:
            return 'rate_limited'
        if any(x in code for x in ('authentication','401','403','412','not_json','password')):
            return 'authentication_or_challenge_limited'
        return 'attempt_failed'
    if handler:
        return 'not_attempted'
    if offer.get('scope') in ('page','site','source_entry') or offer.get('kind')=='page':
        return 'source_page_no_file_claim'
    if entry.get('local_evidence') and any((entry.get('item') or {}).get(k) not in (None, '') for k in ('name','size','created','modified')):
        return 'source_file_fields'
    return 'unadapted_or_source_page'


def summarize(offers, entries, provider):
    rows={}
    source_counts=defaultdict(Counter)
    field_urls=set()
    for offer in offers:
        url=offer.get('url') or ''
        if not url:
            continue
        entry=entries.get(url) or {}
        state=object_state(offer,entry,provider(url))
        rows[url]=state
        source_counts[offer.get('source') or 'unknown'][state]+=1
        if state!='source_page_no_file_claim' and (entry.get('item') or {}).get('type', 'file')=='file':
            field_urls.add(url)
    counts=Counter(rows.values())
    missing={field:sum((entries.get(url,{}).get('item') or {}).get(field) in (None,'') for url in field_urls)
             for field in ('name','size','created','modified')}
    return {'complete': all(k in ('parsed','source_page_no_file_claim') for k in counts) and not any(missing.values()),
            'unique_urls':len(rows),'offer_rows':len(offers),'states':dict(counts),
            'missing_fields':missing,'file_field_denominator':len(field_urls),
            'sources':{k:dict(v) for k,v in source_counts.items()}}


def mcapks_difference(records, cache):
    def signatures(version,items):
        return {(version,x.get('scope') or '',x.get('arch') or '',x.get('provider') or '',x.get('url') or '') for x in items}
    stored=set()
    for record in records:
        stored.update(signatures(record['version'],record.get('web') or []))
    expected=set()
    for version,envelope in cache.items():
        expected.update(signatures(version,envelope.get('items') or []))
    return {'missing_from_records':sorted(expected-stored),'extra_in_records':sorted(stored-expected),
            'expected_channel_objects':len(expected),'stored_channel_objects':len(stored),
            'scope':'current local cache replay, not fresh upstream certification'}


def atomic_json(path, value):
    stage=path.with_suffix(path.suffix+'.new')
    stage.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    stage.replace(path)


def write_coverage(data_dir, documents, entries, provider):
    from minecraft.mcapks_directories import directory_offers
    data_dir=Path(data_dir)
    offers=[]
    records=[]
    platform_counts={}
    for dev in DEVICES:
        doc=documents.get(dev) or {}
        count=0
        for version in doc.get('versions') or []:
            for offer in list(version.get('offers') or [])+directory_offers(version):
                offers.append({**offer,'platform':dev,'raw_version':version['v']})
                count+=1
            if dev=='android':
                records.extend(version.get('meta',{}).get('mcapks',{}).get('records') or [])
        platform_counts[dev]={'versions':len(doc.get('versions') or []),'offer_rows_including_render_directories':count}
    summary=summarize(offers,entries,provider)
    summary['platforms']=platform_counts
    cache_root=data_dir.parent/'cache/mcapks/info4'
    cached={p.stem:json.loads(p.read_text()) for p in cache_root.glob('*.json')}
    summary['mcapks_channels']=mcapks_difference(records,cached)
    summary['complete']=summary['complete'] and not summary['mcapks_channels']['missing_from_records'] and not summary['mcapks_channels']['extra_in_records']
    summary['current_upstream_all_sources_verified']=False
    summary['scope']='file cache and exact source-record coverage; not all-source current-upstream completion'
    queue=data_dir/'download_file_metadata.coverage.jsonl'
    stage=queue.with_suffix('.new')
    with stage.open('w') as out:
        for offer in offers:
            url=offer['url'];entry=entries.get(url) or {};obj=entry.get('item') or {}
            row={'platform':offer['platform'],'raw_version':offer['raw_version'],
                 'source':offer.get('source') or '', 'provider':offer.get('provider') or '',
                 'scope':offer.get('scope') or offer.get('kind') or '', 'arch':offer.get('arch') or '',
                 'url':url,'url_sha256':hashlib.sha256(url.encode()).hexdigest(),
                 'handler':provider(url),'state':object_state(offer,entry,provider(url)),
                 'fields':{key:obj.get(key) not in (None,'') for key in ('name','size','created','modified')},
                 'conflicts':entry.get('conflicts') or [],'attempted_at':entry.get('attempted_at'),
                 'network_success':bool(entry.get('network_success'))}
            out.write(json.dumps(row,ensure_ascii=False)+'\n')
    stage.replace(queue)
    summary['queue_sha256']=hashlib.sha256(queue.read_bytes()).hexdigest()
    atomic_json(data_dir/'download_file_metadata.coverage.json',summary)
    return summary
