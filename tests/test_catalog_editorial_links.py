"""Editorial URLs are references, resolved only from the compiled payload."""
from pathlib import Path
import tempfile,unittest,json
from unittest.mock import patch


class CatalogEditorialLinkTests(unittest.TestCase):
    def test_migration_extracts_balanced_destinations_without_touching_prose(self):
        from minecraft.catalog.editorial_links import extract_links,compile_links,render_links
        text='## Title\n[Windows 下载](https://example.test/A_(x64).exe) · [源码](https://github.com/a/b)\n'
        migrated,records=extract_links('download',text)
        self.assertNotIn('https://',migrated)
        self.assertEqual([r['url'] for r in records],['https://example.test/A_(x64).exe','https://github.com/a/b'])
        self.assertEqual(records[0]['role'],'download')
        self.assertEqual(records[1]['role'],'reference')
        compiled=compile_links({'schema_version':1,'records':records})
        result=render_links(migrated,'download',compiled)
        self.assertIn('data-presentation-id=',result)
        self.assertIn('https://example.test/A_(x64).exe',result)
        self.assertIn('源码',result)
        with self.assertRaises(ValueError):render_links(migrated,'download',{'records':[]})

    def test_renderer_refuses_new_unregistered_external_destination(self):
        from minecraft.catalog.editorial_links import render_links
        with self.assertRaises(ValueError):render_links('[偷渡](https://example.test/a.apk)','download',{'records':[]})


if __name__=='__main__':unittest.main()
