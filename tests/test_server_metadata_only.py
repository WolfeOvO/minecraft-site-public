"""Server collectors consume metadata without probing package availability."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('metadata_server_sync', ROOT / 'collectors/scripts/sync_server.py')


class ServerMetadataOnlyTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(self.module)

    def test_official_bds_manifest_does_not_head_packages(self):
        url = 'https://example.test/bedrock-server-1.26.66.1.zip'
        with patch.object(self.module, 'http_json', return_value={'result': {'links': [
            {'downloadType': 'serverBedrockWindows', 'downloadUrl': url}]}}), \
                patch.object(self.module, 'curl_head', side_effect=AssertionError('Package probing is retired')):
            result = self.module.sync_bds()
        offer = result['bds']['1.26.66.1']['offers'][0]
        self.assertEqual(offer['url'], url)
        self.assertIsNone(offer['size'])

    def test_fabric_metadata_does_not_probe_generated_jars(self):
        def response(url, *args, **kwargs):
            if url.endswith('/loader'): return [{'version': '0.18.1', 'stable': True}]
            if url.endswith('/installer'): return [{'version': '1.1.0'}]
            return [{'version': '26.3', 'stable': True}]
        with patch.object(self.module, 'http_json', response), \
                patch.object(self.module, 'curl_head', side_effect=AssertionError('Package probing is retired')):
            result = self.module.sync_fabric()
        offer = result['fabric']['26.3']['offers'][0]
        self.assertEqual(offer['url'], 'https://meta.fabricmc.net/v2/versions/loader/26.3/0.18.1/1.1.0/server/jar')
        self.assertIsNone(offer['size'])

    def test_bungeecord_uses_declared_build_artifacts(self):
        def response(url,*args,**kwargs):
            if 'lastSuccessfulBuild' in url:return {'lastSuccessfulBuild':{'number':2111}}
            if 'tree=builds' in url:return {'builds':[{'number':2111,'result':'SUCCESS'}]}
            return {'artifacts':[{'fileName':'BungeeCord.jar','relativePath':'bootstrap/target/BungeeCord.jar'}]}
        with patch.object(self.module,'http_json',response), \
                patch.object(self.module,'curl_head',side_effect=AssertionError('Package probing is retired')):
            result=self.module.sync_bungeecord()
        self.assertEqual(result['bungeecord']['2111']['offers'][0]['size'],None)

    def test_partial_server_refresh_preserves_previous_build_targets(self):
        import json,tempfile
        module=self.module
        before={'cores':{'paper':{'versions':[{'v':'26.3','offers':[{
            'source':'papermc','provider':'PaperMC','url':'https://example.test/old.jar',
            'variant':'build 259','kind':'direct'}]}]}}}
        stores={};entry=module.add(stores,'paper','26.3')
        module.add_offer(entry,'papermc','PaperMC','https://example.test/new.jar',variant='build 260')
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'server.json';output.write_text(json.dumps(before))
            with patch.object(module,'OUT',output),patch.object(module,'SYNCERS',{'papermc':lambda:stores}):
                module.main(['--only','papermc'])
            result=json.loads(output.read_text())
        self.assertEqual({o['url'] for o in result['cores']['paper']['versions'][0]['offers']},
                         {'https://example.test/old.jar','https://example.test/new.jar'})

    def test_getbukkit_consumes_declared_jar_manifest(self):
        payload={'spigot':[{'type':'spigot','version':'26.3','fileName':'spigot-26.3.jar',
            'downloadUrl':'/spigot/spigot-26.3.jar','size':123,'sha256':'a'*64}], 'craftbukkit':[]}
        with patch.object(self.module,'http_json',return_value=payload), \
                patch.object(self.module,'curl_head',side_effect=AssertionError('Package probing is retired')):
            result=self.module.sync_getbukkit()
        offer=result['spigot']['26.3']['offers'][0]
        self.assertEqual(offer['url'],'https://cdn.getbukkit.org/spigot/spigot-26.3.jar')
        self.assertEqual(offer['size'],123)
        self.assertEqual(offer['sha256'],'a'*64)


if __name__ == '__main__':
    unittest.main()
