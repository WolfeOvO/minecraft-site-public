"""Frozen embedded inputs must survive a clean build, not an ignored local tree."""
from pathlib import Path
from unittest.mock import patch
import json,shutil,tempfile,unittest

ROOT=Path(__file__).resolve().parents[1]


class EmbeddedInputTests(unittest.TestCase):
    def test_clean_assembly_contains_all_eight_data_inputs_and_honest_receipts(self):
        from cloud.embedded_inputs import install,audit
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir()
            result=install(ROOT,site)
            self.assertTrue(result['success'])
            data=site/'spectrollay/data/minecraft_repository'
            expected={'bedrock_main.json','bedrock_versions.json','database.xml','donors.json',
                      'education_main.json','messages.xml','reciprocal_links.json','status.xml'}
            self.assertEqual({p.name for p in data.iterdir()},expected)
            self.assertEqual((data/'education_main.json').read_bytes(),b'[]\n')
            self.assertEqual((data/'status.xml').read_bytes(),(ROOT/'cloud/embedded/spectrollay-status.xml').read_bytes())
            self.assertTrue(audit(site,root=ROOT)['success'])
            for name in ('spectrollay','bbk'):
                receipt=json.loads((site/name/'.cloud-source.json').read_text())
                self.assertEqual(receipt['kind'],'tracked-embedded-inputs')
                self.assertNotIn('run_id',receipt)
                self.assertNotIn('producer_commit',receipt)

    def test_missing_or_corrupt_runtime_data_and_foreign_identity_fail_closed(self):
        from cloud.embedded_inputs import install,audit
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            path=site/'spectrollay/data/minecraft_repository/bedrock_main.json'
            original=path.read_bytes();path.unlink()
            self.assertFalse(audit(site,root=ROOT)['success'])
            path.write_bytes(b'[]\n')
            self.assertFalse(audit(site,root=ROOT)['success'])
            path.write_bytes(original)
            identity=site/'spectrollay/.cloud-source.json'
            receipt=json.loads(identity.read_text());receipt['data_commit']='f'*40
            identity.write_text(json.dumps(receipt))
            self.assertFalse(audit(site,root=ROOT)['success'])

    def test_valid_data_with_a_changed_component_asset_cannot_reuse_its_receipt(self):
        from cloud.embedded_inputs import install,audit
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            script=site/'spectrollay/javascript/download_index_main.js'
            script.write_text(script.read_text()+'\n// changed after assembly\n')
            self.assertFalse(audit(site,root=ROOT)['success'])

    def test_changed_component_cannot_authorize_itself_by_reissuing_its_receipt(self):
        from cloud.embedded_inputs import install,audit,attest
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            component=site/'bbk'
            identity=json.loads((component/'.cloud-source.json').read_text())
            script=next((component/'assets').glob('*.js'))
            script.write_bytes(script.read_bytes()+b'\n// altered candidate\n')
            attest(component,identity)
            result=audit(site,root=ROOT)
            self.assertFalse(result['success'],result['failures'])

    def test_self_selected_refresh_identity_cannot_authorize_foreign_runtime_data(self):
        from cloud.embedded_inputs import install,audit,attest
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            component=site/'spectrollay'
            identity=json.loads((component/'.cloud-source.json').read_text())
            identity.update(kind='refreshed-embedded-inputs',commit='f'*40,data_commit='e'*40)
            (component/'data/minecraft_repository/bedrock_main.json').write_bytes(b'{}\n')
            attest(component,identity)
            result=audit(site,root=ROOT)
            self.assertFalse(result['success'],result['failures'])

    def test_independent_refresh_reference_accepts_only_the_second_build_bytes(self):
        from cloud.embedded_inputs import install,audit,attest
        from cloud.refresh_embedded import refresh_component
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            source=Path(folder)/'reference-source'
            shutil.copytree(site/'bbk',source)
            (source/'.cloud-source.json').unlink()
            script=next((source/'assets').glob('*.js'))
            script.write_bytes(script.read_bytes()+b'\n// independently refreshed fixture\n')
            def build(stage):shutil.copytree(source,stage,dirs_exist_ok=True)
            identity=json.loads((site/'bbk/.cloud-source.json').read_text())
            desired={k:v for k,v in identity.items()if k not in ('output_files','runtime_data_sha256','kind')}
            desired['commit']='f'*40
            result=refresh_component(site,'bbk',desired,build,attest_output=True)
            self.assertTrue(result['refreshed'],result)
            reference={'components':{
                'spectrollay':json.loads((site/'spectrollay/.cloud-source.json').read_text()),
                'bbk':result.get('reference')}}
            self.assertIsNotNone(reference['components']['bbk'],result)
            self.assertTrue(audit(site,root=ROOT,reference=reference)['success'])
            candidate=next((site/'bbk/assets').glob('*.js'))
            candidate.write_bytes(candidate.read_bytes()+b'\n// candidate-only mutation\n')
            attest(site/'bbk',reference['components']['bbk'])
            self.assertFalse(audit(site,root=ROOT,reference=reference)['success'])

    def test_full_and_legacy_build_paths_both_use_verified_assembly(self):
        import ast
        for filename in ('full_build.py','build.py'):
            tree=ast.parse((ROOT/'cloud'/filename).read_text())
            imports=[n for n in ast.walk(tree)if isinstance(n,ast.ImportFrom)
                     and n.module=='cloud.embedded_inputs']
            self.assertTrue(imports,filename+' must not bypass the embedded data installer')

    def test_actual_static_failure_blocks_audit_and_transaction_sealing(self):
        import cloud.audit_catalog as api
        from cloud.embedded_inputs import install,attest
        from cloud.seal_catalog import seal
        from catalog_release_fixture import fixture
        with tempfile.TemporaryDirectory()as folder:
            root,tx=fixture(folder);build=root/'build';projected=build/'full/projected'
            install(ROOT,projected/'mc')
            component=projected/'mc/bbk'
            identity=json.loads((component/'.cloud-source.json').read_text())
            script=next((component/'assets').glob('*.js'))
            script.write_bytes(script.read_bytes()+b'\n// after assembly\n')
            attest(component,identity)
            reports={name:{'success':True}for name in ('static-audit.json','all-source-audit.json',
                                                      'compatibility-audit.json','content-audit.json')}
            # Unrelated catalog/source checks use a tiny fixture. The embedded
            # audit, shipped JS process, failed receipt and real sealer execute.
            with patch.object(api,'audit_site',return_value={'success':True}),\
                 patch('minecraft.catalog.acceptance.audit_all',return_value=reports),\
                 patch('cloud.published_assets.audit',return_value={'success':True}):
                with self.assertRaisesRegex(ValueError,'static-audit.json'):
                    api.run(build/'canonical',projected,build)
            receipt=json.loads((build/'static-audit.json').read_text())
            self.assertFalse(receipt['success'])
            self.assertFalse(receipt['embedded_runtime']['success'])
            with self.assertRaisesRegex(ValueError,'static-audit.json'):
                seal(root,build/'canonical',commit='c'*40,run_id='456',base='b'*40)

    def test_formal_static_audit_includes_embedded_runtime_failures(self):
        import ast
        tree=ast.parse((ROOT/'cloud/audit_catalog.py').read_text())
        self.assertTrue(any(isinstance(n,ast.ImportFrom)and n.module=='cloud.embedded_inputs'
                            for n in ast.walk(tree)))

    def test_actual_shipped_javascript_fetches_only_present_parseable_data(self):
        import subprocess
        from cloud.embedded_inputs import install
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            run=lambda:subprocess.run(['node',str(ROOT/'cloud/embedded_runtime.mjs'),str(site)],
                                      capture_output=True,text=True,timeout=15)
            result=run();self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            receipt=json.loads(result.stdout)
            self.assertEqual(len(receipt['rows']),4)
            self.assertTrue(receipt['success'])
            (site/'spectrollay/data/minecraft_repository/bedrock_main.json').unlink()
            result=run();self.assertNotEqual(result.returncode,0)
            self.assertFalse(json.loads(result.stdout)['success'])

    def test_shipped_javascript_rejects_parseable_but_unusable_version_data(self):
        import subprocess
        from cloud.embedded_inputs import install
        with tempfile.TemporaryDirectory()as folder:
            site=Path(folder)/'mc';site.mkdir();install(ROOT,site)
            (site/'spectrollay/data/minecraft_repository/bedrock_main.json').write_bytes(b'{}\n')
            result=subprocess.run(['node',str(ROOT/'cloud/embedded_runtime.mjs'),str(site)],
                                  capture_output=True,text=True,timeout=15)
            self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
            report=json.loads(result.stdout)
            row=next(r for r in report['rows']if r['name']=='bedrock-directory')
            self.assertFalse(row['success'])
            self.assertTrue(any('forEach'in message for message in row['failures']),row)


if __name__=='__main__':unittest.main()
