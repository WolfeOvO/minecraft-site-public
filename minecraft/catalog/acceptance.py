"""Independent read-only checks for controls, fragments and historical content."""
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit,urljoin,unquote
from typing import Any
import re
from lxml import html
from .audit import audit_controls
from .compatibility import INTERNAL_ANCHOR

FILE=re.compile(r'\.(?:apk|apks|xapk|zip|jar|exe|msi|msix|msixbundle|msixvc|appx|appxbundle|dmg|pkg|deb|rpm|7z|rar|tar|gz|xz|bz2|ipa|cipx|torrent|appimage)(?:[?#]|$)',re.I)


def tree(text) -> Any:
    if hasattr(text,'xpath'):return text
    document=html.fromstring(text or '<article></article>')
    articles=document.xpath('//article')
    return articles[0] if articles else document


def tab_paths(root):
    labels={};result={}
    by_for={n.get('for'):' '.join(n.text_content().split()) for n in root.xpath('.//label[@for]')}
    for tabset in root.xpath('.//div[contains(concat(" ",normalize-space(@class)," ")," tabbed-set ")]'):
        inputs=tabset.xpath('./input')
        names={n.get('for'):' '.join(n.text_content().split()) for n in tabset.xpath('./div[contains(@class,"tabbed-labels")]/label')}
        blocks=tabset.xpath('./div[contains(@class,"tabbed-content")]/div[contains(@class,"tabbed-block")]')
        for radio,block in zip(inputs,blocks):labels[block]=names.get(radio.get('id'),'')
    for radio in root.xpath('.//input[@id]'):
        path=[labels[n] for n in reversed(list(radio.iterancestors())) if labels.get(n)]
        label=by_for.get(radio.get('id'))
        if label is not None:result[radio.get('id')]=path+[label]
    return result


def audit_compatibility_page(text,contract):
    root=tree(text);by_id=defaultdict(list)
    for node in root.xpath('descendant-or-self::*[@id]'):by_id[node.get('id')].append(node)
    paths=tab_paths(root);failures=[]
    tabs={r['id']:r for r in contract.get('tabs',[])}
    headings={r['id']:r for r in contract.get('headings',[])}
    for ident in contract.get('ids',[]):
        if ident=='__skip':continue
        nodes=by_id.get(ident,[])
        if not nodes and INTERNAL_ANCHOR.match(ident):
            # Same narrow policy as attach_aliases: only MkDocs' generated
            # tab/code ids are exempt, never a hand-written anchor.
            continue
        if len(nodes)!=1:failures.append({'id':ident,'reason':'missing_or_duplicate'});continue
        node=nodes[0]
        if ident in tabs:
            target=node.get('data-tab-target') or ident
            if paths.get(target)!=tabs[ident].get('target_path',tabs[ident]['path']):
                failures.append({'id':ident,'reason':'wrong_tab_owner'})
        elif ident in headings:
            target=node.get('data-anchor-target') or ident
            owners=by_id.get(target,[]);expected=headings[ident]
            if len(owners)!=1 or owners[0].tag!='h'+str(expected['level']):
                failures.append({'id':ident,'reason':'wrong_heading_owner'})
            elif expected['level']!=1:
                from scripts.markdown_style import heading_key
                if heading_key(owners[0].text_content())!=heading_key(expected['text']):
                    failures.append({'id':ident,'reason':'wrong_heading_text'})
    return {'success':not failures,'failures':failures,'identities':len(contract.get('ids',[]))}


def audit_editorial_page(text,document):
    from .editorial import render_editorial
    before=tree('<article>'+render_editorial(document)+'</article>');after=tree(text)
    def norm(value):return re.sub(r'\s+','',value).replace('¶','')
    missing=[];offset=0;content=norm(after.text_content())
    for value in before.xpath('.//text()'):
        wanted=norm(value)
        if not wanted:continue
        found=content.find(wanted,offset)
        if found<0:missing.append({'kind':'text','value':value[:160]})
        else:offset=found+len(wanted)
    for attr in ('href','src','alt','title'):
        expected=Counter(before.xpath('.//@'+attr));actual=Counter(after.xpath('.//@'+attr))
        for value,count in (expected-actual).items():missing.append({'kind':attr,'value':value,'count':count})
    return {'success':not missing,'failures':missing}


def undeclared_downloads(text):
    result=[]
    for node in tree(text).xpath('descendant-or-self::a[@href]'):
        url=node.get('href');parsed=urlsplit(url)
        if parsed.scheme not in ('http','https'):continue
        download=(node.get('data-k') or node.xpath('.//*[@data-k]') or FILE.search(parsed.path) or '/releases/download/' in parsed.path
            or parsed.hostname in ('pan.baidu.com','pan.quark.cn','pan.xunlei.com','drive.uc.cn') and parsed.path!='/')
        if download and not node.get('data-presentation-id'):result.append(url)
    return result


def audit_owned_controls(text,controls):
    return audit_controls(html.tostring(tree(text),encoding='unicode'),controls)


def audit_projection_ancestry(controls,payloads):
    """Verifier-owned expectations derive from structured namespace identity."""
    from copy import deepcopy
    from ..server import SOURCE_LABEL as SERVER_LABELS,CHANNEL_LABEL
    from ..launchers import DEVICE_TABS
    from scripts.markdown_style import inline_text
    devices={key:label for label,key in DEVICE_TABS}
    channels={}
    for key,core in payloads.get('server.json',{}).get('cores',{}).items():
        counts=Counter(v.get('channel')if v.get('channel')in CHANNEL_LABEL else 'release'
                       for v in core.get('versions',[]))
        for channel,count in counts.items():
            channels[(key,channel)]=[f'{CHANNEL_LABEL[channel]} · {count}']if len(counts)>1 else []
    launchers={}
    for device,items in payloads.get('launchers-effective.json',{}).get('data',{}).items():
        for item in items:
            # Component titles use this typography pass before reaching the DOM.
            # Apply it only to the expected source label; compare actual ancestry
            # exactly so another project/device cannot pass as this owner.
            tab=inline_text((item.get('abbr')or item.get('title')or '启动器').strip())
            own=([item['catalog_control']]if item.get('catalog_control')else [])+[
                row['catalog_control']for row in item.get('catalog_cloud_downloads')or []]
            for row in own:launchers[row['presentation_id']]=[devices[device],tab]
    libraries={}
    for library,data in payloads.get('atomlib.json',{}).get('libraries',{}).items():
        for group in data.get('groups')or data.get('products')or []:
            for item in group.get('files')or []:
                if item.get('catalog_control'):
                    libraries[item['catalog_control']['presentation_id']]=[]if library=='java'else [group['label']]
    result=[]
    for raw in controls:
        row=deepcopy(raw);namespace=row.get('namespace');ident=row['presentation_id']
        if namespace=='server.json':
            row['dom_tabs']=channels.get((row['owner'][0],row['owner'][2]),[])+(
                []if 'all_builds'in row['owner']else [SERVER_LABELS[row['source_id']]])
        elif namespace in ('launchers.json','launchers_extra.json'):
            if ident not in launchers:raise ValueError('Visible launcher lacks exact device/project owner')
            row['dom_tabs']=launchers[ident]
        elif namespace=='atomlib.json':row['dom_tabs']=libraries[ident]
        result.append(row)
    return result


def source_coverage(documents,payloads,verified,unowned):
    """Recompute record/control denominators; upstream failure is never success."""
    registry=payloads.get('source-registry.json')or {}
    declared={**registry.get('platform_sources',{}),**registry.get('ancillary_sources',{})}
    ancillary=payloads.get('ancillary-catalog.json',{}).get('controls',[])
    controls=payloads.get('render-contract.json',{}).get('controls')
    fallback={row['presentation_id']:{'source_id':row['source_id'],
              'catalog_visible':row.get('catalog_visible')}for row in ancillary}if controls is None else None
    counts=defaultdict(Counter);versions=defaultdict(set)
    # Only small counters/control identities survive each platform. Defer the
    # registry check until the last document so later declarations retain their
    # original precedence without materializing every platform at once.
    for platform,document in (documents.items()if hasattr(documents,'items')else documents):
        declared.update(document['source_registry'])
        for version in document['versions']:
            for offer in version['offers']:
                source=offer['source_id'];row=counts[source]
                versions[source].add((platform,version['version_id']))
                row['offers']+=1;row['observations']+=offer.get('observation_count',1)
                row['visible_offers'if offer['catalog_visible']else 'excluded_offers']+=1
                row['historical_only_offers']+=int(offer.get('evidence_level')=='legacy_publication_only')
            if fallback is not None:
                for row in version.get('presentation',{}).get('entries',[]):
                    fallback[row['presentation_id']]={'source_id':row['source_id'],
                        'catalog_visible':row.get('catalog_visible')}
    rows={key:{'source_id':key,'label':value['label'],'versions':0,'offers':0,'observations':0,
               'visible_offers':0,'excluded_offers':0,'historical_only_offers':0,
               'ancillary_controls':0,'presentations':0,'source_status':[]}
          for key,value in declared.items()}
    unknown=set(counts)-set(rows);active=set()
    for source,row in counts.items():
        if source in rows:rows[source].update(row)
    for control in ancillary:
        source=control['source_id']
        if source in rows:rows[source]['ancillary_controls']+=1
        else:unknown.add(source)
    if controls is None:
        assert fallback is not None
        controls=fallback
    for control in controls.values():
        if control.get('catalog_visible')is False:continue
        source=control['source_id'];active.add(source)
        if source in rows:rows[source]['presentations']+=1
        else:unknown.add(source)
    status_rows=payloads.get('catalog.json',{}).get('sources',[])
    for status in status_rows:
        if status.get('key')in rows:rows[status['key']]['source_status'].append({'namespace':'platform',**status})
    server_status=payloads.get('server.json',{}).get('sources',{})
    for source,status in server_status.items():
        if source in rows:rows[source]['source_status'].append({'namespace':'server','adapter_id':source,**status})
    for source,row in rows.items():
        row['versions']=len(versions[source])
        row['validation']='verified_visible_controls'if source in active and source in verified else (
            'missing_visible_controls'if source in active else 'no_visible_records')
        if not row['source_status']:
            row['source_status']=[{'namespace':'frozen_evidence','ok':None,'state':'not_declared_by_source_snapshot'}]
    return {'success':not unknown and not unowned and active==set(verified),
            'sources_expected':sorted(active),'sources_verified':sorted(verified),
            'unregistered_sources':sorted(unknown),'sources':[rows[k]for k in sorted(rows)],
            'server_adapter_statuses':server_status,
            'scope':'frozen input and DOM consistency; not upstream freshness or binary verification'}


def audit_published_routes(projected,baseline):
    """Use the serving publication's full routes, not a self-selected catalog."""
    if (baseline.get('schema_version')!=1 or baseline.get('kind')!='published-route-baseline'
            or not re.fullmatch(r'[0-9a-f]{40}',baseline.get('publication_commit')or '')
            or not re.fullmatch(r'[0-9a-f]{64}',baseline.get('publication_sha256')or '')
            or set(baseline.get('routes')or {})!={'mc','game','svdl'}):
        raise ValueError('Exact published route baseline required')
    projected=Path(projected);missing=[];count=0
    for site,routes in baseline['routes'].items():
        if not isinstance(routes,list)or not routes or len(set(routes))!=len(routes):
            raise ValueError('Complete unique published route array required')
        for route in routes:
            from pathlib import PurePosixPath
            if (not isinstance(route,str)or PurePosixPath(route).is_absolute()
                    or str(PurePosixPath(route))!=route or '..'in route.split('/')
                    or not route.endswith('.html')or '\\'in route):
                raise ValueError('Unsafe published route')
            count+=1;path=projected/site/route
            if path.is_symlink()or not path.is_file()or path.stat().st_size==0:
                missing.append(site+'/'+route)
    return {'success':not missing,'publication_commit':baseline['publication_commit'],
            'routes_expected':count,'missing_routes':sorted(missing)}


def audit_all(store,projected,*,progress=None,output=None):
    if store.manifest.get('schema_version')==2:
        from .bounded_acceptance import audit_all as bounded_audit
        return bounded_audit(store,projected,output=output,progress=progress)
    projected=Path(projected);contract=store.payload('render-contract.json')
    by_id=contract['controls'];routes=contract['routes']
    unowned=[];static=[];control_rows=[];visited=set();sources=set()
    compatibility=store.payload('compatibility.json')['routes'];compat_rows=[];content_rows=[]
    editorial=store.payload('editorial-content.json')['routes']
    contexts={name:store.payload(name)for name in ('launchers-effective.json','atomlib.json','server.json')
              if name in store.manifest.get('payloads',{})}
    by_id={row['presentation_id']:row for row in audit_projection_ancestry(list(by_id.values()),contexts)}
    for site in ('mc','game','svdl'):
        for number,path in enumerate(sorted((projected/site).rglob('*.html')),1):
            route=path.relative_to(projected/site).as_posix();root=tree(path.read_text())
            if site=='mc' and route in compatibility:
                compat_rows.append({'route':route,**audit_compatibility_page(root,compatibility[route])})
            if site=='mc' and route in editorial:
                content_rows.append({'route':route,**audit_editorial_page(root,editorial[route])})
            # These upstream apps own independent versioned JSON/API contracts;
            # their files are still sealed and compared in the static file maps.
            if route.startswith(('spectrollay/','bbk/')):continue
            location=site+'/'+route;visited.add(location)
            expected=[by_id[ident]for ident in routes.get(location,[])]
            observed=audit_owned_controls(root,expected)
            if expected or observed['actual']:
                control_rows.append({'site':site,'route':route,**observed})
                if observed['success']:sources.update(row['source_id'] for row in expected)
            unowned.extend({'site':site,'route':route,'href':url} for url in undeclared_downloads(root))
            for node in root.xpath('.//*[@src]'):
                url=node.get('src');parts=urlsplit(url)
                if parts.scheme or parts.netloc or not parts.path:continue
                resolved=unquote(urlsplit(urljoin('https://example.test/'+route,url)).path).lstrip('/')
                if not (projected/site/resolved).is_file():static.append({'site':site,'route':route,'asset':resolved})
            if progress and number%100==0:progress({'site':site,'pages':number,'compatibility':len(compat_rows),'content':len(content_rows)})
    missing=sorted(set(routes)-visited)
    missing_compat=sorted(set(compatibility)-{r['route'] for r in compat_rows})
    missing_content=sorted(set(editorial)-{r['route'] for r in content_rows})
    payload_names=('source-registry.json','catalog.json','server.json','ancillary-catalog.json')
    coverage_payloads={name:store.payload(name)for name in payload_names if name in store.manifest.get('payloads',{})}
    coverage_payloads['render-contract.json']=contract
    coverage=source_coverage(((p,store.platform(p,detached=False))for p in store.manifest['platforms']),coverage_payloads,sources,
                             {row['href']for row in unowned})
    published=audit_published_routes(projected,store.payload('published-routes.json'))
    return {
        'all-source-audit.json':{**coverage,'success':coverage['success']and not missing and not unowned and all(r['success'] for r in control_rows),
            'missing_routes':missing,'rows':control_rows,'unowned_downloads':unowned,
            'sources_verified':sorted(sources),'registered_controls':len(by_id)},
        'compatibility-audit.json':{'success':published['success']and not missing_compat and all(r['success'] for r in compat_rows),
            'missing_routes':sorted(set(missing_compat)|set(published['missing_routes'])),
            'published_routes':published,'rows':compat_rows},
        'content-audit.json':{'success':not missing_content and all(r['success'] for r in content_rows),
            'missing_routes':missing_content,'rows':content_rows},
        'static-audit.json':{'success':not static,'missing_assets':static}}
