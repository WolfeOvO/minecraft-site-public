"""Publication is sealed only after every audit covers these exact bytes."""
from pathlib import Path
import json,tempfile,unittest
from catalog_release_fixture import fixture,write_json


class CatalogSealTests(unittest.TestCase):
    def test_seal_validation_borrows_platform_without_detaching_large_tree(self):
        from unittest.mock import patch
        from minecraft.catalog.store import CatalogStore
        from cloud.seal_catalog import seal
        original=CatalogStore.platform
        def borrowed(api,name,*,detached=True):
            self.assertFalse(detached,'sealer must not duplicate a complete platform')
            return original(api,name,detached=detached)
        with tempfile.TemporaryDirectory() as folder:
            root,_=fixture(folder)
            with patch.object(CatalogStore,'platform',borrowed):
                seal(root,root/'build/canonical',commit='d'*40,run_id='456',base='e'*40)

    def test_seal_binds_three_sites_catalog_and_exact_publication_base(self):
        from cloud.seal_catalog import seal
        from cloud.catalog_contract import require_transaction
        with tempfile.TemporaryDirectory() as folder:
            root,previous=fixture(folder)
            result=seal(root,root/'build/canonical',commit='d'*40,run_id='456',base='e'*40)
            self.assertEqual(result['contract_version'],2)
            self.assertEqual(result['catalog_revision'],previous['catalog_revision'])
            self.assertEqual(result['base_publication'],'e'*40)
            self.assertEqual(result['sites'],previous['sites'])
            self.assertEqual(require_transaction(root/'build'),result)

    def test_changed_tree_cannot_be_sealed_with_old_audit_receipts(self):
        from cloud.seal_catalog import seal
        with tempfile.TemporaryDirectory() as folder:
            root,previous=fixture(folder)
            (root/'build/full/projected/game/index.html').write_text('changed')
            with self.assertRaises(ValueError):
                seal(root,root/'build/canonical',commit='d'*40,run_id='456',base='e'*40)
            self.assertEqual(json.loads((root/'build/transaction.json').read_text()),previous)

    def test_missing_required_audit_leaves_old_transaction_untouched(self):
        from cloud.seal_catalog import seal
        with tempfile.TemporaryDirectory() as folder:
            root,previous=fixture(folder)
            (root/'build/compatibility-audit.json').unlink()
            with self.assertRaises((ValueError,FileNotFoundError)):
                seal(root,root/'build/canonical',commit='d'*40,run_id='456',base='e'*40)
            self.assertEqual(json.loads((root/'build/transaction.json').read_text()),previous)


if __name__=='__main__':unittest.main()
