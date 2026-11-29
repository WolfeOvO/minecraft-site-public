"""Publication cannot bypass the canonical revision and complete audit receipts."""
from pathlib import Path
import hashlib,json,tempfile,unittest


class CatalogReleaseContractTests(unittest.TestCase):
    def test_legacy_success_booleans_are_not_a_publishable_contract(self):
        from cloud.catalog_contract import require_transaction
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'transaction.json').write_text(json.dumps({'success':True,'commit':'a'*40,'run_id':'123'}))
            (root/'verification.json').write_text(json.dumps({'success':True}))
            with self.assertRaises(ValueError):require_transaction(root)

    def test_all_writing_workflows_share_one_publish_concurrency(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        for name in ('full-cloud-chain.yml','refresh-embedded.yml','publish-cloud-transaction.yml',
                     'prepare-cloud-output.yml','finalize-cloud-publication.yml'):
            document=yaml.load((root/'.github/workflows'/name).read_text(),Loader=yaml.BaseLoader)
            self.assertEqual(document['concurrency']['group'],'complete-game-cloud-chain',name)

    def test_failed_or_foreign_audit_cannot_be_sealed(self):
        from cloud.catalog_contract import require_audits,REQUIRED_AUDITS
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);revision='a'*64
            for name in REQUIRED_AUDITS:
                (root/name).write_text(json.dumps({'success':True,'revision':revision}))
            self.assertEqual(set(require_audits(root,revision)),set(REQUIRED_AUDITS))
            (root/'all-source-audit.json').write_text(json.dumps({'success':False,'revision':revision}))
            with self.assertRaises(ValueError):require_audits(root,revision)
            (root/'all-source-audit.json').write_text(json.dumps({'success':True,'revision':'b'*64}))
            with self.assertRaises(ValueError):require_audits(root,revision)

    def test_empty_revision_is_not_an_audit_identity(self):
        from cloud.catalog_contract import require_audits,REQUIRED_AUDITS
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in REQUIRED_AUDITS:
                (root/name).write_text(json.dumps({'success':True,'revision':''}))
            with self.assertRaises(ValueError):require_audits(root,'')

    def test_symlinked_audit_is_not_a_run_private_receipt(self):
        from cloud.catalog_contract import require_audits,REQUIRED_AUDITS
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);build=root/'build';build.mkdir();revision='a'*64
            for name in REQUIRED_AUDITS:
                (build/name).write_text(json.dumps({'success':True,'revision':revision}))
            (root/'outside.json').write_text(json.dumps({'success':True,'revision':revision}))
            (build/'all-source-audit.json').unlink()
            (build/'all-source-audit.json').symlink_to(root/'outside.json')
            with self.assertRaises(ValueError):require_audits(build,revision)

    def test_every_publication_boundary_requires_the_v2_transaction(self):
        import ast
        root=Path(__file__).resolve().parents[1]
        for name,function in (('publish_branch.py','main'),('restore_transaction.py','restore'),
                              ('bundle_transaction.py','seal')):
            tree=ast.parse((root/'cloud'/name).read_text())
            target=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name==function)
            calls=[node.func.id for node in ast.walk(target) if isinstance(node,ast.Call)
                   and isinstance(node.func,ast.Name)]
            self.assertIn('require_transaction',calls,name)

    def test_no_ready_catalog_release_is_not_a_bootstrap_fallback(self):
        from cloud.select_state import select_rows
        with self.assertRaises(ValueError):select_rows([])

    def test_canonical_archive_must_match_its_manifest_not_just_transaction_hash(self):
        from cloud.catalog_contract import require_transaction,sha
        from catalog_release_fixture import fixture,write_json
        with tempfile.TemporaryDirectory() as folder:
            root,tx=fixture(folder);build=root/'build'
            require_transaction(build)
            (build/'catalog-state.tar.gz').write_bytes(b'not a catalog archive')
            tx['catalog_state_sha256']=sha(build/'catalog-state.tar.gz')
            write_json(build/'transaction.json',tx)
            with self.assertRaises(ValueError):require_transaction(build)

    def test_catalog_manifest_cannot_traverse_the_archive_namespace(self):
        from cloud.catalog_contract import require_transaction
        from catalog_release_fixture import fixture,write_json
        with tempfile.TemporaryDirectory() as folder:
            root,tx=fixture(folder);build=root/'build'
            manifest=json.loads((build/'catalog-manifest.json').read_text())
            manifest['platforms']['ios']['file']='../ios.json'
            write_json(build/'catalog-manifest.json',manifest)
            with self.assertRaises(ValueError):require_transaction(build)

    def test_legacy_prepare_workflow_cannot_write_an_output_branch(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/prepare-cloud-output.yml').read_text(),Loader=yaml.BaseLoader)
        self.assertEqual(workflow['permissions']['contents'],'read')
        self.assertNotIn('git push',json.dumps(workflow))

    def test_branch_publisher_cannot_mark_an_unverified_deployment_ready(self):
        root=Path(__file__).resolve().parents[1]
        text=(root/'cloud/publish_branch.py').read_text()
        self.assertNotIn("ready_path=",text)
        self.assertIn("'--draft'",text)
        self.assertLess(text.index("'release','create'"),text.index("'--force-with-lease=refs/heads/'"))

    def test_finalizer_checks_out_source_not_static_output_on_check_run(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/finalize-cloud-publication.yml').read_text(),Loader=yaml.BaseLoader)
        checkout=workflow['jobs']['finalize']['steps'][0]
        self.assertEqual(checkout['with']['ref'],'${{ github.event.repository.default_branch }}')

    def test_finalizer_installs_the_catalog_validation_dependencies_before_readback(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/finalize-cloud-publication.yml').read_text(),Loader=yaml.BaseLoader)
        steps=workflow['jobs']['finalize']['steps']
        install=next((i for i,s in enumerate(steps)if 'pip install -r cloud/requirements.txt'in s.get('run','')),None)
        load=next(i for i,s in enumerate(steps)if 'from cloud.select_state import REQUIRED_ASSETS'in s.get('run',''))
        self.assertIsNotNone(install,'Catalog transaction validation imports jsonschema on a fresh hosted runner')
        assert install is not None
        self.assertLess(install,load)

    def test_normal_workflow_has_no_html_repair_or_previous_page_input(self):
        root=Path(__file__).resolve().parents[1]
        for name in ('full-cloud-chain.yml','publish-cloud-transaction.yml','refresh-embedded.yml'):
            text=(root/'.github/workflows'/name).read_text()
            self.assertNotIn('reconcile_channels.py',text,name)
            self.assertNotIn('--previous',text,name)
            self.assertNotIn('bootstrap/live.tar.gz',text,name)

    def test_maintenance_blocks_scheduled_writers_but_not_manual_cutover(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        for name,job in (('full-cloud-chain.yml','build'),('refresh-embedded.yml','refresh')):
            workflow=yaml.load((root/'.github/workflows'/name).read_text(),Loader=yaml.BaseLoader)
            condition=workflow['jobs'][job].get('if','')
            self.assertIn("github.event_name != 'schedule'",condition,name)
            self.assertIn("vars.CATALOG_MAINTENANCE != 'true'",condition,name)


if __name__=='__main__':unittest.main()
