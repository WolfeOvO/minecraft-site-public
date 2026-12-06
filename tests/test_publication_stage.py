import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


class PublicationStageTests(unittest.TestCase):
    def test_ignored_embedded_data_is_in_exact_staged_publication(self):
        publisher = importlib.import_module('cloud.publish_branch')
        self.assertTrue(hasattr(publisher, 'stage_publication'), 'exact Git staging verifier missing')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            path = root/'sites/mc/spectrollay/data/minecraft_repository/bedrock_versions.json'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'{"real-metadata":true}')
            (root/'sites/mc/spectrollay/.gitignore').write_text('data/\n')
            (root/'publication.json').write_text('{}')
            (root/'cloud').mkdir()
            (root/'cloud/edge.mjs').write_text('export default {}')
            expected = {'mc': {p.relative_to(root/'sites/mc').as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in (root/'sites/mc').rglob('*') if p.is_file()}}
            publisher.stage_publication(root, expected)
            actual = subprocess.check_output(['git','show',':sites/mc/spectrollay/data/minecraft_repository/bedrock_versions.json'],cwd=root)
            self.assertEqual(actual, path.read_bytes())
            path.write_bytes(b'changed-after-manifest')
            with self.assertRaises(ValueError):publisher.stage_publication(root, expected)

    def test_sibling_site_is_checked_against_its_exact_file_map(self):
        publisher = importlib.import_module('cloud.publish_branch')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(['git','init','-q',str(root)], check=True)
            for name in ('mc','game','svdl'):
                (root/'sites'/name).mkdir(parents=True)
                (root/'sites'/name/'index.html').write_bytes(name.encode())
            (root/'cloud').mkdir()
            (root/'publication.json').write_text('{}')
            expected = {name:{'index.html':hashlib.sha256(name.encode()).hexdigest()}
                        for name in ('mc','game','svdl')}
            publisher.stage_publication(root,expected)
            (root/'sites/game/index.html').write_bytes(b'changed-after-verification')
            with self.assertRaises(ValueError):
                publisher.stage_publication(root,expected)


if __name__ == '__main__':unittest.main()
