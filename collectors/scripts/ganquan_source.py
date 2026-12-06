"""Validated, complete public Ganquan v1 metadata; no package probes."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit, quote
from urllib.request import Request, urlopen
import hashlib
import json
import os
import re
import tempfile
import time

ORIGIN='https://mc.mcsc.top'
API=ORIGIN+'/api/v1/bedrock/versions'
SOURCE='ganquan'
PLATFORMS=('android','windows','ios')

def _write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(value,f,ensure_ascii=False,separators=(',',':'));f.flush();os.fsync(f.fileno())
        os.chmod(tmp,0o644);os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def _fetch(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (Gamelib metadata collector)','Referer':ORIGIN+'/resources/bedrock','Accept':'application/json'})
    with urlopen(req,timeout=40) as r:
        if r.status!=200 or 'application/json' not in r.headers.get('Content-Type','').lower():
            raise ValueError('Ganquan returned non-JSON or non-200 response')
        return json.load(r)

def _url(value):
    if not isinstance(value,str) or value!=value.strip() or any(ord(c)<=32 for c in value) or '\\' in value:
        raise ValueError('invalid literal Ganquan URL')
    try:
        u=urlsplit(value)
        if u.scheme not in {'https','http'} or not u.hostname or u.username or u.password or u.port not in {None,80,443}:raise ValueError('unsafe URL')
    except ValueError as error:
        raise ValueError('invalid Ganquan download URL') from error
    return value

def validate(snapshot):
    if not isinstance(snapshot,dict) or snapshot.get('source')!=SOURCE or snapshot.get('complete') is not True:
        raise ValueError('incomplete Ganquan snapshot')
    rows=snapshot.get('records')
    if not isinstance(rows,list) or not rows or len(rows)!=snapshot.get('total'):raise ValueError('empty or incomplete Ganquan records')
    ids=set();versions=set();offers=0
    for row in rows:
        if not isinstance(row,dict) or type(row.get('id')) is not int or row['id'] in ids:raise ValueError('invalid or duplicate Ganquan id')
        v=row.get('version_code')
        if not isinstance(v,str) or not re.fullmatch(r'\d+(?:\.\d+)+',v):raise ValueError('invalid literal Ganquan version')
        ids.add(row['id']);versions.add(v)
        if row.get('version_type') not in {'正式版','测试版','预览版'}:raise ValueError('unknown Ganquan channel')
        released=row.get('release_date') or ''
        if released:
            try:datetime.strptime(released,'%Y-%m-%d')
            except (ValueError,TypeError) as error:raise ValueError('invalid Ganquan date') from error
        for dev in PLATFORMS:
            value=row.get(dev+'_link')
            if value:_url(value);offers+=1
    if not offers:raise ValueError('Ganquan snapshot has no download offers')
    return snapshot

def collect(cache,*,fetch=None,max_age=1800):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);target=cache/'snapshot-v1.json'
    if fetch is None and target.is_file():
        previous=validate(json.loads(target.read_text()))
        captured=datetime.fromisoformat(previous['captured_at']).timestamp()
        if 0<=time.time()-captured<max_age:return previous
    fetch=fetch or _fetch;records=[];pages=[];page=1;total=None;limit=None;total_pages=None
    while True:
        url=API+'?'+urlencode({'page':page,'limit':100,'sort':'-release_date'})
        body=fetch(url)
        if not isinstance(body,dict) or body.get('success') is not True or not isinstance(body.get('data'),list) or not isinstance(body.get('meta'),dict):
            raise ValueError('invalid Ganquan response envelope')
        meta=body['meta'];rows=body['data']
        if any(type(meta.get(k)) is not int or meta[k]<1 for k in ['page','limit','total','total_pages']):raise ValueError('invalid Ganquan pagination')
        if meta['page']!=page:raise ValueError('wrong Ganquan response page')
        if total is None:total=meta['total'];limit=meta['limit'];total_pages=meta['total_pages']
        if (meta['total'],meta['limit'],meta['total_pages'])!=(total,limit,total_pages) or total_pages!=(total+limit-1)//limit or total_pages>10000:
            raise ValueError('Ganquan pagination changed or is inconsistent')
        more=page<total_pages;expected=limit if more else total-limit*(total_pages-1)
        if type(meta.get('has_more')) is not bool or meta['has_more']!=more or len(rows)!=expected:raise ValueError('missing Ganquan page rows')
        payload=json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        _write_json(cache/('page-v1-'+str(page)+'.json'),body)
        pages.append({'page':page,'url':url,'rows':len(rows),'response_sha256':hashlib.sha256(payload).hexdigest()});records.extend(rows)
        if not more:break
        page+=1
    snapshot={'schema':1,'source':SOURCE,'complete':True,'captured_at':datetime.now(timezone.utc).isoformat(),'total':total,'pages':pages,'records':records}
    validate(snapshot);_write_json(target,snapshot);return snapshot

def source_offers(snapshot):
    validate(snapshot)
    for row in snapshot['records']:
        for dev in PLATFORMS:
            url=row.get(dev+'_link')
            if not url:continue
            host=urlsplit(url).hostname
            provider='甘泉 · 123云盘' if host=='123pan.com' or host.endswith('.123pan.com') or host.endswith('.123pan.cn') else '甘泉 · '+host
            kind='share' if '123pan' in host or host in {'pan.quark.cn','pan.baidu.com','pan.xunlei.com'} else 'link'
            offer={'source':SOURCE,'provider':provider,'kind':kind,'url':url,'arch':'','size':None,'checksum_type':'','checksum':'','scope':'file','note':'甘泉版本库','password':'','source_ref':{'id':row['id'],'raw_version':row['version_code'],'page':ORIGIN+'/resources/bedrock/'+quote(row['version_code']),'platform':dev,'version_type':row['version_type'],'release_date':row.get('release_date') or '', 'file_size_raw':row.get('file_size') or '', 'size_scope':'upstream-shared-unknown'}}
            yield dev,row,offer

def apply(docs,snapshot):
    """Add/refresh this source only; exact raw names are never normalized."""
    validate(snapshot);out=deepcopy(docs);touched=set();new=[]
    for dev,row,offer in source_offers(snapshot):
        doc=out.setdefault(dev,{'device':dev,'name':'Minecraft 基岩版 · '+dev,'versions':[],'directories':[]})
        version=next((v for v in doc['versions'] if v['v']==row['version_code']),None)
        if version is None:
            channel={'正式版':'release','测试版':'beta','预览版':'preview'}[row['version_type']]
            raw=row['version_code'];parts=raw.split('.')
            version={'v':raw,'device':dev,'channel':channel,'channels':[channel],'released':row.get('release_date') or '', 'notes':'','meta':{},'fsrc':{'released':SOURCE} if row.get('release_date') else {},'sources':[],'offers':[],'major':'26.x' if parts[0]=='26' else '.'.join(parts[:2])}
            doc['versions'].append(version);new.append([dev,raw])
        matches=[(i,o) for i,o in enumerate(version['offers']) if o.get('source')==SOURCE and o.get('url')==offer['url']]
        if len(matches)>1:raise ValueError('duplicate existing Ganquan offer')
        if matches:version['offers'][matches[0][0]]=offer
        else:version['offers'].append(offer)
        meta=version.setdefault('meta',{}).setdefault(SOURCE,{})
        rows=meta.setdefault('records',[]);record={'id':row['id'],'raw_version':row['version_code'],'platform':dev,'url':offer['url'],'version_type':row['version_type'],'release_date':row.get('release_date') or ''}
        if record not in rows:rows.append(record)
        if SOURCE not in version.setdefault('sources',[]):version['sources'].append(SOURCE)
        version['offer_count']=len(version['offers']);version['providers']=sorted({o['provider'] for o in version['offers']})
        touched.add(dev)
    return out,{'source':SOURCE,'upstream_versions':snapshot['total'],'upstream_offers':sum(1 for _ in source_offers(snapshot)),'new_versions':new,'touched_devices':sorted(touched)}

def update_catalog(catalog,docs,snapshot):
    result=deepcopy(catalog)
    for row in result.get('sources',[]):
        if row.get('key')==SOURCE:
            row['homepage']=ORIGIN+'/resources/bedrock'
            row['count']=sum(any(o.get('source')==SOURCE for o in v.get('offers',[])) for doc in docs.values() for v in doc.get('versions',[]))
    for row in result.get('external',[]):
        if row.get('key')=='mcsc':row['note']='基岩版公开 v1 API，逐页核对版本记录与各平台下载入口。'
    return result

def refresh(base):
    """A single-source sync must never rewrite unrelated platform data."""
    from repair_pipeline import protect_unowned,validate_documents,commit_json_batch,rebuild_catalog,fingerprint
    base=Path(base);data=base/'data';snapshot=collect(base/'cache/ganquan')
    docs={p.stem:json.loads(p.read_text()) for p in (data/d for d in ['java.json','android.json','ios.json','windows.json','edu_uwp.json','edu_win32.json','stardew.json']) if p.is_file()}
    validate_documents(docs);updated,report=apply(docs,snapshot)
    protect_unowned(docs,updated,SOURCE,{'sources':[SOURCE],'meta':[]});validate_documents(updated)
    repeated,_=apply(updated,snapshot)
    if fingerprint(updated)!=fingerprint(repeated):raise ValueError('Ganquan apply is not idempotent')
    changed={d for d in updated if updated[d]!=docs.get(d)}
    catalog=json.loads((data/'catalog.json').read_text());catalog=rebuild_catalog(catalog,updated);catalog=update_catalog(catalog,updated,snapshot)
    for r in catalog.get('sources',[]):
        if r.get('key')==SOURCE:r.update(ok=True,error='',last_sync=snapshot['captured_at'])
    payload={d+'.json':updated[d] for d in changed};payload['catalog.json']=catalog
    ownership={name:((data/name).stat().st_uid,(data/name).stat().st_gid) for name in payload if (data/name).exists()}
    commit_json_batch(data,payload)
    for name in payload:
        os.chmod(data/name,0o644)
        if os.geteuid()==0 and name in ownership:os.chown(data/name,*ownership[name])
    report.update(idempotent=True,changed_devices=sorted(changed));return report
