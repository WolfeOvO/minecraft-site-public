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
            with RecordSpool(root/'stages.sqlite') as spool:
                job=V2Compilation(data,root/'two',project=project,platforms=('android',),spool=spool,identity=context)
                job.compile_shared();job.write_platform('android');job.prepare_contracts()
                for name in job.source_names:job.write_shared(name)
                job.write_derived();job.finish()
            def files(path):return {p.relative_to(path).as_posix():p.read_bytes() for p in path.rglob('*') if p.is_file()}
            self.assertEqual(files(root/'one'),files(root/'two'))
            with RecordSpool(root/'stages.sqlite') as spool,self.assertRaisesRegex(ValueError,'identity'):
                V2Compilation(data,root/'two',project=project,platforms=('android',),spool=spool,identity={'producer':'c'*64})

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
