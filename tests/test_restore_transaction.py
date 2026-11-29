import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from catalog_release_fixture import fixture as catalog_fixture

ROOT = Path(__file__).resolve().parents[1]


class RestoreTransactionTests(unittest.TestCase):
    def api(self):
        path = ROOT / 'cloud/restore_transaction.py'
        self.assertTrue(path.exists(), 'producer-bound artifact restore missing')
        spec = importlib.util.spec_from_file_location('restore_test', path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def fixture(self, folder):
        root,tx = catalog_fixture(folder)
        import shutil
        shutil.rmtree(root/'build/full')
        producer = {'id': 123, 'head_sha': 'a'*40, 'conclusion': 'success'}
        return root, producer

    def test_exact_producer_artifact_unpacks_and_rejects_changed_state(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root, producer = self.fixture(folder)
            result = api.restore(root, producer)
            self.assertEqual(result['commit'], 'a'*40)
            self.assertEqual((root/'build/full/projected/mc/index.html').read_bytes(), b'real')
        with tempfile.TemporaryDirectory() as folder:
            root, producer = self.fixture(folder)
            (root/'build/source-state.tar.gz').write_bytes(b'tampered')
            with self.assertRaises(ValueError):api.restore(root, producer)

    def test_wrong_producer_commit_is_rejected_before_unpack(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root, producer = self.fixture(folder)
            producer['head_sha'] = 'b'*40
            with self.assertRaises(ValueError):api.restore(root, producer)
            self.assertFalse((root/'build/full').exists())


if __name__ == '__main__':unittest.main()
