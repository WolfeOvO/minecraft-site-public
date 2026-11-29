"""MCDownload preview URLs retain exact platform/version identity."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('bds_parse_fixture', ROOT / 'collectors/scripts/mcdwei_bds.py')


class BdsPreviewTests(unittest.TestCase):
    def test_preview_platform_path_matches_requested_exact_version(self):
        module=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(module)
        url='https://www.minecraft.net/bedrockdedicatedserver/bin-win-preview/bedrock-server-1.26.70.26.zip'
        payload={'code':200,'data':{'data':{'downloads':[{'type':'official','url':url}]}}}
        self.assertEqual(module.parse_detail(payload,'1.26.70.26','Windows')['downloads'][0]['url'],url)
        with self.assertRaises(ValueError):module.parse_detail(payload,'1.26.70.26','Linux')
        with self.assertRaises(ValueError):module.parse_detail(payload,'1.26.70.25','Windows')


if __name__=='__main__':unittest.main()
