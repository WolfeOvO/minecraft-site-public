"""Resumable public Archive files index; no archive/package body downloads."""
from pathlib import Path
import hashlib
import json
import os
import time
from urllib.parse import quote


def archive_index(identifier, request_json, error):
    metadata = Path(os.environ.get('MINECRAFT_FILE_METADATA', '/data/minecraft-sources/data/download_file_metadata.json'))
    folder = metadata.parent.parent / 'cache/file-metadata-archive'
    path = folder / (hashlib.sha256(identifier.encode()).hexdigest() + '.json')
    state = json.loads(path.read_text()) if path.exists() else {}
    if state.get('identifier') != identifier or time.time() - state.get('started_at', 0) > 7 * 86400:
        state = {}
    if state.get('complete'):
        return state['files']
    base = 'https://archive.org/metadata/' + quote(identifier, safe='')

    def count():
        value = request_json('GET', base + '/files_count').get('result')
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 50000:
            raise error('archive_invalid_files_count')
        return value

    total = count()
    if not state or state.get('total') != total:
        state = {'identifier': identifier, 'started_at': time.time(), 'total': total,
                 'files': [], 'complete': False}

    def save():
        folder.mkdir(parents=True, exist_ok=True)
        stage = path.with_suffix('.new')
        stage.write_text(json.dumps(state, ensure_ascii=False) + '\n')
        stage.replace(path)

    names = {row['name'] for row in state['files']}
    # Per call bounds are in addition to the caller's HTTP/time budget. Incomplete
    # indexes are resumable and never establish a negative file lookup.
    for _page in range(8):
        start = len(state['files'])
        if start == total:
            if count() != total:
                path.unlink(missing_ok=True)
                raise error('archive_listing_changed')
            state['complete'] = True
            save()
            return state['files']
        block = request_json('GET', base + '/files', params={'start': start, 'count': min(100, total - start)}).get('result')
        if not isinstance(block, list) or not block or len(block) > min(100, total - start):
            raise error('archive_invalid_or_empty_page')
        clean = []
        for row in block:
            if not isinstance(row, dict) or not isinstance(row.get('name'), str) or not row['name'] or row['name'] in names:
                raise error('archive_duplicate_or_invalid_object')
            names.add(row['name'])
            # Only exact public file facts, never tokens or item timestamps.
            clean.append({key: row.get(key) for key in ('name', 'size', 'mtime')})
        state['files'].extend(clean)
        save()
    if len(state['files']) == total:
        if count() != total:
            path.unlink(missing_ok=True)
            raise error('archive_listing_changed')
        state['complete'] = True
        save()
        return state['files']
    raise error('archive_index_pending')
