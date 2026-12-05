"""Platform emission writes one bounded page, not platform-sized text lists."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from minecraft.catalog.spool import RecordSpool
from minecraft.catalog.snapshot_writer import SnapshotWriter
from minecraft.catalog.store import CatalogStore
from minecraft.catalog.compile_records import compile_platform_records


class StreamedPagesTests(unittest.TestCase):
    def test_platform_and_group_index_use_summary_counts_without_reading_details(self):
        from minecraft.catalog.page_stream import emit_indexes
        from minecraft.catalog.projections import write_routes,write_listings
        from minecraft.pages import platform_page
        source={'device':'android','versions':[
            {'v':'1.19.0','device':'android','channel':'release','meta':{},'offers':[]},
            {'v':'1.18.0','device':'android','channel':'beta','meta':{},'offers':[]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={})
                versions=[row for _,row in spool.iter_items('platform:android')]
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android')
                write_routes('android',spool,writer);write_listings('android',spool,writer)
                writer.write_small_payload('update_names.json',{})
                writer.write_payload_records('latest-projections.json',iter([('android',{'release':None,'development':None})]),metadata={})
                writer.commit()
            # These fixture versions carry no package, so their pages are only
            # allowed through the reviewed route allowlist (WOLFE-70).
            allowed=frozenset({'download/android/1-19/1-19-0/index.html',
                               'download/android/1-18/1-18-0/index.html'})
            with patch('minecraft.pages.loads',return_value={}),patch('minecraft.pages.newest',return_value=None),patch(
                    'minecraft.pages.update_names',return_value={}),patch('minecraft.pages.update_links',return_value={}),patch(
                    'minecraft.pages.placeholder_routes',return_value=allowed):
                expected,others=platform_page('android',{'device':'android','versions':versions},{})
            store=CatalogStore(root/'snapshot')
            with patch.object(store,'version',side_effect=AssertionError('Summary page read a detail')):
                rows=list(emit_indexes('android',store,docs=root/'docs'))
            self.assertEqual((root/'docs/minecraft/android/index.md').read_text(),expected)
            self.assertEqual(len(rows),2)
            for rel,text in others:
                if '/groups/' in rel:self.assertEqual((root/'docs'/rel).read_text(),text)
            self.assertEqual(store.read_stats()['max_resident_parts'],1)

    def test_major_pages_stream_same_cards_and_placeholder_sections(self):
        from minecraft.catalog.page_stream import emit_majors
        from minecraft.catalog.projections import write_routes,write_listings
        from minecraft.pages import platform_page
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[
                {'source':'fixture','url':'https://example.test/a.apk','kind':'direct','scope':'file'}]},
            {'v':'1.20.1','device':'android','channel':'unknown','meta':{},'offers':[]},
            {'v':'1.20.2','device':'android','channel':'beta','meta':{'wiki_only':True},'offers':[]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={'fixture':{'label':'Fixture'}})
                versions=[row for _,row in spool.iter_items('platform:android')]
                writer=SnapshotWriter(root/'snapshot',spool);writer.write_platform('android')
                write_routes('android',spool,writer);write_listings('android',spool,writer)
                for name in ('update_names.json','wiki_artwork.json','wiki_update_links.json'):
                    writer.write_small_payload(name,{})
                writer.commit()
            allowed=frozenset({'download/android/1-20/1-20-1/index.html',
                               'download/android/1-20/1-20-2/index.html'})
            with patch('minecraft.pages.loads',return_value={}),patch('minecraft.pages.update_names',return_value={}),patch(
                    'minecraft.pages.update_links',return_value={}),patch(
                    'minecraft.pages.placeholder_routes',return_value=allowed):
                _,old=platform_page('android',{'device':'android','versions':versions},{})
            expected=dict(old)['download/android/1-20/index.md']
            store=CatalogStore(root/'snapshot')
            with patch.object(CatalogStore,'platform',side_effect=AssertionError('Whole platform forbidden')):
                rows=list(emit_majors('android',store,docs=root/'docs'))
            self.assertEqual(len(rows),1)
            self.assertEqual((root/'docs/download/android/1-20/index.md').read_text(),expected)

    def test_leaf_emission_matches_existing_renderer_and_yields_receipts_only(self):
        from minecraft.catalog.page_stream import emit_leaves
        from minecraft.catalog.projections import write_routes
        from minecraft.pages import version_page
        from minecraft.catalog.compile import version_identity
        source={'device':'android','versions':[
            {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[
                {'source':'fixture','url':'https://example.test/a.apk','scope':'file','kind':'direct'}]}]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            (data/'android.json').write_text(json.dumps(source))
            with RecordSpool(root/'state.sqlite') as spool:
                compile_platform_records('android',data,spool,registry={'fixture':{'label':'Fixture'}})
                writer=SnapshotWriter(root/'snapshot',spool)
                writer.write_platform('android');write_routes('android',spool,writer)
                writer.write_small_payload('update_names.json',{})
                writer.commit()
            store=CatalogStore(root/'snapshot')
            ident=version_identity('android',source['versions'][0])
            row=store.version('android',ident)
            expected=version_page('android','1.20','1.20',row,[])
            with patch.object(CatalogStore,'platform',side_effect=AssertionError('Whole platform forbidden')):
                receipts=list(emit_leaves('android',store,docs=root/'docs'))
            self.assertEqual(len(receipts),1)
            self.assertEqual(set(receipts[0]),{'route','bytes','sha256'})
            self.assertEqual(receipts[0]['route'],'download/android/1-20/1-20-0.md')
            self.assertEqual((root/'docs'/receipts[0]['route']).read_text(),expected)


if __name__=='__main__':unittest.main()
