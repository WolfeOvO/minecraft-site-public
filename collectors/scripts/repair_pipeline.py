#!/usr/bin/env python3
"""Pure source adapters compose before any public output is committed."""
import collections
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

VOLATILE={'generated','generated_at','captured_at','retrieved_at','fetched_at','last_attempt_at','last_success_at','duration_s','elapsed_s','headers','audit_file_sha256','response_sha256','__cached'}

def _stable(value):
    if isinstance(value,dict):return {k:_stable(v) for k,v in value.items() if k not in VOLATILE}
    if isinstance(value,list):return [_stable(x) for x in value]
    return value

def fingerprint(value):
    return hashlib.sha256(json.dumps(_stable(value),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def data_fingerprint(data_dir):
    """Meaningful metadata updates trigger builds; capture clocks do not."""
    data_dir=Path(data_dir)
    values={}
    for device in ['java','android','ios','windows','edu_uwp','edu_win32','stardew']:
        path=data_dir/(device+'.json')
        if path.exists():values[device]=json.loads(path.read_text(encoding='utf-8'))
    for name in ('mcdwei','latest_releases'):
        path=data_dir/(name+'.json')
        if path.exists():
            values[name]=json.loads(path.read_text(encoding='utf-8'))
    path=data_dir/'release_relations.json'
    if path.exists():
        relations=json.loads(path.read_text(encoding='utf-8'))
        values['release_relations']={k:v for k,v in relations.items() if k!='inputs'}
    return fingerprint(values)


def major(device,version):
    if device=='stardew':return '1.x'
    if re.match(r'^(?:[abc]\d|rd-|inf-|pre-?classic)',version,re.I) and device=='java':return '远古版本'
    snap=re.fullmatch(r'(\d{2})w\d{2}[a-z]',version,re.I)
    if snap:return '快照 · 20'+snap[1]
    match=re.match(r'^(\d+)\.(\d+)',version)
    if not match:return '特殊版本' if device=='java' else '其他'
    if match[1]=='26':return '26.x'
    return '.'.join(match.groups())

def recompute(docs):
    out=copy.deepcopy(docs)
    for device,doc in out.items():
        for version in doc.get('versions',[]):
            offers=version.get('offers') or []
            version['offer_count']=len(offers)
            version['providers']=sorted({o['provider'] for o in offers if o.get('provider')})
            version['sources']=sorted({o['source'] for o in offers if o.get('source')})
            votes=collections.Counter(o['size'] for o in offers if isinstance(o.get('size'),int) and not isinstance(o['size'],bool) and o['size']>0 and o.get('scope','file')=='file' and o.get('kind') not in ['directory','page','site'])
            version['size']=max(votes,key=lambda size:(votes[size],size)) if votes else None
            version.setdefault('major',major(device,version['v']))
    return out

def identities(doc):
    result=set()
    for version in doc.get('versions',[]):
        result.add(version['v'])
        for field in ['aliases','merged_builds']:
            result.update(version.get('meta',{}).get(field) or [])
        for sub in version.get('meta',{}).values():
            if isinstance(sub,dict):result.update(x for x in sub.get('raw_versions',[]) if isinstance(x,str))
    return result

def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(value,stream,ensure_ascii=False,separators=(',',':'));stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def rebuild_catalog(catalog,docs):
    """Reconcile aggregate counts without fabricating source freshness."""
    result=copy.deepcopy(catalog)
    devices=result.setdefault('devices',{})
    source_rows={}
    def ordering(device,row):
        raw=row.get('v','')
        numeric=re.match(r'^(\d+(?:\.\d+)*)(.*)$',raw)
        numbers=tuple(int(n) for n in numeric[1].split('.')) if numeric else ()
        if device=='java':
            mojang=(row.get('meta') or {}).get('mojang') or {}
            return (mojang.get('releaseTime') or row.get('released') or '',numbers)
        suffix=numeric[2] if numeric else raw
        return (numbers,not bool(suffix),tuple(int(n) for n in re.findall(r'\d+',suffix)),row.get('released') or '')
    for device,doc in docs.items():
        versions=doc.get('versions',[])
        directories=doc.get('directories',[])
        stats=copy.deepcopy(devices.get(device,{}))
        groups={}
        for version in versions:
            key=version.get('major') or major(device,version['v'])
            groups.setdefault(key,[]).append(version)
            for offer in version.get('offers',[]):
                source_rows.setdefault(offer['source'],set()).add((device,'version',version['v']))
        for directory in directories:
            for offer in directory.get('offers',[]):
                source_rows.setdefault(offer['source'],set()).add((device,'directory',directory['v']))
        releases=[v for v in versions if v.get('channel')=='release']
        stats.update(count=len(versions),directory_count=len(directories),
                     latest_release=max(releases,key=lambda v:ordering(device,v))['v'] if releases else '',
                     latest_any=max(versions,key=lambda v:ordering(device,v))['v'] if versions else '')
        prior_order=[m['major'] for m in stats.get('majors',[])]
        prior_order.extend(k for k in groups if k not in prior_order)
        majors=[]
        for key in prior_order:
            if key not in groups:continue
            rows=groups[key];released=[v for v in rows if v.get('channel')=='release']
            sources=sorted({o['source'] for v in rows for o in v.get('offers',[])})
            majors.append({'major':key,'count':len(rows),
                           'latest':max(rows,key=lambda v:ordering(device,v))['v'],
                           'latest_release':max(released,key=lambda v:ordering(device,v))['v'] if released else '',
                           'sources':sources})
        stats['majors']=majors;devices[device]=stats
    for source in result.get('sources',[]):
        source['count']=len(source_rows.get(source['key'],set()))
    return result


def validate_download_urls(docs):
    """Validate literal href values without repairing source identifiers."""
    for device,doc in docs.items():
        for row in [*doc.get('versions',[]),*doc.get('directories',[])]:
            for offer in row.get('offers',[]):
                value=offer.get('url')
                valid=isinstance(value,str) and value==value.strip() and not any(ord(c)<32 or ord(c)==127 for c in value)
                try:
                    parsed=urlsplit(value) if valid else None
                    valid=bool(parsed and parsed.scheme in ('http','https') and parsed.hostname)
                except ValueError:
                    valid=False
                if not valid:
                    raise ValueError(f'invalid download URL: {device}/{row.get("v", "?")}/{offer.get("source", "?")}')


def validate_documents(docs,source_keys=()):
    if not isinstance(docs,dict) or not docs:
        raise ValueError('device documents must be a nonempty object')
    for device,doc in docs.items():
        if not isinstance(doc,dict) or doc.get('device',device)!=device:
            raise ValueError(f'invalid device document: {device}')
        for collection in ('versions','directories'):
            rows=doc.get(collection,[])
            if not isinstance(rows,list):raise ValueError(f'invalid {device}/{collection}')
            names=set()
            for row in rows:
                if not isinstance(row,dict) or not isinstance(row.get('v'),str) or not row['v'] or row['v'] in names:
                    raise ValueError(f'invalid or duplicate version: {device}/{collection}')
                names.add(row['v'])
                if not isinstance(row.get('offers',[]),list) or not all(isinstance(o,dict) and isinstance(o.get('source'),str) for o in row.get('offers',[])):
                    raise ValueError(f'invalid offers: {device}/{row["v"]}')
                meta=row.get('meta',{})
                if not isinstance(meta,dict):raise ValueError(f'invalid metadata: {device}/{row["v"]}')
                for source in source_keys:
                    if source in meta and not isinstance(meta[source],dict):
                        raise ValueError(f'invalid source metadata: {device}/{row["v"]}/{source}')
    validate_download_urls(docs)


def protect_unowned(before,after,name,policy):
    owners=set(policy.get('sources',[name]))
    owned_meta=set(policy.get('meta',[]))|owners
    for device,doc in before.items():
        for collection in ('versions','directories'):
            new={row['v']:row for row in after.get(device,{}).get(collection,[])}
            for old in doc.get(collection,[]):
                row=new.get(old['v'])
                if row is None:raise AssertionError((name,'lost version',device,old['v']))
                for key,value in old.get('meta',{}).items():
                    if key not in owned_meta and row.get('meta',{}).get(key)!=value:
                        raise AssertionError((name,'unrelated metadata changed',device,old['v'],key))
                for field in ('source_meta','fsrc'):
                    for key,value in old.get(field,{}).items():
                        if key not in owners and row.get(field,{}).get(key)!=value:
                            raise AssertionError((name,'unrelated source field changed',device,old['v'],field,key))
                untouched=lambda r:[o for o in r.get('offers',[]) if o.get('source') not in owners]
                if untouched(old)!=untouched(row):
                    raise AssertionError((name,'unrelated offers changed',device,old['v']))


def apply_all(docs,adapters,output_dir=None):
    """An adapter failure leaves disk untouched; source reports stay explicit."""
    before=copy.deepcopy(docs);working=copy.deepcopy(docs);reports={}
    validate_documents(working)
    for adapter in adapters:
        name,apply,snapshot=adapter[:3]
        policy=adapter[3] if len(adapter)>3 else {}
        previous=copy.deepcopy(working)
        previous_ids={device:identities(doc) for device,doc in working.items()}
        isolated_snapshot=copy.deepcopy(snapshot)
        working,report=apply(working,isolated_snapshot)
        if isolated_snapshot!=snapshot:raise ValueError(f'{name}: snapshot mutated during apply')
        if not isinstance(working,dict) or not isinstance(report,dict):
            raise TypeError((name,'invalid adapter result'))
        validate_documents(working)
        for device,known in previous_ids.items():
            remaining=identities(working.get(device,{}))
            if not known<=remaining:raise AssertionError((name,'lost version',device,sorted(known-remaining)))
        protect_unowned(previous,working,name,policy)
        reports[name]=report
    working=recompute(working)
    for device,doc in before.items():
        if not identities(doc)<=identities(working.get(device,{})):raise AssertionError(('lost version',device))
    validate_documents(working)
    report={'adapters':reports,'before':{d:len(doc.get('versions',[])) for d,doc in before.items()},'after':{d:len(doc.get('versions',[])) for d,doc in working.items()},'semantic_sha256':fingerprint(working)}
    # No serialization/IO occurs until every adapter and invariant has succeeded.
    if output_dir is not None:
        directory=Path(output_dir)
        payload={device+'.json':doc for device,doc in working.items()}
        payload['repair-report.json']=report
        commit_json_batch(directory,payload)
    return working,report


def commit_json_batch(directory,payload):
    """Stage every byte, rollback previous targets on a commit-time failure."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    previous={name:(directory/name).read_bytes() if (directory/name).exists() else None for name in payload}
    pending={};committed=[]
    try:
        for name,value in payload.items():
            data=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')
            fd,tmp=tempfile.mkstemp(prefix='.'+name+'.',dir=directory)
            pending[name]=Path(tmp)
            with os.fdopen(fd,'wb') as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
        for name,path in pending.items():
            os.replace(path,directory/name);committed.append(name)
    except BaseException as original_error:
        restore_errors=[]
        for name in reversed(committed):
            target=directory/name
            tmp=None
            try:
                if previous[name] is None:
                    target.unlink(missing_ok=True)
                else:
                    fd,tmp=tempfile.mkstemp(prefix='.'+name+'.rollback.',dir=directory)
                    with os.fdopen(fd,'wb') as stream:
                        stream.write(previous[name]);stream.flush();os.fsync(stream.fileno())
                    os.replace(tmp,target)
            except BaseException as error:
                restore_errors.append(f'{target}: {error}; recovery file={tmp}')
        if restore_errors:original_error.add_note('Rollback incomplete: '+'; '.join(restore_errors))
        raise
    finally:
        for path in pending.values():path.unlink(missing_ok=True)
