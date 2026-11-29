"""Restore/refresh/seal/publish must agree on the producer across Actions steps."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json,os,tempfile,unittest,yaml
from catalog_release_fixture import write_json
import test_restore_latest

ROOT=Path(__file__).resolve().parents[1]


class PublicationBoundary(Exception):
    """Stop before the first remote publication write in this fixture."""


class EmbeddedPublicationIdentityTests(unittest.TestCase):
    def workflow(self):
        return yaml.load((ROOT/'.github/workflows/refresh-embedded.yml').read_text(),Loader=yaml.BaseLoader)

    def publish_until_write_boundary(self,root,environment):
        import cloud.publish_branch as publisher
        tx=json.loads((root/'build/transaction.json').read_text())
        (root/'cloud').mkdir(exist_ok=True)
        (root/'cloud/fixture.py').write_text('# source-controlled publication fixture\n')
        calls=[]
        def run(*args,**kwargs):
            calls.append(args)
            if args[:2]==('git','clone'):Path(args[-1]).mkdir()
            if args[:2]==('git','tag'):raise PublicationBoundary()
        revisions=iter((tx['base_publication'],'d'*40))
        with patch.object(publisher,'ROOT',root),patch.object(publisher,'run',side_effect=run),\
             patch.object(publisher,'stage_publication'),\
             patch.object(publisher.subprocess,'run',return_value=SimpleNamespace(returncode=0)),\
             patch.object(publisher.subprocess,'check_output',side_effect=lambda *a,**k:next(revisions)+'\n'),\
             patch.dict(os.environ,environment,clear=True):
            publisher.main()
        self.fail('Publisher must stop before any remote write')

    def restored_environment(self,root):
        restored=dict(line.split('=',1)for line in (root/'environment').read_text().splitlines())
        return {**restored,'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'WolfeOvO/minecraft-site-public',
                'GITHUB_SHA':'c'*40,'GITHUB_RUN_ID':'456'}

    def test_restored_refresh_reseal_publishes_as_current_producer(self):
        from cloud.refresh_embedded import refresh_component,reproducibility_receipt
        from cloud.seal_catalog import seal,file_map
        from cloud.catalog_contract import REQUIRED_AUDITS
        from minecraft.catalog.compile import digest
        with tempfile.TemporaryDirectory() as folder:
            root=test_restore_latest.RestoreLatestTests().exercise(folder)
            environment=self.restored_environment(root)
            self.assertEqual(environment['PRODUCER_COMMIT'],'a'*40)
            previous=json.loads((root/'build/transaction.json').read_text())
            def build(stage):
                (stage/'index.html').write_text('<article>new embedded fixture</article>')
                (stage/'LICENSE').write_text('fixture license')
            component=refresh_component(root/'build/full/projected/mc','bbk',{'commit':'e'*40},build)
            self.assertTrue(component['refreshed'])
            after={s:file_map(root/'build/full/projected'/s)for s in ('mc','game','svdl')}
            # Tiny content-independent audit fixtures isolate the identity seam;
            # real catalogs/archives/sealer and publisher checks are not mocked.
            for name in REQUIRED_AUDITS:
                write_json(root/'build'/name,{'success':True,'revision':previous['catalog_revision'],
                           'sites_sha256':digest(after)})
            write_json(root/'build/reproducibility.json',reproducibility_receipt(
                previous['sites'],after,{'bbk':component},previous['catalog_revision']))
            transaction=seal(root,root/'build/restored-catalog',commit=environment['GITHUB_SHA'],
                             run_id=environment['GITHUB_RUN_ID'],base=previous['base_publication'])
            self.assertEqual(transaction['commit'],'c'*40)
            publish=next(s for s in self.workflow()['jobs']['refresh']['steps']
                         if 'python cloud/publish_branch.py'in s.get('run',''))
            expressions={'${{ github.sha }}':environment['GITHUB_SHA'],
                         '${{ github.run_id }}':environment['GITHUB_RUN_ID']}
            environment.update({k:expressions.get(v,v)for k,v in publish.get('env',{}).items()})
            with self.assertRaises(PublicationBoundary):self.publish_until_write_boundary(root,environment)
            self.assertEqual(environment['PRODUCER_COMMIT'],transaction['commit'])
            self.assertEqual(environment['PRODUCER_RUN'],transaction['run_id'])

    def test_publish_existing_keeps_the_restored_producer_and_rejects_a_foreign_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root=test_restore_latest.RestoreLatestTests().exercise(folder)
            environment=self.restored_environment(root)
            with self.assertRaises(PublicationBoundary):self.publish_until_write_boundary(root,environment)
        with tempfile.TemporaryDirectory() as folder:
            root=test_restore_latest.RestoreLatestTests().exercise(folder)
            environment=self.restored_environment(root);environment['PRODUCER_COMMIT']='f'*40
            with self.assertRaises(AssertionError):self.publish_until_write_boundary(root,environment)

    def test_publication_base_written_to_github_env_is_consumed_in_a_later_step(self):
        steps=self.workflow()['jobs']['refresh']['steps']
        pin=next(i for i,s in enumerate(steps)if 'BASE_PUBLICATION='+"'"+'+base'in s.get('run',''))
        seal=next(i for i,s in enumerate(steps)if 'python cloud/seal_catalog.py'in s.get('run',''))
        self.assertLess(pin,seal,'GITHUB_ENV becomes visible only in subsequent Actions steps')


if __name__=='__main__':unittest.main()
