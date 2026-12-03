"""Steam history survives offline rebuilds and transient upstream failures."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('wiki_game_history_fixture',
    ROOT / 'collectors/scripts/wiki_game_history.py')


class GameHistoryCacheTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(self.module)
        self.payload = {'appnews': {'appid': 647960, 'newsitems': [{
            'feedname': 'steam_community_announcements', 'author': 'corrodinggames',
            'title': 'Rusted Warfare Major Update 1.15', 'contents': 'Release notes',
            'date': 1668228840, 'url': 'https://store.steampowered.com/news/app/647960'}]}}

    def test_offline_rusted_warfare_keeps_steam_only_release(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            (cache / 'rusted_steam.json').write_text(json.dumps(self.payload))
            (cache / 'rustedwarfare_changelog.html').write_text(
                '<h3>Rusted Warfare v1.14</h3><p class="date">2020-11-17</p>Prior release')
            with patch.object(self.module, 'CACHE', cache), patch.object(
                    self.module, 'fetch', side_effect=AssertionError('Offline must not fetch')):
                result = self.module.build_rustedwarfare(True)
        self.assertEqual([v['v'] for v in result['platforms'][0]['versions']], ['1.15', '1.14'])


if __name__ == '__main__':
    unittest.main()
