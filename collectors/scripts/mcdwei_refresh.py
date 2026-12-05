#!/usr/bin/env python3
"""Refresh MCDownload metadata without re-running unrelated source merges."""
import argparse
import collections
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent/'backend'))
import mcdwei

def recompute_doc(doc):
    doc=copy.deepcopy(doc)
    for v in doc['versions']:
        offers=v.get('offers') or []
        sizes=collections.Counter(o['size'] for o in offers if isinstance(o.get('size'),int) and o['size']>0)
        v['size']=max(sizes,key=lambda n:(sizes[n],n)) if sizes else None
        v['offer_count']=len(offers)
        v['sources']=sorted({o['source'] for o in offers})
        v['providers']=sorted({o['provider'] for o in offers})
        if 'major' not in v:
            match=re.match(r'^(\d+)\.(\d+)',v['v'])
            v['major']='26.x' if match and match[1]=='26' else '.'.join(match.groups()) if match else '其他'
    return doc

def content_fingerprint(snapshot):
    meaningful={'catalogs':{},'details':{},'fcl':snapshot.get('fcl'),
                'axolotl':snapshot.get('axolotl'),'static':snapshot.get('static')}
    for key,value in snapshot.get('catalogs',{}).items():
        meaningful['catalogs'][key]=value.get('data')
    for key,value in snapshot.get('details',{}).items():
        response=value.get('response',{})
        meaningful['details'][key]={'downloads':response.get('data',{}).get('data',{}).get('downloads'),'source':response.get('__source')}
    return hashlib.sha256(json.dumps(meaningful,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def update_catalog(catalog,docs,captured_at):
    out=copy.deepcopy(catalog)
    for dev,doc in docs.items():
        previous=out['devices'][dev]
        majors={}
        for v in doc['versions']:
            major=v.get('major','其他');m=majors.setdefault(major,{'major':major,'count':0,'latest':v['v'],'latest_release':'','sources':set()})
            m['count']+=1;m['sources'].update(v.get('sources') or [])
            if v.get('channel')=='release' and not m['latest_release']:m['latest_release']=v['v']
        order=[m['major'] for m in previous.get('majors',[])]
        order += [m for m in majors if m not in order]
        previous['count']=len(doc['versions']);previous['directory_count']=len(doc.get('directories',[]))
        previous['majors']=[{**majors[m],'sources':sorted(majors[m]['sources'])} for m in order if m in majors]
    count=len({dev+':'+v['v'] for dev,doc in docs.items() for v in doc['versions'] if any(o.get('source')=='mcdwei' for o in v.get('offers',[]))})
    source=next(s for s in out['sources'] if s['key']=='mcdwei')
    source.update(count=count,last_sync=captured_at,ok=True,error='')
    return out

def refresh(data_dir,cache_path,offline=False,static_path=None):
    data_dir=Path(data_dir);cache_path=Path(cache_path)
    snapshot=json.loads(cache_path.read_text()) if offline else mcdwei.collect_snapshot(cache_path)
    status_path=cache_path.with_suffix(cache_path.suffix+'.status.json')
    if not offline and status_path.exists():
        status=json.loads(status_path.read_text())
        if not status.get('ok',True):
            raise RuntimeError('MCDownload: retaining last complete snapshot: '+status.get('error','refresh failed'))
    mcdwei.validate_snapshot(snapshot)
    if static_path:
        snapshot['static']=json.loads(Path(static_path).read_text())
        mcdwei.atomic_json(cache_path,snapshot)
    public=mcdwei.public_snapshot(snapshot)
    public['content_sha256']=content_fingerprint(public)
    docs={};reports={}
    for device in ['android','windows']:
        original=json.loads((data_dir/(device+'.json')).read_text())
        updated,stats=mcdwei.apply_snapshot(original,snapshot,device)
        docs[device]=recompute_doc(updated);reports[device]=stats
    catalog=update_catalog(json.loads((data_dir/'catalog.json').read_text()),docs,snapshot['captured_at'])
    for device,doc in docs.items():mcdwei.atomic_json(data_dir/(device+'.json'),doc)
    mcdwei.atomic_json(data_dir/'catalog.json',catalog)
    mcdwei.atomic_json(data_dir/'mcdwei.json',public)
    axolotl=(snapshot.get('axolotl') or {}).get('versions') or []
    report={'captured_at':snapshot['captured_at'],'content_sha256':public['content_sha256'],'platforms':reports,
            'fcl_releases':len(snapshot['fcl']['versions']),'fcl_assets':sum(len(x['assets_files']) for x in snapshot['fcl']['versions']),
            'axolotl_releases':len(axolotl),'axolotl_assets':sum(len(x['assets_files']) for x in axolotl)}
    mcdwei.atomic_json(data_dir/'mcdwei-coverage.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=Path('/data/minecraft-sources/data'))
    parser.add_argument('--cache-path',type=Path,default=Path('/data/minecraft-sources/cache/mcdwei-v2/snapshot.json'))
    parser.add_argument('--static-path',type=Path)
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args();refresh(args.data_dir,args.cache_path,args.offline,args.static_path)

if __name__=='__main__':main()
