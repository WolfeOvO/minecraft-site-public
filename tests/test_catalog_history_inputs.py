"""Normal compilation consumes reviewed history JSON, never a prior HTML tree."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch


class HistoryInputTests(unittest.TestCase):
    def test_versioned_history_is_an_explicit_compiler_input(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions').mkdir()
            record={'route':'download/ios/26-x/26-60/index.html','sha256':'a'*64,
                    'raw_version':'26.60','channel':'release','channels':[]}
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{}}))
            (root/'versions/ios.json').write_text(json.dumps({'schema_version':1,
                'kind':'version-download-sources','platform':'ios',
                'publication_commit':'a'*40,'versions':[{'v':record['raw_version'],
                    'channel':record['channel'],'route':record['route'],
                    'publication_sha256':record['sha256'],'offers':[]}]}))
            self.assertEqual(load_history(root,platforms=('ios',)),[record])

    def test_missing_history_shard_never_silently_means_empty(self):
        from minecraft.catalog.history import load_history
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises((ValueError,FileNotFoundError)):
                load_history(Path(folder),platforms=('ios',))


if __name__=='__main__':unittest.main()
