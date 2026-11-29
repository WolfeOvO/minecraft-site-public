"""Draft releases are addressed by immutable ID, not the public tag endpoint."""
import unittest
from unittest.mock import patch


class DraftReleaseReadbackTests(unittest.TestCase):
    def test_draft_lookup_uses_release_inventory_and_keeps_exact_id(self):
        from cloud.release_assets import release_by_tag
        target={'id':123,'tag_name':'public-state-456','draft':True,'assets':[]}
        with patch('cloud.release_assets.output',return_value='[[{"id":123,"tag_name":"public-state-456","draft":true,"assets":[]}]]') as read:
            self.assertEqual(release_by_tag('WolfeOvO/minecraft-site-public','public-state-456'),target)
            args=read.call_args.args
            self.assertIn('--paginate',args)
            self.assertNotIn('repos/WolfeOvO/minecraft-site-public/releases/tags/public-state-456',args)

    def test_missing_or_duplicate_tag_is_blocked(self):
        from cloud.release_assets import release_by_tag
        for body in ('[[]]','[[{"id":1,"tag_name":"public-state-456"},{"id":2,"tag_name":"public-state-456"}]]'):
            with patch('cloud.release_assets.output',return_value=body):
                with self.assertRaises(ValueError):release_by_tag('WolfeOvO/minecraft-site-public','public-state-456')


if __name__=='__main__':unittest.main()
