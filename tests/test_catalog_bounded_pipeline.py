"""Opt-in compiler must preserve reviewed non-version sources and aliases."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
from minecraft.catalog.store import CatalogStore


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


class BoundedPipelineTests(unittest.TestCase):
    def test_duplicate_metadata_observations_keep_their_original_multiplicity(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.catalog.metadata_controls import attach_metadata_controls
        from minecraft.catalog.compile import compile_document
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            item={'type':'mobile-cloud','url':'redacted:signed-url:'+'a'*64}
            snapshot={'catalogs':{'mcbe':{'data':{'versions':[
                {'version':'1.20.0','archs':['arm'],'beta':False}]}}},
                'details':{'mcbe|1.20.0|arm':{'request_url':'https://example.test/api',
                    'response':{'data':{'data':{'downloads':[item,deepcopy(item)]}}}}}}
            put(data/'mcdwei.json',snapshot)
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            store=CatalogStore(root/'snapshot')
            row=next(store.iter_versions('android'))
            self.assertEqual(len(row['catalog_metadata_controls']),2)
            controls=list(store.payload_view('ancillary-catalog.json')['controls'])
            self.assertEqual(controls,row['catalog_metadata_controls'])

    def test_phased_compilation_matches_fresh_generation_and_rejects_source_drift(self):
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            compile_snapshot_v2(data,root/'one',project=project,platforms=('android',))
            context={'producer':'a'*64,'inputs':'b'*64}
            with RecordSpool(root/'stages.sqlite') as spool:
                job=V2Compilation(data,root/'two',project=project,platforms=('android',),spool=spool,identity=context)
                job.initialize();job.compile_platform('android')
                self.assertEqual(spool.count('source-versions:android'),0)
            with RecordSpool(root/'stages.sqlite') as spool:
                job=V2Compilation(data,root/'two',project=project,platforms=('android',),spool=spool,identity=context)
                job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android');job.finish()
            def files(path):return {p.relative_to(path).as_posix():p.read_bytes() for p in path.rglob('*') if p.is_file()}
            self.assertEqual(files(root/'one'),files(root/'two'))
            with RecordSpool(root/'stages.sqlite') as spool,self.assertRaisesRegex(ValueError,'identity'):
                V2Compilation(data,root/'two',project=project,platforms=('android',),spool=spool,identity={'producer':'c'*64})

    def test_platform_rows_are_reclaimed_only_after_shards_and_membership_are_sealed(self):
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            context={'producer':'a'*64,'inputs':'b'*64}
            with RecordSpool(root/'stages.sqlite') as spool:
                job=V2Compilation(data,root/'snapshot',project=project,platforms=('android',),spool=spool,identity=context)
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android')
                self.assertEqual(spool.count('platform:android'),0)
                self.assertTrue(spool.connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='shard_members'").fetchone())
                self.assertTrue(spool.connection.execute(
                    "SELECT 1 FROM shard_assignment WHERE namespace='platform:android' LIMIT 1").fetchone())
                job.finish()
            self.assertTrue((root/'snapshot/manifest.json').is_file())

    def test_route_prose_and_compatibility_survive_lifecycle_reclamation(self):
        route='download/android/1-20/1-20-0/index.html'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            fragments={'route':route,'anchors':['literal-old-anchor'],'sha256':'a'*64}
            prose={'schema_version':1,'route':route,'publication_sha256':'a'*64,
                   'nodes':[{'tag':'p','attrs':{},'children':['literal github 1.20.0']}]}
            put(project/'catalog/compatibility/android.json',{'schema_version':1,
                'kind':'historical-route-fragments','platform':'android','pages':[fragments]})
            put(project/'catalog/editorial/android/one.json',prose)
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            store=CatalogStore(root/'snapshot')
            self.assertEqual(store.payload_item('compatibility.json',route),fragments)
            self.assertEqual(store.payload_item('editorial-content.json',route),prose)

    def test_checkpointed_payload_staging_is_reclaimed_before_platform_writes(self):
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            put(data/'wiki_content.json',{'literal owner':{'blocks':[],'unknown':'kept'}})
            with RecordSpool(root/'state.sqlite') as spool:
                job=V2Compilation(data,root/'snapshot',project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived()
                self.assertEqual(spool.connection.execute(
                    "SELECT COUNT(*) FROM records WHERE namespace LIKE 'payload:%'").fetchone()[0],0)
                self.assertEqual(spool.connection.execute(
                    "SELECT COUNT(*) FROM json_documents WHERE namespace LIKE 'derived:%'").fetchone()[0],0)
                self.assertGreater(spool.count('platform:android'),0)
                job.write_platform('android');job.finish()
            store=CatalogStore(root/'snapshot')
            self.assertEqual(store.payload_view('wiki_content.json')['literal owner'],{'blocks':[],'unknown':'kept'})

    def test_wiki_payload_replays_after_source_node_batch_commits(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        name='wiki_version_images.json'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            put(data/name,{'pages':{'literal_owner':['literal.png']}})
            state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                job.write_shared('catalog.json')
                original=spool._incremental_vacuum
                def interrupt(maximum=None):
                    db=spool.connection
                    if db.execute('SELECT 1 FROM cleanup_progress WHERE receipt_key=? AND kind=? AND remaining<total',
                                  ('payload:'+name+':source-released','json_nodes')).fetchone():
                        raise RuntimeError('wiki cleanup interrupted')
                    return original(maximum)
                with patch.object(spool,'_incremental_vacuum',interrupt):
                    with self.assertRaisesRegex(RuntimeError,'wiki cleanup interrupted'):
                        job.write_shared(name)
                self.assertTrue(job.tree.contains('source:'+name))
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.write_shared(name);job.write_derived();job.write_platform('android');job.finish()
                job.write_shared(name)
            store=CatalogStore(destination)
            self.assertTrue(store.verify_all()['success'])
            self.assertEqual(store.payload_item('wiki-lookup.json','["wiki_version_images.json","literal owner"]'),
                             'literal_owner')

    def test_compile_receipt_replays_unfinished_android_index_cleanup(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize()
                with patch.object(spool,'release_platform_indices',side_effect=RuntimeError('after compile receipt')):
                    with self.assertRaisesRegex(RuntimeError,'after compile receipt'):
                        job.compile_platform('android')
                self.assertTrue(spool.contains('compilation-complete','compile:android'))
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.compile_platform('android')
                self.assertTrue(spool.contains('cleanup-state','compile:android:indices-released'))
                self.assertTrue(spool.contains('cleanup-state','compile:android:mirror-indices-released'))

    def test_last_platform_replays_cleanup_after_all_seal_markers_were_deleted(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        platforms=('android','stardew')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            put(data/'stardew.json',{'device':'stardew','versions':[]})
            state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=platforms,spool=spool,identity={})
                job.initialize()
                for platform in platforms:job.compile_platform(platform)
                job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android')
                original=spool._incremental_vacuum
                def interrupt(maximum=None):
                    if spool.connection.execute('SELECT 1 FROM cleanup_progress WHERE receipt_key=? AND remaining=0',
                                                ('platform-evidence:all-sealed',)).fetchone():
                        raise RuntimeError('seal cleanup interrupted')
                    return original(maximum)
                with patch.object(spool,'_incremental_vacuum',interrupt):
                    with self.assertRaisesRegex(RuntimeError,'seal cleanup interrupted'):
                        job.write_platform('stardew')
                self.assertEqual(spool.count('platform-evidence-sealed'),0)
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=platforms,spool=spool,identity={})
                job.write_platform('stardew');job.finish()
                self.assertTrue(spool.contains('cleanup-state','platform-evidence:all-sealed'))
                self.assertEqual(spool.count('platform-evidence-sealed'),0)
                self.assertFalse(spool.connection.execute('SELECT 1 FROM cleanup_progress LIMIT 1').fetchone())
            self.assertTrue(CatalogStore(destination).verify_all()['success'])

    def test_derived_checkpoint_survives_process_boundary_before_cleanup(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                original=SnapshotWriter.checkpoint
                def interrupt(writer):
                    original(writer)
                    raise RuntimeError('after durable checkpoint')
                with patch.object(SnapshotWriter,'checkpoint',interrupt):
                    with self.assertRaisesRegex(RuntimeError,'after durable checkpoint'):
                        job.write_derived()
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.write_derived();job.write_platform('android');job.finish()
            self.assertTrue(CatalogStore(destination).verify_all()['success'])

    def test_manifest_commit_before_finished_receipt_recovers_idempotently(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            path=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android')
                with patch.object(spool,'put',side_effect=RuntimeError('after manifest')):
                    with self.assertRaisesRegex(RuntimeError,'after manifest'):
                        job.finish()
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                receipt=job.finish()
                self.assertTrue(receipt['success'])
                self.assertEqual(job.finish(),receipt)

    def test_manifest_recovery_refuses_missing_shards_before_success_receipt(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            path=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android')
                with patch.object(spool,'put',side_effect=RuntimeError('after manifest')):
                    with self.assertRaisesRegex(RuntimeError,'after manifest'):job.finish()
            manifest=json.loads((destination/'manifest.json').read_text())
            shard=next(iter(manifest['platforms'].values()))['file']
            (destination/shard).unlink()
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                with self.assertRaises(ValueError):job.finish()
                self.assertFalse(spool.contains('compilation-complete','finished'))

    def test_manifest_recovery_rejects_replaced_snapshot_root(self):
        from unittest.mock import patch
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            path=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared();job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.write_platform('android')
                with patch.object(spool,'put',side_effect=RuntimeError('after manifest')):
                    with self.assertRaisesRegex(RuntimeError,'after manifest'):job.finish()
            destination.rename(root/'original-snapshot');destination.mkdir()
            with RecordSpool(path) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                with self.assertRaises(ValueError):job.finish()
                self.assertFalse(spool.contains('compilation-complete','finished'))

    def test_unfinished_contract_stage_restarts_without_duplicate_rows(self):
        from unittest.mock import patch
        import minecraft.catalog.bounded_pipeline as pipeline
        from minecraft.catalog.bounded_pipeline import V2Compilation
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data,project=self.fixture(root)
            state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.initialize();job.compile_platform('android');job.compile_shared()
                original=pipeline.prepare_contracts
                def interrupt(*args,**kwargs):
                    original(*args,**kwargs)
                    raise RuntimeError('after contract writes')
                with patch.object(pipeline,'prepare_contracts',interrupt):
                    with self.assertRaisesRegex(RuntimeError,'after contract writes'):
                        job.prepare_contracts()
                self.assertFalse(spool.contains('compilation-complete','contracts'))
            with RecordSpool(state) as spool:
                job=V2Compilation(data,destination,project=project,platforms=('android',),spool=spool,identity={})
                job.prepare_contracts()
                self.assertTrue(spool.contains('compilation-complete','contracts'))

    def fixture(self, root):
        data, project = root/'data', root/'project'
        registry = {'platform_sources': {'fixture': {'label': 'Fixture'}},
                    'ancillary_sources': {'mcdwei': {'label': 'MCDownload'},
                                          'editorial_launcher': {'label': '本站编辑目录'}}}
        put(project/'catalog/source-registry.json', registry)
        put(data/'android.json', {'device': 'android', 'versions': [
            {'v': '1.20.0', 'device': 'android', 'channel': 'release', 'meta': {},
             'offers': [{'source': 'fixture', 'url': 'https://example.test/game.apk'}]}]})
        put(data/'catalog.json', {'devices': {'android': {'count': 999}}})
        return data, project

    def test_fcl_history_is_merged_before_controls_without_assembling_namespace(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.history import merge_fcl_history
        from minecraft.catalog.delivery import load_policy
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);data, project = self.fixture(root)
            current = {'details': {}, 'catalogs': {'mcbe': {'data': {'versions': []}}},
                       'fcl': {'versions': [{
                'name': '2.0', 'github_url': 'https://github.com/a/b/releases/tag/2.0',
                'unknown': {'literal': '保留'},
                'assets_files': [{'name': 'new.apk', 'download_url': 'https://example.test/new.apk'}]}]}}
            history = {'schema_version': 1, 'kind': 'historical-fcl-releases', 'releases': [{
                'name': '1.0', 'github_url': 'https://github.com/a/b/releases/tag/1.0',
                'publication_sha256': 'a'*64,
                'assets_files': [{'name': 'old.apk', 'download_url': 'https://example.test/old.apk',
                                  'count_key': '0123456789abcdef'}]}]}
            put(data/'mcdwei.json', current);put(project/'catalog/fcl-history.json', history)
            expected = compile_payloads(merge_fcl_history({'mcdwei.json': current}, history),
                json.loads((project/'catalog/source-registry.json').read_text())['ancillary_sources'], load_policy())
            compile_snapshot_v2(data, root/'snapshot', project=project, platforms=('android',))
            store = CatalogStore(root/'snapshot')
            releases = store.payload_view('mcdwei.json')['fcl']['versions']
            self.assertEqual(list(releases), expected['mcdwei.json']['fcl']['versions'])
            ancillary = store.payload_view('ancillary-catalog.json')['controls']
            self.assertEqual([r for r in ancillary if r['namespace']=='mcdwei.json'],
                             expected['ancillary-catalog.json']['controls'])

    def test_editorial_templates_controls_and_published_baseline_are_not_dropped(self):
        from minecraft.catalog.editorial_links import extract_links, compile_links
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);data, project = self.fixture(root)
            text, links = extract_links('download', '# Launcher\n\n[下载](https://example.test/launcher.exe)\n')
            document = {'schema_version': 1, 'records': links}
            put(project/'catalog/editorial-links.json', document)
            template = project/'content/minecraft/catalog/download.md'
            template.parent.mkdir(parents=True);template.write_text(text)
            baseline = {'schema_version': 1, 'kind': 'published-route-baseline',
                        'routes': {'mc': ['index.html'], 'game': [], 'svdl': []}, 'unknown': 'kept'}
            put(project/'catalog/published-routes.json', baseline)
            compile_snapshot_v2(data, root/'snapshot', project=project, platforms=('android',))
            store = CatalogStore(root/'snapshot');expected = compile_links(document)
            self.assertEqual(store.small_payload('editorial-links.json'), expected)
            self.assertEqual(store.small_payload('editorial-templates.json'),
                             {'schema_version': 1, 'templates': {'download': text}})
            self.assertEqual(store.small_payload('published-routes.json'), baseline)
            contract = store.payload_view('render-contract.json')
            control = expected['records'][0]['catalog_control']
            self.assertEqual(contract['controls'][control['presentation_id']], control)
            self.assertEqual(contract['routes']['mc/launchers/index.html'], [control['presentation_id']])

    def test_explicit_alias_resolves_owner_contract_and_search(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);data, project = self.fixture(root)
            target = 'download/android/1-20/1-20-0/index.html'
            alias = 'download/android/1-20/old-1-20/index.html'
            mapping = {'schema_version': 1, 'routes': [{
                'platform': 'android', 'route': alias, 'target': target,
                'publication_commit': 'a'*40, 'publication_sha256': 'b'*64,
                'search_aliases': ['old 1.20'],
                'compatibility': {'route': alias, 'sha256': 'b'*64, 'ids': [], 'tabs': [], 'headings': []}}]}
            put(project/'catalog/route-aliases.json', mapping)
            compile_snapshot_v2(data, root/'snapshot', project=project, platforms=('android',))
            store = CatalogStore(root/'snapshot')
            self.assertEqual(store.resolve_route('android', alias), store.resolve_route('android', target))
            self.assertEqual(store.small_payload('route-aliases.json'), mapping)
            contract = store.payload_view('render-contract.json')['routes']
            self.assertEqual(contract['mc/'+alias], contract['mc/'+target])
            search = store.payload_item('search-projections.json', alias)
            self.assertEqual(search, {'identity_id': store.resolve_route('android', target)['version_id'],
                'canonical_location': target.removesuffix('index.html'), 'aliases': ['old 1.20']})


if __name__=='__main__':
    unittest.main()
