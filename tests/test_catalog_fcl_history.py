"""Historical FCL releases are explicit source records, not stale Markdown."""
from pathlib import Path
import json,tempfile,unittest
from minecraft.catalog.delivery import load_policy
from minecraft.catalog.ancillary import compile_payloads


class FclHistoryTests(unittest.TestCase):
    def test_old_and_new_release_assets_are_both_compiled_with_original_key(self):
        from minecraft.catalog.history import merge_fcl_history
        source={'mcdwei.json':{'fcl':{'versions':[{'name':'2.0','github_url':'https://github.com/a/b/releases/tag/2.0',
            'assets_files':[{'name':'new.apk','download_url':'https://example.test/new.apk'}]}]}}}
        history={'schema_version':1,'kind':'historical-fcl-releases','releases':[{
            'name':'1.0','github_url':'https://github.com/a/b/releases/tag/1.0','publication_sha256':'a'*64,
            'assets_files':[{'name':'old.apk','download_url':'https://example.test/old.apk','count_key':'1'*16}]}]}
        result=merge_fcl_history(source,history)
        self.assertEqual(merge_fcl_history(result,history),result)
        compiled=compile_payloads(result,{'mcdwei':{'label':'MCDownload'}},load_policy())
        rows=compiled['ancillary-catalog.json']['controls']
        self.assertEqual({r['href'] for r in rows},{'https://example.test/old.apk','https://example.test/new.apk'})
        self.assertEqual(next(r for r in rows if r['href'].endswith('old.apk'))['count_key'],'1'*16)

    def test_history_cannot_resurrect_explicitly_withdrawn_asset(self):
        from minecraft.catalog.history import merge_fcl_history
        source={'mcdwei.json':{'fcl':{'versions':[{'name':'1.0','github_url':'https://github.com/a/b/releases/tag/1.0',
            'assets_files':[{'name':'old.apk','download_url':'https://example.test/old.apk',
                            'catalog_status':'withdrawn','catalog_policy':'reviewed-withdrawal'}]}]}}}
        history={'schema_version':1,'kind':'historical-fcl-releases','releases':[{
            'name':'1.0','github_url':'https://github.com/a/b/releases/tag/1.0','publication_sha256':'a'*64,
            'assets_files':[{'name':'old.apk','download_url':'https://example.test/old.apk','count_key':'1'*16}]}]}
        result=merge_fcl_history(source,history)
        compiled=compile_payloads(result,{'mcdwei':{'label':'MCDownload'}},load_policy())
        self.assertFalse(compiled['ancillary-catalog.json']['controls'][0]['catalog_visible'])


if __name__=='__main__':unittest.main()
