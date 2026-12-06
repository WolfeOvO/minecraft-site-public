"""Source relationship compilation must use the explicitly supplied snapshot."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest

from minecraft.catalog.adapters import prepare_platform
from minecraft import model
from unittest.mock import patch


class CatalogAdapterTests(unittest.TestCase):
    def test_directory_evidence_is_resolved_from_explicit_input_not_global_data(self):
        url='https://pan.quark.cn/s/example'
        document={'device':'ios','versions':[{'v':'26.60','device':'ios','channel':'release','offers':[],'meta':{}}],
            'directories':[{'branch':'26','release':'26.52','type':'IPA(原版)',
                'offers':[{'source':'spectro','provider':'夸克网盘','url':url,'kind':'share','note':'完整'}]}]}
        before=deepcopy(document)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'download_file_metadata.json').write_text(json.dumps({'entries':{url:{'tree_complete':True,
                'listing_complete':True,'network_success':True,'pending_folder_ids':[],
                'descendant_files':[{'object_id':'folder','parent_id':'0','name':'26','relative_path':'26','type':'folder'},
                    {'object_id':'file','parent_id':'folder','name':'Minecraft 26.60.ipa',
                     'relative_path':'26/Minecraft 26.60.ipa','type':'file'}]}}}))
            foreign=Path(folder)/'foreign';foreign.mkdir()
            (foreign/'wiki_record_dates.json').write_text(json.dumps({'dates':{'99.99':{'ios':'2026-01-01'}}}))
            with patch.object(model,'DATA',foreign):
                result=prepare_platform('ios',document,root)
            self.assertEqual(document,before)
            self.assertTrue(any(o.get('directory_match') for o in result['versions'][0]['offers']))
            # A foreign global Wiki snapshot must not inject versions into this input.
            self.assertEqual([v['v'] for v in result['versions']],['26.60'])


if __name__=='__main__':unittest.main()
