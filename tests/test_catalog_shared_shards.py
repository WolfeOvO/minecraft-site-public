"""Shared payloads use explicit namespaces and target-keyed shards."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool


class SharedShardTests(unittest.TestCase):
    def test_payload_retains_meta_and_consumes_single_pass_rows(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=1024,hard_bytes=2048)
                used=[]
                def rows():
                    for i in range(40):
                        used.append(i)
                        yield f'{i:03}',{'text':'中文'*50,'n':i}
                writer.write_payload_records('wiki_content.json',rows(),metadata={'unknown_legal':{'x':2}})
                writer.commit()
                self.assertEqual(used,list(range(40)))
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.payload_metadata('wiki_content.json'),{'unknown_legal':{'x':2}})
                self.assertEqual(store.payload_item('wiki_content.json','039')['n'],39)
                self.assertEqual(store.read_stats()['detail_parts_opened'],1)
                self.assertEqual(len(list(store.iter_payload('wiki_content.json'))),40)
                report=store.verify_all()
                self.assertTrue(report['success'])
                declared={p.relative_to(root/'snapshot').as_posix()
                          for p in (root/'snapshot').rglob('part-*.json')}
                self.assertEqual(set(report['verified_parts']),declared)
                self.assertTrue(all(p.stat().st_size<=2048 for p in (root/'snapshot').rglob('part-*.json')))

    def test_byte_budget_counts_encoded_key_and_envelope(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=256,hard_bytes=512)
                with self.assertRaisesRegex(ValueError,'byte budget'):
                    writer.write_payload_records('wiki_content.json',iter([('键'*300,{})]),metadata={})
                self.assertFalse((root/'snapshot/manifest.json').exists())

    def test_document_adapter_keeps_noncollection_fields(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_payload('download_file_metadata.json',{'schema':1,'provenance':{'x':2},'entries':{}})
                writer.commit()
                self.assertEqual(CatalogStore(root/'snapshot').payload_metadata('download_file_metadata.json'),
                                 {'schema':1,'provenance':{'x':2}})

    def test_exact_order_of_array_indices_is_preserved_past_ten_records(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                original=[{'ordinal':i} for i in range(22)]
                writer.write_payload('ancillary-catalog.json',{'controls':original})
                writer.commit()
                actual=[value for key,value in CatalogStore(root/'snapshot').iter_payload('ancillary-catalog.json')]
                self.assertEqual(actual,original)

    def test_payload_failure_cannot_be_followed_by_a_committed_partial_snapshot(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                with self.assertRaises(ValueError):
                    writer.write_payload_records('wiki_content.json',iter([('duplicate',{}),('duplicate',{})]),metadata={})
                with self.assertRaisesRegex(ValueError,'failed'):
                    writer.commit()
                self.assertFalse((root/'snapshot/manifest.json').exists())

    def test_payload_owner_queries_do_not_open_unrelated_parts(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                spool.put('platform-meta','android',{'device':'android','source_registry':{}})
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=2048,hard_bytes=4096)
                writer.write_payload('download_file_metadata.json',{
                    'schema':1,'entries':{
                        'https://example.test/a':{'size':1},
                        'https://example.test/b':{'size':2}}})
                writer.write_payload('repair-report.json',{'adapters':{'x':{'applied':[{}]}}})
                writer.commit()
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.payload_item('download_file_metadata.json','https://example.test/a'),{'size':1})
                stats=store.read_stats()
                self.assertEqual(stats['unrelated_parts_parsed'],0)
                self.assertEqual(store.read_stats()['detail_parts_opened'],1)
                self.assertEqual(list(store.iter_payload('download_file_metadata.json')),
                                 [('https://example.test/a',{'size':1}),('https://example.test/b',{'size':2})])

    def test_large_single_payload_record_fails_without_truncation(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite',max_record_bytes=4096) as spool:
                spool.put('platform-meta','android',{'device':'android','source_registry':{}})
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=1024,hard_bytes=2048)
                with self.assertRaisesRegex(ValueError,'record byte budget'):
                    writer.write_payload('metadata.json',{'entries':{'owner':{'body':'x'*8000}}})


if __name__=='__main__':unittest.main()
