"""Offline six-platform identity audit. Inputs explicit; no network or _all lookup.
Exact Wiki releases and development builds are eligible for display grouping. Prefix/tail zero,
shared URLs, aliases, and internal build metadata nominate candidates, not proof.
"""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

PLATFORMS = ('java','android','ios','windows','edu_win32','edu_uwp')

def file_urls(v):
    return {o['url'] for o in v.get('offers', []) if o.get('url') and
            o.get('scope') == 'file' and o.get('kind') not in ('directory','site','page')}

def package_ids(v):
    out = set()
    for o in v.get('offers', []):
        if o.get('scope') not in ('file', 'package') or o.get('kind') in ('directory', 'site', 'page'):
            continue
        text = unquote(urlparse(o.get('url','')).path)
        out.update(re.findall(r'Microsoft\.Minecraft(?:UWP|WindowsBeta|WindowsPreview)_([0-9]+(?:\.[0-9]+){3})_', text, re.I))
    return out

def source_wiki_entries(platform, versions, current_bindings=None, wiki_entries=()):
    """Replay exact per-artifact bindings, never a prefix or shared-page guess."""
    out = []
    for v in versions:
        meta = v.get('meta') or {}
        e = (meta.get('wiki_repair') or {}).get('evidence') or {}
        rel = e.get('source_relationship') or {}
        records = (meta.get('mcarc_static') or {}).get('source_records') or []
        title = e.get('wikiTitle')
        if not e.get('date'):
            presentations = [x for x in wiki_entries if x.get('platform') == platform
                             and x.get('wiki_title') == title and x.get('channel') == v.get('channel')
                             and x.get('role') in ('release_name','development_name') and x.get('revid')
                             and re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(x.get('date', '')))]
            dates = {x['date'] for x in presentations}
            if len(dates) == 1:
                e = dict(e, date=next(iter(dates)), presentation_date_evidence=presentations,
                         source_revision_date_not_asserted=True)
        if (not ordinary_identity(v) or v.get('device') != platform or platform != 'android' or e.get('platform') != platform or
                e.get('rawVersion') != v['v'] or not e.get('revid') or
                not title or unquote(urlparse(e.get('url', '')).path).split('/w/')[-1] != title or
                rel.get('kind') != 'exact_source_metadata_to_wiki' or
                not rel.get('module_revid') or not rel.get('record_revid') or
                e.get('channel') != v.get('channel') or
                v.get('channel') not in ('release', 'beta', 'preview') or not records):
            continue
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(e.get('date', ''))):
            e = dict(e, date=None, presentation_date_unknown=True,
                     presentation_date_evidence=[x for x in wiki_entries if x.get('platform') == platform
                         and x.get('wiki_title') == title and x.get('date_conflict')])
        current = None
        if current_bindings is not None:
            current = next((b for b in current_bindings if b.get('raw_version') == v['v']), None)
            if not current or not current.get('current_code_binding_verified') or current.get('wiki_title') != title:
                continue
        artifacts = rel.get('artifacts') or []
        if not artifacts:
            continue
        valid = True
        for record in records:
            code = str((record.get('artifact') or {}).get('内部版本号', ''))
            hits = [a for a in artifacts if str(a.get('artifact_code')) == code
                    and a.get('arch') == record.get('arch') and
                    a.get('source_url') == record.get('sourceURL')]
            if (record.get('platform') != platform or record.get('rawVersion') != v['v'] or
                    record.get('variant') != 'ordinary' or not code or not hits):
                valid = False
                break
            for hit in hits:
                rows = hit.get('rows') or []
                if not rows or any(r.get('branch') != 'main' or not r.get('revision') or
                                   r.get('pageLink') != title or
                                   str(r.get('versionCode')) != code or
                                   r.get('abi') != record.get('arch') for r in rows):
                    valid = False
        if not valid:
            continue
        if current is not None:
            fields = ('branch','revision','abi','pageLink','versionCode')
            expected = {tuple(str(r.get(k,'')) for k in fields)
                        for a in artifacts for r in a.get('rows', [])}
            current_artifacts = current.get('artifacts') or []
            actual = {tuple(str(r.get(k,'')) for k in fields)
                      for a in current_artifacts for r in a.get('matches', [])}
            if not current_artifacts or any(not a.get('ok') for a in current_artifacts) or not expected <= actual:
                continue
        match = re.fullmatch(r'(?:携带版|基岩版)([0-9][0-9A-Za-z.\-]*)', title)
        if not match:
            continue
        canonical = match.group(1)
        entry = dict(e, wiki_title=title, raw=v['v'], key=v['v'], role='internal',
                     basis='exact_source_metadata_to_wiki', presentation_verified=False)
        if current is not None:
            entry['current_binding'] = current
        out.append(entry)
        # This is a presentation record for the Wiki build, not a new raw card.
        if canonical in {x['v'] for x in versions}:
            out.append(dict(entry, key=canonical, raw=canonical,
                            role='release_name' if v['channel'] == 'release' else 'development_name',
                            presentation_verified=True))
    return out


def ordinary_identity(v):
    """Special editions and J branch are not ordinary release aliases."""
    meta = v.get('meta') or {}
    static = meta.get('mcarc_static') or {}
    records = static.get('source_records') or []
    variants = {static.get('variant', 'ordinary')} | {r.get('variant', 'ordinary') for r in records}
    rows = [r for a in ((meta.get('wiki_repair') or {}).get('evidence') or {}).get('source_relationship', {}).get('artifacts', []) for r in a.get('rows', [])]
    editions = {v.get('edition'), meta.get('edition')} | {r.get('edition') for r in records}
    return (variants <= {'ordinary', '', None} and editions <= {'pocket','bedrock','',None}
            and all(r.get('branch') == 'main' for r in rows))


def audit_platform(platform, versions, entries, current_bindings=None):
    by = {v['v']:v for v in versions}
    source_entries = source_wiki_entries(platform, versions, current_bindings, entries)
    entries = list(entries) + source_entries
    # A nullable development index label does not itself assert beta/preview.
    # Resolve only when the same platform/article has one explicit internal channel.
    resolved = []
    internal_channels = defaultdict(set)
    for entry in entries:
        if entry.get('platform') == platform and entry.get('role') == 'internal' and entry.get('channel') in ('beta','preview'):
            internal_channels[entry.get('wiki_title')].add(entry['channel'])
    for entry in entries:
        e = dict(entry)
        if e.get('platform') == platform and e.get('role') == 'development_name' and e.get('channel') is None:
            channels = internal_channels[e.get('wiki_title')]
            if len(channels) == 1:
                e['channel'] = next(iter(channels))
                e['channel_basis'] = 'same_exact_platform_article_internal'
        resolved.append(e)
    entries = resolved
    exact = defaultdict(list)
    family = defaultdict(list)
    for e in entries:
        if e['platform'] == platform:
            exact[e['key']].append(e)
            family[e['wiki_title']].append(e)
    candidates = defaultdict(set)
    def add(a,b,why):
        if a != b and a in by and b in by:
            candidates[tuple(sorted((a,b)))].add(why)
    for name in by:
        parts = name.split('.')
        for i in range(1,len(parts)):
            add(name,'.'.join(parts[:i]),'numeric_prefix_candidate')
        meta = by[name].get('meta') or {}
        source = meta.get('mcarc') or {}
        if source.get('raw') == name:
            add(name,source.get('version'),'explicit_mcarc_candidate')
        for alias in meta.get('aliases') or []:
            add(name,alias,'source_alias_candidate')
    for title, es in family.items():
        names = {e['key'] for e in es if e['key'] in by}
        for a,b in combinations(sorted(names),2):
            add(a,b,'exact_platform_wiki_candidate')
    url_index, pkg_index = defaultdict(set), defaultdict(set)
    for name,v in by.items():
        for url in file_urls(v):url_index[url].add(name)
        if platform == 'windows':
            for pkg in package_ids(v):pkg_index[pkg].add(name)
    for idx, reason in [(url_index,'shared_file_url_candidate'),(pkg_index,'same_windows_package_id_candidate')]:
        for names in idx.values():
            # Broadly reused file shares still become candidates, never release proof.
            for a,b in combinations(sorted(names),2):add(a,b,reason)
    relations = []
    for (a,b), reasons in sorted(candidates.items()):
        av,bv = by[a],by[b]
        ae,be = exact[a],exact[b]
        ar = [e for e in ae if e.get('channel') == av.get('channel') and e.get('channel') in ('release','beta','preview') and e['role'] in ('release_name','development_name','internal')]
        br = [e for e in be if e.get('channel') == bv.get('channel') and e.get('channel') in ('release','beta','preview') and e['role'] in ('release_name','development_name','internal')]
        at,bt = {e['wiki_title'] for e in ar},{e['wiki_title'] for e in br}
        shared = sorted(file_urls(av)&file_urls(bv))
        evidence, conflict = [], []
        same = at & bt
        if len(at)==len(bt)==len(same)==1:
            title = next(iter(same))
            name_keys = {e['key'] for e in ar+br if e['role'] in ('release_name','development_name')}
            if len(name_keys) == 1 and any(e['role'] == 'internal' for e in ar+br):
                evidence.append({'type':'exact_platform_wiki_release_and_internal' if av.get('channel') == 'release' else 'exact_platform_wiki_development_and_internal',
                                 'wiki_title':title,'entries':ar+br})
        source_pair = None
        for left,right in [(av,bv),(bv,av)]:
            source = (left.get('meta') or {}).get('mcarc') or {}
            if source.get('raw')==left['v'] and source.get('version')==right['v']:
                releases = [e for e in exact[right['v']] if e['role']=='release_name' and e['channel']=='release']
                if releases and shared:
                    source_pair=(left,right,releases)
                    evidence.append({'type':'explicit_source_mapping_and_exact_urls','source':'mcarc',
                                     'raw':source['raw'],'version':source['version'],
                                     'shared_file_urls':shared,'entries':releases})
        if platform=='windows':
            common_pkg=package_ids(av)&package_ids(bv)
            matched=[]
            for pkg in sorted(common_pkg):
                hits=[e for es in family.values() for e in es if e['role']=='internal' and e['raw']==pkg and e['channel']=='release']
                for hit in hits:
                    release_keys={e['key'] for e in family[hit['wiki_title']] if e['role']=='release_name' and e['channel']=='release'}
                    if release_keys & {a,b}:
                        matched.append({'internal':pkg,'entry':hit})
            if matched:evidence.append({'type':'exact_windows_package_id_and_platform_wiki','packages':matched})
            if common_pkg and not matched:conflict.append('shared_package_id_not_in_exact_platform_release_internal')
        if platform=='java':
            status='separate_release';conflict.append('distinct_java_official_ids_never_fold')
        elif not ordinary_identity(av) or not ordinary_identity(bv):
            status='separate_release';conflict.append('special_edition_variant_or_branch')
        elif at and bt and not same:
            status='separate_release';conflict.append('different_exact_platform_release_identity')
        elif av.get('channel') != bv.get('channel') or av.get('channel') not in ('release','beta','preview'):
            known_channels = {'release','beta','preview','snapshot','old'}
            status=('separate_release' if av.get('channel') in known_channels and
                    bv.get('channel') in known_channels and
                    av.get('channel')!=bv.get('channel') else 'ambiguous')
            conflict.append('not_both_formal_release')
        elif evidence:
            status='verified_same_release'
        else:status='ambiguous'
        relations.append({'platform':platform,'members':[a,b],'status':status,
                          'candidate_bases':sorted(reasons),'evidence':evidence,
                          'conflicts':conflict,'shared_file_urls':shared,
                          'channels':[av.get('channel'),bv.get('channel')]})
    # Components are presentation-only; any explicit contradictory edge vetoes its component.
    parent={n:n for n in by}
    def find(n):
        while parent[n]!=n:n=parent[n]
        return n
    for r in relations:
        if r['status']=='verified_same_release':
            a,b=r['members'];parent[find(a)]=find(b)
    components=defaultdict(list)
    for n in by:components[find(n)].append(n)
    groups=[]
    for members in components.values():
        if len(members)<2:continue
        related=[r for r in relations if set(r['members'])<=set(members)]
        if any(r['status']=='separate_release' for r in related):continue
        es=[e for n in members for e in exact[n] if e.get('channel') == by[n].get('channel') and e['role'] in ('release_name','development_name')]
        names=sorted({e['key'] for e in es}, key=lambda n:(len(n.split('.')),n))
        if len(names)!=1:continue
        representative=names[0]
        if representative not in members:continue
        titles={e['wiki_title'] for e in es}
        internals=sorted({e['raw'] for t in titles for e in family[t] if e['role']=='internal' and e['channel']=='release'})
        groups.append({'id':platform+':'+representative,'platform':platform,
                       'status':'verified_same_release','channel':by[representative].get('channel'),'display_name':representative,
                       'representative':representative,'members':[n for n in by if n in members],
                       'internals':internals,'evidence':[ev for r in related if r['status']=='verified_same_release' for ev in r['evidence']],
                       'artifact_equivalence':'not_asserted'})
    # A canonical Wiki build may have no raw canonical card. Keep the existing
    # raw representative/path; only its presentation identity changes.
    bound = defaultdict(list)
    for e in source_entries:
        if e['role'] == 'internal':
            bound[(e['wiki_title'], e['channel'])].append(e)
    for (title, channel), proofs in bound.items():
        display = re.fullmatch(r'(?:携带版|基岩版)([0-9][0-9A-Za-z.\-]*)', title).group(1)
        related_groups = [g for g in groups if g['display_name'] == display and g.get('channel') == channel]
        names = {e['key'] for e in proofs}
        for group in related_groups:
            names.update(group['members'])
        if display in by and by[display].get('channel') == channel and ordinary_identity(by[display]):
            canonical_titles = {e['wiki_title'] for e in exact[display]
                                if e.get('channel') == channel and e.get('basis') != 'exact_source_metadata_to_wiki'}
            if not canonical_titles or canonical_titles == {title}:
                names.add(display)
        if any(r['status'] == 'separate_release' and set(r['members']) <= names for r in relations):
            continue
        if len({by[n].get('channel') for n in names}) != 1:
            continue
        representative = display if display in names else next(n for n in by if n in names)
        presentation = dict(proofs[0], key=display, raw=display,
                            role='release_name' if channel == 'release' else 'development_name',
                            presentation_verified=True)
        proof = {'type':'exact_source_metadata_to_wiki_build', 'wiki_title':title,
                 'entries':proofs + [presentation]}
        groups = [g for g in groups if g not in related_groups]
        groups.append({'id':platform+':'+display, 'platform':platform, 'channel':channel,
                       'status':'verified_same_release', 'display_name':display,
                       'representative':representative, 'members':[n for n in by if n in names],
                       'source_metadata_sha256':{e['key']:hashlib.sha256(json.dumps((by[e['key']].get('meta') or {}).get('mcarc_static'),sort_keys=True,ensure_ascii=False).encode()).hexdigest() for e in proofs},
                       'internals':sorted({str(r['versionCode']) for e in proofs for a in e['source_relationship']['artifacts'] for r in a['rows']}),
                       'evidence':[ev for g in related_groups for ev in g['evidence']] + [proof],
                       'artifact_equivalence':'not_asserted'})
    return {'relations':relations,'groups':groups,'counts':{'cards':len(versions),
             'offers':sum(len(v.get('offers',[])) for v in versions),'candidate_pairs':len(relations),
             **dict(Counter(r['status'] for r in relations)),'groups':len(groups),
             'grouped_cards':sum(len(g['members']) for g in groups)}}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--data',required=True,type=Path);ap.add_argument('--entries',required=True,type=Path);ap.add_argument('--out',required=True,type=Path);ap.add_argument('--current-bindings',type=Path);args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    entries=json.loads(args.entries.read_text())
    bindings=json.loads(args.current_bindings.read_text()) if args.current_bindings else None
    mapping={'schema_version':1,'policy':'exact platform/channel Wiki release or development-build presentation; preserve raw identity and complete offers; no byte equality',
             'inputs':{'wiki_entries_sha256':hashlib.sha256(args.entries.read_bytes()).hexdigest()},'groups':[]}
    counts={};relations=[]
    for platform in PLATFORMS:
        path=args.data/(platform+'.json');doc=json.loads(path.read_text());result=audit_platform(platform,doc['versions'],entries,current_bindings=bindings if platform=='android' else None)
        counts[platform]=result['counts'];mapping['groups'].extend(result['groups']);relations.extend(result['relations'])
        mapping['inputs'][platform+'_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        (args.out/(platform+'-audit.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    (args.out/'release_relations.json').write_text(json.dumps(mapping,ensure_ascii=False,indent=2))
    (args.out/'relations.json').write_text(json.dumps(relations,ensure_ascii=False,indent=2))
    (args.out/'counts.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2));print(json.dumps(counts,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
