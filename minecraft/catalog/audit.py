"""Independent catalog-to-DOM audit covers every compiled visible source."""
from collections import Counter
from pathlib import Path
import re

from .store import CatalogStore
from ..channel_contract import extract_channels


def article_channels(text):
    """Independent structural parser, bounded to the real article subtree."""
    from lxml import html
    if not text:return []
    article=re.search(r'<article\b[^>]*>.*?</article>',text,re.S)
    body=article[0] if article else text
    # Object tables contain no controls; discard only tables without anchors.
    body=re.sub(r'<table\b[^>]*class=["\'][^"\']*mc-file-facts-table[^"\']*["\'][^>]*>.*?</table>',
                lambda m:m[0] if re.search(r'<a\b',m[0]) else '',body,flags=re.S)
    root=html.fromstring(body);labels={}
    def has(node,name):return name in (node.get('class') or '').split()
    for tabset in root.iter('div'):
        if not has(tabset,'tabbed-set'):continue
        inputs=[n for n in tabset if n.tag=='input']
        names={n.get('for'):' '.join(n.text_content().split())
               for bar in tabset if has(bar,'tabbed-labels') for n in bar if n.tag=='label'}
        blocks=[n for content in tabset if has(content,'tabbed-content')
                for n in content if has(n,'tabbed-block')]
        for radio,block in zip(inputs,blocks):labels[block]=names.get(radio.get('id'),'')
    rows=[]
    for anchor in root.iter('a'):
        if not anchor.get('href'):continue
        keys=anchor.xpath('.//@data-k')
        if anchor.get('data-k'):keys.insert(0,anchor.get('data-k'))
        if not keys:continue
        ancestors=[labels[n] for n in reversed(list(anchor.iterancestors())) if labels.get(n)]
        rows.append({'source':ancestors[0] if ancestors else '', 'ancestors':ancestors,
                     'href':anchor.get('href'),'count_key':keys[0]})
    return rows


def audit_page(text,version):
    """Inspect real href/ancestry/key, not renderer self-reported offer IDs."""
    actual=article_channels(text)
    expected=version['presentation']['entries']
    def token(row):
        # Match the exact same visible-whitespace extraction used for DOM labels.
        # Raw JSON paths retain their spelling; source/href/key and label content
        # still compare literally, including architecture and package variants.
        return (row['source_id'],row['href'],row['count_key'],
                tuple(' '.join(label.split())for label in row['path']))
    expected_rows=Counter(token({**row,'href':option['url']})
                          for row in expected
                          for option in (row.get('delivery_options') or [{'url':row['href']}]))
    source_names={row['path'][0]:row['source_id'] for row in expected}
    actual_rows=Counter((source_names.get(row['source'],'unregistered:'+row['source']),
                         row['href'],row['count_key'],tuple(row['ancestors']))
                        for row in actual if row['count_key'])
    missing=expected_rows-actual_rows
    extra=actual_rows-expected_rows
    return {'success':not missing and not extra,'expected':sum(expected_rows.values()),'actual':sum(actual_rows.values()),
            'missing':[{'source':r[0],'href':r[1],'count_key':r[2],'path':list(r[3]),'count':n} for r,n in missing.items()],
            'extra':[{'source':r[0],'href':r[1],'count_key':r[2],'path':list(r[3]),'count':n} for r,n in extra.items()]}


def audit_controls(text,controls):
    """ID selects the expected owner; real href, key and source must still agree."""
    from lxml import html
    expected=Counter()
    for row in controls:
        if row.get('catalog_visible') is False:continue
        for option in row.get('delivery_options') or [{'url':row['href']}]:
            expected[(row['presentation_id'],row['source_id'],option['url'],
                      row['count_key'] if row.get('counted',True) else '')]+=1
    actual=Counter()
    owners={row['presentation_id']:row for row in controls}
    ancestry=[]
    if text:
        article=re.search(r'<article\b[^>]*>.*?</article>',text,re.S)
        tree=html.fromstring(article[0] if article else text)
        labels={}
        for tabset in tree.xpath('descendant-or-self::div[contains(concat(" ",normalize-space(@class)," ")," tabbed-set ")]'):
            inputs=tabset.xpath('./input')
            names={n.get('for'):' '.join(n.text_content().split())for n in tabset.xpath('./div[contains(@class,"tabbed-labels")]/label')}
            blocks=tabset.xpath('./div[contains(@class,"tabbed-content")]/div[contains(@class,"tabbed-block")]')
            for radio,block in zip(inputs,blocks):labels[block]=names.get(radio.get('id'),'')
        for anchor in tree.xpath('.//a[@data-presentation-id]'):
            keys=anchor.xpath('.//@data-k')
            actual[(anchor.get('data-presentation-id'),anchor.get('data-source-id'),
                    anchor.get('href'),keys[0] if keys else '')]+=1
            owner=owners.get(anchor.get('data-presentation-id'))or {}
            tabs=owner.get('dom_tabs')
            if tabs is not None:
                observed=[labels[n]for n in reversed(list(anchor.iterancestors()))if labels.get(n)]
                if (observed[-len(tabs):]if tabs else observed)!=tabs:
                    ancestry.append({'presentation_id':anchor.get('data-presentation-id'),
                                     'expected':tabs,'actual':observed})

    return {'success':expected==actual and not ancestry,'expected':sum(expected.values()),'actual':sum(actual.values()),
            'ancestry_failures':ancestry,
            'missing':[list(row)+[count] for row,count in (expected-actual).items()],
            'extra':[list(row)+[count] for row,count in (actual-expected).items()]}


def audit_site(catalog,site,*,output=None):
    store=CatalogStore(catalog);site=Path(site)
    rows=[];sources=set();verified=set()
    if store.manifest.get('schema_version')==2:
        import hashlib,json
        from .page_stream import detail as bounded_detail
        if output is None:raise ValueError('V2 platform audit requires an explicit JSONL output')
        output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
        pages=failed=0;sha=hashlib.sha256()
        with output.open('xb') as stream:
            for platform in store.manifest['platforms']:
                if platform=='stardew':continue
                for route,owner in store.iter_payload('routes.'+platform+'.json'):
                    original=store.version(platform,owner['version_id'])
                    version=bounded_detail(store,platform,original)
                    if not version.get('presentation',{}).get('entries'):continue
                    sources.update(row['source_id'] for row in version['presentation']['entries'])
                    path=site/route
                    if path.is_symlink():raise ValueError('Symlinked platform audit page')
                    result=audit_page(path.read_text() if path.is_file() else '',version)
                    body=(json.dumps({'platform':platform,'route':route,**result},
                        ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
                    stream.write(body);sha.update(body);pages+=1;failed+=not result['success']
                    if result['success']:verified.update(row['source_id'] for row in version['presentation']['entries'])
        return {'success':bool(pages) and not failed and sources==verified,
                'scope':'all compiled platform leaf controls; ancillary scopes require separate namespace audit',
                'revision':store.revision,'sources_expected':sorted(sources),
                'sources_verified':sorted(verified),'pages_verified':pages,'failed_pages':failed,
                'rows_file':output.name,'rows_sha256':sha.hexdigest()}
    from .migrate import raw_routes
    from .views import CompiledReleaseView
    for platform in store.manifest['platforms']:
        if platform=='stardew':continue
        document=store.platform(platform)
        view=CompiledReleaseView(platform,document['versions'])
        for route,raw in raw_routes(document).items():
            version=view.detail(raw)
            if not version.get('presentation',{}).get('entries'):continue
            sources.update(row['source_id'] for row in version['presentation']['entries'])
            path=site/route
            result=audit_page(path.read_text() if path.is_file() else '',version)
            rows.append({'platform':platform,'route':route,**result})
            if result['success']:verified.update(row['source_id'] for row in version['presentation']['entries'])
    return {'success':bool(rows) and all(r['success'] for r in rows) and sources==verified,
            'scope':'all compiled platform leaf controls; ancillary scopes require separate namespace audit',
            'revision':store.revision,'sources_expected':sorted(sources),'sources_verified':sorted(verified),'rows':rows}


if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path,required=True)
    parser.add_argument('--site',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=audit_site(args.catalog,args.site,output=args.output.with_suffix('.rows.jsonl'))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2))
    print('PLATFORM_DOM_AUDIT',report['success'],'pages',report.get('pages_verified',len(report.get('rows',[]))),
          'failed',report.get('failed_pages',sum(not row['success'] for row in report.get('rows',[]))),flush=True)
    raise SystemExit(0 if report['success'] else 1)
