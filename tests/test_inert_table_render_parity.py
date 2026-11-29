"""Inert-table optimization preserves complete rendered bodies and headings."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch
from minecraft.ore.model import Manifest, PageSpec
from minecraft.ore.render import render_body
from tests.test_inert_facts_tables import TABLE


class InertTableRenderParityTests(unittest.TestCase):
    def test_full_renderer_preserves_tables_entities_comments_code_tabs_and_headings(self):
        page = PageSpec('download/android/1-0/1-0.md',
                        'download/android/1-0/1-0/index.html',
                        '/gamelib/download/android/1-0/1-0/', '1.0', (), 'android', 'version')
        manifest = Manifest('/gamelib', (page,), frozenset({page.source_rel}), frozenset(), ())
        source = ('# Android · 1.0 · 正式版\n\n## 下载\n\n'
                  '=== "来源"\n\n    <div class="mc-file-facts"><details><summary>目录</summary>'
                  + TABLE * 3 + '</details></div>\n\n'
                  '<!--literal ' + TABLE + '-->\n\n'
                  '```html\n' + TABLE + '\n```\n\n'
                  '## Wiki\n\n脚注[^one]。\n\n[^one]: Note &amp; value\n')
        contract = {'ids': ['legacy-title', 'legacy-section'], 'headings': [
            {'id': 'legacy-title', 'level': 1, 'text': 'Android · 1.0 · 正式版'},
            {'id': 'legacy-section', 'level': 2, 'text': '下载'}]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / page.source_rel
            path.parent.mkdir(parents=True)
            path.write_text(source)
            with patch.dict(os.environ, {'MINECRAFT_CATALOG': '/sealed-test'}), \
                 patch('minecraft.catalog.store.CatalogStore') as store:
                store.return_value.compatibility.return_value = contract
                actual = render_body(page, root, manifest)
                with patch('minecraft.ore.inert_tables.mask_tables', side_effect=lambda text: (text, {})):
                    expected = render_body(page, root, manifest)
            self.assertEqual(actual, expected)
            self.assertEqual(actual.html.count('class="mc-file-facts-table"'), 4)
            self.assertIn('a&amp;b_github&lt;x&gt;', actual.html)
            self.assertNotIn('ORE_INERT_TABLE_', actual.html)
            self.assertIn('data-anchor-target=', actual.html)


if __name__ == '__main__':
    unittest.main()
