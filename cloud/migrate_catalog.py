"""Execute the approved one-time data migration on a fresh hosted runner.

This entry point is intentionally not a publisher and never writes pages-release.
It freezes structured history/compatibility first, so generation can drop HTML
restoration only after the complete migration contract has actually passed.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from minecraft.catalog.adapters import prepare_platform
from minecraft.catalog.compile import canonical,compile_document,revision_for,digest
from minecraft.catalog.migrate import merge_history
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.targets import resolve_targets
from minecraft.catalog.views import attach_views
from minecraft.catalog.store import write_snapshot
from minecraft.catalog.delivery import attach_options,load_policy
from minecraft.catalog.ancillary import compile_payloads
from minecraft.catalog.facts import attach_facts
from minecraft.config import SOURCE_LABEL
from minecraft.channel_contract import extract_channels


def leaf_identity(text):
    """Read exactly the first visible historical H1, never a path-derived version."""
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(text,'lxml')
    article=soup.find('article')
    heading=article.find('h1') if article else None
    if heading is None:
        return None,None
    for permalink in heading.select('.headerlink'):
        permalink.decompose()
    title=heading.get_text(' ',strip=True)
    title=re.sub(r'\s+',' ',title).strip()
    # Ore's title pass already removes platform prefixes into named spans.
    labels={'正式版':'release','测试版':'beta','预览版':'preview','快照':'snapshot',
            '远古版本':'old','特殊版本':'special','渠道待核':'unknown'}
    for label,channel in labels.items():
        if title.endswith(label):
            raw=title[:-len(label)].strip(' ·')
            raw=raw.rsplit(' · ',1)[-1]
            return raw,channel
    return None,None


def inventory(site,manifest):
    """Extract every frozen first-party leaf; ambiguous rows stay unresolved."""
    from lxml import html as LH
    pages=[]
    for route,expected in sorted(manifest['files_sha256'].items()):
        parts=route.split('/')
        if not (route.startswith('download/') and len(parts)==5 and parts[2]!='groups'):
            continue
        body=(site/route).read_bytes()
        if hashlib.sha256(body).hexdigest()!=expected:
            raise ValueError('Historical publication differs: '+route)
        text=body.decode()
        match=re.search(r'<article\b[^>]*>.*?</article>',text,re.S)
        article=match[0] if match else ''
        # Metadata tables have no download anchors. Do not build an enormous
        # tree just to recover the real selectable download controls.
        article=re.sub(r'<table\b[^>]*class=["\'][^"\']*mc-file-facts-table[^"\']*["\'][^>]*>.*?</table>',
                       lambda m:m[0] if '<a ' in m[0] else '',article,flags=re.S)
        raw,channel=leaf_identity(article)
        channels=fast_channels(article)
        tree=LH.fromstring(article)
        pages.append({'route':route,'sha256':expected,'raw_version':raw,'channel':channel,
            'channels':channels,'ids':tree.xpath('.//@id'),
            'headings':[{'level':int(e.tag[1]),'id':e.get('id'),'text':' '.join(e.text_content().split())}
                        for e in tree.xpath('.//h1|.//h2|.//h3|.//h4|.//h5|.//h6') if e.get('id')]})
    return pages


def fast_channels(text):
    """Structural extraction without nearest-label/adjacent-version guessing."""
    from lxml import html as LH
    root=LH.fromstring(text)
    def has(node,cls):return cls in (node.get('class') or '').split()
    labels={}
    for tabset in root.iter('div'):
        if not has(tabset,'tabbed-set'):continue
        inputs=[n for n in tabset if n.tag=='input']
        label_nodes=[n for group in tabset if has(group,'tabbed-labels') for n in group if n.tag=='label']
        names={n.get('for'):' '.join(n.text_content().split()) for n in label_nodes}
        ordered=[names.get(n.get('id'),'') for n in inputs] if inputs else [' '.join(n.text_content().split()) for n in label_nodes]
        blocks=[n for group in tabset if has(group,'tabbed-content') for n in group if has(n,'tabbed-block')]
        for block,name in zip(blocks,ordered):
            if name:labels[block]=name
    rows=[]
    for anchor in root.iter('a'):
        href=anchor.get('href')
        if not href:continue
        keys=anchor.xpath('.//@data-k')
        if anchor.get('data-k'):keys.insert(0,anchor.get('data-k'))
        if not keys and not has(anchor,'mc-button') and not has(anchor,'md-button'):continue
        ancestry=[labels[n] for n in reversed(list(anchor.iterancestors())) if n in labels]
        rows.append({'source':ancestry[0] if ancestry else '', 'href':href,'ancestors':ancestry,
                     'label':' '.join(anchor.text_content().split()),'count_key':keys[0] if keys else ''})
    return rows


def migrate(data,site,manifest,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    declared=json.loads((ROOT/'catalog/source-registry.json').read_text())
    registry=declared['platform_sources']
    pages=inventory(Path(site),manifest)
    (output/'historical-observations.json').write_text(canonical({'pages':pages})+'\n')
    (output/'source-registry.json').write_text(canonical(registry)+'\n')
    reports={};documents={}
    landing_path=Path(data)/'mcappx_landing.json'
    landing=json.loads(landing_path.read_text()) if landing_path.is_file() else {}
    for platform in ('java','android','ios','windows','edu_uwp','edu_win32','stardew'):
        source=json.loads((Path(data)/(platform+'.json')).read_text())
        prepared=prepare_platform(platform,source,Path(data))
        merged,report=merge_history(prepared,pages,registry)
        reports[platform]=report
        (output/'migration-report.json').write_text(canonical({'success':False,'platforms':reports})+'\n')
        if report['unresolved']:
            raise ValueError('Historical identity/source conflicts remain: '+str(report['unresolved'][:5]))
        merged['versions']=[resolve_targets(v,landing) for v in merged['versions']]
        merged=attach_options(merged,load_policy())
        metadata=Path(data)/'download_file_metadata.json'
        merged=attach_facts(merged,json.loads(metadata.read_text()) if metadata.is_file() else {})
        document=compile_document(merged,registry)
        for version in document['versions']:
            version['presentation']=plan_version(version,document['source_registry'])
        attach_views(document,data)
        document['revision']=revision_for(document)
        documents[platform]=document
        print('CATALOG_PLATFORM_COMPILED',platform,len(document['versions']),
              sum(len(v['offers']) for v in document['versions']),flush=True)
    platform_names={'java','android','ios','windows','edu_uwp','edu_win32','stardew'}
    payloads={p.name:json.loads(p.read_text()) for p in sorted(Path(data).glob('*.json'))
              if p.stem not in platform_names}
    payloads=compile_payloads(payloads,declared['ancillary_sources'],load_policy())
    sealed=write_snapshot(output/'canonical',documents,payloads=payloads)
    receipt={'success':True,'phase':'structured-migration-only-not-generation-or-publication',
             'revision':sealed['revision'],'platforms':reports,'historical_leaf_pages':len(pages),
             'limitations':['Ancillary download namespaces, source-only rendering, independent full-source DOM audit and deployment acceptance are not certified by this migration receipt.']}
    (output/'migration-report.json').write_text(canonical(receipt)+'\n')
    return receipt


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--site',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if os.environ.get('GITHUB_ACTIONS')!='true':
        raise RuntimeError('Full migration runs on the hosted runner')
    result=migrate(args.data,args.site,json.loads(args.manifest.read_text()),args.output)
    print('STRUCTURED_MIGRATION_READY',result['revision'],flush=True)
