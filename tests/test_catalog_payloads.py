"""Non-platform download data must belong to the same sealed snapshot."""
from pathlib import Path
import json
import tempfile
import unittest
from minecraft.catalog.compile import compile_document
from minecraft.catalog.store import CatalogStore,write_snapshot


class CatalogPayloadTests(unittest.TestCase):
    def test_payloads_have_exact_hashes_and_tampering_is_rejected(self):
        doc=compile_document({'device':'ios','versions':[]},{})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            write_snapshot(root,{'ios':doc},payloads={'resources.json':{'forge':[{'url':'https://example.test/f.jar'}]}})
            store=CatalogStore(root)
            self.assertEqual(store.payload('resources.json')['forge'][0]['url'],'https://example.test/f.jar')
            (root/'payloads/resources.json').write_text('{}')
            with self.assertRaises(ValueError):store.payload('resources.json')

    def test_unlisted_payload_and_path_escape_are_rejected(self):
        doc=compile_document({'device':'ios','versions':[]},{})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);write_snapshot(root,{'ios':doc})
            store=CatalogStore(root)
            for name in ('server.json','../private.json'):
                with self.assertRaises(ValueError):store.payload(name)


if __name__=='__main__':unittest.main()
