"""The audit entrypoint must consume v2 through bounded interfaces."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
from minecraft.catalog.store import CatalogStore


class AuditEntrypointV2Tests(unittest.TestCase):
    def test_validation_summary_uses_v2_summary_and_verify_without_whole_reads(self):
        from cloud.audit_catalog import catalog_validation
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text(json.dumps({
                'platform_sources':{'fixture':{'label':'Fixture'}},'ancillary_sources':{}}))
            (data/'android.json').write_text(json.dumps({'device':'android','versions':[
                {'v':'1.20.0','device':'android','channel':'release','meta':{},
                 'offers':[{'source':'fixture','url':'https://example.test/a.apk'}]}]}))
            (data/'catalog.json').write_text(json.dumps({'devices':{'android':{'count':1}}}))
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            store=CatalogStore(root/'snapshot')
            with (patch.object(CatalogStore,'payload',side_effect=AssertionError('whole payload forbidden')),
                  patch.object(CatalogStore,'platform',side_effect=AssertionError('whole platform forbidden'))):
                summary=catalog_validation(store)
            self.assertTrue(summary['success'])
            self.assertEqual(summary['platforms']['android']['versions'],1)
            self.assertEqual(summary['platforms']['android']['offers'],1)
            self.assertGreater(summary['verified_parts'],0)


if __name__=='__main__':unittest.main()
