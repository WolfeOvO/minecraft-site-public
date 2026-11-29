"""The download landing page belongs to MC, not the sibling game site."""
from pathlib import Path
import tempfile
import unittest


class DownloadIndexTests(unittest.TestCase):
    def test_index_uses_catalog_counts_and_existing_platform_routes(self):
        from minecraft.download_index import download_index_page
        from minecraft.config import GAMES, PLATFORM_PATH
        catalog = {'devices': {dev: {'display_count': 7, 'count': 9}
                               for dev in GAMES['minecraft']['devices']}}
        body = download_index_page(catalog)
        self.assertIn('# Minecraft 下载索引', body)
        self.assertEqual(body.count('| 7 |'), 6)
        for dev in GAMES['minecraft']['devices']:
            self.assertIn('../' + PLATFORM_PATH[dev], body)
        self.assertNotIn('stardew', body)

    def test_index_is_discovered_by_ore_and_projects_to_mc(self):
        from minecraft.ore.scope import discover
        from minecraft.projection.projector import route
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'download').mkdir()
            (root / 'download/index.md').write_text('# Minecraft 下载索引\n')
            manifest = discover(root)
            self.assertIn('download/index.md', manifest.by_source)
            page = manifest.by_source['download/index.md']
            self.assertEqual(page.kind, 'downloads')
            self.assertEqual(page.output_rel, 'download/index.html')
            self.assertIsNone(page.platform)
        self.assertEqual(route('download/index.html'), ('mc', 'download/index.html'))

    def test_nav_check_rejects_missing_documents_but_accepts_external_links(self):
        from scripts.gen_nav import validate_nav_targets
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'index.md').write_text('# Home')
            nav = [{'Home': 'index.md'}, {'External': 'https://example.org/'},
                   {'Dynamic': '/gamelib/minecraft/bbk/'}]
            validate_nav_targets(nav, root)
            with self.assertRaisesRegex(ValueError, 'resources/forge/index.md'):
                validate_nav_targets(nav + [{'Forge': 'resources/forge/index.md'}], root)


if __name__ == '__main__':
    unittest.main()
