"""Synthetic text fixtures for existing server pipeline hook transforms."""
import unittest
from scripts.install_source_contract_hooks import hot_sync, deploy, fingerprint


class SourceHookTests(unittest.TestCase):
    def test_hot_sync_is_idempotent_at_both_fingerprint_boundaries(self):
        text = ('META_BEFORE=$(/usr/bin/python3 "$DEP/scripts/metadata_caption_sig.py" "$ROOT/data")\n'
                'META_AFTER=$(/usr/bin/python3 "$DEP/scripts/metadata_caption_sig.py" "$ROOT/data")\n')
        updated = hot_sync(text)
        self.assertEqual(updated.count('refresh_source_contract.py'), 2)
        self.assertEqual(hot_sync(updated), updated)

    def test_generation_and_publication_audit_are_both_connected(self):
        text = '.venv/bin/python -m minecraft.build >> "$LOG" 2>&1\nlog "done"\n'
        updated = deploy(text)
        self.assertIn('refresh_source_contract.py', updated)
        self.assertIn('verify_source_channels.py', updated)
        self.assertEqual(deploy(updated), updated)

    def test_metadata_fingerprint_retains_source_contract(self):
        text = "    path = data_dir / 'mcdl_file_identities.json'\n"
        updated = fingerprint(text)
        self.assertIn('source_contract.json', updated)
        self.assertEqual(fingerprint(updated), updated)
        with self.assertRaises(ValueError):
            fingerprint('no valid seam')


if __name__ == '__main__':
    unittest.main()
