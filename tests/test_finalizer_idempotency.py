"""Exact ready receipts make duplicate finalization immutable and idempotent."""
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import hashlib,json,os,tempfile,unittest
from catalog_release_fixture import fixture,write_json


class FinalizerIdempotencyTests(unittest.TestCase):
    def test_successful_finalize_can_repeat_during_temporary_relay_failure(self):
        from cloud.finalize_publication import finalize
        from cloud.select_state import REQUIRED_ASSETS
        with tempfile.TemporaryDirectory()as folder:
            root,tx=fixture(folder);build=root/'build';tag='public-state-456';commit='c'*40
            write_json(build/'publication-result.json',{'tag':tag,'commit':commit,
                'catalog_revision':tx['catalog_revision'],'base_publication':tx['base_publication']})
            assets=[{'id':index,'name':name,'state':'uploaded','digest':'sha256:'+hashlib.sha256((build/name).read_bytes()).hexdigest()}
                    for index,name in enumerate(REQUIRED_ASSETS,1)]
            state={'id':7,'tag_name':tag,'draft':True,'assets':assets};ready_bytes=[b'']
            checks={'total_count':1,'check_runs':[{'id':12,'name':'Cloudflare Pages','head_sha':commit,
                'status':'completed','conclusion':'success','app':{'slug':'cloudflare-workers-and-pages'},
                'details_url':'https://example.test/exact-deployment'}]}
            def api(repo,path):
                if path=='git/ref/heads/pages-release':return {'object':{'sha':commit}}
                if path.startswith('commits/'):return checks
                if path=='releases/7':return deepcopy(state)
                raise AssertionError(path)
            def run(args,**kwargs):
                if args[:3]==['gh','release','upload']:
                    body=(build/'ready.json').read_bytes();ready_bytes[0]=body
                    state['assets'].append({'id':99,'name':'ready.json','state':'uploaded',
                        'digest':'sha256:'+hashlib.sha256(body).hexdigest()})
                elif '--method'in args and 'PATCH'in args:state['draft']=False
                else:raise AssertionError(args)
            def asset_read(args,**kwargs):
                if args[0:2]==['gh','api']and 'repos/owner/repo/releases/assets/99'in args:
                    return ready_bytes[0]
                raise AssertionError(args)
            with patch.dict(os.environ,{'GITHUB_REPOSITORY':'owner/repo'}),\
                 patch('cloud.finalize_publication.release_by_tag',side_effect=lambda *a:deepcopy(state)),\
                 patch('cloud.finalize_publication.api',side_effect=api),\
                 patch('cloud.finalize_publication.subprocess.run',side_effect=run),\
                 patch('cloud.finalize_publication.subprocess.check_output',side_effect=asset_read),\
                 patch('cloud.finalize_publication.relay_state',return_value={
                     'status':200,'hosting':'github-readonly-relay','commit':commit})as relay,\
                 patch('cloud.finalize_publication.rollback_ref',return_value='b'*40)as rollback:
                first=finalize(tag,build)
                self.assertFalse(state['draft'])
                relay.side_effect=OSError('temporary relay failure')
                second=finalize(tag,build)
                self.assertEqual(second,first)
                rollback.assert_not_called()
                self.assertFalse((build/'publication-failure.json').exists())
                self.assertEqual(relay.call_count,1)
                altered=json.loads(ready_bytes[0]);altered['publication_commit']='d'*40
                ready_bytes[0]=json.dumps(altered).encode()
                state['assets'][-1]['digest']='sha256:'+hashlib.sha256(ready_bytes[0]).hexdigest()
                with self.assertRaises(ValueError):finalize(tag,build)
                rollback.assert_not_called()

    def test_deadline_readback_requires_complete_published_matching_ready(self):
        from cloud.publication_window import completed_publication
        from cloud.select_state import REQUIRED_ASSETS
        with tempfile.TemporaryDirectory()as folder:
            root,tx=fixture(folder);build=root/'build';tag='public-state-456';commit='c'*40
            write_json(build/'publication-result.json',{'tag':tag,'commit':commit,
                'catalog_revision':tx['catalog_revision'],'base_publication':tx['base_publication']})
            expected={name:hashlib.sha256((build/name).read_bytes()).hexdigest()for name in REQUIRED_ASSETS}
            ready={'contract_version':2,'success':True,'tag':tag,'commit':tx['commit'],
                   'run_id':tx['run_id'],'catalog_revision':tx['catalog_revision'],
                   'publication_commit':commit,'assets':expected,'targets':{
                       'pages':{'success':True,'publication_commit':commit,'check_run_id':12,
                                'details_url':'https://example.test/exact'},
                       'relay':{'success':True,'publication_commit':commit}}}
            body=json.dumps(ready).encode()
            release={'id':7,'tag_name':tag,'draft':False,'assets':[
                {'id':i,'name':name,'state':'uploaded','digest':'sha256:'+value}
                for i,(name,value)in enumerate(expected.items(),1)]+[
                    {'id':99,'name':'ready.json','state':'uploaded','digest':'sha256:'+hashlib.sha256(body).hexdigest()}]}
            with patch('cloud.release_assets.release_by_tag',side_effect=lambda *a:deepcopy(release)),\
                 patch('cloud.finalize_publication.subprocess.check_output',return_value=body):
                self.assertEqual(completed_publication('owner/repo',build),ready)
                release['draft']=True
                self.assertIsNone(completed_publication('owner/repo',build))
                release['draft']=False
                release['assets'][0]['digest']='sha256:'+'0'*64
                with self.assertRaises(ValueError):completed_publication('owner/repo',build)


if __name__=='__main__':unittest.main()
