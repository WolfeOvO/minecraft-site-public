"""Owned pipeline payloads can be transformed without copying unrelated trees."""
from copy import deepcopy
import unittest

from minecraft.catalog.ancillary import compile_payloads
from minecraft.catalog.compile import canonical, compile_document
from minecraft.catalog.delivery import load_policy
from minecraft.catalog.history import merge_fcl_history
from minecraft.catalog.route_aliases import compile_aliases


class OwnedPayloadTests(unittest.TestCase):
    def test_owned_fcl_merge_matches_default_and_leaves_default_input_unchanged(self):
        source={'mcdwei.json':{'fcl':{'versions':[{'name':'2.0',
            'github_url':'https://example.test/2','assets_files':[]}]}},
            'unrelated.json':{'deep':[{'text':'保留'}]}}
        history={'schema_version':1,'kind':'historical-fcl-releases','releases':[{
            'name':'1.0','github_url':'https://example.test/1','publication_sha256':'a'*64,
            'assets_files':[{'name':'old.apk','download_url':'https://example.test/old.apk'}]}]}
        original=deepcopy(source)
        expected=merge_fcl_history(source,history)
        self.assertEqual(source,original)
        owned=deepcopy(source);unrelated=owned['unrelated.json']
        actual=merge_fcl_history(owned,history,in_place=True)
        self.assertIs(actual,owned)
        self.assertIs(actual['unrelated.json'],unrelated)
        self.assertEqual(canonical(actual),canonical(expected))

    def test_owned_ancillary_compile_matches_default(self):
        source={'server.json':{'cores':{'paper':{'versions':[{'v':'1.0','offers':[
            {'source':'papermc','url':'https://example.test/a.jar'}]}]}}},
            'unrelated.json':{'deep':[{'text':'保留'}]}}
        registry={'papermc':{'label':'PaperMC'}};policy=load_policy()
        original=deepcopy(source)
        expected=compile_payloads(source,registry,policy)
        self.assertEqual(source,original)
        owned=deepcopy(source);unrelated=owned['unrelated.json']
        actual=compile_payloads(owned,registry,policy,in_place=True)
        self.assertIs(actual,owned)
        self.assertIs(actual['unrelated.json'],unrelated)
        self.assertEqual(canonical(actual),canonical(expected))

    def test_owned_alias_compile_matches_default_and_retains_route_binding(self):
        mapping={'schema_version':1,'routes':[{'platform':'ios',
            'route':'download/ios/26-x/26-60/index.html',
            'target':'download/ios/26-x/26-60-1/index.html',
            'publication_commit':'a'*40,'publication_sha256':'b'*64,'search_aliases':['26.60'],
            'compatibility':{'route':'download/ios/26-x/26-60/index.html','sha256':'b'*64,
                             'ids':[],'headings':[],'tabs':[]}}]}
        document=compile_document({'device':'ios','versions':[{'v':'26.60.1','offers':[]}]},{})
        source={'render-contract.json':{'routes':{
            'mc/download/ios/26-x/26-60-1/index.html':['control']}},
            'search-projections.json':{'routes':{}},'unrelated.json':{'deep':[{'text':'保留'}]}}
        original=deepcopy(source)
        expected=compile_aliases(mapping,{'ios':document},source)
        self.assertEqual(source,original)
        owned=deepcopy(source);unrelated=owned['unrelated.json']
        actual=compile_aliases(mapping,{'ios':document},owned,in_place=True)
        self.assertIs(actual,owned)
        self.assertIs(actual['unrelated.json'],unrelated)
        self.assertEqual(canonical(actual),canonical(expected))
        self.assertEqual(actual['render-contract.json']['routes'][
            'mc/download/ios/26-x/26-60/index.html'],['control'])


if __name__=='__main__':
    unittest.main()
