"""Axolotl launcher surface of the MCDownload snapshot (WOLFE-70 follow-up)."""
import os
import unittest
from unittest import mock

from minecraft.catalog.ancillary import compile_payloads
from minecraft.catalog.delivery import load_policy
from minecraft.mcdwei import build_axolotl_pages, build_mcdwei


def _axolotl():
    return {'versions': [{
        'name': 'v1.11.3',
        'github_url': 'https://github.com/Axolotl-Launcher/Axolotl/releases/tag/v1.11.3',
        'created_at': '2026-12-02T14:39:45Z', 'updated_at': '2026-12-03T08:23:18Z',
        'assets_files': [
            {'name': 'Axolotl.Launcher-1.11.3-1.aarch64.rpm', 'size': 94667596,
             'content_type': 'application/x-rpm', 'download_url': 'https://example.test/a.rpm'},
            {'name': 'Axolotl.Launcher-1.11.3-1.x86_64.rpm', 'size': 97377651,
             'content_type': 'application/x-rpm', 'download_url': 'https://example.test/b.rpm'},
            {'name': 'Axolotl.Launcher_1.11.3_universal.dmg', 'size': 1234,
             'content_type': 'application/octet-stream', 'download_url': 'https://example.test/c.dmg'},
        ]}]}


def _payloads():
    return {'mcdwei.json': {'schema_version': 2, 'fcl': {'versions': []},
                            'axolotl': _axolotl(), 'static': {'tools': []}}}


class AxolotlSurfaceTests(unittest.TestCase):
    def test_every_asset_is_a_compiled_control_of_the_mcdwei_source(self):
        result = compile_payloads(_payloads(), {'mcdwei': {'label': 'MCDownload'}}, load_policy())
        assets = result['mcdwei.json']['axolotl']['versions'][0]['assets_files']
        self.assertEqual([a['catalog_control']['href'] for a in assets],
                         ['https://example.test/a.rpm', 'https://example.test/b.rpm',
                          'https://example.test/c.dmg'])
        for asset in assets:
            self.assertEqual(asset['catalog_control']['source_id'], 'mcdwei')
            self.assertTrue(asset['catalog_control']['catalog_visible'])
        self.assertEqual(len(result['ancillary-catalog.json']['controls']), 3)

    def test_pages_render_one_control_per_asset_with_derived_arch(self):
        payloads = compile_payloads(_payloads(), {'mcdwei': {'label': 'MCDownload'}}, load_policy())
        pages = build_mcdwei(payloads['mcdwei.json'])
        self.assertIn('minecraft/launchers/axolotl/index.md', pages)
        index = pages['minecraft/launchers/axolotl/index.md']
        self.assertIn('1 个发布 · 3 个资产', index)
        body = next(text for rel, text in pages.items()
                    if rel.startswith('minecraft/launchers/axolotl/v1-11-3-'))
        self.assertIn('ARM64', body)
        self.assertIn('x86&#95;64', body)
        self.assertIn('通用', body)
        self.assertIn('rpm', body)
        self.assertIn('data-k=', body)

    def test_assets_without_a_compiled_control_fail_the_catalog_build(self):
        with mock.patch.dict(os.environ, {'MINECRAFT_CATALOG': '1'}):
            with self.assertRaises(ValueError):
                build_axolotl_pages(_axolotl())

if __name__ == '__main__':
    unittest.main()
