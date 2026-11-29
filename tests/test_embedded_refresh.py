"""Embedded updates must be transactional and preserve unrelated pages."""
import importlib
import json
from pathlib import Path
import tempfile
import unittest


class EmbeddedRefreshTests(unittest.TestCase):
    def test_nested_template_project_root_comment_uses_component_root(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);page=root/'download/java/index.html';page.parent.mkdir(parents=True)
            page.write_text('<html><head><base href="../"><!-- 项目根路径 -->'
                            '<link href="./stylesheet/public_style.css" rel="stylesheet"></head></html>')
            api.project(root,'spectrollay')
            self.assertIn('href="/spectrollay/stylesheet/public_style.css"',page.read_text())
            self.assertNotIn('/spectrollay/download/stylesheet/',page.read_text())

    def test_deep_html_honors_its_base_and_keeps_all_assets_same_origin(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'home').mkdir()
            page=root/'home/bedrock_edition.html'
            page.write_text('<html><head><base href="../"><script src="./library/lazyLoadImage.js"></script>'
                            '<link rel="stylesheet" href="./stylesheet/editions.css"></head>'
                            '<body><a href="./download/bedrock/">open</a></body></html>')
            api.project(root,'spectrollay')
            result=page.read_text()
            self.assertIn('<base href="/spectrollay/">',result)
            self.assertIn('src="/spectrollay/library/lazyLoadImage.js"',result)
            self.assertIn('href="/spectrollay/stylesheet/editions.css"',result)
            self.assertNotIn('game.wolfeovo.top',result)
            self.assertNotIn('/spectrollay/home/library/',result)

    def test_legacy_embedded_root_is_projected_without_inserting_minecraft_prefix(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'javascript').mkdir()
            script=root/'javascript/public_define.js'
            script.write_text("let rootPath = '/gamelib/minecraft/spectrollay';\nlet data = rootPath + '/data';")
            api.project(root,'spectrollay')
            self.assertIn("rootPath = '/spectrollay'",script.read_text())
            self.assertNotIn("'/minecraft/spectrollay'",script.read_text())

    def test_unchanged_upstream_probe_avoids_downloading_or_rebuilding_site(self):
        api=importlib.import_module('cloud.refresh_embedded')
        current={'spectrollay':{'commit':'a'*40,'data_commit':'b'*40,'patch_sha256':'c'*64},
                 'bbk':{'commit':'d'*40,'patch_sha256':'e'*64}}
        self.assertFalse(api.needs_refresh(current,current))
        changed=dict(current,bbk=dict(current['bbk'],commit='f'*40))
        self.assertTrue(api.needs_refresh(current,changed))
        self.assertTrue(api.needs_refresh({},current))
        attested={name:{**row,'kind':'refreshed-embedded-inputs','output_files':{'index.html':'e'*64}}
                  for name,row in current.items()}
        self.assertFalse(api.needs_refresh(attested,current))

    def test_component_failure_leaves_previous_tree_and_main_site_untouched(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory() as folder:
            site=Path(folder)/'site';(site/'spectrollay').mkdir(parents=True)
            (site/'index.html').write_text('unrelated main page')
            (site/'spectrollay/index.html').write_text('complete previous mirror')
            def failed(stage):
                (stage/'index.html').write_text('partial refresh')
                raise ValueError('upstream changed')
            result=api.refresh_component(site,'spectrollay',{'commit':'a'*40},failed)
            self.assertFalse(result['refreshed'])
            self.assertEqual((site/'spectrollay/index.html').read_text(),'complete previous mirror')
            self.assertEqual((site/'index.html').read_text(),'unrelated main page')
            self.assertFalse(list(site.glob('.embedded-*')))

    def test_verified_component_is_replaced_and_identical_probe_skips_build(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory() as folder:
            site=Path(folder)/'site';(site/'bbk').mkdir(parents=True)
            (site/'bbk/index.html').write_text('old')
            (site/'index.html').write_text('unchanged')
            inputs={'commit':'b'*40,'patch_sha256':'c'*64}
            def build(stage):
                (stage/'index.html').write_text('<html>new real fixture</html>')
                (stage/'LICENSE').write_text('original license')
            result=api.refresh_component(site,'bbk',inputs,build)
            self.assertTrue(result['refreshed'])
            self.assertEqual(json.loads((site/'bbk/.cloud-source.json').read_text()),inputs)
            self.assertEqual((site/'index.html').read_text(),'unchanged')
            def unexpected(stage):raise AssertionError('unchanged upstream must not rebuild')
            replay=api.refresh_component(site,'bbk',inputs,unexpected)
            self.assertEqual(replay['state'],'unchanged')

    def test_attested_refresh_does_not_skip_a_component_with_missing_output(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder);inputs={'commit':'b'*40}
            calls=[]
            def build(stage):
                calls.append(stage)
                (stage/'index.html').write_text('complete component')
                (stage/'LICENSE').write_text('original license')
            first=api.refresh_component(site,'bbk',inputs,build,attest_output=True)
            self.assertTrue(first['refreshed'])
            (site/'bbk/index.html').unlink()
            second=api.refresh_component(site,'bbk',inputs,build,attest_output=True)
            self.assertTrue(second['refreshed'],second)
            self.assertEqual(len(calls),4)
            self.assertEqual((site/'bbk/index.html').read_text(),'complete component')

    def test_nondeterministic_embedded_build_cannot_replace_previous_component(self):
        api=importlib.import_module('cloud.refresh_embedded')
        with tempfile.TemporaryDirectory() as folder:
            site=Path(folder)/'site';(site/'bbk').mkdir(parents=True)
            (site/'bbk/index.html').write_text('previous')
            calls=[]
            def build(stage):
                calls.append(stage)
                (stage/'index.html').write_text('build '+str(len(calls)))
                (stage/'LICENSE').write_text('original license')
            result=api.refresh_component(site,'bbk',{'commit':'b'*40},build)
            self.assertFalse(result['refreshed'])
            self.assertEqual(len(calls),2)
            self.assertEqual((site/'bbk/index.html').read_text(),'previous')

    def test_reproducibility_receipt_cannot_credit_changes_outside_embedded_roots(self):
        api=importlib.import_module('cloud.refresh_embedded')
        before={'mc':{'index.html':'a'*64,'bbk/index.html':'b'*64},
                'game':{'index.html':'c'*64},'svdl':{'index.html':'d'*64}}
        after={**before,'mc':{**before['mc'],'bbk/index.html':'e'*64}}
        components={'bbk':{'refreshed':True,'reproducible':True}}
        receipt=api.reproducibility_receipt(before,after,components,'f'*64)
        self.assertTrue(receipt['success'])
        after['mc']['index.html']='0'*64
        with self.assertRaises(ValueError):
            api.reproducibility_receipt(before,after,components,'f'*64)


if __name__=='__main__':unittest.main()
