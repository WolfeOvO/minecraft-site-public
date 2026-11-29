import hashlib
import importlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest


class PublicAssetTests(unittest.TestCase):
    def test_exact_pinned_assets_add_no_unmanifested_bytes(self):
        module = importlib.import_module('cloud.public_assets')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root/'assets.tar.gz'
            payload = b'public-font-fixture'
            with tarfile.open(archive,'w:gz') as tar:
                item = tarfile.TarInfo('fleet-fonts/test.woff2');item.size=len(payload)
                tar.addfile(item,io.BytesIO(payload))
            manifest = {'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
                        'files':{'fleet-fonts/test.woff2':{'sha256':hashlib.sha256(payload).hexdigest(),'bytes':len(payload)}}}
            module.install(archive,manifest,root/'site')
            self.assertEqual((root/'site/fleet-fonts/test.woff2').read_bytes(),payload)
            manifest['files']['fleet-fonts/test.woff2']['sha256']='0'*64
            with self.assertRaises(ValueError):module.install(archive,manifest,root/'changed')


if __name__ == '__main__':unittest.main()
