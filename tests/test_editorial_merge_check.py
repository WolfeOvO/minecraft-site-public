"""A merge replay must cover exact source routes and fail on lost prose."""
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch


class EditorialMergeCheckTests(unittest.TestCase):
    def document(self):
        return {'nodes':[{'tag':'p','children':['原文 https://github.com/Mojang/slicer']}]}

    def test_replay_requires_every_expected_page_and_repaired_route(self):
        from cloud.replay_editorial import replay
        documents={'download/java/example/index.html':self.document()}
        report=replay(documents,expected_pages=1,required_routes=tuple(documents))
        self.assertTrue(report['success'],report)
        self.assertEqual(report['pages_verified'],1)
        self.assertEqual(report['repaired_pages'],list(documents))
        self.assertFalse(replay(documents,expected_pages=2,required_routes=tuple(documents))['success'])
        self.assertFalse(replay(documents,expected_pages=1,required_routes=('missing/index.html',))['success'])

    def test_changed_serializer_cannot_hide_lost_original_json_text(self):
        from cloud.replay_editorial import replay
        with patch('cloud.replay_editorial.render_editorial',return_value='<p>被替换正文</p>'):
            report=replay({'download/java/example/index.html':self.document()},
                          expected_pages=1,required_routes=())
        self.assertFalse(report['success'])
        self.assertTrue(report['rows'][0]['missing_source_text'])

    def test_pull_request_checks_run_and_upload_the_full_replay(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/build-mc.yml').read_text(),Loader=yaml.BaseLoader)
        self.assertIn('pull_request',workflow['on'])
        steps=workflow['jobs']['build']['steps']
        text='\n'.join(row.get('run','')for row in steps)
        self.assertIn('test_catalog_editorial.py',text)
        self.assertIn('cloud/replay_editorial.py --expected-pages 3718',text)
        uploads=[s for s in steps if s.get('uses','').startswith('actions/upload-artifact@')]
        self.assertTrue(any(s.get('if')=='always()'and 'editorial-replay.json'in s['with']['path']for s in uploads))

    def test_production_candidate_replays_the_same_sealed_editorial_before_sealing(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        workflow=yaml.load((root/'.github/workflows/full-cloud-chain.yml').read_text(),Loader=yaml.BaseLoader)
        steps=workflow['jobs']['build']['steps']
        command='python cloud/replay_editorial.py --catalog build/canonical --expected-pages 3718 --output build/editorial-replay.json'
        replay=next((i for i,s in enumerate(steps)if command in s.get('run','')),None)
        seal=next(i for i,s in enumerate(steps)if 'python cloud/seal_catalog.py'in s.get('run',''))
        self.assertIsNotNone(replay,'Production must replay the exact compiled candidate, not old PR evidence')
        assert replay is not None
        self.assertLess(replay,seal)
        self.assertEqual(steps[replay]['if'],"inputs.mode != 'publish-existing'")
        self.assertTrue(any('build/editorial-replay.json'in s.get('with',{}).get('path','')
                            for s in steps if s.get('uses','').startswith('actions/upload-artifact@')))


if __name__=='__main__':unittest.main()
