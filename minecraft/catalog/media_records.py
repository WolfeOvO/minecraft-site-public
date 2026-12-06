"""Freeze Ore history media from bounded release details and disk counters."""
from .contract_records import spool_detail
from .compile import version_identity
from ..model import major_for, major_slug, major_group, group_slug
from ..ore.logo_history import select


def write_history_media(platform, spool, writer):
    """Use canonical ID order and the legacy representative selection exactly."""
    db = spool.connection
    db.execute('CREATE TABLE IF NOT EXISTS media_seen '
               '(platform TEXT, id TEXT, PRIMARY KEY(platform,id)) WITHOUT ROWID')
    namespace = 'platform:'+platform
    result = 'history-media:'+platform
    for _, original in spool.iter_items(namespace):
        view = original.get('catalog_view') or {}
        group = view.get('group_id')
        if group:
            if db.execute('SELECT 1 FROM media_seen WHERE platform=? AND id=?', (platform, group)).fetchone():
                continue
            db.execute('INSERT INTO media_seen VALUES (?,?)', (platform, group))
            ident = version_identity(platform, {'v': view['representative']})
            original = spool.get(namespace, ident) if spool.contains(namespace, ident) else original
        row = spool_detail(spool, platform, original)
        major = major_for(platform, row['v'])
        media = select(platform, {**row, 'type': (row.get('meta') or {}).get('type')})
        for key in (major_slug(major), 'groups/'+group_slug(major_group(major))):
            entry = spool.get(result, key) if spool.contains(result, key) else {
                'wordmarks': [], 'app_icons': [], 'unresolved_wordmarks': 0,
                'unresolved_icons': 0, 'versions': 0}
            entry['versions'] += 1
            for role in ('wordmarks', 'app_icons'):
                for asset in media[role]:
                    if not any(a['file']==asset['file'] and a['confidence']==asset['confidence'] for a in entry[role]):
                        entry[role].append(asset)
                entry[role].sort(key=lambda a: (min(a['history_indices']) if a['history_indices'] else 1000, a['file']))
            entry['unresolved_wordmarks'] += int(not media['wordmarks'])
            entry['unresolved_icons'] += int(not media['app_icons'])
            if len(spool.encode(entry).encode('utf-8')) > 2*1024**2:
                raise ValueError('History media group exceeds index budget')
            if spool.contains(result, key):spool.replace(result, key, entry)
            else:spool.put(result, key, entry)
    return writer.write_payload_records('history-media.'+platform+'.json',
                                        spool.iter_items(result), metadata={'device': platform})
