"""Platform jobs have individual bounds and never prune sibling outputs."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class PlatformBuildJobsTests(unittest.TestCase):
    def test_prune_is_scoped_to_the_requested_platform(self):
        from minecraft import build
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder)
            stale = docs / 'download/android/obsolete.md'
            sibling = docs / 'download/ios/keep.md'
            for path in (stale, sibling):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# Existing')
            with patch.object(build, 'DOCS', docs), patch.object(build, '_WRITTEN', set()):
                build._prune_generated('android')
            self.assertFalse(stale.exists())
            self.assertTrue(sibling.is_file())

    def test_full_builder_invokes_every_platform_separately(self):
        from cloud.full_build import document_commands
        from minecraft.config import DEVICES
        commands = document_commands()
        self.assertEqual(commands[0], ('-m', 'minecraft.build', '--shared'))
        self.assertEqual(commands[1:], [('-m', 'minecraft.build', '--platform', dev) for dev in DEVICES])


if __name__ == '__main__':
    unittest.main()
