"""Real-input contract for catalog promotion to the game origin root."""
import importlib.util
import json
import re
import tempfile
from pathlib import Path
import unittest

MODULE = Path(__file__).with_name('projector.py')
spec = importlib.util.spec_from_file_location('game_home_projector', MODULE)
projector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projector)
COMBINED = Path('/data/minecraft-published/combined')
TEMPLATE = Path('/data/minecraft-published/portal-template.html')


class GameHomeContract(unittest.TestCase):
    def test_real_catalog_is_the_only_projected_game_home(self):
        with tempfile.TemporaryDirectory(prefix='game-home-contract-', dir=str(Path(__file__).parent)) as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            # Real production HTML and native-search row, bounded to owned root.
            (source / 'index.html').write_bytes((COMBINED / 'index.html').read_bytes())
            data = json.loads((COMBINED / 'search.json').read_text())
            rows = [row for row in data['items'] if row.get('location', '').split('#')[0] in ('', '/', 'index.html')]
            self.assertTrue(rows, 'No production homepage native-search row')
            (source / 'search.json').write_text(json.dumps({'config': data.get('config', {}), 'items': rows}))
            out = root / 'projected'
            receipt = projector.project(source, out, TEMPLATE)
            home = (out / 'game/index.html').read_text()
            self.assertIn('meta name="generator" content="zensical-', home, 'Root is still the generated placeholder portal')
            self.assertIn('公告', home)
            self.assertIn('游戏入口', home)
            for href in ('https://mc.wolfeovo.top/', 'https://svdl.wolfeovo.top/', '/rw/', '/tr/', 'https://mc.wolfeovo.top/runtime/java/'):
                self.assertIn('href="' + href + '"', home)
            self.assertIn('rel="canonical" href="https://game.wolfeovo.top/"', home)
            self.assertRegex(home, r'href="https://wolfeovo.top"[^>]*>返回主页</a>')
            self.assertFalse((out / 'game/catalog/index.html').exists(), 'Old catalog remains a second indexable homepage')
            self.assertEqual([row['target'] for row in receipt['pages'] if row['source'] == 'index.html'], ['index.html'])
            self.assertNotIn('/catalog/', (out / 'game/sitemap.xml').read_text())
            for rel, key in (('search.json', 'items'), ('search/search_index.json', 'docs'), ('search/ore-index.json', None), ('search/stardew-index.json', None)):
                payload = json.loads((out / 'game' / rel).read_text())
                entries = payload[key] if key else payload
                self.assertEqual({row['location'].split('#')[0] for row in entries}, {''})
                self.assertNotIn('catalog/', json.dumps(entries))


if __name__ == '__main__':
    unittest.main(verbosity=2)
