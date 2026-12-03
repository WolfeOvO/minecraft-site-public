"""Android source-to-spool must retain the existing pure compiler semantics."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool


def old_records(platform, source, data, registry):
    from minecraft.catalog.adapters import prepare_platform
    from minecraft.catalog.compile import compile_document
    from minecraft.catalog.delivery import attach_options,load_policy
    from minecraft.catalog.facts import attach_facts
    from minecraft.catalog.metadata_controls import attach_metadata_controls
    from minecraft.catalog.presentation import plan_version
    from minecraft.catalog.targets import resolve_targets
    from minecraft.catalog.views import attach_views
    prepared=prepare_platform(platform,source,data)
    landing=json.loads((data/'mcappx_landing.json').read_text()) if (data/'mcappx_landing.json').exists() else {}
    prepared['versions']=[resolve_targets(row,landing,in_place=True) for row in prepared['versions']]
    attach_options(prepared,load_policy(),in_place=True)
    attach_facts(prepared,json.loads((data/'download_file_metadata.json').read_text()) if
                 (data/'download_file_metadata.json').exists() else {},in_place=True)
    old=compile_document(prepared,registry,in_place=True)
    for row in old['versions']:
        attach_metadata_controls(row,landing,in_place=True)
        row['presentation']=plan_version(row,old['source_registry'])
    attach_views(old,data)
    return {row['version_id']:row for row in old['versions']}


class AndroidBoundedPipelineTests(unittest.TestCase):
    def test_windows_metadata_control_order_matches_original_architecture_order(self):
        from minecraft.catalog.compile_records import compile_platform_records
        registry={'fixture':{'label':'Fixture'},'mcdwei':{'label':'MCDownload'}}
        source={'device':'windows','versions':[{'v':'1.14.1','device':'windows','channel':'release',
            'meta':{},'offers':[{'source':'fixture','url':'https://example.test/a.appx'}]}]}
        snapshot={'catalogs':{'mcpc':{'__source':'fixture','data':{'versions':[
            {'version':'1.14.1','archs':['x64','x86','arm'],'beta':False}]}}},
            'details':{'mcpc|1.14.1|'+arch:{'request_url':'https://example.test/api/'+arch,
                'response':{'data':{'data':{'downloads':[{'type':'file',
                'url':'https://example.test/'+arch+'.appx'}]}}}} for arch in ('x64','x86','arm')}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'windows.json').write_text(json.dumps(source))
            (data/'mcdwei.json').write_text(json.dumps(snapshot))
            expected=old_records('windows',source,data,registry)
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('windows',data,spool,registry=registry)
                self.assertEqual(dict(spool.iter_items('platform:windows')),expected)

    def test_v2_pipeline_seals_records_and_shared_controls_from_source(self):
        from minecraft.catalog.pipeline import compile_snapshot_v2
        from minecraft.catalog.store import CatalogStore
        from minecraft.catalog.compile import version_identity
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            project=root/'project';(project/'catalog').mkdir(parents=True)
            declared={'platform_sources':{'fixture':{'label':'Fixture'}},
                      'ancillary_sources':{'bmclapi':{'label':'BMCLAPI'}}}
            (project/'catalog/source-registry.json').write_text(json.dumps(declared))
            source={'device':'android','versions':[{'v':'1.20.0','device':'android','channel':'release',
                'meta':{},'offers':[{'source':'fixture','url':'https://example.test/a.apk'}]}]}
            (data/'android.json').write_text(json.dumps(source))
            (data/'catalog.json').write_text(json.dumps({'devices':{'android':{'count':1}}}))
            (data/'resources.json').write_text(json.dumps({'forge':[
                {'mcversion':'1.20','version':'1','url':'https://example.test/forge.jar'}]}))
            result=compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            self.assertTrue(result['success'])
            store=CatalogStore(root/'snapshot')
            self.assertEqual(store.manifest['schema_version'],2)
            row=store.version('android',version_identity('android',{'v':'1.20.0'}))
            self.assertEqual(row['offers'][0]['url'],'https://example.test/a.apk')
            self.assertEqual(store.payload_view('resources.json')['forge'][0]['catalog_control']['href'],
                             'https://example.test/forge.jar')
            self.assertEqual(store.small_payload('catalog.json')['devices']['android']['display_count'],1)
            self.assertTrue(store.verify_all()['success'])

    def test_compiled_routes_and_renamed_leaf_resolve_without_whole_platform(self):
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.projections import write_routes
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        from minecraft.catalog.migrate import raw_routes
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{'renamed_from':'1.20.00'},'offers':[]},
            {'v':'1.20.0 [MCARC trial]','device':'android','channel':'release','meta':{},'offers':[]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('android');write_routes('android',spool,writer);writer.commit()
                store=CatalogStore(root/'snapshot')
                for route,row in raw_routes(source).items():
                    self.assertEqual(store.resolve_route('android',route)['v'],row['v'])
                self.assertEqual(store.resolve_route('android','download/android/1-20/1-20-00/index.html')['v'],'1.20.0')
                with self.assertRaises(KeyError):store.resolve_route('android','download/android/missing/index.html')

    def test_route_payloads_are_queried_one_owner_at_a_time(self):
        from minecraft.catalog.compile_records import compile_platform_records
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[]}]}
        route='download/android/1-20/1-20-0/index.html'
        editorial={'schema_version':1,'route':route,'nodes':[{'tag':'p','attrs':{},'children':['literal github 1.20.0']}]}
        compatibility={'route':route,'anchors':['historical-id'],'fragments':[]}
        class Queries:
            def __init__(self,value):self.value=value;self.queries=[]
            def get(self,key,default=None):
                self.queries.append(key)
                return self.value if key==route else default
            def __iter__(self):raise AssertionError('Full route payload iteration is forbidden')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            prose=Queries(editorial);aliases=Queries(compatibility)
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={},editorial=prose,compatibility=aliases)
                row=next(spool.iter_items('platform:android'))[1]
                self.assertEqual(row['catalog_editorial'],editorial)
                self.assertEqual(row['catalog_compatibility'],compatibility)
                self.assertEqual(prose.queries,[route]);self.assertEqual(aliases.queries,[route])

    def test_historical_route_and_opaque_key_are_merged_before_compilation(self):
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.adapters import prepare_platform
        from minecraft.catalog.migrate import merge_history
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[
                {'source':'fixture','url':'https://example.test/a.apk'}]}]}
        registry={'fixture':{'label':'Fixture'}}
        history=[{'route':'download/android/1-20/1-20-0/index.html','raw_version':'1.20.0',
                  'channel':'release','sha256':'a'*64,'channels':[
                      {'source':'Fixture','href':'https://example.test/a.apk','count_key':'0123456789abcdef',
                       'ancestors':['Fixture'],'label':'下载'}]},
                 {'route':'download/android/1-19/old-route/index.html','raw_version':'1.19.1',
                  'channel':'unknown','sha256':'b'*64,'channels':[]}]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            merged,receipt=merge_history(prepare_platform('android',source,data),history,registry)
            self.assertFalse(receipt['unresolved'])
            expected=old_records('android',merged,data,registry)
            with RecordSpool(root/'spool.sqlite') as spool:
                result=compile_platform_records('android',data,spool,registry=registry,history=iter(history))
                self.assertEqual(dict(spool.iter_items('platform:android')),expected)
                self.assertEqual(result['migration'],receipt)

    def test_directory_observation_and_release_list_have_identical_owners(self):
        from minecraft.catalog.compile_records import compile_platform_records
        url='https://pan.quark.cn/s/fixture'
        registry={'fixture':{'label':'Fixture'},'spectro':{'label':'星月'}}
        source={'device':'android','directories':[{'branch':'1.20','release':'1.20.0',
            'type':'APK(原版)','offers':[{'source':'spectro','provider':'夸克网盘','url':url,
                'note':'原版','scope':'directory','kind':'share'}]}],
            'versions':[{'v':'1.20.0','device':'android','channel':'release','meta':{},
                         'offers':[{'source':'fixture','url':'https://example.test/a'}]},
                        {'v':'1.20.10','device':'android','channel':'release','meta':{},'offers':[]}]}
        metadata={'entries':{url:{'tree_complete':True,'listing_complete':True,'network_success':True,
            'pending_folder_ids':[],'descendant_files':[
                {'object_id':'folder','parent_id':'0','type':'folder','name':'Release','relative_path':'Release'},
                {'object_id':'file','parent_id':'folder','type':'file','name':'Minecraft 1.20.10 armv8.apk',
                 'relative_path':'Release/Minecraft 1.20.10 armv8.apk'}]}}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            (data/'download_file_metadata.json').write_text(json.dumps(metadata))
            expected=old_records('android',source,data,registry)
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry=registry)
                self.assertEqual(dict(spool.iter_items('platform:android')),expected)

    def test_verified_mirror_matches_source_binding_after_literal_attachment(self):
        from minecraft.catalog.compile_records import compile_platform_records
        registry={'mcarc':{'label':'MCARC'},'wolfe':{'label':'Wolfe'}}
        source={'device':'android','versions':[
            {'v':'1.20.0.01','device':'android','channel':'release',
             'meta':{'mcarc':{'raw':'1.20.0'}},'offers':[
                 {'source':'mcarc','url':'https://example.test/a.apk','arch':'arm64-v8a',
                  'scope':'file','source_identity':{'raw_version':'1.20.0'}}]},
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[]}]}
        mirror={'source_id':'fixture','owner_version':'1.20.0.01','raw_version':'1.20.0',
                'direct_url':'https://pan.cdn.ad/f/fixture','share_url':'https://pan.cdn.ad/s/fixture',
                'arch':'arm64-v8a','sha256':'a'*64,'size':123,
                'source_binding':{'platform':'android','source':'mcarc','raw_version':'1.20.0',
                                  'arch':'arm64-v8a','urls':['https://example.test/a.apk']}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            (data/'wolfe_mirrors.json').write_text(json.dumps({'verified_count':1,'items':[mirror]}))
            expected=old_records('android',source,data,registry)
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry=registry)
                self.assertEqual(dict(spool.iter_items('platform:android')),expected)

    def test_wiki_and_source_metadata_are_compiled_before_raw_attachments(self):
        from minecraft.catalog.compile_records import compile_platform_records
        registry={'fixture':{'label':'Fixture'}}
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{},
             'offers':[{'source':'fixture','url':'https://example.test/a'}]},
            {'v':'1.20.10.21','device':'android','channel':'beta',
             'meta':{'merged_builds':['1.20.10.22']},'offers':[]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            (data/'wiki_dev.json').write_text(json.dumps({'builds':{
                '1.20.10.21':{},'1.20.10.22':{},'1.20.10.23':{'parent':'1.20','page':'基岩版1.20.10.23'}}}))
            snapshot={'catalogs':{'mcbe':{'__source':'fixed','data':{'versions':[
                {'version':'1.20.10.23','archs':['arm64-v8a']}]}}},
                'details':{'mcbe|1.20.10.23|arm64-v8a':{'request_url':'https://example.test/request',
                    'response':{'__source':'fixed','__cached':True,'data':{'data':{'downloads':[
                        {'url':'https://example.test/extra','type':'file','name':'x'}]}}}}}}
            (data/'mcdwei.json').write_text(json.dumps(snapshot))
            expected=old_records('android',source,data,registry)
            with RecordSpool(root/'spool.sqlite') as spool:
                result=compile_platform_records('android',data,spool,registry=registry)
                self.assertEqual(dict(spool.iter_items('platform:android')),expected)
                self.assertEqual(result['versions'],3)

    def test_records_match_old_compiler_without_whole_platform_reader(self):
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.adapters import prepare_platform
        from minecraft.catalog.compile import compile_document
        from minecraft.catalog.delivery import attach_options,load_policy
        from minecraft.catalog.facts import attach_facts
        from minecraft.catalog.metadata_controls import attach_metadata_controls
        from minecraft.catalog.presentation import plan_version
        from minecraft.catalog.targets import resolve_targets
        from minecraft.catalog.views import attach_views
        registry={'mcarc':{'label':'MCARC'},'fixture':{'label':'Fixture'}}
        source={'device':'android','unknown_legal':{'preserved':True},'versions':[
            {'v':'1.20.0.01','device':'android','channel':'release',
             'meta':{'mcarc':{'raw':'1.20.0'}},'offers':[
                 {'source':'mcarc','url':'https://example.test/a.apk?x=1&x=2',
                  'kind':'direct','scope':'file','source_identity':{'raw_version':'1.20.0'}}]},
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[
                {'source':'fixture','url':'https://example.test/b.apk','kind':'direct'}]},
            {'v':'1.19.0','device':'android','channel':'unknown','meta':{},'offers':[]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            prepared=prepare_platform('android',source,data)
            prepared['versions']=[resolve_targets(row,{},in_place=True) for row in prepared['versions']]
            attach_options(prepared,load_policy(),in_place=True)
            attach_facts(prepared,{},in_place=True)
            old=compile_document(prepared,registry,in_place=True)
            for row in old['versions']:
                attach_metadata_controls(row,{},in_place=True)
                row['presentation']=plan_version(row,old['source_registry'])
            attach_views(old,data)
            with RecordSpool(root/'spool.sqlite') as spool:
                receipt=compile_platform_records('android',data,spool,registry=registry)
                actual={key:value for key,value in spool.iter_items('platform:android')}
                expected={row['version_id']:row for row in old['versions']}
                self.assertEqual(actual,expected)
                self.assertEqual(receipt['versions'],len(expected))
                self.assertEqual(spool.get('platform-meta','android')['unknown_legal'],{'preserved':True})
            self.assertEqual(json.loads((data/'android.json').read_text()),source)


if __name__=='__main__':unittest.main()
