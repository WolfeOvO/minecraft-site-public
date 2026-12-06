"""Platform jobs have individual bounds and never prune sibling outputs."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class PlatformBuildJobsTests(unittest.TestCase):
    def test_v2_platform_job_emits_normalized_pages_without_whole_platform(self):
        import json, os
        from minecraft import build
        from minecraft.catalog.bounded_pipeline import compile_snapshot_v2
        from minecraft.catalog.store import CatalogStore
        from scripts.markdown_style import normalize_page
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir();project=root/'project'
            (project/'catalog').mkdir(parents=True)
            (project/'catalog/source-registry.json').write_text(json.dumps({
                'platform_sources':{'fixture':{'label':'Fixture'}},'ancillary_sources':{}}))
            (data/'android.json').write_text(json.dumps({'device':'android','versions':[
                {'v':'1.20.0','device':'android','channel':'release','meta':{},'offers':[
                    {'source':'fixture','url':'https://example.test/a.apk'}]}]}))
            for name in ('update_names.json','wiki_artwork.json','wiki_update_links.json',
                         'wiki_content.json','wiki_changelog.json','wiki_version_images.json',
                         'wiki_article_bindings.json','wiki_dates.json','wiki_history.json','wiki_pages.json'):
                (data/name).write_text('{}')
            (data/'wiki_version_images.json').write_text('{"pages":{}}')
            (data/'download_file_metadata.json').write_text('{"entries":{}}')
            compile_snapshot_v2(data,root/'snapshot',project=project,platforms=('android',))
            docs=root/'docs';stale=docs/'download/android/stale.md'
            stale.parent.mkdir(parents=True);stale.write_text('old')
            sibling=docs/'download/ios/keep.md';sibling.parent.mkdir();sibling.write_text('keep')
            with (patch.dict(os.environ,{'MINECRAFT_CATALOG':str(root/'snapshot')}),
                  patch.object(build,'DOCS',docs),patch.object(build,'_WRITTEN',set()),
                  patch.object(CatalogStore,'platform',side_effect=AssertionError('Whole platform forbidden')),
                  patch('minecraft.pages.loads',return_value={}),
                  patch('minecraft.pages.update_names',return_value={}),
                  patch('minecraft.pages.update_links',return_value={})):
                count=build.generate_platform('android',{})
            self.assertEqual(count,1)
            self.assertFalse(stale.exists());self.assertEqual(sibling.read_text(),'keep')
            for path in docs.rglob('*.md'):
                if path==sibling:continue
                text=path.read_text();self.assertEqual(text,normalize_page(text,path.relative_to(docs).as_posix()))
            self.assertTrue((docs/'minecraft/android/index.md').is_file())
            self.assertTrue((docs/'download/android/1-20/1-20-0.md').is_file())

    def test_prune_is_scoped_to_the_requested_platform(self):
        from minecraft import build
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder)
            stale = docs / 'download/android/obsolete.md'
            sibling = docs / 'download/ios/keep.md'
            for path in (stale, sibling):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# Existing')
            with patch.object(build, 'DOCS', docs), patch.object(build, '_WRITTEN', set()):
                build._prune_generated('android')
            self.assertFalse(stale.exists())
            self.assertTrue(sibling.is_file())

    def test_full_builder_invokes_every_platform_separately(self):
        from cloud.full_build import document_commands
        from minecraft.config import DEVICES
        commands = document_commands()
        self.assertEqual(commands[0], ('-m', 'minecraft.build', '--shared'))
        self.assertEqual(commands[1:], [('-m', 'minecraft.build', '--platform', dev) for dev in DEVICES])


if __name__ == '__main__':
    unittest.main()
