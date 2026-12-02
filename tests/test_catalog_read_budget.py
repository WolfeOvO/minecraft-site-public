"""V2 parsed-part cache is bounded and never authorizes changed bytes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore
from test_catalog_shards import version


class ReadBudgetTests(unittest.TestCase):
    def test_watcher_unavailable_or_overflow_forces_descriptor_read(self):
        from minecraft.catalog.file_identity import FileIdentities
        for unavailable in (True,False):
            with self.subTest(unavailable=unavailable),tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                with RecordSpool(root/'state.sqlite') as spool:
                    row,registry=version('1.20.0');spool.put('platform:android',row['version_id'],row)
                    spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                    writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android');writer.commit()
                store=CatalogStore(root/'snapshot');store.version('android',row['version_id'])
                before=store.read_stats()
                watcher=store._v2()._identities.watcher
                if unavailable:
                    watcher.close()
                    store.version('android',row['version_id'])
                else:
                    with patch.object(watcher,'drain',return_value=True):
                        store.version('android',row['version_id'])
                self.assertGreater(store.read_stats()['bytes_read'],before['bytes_read'])
                part=next((root/'snapshot/platforms/android/series').glob('*.json'))
                part.write_bytes(part.read_bytes().replace(b'example.test',b'example.fail'))
                with self.assertRaises(ValueError):store.version('android',row['version_id'])

    def test_repeated_owner_query_does_not_reread_unchanged_detail_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                row,registry=version('1.20.0');spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android');writer.commit()
            store=CatalogStore(root/'snapshot');store.version('android',row['version_id'])
            before=store.read_stats()
            store.version('android',row['version_id'])
            after=store.read_stats()
            self.assertEqual(after['bytes_read'],before['bytes_read'])

    def test_repeated_owner_queries_parse_one_part_and_reject_same_size_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                row,registry=version('1.20.0')
                spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android');writer.commit()
            store=CatalogStore(root/'snapshot')
            first=store.version('android',row['version_id']);before=store.read_stats()
            first['offers'].clear()
            self.assertEqual(store.version('android',row['version_id']),row)
            after=store.read_stats()
            self.assertEqual(after['detail_parts_opened'],before['detail_parts_opened'])
            self.assertGreater(after['cache_hits'],before['cache_hits'])
            self.assertLessEqual(after['cached_part_bytes'],32*1024**2)
            part=next((root/'snapshot/platforms/android/series').glob('*.json'))
            part.write_bytes(part.read_bytes().replace(b'example.test',b'example.fail'))
            with self.assertRaises(ValueError):store.version('android',row['version_id'])

    def test_cache_hit_still_rejects_replaced_parent_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'state.sqlite') as spool:
                row,registry=version('1.20.0');spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android');writer.commit()
            store=CatalogStore(root/'snapshot');store.version('android',row['version_id'])
            parent=root/'snapshot/platforms/android/series';other=root/'outside';parent.rename(other)
            parent.symlink_to(other,target_is_directory=True)
            with self.assertRaises(ValueError):store.version('android',row['version_id'])


if __name__=='__main__':unittest.main()
