"""The source compiler seals data before rendering, not during page loading."""
from pathlib import Path
from copy import deepcopy
import importlib
import json
import tempfile
import unittest


class CatalogPipelineTests(unittest.TestCase):
    def test_compile_snapshot_materializes_history_and_presentation(self):
        api=importlib.import_module('minecraft.catalog.pipeline')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'source';data.mkdir();dest=root/'catalog'
            doc={'device':'ios','versions':[{'v':'26.60','device':'ios','channel':'release','meta':{},
                'offers':[{'source':'known','url':'https://example.test/a.ipa'}]}]}
            (data/'ios.json').write_text(json.dumps(doc))
            report=api.compile_snapshot(data,dest,{'known':{'label':'Known'}},platforms=('ios',))
            self.assertTrue(report['success'])
            from minecraft.catalog.store import CatalogStore
            current=CatalogStore(dest).platform('ios')
            self.assertEqual(current['catalog_kind'],'canonical-downloads')
            version=current['versions'][0]
            self.assertEqual(len(version['presentation']['entries']),1)
            self.assertEqual(version['presentation']['entries'][0]['href'],'https://example.test/a.ipa')
            self.assertEqual(json.loads((data/'ios.json').read_text()),doc)

    def test_catalog_summary_counts_come_from_compiled_views_not_stale_input(self):
        from minecraft.catalog.pipeline import compile_summary
        document={'device':'ios','versions':[{'v':'1.0','version_id':'a','offers':[]},
                   {'v':'2.0','version_id':'b','offers':[]}]}
        result=compile_summary({'devices':{'ios':{'count':999}}},{'ios':document})
        self.assertEqual(result['devices']['ios']['count'],2)
        self.assertEqual(result['devices']['ios']['display_count'],2)

    def test_editorial_is_sealed_by_literal_route_before_source_rendering(self):
        api=importlib.import_module('minecraft.catalog.pipeline')
        prose={'schema_version':1,'nodes':[{'tag':'p','attrs':{},'children':['保留历史正文']} ]}
        route='download/ios/26-x/26-60/index.html'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'ios.json').write_text(json.dumps({'device':'ios','versions':[{'v':'26.60','device':'ios',
                 'channel':'release','offers':[{'source':'known','url':'https://example.test/a.ipa'}]}]}))
            api.compile_snapshot(data,root/'out',{'known':{'label':'Known'}},platforms=('ios',),
                                 editorial={route:prose})
            from minecraft.catalog.store import CatalogStore
            version=CatalogStore(root/'out').platform('ios')['versions'][0]
            self.assertEqual(version['catalog_editorial'],prose)


if __name__=='__main__':unittest.main()
