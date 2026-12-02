"""V2 snapshots expose bounded record queries, never platform reassembly."""
from pathlib import Path
import importlib.util
import json
import tempfile
import unittest
from typing import Any

from minecraft.catalog.compile import compile_document
from minecraft.catalog.presentation import plan_version
from minecraft.catalog.spool import RecordSpool


def version(raw, platform='android'):
    document = compile_document({'device':platform,'versions':[{
        'v':raw,'device':platform,'channel':'release','offers':[{
            'source':'fixture','url':'https://example.test/'+raw+'?a=1&a=2'}]}]},
        {'fixture':{'label':'Fixture'}})
    row = document['versions'][0]
    row['presentation'] = plan_version(row,document['source_registry'])
    return row, document['source_registry']


class CatalogShardTests(unittest.TestCase):
    def test_serialization_is_canonical_even_when_spool_keeps_source_key_order(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        def reversed_keys(value) -> Any:
            if isinstance(value,dict):return {key:reversed_keys(value[key]) for key in reversed(value)}
            if isinstance(value,list):return [reversed_keys(item) for item in value]
            return value
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);outputs=[]
            for number in range(2):
                with RecordSpool(root/('state'+str(number)+'.sqlite')) as spool:
                    row,registry=version('1.20.0')
                    if number:row=reversed_keys(row)
                    spool.put('platform:android',row['version_id'],row)
                    spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                    writer=SnapshotWriter(root/str(number),spool);writer.write_platform('android');writer.commit()
                outputs.append({p.relative_to(root/str(number)).as_posix():p.read_bytes()
                                for p in (root/str(number)).rglob('*') if p.is_file()})
            self.assertEqual(outputs[0],outputs[1])

    def test_platform_failure_also_poisoned_commit(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                row,registry=version('unknown-format')
                spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool)
                with self.assertRaises(ValueError):writer.write_platform('android')
                with self.assertRaisesRegex(ValueError,'failed'):writer.commit()

    def test_reader_pins_original_manifest_bytes_before_later_open(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.snapshot_reader import ShardedReader

        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                spool.put('platform-meta','stardew',{'device':'stardew','source_registry':{}})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('stardew');manifest=writer.commit()
                original=(root/'snapshot/manifest.json').read_bytes()
                from minecraft.catalog.compile import digest
                replacement=dict(manifest,platforms={})
                replacement.pop('revision');replacement['revision']=digest(replacement)
                (root/'snapshot/manifest.json').write_text(json.dumps(replacement))
                with self.assertRaises(ValueError):
                    ShardedReader(root/'snapshot',manifest,manifest_bytes=original)

    def test_complete_audit_checks_dangling_members_from_sealed_files_not_spool(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        from minecraft.catalog.compile import digest
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                row,registry=version('1.20.0')
                spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                w=SnapshotWriter(root/'snapshot',spool);w.write_platform('android');w.commit()
            # Malicious but self-consistent byte hashes cannot waive semantics.
            folder=root/'snapshot'
            manifest=json.loads((folder/'manifest.json').read_text())
            index_path=folder/manifest['platforms']['android']['file']
            index=json.loads(index_path.read_text());part_path=folder/index['parts'][0]['file']
            part=json.loads(part_path.read_text())
            part['versions'][0]['catalog_view']={'member_ids':['version:'+'a'*64]}
            def seal(path,value):
                body=(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode();path.write_bytes(body)
                return {'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}
            index['parts'][0].update(seal(part_path,part))
            manifest['platforms']['android'].update(seal(index_path,index))
            manifest.pop('revision');manifest['revision']=digest(manifest);seal(folder/'manifest.json',manifest)
            with self.assertRaisesRegex(ValueError,'Dangling'):
                CatalogStore(folder).verify_all()

    def test_two_open_iterations_cannot_misreport_resident_parts_after_return(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                row,registry=version('1.20.0')
                spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android');writer.commit()
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.version('android',row['version_id']),row)
                self.assertEqual(store.read_stats()['resident_parts'],0)
                one=store.iter_versions('android');two=store.iter_versions('android')
                next(one);next(two)
                self.assertEqual(store.read_stats()['resident_parts'],2)
                three=store.iter_versions('android')
                with self.assertRaises(ValueError):next(three)
                one.close();two.close()
                self.assertEqual(store.read_stats()['resident_parts'],0)

    def test_commit_refuses_unindexed_files_and_dangling_release_members(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        for damaged in ('extra','dangling'):
            with self.subTest(damaged=damaged),tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                with RecordSpool(root/'spool.sqlite') as spool:
                    row,registry=version('1.20.0')
                    if damaged=='dangling':
                        row['catalog_view']={'member_ids':['version:'+'a'*64]}
                    spool.put('platform:android',row['version_id'],row)
                    spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                    writer=SnapshotWriter(root/'snapshot',spool)
                    writer.write_platform('android')
                    if damaged=='extra':(root/'snapshot/unindexed.json').write_text('{}')
                    with self.assertRaises(ValueError):writer.commit()
                    self.assertFalse((root/'snapshot/manifest.json').exists())

    def test_summary_and_targeted_record_share_sealed_snapshot(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.catalog.snapshot_writer'),
                             'Immutable shard writer has not been implemented')
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                originals={}
                for raw in ('1.18.1','1.19.0','1.20.0.01 [MCARC trial]'):
                    row,registry=version(raw)
                    originals[row['version_id']]=row
                    spool.put('platform:android',row['version_id'],row)
                spool.put('platform-meta','android',{'device':'android','source_registry':registry})
                writer=SnapshotWriter(root/'snapshot',spool,target_bytes=4096,hard_bytes=8192)
                writer.write_platform('android')
                writer.commit()
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.summary('android')['count'],3)
                self.assertEqual(store.read_stats()['detail_parts_opened'],0)
                self.assertEqual(store.version('android',row['version_id']),row)
                self.assertEqual(store.read_stats()['detail_parts_opened'],1)
                with self.assertRaisesRegex(ValueError,'bounded'):
                    store.platform('android')
                self.assertEqual({v['version_id']:v for v in store.iter_versions('android')},originals)
                self.assertEqual([v['v'] for v in store.iter_versions('android',series='1.18')],['1.18.1'])
                manifest=json.loads((root/'snapshot/manifest.json').read_text())
                self.assertEqual(manifest['schema_version'],2)
                self.assertTrue(store.verify_all()['success'])

    def test_empty_platform_is_explicit(self):
        from minecraft.catalog.snapshot_writer import SnapshotWriter
        from minecraft.catalog.store import CatalogStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with RecordSpool(root/'spool.sqlite') as spool:
                spool.put('platform-meta','stardew',{'device':'stardew','source_registry':{}})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('stardew');writer.commit()
                store=CatalogStore(root/'snapshot')
                self.assertEqual(store.summary('stardew')['count'],0)
                self.assertEqual(list(store.iter_versions('stardew')),[])
                with self.assertRaises(KeyError):store.version('stardew','missing')


if __name__=='__main__':unittest.main()
