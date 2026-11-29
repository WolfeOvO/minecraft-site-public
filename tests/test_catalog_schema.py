"""Canonical catalog validation rejects content that merely looks well-formed."""
from copy import deepcopy
import importlib
import unittest

from minecraft.catalog.compile import compile_document,revision_for


def fixture():
    return compile_document({'device':'android','versions':[{'v':'26.60','device':'android','channel':'release',
        'offers':[{'source':'known','url':'https://example.test/app.apk','arch':'arm64-v8a','scope':'file'}]}]},
        {'known':{'label':'Known'}})


class CatalogSchemaTests(unittest.TestCase):
    def test_schema_and_reference_validation_accept_compiler_output(self):
        api=importlib.import_module('minecraft.catalog.validate')
        api.validate_document(fixture())

    def test_schema_rejects_duplicate_identity_cross_owner_and_unregistered_source(self):
        api=importlib.import_module('minecraft.catalog.validate')
        for fault in ('duplicate','owner','source','revision','visible-invalid','missing-proof'):
            with self.subTest(fault=fault):
                document=fixture();offer=document['versions'][0]['offers'][0]
                if fault=='duplicate':document['versions'].append(deepcopy(document['versions'][0]))
                if fault=='owner':offer['version_id']='version:'+'f'*64
                if fault=='source':offer['source_id']='unregistered'
                if fault=='revision':document['revision']='f'*64
                if fault=='visible-invalid':offer['url']='not-a-url'
                if fault=='missing-proof':offer['evidence_refs']=[]
                if fault!='revision':document['revision']=revision_for(document)
                with self.assertRaises(ValueError):api.validate_document(document)

    def test_mutating_offer_url_requires_new_revision_and_retains_identity(self):
        document=fixture();ident=document['versions'][0]['offers'][0]['offer_id']
        old=document['revision'];document['versions'][0]['offers'][0]['url']='https://example.test/moved.apk'
        self.assertNotEqual(old,revision_for(document))
        self.assertEqual(document['versions'][0]['offers'][0]['offer_id'],ident)

    def test_presentation_cannot_invent_href_or_claim_some_other_offer(self):
        from minecraft.catalog.presentation import plan_version
        api=importlib.import_module('minecraft.catalog.validate')
        for fault in ('href','count','owner','unaccounted'):
            with self.subTest(fault=fault):
                document=fixture();version=document['versions'][0]
                version['presentation']=plan_version(version,document['source_registry'])
                row=version['presentation']['entries'][0]
                if fault=='href':row['href']='https://example.test/unowned.apk'
                if fault=='count':row['count_key']='0'*16
                if fault=='owner':row['offer_ids']=['offer:'+'f'*64]
                if fault=='unaccounted':version['presentation']['entries']=[]
                document['revision']=revision_for(document)
                with self.assertRaises(ValueError):api.validate_document(document)


if __name__=='__main__':unittest.main()
