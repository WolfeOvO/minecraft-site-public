"""One-time history import must preserve distinct source facts, not HTML."""
from copy import deepcopy
import importlib
import unittest


class LegacyCatalogMigrationTests(unittest.TestCase):
    def test_same_target_in_distinct_source_package_tabs_has_explicit_data_owners(self):
        api=importlib.import_module('minecraft.catalog.migrate')
        doc={'device':'android','versions':[{'v':'1.0','device':'android','channel':'release','offers':[
            {'source':'alpha','url':'https://example.test/shared.apk','arch':'arm64-v8a'}]}]}
        page={'route':'download/android/1-0/1-0/index.html','sha256':'a'*64,'channels':[
            {'source':'Alpha','href':'https://example.test/shared.apk','count_key':'1'*16,
             'ancestors':['Alpha','1.0','ARMv8'],'label':'1.0 0'},
            {'source':'Alpha','href':'https://example.test/shared.apk','count_key':'1'*16,
             'ancestors':['Alpha','1.0.1','ARMv8'],'label':'1.0.1 0'}]}
        result,report=api.merge_history(doc,[page],{'alpha':{'label':'Alpha'}})
        self.assertEqual(report['unresolved'],[])
        self.assertEqual({tuple(o['legacy_presentation']['ancestors']) for o in result['versions'][0]['offers']},
                         {('Alpha','1.0','ARMv8'),('Alpha','1.0.1','ARMv8')})
        self.assertEqual(api.merge_history(result,[page],{'alpha':{'label':'Alpha'}})[0],result)

    def test_old_a_b_new_a_c_becomes_data_union_without_losing_count_key(self):
        api=importlib.import_module('minecraft.catalog.migrate')
        document={'device':'java','versions':[{'v':'1.0','device':'java','channel':'release',
            'offers':[{'source':'alpha','url':'https://example.test/a.jar'},
                      {'source':'alpha','url':'https://example.test/c.jar'}]}]}
        history={'route':'download/java/1-0/1-0/index.html','title':'1.0 正式版',
            'sha256':'a'*64,'channels':[
                {'source':'Alpha','href':'https://example.test/a.jar','ancestors':['Alpha'],'label':'下载 0','count_key':'0'*16},
                {'source':'Alpha','href':'https://example.test/b.jar','ancestors':['Alpha'],'label':'下载 3','count_key':'1'*16}]}
        frozen=deepcopy(document)
        result,receipt=api.merge_history(document,[history],{'alpha':{'label':'Alpha'}})
        self.assertEqual(document,frozen)
        offers=result['versions'][0]['offers']
        self.assertEqual({o['url'] for o in offers},{'https://example.test/a.jar','https://example.test/b.jar','https://example.test/c.jar'})
        b=next(o for o in offers if o['url'].endswith('/b.jar'))
        self.assertEqual(b['count_key'],'1'*16)
        self.assertEqual(b['evidence_level'],'legacy_publication_only')
        self.assertEqual(receipt['unresolved'],[])
        self.assertEqual(api.merge_history(result,[history],{'alpha':{'label':'Alpha'}})[0],result)

    def test_foreign_source_and_directory_are_not_merged_as_same_package(self):
        api=importlib.import_module('minecraft.catalog.migrate')
        doc={'device':'ios','versions':[{'v':'26.60','device':'ios','channel':'release','offers':[]}]}
        history={'route':'download/ios/26-x/26-60/index.html','title':'26.60 正式版','sha256':'b'*64,
            'channels':[{'source':'Alpha','href':'https://example.test/share','ancestors':['Alpha','全版本目录','夸克网盘'],
                'label':'下载 0','count_key':'2'*16},
                {'source':'Beta','href':'https://example.test/share','ancestors':['Beta','ARM64'],
                'label':'下载 0','count_key':'3'*16}]}
        result,_=api.merge_history(doc,[history],{'alpha':{'label':'Alpha'},'beta':{'label':'Beta'}})
        self.assertEqual(len(result['versions'][0]['offers']),2)
        a=next(o for o in result['versions'][0]['offers'] if o['source']=='alpha')
        self.assertEqual(a['scope'],'directory')
        self.assertEqual(a.get('arch',''),'')


if __name__=='__main__':unittest.main()
