"""Public redaction preserves resource-bound source identity compilation."""
import hashlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


class McdlPublicIdentityTests(unittest.TestCase):
    def test_redacted_redirect_key_compiles_the_same_exact_identity(self):
        scripts = str(Path(__file__).resolve().parents[1]/'scripts')
        sys.path.insert(0,scripts)
        self.addCleanup(lambda:sys.path.remove(scripts))
        module = importlib.import_module('refresh_file_metadata')
        token = 'https://api.mc.minebbs.com/api/v1/redirect?id=514&url=synthetic-only'
        public = 'redacted:mcdl:514:' + hashlib.sha256(token.encode()).hexdigest()
        url = 'https://example.test/share'
        record = {'resource_id':514,'raw_version':'1.21.12020.0',
                  'page':'https://mc.minebbs.com/#/resources/514',
                  'raw':{'id':514,'version':'1.21.12020.0','platform':3}}
        documents = {'windows':{'versions':[],'source_records':{'mcdl':[record]}}}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data=root/'data';data.mkdir();(root/'cache').mkdir()
            cache=root/'cache/mcdl_redirects.json'
            cache.write_text(json.dumps({token:url}))
            before=module.compile_mcdl_identities(data,documents)
            cache.write_text(json.dumps({public:url}))
            after=module.compile_mcdl_identities(data,documents)
            self.assertEqual(after,before)
            self.assertTrue(any(row['url']==url for row in after['bindings']))
            cache.write_text(json.dumps({'redacted:mcdl:514:invalid':url}))
            malformed=module.compile_mcdl_identities(data,documents)
            self.assertFalse(any(row['url']==url for row in malformed['bindings']))


if __name__ == '__main__':unittest.main()
