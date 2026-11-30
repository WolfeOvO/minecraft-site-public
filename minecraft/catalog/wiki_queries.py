"""Saved literal/normalized Wiki titles resolved by sealed point queries."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import os

from .store import CatalogStore


@lru_cache(maxsize=1)
def _store(root, marker_sha):
    store=CatalogStore(root)
    if hashlib.sha256((Path(root)/'manifest.json').read_bytes()).hexdigest()!=marker_sha:
        raise ValueError('Wiki snapshot manifest changed while opening')
    return store


def bounded_store():
    root=os.environ.get('MINECRAFT_CATALOG')
    if not root:return None
    path=Path(root)/'manifest.json'
    if path.stat().st_size>2*1024**2:raise ValueError('Catalog manifest exceeds byte budget')
    body=path.read_bytes()
    store=_store(root,hashlib.sha256(body).hexdigest())
    return store if store.manifest['schema_version']==2 else None


def lookup(store,namespace,key):
    """Exact source key wins; only saved normalization/redirect indices follow."""
    data=store.payload_view(namespace)
    try:return data[key]
    except KeyError:pass
    normalized=' '.join(key.replace('_',' ').split())
    token=json.dumps([namespace,normalized],ensure_ascii=False,separators=(',',':'))
    try:owner=store.payload_item('wiki-lookup.json',token)
    except KeyError:owner=None
    if owner is not None:return data.get(owner)
    # Saved API edges, never numeric-prefix or neighbouring-version inference.
    pages=store.payload_view('wiki_version_images.json').get('pages') or {}
    seen=set();title=normalized
    for _ in range(128):
        if title in seen:return None
        seen.add(title)
        entry=pages.get(title) or {}
        target=entry.get('title')
        if (not entry.get('revid') or entry.get('status') not in ('found','no_images','partial')
                or not isinstance(target,str)):
            return None
        target=' '.join(target.replace('_',' ').split())
        if target==title:return None
        hit=data.get(target)
        if hit:return hit
        token=json.dumps([namespace,target],ensure_ascii=False,separators=(',',':'))
        try:owner=store.payload_item('wiki-lookup.json',token)
        except KeyError:owner=None
        if owner is not None:return data.get(owner)
        title=target
    raise ValueError('Wiki redirect depth exceeds bounded lookup budget')
