"""Disk-sorted display references retain stable Python ordering semantics."""
from pathlib import Path
import tempfile
import unittest

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.spool import RecordSpool


class OrderedProjectionTests(unittest.TestCase):
    def test_major_contract_order_keeps_canonical_order_separate_from_ui_sort(self):
        from minecraft.catalog.contract_records import prepare_contracts
        from minecraft.catalog.contracts import compile_contracts
        from minecraft.catalog.compile_records import compile_platform_records
        import json
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            registry={'fixture':{'label':'Fixture'}}
            source={'device':'android','versions':[
                {'v':v,'device':'android','channel':'release','meta':{},'offers':[
                    {'source':'fixture','url':'https://example.test/'+v+'.apk'}]}
                for v in ('1.20.0','1.20.1','1.20.2','1.20.3')]}
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry=registry)
                rows=[v for _,v in spool.iter_items('platform:android')]
                expected=compile_contracts({'android':{'device':'android','versions':rows,
                    'source_registry':registry}}, {})
                prepare_contracts(('android',),spool,index={},declared=registry)
                route='mc/download/android/1-20/index.html'
                self.assertEqual(spool.get('contract-routes',route),
                                 expected['render-contract.json']['routes'][route])
                ordered=[owner for owner, in spool.connection.execute(
                    'SELECT owner FROM display_listing WHERE platform=? ORDER BY position',('android',))]
                self.assertNotEqual(ordered,[v['version_id'] for v in rows])

    def test_latest_without_matching_package_keeps_evidence_only_projection(self):
        from minecraft.catalog.contract_records import prepare_contracts
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.contracts import compile_contracts
        import json
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps({'device':'android','versions':[]}))
            index={'devices':{'android':{'release':{'name':'1.20.0','keys':['1.20.0'],
                'channel':'release','scope':'platform_exact','url':'https://example.test/wiki','date':'2026-01-01'}}}}
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                expected=compile_contracts({'android':{'device':'android','versions':[],'source_registry':{}}},
                                          {'latest_releases.json':index})
                prepare_contracts(('android',),spool,index=index,declared={})
                actual=spool.get('latest-projections','android')
                self.assertEqual(actual,expected['latest-projections.json']['android'])
                self.assertNotIn('version_id',actual['release'])
                self.assertEqual(actual['release']['offers'],[])

    def test_latest_and_route_contracts_match_legacy_compiler(self):
        from minecraft.catalog.projections import prepare_contracts
        from minecraft.catalog.contracts import compile_contracts
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.spool import RecordSpool
        from minecraft.catalog.delivery import load_policy
        import json
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            source={'device':'android','versions':[{'v':'1.20.0','device':'android','channel':'release',
                'meta':{},'offers':[{'source':'fixture','url':'https://example.test/a.apk'}]}]}
            index={'devices':{'android':{'release':{'name':'1.20.0','keys':['1.20.0'],
                'channel':'release','scope':'platform_exact','url':'https://example.test/wiki','date':'2026-01-01'}}}}
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'spool.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={'fixture':{'label':'Fixture'}})
                rows=[v for _,v in spool.iter_items('platform:android')]
                expected=compile_contracts({'android':{'device':'android','versions':rows,
                    'source_registry':{'fixture':{'label':'Fixture'}}}}, {'latest_releases.json':index})
                result=prepare_contracts(('android',),spool,index=index,declared={'fixture':{'label':'Fixture'}})
                self.assertEqual(spool.get('latest-projections','android'),expected['latest-projections.json']['android'])
                self.assertEqual(dict(spool.iter_items('contract-controls')),expected['render-contract.json']['controls'])
                self.assertEqual(dict(spool.iter_items('contract-routes')),expected['render-contract.json']['routes'])
                self.assertEqual(dict(spool.iter_items('search-projections')),expected['search-projections.json']['routes'])
                self.assertTrue(result['success'])

    def test_listing_order_matches_legacy_with_display_names_and_stable_ties(self):
        from minecraft.catalog.projections import prepare_listings
        from minecraft.pages import presentation_sorted,presentation_majors
        from minecraft.model import page_sorted
        for platform,rows in (
            ('android',[{'v':'1.20.0','released':'2024-01-01'},
                        {'v':'1.20.00','released':'2024-01-01'},
                        {'v':'0.15.0.a4'},{'v':'0.15.0.b1'},
                        {'v':'26.66.1','meta':{'display_name':'26.66'}},
                        {'v':'1.19.80','meta':{'display_name':'1.20.0'}}]),
            ('stardew',[{'v':'1.34','meta':{'idx':2}},{'v':'1.331','meta':{'idx':0}},
                        {'v':'1.321','meta':{'idx':1}}])):
            with self.subTest(platform=platform),tempfile.TemporaryDirectory() as folder:
                document=compile_document({'device':platform,'versions':[
                    {**row,'device':platform,'channel':'release','offers':[]} for row in rows]}, {})
                for row in document['versions']:row['presentation']=plan_version(row,{})
                expected=presentation_majors(platform,presentation_sorted(platform,page_sorted(platform,document['versions'])))
                with RecordSpool(Path(folder)/'spool.sqlite') as spool:
                    for row in document['versions']:spool.put('platform:'+platform,row['version_id'],row)
                    actual=prepare_listings(platform,spool)
                    self.assertEqual([m['id'] for m in actual['majors']],list(expected))
                    for major,items in expected.items():
                        cursor=spool.connection.execute('SELECT owner FROM display_listing WHERE platform=? AND major=? ORDER BY position',
                                                         (platform,major))
                        self.assertEqual([owner for owner, in cursor],[v['version_id'] for v in items])
                    self.assertEqual(actual['display_count'],len(rows))


if __name__=='__main__':unittest.main()
