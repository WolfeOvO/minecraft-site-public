import hashlib
import importlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from catalog_release_fixture import fixture


class BundleTransactionTests(unittest.TestCase):
    def test_bundle_records_exact_producer_without_changing_verified_files(self):
        module = importlib.import_module('cloud.bundle_transaction')
        with tempfile.TemporaryDirectory() as directory:
            root,original=fixture(directory);build=root/'build';site=build/'full/projected/mc'
            result = module.seal(root, 'c'*40, '456', {'assets_sha256':'d'*64})
            self.assertEqual(result['commit'],'c'*40)
            self.assertEqual(result['derived_from'],original)
            self.assertEqual(result['files'],1)
            self.assertEqual(result['source_state_sha256'],original['source_state_sha256'])
            manifest=json.loads((build/'manifest.json').read_text())
            self.assertEqual(set(manifest['files_sha256']),{'index.html'})
            self.assertEqual(result['catalog_revision'],original['catalog_revision'])
            from cloud.catalog_contract import require_transaction
            self.assertEqual(require_transaction(build),result)
            verification=json.loads((build/'verification.json').read_text())
            self.assertNotIn('page_tags',verification)
            with tarfile.open(build/'live.tar.gz') as tar:
                source = tar.extractfile('index.html')
                assert source is not None
                self.assertEqual(source.read(),b'real')

    def test_changed_output_cannot_reuse_the_original_audits(self):
        module=importlib.import_module('cloud.bundle_transaction')
        with tempfile.TemporaryDirectory() as directory:
            root,original=fixture(directory)
            (root/'build/full/projected/mc/index.html').write_bytes(b'not the audited output')
            with self.assertRaises(ValueError):module.seal(root,'c'*40,'456',{})
            self.assertEqual(json.loads((root/'build/transaction.json').read_text()),original)


if __name__ == '__main__':unittest.main()
