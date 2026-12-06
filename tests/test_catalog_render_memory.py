"""Render projections reuse sealed objects without copying source evidence."""
from copy import deepcopy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.views import CompiledReleaseView


def fixture():
    doc = compile_document({'device': 'android', 'versions': [
        {'v': '1.0', 'device': 'android', 'channel': 'release', 'offers': [
            {'source': 'alpha', 'url': 'https://example.test/a.apk'}]},
        {'v': '1.0.1', 'device': 'android', 'channel': 'release', 'offers': [
            {'source': 'alpha', 'url': 'https://example.test/b.apk'}]}]},
        {'alpha': {'label': 'Alpha'}})
    for version in doc['versions']:
        version['presentation'] = plan_version(version, doc['source_registry'])
    ids = [v['version_id'] for v in doc['versions']]
    for version in doc['versions']:
        version['catalog_view'] = {'member_ids': ids, 'meta': {'display_name': '1.0'},
            'released': '', 'group_id': 'verified:1.0', 'representative': '1.0',
            'presentation': {'version_id': version['version_id'], 'entries': [
                row for member in doc['versions'] for row in member['presentation']['entries']],
                'excluded': []}}
    return doc


class CatalogRenderMemoryTests(unittest.TestCase):
    def test_readonly_projection_has_identical_values_without_deepcopy(self):
        doc = fixture()
        expected = CompiledReleaseView('android', doc['versions']).detail(doc['versions'][0])
        with patch('minecraft.catalog.views.deepcopy', side_effect=AssertionError('tree copied')):
            actual = CompiledReleaseView('android', doc['versions'], detached=False).detail(doc['versions'][0])
        self.assertEqual(actual, expected)

    def test_readonly_projection_render_does_not_mutate_sources(self):
        from minecraft.catalog.render import render_downloads
        doc = fixture()
        frozen = deepcopy(doc)
        original = CompiledReleaseView('android', doc['versions']).detail(doc['versions'][0])
        view = CompiledReleaseView('android', doc['versions'], detached=False)
        self.assertEqual(render_downloads(view.detail(doc['versions'][0])), render_downloads(original))
        self.assertEqual(doc, frozen)
        self.assertEqual(len(view.listings(doc['versions'])), 1)


if __name__ == '__main__':
    unittest.main()
