"""Read-only Ore projections must not deep-copy entire sealed platforms."""
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
import json, os, tempfile
import unittest
from unittest.mock import patch


class OreReadOnlyLoadTests(unittest.TestCase):
    def test_v2_history_media_and_navigation_use_sealed_light_projections(self):
        from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
        from minecraft.catalog.store import CatalogStore
        from minecraft.catalog.compile_records import compile_platform_records
        from minecraft.catalog.spool import RecordSpool
        from minecraft.catalog.views import CompiledReleaseView
        from minecraft.ore import history_media,navigation
        from minecraft.ore.model import Manifest, PageSpec
        from minecraft import model
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text(json.dumps({
                'platform_sources':{},'ancillary_sources':{}}))
            source={'device':'android','versions':[
                {'v':'0.13.2','device':'android','channel':'release','offers':[],'meta':{}},
                {'v':'1.20.0','device':'android','channel':'release','offers':[],'meta':{}}]}
            (data/'android.json').write_text(json.dumps(source))
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            with RecordSpool(root/'expected.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                versions=[row for _,row in spool.iter_items('platform:android')]
            pages=(PageSpec('minecraft/android/index.md','minecraft/android/index.html',
                            '/gamelib/minecraft/android/','Android',(),'android','platform'),
                   PageSpec('download/android/0-13/index.md','download/android/0-13/index.html',
                            '/gamelib/download/android/0-13/','0.13',(),'android','major'),
                   PageSpec('download/android/1-20/index.md','download/android/1-20/index.html',
                            '/gamelib/download/android/1-20/','1.20',(),'android','major'))
            manifest=Manifest('/gamelib',pages,frozenset(),frozenset(),())
            history_media.groups_for.cache_clear()
            with patch.object(model,'load',return_value={'versions':versions}):
                expected=history_media.groups_for('android')
            with patch.object(navigation,'load',return_value={'versions':versions}):
                expected_nav=navigation.build_navigation(manifest)
            history_media.groups_for.cache_clear()
            try:
                with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                      patch.object(model,'load',side_effect=AssertionError('Whole platform forbidden')),
                      patch.object(navigation,'load',side_effect=AssertionError('Whole platform forbidden')),
                      patch.object(CatalogStore,'iter_versions',side_effect=AssertionError('Renderer scans details'))):
                    self.assertEqual(history_media.groups_for('android'),expected)
                    self.assertEqual(navigation.build_navigation(manifest),expected_nav)
            finally:history_media.groups_for.cache_clear()

    def test_model_forwards_detached_policy_and_keeps_default_isolation(self):
        from minecraft import model
        with patch('minecraft.catalog.store.CatalogStore') as store, \
             patch('pathlib.Path.is_file', return_value=True):
            model.load('android', detached=False)
            store.return_value.platform.assert_called_with('android', detached=False)
            model.load('android')
            store.return_value.platform.assert_called_with('android', detached=True)

    def test_history_media_borrows_without_mutating_the_sealed_source(self):
        from minecraft.ore import history_media
        from minecraft import model
        doc = {'versions': [{'v': '0.13.2', 'channel': 'release', 'version_id': 'one',
                             'offers': [], 'meta': {}}]}
        original = deepcopy(doc)
        calls = []
        def read(dev, *, detached=True):
            calls.append(detached)
            if detached:
                raise AssertionError('full platform copy')
            return doc
        history_media.groups_for.cache_clear()
        try:
            with patch.object(model, 'load', side_effect=read):
                groups = history_media.groups_for('android')
            self.assertIn('0-13', groups)
            self.assertEqual(calls, [False])
            self.assertEqual(doc, original)
        finally:
            history_media.groups_for.cache_clear()

    def test_navigation_borrows_without_mutating_the_sealed_source(self):
        from minecraft.ore import navigation
        from minecraft.ore.model import Manifest, PageSpec
        doc = {'versions': [{'v': '1.0', 'offers': [], 'meta': {}}]}
        original = deepcopy(doc)
        pages = (PageSpec('minecraft/android/index.md', 'minecraft/android/index.html',
                          '/gamelib/minecraft/android/', 'Android', (), 'android', 'platform'),
                 PageSpec('download/android/1-0/index.md', 'download/android/1-0/index.html',
                          '/gamelib/download/android/1-0/', '1.0', (), 'android', 'major'))
        manifest = Manifest('/gamelib', pages, frozenset(), frozenset(), ())
        def read(dev, *, detached=True):
            if detached:
                raise AssertionError('full platform copy')
            return doc
        with patch.object(navigation, 'load', side_effect=read):
            result = navigation.build_navigation(manifest)
        self.assertTrue(result)
        self.assertEqual(doc, original)


if __name__ == '__main__':
    unittest.main()
