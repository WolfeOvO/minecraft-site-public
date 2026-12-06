"""Pure, exact-official-bound Java mirror replay. No network or file writes."""
from copy import deepcopy
from urllib.parse import urlsplit,unquote
import re
SOURCE='github_java_archive'
REPO='https://github.com/MagicDippyEgg/Minecraft-Version-Archive'

def checked(row):
    version=row['version'];role=row['artifact'];url=row['url']
    if role not in ('client','server') or row['name']!=role+'.jar':raise ValueError('Unknown Java artifact')
    p=urlsplit(url)
    if (p.scheme!='https' or p.netloc!='github.com' or p.query or p.fragment
        or unquote(p.path)!='/MagicDippyEgg/Minecraft-Version-Archive/releases/download/'+version+'/'+role+'.jar'):
        raise ValueError('Unobserved GitHub asset path')
    if row['size']!=row['official_size'] or not isinstance(row['size'],int) or isinstance(row['size'],bool) or row['size']<=0:raise ValueError('Invalid exact size')
    if not re.fullmatch('[a-f0-9]{40}',row['official_sha1']):raise ValueError('Invalid official SHA1')
    if not re.fullmatch('sha256:[a-f0-9]{64}',row['github_digest']):raise ValueError('Invalid release asset digest')
    if row['http_status']!=200 or row['final_host']!='release-assets.githubusercontent.com':raise ValueError('Asset not verified at GitHub')
    if row['full_content_hash_verified'] and row.get('verified_sha1')!=row['official_sha1']:raise ValueError('Sample hash mismatch')
    return row

def apply(docs,snapshot):
    if snapshot.get('schema')!=1 or snapshot.get('source')!=SOURCE or snapshot.get('complete') is not True or snapshot.get('repository')!=REPO:raise ValueError('Invalid Java mirror snapshot')
    out=deepcopy(docs);by={v['v']:v for v in out.get('java',{}).get('versions',[])}
    report={'added_offers':0,'matched_versions':0,'matched_artifacts':0,'missing_versions':[],'stale_bindings':[]}
    matched=set();seen=set()
    for row in snapshot['records']:
        checked(row);key=(row['version'],row['artifact'])
        if key in seen:raise ValueError('Duplicate Java artifact binding')
        seen.add(key);v=by.get(row['version'])
        if v is None:report['missing_versions'].append(row['version']);continue
        offers=v.get('offers',[])
        bound=[o for o in offers if o['source']=='mojang' and o['artifact']==row['artifact'] and o['url']==row['official_url'] and o['size']==row['official_size'] and o['checksum_type']=='sha1' and o['checksum']==row['official_sha1']]
        if len(bound)!=1:report['stale_bindings'].append(list(key));continue
        verified=row['full_content_hash_verified'];meta=deepcopy(row)
        label='客户端 JAR' if row['artifact']=='client' else '服务端 JAR'
        offer={'source':SOURCE,'provider':'GitHub · MagicDippyEgg · '+label,'kind':'direct','url':row['url'],
               'arch':'','size':row['size'],'artifact':row['artifact'],'scope':'file','note':'保存镜像；与官方字节大小一致',
               'password':'','filename_raw':row['name'],'sourceURL':row['release_url'],
               'checksum_type':'sha1' if verified else '','checksum':row['verified_sha1'] if verified else '',
               'source_metadata':meta}
        prior=next((o for o in offers if o.get('source')==SOURCE and o.get('url')==row['url']),None)
        if prior is None:offers.append(offer);report['added_offers']+=1
        else:
            if prior.get('artifact')!=row['artifact']:raise ValueError('Mirror identity conflict')
            prior.update(offer)
        v['offers']=offers;matched.add(v['v']);report['matched_artifacts']+=1
    report['matched_versions']=len(matched);report['missing_versions']=sorted(set(report['missing_versions']))
    return out,report

def update_catalog(catalog,docs,snapshot):
    out=deepcopy(catalog);rows=out.setdefault('sources',[])
    value={'key':SOURCE,'name':'GitHub · MagicDippyEgg Java 保存镜像','homepage':REPO,'ok':True,'error':'',
           'count':len({v['v'] for v in docs.get('java',{}).get('versions',[]) if any(o.get('source')==SOURCE for o in v.get('offers',[]))}),
           'snapshot_policy':'manual_evidence_snapshot','verification':'200 release assets; exact official size; 4 full-SHA1 samples'}
    old=next((r for r in rows if r['key']==SOURCE),None)
    if old is None:rows.append(value)
    else:old.update(value)
    return out
