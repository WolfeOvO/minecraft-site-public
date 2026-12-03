"""Shared import preserves exact values while bounding nested collections."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore


class SharedInputTests(unittest.TestCase):
    def test_import_uses_declared_layout_and_normalized_wiki_owner_index(self):
        from minecraft.catalog.shared_inputs import write_shared_inputs
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            values={'update_names.json':{'bedrock':{'1.20':'足迹与故事'}},
                    'wiki_content.json':{'Java版Beta_1.8':{'blocks':[{'text':'中文'}]}},
                    'download_file_metadata.json':{'schema':1,'entries':{
                        'https://example.test/a?b=1&b=2':{'files':[{'name':str(i)} for i in range(300)]}}}}
            for name,value in values.items():(data/name).write_text(json.dumps(value))
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                receipt=write_shared_inputs(data,spool,writer,names=tuple(values))
                writer.commit()
            store=CatalogStore(root/'snapshot')
            self.assertEqual(store.small_payload('update_names.json'),values['update_names.json'])
            key=json.dumps(['wiki_content.json','Java版Beta 1.8'],ensure_ascii=False,separators=(',',':'))
            self.assertEqual(store.payload_item('wiki-lookup.json',key),'Java版Beta_1.8')
            actual=store.payload_view('download_file_metadata.json')['entries']['https://example.test/a?b=1&b=2']
            self.assertEqual([v for v in actual['files']],values['download_file_metadata.json']['entries']['https://example.test/a?b=1&b=2']['files'])
            self.assertEqual(set(receipt['namespaces']),set(values))

    def test_unknown_large_namespace_is_not_implicitly_registered(self):
        from minecraft.catalog.shared_inputs import write_shared_inputs
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'unknown.json').write_text('{"x":1}')
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(root/'snapshot',spool)
                with self.assertRaisesRegex(ValueError,'Unregistered'):
                    write_shared_inputs(data,spool,writer,names=('unknown.json',))
                self.assertFalse((root/'snapshot/manifest.json').exists())


if __name__=='__main__':unittest.main()
