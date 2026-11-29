"""Compiled summary pages must not reload every large platform document."""
import os
import unittest
from unittest.mock import patch


class SummaryLoadTests(unittest.TestCase):
    def test_compiled_overview_uses_sealed_latest_without_loading_platforms(self):
        from minecraft import pages
        devices = {'java': {'count': 1, 'display_count': 1}}
        game = {'title': 'Minecraft', 'intro': 'Intro', 'devices': ['java']}
        latest = {'v': '1.0', 'channel': 'release', 'offers': [],
                  'catalog_latest_projection': True}
        with patch.dict(os.environ, {'MINECRAFT_CATALOG': '/sealed'}), \
                patch.dict(pages.GAMES, {'minecraft': game}), \
                patch.object(pages, 'minecraft_entry_groups', return_value=''), \
                patch.object(pages, 'load', side_effect=AssertionError('whole platform loaded')), \
                patch.object(pages, 'loads', return_value={}), \
                patch.object(pages, 'newest', return_value=latest):
            text = pages._legacy_game_page('minecraft', {'devices': devices})
        self.assertIn('`1.0`', text)


if __name__ == '__main__':
    unittest.main()
