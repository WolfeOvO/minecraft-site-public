"""Only complete ready catalog-v2 Releases remain trusted next inputs."""
from pathlib import Path
from unittest.mock import patch
import hashlib,io,json,os,shutil,tarfile,tempfile,unittest
import cloud.restore_latest as latest
from catalog_release_fixture import fixture,write_json


class RestoreLatestTests(unittest.TestCase):
    def exercise(self,folder,*,workflow='.github/workflows/full-cloud-chain.yml',
                 conclusion='success',repository='WolfeOvO/minecraft-site-public',head='a'*40):
        root=Path(folder)/'consumer';root.mkdir()
        _,tx=fixture(Path(folder)/'producer');assets=Path(folder)/'producer/build'
        sha=lambda name:hashlib.sha256((assets/name).read_bytes()).hexdigest()
        ready={'contract_version':2,'success':True,'commit':tx['commit'],'run_id':tx['run_id'],
               'catalog_revision':tx['catalog_revision']}
        write_json(assets/'ready.json',ready)
        release={'tag_name':'public-state-123','assets':[{'name':p.name,'state':'uploaded',
                  'digest':'sha256:'+sha(p.name)} for p in assets.iterdir()if p.is_file()]}
        producer={'path':workflow,'conclusion':conclusion,'head_repository':{'full_name':repository},
                  'id':123,'head_sha':head}
        def check_output(args,**kwargs):
            if args[2].endswith('/releases/tags/public-state-123'):return json.dumps(release)
            if args[2].endswith('/actions/runs/123'):return json.dumps(producer)
            self.fail('Unexpected API read: '+repr(args))
        def download(args,**kwargs):
            self.assertEqual(args[:3],['gh','release','download'])
            name=args[args.index('--pattern')+1];destination=Path(args[args.index('--dir')+1])
            shutil.copyfile(assets/name,destination/name)
        with patch.object(latest,'ROOT',root),patch.object(latest,'select',return_value={'state_tag':'public-state-123','ready':ready}),\
             patch.object(latest.subprocess,'check_output',side_effect=check_output),\
             patch.object(latest.subprocess,'run',side_effect=download),\
             patch.dict(os.environ,{'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'WolfeOvO/minecraft-site-public',
                                    'GITHUB_ENV':str(root/'environment')},clear=False):
            latest.main()
        return root

    def test_successful_ready_catalog_release_can_be_restored(self):
        with tempfile.TemporaryDirectory() as folder:
            root=self.exercise(folder)
            self.assertEqual((root/'build/full/projected/mc/index.html').read_bytes(),b'real')
            self.assertIn('PRODUCER_COMMIT='+'a'*40,(root/'environment').read_text())

    def test_new_trusted_workflow_still_rejects_failed_or_foreign_producers(self):
        for kwargs in ({'conclusion':'failure'},{'head':'b'*40},{'repository':'other/repo'},
                       {'workflow':'.github/workflows/untrusted.yml'},
                       {'workflow':'.github/workflows/page-tag-hotfix.yml'}):
            with self.subTest(kwargs=kwargs),tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(ValueError):self.exercise(folder,**kwargs)
                self.assertFalse((Path(folder)/'consumer/build/full').exists())


if __name__=='__main__':unittest.main()
