"""Reviewed editorial link identities; Markdown stores references, not targets."""
from copy import deepcopy
from html import escape
from urllib.parse import urlsplit
import re
from .compile import digest,url_status
from ..counter import key_for

FILE=re.compile(r'\.(?:apk|apks|xapk|zip|jar|exe|msi|msix|msixvc|appx|dmg|pkg|deb|rpm|7z|rar|tar|gz|xz|ipa|appimage)$',re.I)
TOKEN=re.compile(r'catalog-link:([0-9a-f]{64})')


def links(text):
    """Yield exact Markdown destination spans, including balanced parentheses."""
    rows=[];start=0
    while True:
        match=re.search(r'(!?)\[([^\]\n]*)\]\(',text[start:])
        if match is None:break
        a=start+match.start();left=start+match.end();i=left;depth=1
        while i<len(text):
            if text[i]=='\\':i+=2;continue
            if text[i]=='(':depth+=1
            elif text[i]==')':
                depth-=1
                if depth==0:break
            i+=1
        if depth:raise ValueError('Unterminated editorial link')
        url=text[left:i]
        rows.append({'start':a,'end':i+1,'left':left,'right':i,'url':url,
                     'label':match[2],'image':bool(match[1]),'autolink':False})
        start=i+1
    occupied=[(r['start'],r['end']) for r in rows]
    for match in re.finditer(r'<(https?://[^<>\n]+)>',text):
        if any(a<=match.start()<b for a,b in occupied):continue
        rows.append({'start':match.start(),'end':match.end(),'left':match.start()+1,
            'right':match.end()-1,'url':match[1],'label':match[1],'image':False,'autolink':True})
    return sorted(rows,key=lambda r:r['start'])


def role(url,label,image=False):
    if image:return 'image'
    parsed=urlsplit(url);host=parsed.hostname or ''
    if (FILE.search(parsed.path) or '/releases/download/' in parsed.path
            or host.startswith(('pan.','drive.')) or '.share.123' in host
            or re.search(r'(?:^|\.)(?:123pan|123912|123684|lanz[a-z]*)\.',host)
            or re.search(r'下载|获取|完整包|便携包|网盘|安装包',label)):
        return 'download'
    return 'reference'


def extract_links(slug,text):
    records=[];edits=[];seen={}
    for row in links(text):
        url=row['url']
        if not url.startswith(('http://','https://')):continue
        ident=digest(['editorial-link',slug,url,row['label'],row['image']])
        record={'id':ident,'slug':slug,'url':url,'label':row['label'],
                'role':role(url,row['label'],row['image']),
                'evidence_level':'retained_editorial_source',
                'evidence_ref':'editorial:'+digest([slug,text])}
        if ident not in seen:records.append(record);seen[ident]=record
        edits.append((row['left'],row['right'],'catalog-link:'+ident))
    for a,b,value in reversed(edits):text=text[:a]+value+text[b:]
    return text,records


def compile_links(document):
    if document.get('schema_version')!=1 or not isinstance(document.get('records'),list):
        raise ValueError('Versioned editorial link catalog required')
    result=deepcopy(document);seen=set()
    for row in result['records']:
        if (not re.fullmatch(r'[0-9a-f]{64}',row.get('id') or '') or row['id'] in seen
                or row.get('role') not in ('download','reference','image')
                or url_status(row.get('url'))!='eligible' or not row.get('evidence_ref')):
            raise ValueError('Invalid or conflicting editorial link')
        seen.add(row['id'])
        if row['role']=='download':
            ident='editorial-offer:'+row['id']
            row['catalog_control']={'presentation_id':'presentation:'+digest([ident]),
                'source_id':'editorial_launcher','offer_ids':[ident],'href':row['url'],
                'count_key':key_for(row['url']),'label':row['label'],'kind':'source_entry',
                'scope':'source_declared','path':['本站编辑目录'],'delivery_options':[],
                'counted':False,'catalog_visible':True,'namespace':'editorial-links.json',
                'owner':[row['slug'],row['id']]}
    return result


def render_links(text,slug,document):
    by_id={r['id']:r for r in document['records'] if r['slug']==slug};edits=[]
    from .render import render_link
    for row in links(text):
        match=TOKEN.fullmatch(row['url'])
        if match:
            record=by_id.get(match[1])
            if record is None:raise ValueError('Unregistered editorial link reference')
            if record['role']=='download':
                edits.append((row['start'],row['end'],render_link(record['catalog_control'],row['label'])))
            else:edits.append((row['left'],row['right'],record['url']))
        elif row['url'].startswith(('http://','https://')):
            raise ValueError('Unregistered literal editorial destination')
    for a,b,value in reversed(edits):text=text[:a]+value+text[b:]
    if TOKEN.search(text):raise ValueError('Unresolved editorial link reference')
    return text
