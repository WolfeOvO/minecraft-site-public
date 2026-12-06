"""All platforms preserve storage policy separately from display and raw routes."""
import importlib.util
import unittest


class CatalogGroupingTests(unittest.TestCase):
    def test_observed_early_android_and_explicit_package_suffixes(self):
        from minecraft.catalog.grouping import group_for
        cases=[('android','0.11.0.b2','0.11'),('android','0.15.0.a4','0.15'),
               ('android','a0.1.1j [MCARC demo]','0.1'),('android','a0.15.8-2','0.15'),
               ('android','a0.2.1-alpha2 [MCARC demo]','0.2'),
               ('android','a0.8.0-test1-alt','0.8'),
               ('windows','1.21.72(01)','1.21'),('windows','1.21.72(02)','1.21'),
               ('edu_uwp','0.14.2(Internal)','0.14')]
        for platform,raw,expected in cases:
            with self.subTest(platform=platform,raw=raw):
                row={'device':platform,'v':raw,'channel':'unknown','meta':{}}
                self.assertEqual(group_for(platform,row,evidence={}),expected)
                self.assertEqual(row['v'],raw)
        for raw in ('a0.8.0-anything','1.20.0(unknown)','0.14.2(Internal)garbage'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                group_for('android',{'v':raw},evidence={})

    def test_platform_storage_policies_do_not_rewrite_literal_version(self):
        self.assertIsNotNone(importlib.util.find_spec('minecraft.catalog.grouping'),
                             'Explicit platform storage policies have not been implemented')
        from minecraft.catalog.grouping import group_for
        samples = [('android', '1.20.0.01 [MCARC trial]', '1.20'),
                   ('android', 'a0.10.0-b9', '0.10'),
                   ('java', '23w31a', 'snapshots/2023'),
                   ('java', '1.20.2-pre1', '1.20'),
                   ('ios', '1.20.0', '1.20'),
                   ('windows', '26.10.20', '26.10'),
                   ('edu_uwp', '1.18.32.0', '1.18'),
                   ('edu_win32', '1.18.45', '1.18'),
                   ('stardew', '1.331', '1.x')]
        for platform, raw, expected in samples:
            with self.subTest(platform=platform, raw=raw):
                version = {'v': raw, 'device': platform, 'channel': 'release', 'meta': {}}
                self.assertEqual(group_for(platform, version, evidence={}), expected)
                self.assertEqual(version['v'], raw)
        with self.assertRaises(ValueError):
            group_for('android', {'v': 'unreviewed-format'}, evidence={})
        with self.assertRaises(ValueError):
            group_for('new-platform', {'v': '1.0'}, evidence={})


if __name__ == '__main__':
    unittest.main()
