"""Every declared control has exact permitted routes and literal DOM identity."""
import unittest
from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version


class CatalogLocationTests(unittest.TestCase):
    def test_platform_leaf_and_latest_share_same_compiled_controls(self):
        from minecraft.catalog.contracts import compile_contracts
        doc=compile_document({'device':'ios','versions':[{'v':'1.0','channel':'release','offers':[
            {'source':'known','url':'https://example.test/a.ipa'}]}]}, {'known':{'label':'Known'}})
        for v in doc['versions']:v['presentation']=plan_version(v,doc['source_registry'])
        payloads={'ancillary-catalog.json':{'controls':[]},'latest_releases.json':{'devices':{'ios':{
            'release':{'name':'1.0','keys':['1.0'],'channel':'release','date':'2026-01-01','scope':'platform_exact','url':'https://example.test/wiki'}}}}}
        result=compile_contracts({'ios':doc},payloads)
        routes=result['render-contract.json']['routes']
        self.assertEqual(routes['mc/download/ios/1-0/1-0/index.html'],routes['mc/ios/index.html'])
        self.assertEqual(result['latest-projections.json']['ios']['release']['v'],'1.0')

    def test_server_control_cannot_be_credited_on_another_core_route(self):
        from minecraft.catalog.contracts import ancillary_location
        row={'namespace':'server.json','owner':['paper','1.0','release']}
        self.assertEqual(ancillary_location(row),'mc/server/paper/index.html')

    def test_identity_without_route_binding_is_not_an_accepted_download(self):
        from minecraft.catalog.acceptance import audit_owned_controls
        from minecraft.catalog.render import render_control
        row={'presentation_id':'p','source_id':'known','offer_ids':['o'],'href':'https://example.test/a.jar',
             'count_key':'1'*16,'label':'a','path':['Known'],'counted':True}
        text=render_control(row)
        self.assertTrue(audit_owned_controls(text,[row])['success'])
        self.assertFalse(audit_owned_controls(text.replace('a.jar','other.jar'),[row])['success'])

    def test_wiki_only_leaf_still_owns_its_visible_metadata_references(self):
        from minecraft.catalog.contracts import compile_contracts
        from minecraft.catalog.metadata_controls import attach_metadata_controls
        doc=compile_document({'device':'ios','versions':[{'v':'1.0','channel':'release','offers':[],
            'meta':{'wiki_only':True,'mcdwei':{'records':[{'version':'1.0','details':{'arm64':{
                'downloads':[{'url':'https://example.test/a.ipa','name':'one','type':'file'}]}}}]}}}]}, {})
        doc['versions']=[attach_metadata_controls(doc['versions'][0],{})]
        for row in doc['versions']:row['presentation']=plan_version(row,{})
        result=compile_contracts({'ios':doc},{'ancillary-catalog.json':{'controls':[]}})
        route='mc/download/ios/1-0/1-0/index.html'
        self.assertEqual(len(result['render-contract.json']['routes'][route]),1)


if __name__=='__main__':unittest.main()
