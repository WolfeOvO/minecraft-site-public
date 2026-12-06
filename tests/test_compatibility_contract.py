"""Versioned compatibility mappings are input data, never a page fallback."""
from pathlib import Path
import json
import unittest
from minecraft.catalog.compile import compile_document


class CompatibilityTests(unittest.TestCase):
    def test_tab_and_heading_aliases_resolve_to_their_actual_semantic_owner(self):
        from minecraft.catalog.compatibility import render_aliases
        text='<h1 id="new-title">1.0</h1><div class="tabbed-set"><input id="__tabbed_1_1"><div class="tabbed-labels"><label for="__tabbed_1_1">Alpha</label></div><div class="tabbed-content"><div class="tabbed-block"><p>File</p></div></div></div>'
        contract={'headings':[{'level':1,'id':'old-title','text':'1.0'}],
                  'tabs':[{'id':'__tabbed_8_1','path':['Alpha']}], 'ids':['old-title','__tabbed_8_1']}
        html=render_aliases(text,contract)
        from bs4 import BeautifulSoup
        tree=BeautifulSoup(html,'html.parser')
        self.assertEqual(tree.find(id='old-title').get('data-anchor-target'),'new-title')
        self.assertEqual(tree.find(id='__tabbed_8_1').get('data-tab-target'),'__tabbed_1_1')
        self.assertEqual(render_aliases(html,contract),html)

    def test_unknown_compatibility_identity_blocks_instead_of_hiding_missing_content(self):
        from minecraft.catalog.compatibility import render_aliases
        with self.assertRaises(ValueError):
            render_aliases('<h1 id="one">1.0</h1>',{'headings':[],'tabs':[],'ids':['lost-content']})


if __name__=='__main__':unittest.main()
