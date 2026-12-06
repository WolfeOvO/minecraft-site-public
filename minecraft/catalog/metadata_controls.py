"""Compile exact metadata download references before any HTML is rendered."""
from copy import deepcopy
from .compile import digest,url_status
from .targets import resolve_targets
from ..counter import key_for


def compile_detail_reference(version):
    """Freeze the existing file-info reference during compilation only."""
    from ..source_references import resolve_detail
    href,label=resolve_detail(version)
    if not href or (version.get('meta')or {}).get('wiki_only'):return None
    status=url_status(href)
    if status!='eligible':raise ValueError('File-info reference is not an eligible stable URL')
    candidates=[row for row in version.get('offers',[])if
                (row.get('catalog_target')or row.get('url'))==href]
    sources={row['source_id']for row in candidates}
    source_id=next(iter(sources))if len(sources)==1 else 'version_metadata'
    ident='detail-reference:'+digest([version['version_id'],href,source_id])
    return {'presentation_id':'presentation:'+digest([ident]),'source_id':source_id,
            'offer_ids':sorted(row['offer_id']for row in candidates)or [ident],
            'href':href,'count_key':key_for(href),'label':label,'path':[],
            'counted':False,'catalog_visible':True,'kind':'detail','scope':'source_entry',
            'evidence_refs':['version-metadata:'+digest(version.get('meta')or {}),*sorted(
                {ref for row in candidates for ref in row['evidence_refs']})]}


def attach_metadata_controls(version,landing,*,in_place=False):
    result=version if in_place else deepcopy(version);controls=[]
    for record in (result.get('meta') or {}).get('mcdwei',{}).get('records') or []:
        for arch,detail in (record.get('details') or {}).items():
            for item in detail.get('downloads') or []:
                url=item.get('url') or ''
                temporary={'v':record.get('version') or version['v'],'meta':{},'offers':[{
                    'source':'mcdwei','url':url,'arch':arch,
                    'upstream':{'raw_version':record.get('version'),'item':{'type':item.get('type')}}}]}
                resolved=resolve_targets(temporary,landing)['offers'][0]
                target=resolved.get('catalog_target') or url
                status=resolved.get('catalog_status') or url_status(url)
                ident='metadata-offer:'+digest([version['version_id'],record.get('version'),arch,item])
                control={'presentation_id':'presentation:'+digest([ident]),'source_id':'mcdwei',
                    'offer_ids':[ident],'href':target,'count_key':key_for(url),'label':'原始链接',
                    'kind':resolved.get('catalog_kind') or 'source_entry','scope':'source_declared',
                    'arch':arch,'variant':item.get('type') or '', 'path':['MCDownload'],
                    'counted':False,'catalog_status':status,'catalog_visible':status=='eligible',
                    'evidence_refs':['metadata:'+digest(item)],'delivery_options':[],
                    'namespace':'mcdwei-metadata','owner':[version['version_id'],record.get('version'),arch]}
                item['catalog_control']=control;controls.append(deepcopy(control))
    result['catalog_metadata_controls']=controls
    return result
