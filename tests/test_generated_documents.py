"""Generated Markdown lives under build/, never in the authoring tree."""
from pathlib import Path
from types import SimpleNamespace
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class GeneratedDocumentTests(unittest.TestCase):
    def test_staging_copies_only_authored_pages_and_static_assets(self):
        from cloud.document_inputs import prepare_documents
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            files={'docs/download/android/0-10/a0-10-0-b9.md':'OLD DOWNLOAD',
                   'docs/minecraft/android/index.md':'OLD PLATFORM',
                   'docs/resources/forge/index.md':'OLD RESOURCE',
                   'docs/server/paper/index.md':'OLD SERVER',
                   'docs/minecraft/help/index.md':'HANDWRITTEN HELP',
                   'docs/changelog.md':'HANDWRITTEN HISTORY',
                   'docs/tags.md':'TAG PLACEHOLDER',
                   'docs/assets/ore/versions.css':'CSS',
                   'docs/img/logo.svg':'SVG'}
            for name,body in files.items():
                target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(body)
            destination=root/'build/full/docs'
            prepare_documents(root,destination)
            actual={p.relative_to(destination).as_posix():p.read_text()
                    for p in destination.rglob('*')if p.is_file()}
            self.assertEqual(actual,{'minecraft/help/index.md':'HANDWRITTEN HELP',
                                     'changelog.md':'HANDWRITTEN HISTORY','tags.md':'TAG PLACEHOLDER',
                                     'assets/ore/versions.css':'CSS','img/logo.svg':'SVG'})
            self.assertEqual((root/'docs/download/android/0-10/a0-10-0-b9.md').read_text(),'OLD DOWNLOAD')
            with self.assertRaises((ValueError,FileExistsError)):
                prepare_documents(root,destination)

    def test_generator_uses_explicit_build_only_markdown_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            destination=Path(folder)/'build/docs'
            env={**os.environ,'MINECRAFT_DOCS':str(destination)}
            body='from minecraft.build import _write; _write("download/test/example.md", "# Test\\n")'
            subprocess.run([sys.executable,'-c',body],env=env,check=True,capture_output=True,text=True)
            self.assertTrue((destination/'download/test/example.md').is_file())

    def test_native_builder_reads_the_staged_docs_not_checkout_zombies(self):
        from cloud.full_build import native_inputs
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'docs').mkdir();(root/'build').mkdir()
            (root/'docs/changelog.md').write_text('OLD')
            (root/'mkdocs.zpreview.gen.yml').write_text('site_name: Test\nnav: []\n')
            staged=root/'build/docs';staged.mkdir();(staged/'changelog.md').write_text('STAGED')
            run=root/'build/full';run.mkdir()
            with patch('cloud.full_build.ROOT',root):
                native_inputs(run,SimpleNamespace(pages=(),base='/gamelib'),docs=staged)
            self.assertEqual((run/'native-docs/changelog.md').read_text(),'STAGED')

    def test_ore_assets_come_from_real_sources_when_docs_are_staged(self):
        from minecraft.ore.build import build_ore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);docs=root/'build/full/docs';docs.mkdir(parents=True)
            source=root/'docs/assets/ore/ore.css';source.parent.mkdir(parents=True)
            source.write_text('REAL CSS')
            with patch('minecraft.ore.build.iter_jobs',return_value=iter(())),\
                 patch('minecraft.ore.navigation.load',return_value={}):
                receipt=build_ore(docs,root/'out',root/'baseline',root/'evidence',source_root=root)
            self.assertTrue(receipt.success)
            self.assertEqual([p.read_text()for p in (root/'out/assets/ore').glob('ore.*.css')],['REAL CSS'])


if __name__=='__main__':unittest.main()
