"""Exact Minecraft Wiki infobox images for a single version, external originals only."""
from __future__ import annotations
from .config import DATA as CLOUD_DATA
from functools import lru_cache
from html import escape
import json
from pathlib import Path
from urllib.parse import unquote,urlsplit
from .artwork import _figure

DATA=(CLOUD_DATA / 'wiki_version_images.json')
DEVICES={'java','android','ios','windows','edu_uwp','edu_win32'}


def norm(title):
    return ' '.join(title.replace('_',' ').split())


def title_from_url(url):
    try:
        p=urlsplit(url)
        if (p.scheme!='https' or p.hostname!='zh.minecraft.wiki' or p.fragment or not p.path.startswith('/w/')
                or p.username is not None or p.password is not None):return ''
        title=unquote(p.path[3:])
        return '' if ('版本记录' in title or '/测试版本' in title) else norm(title)
    except (TypeError,ValueError):return ''


@lru_cache(maxsize=1)
def load_metadata():
    try:
        doc=json.loads(DATA.read_text())
        doc['_normalized_pages']={norm(k):v for k,v in doc.get('pages',{}).items()}
        return doc
    except (OSError,ValueError):return {}


def render_version_images(version,wiki_url,metadata=None):
    """No parent/version-prefix guesses. A shared article stays article-scoped."""
    if version.get('device') not in DEVICES:return ''
    title=title_from_url(wiki_url)
    if not title:return ''
    # The old 0.17 alias resolves to the 1.0.0 article, not an exact
    # identity for MCPELIFE's Android 0.17.0 package. Do not borrow its art.
    if (version.get('device'),version.get('v'),title)==('android','0.17.0','携带版1.0.0'):
        return ''
    from .catalog.wiki_queries import bounded_store
    store=bounded_store() if metadata is None else None
    if store is not None:
        page=(store.payload_view('wiki_version_images.json').get('pages') or {}).get(title) or {}
    else:
        data=metadata if metadata is not None else load_metadata()
        pages=data.get('_normalized_pages')
        if pages is None:pages={norm(k):v for k,v in data.get('pages',{}).items()}
        page=pages.get(title) or {}
    if page.get('status') not in ('found','partial'):return ''
    figures=[];seen=set()
    for asset in page.get('images',[]):
        try:p=urlsplit(asset.get('url',''))
        except ValueError:continue
        if (p.scheme!='https' or not (p.hostname=='minecraft.wiki' or (p.hostname or '').endswith('.minecraft.wiki'))
                or '/thumb/' in p.path or not p.path.startswith('/images/') or asset['url'] in seen):continue
        label=asset.get('label') or '版本配图'
        if asset.get('group'):label=asset['group']+' · '+label
        figure=_figure(asset,label)
        if figure:figures.append(figure);seen.add(asset['url'])
    if not figures:return ''
    source=page.get('wiki_url') or wiki_url
    heading=(f'<a href="{escape(source,quote=True)}">Minecraft Wiki · '
             f'{escape(page.get("title") or title)}</a>')
    scope_label=((version.get('meta') or {}).get('wiki_repair',{}).get('evidence',{})
                 .get('source_relationship',{}).get('article_scope_label',''))
    scope_note=(f'<p class="wiki-artwork__scope">{escape(scope_label)}</p>' if scope_label else '')
    return ('<!-- wiki-version-images:start --><div class="wiki-artwork wiki-version-images" role="region" aria-label="版本配图">'
            f'<p class="wiki-artwork__title">{heading}</p>'+scope_note+
            '<div class="wiki-artwork__grid">'+''.join(figures)+'</div></div><!-- wiki-version-images:end -->')
