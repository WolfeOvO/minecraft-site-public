"""Opaque generated metadata tables retain bytes and avoid repeated DOM work."""
import unittest
from bs4 import BeautifulSoup

TABLE = ('<table class="mc-file-facts-table"><thead><tr>'
         '<th>文件名</th><th>字节大小</th><th>修改时间</th><th>创建时间</th>'
         '</tr></thead><tbody><tr><td>a&amp;b&#95;github&lt;x&gt;</td>'
         '<td>12</td><td>—</td><td>—</td></tr></tbody></table>')


class InertFactsTableTests(unittest.TestCase):
    def test_repeated_generated_tables_round_trip_to_identical_parser_bytes(self):
        from minecraft.ore.inert_tables import mask_tables, restore_tables
        html = '<h1>Version</h1><details><summary>目录</summary>' + TABLE * 3 + '</details>'
        masked, saved = mask_tables(html)
        self.assertNotIn('<td>', masked)
        self.assertEqual(len(saved), 1)
        expected = str(BeautifulSoup(html, 'html.parser'))
        self.assertEqual(restore_tables(str(BeautifulSoup(masked, 'html.parser')), saved), expected)
        self.assertEqual(str(BeautifulSoup(expected, 'html.parser')), expected)

    def test_noninert_or_noncanonical_tables_are_not_hidden(self):
        from minecraft.ore.inert_tables import mask_tables
        unsafe = (TABLE.replace('<td>12</td>', '<td><a href="x">12</a></td>'),
                  TABLE.replace('<td>12</td>', '<td id="key">12</td>'),
                  TABLE.replace('<td>12</td>', '<td><img src="x"></td>'),
                  TABLE.replace('<td>12</td>', '<td><code>12</code></td>'),
                  TABLE.replace('<td>12</td>', '<td>稳定</td>'),
                  TABLE.replace('mc-file-facts-table', 'other-table'),
                  '<pre>&lt;table class="mc-file-facts-table"&gt;</pre>',
                  '<!--' + TABLE + '-->',
                  '<script>const example = ' + repr(TABLE) + ';</script>',
                  '<pre>' + TABLE + '</pre>')
        for html in unsafe:
            with self.subTest(html=html):
                self.assertEqual(mask_tables(html), (html, {}))

    def test_missing_or_foreign_marker_is_rejected(self):
        from minecraft.ore.inert_tables import mask_tables, restore_tables
        masked, saved = mask_tables(TABLE)
        with self.assertRaises(ValueError):
            restore_tables('', saved)
        with self.assertRaises(ValueError):
            restore_tables(masked + masked, saved)


if __name__ == '__main__':
    unittest.main()
