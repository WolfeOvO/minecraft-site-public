"""Exact producer code trees and inputs, not guessed changed-file equivalence."""
import subprocess,tempfile,unittest
from pathlib import Path


class ProducerInputTests(unittest.TestCase):
    def git(self,root,*args):
        return subprocess.check_output(['git',*args],cwd=root,text=True).strip()

    def test_unchanged_generation_receipt_can_only_reuse_identical_producer_inputs(self):
        from cloud.producer_inputs import describe,verify_reuse
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            self.git(root,'init','-q');self.git(root,'config','user.name','fixture')
            self.git(root,'config','user.email','fixture@example.test')
            (root/'minecraft').mkdir();(root/'minecraft/generator.py').write_text('render exact source')
            (root/'cloud').mkdir();(root/'cloud/audit_catalog.py').write_text('verify v1')
            self.git(root,'add','.');self.git(root,'commit','-qm','producer')
            first=self.git(root,'rev-parse','HEAD')
            (root/'cloud/audit_catalog.py').write_text('verify v2')
            self.git(root,'add','.');self.git(root,'commit','-qm','verifier only')
            second=self.git(root,'rev-parse','HEAD')
            receipt=describe(root,first,source_state_sha256='a'*64)
            self.assertIn('minecraft/generator.py',receipt['git_files'])
            self.assertIn('cloud/audit_catalog.py',receipt['git_files'])
            self.assertTrue(verify_reuse(root,first,second,receipt)['success'])
            (root/'minecraft/generator.py').write_text('changed producer')
            self.git(root,'add','.');self.git(root,'commit','-qm','producer changed')
            with self.assertRaises(ValueError):verify_reuse(root,first,self.git(root,'rev-parse','HEAD'),receipt)

    def test_publish_workflow_fix_requires_a_generation_scoped_reuse_proof(self):
        from cloud import producer_inputs
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.git(root,'init','-q')
            self.git(root,'config','user.name','fixture');self.git(root,'config','user.email','fixture@example.test')
            (root/'minecraft').mkdir();(root/'minecraft/generator.py').write_text('unchanged renderer')
            workflow=root/'.github/workflows/refresh-embedded.yml';workflow.parent.mkdir(parents=True)
            workflow.write_text('old publication identity')
            self.git(root,'add','.');self.git(root,'commit','-qm','producer')
            first=self.git(root,'rev-parse','HEAD')
            receipt=producer_inputs.describe(root,first,source_state_sha256='a'*64)
            workflow.write_text('fixed publication identity')
            self.git(root,'add','.');self.git(root,'commit','-qm','publisher workflow only')
            second=self.git(root,'rev-parse','HEAD')
            with self.assertRaises(ValueError):producer_inputs.verify_reuse(root,first,second,receipt)
            self.assertTrue(hasattr(producer_inputs,'verify_generation_reuse'),
                            'Separate generation-only proof is required; never weaken full producer identity')
            proof=producer_inputs.verify_generation_reuse(root,first,second,receipt)
            self.assertTrue(proof['success'])
            self.assertEqual(proof['changed_publication_inputs'],['.github/workflows/refresh-embedded.yml'])
            self.assertIn('generation only',proof['scope'])
            (root/'minecraft/generator.py').write_text('changed renderer')
            self.git(root,'add','.');self.git(root,'commit','-qm','generation changed')
            with self.assertRaises(ValueError):
                producer_inputs.verify_generation_reuse(root,first,self.git(root,'rev-parse','HEAD'),receipt)


if __name__=='__main__':unittest.main()
