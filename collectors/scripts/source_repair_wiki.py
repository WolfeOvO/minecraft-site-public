#!/usr/bin/env python3
"""Offline conservative Wiki repair. No network, renaming, merging or new offers."""
import argparse
import copy
import collections
import datetime
import json
import pathlib
import re
from urllib.parse import quote

DEVICES = ('java', 'android', 'ios', 'windows', 'edu_win32', 'edu_uwp')
PLATFORMS = ('android', 'ios', 'windows')

def platforms(text):
    out = []
    for k, pattern in [('android', r'android|安卓'), ('ios', r'ios|ipados'), ('windows', r'windows|win32|uwp')]:
        if re.search(pattern, text, re.I):
            out.append(k)
    return out

def field(wt, name):
    head = wt.split('\n}}', 1)[0]
    match = re.search(r'(?m)^\|\s*' + re.escape(name) + r'\s*=([^\n]*(?:\n(?!\s*\||\s*}})[^\n]*)*)', head)
    return match.group(1).strip() if match else ''

def chunks(raw):
    return [s.strip() for s in re.split(r'<br\s*/?>|</br\s*>|\n', raw, flags=re.I) if s.strip()]

def parse_infobox(wt):
    internal = {k: [] for k in PLATFORMS}
    unscoped = []
    for c in chunks(field(wt, 'internal')):
        value = re.split(r'[：:]', c, maxsplit=1)[-1] if re.search(r'[：:]', c) else c
        vals = re.findall(r'(?<![\w.])\d+(?:\.\d+)+(?![\w.])', value)
        scope = platforms(c[:len(c)-len(value)])
        for k in scope:
            internal[k].extend(vals)
        if not scope and not re.search(r'[：:]', c):
            unscoped.extend(vals)
    dates = {}
    shared = None
    uncertain = []
    for c in chunks(field(wt, 'date')):
        found = re.findall(r'(\d{4})年(\d{1,2})月(\d{1,2})日', c)
        if len(found) != 1 or re.search(r'\{\{(?:cn|verify|citation needed)|[~～]', c, re.I):
            if found:
                uncertain.append(c)
            continue
        y, m, d = map(int, found[0])
        try:
            date = datetime.date(y, m, d).isoformat()
        except ValueError:
            continue
        scope = platforms(c[:c.index(found[0][0])])
        if scope:
            for k in scope:
                dates[k] = date
        elif not re.search(r"'''[^']+'''", c):
            shared = date
    if shared:
        dates.update({k: shared for k in PLATFORMS if k not in dates})
    return {'internal': internal, 'unscoped_internal': unscoped, 'dates': dates,
            'shared_date': shared, 'uncertain_dates': uncertain,
            'edition': field(wt, 'edition'), 'type': field(wt, 'type'),
            'internal_raw': field(wt, 'internal'), 'date_raw': field(wt, 'date')}

def parse_record(wt):
    """Exact per-platform cells; colspan and rowspan expanded, no date inference."""
    out = {}
    wt = re.sub(r'<!--.*?-->', '', wt, flags=re.S)
    for table in re.findall(r'\{\|.*?\n\|}', wt, re.S):
        subheaders = []
        start = False
        for line in table.splitlines():
            if line.startswith('!') and 'Android' in line:
                start = True
            if start and line.startswith('!'):
                subheaders.extend(re.split(r'!!', line[1:]))
            elif start and line.startswith('|-'):
                break
        if not subheaders:
            continue
        cols = [platforms(c) for c in subheaders]
        carry = {}
        for raw in re.split(r'\n\|-', table)[1:]:
            cells = []
            for line in raw.splitlines():
                if line.startswith('|') and not line.startswith('|}'):
                    cells.extend(line[1:].split('||'))
            grid = {}
            for idx, (text, remaining) in list(carry.items()):
                grid[idx] = text
                if remaining <= 1:
                    del carry[idx]
                else:
                    carry[idx] = (text, remaining-1)
            idx = 0
            for text in cells:
                while idx in grid:
                    idx += 1
                cs = re.search(r'colspan\s*=\s*[\"\']?(\d+)', text)
                rs = re.search(r'rowspan\s*=\s*[\"\']?(\d+)', text)
                span = int(cs.group(1)) if cs else 1
                value = text.split('|', 1)[1] if (cs or rs) else text
                for k in range(span):
                    grid[idx+k] = value
                    if rs and int(rs.group(1)) > 1:
                        carry[idx+k] = (value, int(rs.group(1))-1)
                idx += span
            match = re.search(r'\[\[((?:基岩版|携带版)[0-9.]+)', grid.get(0,''))
            if not match:
                continue
            row = out.setdefault(match.group(1), {})
            for i, scopes in enumerate(cols, 1):
                cell = grid.get(i, '')
                date = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', cell)
                if date and not re.search(r'\{\{(?:cn|verify)', cell, re.I):
                    y, m, d = map(int, date.groups())
                    for scope in scopes:
                        row[scope] = datetime.date(y,m,d).isoformat()
    return out

# Snapshot builder is separated from pure application for portable offline replay.
def version_key(raw, device):
    raw = str(raw).strip()
    if device == 'java':
        return raw
    if not re.fullmatch(r'\d+(?:\.\d+)+', raw):
        return raw
    parts = raw.split('.')
    if parts[0] == '1' and int(parts[1]) >= 22:
        parts = parts[1:]
    return '.'.join(str(int(x)) for x in parts)

def raw_inventory(card):
    out = [{'rawVersion':str(card['v']), 'path':'v', 'source':'catalog'}]
    keys = {'raw','v','version','rawVersion','raw_version','raw_version_all','version_all',
            'raw_versions','raw_names','aliases','merged_builds','renamed_from'}
    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == 'wiki_repair':
                    continue
                here = path+'.'+k if path else k
                if k in keys:
                    values = v if isinstance(v, list) else [v]
                    for i, value in enumerate(values):
                        if isinstance(value,(str,int)) and str(value).strip():
                            out.append({'rawVersion':str(value), 'path':here+(f'[{i}]' if isinstance(v,list) else ''),
                                        'source':path.split('.')[1] if path.startswith('meta.') else 'catalog'})
                if isinstance(v,(dict,list)):
                    walk(v,here)
        elif isinstance(obj,list):
            for i,v in enumerate(obj):
                walk(v,f'{path}[{i}]')
    walk(card.get('meta',{}),'meta')
    return out

def build_snapshot(root):
    root = pathlib.Path(root)
    pages, aliases, requests = {}, {}, []
    for file in sorted((root/'api').glob('[0-9][0-9][0-9].json')):
        provenance = json.loads(file.with_suffix('.provenance.json').read_text())
        if provenance.get('http_status') != '200':
            continue
        data = json.loads(file.read_text()).get('query',{})
        requests.append(provenance)
        for a in data.get('redirects',[]) + data.get('normalized',[]):
            aliases[a['from']] = a['to']
        for p in data.get('pages',[]):
            if not p.get('revisions'):
                continue
            rev = p['revisions'][0]
            pages[p['title']] = {'wikiTitle':p['title'], 'url':p.get('fullurl') or 'https://zh.minecraft.wiki/w/'+quote(p['title']),
              'revid':rev['revid'], 'revision_time':rev['timestamp'], 'retrieved_at':provenance['retrieved_at'],
              'raw_response':str(file.relative_to(root)), 'wikitext':rev['slots']['main']['content']}
    release_rows = parse_record(pages['基岩版版本记录']['wikitext'])
    release_titles = set(release_rows)
    edu_record = pages['教育版版本记录']
    edu_releases = set(re.findall(r'\[\[(教育版[0-9.]+)',edu_record['wikitext']))
    dev_titles = set()
    for title in ['基岩版版本记录/开发版本','教育版版本记录/开发版本']:
        # Only bullet list entries, not section parent release names.
        w = pages.get(title,{}).get('wikitext','')
        for line in w.splitlines():
            if line.startswith('*'):
                dev_titles.update(re.findall(r'\[\[((?:基岩版|携带版|教育版)[^|\]#]+)',line))
    entries = []
    def add(dev,raw,page,channel,date,evidence,stage=None,release_name=None,date_conflict=None):
        entries.append({'platform':dev,'rawVersion':raw,'key':version_key(raw,dev),
            'wikiTitle':page['wikiTitle'],'url':page['url'],'revid':page['revid'],
            'revision_time':page['revision_time'],'retrieved_at':page['retrieved_at'],
            'channel':channel,'date':date,'evidence':evidence,'development_stage':stage,
            'release_name':release_name})
        if date_conflict:
            entries[-1]['date_conflict'] = copy.deepcopy(date_conflict)
    for title,page in pages.items():
        match = re.fullmatch(r'(基岩版|携带版|教育版)([0-9.]+)',title)
        if not match:
            continue
        edition,ver = match.groups()
        parsed = parse_infobox(page['wikitext'])
        release = title in release_titles or title in edu_releases
        dev = title in dev_titles
        if not release and not dev:
            continue
        scopes = ['edu_win32','edu_uwp'] if edition=='教育版' else list(PLATFORMS)
        intro = page['wikitext'].split('\n}}',1)[-1].split('\n==',1)[0]
        for scope in scopes:
            platform = 'windows' if scope.startswith('edu_') else scope
            # Shared release date is scoped by exact release table when available.
            date = parsed['dates'].get(platform)
            date_conflict = None
            if edition != '教育版' and release:
                record_date = release_rows[title].get(platform)
                infobox_date = parsed['dates'].get(platform)
                uncertain = any(platform in platforms(c) for c in parsed['uncertain_dates'])
                if (record_date and infobox_date and record_date != infobox_date) or uncertain:
                    date_conflict = {'record_date':record_date,'infobox_date':infobox_date,'uncertain_infobox':uncertain}
                    date = None
                else:
                    date = record_date or infobox_date
                if not record_date:
                    continue
            channel = 'release' if release else None
            if dev:
                # Beta/Preview must be explicitly attached to this platform in intro.
                plain = re.sub(r"'{2,}", '', intro)
                for cm in re.finditer(r'(Beta|Preview)\s+[^（\n]+（([^）]+)）',plain,re.I):
                    if platform in platforms(cm.group(2)):
                        channel = cm.group(1).lower()
                if edition=='教育版':
                    channel = None  # no Win32/UWP-specific distribution proof
            if dev:
                explicit_scope = set(platforms(intro + parsed['internal_raw'] + parsed['date_raw']))
                if platform not in explicit_scope:
                    date = None
            stage = 'alpha' if edition=='携带版' and re.search(r'v'+re.escape(ver)+r'\s+alpha',page['wikitext'],re.I) else None
            if not channel and not date:
                continue
            add(scope,ver,page,channel,date,['exact_release_record' if release else 'exact_dev_list','infobox_date'],stage,ver if release else None,date_conflict)
            for raw in parsed['internal'].get(platform,[]):
                add(scope,raw,page,channel,date,['platform_infobox_internal'],stage,ver if release else None,date_conflict)
            # Unlabelled internals do not authorize cross-platform use without explicit date labels.
            explicit = platforms(parsed['date_raw'])
            if platform in explicit:
                for raw in parsed['unscoped_internal']:
                    add(scope,raw,page,channel,date,['unlabelled_internal_with_explicit_date_platform'],stage,ver if release else None,date_conflict)
    # Redirects are only usable when destination already has matching platform evidence.
    for source,dest in aliases.items():
        sm = re.fullmatch(r'(基岩版|携带版|教育版)([0-9.]+)',source)
        if not sm:
            continue
        for entry in list(entries):
            if entry['wikiTitle']==dest and entry['key']==version_key(entry['release_name'] or '',entry['platform']):
                e = copy.deepcopy(entry); e.update(rawVersion=sm.group(2),key=version_key(sm.group(2),entry['platform']),evidence=['explicit_redirect',source])
                # Numeric alias is not a platform package assertion: require its own platform internal.
                if any(x['key']==e['key'] and x['platform']==e['platform'] and x['wikiTitle']==dest for x in entries):
                    entries.append(e)
    return {'schema_version':1,'pages':pages,'entries':entries,'release_rows':release_rows,
            'release_titles':sorted(release_titles),'edu_releases':sorted(edu_releases),
            'dev_titles':sorted(dev_titles),'redirects':aliases,'requests':requests,
            'java_manifest':{},'legacy_hints':{},'source_inventory':[]}

def apply(docs, snapshot):
    """Return deep-copied docs and full audit; no mutation, I/O, or package edits."""
    newdocs = copy.deepcopy(docs)
    index = collections.defaultdict(list)
    from mcarc_wiki_bindings import entries_for, reviewed_entries
    exact_source_entries = entries_for(docs, snapshot) + reviewed_entries(docs, snapshot)
    resolved_entries = list(snapshot.get('entries', [])) + exact_source_entries
    for entry in resolved_entries:
        index[(entry['platform'],entry['key'])].append(entry)
    ledger, changes, coverage = [], [], []
    all_names = collections.defaultdict(set)
    stats = {}
    def resolve(device,raw):
        hits = index.get((device,version_key(raw,device)),[])
        # Ambiguous wiki target => no inference even when its date happens to match.
        if len({h['wikiTitle'] for h in hits}) > 1:
            return hits, None, 'conflict_multiple_wiki_targets'
        return hits, hits[0] if hits else None, 'verified' if hits else 'pending_no_platform_evidence'
    for device, doc in newdocs.items():
        if device not in DEVICES or not isinstance(doc,dict):
            continue
        counts = collections.Counter()
        for card in doc.get('versions',[]):
            before = {k:copy.deepcopy(card.get(k)) for k in ['channel','released']}
            names = raw_inventory(card)
            primary_hits, primary, primary_status = resolve(device,card['v'])
            # Java official id is independent from Windows artifact format.
            official = snapshot.get('java_manifest',{}).get(card['v']) if device=='java' else None
            for item in names:
                raw = item['rawVersion']
                all_names[device].add(version_key(raw,device))
                hits, hit, status = resolve(device,raw)
                java = snapshot.get('java_manifest',{}).get(raw) if device=='java' else None
                evidence = hits
                if java:
                    status = 'official_verified_wiki_pending' if not hit else 'verified'
                    evidence = hits + [java]
                notes = []
                if device=='android' and raw.startswith('a0.'):
                    notes.append('MCARC a-prefix is PE namespace; retain build/j/demo; never Java Alpha')
                if device=='java' and re.search(r'(?:j|demo|build)',raw,re.I):
                    notes.append('namespace_requires_exact_official_id')
                if not hit and not java:
                    hint = snapshot.get('legacy_hints',{}).get(device,{}).get(raw)
                    if hint:
                        notes.append({'legacy_hint_not_authority':hint})
                conflicts = []
                if hit:
                    if hit.get('channel') and card.get('channel')!=hit['channel']:
                        conflicts.append({'field':'channel','catalog':card.get('channel'),'wiki':hit['channel']})
                    if hit.get('date') and card.get('released')!=hit['date']:
                        conflicts.append({'field':'released','catalog':card.get('released'),'wiki':hit['date']})
                row = {'device':device,'cardVersion':card['v'],**item,'wikiTitle':hit['wikiTitle'] if hit else None,
                       'url':hit['url'] if hit else None,'revid':hit['revid'] if hit else None,
                       'platform':device,'channel':hit.get('channel') if hit else (java.get('type') if java else None),
                       'date':hit.get('date') if hit else (java.get('releaseTime','')[:10] if java else None),
                       'development_stage':hit.get('development_stage') if hit else None,
                       'status':status,'evidence':evidence,'conflicts':conflicts,'notes':notes}
                ledger.append(row); counts[status]+=1
            updates = {}
            if primary:
                if primary.get('channel'):
                    updates['channel'] = primary['channel']
                if primary.get('date'):
                    updates['released'] = primary['date']
                if primary.get('source_relationship') and primary.get('channel'):
                    updates['channels'] = [primary['channel']]
            # Official manifest is primary for Java, Wiki record never overrides it.
            if official:
                updates['channel'] = official['type'] if official['type'] in ['release','snapshot'] else 'old'
                updates['released'] = official['releaseTime'][:10]
            updates = {k:v for k,v in updates.items() if v!=card.get(k)}
            if primary and primary.get('source_relationship'):
                # A shared article can be verified even while package channel is
                # still pending. Preserve the raw source dates and uncertainty.
                meta = card.setdefault('meta', {})
                repair = meta.setdefault('wiki_repair', {'original': before})
                repair['evidence'] = copy.deepcopy(primary)
            if updates:
                meta = card.setdefault('meta',{})
                if 'wiki_repair' not in meta:
                    meta['wiki_repair'] = {'original':before,'evidence':copy.deepcopy(primary or official)}
                for k,v in updates.items():
                    card[k] = v
                changes.append({'device':device,'v':card['v'],'before':before,'updates':updates})
        stats[device] = {'cards':len(doc.get('versions',[])),'ledger_rows':sum(counts.values()),'status':dict(counts)}
    # Exact metadata coverage, not guessed numeric-prefix coverage and not downloads.
    seen = set()
    for e in snapshot.get('entries',[]):
        key = (e['platform'],e['release_name'] or e['wikiTitle'])
        if key in seen or e['platform'] not in docs:
            continue
        seen.add(key)
        related = [x for x in snapshot['entries'] if x['platform']==e['platform'] and x['wikiTitle']==e['wikiTitle']]
        if not any(x['key'] in all_names[e['platform']] for x in related):
            coverage.append({'platform':e['platform'],'wikiTitle':e['wikiTitle'],'url':e['url'],
                'revid':e['revid'],'date':e['date'],'channel':e['channel'],
                'class':'wiki_metadata_no_exact_catalog_package_identity','download_created':False})
    for device, doc in newdocs.items():
        if device in DEVICES and isinstance(doc,dict):
            assert [x['v'] for x in doc.get('versions',[])] == [x['v'] for x in docs[device].get('versions',[])]
            for a,b in zip(doc.get('versions',[]),docs[device].get('versions',[])):
                assert a.get('offers')==b.get('offers')
    source_ledger = []
    for item in snapshot.get('source_inventory',[]):
        hits, hit, status = resolve(item['platform'],item['rawVersion'])
        if item.get('namespace') not in (None,'vanilla','java_official'):
            hit = None; status = 'pending_separate_namespace'
        official = snapshot.get('java_manifest',{}).get(item['rawVersion']) if item['platform']=='java' else None
        source_ledger.append({'rawVersion':item['rawVersion'],'platform':item['platform'],'source':item['source'],
            'source_path':item['source_path'],'namespace':item.get('namespace'),
            'wikiTitle':hit['wikiTitle'] if hit else None,'url':hit['url'] if hit else None,
            'revid':hit['revid'] if hit else None,'date':hit.get('date') if hit else (official.get('releaseTime','')[:10] if official else None),
            'channel':hit.get('channel') if hit else (official.get('type') if official else None),
            'development_stage':hit.get('development_stage') if hit else None,
            'status':status,'evidence':hits if hit else ([official] if official else []),
            'conflict':{'source_record_preserved':item['record']},
            'catalog_exact_name_present':version_key(item['rawVersion'],item['platform']) in all_names[item['platform']]})
    java_names = {v['v']:v for v in docs.get('java',{}).get('versions',[])}
    java_artifact_ledger = []
    for package in snapshot.get('java_windows_server',[]):
        raw = package['raw_id']; hits,hit,status = resolve('java',raw)
        java_artifact_ledger.append({'rawVersion':raw,'artifact':'windows_server','platform':'java',
            'wikiTitle':hit['wikiTitle'] if hit else None,'url':hit['url'] if hit else None,'revid':hit['revid'] if hit else None,
            'official':snapshot.get('java_manifest',{}).get(raw),'package':package,
            'existing_card':raw in java_names,'new_card_created':False,
            'artifact_present':any(o.get('artifact')=='windows_server' and o.get('source')=='mojang' for o in java_names.get(raw,{}).get('offers',[])),
            'status':'official_id_bound' if raw in java_names else 'pending_missing_official_card'})
    return newdocs, {'summary':{'cards':sum(v['cards'] for v in stats.values()),'cards_changed':len(changes),
            'source_ledger_rows':len(source_ledger),'source_statuses':dict(collections.Counter(r['status'] for r in source_ledger)),
            'java_windows_server_count':len(java_artifact_ledger),
            'java_windows_server_ids_bound':sum(r['existing_card'] for r in java_artifact_ledger),
            'java_windows_server_wiki_linked':sum(bool(r['wikiTitle']) for r in java_artifact_ledger),
            'java_windows_server_artifact_missing':sum(not r['artifact_present'] for r in java_artifact_ledger),
            'ledger_rows':len(ledger),'coverage_gaps':len(coverage),'by_device':stats,
            'statuses':dict(collections.Counter(r['status'] for r in ledger)),
            'rows_with_conflicts':sum(bool(r['conflicts']) for r in ledger)},
            'changes':changes,'ledger':ledger,'coverage_gaps':coverage,
            'source_ledger':source_ledger,'java_artifact_ledger':java_artifact_ledger}

def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=pathlib.Path,required=True,help='directory containing platform JSON; parent/data also accepted')
    parser.add_argument('--snapshot',type=pathlib.Path,default=pathlib.Path(__file__).with_name('wiki_snapshot.json'))
    parser.add_argument('--output-dir',type=pathlib.Path,required=True,help='only explicit output directory is written; never modifies input')
    args = parser.parse_args()
    data = args.data_dir/'data' if (args.data_dir/'data').is_dir() else args.data_dir
    docs = {d:json.loads((data/(d+'.json')).read_text()) for d in DEVICES if (data/(d+'.json')).exists()}
    snapshot = json.loads(args.snapshot.read_text())
    newdocs, report = apply(docs,snapshot)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    for device,doc in newdocs.items():
        (args.output_dir/(device+'.json')).write_text(json.dumps(doc,ensure_ascii=False))
    for key in ['summary','changes','ledger','coverage_gaps','source_ledger','java_artifact_ledger']:
        (args.output_dir/(key+'.json')).write_text(json.dumps(report[key],ensure_ascii=False,indent=2))
    print(json.dumps(report['summary'],ensure_ascii=False,indent=2))

if __name__ == '__main__':
    cli()
