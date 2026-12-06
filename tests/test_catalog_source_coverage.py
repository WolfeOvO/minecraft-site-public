"""Source denominators retain failed, empty and historical-only source states."""
import unittest


class SourceCoverageTests(unittest.TestCase):
    def test_failed_empty_source_is_not_reported_as_verified_empty_success(self):
        from minecraft.catalog.acceptance import source_coverage
        from minecraft.catalog.compile import compile_document
        from minecraft.catalog.presentation import plan_version
        doc=compile_document({'device':'ios','versions':[{'v':'1.0','offers':[
            {'source':'known','url':'https://example.test/a.ipa'}]}]}, {'known':{'label':'Known'}})
        for version in doc['versions']:version['presentation']=plan_version(version,doc['source_registry'])
        payloads={'source-registry.json':{'platform_sources':{'known':{'label':'Known'}},
                    'ancillary_sources':{'failed':{'label':'Failed adapter'}}},
                  'catalog.json':{'sources':[{'key':'known','ok':False,'error':'stale snapshot'}]},
                  'server.json':{'sources':{'failed':{'ok':False,'error':'Upstream rejected request'}}},
                  'ancillary-catalog.json':{'controls':[]}}
        report=source_coverage({'ios':doc},payloads,{'known'},set())
        rows={row['source_id']:row for row in report['sources']}
        self.assertEqual(rows['known']['offers'],1)
        self.assertEqual(rows['known']['versions'],1)
        self.assertFalse(rows['known']['source_status'][0]['ok'])
        self.assertEqual(rows['failed']['offers'],0)
        self.assertFalse(rows['failed']['source_status'][0]['ok'])
        self.assertEqual(rows['failed']['validation'],'no_visible_records')
        self.assertTrue(report['success'])
        self.assertFalse(source_coverage({'ios':doc},payloads,set(),set())['success'])


if __name__=='__main__':unittest.main()
