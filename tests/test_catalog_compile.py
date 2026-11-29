"""The canonical catalog is immutable, evidence-bound and not a page backup."""
from copy import deepcopy
import importlib
import unittest


class CatalogCompileTests(unittest.TestCase):
    def test_compile_keeps_source_identity_and_is_order_independent(self):
        api=importlib.import_module('minecraft.catalog.compile')
        original={'device':'android','versions':[{'v':'1.20.0.01','device':'android','channel':'release',
            'offers':[{'source':'alpha','provider':'123云盘','url':'https://example.test/a.apk',
                       'arch':'arm64-v8a','kind':'direct','scope':'file'},
                      {'source':'beta','provider':'123云盘','url':'https://example.test/a.apk',
                       'arch':'armeabi-v7a','kind':'direct','scope':'file'}]}]}
        frozen=deepcopy(original)
        registry={'alpha':{'label':'Alpha'},'beta':{'label':'Beta'}}
        result=api.compile_document(original,registry)
        self.assertEqual(original,frozen)
        self.assertEqual(result['versions'][0]['v'],'1.20.0.01')
        offers=result['versions'][0]['offers']
        self.assertEqual(len({o['offer_id'] for o in offers}),2)
        self.assertEqual({o['source'] for o in offers},{'alpha','beta'})
        shuffled=deepcopy(original);shuffled['versions'][0]['offers'].reverse()
        other=api.compile_document(shuffled,registry)
        self.assertEqual(result['revision'],other['revision'])
        self.assertEqual({o['offer_id'] for o in offers},
                         {o['offer_id'] for o in other['versions'][0]['offers']})

    def test_unregistered_source_and_invalid_url_cannot_become_download(self):
        api=importlib.import_module('minecraft.catalog.compile')
        document={'device':'java','versions':[{'v':'1.0','device':'java','channel':'release',
                    'offers':[{'source':'unknown','url':'https://example.test/client.jar'}]}]}
        with self.assertRaisesRegex(ValueError,'source'):
            api.compile_document(document,{})
        document['versions'][0]['offers'][0]['source']='known'
        document['versions'][0]['offers'][0]['url']='hhttps://example.test/client.jar'
        result=api.compile_document(document,{'known':{'label':'Known'}})
        offer=result['versions'][0]['offers'][0]
        self.assertEqual(offer['catalog_status'],'invalid')
        self.assertFalse(offer['catalog_visible'])

    def test_legacy_count_key_is_preserved_without_recomputing_from_target(self):
        api=importlib.import_module('minecraft.catalog.compile')
        document={'device':'java','versions':[{'v':'1.0','device':'java','channel':'release',
            'offers':[{'source':'known','url':'https://example.test/new.jar',
                       'count_key':'0123456789abcdef','count_url':'https://example.test/original.jar'}]}]}
        result=api.compile_document(document,{'known':{'label':'Known'}})
        self.assertEqual(result['versions'][0]['offers'][0]['count_key'],'0123456789abcdef')

    def test_recompiling_sealed_catalog_does_not_reassign_identity(self):
        api=importlib.import_module('minecraft.catalog.compile')
        original={'device':'java','versions':[{'v':'1.0','device':'java',
            'offers':[{'source':'known','url':'https://example.test/client.jar'}]}]}
        registry={'known':{'label':'Known'}}
        once=api.compile_document(original,registry)
        twice=api.compile_document(once,registry)
        self.assertEqual(once,twice)

    def test_supplied_observation_ids_preserve_multiple_delivery_variants(self):
        api=importlib.import_module('minecraft.catalog.compile')
        doc={'device':'android','versions':[{'v':'1.0','device':'android','offers':[
            {'source':'known','source_record_id':'upstream-1','url':'https://example.test/32.apk','arch':'armeabi-v7a'},
            {'source':'known','source_record_id':'upstream-1','url':'https://example.test/64.apk','arch':'arm64-v8a'}]}]}
        result=api.compile_document(doc,{'known':{'label':'Known'}})
        self.assertEqual(len(result['versions'][0]['offers']),2)


if __name__=='__main__':unittest.main()
