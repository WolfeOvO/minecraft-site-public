"""Large directory facts must be referenced once, not multiplied per offer."""
import unittest
from minecraft.catalog.facts import attach_facts


class CatalogFactsTests(unittest.TestCase):
    def test_shared_directory_lists_are_references_to_explicit_snapshot_payload(self):
        files=[{'name':'Minecraft 1.0.apk','size':1234}]
        source={'device':'android','versions':[{'v':'1.0','offers':[
            {'source':'alpha','url':'https://example.test/share','scope':'directory'},
            {'source':'beta','url':'https://example.test/share','scope':'directory'}]}]}
        metadata={'entries':{'https://example.test/share':{'item':{'type':'folder','name':'Archive'},
                                                        'files':files,'local_evidence':True}}}
        result=attach_facts(source,metadata)
        for offer in result['versions'][0]['offers']:
            self.assertEqual(offer['catalog_file_facts']['files_ref'],
                             {'payload':'download_file_metadata.json','url':'https://example.test/share'})
            self.assertNotIn('files',offer['catalog_file_facts'])
        self.assertEqual(metadata['entries']['https://example.test/share']['files'],files)


if __name__=='__main__':unittest.main()
