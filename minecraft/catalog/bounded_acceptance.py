"""Full v2 acceptance with disk identities and page-at-a-time DOM checks.

Per-page findings are JSONL artifacts, not arrays retained until the whole site
finishes. Source/control counts retain the v1 verifier's evidence semantics;
no upstream freshness or binary integrity claim is manufactured here.
"""
from collections import Counter, OrderedDict, defaultdict
from contextlib import ExitStack
from pathlib import Path
import json
import os
import sqlite3
import tempfile
from urllib.parse import urljoin, urlsplit, unquote
from .payload_views import document
from .tree_payload import materialize


class _Ancestry:
    """Verifier-owned source ancestry; indexes are disk-bound, not all controls."""
    def __init__(self, store, db):
        from ..launchers import DEVICE_TABS
        from ..server import CHANNEL_LABEL
        from scripts.markdown_style import inline_text
        self.db = db
        self.server = (document(store, 'server.json').get('cores') or {}
                       if 'server.json' in store.manifest['payloads'] else {})
        self.channels = CHANNEL_LABEL
        db.execute('CREATE TABLE ancestry (id TEXT PRIMARY KEY, path TEXT) WITHOUT ROWID')
        db.execute('CREATE TABLE server_channels (core TEXT PRIMARY KEY, body TEXT) WITHOUT ROWID')
        devices = {key: label for label, key in DEVICE_TABS}
        if 'launchers-effective.json' in store.manifest['payloads']:
            launchers = document(store, 'launchers-effective.json')
            for device, items in (launchers.get('data') or {}).items():
                for item in items:
                    label = inline_text((item.get('abbr') or item.get('title') or '启动器').strip())
                    controls = ([item['catalog_control']] if item.get('catalog_control') else []) + [
                        row['catalog_control'] for row in item.get('catalog_cloud_downloads') or []]
                    for control in controls:
                        self._put(control['presentation_id'], [devices[device], label])
        if 'atomlib.json' in store.manifest['payloads']:
            for library, data in (document(store, 'atomlib.json').get('libraries') or {}).items():
                for group in data.get('groups') or data.get('products') or []:
                    for item in group.get('files') or []:
                        if item.get('catalog_control'):
                            self._put(item['catalog_control']['presentation_id'],
                                      [] if library == 'java' else [group['label']])

    def _put(self, ident, path):
        encoded = json.dumps(path, ensure_ascii=False, separators=(',', ':'))
        row = self.db.execute('SELECT path FROM ancestry WHERE id=?', (ident,)).fetchone()
        if row is not None and row[0] != encoded:
            raise ValueError('Conflicting ancillary ancestry identity')
        if row is None:
            self.db.execute('INSERT INTO ancestry VALUES (?,?)', (ident, encoded))

    def __call__(self, raw):
        from ..server import SOURCE_LABEL
        from .tree_payload import materialize
        row = materialize(raw, max_bytes=2*1024**2)
        if not isinstance(row, dict):
            raise ValueError('Ancestry requires one compiled control object')
        namespace = row.get('namespace')
        if namespace == 'server.json':
            key = row['owner'][0]
            cached = self.db.execute('SELECT body FROM server_channels WHERE core=?', (key,)).fetchone()
            if cached is None:
                core = self.server.get(key) or {}
                counts = Counter(v.get('channel') if v.get('channel') in self.channels else 'release'
                                 for v in core.get('versions') or [])
                body = json.dumps(dict(counts), ensure_ascii=False)
                self.db.execute('INSERT INTO server_channels VALUES (?,?)', (key, body))
            else:
                counts = json.loads(cached[0])
            channel = row['owner'][2]
            tabs = [f'{self.channels[channel]} · {counts[channel]}'] if len(counts) > 1 else []
            row['dom_tabs'] = tabs + ([] if 'all_builds' in row['owner'] else [SOURCE_LABEL[row['source_id']]])
        elif namespace in ('launchers.json', 'launchers_extra.json', 'atomlib.json'):
            expected = self.db.execute('SELECT path FROM ancestry WHERE id=?', (row['presentation_id'],)).fetchone()
            if expected is None:
                raise ValueError('Visible ancillary control lacks exact project owner')
            row['dom_tabs'] = json.loads(expected[0])
        return row


def _coverage(store, controls, sources, unowned_count, db):
    from .tree_payload import materialize
    registry = store.small_payload('source-registry.json')
    declared = {**registry.get('platform_sources', {}), **registry.get('ancillary_sources', {})}
    counts = defaultdict(Counter)
    db.execute('CREATE TABLE coverage_versions (source TEXT, platform TEXT, id TEXT, '
               'PRIMARY KEY(source,platform,id)) WITHOUT ROWID')
    for platform in store.manifest['platforms']:
        declared.update(store._v2().metadata(platform).get('source_registry') or {})
        for version in store.iter_versions(platform):
            for offer in version.get('offers') or []:
                source = offer['source_id'];row = counts[source]
                db.execute('INSERT OR IGNORE INTO coverage_versions VALUES (?,?,?)',
                           (source, platform, version['version_id']))
                row['offers'] += 1;row['observations'] += offer.get('observation_count', 1)
                row['visible_offers' if offer['catalog_visible'] else 'excluded_offers'] += 1
                row['historical_only_offers'] += int(offer.get('evidence_level') == 'legacy_publication_only')
    rows = {key: {'source_id': key, 'label': value['label'], 'versions': 0, 'offers': 0,
                 'observations': 0, 'visible_offers': 0, 'excluded_offers': 0,
                 'historical_only_offers': 0, 'ancillary_controls': 0, 'presentations': 0,
                 'source_status': []} for key, value in declared.items()}
    unknown = set(counts) - set(rows);active = set()
    for source, row in counts.items():
        if source in rows:rows[source].update(row)
    if 'ancillary-catalog.json' in store.manifest['payloads']:
        for control in document(store, 'ancillary-catalog.json').get('controls') or []:
            source = control['source_id']
            if source in rows:rows[source]['ancillary_controls'] += 1
            else:unknown.add(source)
    for control in controls.values():
        if control.get('catalog_visible') is False:continue
        source = control['source_id'];active.add(source)
        if source in rows:rows[source]['presentations'] += 1
        else:unknown.add(source)
    for status in store.small_payload('catalog.json').get('sources') or []:
        if status.get('key') in rows:
            rows[status['key']]['source_status'].append({'namespace': 'platform', **status})
    server_status = (document(store, 'server.json').get('sources') or {}
                     if 'server.json' in store.manifest['payloads'] else {})
    detached_status = materialize(server_status, max_bytes=2*1024**2)
    if not isinstance(detached_status, dict):
        raise ValueError('Server source status must be an object')
    for source, status in detached_status.items():
        if source in rows:
            rows[source]['source_status'].append({'namespace': 'server', 'adapter_id': source, **status})
    for source, row in rows.items():
        row['versions'] = db.execute('SELECT COUNT(*) FROM coverage_versions WHERE source=?', (source,)).fetchone()[0]
        row['validation'] = ('verified_visible_controls' if source in active and source in sources else
                             'missing_visible_controls' if source in active else 'no_visible_records')
        if not row['source_status']:
            row['source_status'] = [{'namespace': 'frozen_evidence', 'ok': None,
                                    'state': 'not_declared_by_source_snapshot'}]
    return {'success': not unknown and not unowned_count and active == set(sources),
            'sources_expected': sorted(active), 'sources_verified': sorted(sources),
            'unregistered_sources': sorted(unknown), 'sources': [rows[k] for k in sorted(rows)],
            'server_adapter_statuses': detached_status,
            'scope': 'frozen input and DOM consistency; not upstream freshness or binary verification'}


class _ControlIndex:
    """Disk-backed, sequentially built control index for page-at-a-time audits."""

    def __init__(self, db):
        self.db = db

    def __len__(self):
        return self.db.execute('SELECT COUNT(*) FROM control_rows').fetchone()[0]

    def __iter__(self):
        for (ident,) in self.db.execute('SELECT id FROM control_rows ORDER BY id'):
            yield ident

    def __getitem__(self, ident):
        row = self.db.execute('SELECT body FROM control_rows WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise KeyError(ident)
        return json.loads(row[0])

    def get(self, ident, default=None):
        try:
            return self[ident]
        except KeyError:
            return default

    def values(self):
        for (body,) in self.db.execute('SELECT body FROM control_rows ORDER BY id'):
            yield json.loads(body)


def audit_all(store, projected, *, output, progress=None):
    from .acceptance import (tree, audit_compatibility_page, audit_editorial_page,
                             audit_owned_controls, undeclared_downloads, audit_published_routes)
    if output is None:raise ValueError('V2 acceptance requires an explicit JSONL output directory')
    output = Path(output);output.mkdir(parents=True, exist_ok=True)
    projected = Path(projected)
    contract = document(store, 'render-contract.json')
    controls_tree, routes_tree = contract['controls'], contract['routes']
    routes = {location: list(idents) for location, idents in routes_tree.items()}
    compatibility = dict(document(store, 'compatibility.json')['routes'].items())
    editorial = dict(document(store, 'editorial-content.json')['routes'].items())
    counts = Counter();failures = Counter();sources = set()
    names = {'controls': 'all-source-rows.jsonl', 'compatibility': 'compatibility-rows.jsonl',
             'content': 'content-rows.jsonl', 'static': 'static-missing-assets.jsonl',
             'unowned': 'unowned-downloads.jsonl', 'missing': 'missing-routes.jsonl'}
    with tempfile.TemporaryDirectory(prefix='acceptance-', dir=output) as folder, ExitStack() as stack:
        db = sqlite3.connect(str(Path(folder)/'state.sqlite'))
        stack.callback(db.close)
        db.execute('PRAGMA cache_size=-32768');db.execute('PRAGMA temp_store=FILE')
        db.execute('CREATE TABLE visited (location TEXT PRIMARY KEY) WITHOUT ROWID')
        # Materialize every control once, in shard order, so page checks never
        # re-read a 16 MiB part for one identity.
        db.execute('CREATE TABLE control_rows (id TEXT PRIMARY KEY, body TEXT NOT NULL) WITHOUT ROWID')
        batch = []
        for ident in controls_tree:
            batch.append((ident, json.dumps(materialize(controls_tree[ident], max_bytes=2*1024**2),
                                            ensure_ascii=False, separators=(',', ':'))))
            if len(batch) >= 500:
                db.executemany('INSERT INTO control_rows VALUES (?,?)', batch);db.commit();batch.clear()
        if batch:
            db.executemany('INSERT INTO control_rows VALUES (?,?)', batch);db.commit()
        controls = _ControlIndex(db)
        streams = {kind: stack.enter_context((output/name).open('x', encoding='utf-8'))
                   for kind, name in names.items()}
        def emit(kind, row):
            streams[kind].write(json.dumps(row, ensure_ascii=False, separators=(',', ':'))+'\n')
            counts[kind] += 1
            if row.get('success') is False:failures[kind] += 1
        annotate = _Ancestry(store, db)
        for site in ('mc', 'game', 'svdl'):
            number = 0
            for parent, directories, files in os.walk(projected/site):
                if any((Path(parent)/name).is_symlink() for name in directories):
                    raise ValueError('Symlinked projected site directory')
                directories.sort()
                for name in sorted(files):
                    path = Path(parent)/name
                    if path.is_symlink():raise ValueError('Symlinked projected site file')
                    if path.suffix != '.html':continue
                    number += 1;route = path.relative_to(projected/site).as_posix()
                    root = tree(path.read_text(encoding='utf-8'))
                    location = site+'/'+route
                    db.execute('INSERT INTO visited VALUES (?)', (location,))
                    if site == 'mc':
                        value = compatibility.get(route)
                        if value is not None:
                            emit('compatibility', {'route': route, **audit_compatibility_page(root, value)})
                        value = editorial.get(route)
                        if value is not None:
                            emit('content', {'route': route, **audit_editorial_page(root, value)})
                    if route.startswith(('spectrollay/', 'bbk/')):continue
                    expected = [];budget = 0
                    for ident in routes.get(location) or []:
                        row = annotate(controls[ident])
                        budget += len(json.dumps(row, ensure_ascii=False).encode('utf-8'))
                        if budget > 32*1024**2:raise ValueError('Page control working set exceeds byte budget')
                        expected.append(row)
                    observed = audit_owned_controls(root, expected)
                    if expected or observed['actual']:
                        emit('controls', {'site': site, 'route': route, **observed})
                        if observed['success']:sources.update(row['source_id'] for row in expected)
                    for url in undeclared_downloads(root):emit('unowned', {'site': site, 'route': route, 'href': url})
                    for node in root.xpath('.//*[@src]'):
                        url = node.get('src');parts = urlsplit(url)
                        if parts.scheme or parts.netloc or not parts.path:continue
                        resolved = unquote(urlsplit(urljoin('https://example.test/'+route, url)).path).lstrip('/')
                        if not (projected/site/resolved).is_file():
                            emit('static', {'site': site, 'route': route, 'asset': resolved})
                    if progress and number % 100 == 0:progress({'site': site, 'pages': number})
        missing = Counter()
        for scope, values in (('controls', routes), ('compatibility', compatibility), ('content', editorial)):
            for route in values:
                location = route if scope == 'controls' else 'mc/'+route
                if not db.execute('SELECT 1 FROM visited WHERE location=?', (location,)).fetchone():
                    missing[scope] += 1;emit('missing', {'scope': scope, 'route': location})
        coverage = _coverage(store, controls, sources, counts['unowned'], db)
        registered = len(controls)
        published = audit_published_routes(projected, store.small_payload('published-routes.json'))
    return {
        'all-source-audit.json': {**coverage, 'success': coverage['success'] and not missing['controls']
                                 and not counts['unowned'] and not failures['controls'],
                                 'registered_controls': registered, 'pages_verified': counts['controls'],
                                 'failed_pages': failures['controls'], 'rows_file': names['controls'],
                                 'missing_route_count': missing['controls'], 'missing_routes_file': names['missing'],
                                 'unowned_download_count': counts['unowned'], 'unowned_downloads_file': names['unowned']},
        'compatibility-audit.json': {'success': published['success'] and not missing['compatibility']
                                    and not failures['compatibility'], 'published_routes': published,
                                    'pages_verified': counts['compatibility'], 'failed_pages': failures['compatibility'],
                                    'missing_route_count': missing['compatibility'], 'missing_routes_file': names['missing'],
                                    'rows_file': names['compatibility']},
        'content-audit.json': {'success': not missing['content'] and not failures['content'],
                              'pages_verified': counts['content'], 'failed_pages': failures['content'],
                              'missing_route_count': missing['content'], 'missing_routes_file': names['missing'],
                              'rows_file': names['content']},
        'static-audit.json': {'success': not counts['static'], 'missing_asset_count': counts['static'],
                             'missing_assets_file': names['static']}}
