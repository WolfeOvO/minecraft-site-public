"""Reproducibility compares exact file bytes, not normalized business text."""
from pathlib import Path
import tempfile,unittest
from cloud.reproduce_catalog import compare


class CatalogReproducibilityTests(unittest.TestCase):
    def test_changed_bytes_missing_file_and_extra_file_all_fail(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for side in ('one','two'):
                for site in ('mc','game','svdl'):
                    path=root/side/site;path.mkdir(parents=True)
                    (path/'index.html').write_text('exact 123')
            self.assertTrue(compare(root/'one',root/'two','a'*64)['success'])
            path=root/'two/mc/index.html';path.write_text('exact 124')
            self.assertFalse(compare(root/'one',root/'two','a'*64)['success'])
            path.write_text('exact 123');extra=root/'two/game/extra.txt';extra.write_text('extra')
            self.assertFalse(compare(root/'one',root/'two','a'*64)['success'])
            extra.unlink();path.unlink()
            self.assertFalse(compare(root/'one',root/'two','a'*64)['success'])


if __name__=='__main__':unittest.main()
