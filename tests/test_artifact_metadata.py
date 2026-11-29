"""Freeze source-only build metadata without binary availability checks."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


class ArtifactMetadataTests(unittest.TestCase):
    def test_artifact_descriptor_requires_exact_checksum_not_head(self):
        spec=importlib.util.spec_from_file_location('artifact_server_sync',ROOT/'collectors/scripts/sync_server.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.assertTrue(hasattr(module,'artifact_checksum'))
        with patch.object(module,'curl_text',return_value='a'*40+'\n'), \
                patch.object(module,'curl_head',side_effect=AssertionError('No package probes')):
            self.assertEqual(module.artifact_checksum('https://repo.example.test/file.jar','fixture'), 'a'*40)
        with patch.object(module,'curl_text',return_value='<html>not metadata</html>'):
            self.assertIsNone(module.artifact_checksum('https://repo.example.test/file.jar','fixture'))


if __name__=='__main__':unittest.main()
