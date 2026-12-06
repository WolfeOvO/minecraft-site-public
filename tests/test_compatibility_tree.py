"""Alias attachment can operate on the renderer's existing parsed tree."""
import unittest
from bs4 import BeautifulSoup
from minecraft.catalog import compatibility


class CompatibilityTreeTests(unittest.TestCase):
    def test_tree_attachment_matches_the_existing_serialized_path(self):
        text = '<h1 id="new">Version</h1><h2 id="new-section">Section</h2><p>&amp; <code>A&lt;B</code></p>'
        contract = {'ids': ['old', 'section'], 'headings': [
            {'id': 'old', 'level': 1, 'text': 'Version'},
            {'id': 'section', 'level': 2, 'text': 'Section'}]}
        soup = BeautifulSoup(text, 'html.parser')
        expected = compatibility.render_aliases(str(soup), contract)
        self.assertTrue(compatibility.attach_aliases(soup, contract))
        self.assertEqual(str(soup), expected)
        self.assertFalse(compatibility.attach_aliases(soup, contract))

    def test_unknown_fragment_still_fails_on_the_tree_path(self):
        soup = BeautifulSoup('<h1 id="new">Version</h1>', 'html.parser')
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            compatibility.attach_aliases(soup, {'ids': ['missing']})


if __name__ == '__main__':
    unittest.main()
