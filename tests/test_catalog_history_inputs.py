"""Normal compilation consumes reviewed history JSON, never a prior HTML tree."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch


class HistoryInputTests(unittest.TestCase):
    def test_bounded_history_iterator_preserves_registry_evidence_and_detects_unindexed_files(self):
        from minecraft.catalog.history import iter_history,load_history
        from minecraft.catalog.spool import RecordSpool
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'versions/ios').mkdir(parents=True)
            (root/'source-registry.json').write_text(json.dumps({'platform_sources':{}}))
            (root/'versions/ios.json').write_text(json.dumps({'schema_version':1,
                'kind':'version-download-index','platform':'ios','files':['ios/one.json','ios/two.json']}))
            for name,raw in (('one','26.60'),('two','26.62')):
                (root/'versions/ios'/(name+'.json')).write_text(json.dumps({'schema_version':1,
                    'kind':'version-download-sources','platform':'ios','publication_commit':'a'*40,
                    'versions':[{'v':raw,'channel':'release','route':'download/ios/'+name+'/index.html',
                                 'publication_sha256':'b'*64,'offers':[]}]}))
            expected=load_history(root,platforms=('ios',))
            with RecordSpool(root/'state.sqlite') as spool:
                self.assertEqual(list(iter_history(root,platforms=('ios',),spool=spool)),expected)
            (root/'versions/ios/extra.json').write_text('{}')
            with RecordSpool(root/'other.sqlite') as spool,self.assertRaisesRegex(ValueError,'Unindexed'):
                list(iter_history(root,platforms=('ios',),spool=spool))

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
