"""Validation receipts stay cheap, detached and bound to exact file bytes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from minecraft.catalog import store
from minecraft.catalog.compile import compile_document


class CatalogValidationReuseTests(unittest.TestCase):
    def test_manifest_validation_is_reused_but_changed_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store.write_snapshot(root, {})
            with patch.object(store, 'digest', wraps=store.digest) as digest:
                store.CatalogStore(root)
                store.CatalogStore(root)
                store.CatalogStore(root)
            self.assertEqual(digest.call_count, 1)
            path = root / 'manifest.json'
            path.write_bytes(path.read_bytes().replace(b'canonical', b'canonXcal'))
            with self.assertRaisesRegex(ValueError, 'not valid'):
                store.CatalogStore(root)

    def test_platform_eviction_does_not_repeat_semantic_validation(self):
        docs = {dev: compile_document({'device': dev, 'versions': [
            {'v': '1.0', 'offers': []}]}, {}) for dev in ('ios', 'android')}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store.write_snapshot(root, docs)
            store.clear_read_cache()
            with patch.object(store, 'validate_document', wraps=store.validate_document) as validate:
                api = store.CatalogStore(root)
                for dev in ('ios', 'android', 'ios'):
                    self.assertEqual(api.platform(dev)['device'], dev)
            self.assertEqual(validate.call_count, 2)

    def test_renderer_can_borrow_validated_tree_without_copying(self):
        with tempfile.TemporaryDirectory() as folder:
            doc = compile_document({'device': 'ios', 'versions': [{'v': '1.0', 'offers': []}]}, {})
            store.write_snapshot(folder, {'ios': doc})
            api = store.CatalogStore(folder)
            with patch.object(store, 'deepcopy', side_effect=AssertionError('copied platform')):
                result = api.platform('ios', detached=False)
            self.assertEqual(result, doc)
            detached = api.platform('ios')
            detached['versions'].clear()
            self.assertEqual(len(api.platform('ios')['versions']), 1)

    def test_reparsed_changed_file_still_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            doc = compile_document({'device': 'ios', 'versions': [{'v': '1.0', 'offers': []}]}, {})
            store.write_snapshot(root, {'ios': doc})
            api = store.CatalogStore(root)
            api.platform('ios')
            path = root / 'ios.json'
            path.write_bytes(path.read_bytes().replace(b'1.0', b'2.0'))
            with self.assertRaisesRegex(ValueError, 'differs'):
                api.platform('ios')

    def test_same_stat_timestamps_do_not_authorize_changed_platform_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            doc=compile_document({'device':'ios','versions':[{'v':'1.0','offers':[]}]},{})
            store.write_snapshot(root,{'ios':doc})
            api=store.CatalogStore(root);api.platform('ios')
            path=root/'ios.json';prior=path.stat()
            path.write_bytes(path.read_bytes().replace(b'1.0',b'2.0'))
            original_stat=Path.stat
            def unchanged_stat(candidate,*args,**kwargs):
                return prior if candidate==path else original_stat(candidate,*args,**kwargs)
            with patch.object(Path,'stat',unchanged_stat):
                with self.assertRaisesRegex(ValueError,'differs'):
                    api.platform('ios')

    def test_unchanged_content_identity_is_not_rehashed_per_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'payload.json';path.write_text('{"large":"payload"}')
            with patch.object(store.hashlib,'file_digest',wraps=store.hashlib.file_digest) as hashed:
                identities=[store._content_identity(path) for _ in range(3)]
            self.assertEqual(len(set(identities)),1)
            self.assertEqual(hashed.call_count,1)


if __name__ == '__main__':
    unittest.main()
