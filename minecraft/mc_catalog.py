"""MC-owned editorial catalog; no dependency on the storage site."""
from pathlib import Path
import re

CONTENT_ROOT = Path(__file__).resolve().parents[1]/'content/minecraft/catalog'
CATALOG_SLUGS = ('official','download','wiki','mods','tools','clients','server','find','dev','community','videos')


def read_catalog(slug: str, root: Path = CONTENT_ROOT) -> str:
    if not re.fullmatch(r'[a-z][a-z-]*', slug):
        raise ValueError('Invalid catalog slug: '+slug)
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        from .model import loads
        from .catalog.editorial_links import render_links
        text=loads('editorial-templates.json')['templates'][slug]
        return render_links(text,slug,loads('editorial-links.json'))
    text=(Path(root)/(slug+'.md')).read_text(encoding='utf-8')
    if not text.strip():
        raise ValueError('Empty MC catalog: '+slug)
    if 'catalog-link:' in text:
        import json
        from .catalog.editorial_links import compile_links,render_links
        document=json.loads((CONTENT_ROOT.parents[2]/'catalog/editorial-links.json').read_text())
        return render_links(text,slug,compile_links(document))
    return text


def build_catalog_pages(root: Path = CONTENT_ROOT) -> dict[str,str]:
    return {'minecraft/guide/'+slug+'/index.md':read_catalog(slug,root)
            for slug in CATALOG_SLUGS if slug!='download'}
