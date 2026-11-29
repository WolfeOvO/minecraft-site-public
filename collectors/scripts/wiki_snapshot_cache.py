"""Merge fresh exact-article API responses into the offline evidence snapshot."""
from copy import deepcopy
import gzip
import json
from pathlib import Path


def merge_image_cache(snapshot, cache_dir):
    """Reuse bounded daily gallery requests, with original revision provenance."""
    out = deepcopy(snapshot)
    cache = Path(cache_dir)
    states = json.loads((cache/'pages.json').read_text()) if (cache/'pages.json').exists() else {}
    by_title = {}
    wanted = {r.get('title') for r in states.values() if r.get('status') in ('found','no_images')}
    for file in (cache/'requests').glob('*.json.gz'):
        try:
            response = json.loads(gzip.decompress(file.read_bytes()))
        except (OSError, ValueError, EOFError):
            continue
        for page in response.get('query', {}).get('pages', []):
            title = page.get('title')
            if title not in wanted or not page.get('revisions'):
                continue
            rev = page['revisions'][0]
            text = rev.get('slots', {}).get('main', {}).get('content')
            if not isinstance(text, str):
                continue
            old = by_title.get(title)
            if not old or rev.get('timestamp','') > old[0].get('timestamp',''):
                by_title[title] = (rev,text,str(file))
    for requested, state in states.items():
        if state.get('status') not in ('found','no_images'):
            continue
        title = state.get('title')
        record = by_title.get(title)
        if not record or record[0].get('revid') != state.get('revid'):
            continue
        rev,text,raw = record
        old = out.setdefault('pages', {}).get(title)
        if old and old.get('revision_time','') > rev.get('timestamp',''):
            continue
        from urllib.parse import quote
        out['pages'][title] = {'wikiTitle':title,
            'url':'https://zh.minecraft.wiki/w/'+quote(title.replace(' ','_')),
            'revid':rev['revid'], 'revision_time':rev.get('timestamp'),
            'retrieved_at':state.get('fetched'), 'raw_response':raw, 'wikitext':text}
        if requested != title:
            out.setdefault('redirects', {})[requested] = title
    return out
