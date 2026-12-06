"""File-info links are frozen alongside downloads, never guessed in a renderer."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.views import attach_views


class CatalogDetailReferenceTests(unittest.TestCase):
    def test_mojang_raw_id_is_not_a_minebbs_resource_identity(self):
        from minecraft.catalog.metadata_controls import compile_detail_reference
        version=compile_document({'device':'java','versions':[{'v':'1.14 Pre-Release 1','meta':{
            'id':'1.14 Pre-Release 1','manifest':'https://piston-meta.mojang.com/v1/packages/hash/release.json'},
            'offers':[{'source':'mojang','url':'https://example.test/client.jar'}]}]},
            {'mojang':{'label':'Mojang'}})['versions'][0]
        result=compile_detail_reference(version)
        assert result is not None
        self.assertEqual(result['href'],version['meta']['manifest'])

    def test_major_file_info_download_is_compiled_and_route_bound(self):
        from minecraft.catalog.contracts import compile_contracts
        from minecraft.catalog.acceptance import audit_owned_controls,undeclared_downloads
        from minecraft.cards import fileinfo
        from minecraft.ore.render import _markdown
        source={'device':'ios','versions':[{'v':'1.0','channel':'release','offers':[
            {'source':'known','url':'https://example.test/a.ipa','kind':'direct'}]}]}
        doc=compile_document(source,{'known':{'label':'Known'}})
        for v in doc['versions']:v['presentation']=plan_version(v,doc['source_registry'])
        with tempfile.TemporaryDirectory() as folder:attach_views(doc,Path(folder))
        contract=compile_contracts({'ios':doc},{'ancillary-catalog.json':{'controls':[]}})['render-contract.json']
        version=doc['versions'][0]
        with patch('minecraft.mcappx_entry.present_offers',side_effect=AssertionError('render must not derive targets')):
            text=fileinfo(version,version['offers'],None)
        html=_markdown().convert(text)
        route='mc/download/ios/1-0/index.html'
        expected=[contract['controls'][i]for i in contract['routes'][route]]
        self.assertTrue(audit_owned_controls(html,expected)['success'])
        self.assertFalse(undeclared_downloads(html))
        self.assertTrue(all(not r.get('counted',True)for r in expected))


if __name__=='__main__':unittest.main()
