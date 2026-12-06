"""A frozen catalog must be read-only and fail closed without a matching manifest."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from minecraft.catalog.compile import compile_document,digest


class CatalogStoreTests(unittest.TestCase):
    def test_read_requires_exact_file_digest_and_returns_detached_data(self):
        api=importlib.import_module('minecraft.catalog.store')
        doc=compile_document({'device':'ios','versions':[{'v':'26.60','device':'ios',
            'offers':[{'source':'known','url':'https://example.test/a.ipa'}]}]}, {'known':{'label':'Known'}})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            api.write_snapshot(root,{'ios':doc})
            store=api.CatalogStore(root)
            loaded=store.platform('ios')
            loaded['versions'].clear()
            self.assertEqual(len(store.platform('ios')['versions']),1)
            (root/'ios.json').write_text('{}')
            with self.assertRaises(ValueError):api.CatalogStore(root).platform('ios')

    def test_missing_platform_cannot_fall_back_to_raw_data(self):
        api=importlib.import_module('minecraft.catalog.store')
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises((ValueError,FileNotFoundError)):
                api.CatalogStore(Path(folder)).platform('android')


if __name__=='__main__':unittest.main()
