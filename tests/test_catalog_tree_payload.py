"""Nested payload traversal cannot silently reassemble collection-sized values."""
from pathlib import Path
from collections.abc import Mapping, Sequence
import json
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.json_spool import JsonSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore


class TreePayloadTests(unittest.TestCase):
    def test_materialize_is_explicitly_bounded_and_never_joins_oversized_tree(self):
        from minecraft.catalog.tree_payload import materialize
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'input.json'
            original={'rows':[{'literal':'中文'*30,'n':i} for i in range(30)]}
            source.write_text(json.dumps(original))
            with RecordSpool(root/'state.sqlite') as spool:
                tree=JsonSpool(spool);node=tree.import_file('input',source)
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=2048,hard_bytes=4096)
                writer.write_tree_payload('metadata.json',tree,node,leaf_bytes=128);writer.commit()
            value=CatalogStore(root/'snapshot').payload_view('metadata.json')
            with self.assertRaisesRegex(ValueError,'budget'):materialize(value,max_bytes=256)
            self.assertEqual(materialize(value['rows'][0],max_bytes=256),original['rows'][0])

    def test_nested_exact_queries_preserve_types_and_original_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'input.json'
            url='https://example.test/a.b?x=1&x=2'
            original={'entries':{url:{'files':[{'ordinal':i,'n':2**80} for i in range(300)]}},
                      'unknown':['中文𠀀',True,None,-0.0],'empty':{}}
            source.write_text(json.dumps(original,ensure_ascii=False))
            with RecordSpool(root/'state.sqlite') as spool:
                tree=JsonSpool(spool);node=tree.import_file('input',source)
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=2048,hard_bytes=4096)
                writer.write_tree_payload('metadata.json',tree,node,leaf_bytes=512)
                writer.commit()
            store=CatalogStore(root/'snapshot')
            data=store.payload_view('metadata.json')
            self.assertIsInstance(data,Mapping)
            files=data['entries'][url]['files']
            self.assertIsInstance(files,Sequence)
            self.assertEqual(files[299],{'ordinal':299,'n':2**80})
            self.assertEqual(data['unknown'],original['unknown'])
            self.assertEqual(data['empty'],{})
            self.assertEqual(list(data),list(original))
            self.assertEqual([row for row in files],original['entries'][url]['files'])
            with self.assertRaises(KeyError):data['entries'][url+' ']
            with self.assertRaises(ValueError):store.payload('metadata.json')
            self.assertLessEqual(store.read_stats()['max_resident_parts'],1)
            self.assertTrue(store.verify_all()['success'])

    def test_single_exact_lookup_does_not_parse_unrelated_sibling_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'input.json'
            path.write_text(json.dumps({'items':{str(i):{'text':'x'*600,'n':i} for i in range(30)}}))
            with RecordSpool(root/'state.sqlite') as spool:
                tree=JsonSpool(spool);node=tree.import_file('input',path)
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=2048,hard_bytes=4096)
                writer.write_tree_payload('metadata.json',tree,node,leaf_bytes=1024)
                writer.commit()
            store=CatalogStore(root/'snapshot')
            one=store.payload_view('metadata.json')['items']['29']
            self.assertEqual(one['n'],29)
            self.assertLessEqual(store.read_stats()['detail_parts_opened'],3)
            self.assertEqual(store.read_stats()['unrelated_parts_parsed'],0)


if __name__=='__main__':unittest.main()
