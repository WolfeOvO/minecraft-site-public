"""V2 moves platform-level evidence but must never drop it."""
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.compile_records import compile_platform_records
from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore


class PlatformEvidenceTests(unittest.TestCase):
    def test_directory_audit_bindings_observations_and_digest_survive(self):
        from minecraft.catalog.projections import write_platform_evidence
        from minecraft.catalog.adapters import prepare_platform
        source={'device':'android','versions':[], 'directories':[
            {'branch':'1.20','release':'1.20.0','type':'APK(原版)',
             'offers':[{'source':'spectro','url':'https://example.test/unknown','scope':'directory'}]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            expected=prepare_platform('android',source,data)['directory_link_audit']
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('android');write_platform_evidence('android',spool,writer);writer.commit()
            actual=CatalogStore(root/'snapshot').payload_view('platform-evidence.android.json')
            self.assertEqual(actual['directory_link_audit'],expected)

    def test_directories_source_records_and_empty_collections_round_trip(self):
        from minecraft.catalog.projections import write_platform_evidence
        source={'device':'android','unknown_legal':{'retained':True},'versions':[],
                'directories':[], 'source_records':{'upstream':{'all':[1,2,3]}}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('android');write_platform_evidence('android',spool,writer);writer.commit()
            store=CatalogStore(root/'snapshot')
            self.assertEqual(store.payload_view('platform-evidence.android.json'),{
                'directories':[], 'source_records':{'upstream':{'all':[1,2,3]}}})
            self.assertEqual(store._v2().metadata('android')['unknown_legal'],{'retained':True})
            self.assertTrue(store.verify_all()['success'])


if __name__=='__main__':unittest.main()
