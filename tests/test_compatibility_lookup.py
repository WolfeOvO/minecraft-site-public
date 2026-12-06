"""Large compatibility contracts must not rescan the DOM for every id."""
import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup, Tag
from minecraft.catalog.compatibility import render_aliases


class CompatibilityLookupTests(unittest.TestCase):
    def test_many_existing_ids_do_not_trigger_repeated_full_tree_searches(self):
        text = '<h1 id="title">Version</h1>' + ''.join(
            f'<p id="field-{n}">File {n}</p>' for n in range(1000))
        contract = {'ids': ['title'] + [f'field-{n}' for n in range(1000)]}
        original = Tag.find
        searches = []
        def bounded_find(node, *args, **kwargs):
            if 'id' in kwargs:
                searches.append(kwargs['id'])
                if len(searches) > 2:
                    raise AssertionError('repeated full-DOM id lookup')
            return original(node, *args, **kwargs)
        with patch.object(Tag, 'find', bounded_find):
            self.assertEqual(render_aliases(text, contract), text)

    def test_first_id_owner_collision_and_repeated_alias_semantics_are_retained(self):
        text = '<h1 id="new-title">Version</h1><p id="same">First</p><p id="same">Second</p>'
        contract = {'ids': ['old-title', 'old-title', 'same'],
                    'headings': [{'id': 'old-title', 'level': 1, 'text': 'Version'}]}
        result = render_aliases(text, contract)
        tree = BeautifulSoup(result, 'html.parser')
        self.assertEqual(len(tree.find_all(id='old-title')), 1)
        self.assertEqual(tree.find(id='old-title')['data-anchor-target'], 'new-title')
        self.assertEqual(render_aliases(result, contract), result)
        colliding = '<h1 id="new-title">Version</h1><p id="old-title">Unrelated</p>'
        with self.assertRaisesRegex(ValueError, 'collides'):
            render_aliases(colliding, contract)


if __name__ == '__main__':
    unittest.main()
