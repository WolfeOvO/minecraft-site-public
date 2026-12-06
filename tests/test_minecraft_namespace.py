"""The MC source uses one canonical package and server namespace."""
import ast
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MinecraftNamespaceTests(unittest.TestCase):
    def test_canonical_package_replaces_legacy_directory(self):
        self.assertTrue((ROOT / 'minecraft/__init__.py').is_file())
        self.assertFalse((ROOT / 'gamelib').exists())

    def test_active_python_references_use_canonical_package(self):
        violations = []
        for directory in ('minecraft', 'cloud', 'scripts', 'tests'):
            for path in (ROOT / directory).rglob('*.py'):
                if path == Path(__file__).resolve():
                    continue
                for node in ast.walk(ast.parse(path.read_text())):
                    if isinstance(node, ast.ImportFrom) and node.module and node.module.split('.')[0] == 'gamelib':
                        violations.append(str(path.relative_to(ROOT)))
                    elif isinstance(node, ast.Import) and any(n.name.split('.')[0] == 'gamelib' for n in node.names):
                        violations.append(str(path.relative_to(ROOT)))
                    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                        if '/srv/mc/gamelib' in node.value or 'GAMELIB_' in node.value or node.value == 'gamelib.build':
                            violations.append(str(path.relative_to(ROOT)))
        self.assertEqual(violations, [])

    def test_data_and_counter_import_without_legacy_package(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.config'))
        from minecraft.counter import key_for
        from minecraft.projection.projector import Projector
        self.assertEqual(key_for(' https://example.com/download '), 'd1cc6c7b74b9ba36')
        env = Projector(['minecraft/index.html'])
        self.assertEqual(env.url('/gamelib/minecraft/', 'index.html', 'mc'), '/')


if __name__ == '__main__':
    unittest.main()
