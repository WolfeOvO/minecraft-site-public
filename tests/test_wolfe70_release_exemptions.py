"""WOLFE-70: the two release-chain exemptions stay narrow and auditable."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from minecraft.catalog.compatibility import INTERNAL_ANCHOR
from minecraft.pages import placeholder_routes

ROOT = Path(__file__).resolve().parents[1]


class InternalAnchorTests(unittest.TestCase):
    def test_only_generated_ids_are_exempt(self):
        for ident in ('__tabbed_1_1', '__tabbed_12_3', '__code_0', '__code_7',
                      '__channel_37f7b18350ba54f9___tabbed_2_1',
                      '__directory_e0d0d0_1', '__directory_ff0d0f0ff_3'):
            self.assertIsNotNone(INTERNAL_ANCHOR.match(ident), ident)
        for ident in ('__tabbed_', '__tabbed_x_1', 'tabbed_1_1', '__custom_anchor',
                      '__tabbed_1_1x', 'content', '__skip',
                      '__channel_short___tabbed_1_1', '__directory_XYZ_1',
                      '__channel_37f7b18350ba54f9___custom_1'):
            self.assertIsNone(INTERNAL_ANCHOR.match(ident), ident)

    def test_a_missing_hand_written_anchor_still_fails_the_page(self):
        from minecraft.catalog.compatibility import attach_aliases
        from bs4 import BeautifulSoup
        soup = BeautifulSoup('<h1 id="kept">Version</h1>', 'html.parser')
        with self.assertRaisesRegex(ValueError, 'Unresolved compatibility fragments'):
            attach_aliases(soup, {'ids': ['kept', 'lost-anchor'], 'tabs': [], 'headings': []})

    def test_a_missing_generated_tab_anchor_does_not_fail_the_page(self):
        from minecraft.catalog.compatibility import attach_aliases
        from bs4 import BeautifulSoup
        soup = BeautifulSoup('<h1 id="kept">Version</h1>', 'html.parser')
        self.assertFalse(attach_aliases(soup, {'ids': ['kept', '__tabbed_9_2'],
                                               'tabs': [], 'headings': []}))

    def test_an_existing_generated_anchor_is_still_aliased(self):
        from minecraft.catalog.compatibility import attach_aliases
        from bs4 import BeautifulSoup
        text = ('<h1 id="kept">Version</h1><div class="tabbed-set"><input id="__tabbed_1_1">'
                '<div class="tabbed-labels"><label for="__tabbed_1_1">Alpha</label></div>'
                '<div class="tabbed-content"><div class="tabbed-block"><p>File</p></div></div></div>')
        soup = BeautifulSoup(text, 'html.parser')
        contract = {'ids': ['kept', '__tabbed_8_1'], 'tabs': [{'id': '__tabbed_8_1',
                                                              'path': ['Alpha']}], 'headings': []}
        self.assertTrue(attach_aliases(soup, contract))
        self.assertEqual(soup.find(id='__tabbed_8_1').get('data-tab-target'), '__tabbed_1_1')


class PlaceholderRouteTests(unittest.TestCase):
    def test_allowlist_is_a_checked_in_publication_copy(self):
        document = json.loads((ROOT / 'inputs/placeholder-routes.json').read_text(encoding='utf-8'))
        self.assertEqual(document['kind'], 'package-less-public-routes')
        self.assertEqual(document['count'], len(document['routes']))
        self.assertTrue(document['routes'])
        self.assertEqual(len(set(document['routes'])), len(document['routes']))
        for route in document['routes']:
            self.assertTrue(route.startswith('download/') and route.endswith('/index.html'), route)
        self.assertEqual(placeholder_routes(), frozenset(document['routes']))

    def test_a_package_less_version_outside_the_list_fails_the_build(self):
        from minecraft.pages import platform_page
        versions = [{'v': '9.9.9', 'version_id': 'version:fixture', 'device': 'android',
                     'channel': 'release', 'meta': {'wiki_only': True}, 'offers': []}]
        with patch('minecraft.pages.loads', return_value={}), \
             patch('minecraft.pages.update_names', return_value={}), \
             patch('minecraft.pages.update_links', return_value={}), \
             patch('minecraft.pages.placeholder_routes', return_value=frozenset()):
            with self.assertRaisesRegex(ValueError, 'not an allowed public route'):
                platform_page('android', {'device': 'android', 'versions': versions}, {})


if __name__ == '__main__':
    unittest.main()
