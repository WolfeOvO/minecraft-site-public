"""An interrupted namespace never becomes a committed or reusable snapshot."""
from pathlib import Path
import tempfile
import unittest

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore
from test_catalog_shards import version


class WriterResumeTests(unittest.TestCase):
    def test_manifest_install_is_atomic_and_interruption_can_resume(self):
        from unittest.mock import patch
        import os
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                writer=SnapshotWriter(destination,spool)
                writer.write_small_payload('settings.json',{'literal':'中文'})
                writer.checkpoint()
                with patch('minecraft.catalog.snapshot_io.os.link',side_effect=OSError('manifest install interrupted')):
                    with self.assertRaisesRegex(OSError,'manifest install interrupted'):
                        writer.commit()
                self.assertFalse((destination/'manifest.json').exists())
                self.assertFalse(any(p.name.startswith('.manifest.pending-') for p in destination.iterdir()))
                (destination/'.manifest.json.pending-crash').write_bytes(b'incomplete')
            with RecordSpool(state) as spool:
                SnapshotWriter.resume(destination,spool).commit()
            self.assertFalse((destination/'.manifest.json.pending-crash').exists())
            self.assertTrue(CatalogStore(destination).verify_all()['success'])

    def test_writer_rejects_symlinked_parent_before_writing_outside_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);destination=root/'snapshot';outside=root/'outside'
            outside.mkdir()
            with RecordSpool(root/'state.sqlite') as spool:
                writer=SnapshotWriter(destination,spool)
                (destination/'payloads').symlink_to(outside,target_is_directory=True)
                with self.assertRaises(ValueError):
                    writer.write_small_payload('settings.json',{'kept':True})
                self.assertEqual(list(outside.iterdir()),[])

    def test_independent_namespace_processes_resume_exact_committed_state(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);state=root/'state.sqlite';destination=root/'snapshot'
            with RecordSpool(state) as spool:
                row,registry=version('1.20.0')
                spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(destination,spool)
                writer.write_platform('android');writer.checkpoint()
            with self.assertRaises(ValueError):CatalogStore(destination)
            with RecordSpool(state) as spool:
                writer=SnapshotWriter.resume(destination,spool)
                writer.write_small_payload('settings.json',{'literal':'中文'})
                writer.checkpoint()
            with RecordSpool(state) as spool:
                writer=SnapshotWriter.resume(destination,spool)
                writer.commit()
            store=CatalogStore(destination)
            self.assertEqual(store.version('android',row['version_id']),row)
            self.assertEqual(store.small_payload('settings.json'),{'literal':'中文'})
            self.assertTrue(store.verify_all()['success'])
            with RecordSpool(state) as spool,self.assertRaises(ValueError):
                SnapshotWriter.resume(destination,spool)

    def test_changed_or_uncheckpointed_files_fail_without_touching_prior_namespaces(self):
        for damage in ('changed','unfinished','foreign-root'):
            with self.subTest(damage=damage),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);destination=root/'snapshot'
                with RecordSpool(root/'state.sqlite') as spool:
                    writer=SnapshotWriter(destination,spool)
                    writer.write_small_payload('settings.json',{'kept':True});writer.checkpoint()
                    if damage=='changed':(destination/'payloads/settings/value.json').write_text('wrong')
                    elif damage=='unfinished':
                        writer.write_small_payload('unfinished.json',{'partial':True})
                        spool.checkpoint()
                    else:destination.rename(root/'moved');destination=root/'moved'
                    with self.assertRaises(ValueError):SnapshotWriter.resume(destination,spool)
                    self.assertFalse((destination/'manifest.json').exists())


if __name__=='__main__':unittest.main()
