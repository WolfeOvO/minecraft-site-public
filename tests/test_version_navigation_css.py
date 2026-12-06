"""Legacy mobile card rules must never seize version-browser grid cells.

Real geometry (media/copy overlap and readable copy width) is additionally
checked in the public-browser regression, in both list and cards views.
"""
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]


class VersionNavigationCssTests(unittest.TestCase):
    def test_no_icon_legacy_rules_exclude_the_browser_component(self):
        css=(ROOT/'docs/assets/ore/versions.css').read_text()
        rules=[selector.strip()for block in re.finditer(r'([^{}]+)\{[^{}]*\}',css)
               for selector in block[1].split(',')
               if '.ore-version-card:not(:has(.ore-version-app-icons))'in selector]
        self.assertTrue(rules,'Legacy single-column mobile cards must retain their own layout')
        for selector in rules:
            with self.subTest(selector=selector):
                self.assertIn('.ore-version-grid:not(.ore-version-browser *)',selector,
                    'A high-specificity legacy mobile rule puts browser facts in the logo column')


if __name__=='__main__':unittest.main()
