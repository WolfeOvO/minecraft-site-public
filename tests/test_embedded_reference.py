"""A candidate receipt cannot mint an external refresh authority."""
from pathlib import Path
from unittest.mock import patch
import json,os,tempfile,unittest
from catalog_release_fixture import fixture,write_json


class EmbeddedReferenceTests(unittest.TestCase):
    def test_reference_is_bound_to_the_preserved_prior_transaction_and_current_run(self):
        from cloud.embedded_reference import preserve_prior,load
        from cloud.catalog_contract import require_transaction,sha
        from cloud.seal_catalog import file_map,seal
        from minecraft.catalog.compile import digest
        with tempfile.TemporaryDirectory()as folder:
            root,tx=fixture(folder);build=root/'build'
            desired={}
            for name in ('spectrollay','bbk'):
                component=build/'full/projected/mc'/name;component.mkdir()
                (component/'index.html').write_text('sealed prior '+name)
                identity={'commit':'d'*40,'repository':'fixture/'+name,'kind':'refreshed-embedded-inputs',
                          'output_files':{'index.html':sha(component/'index.html')}}
                (component/'.cloud-source.json').write_text(json.dumps(identity,sort_keys=True,indent=2)+'\n')
                desired[name]={'commit':'d'*40,'repository':'fixture/'+name}
            maps={name:file_map(build/'full/projected'/name)for name in ('mc','game','svdl')}
            for path in build.glob('*audit.json'):
                row=json.loads(path.read_text());row['sites_sha256']=digest(maps);write_json(path,row)
            for filename in ('catalog-validation.json','reproducibility.json'):
                row=json.loads((build/filename).read_text());row['sites_sha256']=digest(maps);write_json(build/filename,row)
            seal(root,build/'canonical',commit='a'*40,run_id='123',base='b'*40)
            previous=require_transaction(build)
            preserve_prior(build)
            write_json(build/'embedded-desired.json',desired)
            reference={'schema_version':1,'kind':'independent-embedded-refresh','commit':'c'*40,'run_id':'456',
                       'prior_transaction_sha256':sha(build/'embedded-prior/transaction.json'),
                       'prior_sites_sha256':digest(previous['sites']),
                       'desired_sha256':sha(build/'embedded-desired.json'),'refreshed':[],
                       'components':{name:json.loads((build/'full/projected/mc'/name/'.cloud-source.json').read_text())
                                     for name in ('spectrollay','bbk')}}
            write_json(build/'embedded-reference.json',reference)
            environment={'GITHUB_ACTIONS':'true','GITHUB_SHA':'c'*40,'GITHUB_RUN_ID':'456'}
            with patch.dict(os.environ,environment,clear=True):
                self.assertEqual(load(build/'embedded-reference.json',build),reference)
                reference['components']['bbk']['commit']='e'*40
                write_json(build/'embedded-reference.json',reference)
                with self.assertRaises(ValueError):load(build/'embedded-reference.json',build)
                reference['components']['bbk']['commit']='d'*40;reference['run_id']='999'
                write_json(build/'embedded-reference.json',reference)
                with self.assertRaises(ValueError):load(build/'embedded-reference.json',build)


if __name__=='__main__':unittest.main()
