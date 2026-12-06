"""Preserve historical search routes while identifying verified release aliases."""
from pathlib import PurePosixPath
from ..model import major_for,major_slug,version_slug

def build_search_index(pages,base,mapping):
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        from ..model import loads
        frozen=loads('search-projections.json')['routes']
        return [dict(title=p.title,location=p.url.removeprefix(base+'/'),
                     **frozen.get(p.output_rel,{})) for p in pages]
    pages=tuple(pages);locations={p.source_rel:p.url.removeprefix(base+'/') for p in pages}
    by_source={}
    for group in mapping.get('groups',[]):
        if group.get('status')!='verified_same_release' or not group.get('evidence'):
            continue
        dev=group.get('platform');members=group.get('members')or[]
        if dev=='java' or not dev or not members:
            continue
        def source(raw):
            return f'download/{dev}/{major_slug(major_for(dev,raw))}/{version_slug(raw)}.md'
        canonical=locations.get(source(group.get('representative','')))
        if not canonical:
            continue
        for raw in members:
            key=source(raw)
            if key in locations:
                if key in by_source:
                    raise ValueError('Conflicting search identity: '+key)
                by_source[key]={'identity_id':group['id'],'canonical_location':canonical,'aliases':list(members)}
    result=[]
    for page in pages:
        row={'title':page.title,'location':page.url.removeprefix(base+'/')}
        row.update(by_source.get(page.source_rel,{}));result.append(row)
    return result
