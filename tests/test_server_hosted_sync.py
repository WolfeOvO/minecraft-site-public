"""Server-local publication sync is immutable and fail-closed."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "server_hosted_sync", ROOT / "deploy/server-hosted/sync_publication.py")
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ServerHostedSyncTests(unittest.TestCase):
    def make_checkout(self, root, body=b"hello"):
        site = root / "sites/mc"
        site.mkdir(parents=True)
        (site / "index.html").write_bytes(body)
        digest = MODULE.sha256(site / "index.html")
        (root / "publication.json").write_text(json.dumps({
            "schema": 1,
            "producer_commit": "a" * 40,
            "sites": {"mc": {"index.html": digest}},
        }))
        return digest

    def test_publication_map_is_verified_before_promotion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            digest = self.make_checkout(root)
            commit, files = MODULE.read_publication(root)
            self.assertEqual(commit, "a" * 40)
            MODULE.verify_tree(root, files)
            target = MODULE.promote(root, root / "publication", commit, files)
            self.assertEqual((target / "sites/mc/index.html").read_bytes(), b"hello")
            self.assertEqual(json.loads((target / "publication.json").read_text())["producer_commit"], "a" * 40)
            self.assertTrue((root / "publication/current").is_symlink())
            self.assertEqual(MODULE.sha256(root / "publication/current/sites/mc/index.html"), digest)

    def test_existing_immutable_release_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            digest = self.make_checkout(root, b"one")
            commit, files = MODULE.read_publication(root)
            MODULE.promote(root, root / "publication", commit, files)
            (root / "sites/mc/index.html").write_bytes(b"two")
            changed = MODULE.sha256(root / "sites/mc/index.html")
            (root / "publication/publication.json").write_text("{}")
            with self.assertRaises(ValueError):
                MODULE.promote(root, root / "publication", commit, {"index.html": changed})
            self.assertEqual((root / "publication/current/sites/mc/index.html").read_bytes(), b"one")

    def test_path_traversal_is_rejected(self):
        with self.assertRaises(ValueError):
            MODULE.safe_rel("../secret")
        with self.assertRaises(ValueError):
            MODULE.safe_rel("a\\b")


if __name__ == "__main__":
    unittest.main()
