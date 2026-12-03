"""Source collectors must read explicit raw inputs, never a sealed renderer catalog."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('image_collector', ROOT / 'scripts/wiki_version_images.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class WikiImageSourceInputTests(unittest.TestCase):
    def test_collector_loads_explicit_raw_platform_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = {'device': 'java', 'versions': [{'v': '26.4-pre-2'}]}
            (root / 'java.json').write_text(json.dumps(expected))
            loader = getattr(MODULE, 'source_document', None)
            self.assertIsNotNone(loader, 'Source collector requires its own explicit raw loader')
            self.assertEqual(loader(root, 'java'), expected)
            with self.assertRaises(FileNotFoundError):
                loader(root, 'android')

    def test_source_collector_rejects_cross_platform_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'java.json').write_text('{"device":"android","versions":[]}')
            loader = getattr(MODULE, 'source_document', None)
            self.assertIsNotNone(loader, 'Source collector requires its own explicit raw loader')
            with self.assertRaises(ValueError):
                loader(root, 'java')


if __name__ == '__main__':
    unittest.main()
