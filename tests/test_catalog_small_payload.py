"""Small configuration access has an explicit sealed size contract."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore


class SmallPayloadTests(unittest.TestCase):
    def test_small_payload_has_explicit_budget_without_reassembling_large_collections(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_small_payload('config.json',{'unknown':'中文','entries':{'a':1}})
                writer.write_payload_records('wiki_content.json',iter([('one',{'blocks':[]})]),metadata={})
                writer.commit()
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.small_payload('config.json'),{'unknown':'中文','entries':{'a':1}})
                self.assertEqual(store.read_stats()['detail_parts_opened'],0)
                with self.assertRaisesRegex(ValueError,'small|bounded'):
                    store.small_payload('wiki_content.json')
                with self.assertRaises(ValueError):store.payload('config.json')
                self.assertTrue(store.verify_all()['success'])

    def test_oversized_configuration_poisoned_before_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                with self.assertRaisesRegex(ValueError,'budget'):
                    writer.write_small_payload('config.json',{'text':'x'*(2*1024**2)})
                with self.assertRaises(ValueError):writer.commit()
                self.assertFalse((root/'snapshot/manifest.json').exists())


if __name__=='__main__':unittest.main()
