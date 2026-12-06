"""Kernel events invalidate reused hashes even without timestamp changes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.file_identity import FileIdentities


class FileIdentityTests(unittest.TestCase):
    def test_atomic_replacement_and_in_place_write_invalidate_identity(self):
        identities = FileIdentities()
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'input.json'
                path.write_bytes(b'old bytes')
                original = identities.read(path)
                path.write_bytes(b'new bytes')
                updated = identities.read(path)
                self.assertNotEqual(updated, original)
                replacement = path.with_suffix('.new')
                replacement.write_bytes(b'next data')
                replacement.replace(path)
                self.assertNotEqual(identities.read(path), updated)
        finally:
            identities.close()

    def test_without_kernel_watch_every_read_hashes_actual_bytes(self):
        identities = FileIdentities()
        identities.close()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'input.json'
            path.write_bytes(b'old bytes')
            before = identities.read(path)
            path.write_bytes(b'new bytes')
            self.assertNotEqual(identities.read(path), before)


if __name__ == '__main__':
    unittest.main()
