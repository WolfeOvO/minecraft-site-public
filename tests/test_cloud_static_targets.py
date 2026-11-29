"""Catch full-build regressions without rebuilding 4,000 pages locally."""
from pathlib import Path
import tempfile
import unittest

from cloud.verify import local_file
from cloud import build


class CloudStaticTargetTests(unittest.TestCase):
    def test_dotted_directory_route_is_an_index_not_a_file(self):
        self.assertEqual(local_file('/resources/forge/1.20.1/'), 'resources/forge/1.20.1/index.html')
        self.assertEqual(local_file('/assets/mcdwei/metadata.json'), 'assets/mcdwei/metadata.json')

    def test_download_metadata_is_copied_from_real_generated_docs(self):
        self.assertTrue(hasattr(build, 'copy_support_assets'), 'missing generated support asset copy')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docs, combined = root/'docs', root/'combined'
            source = docs/'assets/mcdwei/metadata.json'
            source.parent.mkdir(parents=True)
            source.write_bytes(b'{"real-fixture":true}')
            build.copy_support_assets(docs, combined)
            self.assertEqual((combined/'assets/mcdwei/metadata.json').read_bytes(), source.read_bytes())


if __name__ == '__main__':
    unittest.main()
