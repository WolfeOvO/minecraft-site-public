"""Preflight verifies exact bytes without parsing large unused payloads."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from minecraft.catalog.store import CatalogStore, write_snapshot
from minecraft.catalog.compile import compile_document


class CatalogIntegrityStreamTests(unittest.TestCase):
    def test_all_files_hash_checked_without_loading_json_trees(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            doc = compile_document({'device': 'ios', 'versions': [{'v': '1.0', 'offers': []}]}, {})
            write_snapshot(root, {'ios': doc}, payloads={'extra.json': {'text': 'retained'}})
            store = CatalogStore(root)
            with patch.object(store, 'platform', side_effect=AssertionError('platform parsed')), \
                    patch.object(store, 'payload', side_effect=AssertionError('payload parsed')):
                store.verify_files()
            path = root / 'payloads/extra.json'
            path.write_bytes(path.read_bytes().replace(b'retained', b'corrupt!'))
            with self.assertRaisesRegex(ValueError, 'differs'):
                store.verify_files()

    def test_unindexed_file_and_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_snapshot(root, {}, payloads={'extra.json': {}})
            store = CatalogStore(root)
            (root / 'unexpected.json').write_text('{}')
            with self.assertRaises(ValueError):
                store.verify_files()
            (root / 'unexpected.json').unlink()
            path = root / 'payloads/extra.json'
            original = path.read_bytes()
            path.unlink()
            other = root.parent / (root.name + '-payload')
            try:
                other.write_bytes(original)
                path.symlink_to(other)
                with self.assertRaises(ValueError):
                    store.verify_files()
            finally:
                other.unlink(missing_ok=True)


if __name__ == '__main__':
    unittest.main()
