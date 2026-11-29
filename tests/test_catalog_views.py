"""Compiled release grouping must not become a second source-data join."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.views import attach_views,CompiledReleaseView


class CatalogViewTests(unittest.TestCase):
    def test_compilation_never_embeds_other_compiled_views_recursively(self):
        doc=compile_document({'device':'android','versions':[
            {'v':'1.0','device':'android','channel':'release','offers':[]},
            {'v':'1.0.1','device':'android','channel':'release','offers':[]}]}, {})
        for v in doc['versions']:v['presentation']=plan_version(v,{})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'release_relations.json').write_text(json.dumps({'groups':[{
                'id':'release','platform':'android','status':'verified_same_release',
                'members':['1.0','1.0.1'],'representative':'1.0','display_name':'1.0','evidence':[{'type':'fixture'}]}]}))
            attach_views(doc,root)
        detail=CompiledReleaseView('android',doc['versions']).detail(doc['versions'][0])
        for member in detail['meta']['release_members']:
            self.assertNotIn('catalog_view',member)
            self.assertNotIn('release_members',member.get('meta',{}))

    def test_unrelated_raw_versions_are_not_merged_and_view_is_detached(self):
        doc=compile_document({'device':'android','versions':[
            {'v':'1.0','device':'android','channel':'release','offers':[{'source':'alpha','url':'https://example.test/a.apk'}]},
            {'v':'1.0.1','device':'android','channel':'release','offers':[{'source':'alpha','url':'https://example.test/b.apk'}]}]},
            {'alpha':{'label':'Alpha'}})
        for v in doc['versions']:v['presentation']=plan_version(v,doc['source_registry'])
        with tempfile.TemporaryDirectory() as folder:
            attach_views(doc,Path(folder))
        frozen=deepcopy(doc)
        view=CompiledReleaseView('android',doc['versions'])
        self.assertEqual(len(view.listings(doc['versions'])),2)
        self.assertEqual(doc,frozen)

    def test_explicit_member_ids_drive_release_union_without_reassigning_offer_ids(self):
        doc=compile_document({'device':'android','versions':[
            {'v':'1.0','device':'android','channel':'release','offers':[{'source':'alpha','url':'https://example.test/a.apk'}]},
            {'v':'1.0.1','device':'android','channel':'release','offers':[{'source':'alpha','url':'https://example.test/b.apk'}]}]},
            {'alpha':{'label':'Alpha'}})
        for v in doc['versions']:v['presentation']=plan_version(v,doc['source_registry'])
        ids=[v['version_id'] for v in doc['versions']]
        for v in doc['versions']:
            v['catalog_view']={'member_ids':ids,'meta':{'display_name':'1.0'},'released':'',
                               'group_id':'verified:1.0','representative':'1.0'}
        expected={o['offer_id'] for v in doc['versions'] for o in v['offers']}
        result=CompiledReleaseView('android',doc['versions']).listings(doc['versions'])
        self.assertEqual(len(result),1)
        self.assertEqual({o['offer_id'] for o in result[0]['offers']},expected)
        self.assertEqual(len(result[0]['presentation']['entries']),2)

    def test_compiled_view_uses_frozen_presentation_without_rejoining_raw_records(self):
        doc=compile_document({'device':'android','versions':[
            {'v':'1.0','device':'android','offers':[{'source':'alpha','url':'https://example.test/a.apk'}]}]},
            {'alpha':{'label':'Alpha'}})
        version=doc['versions'][0];version['presentation']=plan_version(version,doc['source_registry'])
        sealed=deepcopy(version['presentation'])
        version['catalog_view']={'member_ids':[version['version_id']],'meta':{},'released':'',
            'group_id':'verified:1.0','representative':'1.0','presentation':sealed}
        version['presentation']['entries']=[]
        result=CompiledReleaseView('android',doc['versions']).detail(version)
        self.assertEqual(result['presentation']['entries'],sealed['entries'])


if __name__=='__main__':unittest.main()
