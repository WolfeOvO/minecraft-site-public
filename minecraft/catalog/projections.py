"""Compile exact route ownership without retaining a platform-wide dictionary."""
import json
import re

from .compile import version_identity
from ..model import major_for, major_slug, version_slug
from .contract_records import prepare_contracts


def write_routes(platform, spool, writer, *, aliases=None):
    db = spool.connection
    db.execute('CREATE TABLE IF NOT EXISTS projected_routes '
               '(platform TEXT, route TEXT, owner TEXT, kind TEXT, '
               'PRIMARY KEY(platform,route)) WITHOUT ROWID')
    for route, raw in db.execute('SELECT route,raw FROM compile_routes WHERE platform=? ORDER BY route',
                                 (platform,)):
        ident = version_identity(platform, {'v': raw})
        if not spool.contains('platform:'+platform, ident):
            raise ValueError('Route owner is absent from compiled records')
        db.execute('INSERT INTO projected_routes VALUES (?,?,?,?)', (platform, route, ident, 'raw'))
    for ident, row in spool.iter_items('platform:'+platform):
        previous = (row.get('meta') or {}).get('renamed_from')
        if not isinstance(previous, str) or not previous or previous == row['v']:
            continue
        route = ('download/'+platform+'/'+major_slug(major_for(platform, previous))
                 +'/'+version_slug(previous)+'/index.html')
        if db.execute('SELECT 1 FROM projected_routes WHERE platform=? AND route=?',
                      (platform, route)).fetchone():
            continue  # Literal route ownership takes precedence over rename aliases.
        db.execute('INSERT INTO projected_routes VALUES (?,?,?,?)', (platform, route, ident, 'rename'))
    if aliases is not None:
        from .route_aliases import checked_routes
        for row in checked_routes(aliases):
            if row['platform'] != platform:
                continue
            target = db.execute('SELECT owner FROM projected_routes WHERE platform=? AND route=? AND kind=?',
                                (platform, row['target'], 'raw')).fetchone()
            if target is None or db.execute('SELECT 1 FROM compile_routes WHERE platform=? AND route=?',
                                            (platform, row['route'])).fetchone():
                raise ValueError('Alias needs exactly one current JSON owner')
            prior = db.execute('SELECT owner FROM projected_routes WHERE platform=? AND route=?',
                               (platform, row['route'])).fetchone()
            if prior is not None:
                if prior[0] != target[0]:
                    raise ValueError('Alias collides with another route owner')
            else:
                db.execute('INSERT INTO projected_routes VALUES (?,?,?,?)',
                           (platform, row['route'], target[0], 'explicit'))
    return writer.write_payload_records('routes.'+platform+'.json',
        ((route, {'version_id': owner, 'kind': kind}) for route, owner, kind in db.execute(
            'SELECT route,owner,kind FROM projected_routes WHERE platform=? ORDER BY route', (platform,))),
        metadata={'device': platform}, root_key='routes')


def prepare_listings(platform, spool):
    """External stable sort of light references, never records or offers.

    SQLite uses the same Python structured key comparison as the old sorter;
    text/decimal ordering cannot substitute for these platform-specific keys.
    """
    from ..config import BEDROCK_DEVICES, EDU_DEVICES
    from ..model import version_tuple
    db=spool.connection
    def compare(left,right):
        a,b=json.loads(left),json.loads(right)
        return (a>b)-(a<b)
    db.create_collation('PYTHON_KEY',compare)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS display_summary (
            platform TEXT PRIMARY KEY, body TEXT NOT NULL) WITHOUT ROWID;
    ''')
    cached=db.execute('SELECT body FROM display_summary WHERE platform=?',(platform,)).fetchone()
    if cached is not None:
        return json.loads(cached[0])
    db.executescript('''
        CREATE TABLE IF NOT EXISTS display_candidates (
            platform TEXT, owner TEXT, raw TEXT, group_id TEXT, representative TEXT,
            major TEXT, raw_sort TEXT, display_sort TEXT, PRIMARY KEY(platform,owner)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS display_listing (
            platform TEXT, major TEXT, position INTEGER, owner TEXT,
            PRIMARY KEY(platform,position)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS display_seen (
            platform TEXT, group_id TEXT, PRIMARY KEY(platform,group_id)) WITHOUT ROWID;
    ''')
    namespace='platform:'+platform
    for owner,row in spool.iter_items(namespace):
        raw=row['v'];overlay=row.get('catalog_view') or {}
        name=(overlay.get('meta') or {}).get('display_name') or (row.get('meta') or {}).get('display_name') or raw
        released=row.get('released') or ''
        displayed_release=overlay.get('released') or released
        if platform=='stardew':
            raw_key=display_key=-int((row.get('meta') or {}).get('idx',0))
        elif platform in BEDROCK_DEVICES or platform in EDU_DEVICES:
            raw_key=[version_tuple(raw),released]
            early=re.fullmatch(r'(0\.\d+\.\d+)\.([ab])(\d+)',name)
            display_key=([version_tuple(early[1]),0,early[2],int(early[3]),displayed_release]
                         if early else [version_tuple(name),1,'',0,displayed_release])
        else:
            raw_key=[released,version_tuple(raw)]
            display_key=[displayed_release,version_tuple(raw)]
        if platform=='java':
            from ..java_versions import display_major
            major=display_major(row)
        else:
            major=major_for(platform,name)
        db.execute('INSERT INTO display_candidates VALUES (?,?,?,?,?,?,?,?)',
                   (platform,owner,raw,overlay.get('group_id'),overlay.get('representative'),major,
                    json.dumps(raw_key),json.dumps(display_key)))
    db.execute('CREATE TEMP TABLE selected_listing (owner TEXT, major TEXT, original INTEGER, sort TEXT)')
    for ordinal,(owner,group,representative) in enumerate(db.execute(
            'SELECT owner,group_id,representative FROM display_candidates WHERE platform=? '
            'ORDER BY raw_sort COLLATE PYTHON_KEY DESC,owner',(platform,))):
        if group:
            if db.execute('SELECT 1 FROM display_seen WHERE platform=? AND group_id=?',(platform,group)).fetchone():
                continue
            db.execute('INSERT INTO display_seen VALUES (?,?)',(platform,group))
            found=db.execute('SELECT owner FROM display_candidates WHERE platform=? AND raw=?',
                             (platform,representative)).fetchone()
            if found:owner=found[0]
        major,key=db.execute('SELECT major,display_sort FROM display_candidates WHERE platform=? AND owner=?',
                             (platform,owner)).fetchone()
        db.execute('INSERT INTO selected_listing VALUES (?,?,?,?)',(owner,major,ordinal,key))
    for position,(owner,major) in enumerate(db.execute(
            'SELECT owner,major FROM selected_listing ORDER BY sort COLLATE PYTHON_KEY DESC,original')):
        db.execute('INSERT INTO display_listing VALUES (?,?,?,?)',(platform,major,position,owner))
    # This is a bounded major/count index; no version/offer bodies are retained.
    majors=[];size=0
    for major,count,first in db.execute('SELECT major,COUNT(*),MIN(position) FROM display_listing '
                                        'WHERE platform=? GROUP BY major ORDER BY MIN(position)',(platform,)):
        size+=len(major.encode('utf-8'))+64
        if size>2*1024**2:raise ValueError('Display major index exceeds byte budget')
        majors.append({'id':major,'count':count})
    def key(major):return [int(n) for n in re.findall(r'\d+',major)[:3]] or [0]
    majors.sort(key=lambda m:key(m['id']),reverse=True)
    majors.sort(key=lambda m:m['id'].startswith(('快照','远古','特殊','其他')))
    db.execute('DROP TABLE selected_listing')
    summary={'device':platform,'majors':majors,
             'display_count':db.execute('SELECT COUNT(*) FROM display_listing WHERE platform=?',(platform,)).fetchone()[0]}
    db.execute('INSERT INTO display_summary VALUES (?,?)',
               (platform,json.dumps(summary,ensure_ascii=False,separators=(',',':'))))
    return summary


def write_listings(platform, spool, writer):
    summary=prepare_listings(platform,spool)
    db=spool.connection
    block_size=128
    def records():
        for major in summary['majors']:
            rows=[];number=0
            for owner, in db.execute('SELECT owner FROM display_listing WHERE platform=? AND major=? ORDER BY position',
                                     (platform,major['id'])):
                version=spool.get('platform:'+platform,owner)
                route=db.execute('SELECT route FROM projected_routes WHERE platform=? AND owner=? '
                                 "ORDER BY kind='raw' DESC,route LIMIT 1",(platform,owner)).fetchone()
                if route is None:raise ValueError('Display listing has no literal route owner')
                members=(version.get('catalog_view') or {}).get('member_ids') or [owner]
                has_offers=any(bool(spool.get('platform:'+platform,ident).get('offers')) for ident in members)
                rows.append({'version_id':owner,'route':route[0],
                             'section':'empty' if not has_offers and (version.get('meta') or {}).get('wiki_only')
                             else 'pending' if version.get('channel')=='unknown' else 'confirmed'})
                if len(rows)==block_size:
                    yield json.dumps([major['id'],number],ensure_ascii=False,separators=(',',':')),rows
                    rows=[];number+=1
            if rows:yield json.dumps([major['id'],number],ensure_ascii=False,separators=(',',':')),rows
    return writer.write_payload_records('listings.'+platform+'.json',records(),
        metadata={**summary,'block_size':block_size},root_key=None)


def write_platform_evidence(platform,spool,writer):
    """Externalise excluded platform collections through a streamed disk file."""
    from .json_spool import JsonSpool
    import tempfile
    with tempfile.TemporaryDirectory(prefix='platform-evidence-',dir=spool.path.parent) as folder:
        from pathlib import Path
        path=Path(folder)/'evidence.json'
        with path.open('x',encoding='utf-8') as output:
            output.write('{"directories":[')
            first=True
            for _,body in spool.iter_encoded('source-directories:'+platform):
                if not first:output.write(',')
                first=False;output.write(body)
            output.write('],"source_records":{')
            first=True
            for key,body in spool.iter_encoded('source-records:'+platform):
                if not first:output.write(',')
                first=False;output.write(json.dumps(key,ensure_ascii=False)+':'+body)
            output.write('}')
            if spool.count('source-directories:'+platform):
                from ..directory_links import SCHEMA,RULE,digest
                db=spool.connection
                db.execute('CREATE TEMP TABLE directory_audit_order (key TEXT, sort TEXT)')
                for key,row in spool.iter_items('directory-observations:'+platform):
                    db.execute('INSERT INTO directory_audit_order VALUES (?,?)',(key,digest(row)))
                output.write(',"directory_link_audit":{"schema":'+str(SCHEMA)
                             +',"rule":'+json.dumps(RULE)+',"platform":'+json.dumps(platform)
                             +',"bindings":[')
                first=True
                for _,body in spool.iter_encoded('directory-bindings:'+platform):
                    if not first:output.write(',')
                    first=False;output.write(body)
                output.write('],"observations":[')
                first=True
                for body, in db.execute('SELECT r.body FROM directory_audit_order AS a JOIN records AS r '
                        'ON r.namespace=? AND r.key=a.key ORDER BY a.sort,a.key',
                        ('directory-observations:'+platform,)):
                    if not first:output.write(',')
                    first=False;output.write(body)
                output.write(']}')
                db.execute('DROP TABLE directory_audit_order')
            output.write('}\n')
        tree=JsonSpool(spool)
        node=tree.import_file('platform-evidence:'+platform,path)
        if spool.count('source-directories:'+platform):
            from ..directory_links import CAPTURE_CLOCKS
            audit=tree.child(node,'directory_link_audit')
            tree.add_child(audit,'semantic_sha256',tree.digest(audit,omit_keys=CAPTURE_CLOCKS))
        return writer.write_tree_payload('platform-evidence.'+platform+'.json',tree,node)
