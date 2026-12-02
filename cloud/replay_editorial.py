"""Merge check: replay all typed prose without old HTML or publication writes."""
from pathlib import Path
from collections import Counter
import argparse,hashlib,json,os,re,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from minecraft.catalog.editorial import render_editorial
from minecraft.catalog.acceptance import audit_editorial_page
from minecraft.ore.render import _markdown
from scripts.markdown_style import normalize_page
from lxml import html

REPAIRED_ROUTES=(
    'download/java/1-13/1-13-pre9/index.html',
    'download/java/1-20/1-20-2/index.html',
    'download/java/1-6/1-6-1/index.html',
    'download/java/snapshots-2023/23w31a/index.html',
    'download/java/special/20w14infinite/index.html')


def replay(documents,*,expected_pages,required_routes=REPAIRED_ROUTES):
    rows=[]
    def strings(node):
        if isinstance(node,str):yield node
        else:
            for child in node.get('children',[]):yield from strings(child)
    def attributes(node,key):
        if not isinstance(node,dict):return
        if key in node.get('attrs',{}):yield str(node['attrs'][key])
        for child in node.get('children',[]):yield from attributes(child,key)
    def norm(value):return re.sub(r'\s+','',value).replace('¶','')
    for route,document in sorted(documents.items()):
        source=render_editorial(document)
        normalized=normalize_page(source,route)
        repeated=normalize_page(normalized,route)
        rendered=_markdown().convert(repeated)
        actual=html.fromstring('<article>'+rendered+'</article>')
        audit=audit_editorial_page(rendered,document)
        # Independently compare original JSON strings, not only the serializer
        # against itself: a changed serializer cannot erase text to get green.
        content=norm(actual.text_content());offset=0;missing=[]
        for node in document['nodes']:
            for value in strings(node):
                wanted=norm(value)
                if not wanted:continue
                found=content.find(wanted,offset)
                if found<0:missing.append(value[:160])
                else:offset=found+len(wanted)
        attrs={key:list((Counter(value for n in document['nodes']for value in attributes(n,key))-
                         Counter(actual.xpath('.//@'+key))).elements())
               for key in ('href','src','alt','title','id')}
        rows.append({'route':route,'success':audit['success']and not missing and not any(attrs.values())and normalized==repeated,
            'failures':audit['failures'],'missing_source_text':missing,
            'missing_attributes':{k:v for k,v in attrs.items()if v},
            'normalization_idempotent':normalized==repeated,
            'document_sha256':hashlib.sha256(json.dumps(document,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            'rendered_sha256':hashlib.sha256(rendered.encode()).hexdigest()})
    routes={row['route']for row in rows};required=set(required_routes)
    return {'success':len(rows)==len(routes)==expected_pages and required<=routes and all(r['success']for r in rows),
        'pages_expected':expected_pages,'pages_verified':len(routes),
        'repaired_pages':sorted(required&routes),'missing_repaired_pages':sorted(required-routes),
        'failed_pages':sum(not row['success']for row in rows),'rows':rows,
        'scope':'typed JSON -> normalization twice -> actual Markdown -> unchanged prose audit and independent original-string/attribute comparison'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path)
    parser.add_argument('--source',type=Path,default=ROOT/'catalog')
    parser.add_argument('--expected-pages',type=int,default=3718)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.catalog:
        from minecraft.catalog.store import CatalogStore
        store=CatalogStore(args.catalog)
        if store.manifest.get('schema_version')==2:
            # Typed prose is one bounded record per route in the sharded
            # snapshot; replay only this declared namespace.
            documents=dict(store.iter_payload('editorial-content.json'))
        else:
            documents=store.payload('editorial-content.json')['routes']
        identity={'catalog_revision':store.revision}
    else:
        from minecraft.catalog.history import load_editorial
        documents=load_editorial(args.source)
        identity={'source':'versioned typed editorial'}
    report={**replay(documents,expected_pages=args.expected_pages),**identity,
        'commit':os.environ.get('GITHUB_SHA')or '', 'run_id':os.environ.get('GITHUB_RUN_ID')or '',
        'editorial_code_sha256':hashlib.sha256((ROOT/'minecraft/catalog/editorial.py').read_bytes()).hexdigest()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('EDITORIAL_MERGE_CHECK',json.dumps({k:v for k,v in report.items()if k!='rows'},ensure_ascii=False),flush=True)
    if not report['success']:raise ValueError('Exact editorial replay failed')


if __name__=='__main__':main()
