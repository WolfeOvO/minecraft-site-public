"""Pure file-info target selection from explicit source records and landings."""
import re
from urllib.parse import urlsplit
from .mcappx_entry import canonical_page,is_node,valid_page


def retired_detail(url):
    """The retired MCARC documentation is not a current file-detail target."""
    return urlsplit(url).hostname in ('mcarc.github.io', 'mcarc.gitee.io')


def page_label(host: str | None):
    host=(host or '').lower()
    for key,label in (('mcappx.com','MCAPPX 版本页'),('mcpelife.com','MCPELIFE 版本页'),
                      ('mcarc.github.io','MCARC 归档页'),('mcarc.gitee.io','MCARC 归档页'),
                      ('mc.minebbs.com','MineBBS 资源页'),('res.nullatom.com','NullAtom 目录'),
                      ('spectrollay.com','星月版本库'),('mcapks.','MCAPKS 版本页')):
        if key in host:return label
    return host or '上游页面'


def first_url(*values) -> str:
    for value in values:
        for item in value if isinstance(value,(list,tuple))else [value]:
            if isinstance(item,str)and item.startswith(('http://','https://')):return item
    return ''


def resolve_detail(version,landing=None):
    """No cache/network access; package targets use compiled eligibility only."""
    meta=version.get('meta')or {};landing=landing or {};device=version.get('device')
    candidates=[first_url(meta.get('page'))]
    candidates += [first_url((meta.get(key)or {}).get('page'))for key in
                   ('mcpelife','mcarc_static','nullatom','mcappx_edu')]
    for url in candidates:
        if not url:continue
        if retired_detail(url):continue
        if is_node(url):url=landing.get(url)or ''
        if not url:continue
        if valid_page(url):url=canonical_page(url)or ''
        if not url:continue
        parsed=urlsplit(url)
        if parsed.hostname=='www.spectrollay.com'and parsed.path=='/download/bedrock/versions.html':
            url=parsed._replace(path='/minecraft_repository'+parsed.path).geturl()
        if device in ('android','ios','stardew')and (parsed.hostname or '').endswith('mcappx.com'):continue
        return url,page_label(parsed.hostname)
    resource=(meta.get('mcdl')or {}).get('id')
    if not resource and any(o.get('source')=='mcdl'for o in version.get('offers')or []):resource=meta.get('id')
    if resource is not None and re.fullmatch(r'\d+',str(resource)):
        return 'https://mc.minebbs.com/#/resources/'+str(resource),'MineBBS 资源页'
    manifest=first_url(meta.get('manifest'),(meta.get('mojang')or {}).get('manifest'))
    if manifest:return manifest,'Mojang 版本清单'
    for offer in version.get('offers')or []:
        if not offer.get('catalog_visible',True):continue
        if offer.get('source')=='mcarc_static':continue
        url=offer.get('catalog_target')or offer.get('url')or ''
        if is_node(url):url=landing.get(url)or ''
        if retired_detail(url):continue
        if url:return url,page_label(urlsplit(url).hostname)
    return '',''
