"""A JSON presentation plan contains links and dimensions, never HTML fragments."""
from copy import deepcopy
import importlib
import unittest

from minecraft.catalog.compile import compile_document


class CatalogPresentationTests(unittest.TestCase):
    def test_access_requirements_and_file_facts_are_not_dropped_from_json_controls(self):
        from minecraft.catalog.facts import attach_facts
        from minecraft.catalog.presentation import plan_version
        from minecraft.catalog.render import render_downloads
        source={'device':'ios','versions':[{'v':'1.0','offers':[
            {'source':'alpha','url':'https://example.test/a.ipa','kind':'direct','scope':'file',
             'access':'donation_required','password':'abcd','source_metadata':{'name':'a.ipa','size':1234}}]}]}
        prepared=attach_facts(source,{})
        doc=compile_document(prepared,{'alpha':{'label':'Alpha'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        text=render_downloads(version)
        self.assertIn('1234',text)
        self.assertIn('a.ipa',text)
        self.assertIn('abcd',text)
        self.assertIn('捐赠',text)

    def test_each_eligible_offer_is_owned_once_in_source_local_dimensions(self):
        api=importlib.import_module('minecraft.catalog.presentation')
        original={'device':'android','versions':[{'v':'1.0','device':'android','offers':[
            {'source':'alpha','url':'https://example.test/a.apk','provider':'123云盘','arch':'arm64-v8a','scope':'file'},
            {'source':'beta','url':'https://example.test/a.apk','provider':'123云盘','arch':'armeabi-v7a','scope':'file'}]}]}
        doc=compile_document(original,{'alpha':{'label':'Alpha'},'beta':{'label':'Beta'}})
        frozen=deepcopy(doc)
        plan=api.plan_version(doc['versions'][0],doc['source_registry'])
        rows=plan['entries']
        self.assertEqual(doc,frozen)
        self.assertEqual(len(rows),2)
        self.assertEqual({x['source_id'] for x in rows},{'alpha','beta'})
        self.assertEqual({x['count_key'] for x in rows},{o['count_key'] for o in doc['versions'][0]['offers']})
        self.assertEqual({i for row in rows for i in row['offer_ids']},
                         {o['offer_id'] for o in doc['versions'][0]['offers']})

    def test_legacy_path_and_key_preserved_and_invalid_offer_accounted_not_rendered(self):
        api=importlib.import_module('minecraft.catalog.presentation')
        doc=compile_document({'device':'ios','versions':[{'v':'26.60','device':'ios','offers':[
            {'source':'known','url':'https://example.test/share','kind':'directory','scope':'directory',
             'count_key':'f'*16,'legacy_presentation':{'ancestors':['Known','全版本目录','夸克网盘'],'label':'26.60'}},
            {'source':'known','url':'hhttps://example.test/bad'}]}]}, {'known':{'label':'Known'}})
        plan=api.plan_version(doc['versions'][0],doc['source_registry'])
        self.assertEqual(plan['entries'][0]['path'],['Known','全版本目录','夸克网盘'])
        self.assertEqual(plan['entries'][0]['count_key'],'f'*16)
        self.assertEqual(len(plan['excluded']),1)
        self.assertEqual(plan['excluded'][0]['reason'],'invalid')


if __name__=='__main__':unittest.main()
