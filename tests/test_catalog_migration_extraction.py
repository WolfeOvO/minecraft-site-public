"""Migration extraction is tied to actual titles and exact tab ancestry."""
import unittest
from cloud.migrate_catalog import leaf_identity,fast_channels
from minecraft.channel_contract import extract_channels


class MigrationExtractionTests(unittest.TestCase):
    def test_first_h1_ignores_permalink_and_embedded_wiki_heading(self):
        text='<article><h1>1.16.100 正式版<a class="headerlink">¶</a></h1><h1>minecraftfarms<a>¶</a></h1></article>'
        self.assertEqual(leaf_identity(text),('1.16.100','release'))

    def test_lxml_extraction_matches_independent_existing_structure_parser(self):
        text='<article><div class="tabbed-set"><input id="src1"><div class="tabbed-labels"><label for="src1">Known</label></div><div class="tabbed-content"><div class="tabbed-block"><a class="mc-button" href="https://example.test/a?x=1&amp;y=2"><span data-k="0123456789abcdef">下载 3</span></a></div></div></div></article>'
        self.assertEqual(fast_channels(text),extract_channels(text))


if __name__=='__main__':unittest.main()
