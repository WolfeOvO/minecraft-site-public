"""Resolve restricted MCAPPX node URLs to evidence-backed source pages.

No network or URL guessing. Raw node URLs remain in source metadata and counters.
"""
import json
import re
from urllib.parse import urlsplit, unquote, quote
from pathlib import Path
from .config import DATA

_cache = None
try:
    _pages = json.loads(Path(__file__).with_name('mcappx_pages.json').read_text())
except (OSError, ValueError):
    _pages = {}


def canonical_page(url):
    """Correct known legacy directories from the captured official sitemap."""
    if not valid_page(url):
        return None
    parsed = urlsplit(url)
    parts = unquote(parsed.path).strip('/').split('/')
    key = parts[0] + '|' + parts[-1]
    known = _pages.get(key)
    return known if known and valid_page(known) else 'https://www.mcappx.com' + quote(unquote(parsed.path), safe='/')


def is_node(url):
    try:
        p = urlsplit(url)
        return p.scheme == 'https' and p.netloc == 'dl.mcappx.com'
    except ValueError:
        return False


def valid_page(url):
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    return (p.scheme == 'https' and p.netloc == 'www.mcappx.com'
            and not p.query and not p.fragment
            and bool(re.fullmatch(r'/(?:bedrock|education-uwp|education-win32)/[^/]+/[^/]+/|/download/[a-z0-9-]+/', p.path)))


def _load():
    global _cache
    if _cache is not None:
        return _cache
    candidates = {}
    try:
        saved = json.loads((DATA / 'mcappx_landing.json').read_text())
    except (OSError, ValueError):
        saved = {}
    for url, page in saved.items():
        if is_node(url) and valid_page(page):
            candidates.setdefault(url, set()).add(page)
    # New source records carry their precise origin page. Prefer real evidence
    # over a fabricated path when the next upstream sync adds a new node URL.
    for name in ('windows', 'edu_uwp', 'edu_win32'):
        try:
            doc = json.loads((DATA / (name + '.json')).read_text())
        except (OSError, ValueError):
            continue
        for version in doc.get('versions') or []:
            for offer in version.get('offers') or []:
                url = offer.get('url') or ''
                page = (offer.get('source_ref') or {}).get('page') or ''
                if is_node(url) and valid_page(page):
                    candidates.setdefault(url, set()).add(page)
    _cache = {url: next(iter(pages)) for url, pages in candidates.items() if len(pages) == 1}
    return _cache


def landing_for(url):
    if not is_node(url):
        return None
    return canonical_page(_load().get(url))


def _raw(version, offer):
    return ((offer.get('source_ref') or {}).get('raw_version')
            or (offer.get('upstream') or {}).get('raw_version')
            or version.get('v'))


def page_for_offer(version, offer):
    """Resolve only exact evidence for this source and raw version."""
    page = (offer.get('source_ref') or {}).get('page')
    if page and valid_page(page):
        return canonical_page(page)
    url = offer.get('url') or ''
    if valid_page(url):
        return canonical_page(url)
    mapped = landing_for(url)
    if mapped:
        return mapped
    src, raw = offer.get('source'), _raw(version, offer)
    candidates = set()
    for other in version.get('offers') or []:
        if other.get('source') != src or _raw(version, other) != raw:
            continue
        for candidate in [(other.get('source_ref') or {}).get('page'), other.get('url')]:
            if candidate and valid_page(candidate):
                candidates.add(canonical_page(candidate))
    if len(candidates) == 1:
        return next(iter(candidates))
    if candidates:
        return None
    # Parent metadata describes only the parent's exact original version.
    if src in ('mcappx', 'mcappx_edu') and raw == version.get('v'):
        meta = version.get('meta') or {}
        for candidate in [(meta.get(src) or {}).get('page'), meta.get('page')]:
            if candidate and valid_page(candidate):
                return canonical_page(candidate)
    return None


def present_offers(version):
    """Collapse visitor-facing MCAPPX channels, retaining raw source records."""
    out, seen, projected = [], set(), {}
    for offer in version.get('offers') or []:
        src, url = offer.get('source'), offer.get('url') or ''
        item_type = ((offer.get('upstream') or {}).get('item') or {}).get('type') or ''
        if src == 'mcdwei' and (is_node(url) or item_type in ('mcappx-jp', 'mcappx-us')):
            continue  # Delete regional nodes, never turn them into extra pages.
        related = (src in ('mcappx', 'mcappx_edu') or is_node(url)
                   or (src == 'mcdwei' and (valid_page(url)
                       or 'MCAPPX' in (offer.get('provider') or '').upper()
                       or item_type.startswith('mcappx-'))))
        if not related:
            out.append(offer)
            continue
        page = page_for_offer(version, offer)
        if not page:
            continue  # Never invent a page or retain a misleading node button.
        key = (src, page)
        if key in seen:
            if key in projected and offer.get('scope') in ('file', 'package') and offer.get('url') != page:
                identity = (offer.get('url'), offer.get('arch') or '')
                records = projected[key]['source_file_offers']
                if not any((x.get('url'), x.get('arch') or '') == identity for x in records):
                    records.append(dict(offer))
            continue
        seen.add(key)
        item = dict(offer, provider='MCAPPX 下载页', url=page, kind='site', arch='',
                    note='', access_label='MCAPPX 下载页', source_file_offers=[])
        if offer.get('scope') in ('file', 'package') and offer.get('url') != page:
            item['source_file_offers'].append(dict(offer))
        projected[key] = item
        out.append(item)
    return out
