import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GithubExportTests(unittest.TestCase):
    def api(self):
        path = ROOT / 'cloud/export_github.py'
        self.assertTrue(path.exists(), 'GitHub-only static exporter missing')
        spec = importlib.util.spec_from_file_location('export_github_test', path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_export_rejects_tampered_file_and_extra_files(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'sites/mc'
            source.mkdir(parents=True)
            (source / 'index.html').write_text('real')
            publication = {'schema': 1, 'sites': {'mc': {'index.html': hashlib.sha256(b'real').hexdigest()}},
                           'phase': 'cloud-built-static-branch-not-published'}
            (root / 'publication.json').write_text(json.dumps(publication))
            api.verify(root)
            (source / 'index.html').write_text('changed')
            with self.assertRaises(ValueError):
                api.verify(root)
            (source / 'index.html').write_text('real')
            (source / 'extra.txt').write_text('untracked')
            with self.assertRaises(ValueError):
                api.verify(root)

    def test_export_cannot_follow_symlinks_to_private_host(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'sites/mc'
            source.mkdir(parents=True)
            private = root / 'private'
            private.write_text('private-example')
            (source / 'index.html').symlink_to(private)
            publication = {'schema': 1, 'sites': {'mc': {'index.html': hashlib.sha256(b'private-example').hexdigest()}}}
            (root / 'publication.json').write_text(json.dumps(publication))
            with self.assertRaises(ValueError):
                api.verify(root)


if __name__ == '__main__':
    unittest.main()
