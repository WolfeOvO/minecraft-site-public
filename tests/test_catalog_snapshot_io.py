"""Hash-bound IO pins real paths and rejects same-size content changes."""
from pathlib import Path
import hashlib
import importlib.util
import tempfile
import unittest


class SnapshotIOTests(unittest.TestCase):
    def test_descriptor_reads_reject_symlinks_traversal_and_content_changes(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.catalog.snapshot_io'),
                             'Descriptor-bound safe snapshot IO not implemented')
        from minecraft.catalog.snapshot_io import read_bound
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'parts').mkdir()
            (root/'parts/a.json').write_bytes(b'{"a":1}\n')
            descriptor = {'file':'parts/a.json','bytes':8,
                          'sha256':hashlib.sha256(b'{"a":1}\n').hexdigest()}
            self.assertEqual(read_bound(root, descriptor), b'{"a":1}\n')
            (root/'parts/a.json').write_bytes(b'{"a":2}\n')
            with self.assertRaises(ValueError):read_bound(root, descriptor)
            (root/'parts/a.json').unlink()
            (root/'parts/a.json').symlink_to(root/'elsewhere')
            with self.assertRaises(ValueError):read_bound(root, descriptor)
            for name in ('../outside.json','/outside.json','parts\\a.json','parts/./a.json'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    read_bound(root, {**descriptor,'file':name})
            (root/'linked').symlink_to(root/'parts', target_is_directory=True)
            with self.assertRaises(ValueError):
                read_bound(root, {**descriptor,'file':'linked/a.json'})


if __name__ == '__main__':unittest.main()
