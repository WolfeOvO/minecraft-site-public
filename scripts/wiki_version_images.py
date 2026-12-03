#!/usr/bin/env python3
"""Minecraft Wiki exact-version infobox image metadata. Never downloads images."""
from __future__ import annotations
import re


def _template(text):
    text = re.sub(r'<!--[\s\S]*?-->', '', text)
    start = re.search(r'\{\{\s*Infobox[ _]version\b', text, re.I)
    if not start:
        return ''
    depth = 0
    i = start.start()
    while i < len(text)-1:
        pair = text[i:i+2]
        if pair == '{{':
            depth += 1; i += 2; continue
        if pair == '}}':
            depth -= 1
            if depth == 0:
                return text[start.start()+2:i]
            i += 2; continue
        i += 1
    return ''


def _parts(text):
    parts, current = [], []
    templates = links = 0
    i = 0
    while i < len(text):
        pair = text[i:i+2]
        if pair in ('{{','}}','[[',']]'):
            if pair == '{{': templates += 1
            elif pair == '}}': templates -= 1
            elif pair == '[[': links += 1
            else: links -= 1
            current.append(pair); i += 2; continue
        if text[i] == '|' and not templates and not links:
            parts.append(''.join(current)); current = []
        else:
            current.append(text[i])
        i += 1
    return parts + [''.join(current)]


def extract_images(wikitext):
    """Return only explicit infobox image fields, preserving file order."""
    params = {}
    for part in _parts(_template(wikitext))[1:]:
        if '=' in part:
            k,v = part.split('=',1)
            params[k.strip().lower()] = v.strip()
    out = []
    for field,value in params.items():
        if not (re.fullmatch(r'image\d*', field) or re.fullmatch(r'\d+-\d+', field)):
            continue
        files = []
        for item in re.split(r'\\+|<br\s*/?>|\n', value, flags=re.I):
            item = item.strip()
            if item.startswith('[[') and item.endswith(']]'):
                item = item[2:-2].split('|',1)[0].strip()
            item = re.sub(r'^(?:File|Image|文件|檔案):', '', item, flags=re.I).strip()
            if (re.fullmatch(r'[^{}<>\[\]|\n\r]+\.(?:png|jpe?g|webp|gif|svg)', item, re.I)
                    and not re.match(r'https?://', item, re.I)):
                title = 'File:' + item
                if title not in files:
                    files.append(title)
        if files:
            group = params.get('group'+field.split('-')[0], '') if '-' in field else ''
            out.append({'field':field,'group':group,'files':files})
    return out


def resolve_records(requested, response):
    """Resolve API normalization/redirects without repairing source tokens."""
    query = response.get('query') or {}
    aliases = {r['from']:r['to'] for field in ('normalized','redirects','converted')
               for r in query.get(field, [])}
    pages = {p['title']:p for p in query.get('pages', [])}
    out = {}
    for source in requested:
        title = source
        seen = set()
        while title in aliases and title not in seen:
            seen.add(title); title = aliases[title]
        p = pages.get(title)
        record = {'requested':source,'title':title,'status':'unresolved','fields':[]}
        if not p:
            out[source] = record; continue
        if p.get('missing') or p.get('invalid'):
            record['status'] = 'invalid' if p.get('invalid') else 'missing'
            if p.get('invalidreason'): record['reason'] = p['invalidreason']
        else:
            revision = (p.get('revisions') or [{}])[0]
            text = revision.get('slots',{}).get('main',{}).get('content','')
            record.update(pageid=p.get('pageid'),revid=revision.get('revid'),
                          revision_time=revision.get('timestamp'),fields=extract_images(text))
            record['status'] = 'found' if record['fields'] else 'no_images'
            if not revision: record['status'] = 'unresolved'
        out[source] = record
    return out


def resolve_assets(requested, response):
    """Resolve file metadata and rights; never substitute a thumbnail."""
    from urllib.parse import urlsplit
    query = response.get('query') or {}
    aliases = {r['from']:r['to'] for field in ('normalized','redirects','converted')
               for r in query.get(field, [])}
    pages = {p['title']:p for p in query.get('pages', [])}
    out = {}
    for source in requested:
        title = source; seen = set()
        while title in aliases and title not in seen:
            seen.add(title); title = aliases[title]
        p = pages.get(title, {})
        info = (p.get('imageinfo') or [{}])[0]
        url = info.get('url', '')
        record = {'requested':source,'file_title':title,'status':'missing' if p.get('missing') else 'unresolved'}
        # Shared-repository files can have imageinfo even if the local page is missing.
        host = urlsplit(url).hostname or ''
        if (urlsplit(url).scheme == 'https' and (host == 'minecraft.wiki' or host.endswith('.minecraft.wiki'))
                and '/thumb/' not in urlsplit(url).path and info.get('mime','').startswith('image/')):
            rev = (p.get('revisions') or [{}])[0]
            text = rev.get('slots',{}).get('main',{}).get('content','')
            licenses = list(dict.fromkeys(re.findall(r'\{\{\s*(License[^|}\n]+)',text,re.I)))
            menu = bool(re.search(r'\[\[(?:Category|分类|分類):[^\]]*(?:主菜单|主選單|Main menu)',text,re.I))
            record.update({k:info[k] for k in ('url','descriptionurl','width','height','mime','sha1','size') if k in info})
            record.update(status='found',label='主菜单' if menu else '版本配图',rights={'license_templates':licenses,
                          'file_revision':rev.get('revid'),'note':'游戏美术和截图不自动适用 Wiki 正文 CC 许可。'})
        out[source] = record
    return out


def assemble_page(page, assets):
    """Attach exact infobox files, dedupe repeated slots, account for failures."""
    from urllib.parse import quote
    result = dict(page)
    result['images'] = []
    result['unresolved_files'] = []
    seen = set()
    for field in page.get('fields', []):
        for filename in field['files']:
            asset = assets.get(filename, {})
            if asset.get('status') != 'found':
                if filename not in result['unresolved_files']: result['unresolved_files'].append(filename)
                continue
            key = asset['url']
            if key in seen: continue
            seen.add(key)
            result['images'].append(dict(asset,field=field['field'],group=field['group']))
    result['wiki_url'] = 'https://zh.minecraft.wiki/w/' + quote(result['title'].replace(' ','_'))
    if page['status'] == 'found':
        result['status'] = ('partial' if result['images'] else 'files_unresolved') if result['unresolved_files'] else 'found'
    return result


def select_work(titles,pages,files,now,ttl=30*86400,limit=0,force=False):
    missing=[t for t in titles if t not in pages]
    stale=[t for t in titles if t in pages and (force or now-pages[t].get('fetched',0)>ttl)]
    todo=missing+stale
    if limit:todo=todo[:limit]
    needed=sorted({f for t in todo for field in pages.get(t,{}).get('fields',[]) for f in field['files']})
    return todo,needed


def preserve_verified(assembled,previous):
    """Transient API/file failures never erase previously verified galleries."""
    result=dict(assembled)
    for title,page in list(result.items()):
        old=previous.get('pages',{}).get(title)
        if page.get('status') in ('unresolved','files_unresolved','partial') and old and old.get('images'):
            result[title]=dict(old,stale=True,refresh_status=page['status'],refresh_errors=page.get('unresolved_files',[]))
    return result


def source_document(data, device):
    """Read a collector input explicitly; renderer load() stays sealed-only."""
    import json
    from pathlib import Path
    document = json.loads((Path(data) / (device + '.json')).read_text())
    if document.get('device') != device or not isinstance(document.get('versions'), list):
        raise ValueError('Invalid raw image collector input: ' + device)
    return document


def main():
    import argparse,fcntl,gzip,hashlib,json,os,sys,time,urllib.parse,urllib.request
    from collections import Counter
    from datetime import datetime,timezone
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',default='/data/minecraft-site')
    p.add_argument('--cache-dir',default='/data/minecraft-sources/cache/wiki-version-images')
    p.add_argument('--output',default='/data/minecraft-sources/data/wiki_version_images.json')
    p.add_argument('--data-dir',default='/data/minecraft-sources/data')
    p.add_argument('--limit',type=int,default=0,help='Maximum stale/new article requests; 0 means full inventory')
    p.add_argument('--force',action='store_true')
    a = p.parse_args()
    root = Path(a.project_root); cache = Path(a.cache_dir); cache.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(root))
    from minecraft import cards,wikicontent
    from minecraft.model import major_for,major_slug,version_slug
    from minecraft.release_identity import ReleaseView
    def read(path):
        try:return json.loads(path.read_text())
        except (OSError,ValueError):return {}
    def atomic(path,doc):
        path.parent.mkdir(parents=True,exist_ok=True)
        tmp = path.with_name(path.name+'.'+str(os.getpid())+'.pending')
        tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=1));os.replace(tmp,path)
    def api(params):
        key = hashlib.sha256(json.dumps(params,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        raw = cache/'requests'/(key+'.json.gz');raw.parent.mkdir(exist_ok=True)
        if raw.exists() and not a.force and time.time()-raw.stat().st_mtime < 30*86400:
            return json.loads(gzip.decompress(raw.read_bytes()))
        args = dict(action='query',format='json',formatversion='2',redirects='1',**params)
        url = 'https://zh.minecraft.wiki/api.php?'+urllib.parse.urlencode(args)
        for attempt in range(3):
            try:
                req = urllib.request.Request(url,headers={'User-Agent':'HermesAgent-MinecraftWikiImages/1.0 (personal version gallery; low concurrency)'})
                with urllib.request.urlopen(req,timeout=60) as r:doc=json.load(r)
                if doc.get('error') or 'query' not in doc:raise RuntimeError(str(doc)[:500])
                raw.write_bytes(gzip.compress(json.dumps(doc,ensure_ascii=False).encode()))
                time.sleep(.25)
                return doc
            except Exception:
                if attempt == 2:raise
                time.sleep(2**(attempt+1))
    with (cache/'refresh.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        inventory = []
        mapping = read(Path(a.data_dir) / 'release_relations.json')
        for dev in ['java','android','ios','windows','edu_uwp','edu_win32']:
            doc = source_document(a.data_dir, dev); versions = doc['versions'];view = ReleaseView(dev,versions,mapping)
            for original in versions:
                ver = view.detail(original); url,_ = cards._wiki_link(ver)
                title = wikicontent.title_from_url(url) if urllib.parse.urlsplit(url).hostname == 'zh.minecraft.wiki' else ''
                if title and ('版本记录' in title or '/测试版本' in title):title = ''
                inventory.append({'device':dev,'version':original['v'],'wiki_url':url,'wiki_title':title,
                                  'path':f'download/{dev}/{major_slug(major_for(dev,original["v"]))}/{version_slug(original["v"])}',
                                  'has_leaf':bool(ver.get('offers')) or not (ver.get('meta') or {}).get('wiki_only')})
        atomic(cache/'inventory.json',inventory)
        titles = sorted({row['wiki_title'] for row in inventory if row['wiki_title']})
        pages = read(cache/'pages.json'); files = read(cache/'files.json')
        now = time.time()
        todo,_ = select_work(titles,pages,files,now,limit=a.limit,force=a.force)
        print(json.dumps({'phase':'inventory','entries':len(inventory),'titles':len(titles),'article_requests':len(todo)},ensure_ascii=False),flush=True)
        errors = []
        for pos in range(0,len(todo),25):
            batch = todo[pos:pos+25]
            try:
                response = api({'prop':'revisions','rvprop':'ids|timestamp|content','rvslots':'main','titles':'|'.join(batch)})
                records = resolve_records(batch,response)
                for record in records.values():record['fetched']=int(time.time())
                pages.update(records);atomic(cache/'pages.json',pages)
            except Exception as e:errors.append({'phase':'articles','titles':batch,'error':str(e)})
            print(json.dumps({'phase':'articles','done':min(pos+25,len(todo)),'total':len(todo),'errors':len(errors)}),flush=True)
        selected=titles if not a.limit else todo
        needed = sorted({f for t in selected for field in pages.get(t,{}).get('fields',[]) for f in field['files']})
        filetodo = [f for f in needed if a.force or f not in files or now-files[f].get('fetched',0)>30*86400]
        for pos in range(0,len(filetodo),25):
            batch = filetodo[pos:pos+25]
            try:
                response = api({'prop':'imageinfo|revisions','iiprop':'url|size|mime|sha1','rvprop':'ids|content','rvslots':'main','titles':'|'.join(batch)})
                records = resolve_assets(batch,response)
                for record in records.values():record['fetched']=int(time.time())
                files.update(records);atomic(cache/'files.json',files)
            except Exception as e:errors.append({'phase':'files','titles':batch,'error':str(e)})
            print(json.dumps({'phase':'files','done':min(pos+25,len(filetodo)),'total':len(filetodo),'errors':len(errors)}),flush=True)
        assembled = {t:assemble_page(pages[t],files) for t in titles if t in pages}
        previous=read(Path(a.output))
        # Missing transport responses have no new authoritative absence evidence.
        for title in titles:
            if title not in assembled and title in previous.get('pages',{}):
                assembled[title]=dict(previous['pages'][title],stale=True,refresh_status='transport_failure')
        assembled=preserve_verified(assembled,previous)
        status = Counter(v['status'] for v in assembled.values())
        stats = {'entries':len(inventory),'exact_titles':len(titles),'resolved_titles':len(assembled),
                 'article_status':dict(status),'unique_images':len({im['url'] for v in assembled.values() for im in v['images']}),
                 'entries_with_images':sum(bool(assembled.get(row['wiki_title'],{}).get('images')) for row in inventory),
                 'entries_without_article':sum(not row['wiki_title'] for row in inventory),'transport_errors':len(errors),
                 'pending_titles':len(set(titles)-set(assembled))}
        result = {'schema':'minecraft-version-infobox-images-v1','generated_at':datetime.now(timezone.utc).isoformat(),
                  'source':'Minecraft Wiki exact article revisions + imageinfo; external originals only',
                  'stats':stats,'pages':assembled,'errors':errors}
        atomic(Path(a.output),result);atomic(cache/'last-result.json',{'stats':stats,'output':a.output,'errors':errors})
        print(json.dumps({'phase':'complete',**stats},ensure_ascii=False),flush=True)
        return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
