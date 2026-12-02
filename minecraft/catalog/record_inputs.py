"""Compile route-owned prose and compatibility through bounded point lookups."""
from pathlib import Path
import re

from .compile_records import SpoolMapping
from .editorial import compile_editorial, render_editorial
from .streaming import iter_array, iter_object, read_metadata
from ..wiki_private_fixes import repair_document


def prepare_route_inputs(root, data, spool, *, platforms):
    root, data = Path(root), Path(data)
    wiki = data/'wiki_content.json'
    if wiki.is_file() and not spool.count('wiki-input'):
        for title, document in iter_object(wiki):
            spool.put('wiki-input', title, repair_document({**document, 'title': document.get('title') or title}))
    content = SpoolMapping(spool, 'wiki-input')
    for platform in platforms:
        path = root/'compatibility'/(platform+'.json')
        metadata = read_metadata(path, exclude=('pages',))
        if (metadata.get('schema_version') != 1 or metadata.get('kind') != 'historical-route-fragments'
                or metadata.get('platform') != platform):
            raise ValueError('Invalid compatibility contract')
        for row in iter_array(path, ('pages',)):
            spool.put('compatibility-input', row['route'], row)
    aliases = root/'route-aliases.json'
    if aliases.is_file():
        from .route_aliases import checked_routes
        # Alias policy is a separately bounded configuration, not version data.
        document = read_metadata(aliases, exclude=())
        for row in checked_routes(document):
            if row['platform'] in platforms:
                spool.put('compatibility-input', row['route'], row['compatibility'])
    for path in (root/'editorial').rglob('*.json'):
        relative = path.relative_to(root/'editorial')
        if relative.parts[0] not in platforms:
            continue
        if any(parent.is_symlink() for parent in (path, *path.parents)):
            raise ValueError('Editorial source must not be a symlink')
        document = read_metadata(path, exclude=(), max_bytes=spool.max_record_bytes)
        if not re.fullmatch(r'[0-9a-f]{64}', document.get('publication_sha256') or ''):
            raise ValueError('Unbound editorial evidence')
        render_editorial(document)
        compiled = compile_editorial(document, content)
        spool.put('editorial-input', document['route'], compiled)
    return {'editorial': SpoolMapping(spool, 'editorial-input'),
            'compatibility': SpoolMapping(spool, 'compatibility-input')}
