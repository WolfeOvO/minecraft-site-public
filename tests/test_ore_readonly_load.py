"""Read-only Ore projections must not deep-copy entire sealed platforms."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class OreReadOnlyLoadTests(unittest.TestCase):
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
