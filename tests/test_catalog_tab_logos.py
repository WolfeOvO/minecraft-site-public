"""Download tab labels must keep the source / netdisk logo the registry provides."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _render(entries, version_id='version:test'):
    sys.path.insert(0, str(ROOT))
    from minecraft.catalog.render import render_downloads
    version = {'version_id': version_id, 'presentation': {'version_id': version_id, 'entries': entries}}
    return render_downloads(version)


def _entry(path, href, source='spectro', label='26（基岩版）'):
    return {'label': label, 'href': href, 'count_key': 'k-' + href, 'counted': True,
            'offer_ids': ['offer:' + href], 'presentation_id': 'presentation:' + href,
            'source_id': source, 'catalog_visible': True, 'path': path}


def _labels(html):
    return re.findall(r'<label for="[^"]+">(.*?)</label>', html, re.S)


class TabLogoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        (data / 'logos.json').write_text(json.dumps({'keys': {
            'spectro': {'file': 'spectro.aaaaaaaa.png'},
            'quark': {'file': 'quark.bbbbbbbb.png'},
            'baidu': {'file': 'baidu.cccccccc.png'},
        }}), encoding='utf-8')
        self.env = os.environ.get('MINECRAFT_DATA')
        os.environ['MINECRAFT_DATA'] = str(data)
        import minecraft.config as config
        import minecraft.logos as logos
        config.DATA = data
        logos.MANIFEST = data / 'logos.json'
        logos._CACHE = None

    def tearDown(self):
        import minecraft.logos as logos
        logos._CACHE = None
        if self.env is None:
            os.environ.pop('MINECRAFT_DATA', None)
        else:
            os.environ['MINECRAFT_DATA'] = self.env
        self.tmp.cleanup()

    def test_source_and_netdisk_tabs_get_their_own_icons(self):
        # A source tab bar only exists when there is more than one source.
        html = _render([_entry(['星月', '夸克网盘'], 'https://a.test/1'),
                        _entry(['星月', '百度网盘'], 'https://a.test/2'),
                        _entry(['NullAtom', '夸克网盘'], 'https://a.test/3', source='null')])
        labels = _labels(html)
        source_tab = [row for row in labels if 'spectro.aaaaaaaa.png' in row]
        self.assertTrue(source_tab, 'source tab must carry the source logo')
        self.assertIn('&#26143;&#26376;', source_tab[0])  # 星月 text preserved
        self.assertTrue(any("quark.bbbbbbbb.png" in row for row in labels))
        self.assertTrue(any("baidu.cccccccc.png" in row for row in labels))

    def test_architecture_tab_stays_text_only(self):
        html = _render([_entry(['星月', '夸克网盘', 'ARMv8'], 'https://a.test/3'),
                        _entry(['星月', '夸克网盘', 'ARMv7'], 'https://a.test/4')])
        arm = [row for row in _labels(html) if '&#65;&#82;&#77;&#118;&#56;' in row]
        self.assertEqual(len(arm), 1, 'architecture tab must keep its literal label')
        self.assertNotIn('tab-logo', arm[0])

    def test_single_option_branch_has_no_tab_bar(self):
        html = _render([_entry(['星月', '夸克网盘', 'APK'], 'https://a.test/5')])
        self.assertNotIn('tabbed-labels', html)
        self.assertIn('https://a.test/5', html)

    def test_missing_manifest_falls_back_to_text(self):
        import minecraft.logos as logos
        logos.MANIFEST = Path(self.tmp.name) / 'absent.json'
        (Path(self.tmp.name) / 'logos.json').unlink()
        logos._CACHE = None
        html = _render([_entry(['星月', '夸克网盘'], 'https://a.test/4'),
                        _entry(['NullAtom', '夸克网盘'], 'https://a.test/6', source='null')])
        self.assertNotIn('tab-logo', html)
        self.assertIn('&#22840;&#20811;&#32593;&#30424;', html)


if __name__ == '__main__':
    unittest.main()