"""Original immutable CSS/JS URLs remain available without old HTML fallback."""
from pathlib import Path
import tempfile,unittest

ROOT=Path(__file__).resolve().parents[1]


class PublishedAssetTests(unittest.TestCase):
    def test_prior_publication_assets_are_installed_and_missing_asset_blocks_audit(self):
        from cloud.published_assets import install,audit
        with tempfile.TemporaryDirectory()as folder:
            projected=Path(folder)
            for site in ('mc','game','svdl'):(projected/site).mkdir()
            result=install(ROOT,projected)
            self.assertTrue(result['success'])
            self.assertEqual(result['files_expected'],46)
            for site in ('mc','game','svdl'):
                retained=projected/site/'assets/ore/versions.d8e36111.css'
                self.assertTrue(retained.is_file())
            self.assertTrue(audit(ROOT,projected)['success'])
            (projected/'mc/assets/ore/app.360592c9.js').unlink()
            self.assertFalse(audit(ROOT,projected)['success'])

    def test_existing_different_bytes_are_never_silently_replaced(self):
        from cloud.published_assets import install
        with tempfile.TemporaryDirectory()as folder:
            projected=Path(folder)
            for site in ('mc','game','svdl'):(projected/site).mkdir()
            target=projected/'mc/assets/ore/app.360592c9.js'
            target.parent.mkdir(parents=True);target.write_bytes(b'new conflicting source bytes')
            with self.assertRaises(ValueError):install(ROOT,projected)
            self.assertEqual(target.read_bytes(),b'new conflicting source bytes')


if __name__=='__main__':unittest.main()
