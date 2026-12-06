"""Rendering loaders must not re-run source discovery against mutable raw JSON."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from minecraft.catalog.compile import compile_document
from minecraft.catalog.store import write_snapshot
from minecraft import model


class CatalogLoaderTests(unittest.TestCase):
    def test_launcher_merge_is_materialized_and_raw_payloads_are_not_rejoined(self):
        from minecraft.catalog.ancillary import compile_payloads
        from minecraft.catalog.delivery import load_policy
        from minecraft.launchers import launcher_section
        payloads={'launchers.json':{'data':{'WindowsLauncher':[
            {'title':'One','abbr':'one','download':'https://example.test/one.exe'}]}},
            'launchers_extra.json':{'data':{'WindowsLauncher':[
                {'title':'Two','abbr':'two','download':'https://example.test/two.exe'}]}},
            'launchers_policy.json':{'excluded_abbr':['one']}}
        registry={s:{'label':s} for s in ('mcisee','editorial_launcher')}
        compiled=compile_payloads(payloads,registry,load_policy())
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);write_snapshot(root,{},payloads=compiled)
            with patch.dict('os.environ',{'MINECRAFT_CATALOG':str(root)}), \
                 patch('minecraft.launchers._merge',side_effect=AssertionError('render-time source merge')):
                text=launcher_section('java')
            self.assertIn('https://example.test/two.exe',text)
            self.assertNotIn('https://example.test/one.exe',text)

    def test_loader_uses_sealed_document_and_does_not_attach_or_read_raw_data(self):
        doc=compile_document({'device':'ios','versions':[{'v':'26.60','device':'ios','offers':[
            {'source':'known','url':'https://example.test/a.ipa'}]}]}, {'known':{'label':'Known'}})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);write_snapshot(root,{'ios':doc})
            with patch.object(model,'DATA',root),patch.object(model,'spread_directories',side_effect=AssertionError('render-time attachment')):
                current=model.load('ios')
            self.assertEqual(current['revision'],doc['revision'])

    def test_raw_document_is_not_accepted_as_rendering_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'ios.json').write_text(json.dumps({'device':'ios','versions':[]}))
            with patch.object(model,'DATA',root),self.assertRaises(ValueError):
                model.load('ios')


if __name__=='__main__':unittest.main()
