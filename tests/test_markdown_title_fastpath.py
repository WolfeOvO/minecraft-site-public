"""Discovery must not tokenize megabytes below an unambiguous plain H1."""
import re
import unittest
from unittest.mock import patch
from scripts import markdown_style as style


def legacy_title(text):
    _, body = style.split_front(text)
    masked, saved = style.protected(body)
    match = re.search(r'^# +(.+)$', masked, re.M) or re.search(
        r'^([^\n]+)\n={3,}[ \t]*$', masked, re.M)
    return re.sub(r'\s*\{#[^}]+\}\s*$', '', style.restore(match[1], saved)).strip() if match else ''


class MarkdownTitleFastPathTests(unittest.TestCase):
    def test_plain_leading_title_does_not_tokenize_the_large_body(self):
        for heading in ('# Minecraft Java 版 {#minecraft-java}\n',
                        '基岩版 · Android · 1.21 {#android-121}\n==========================\n'):
            text = '---\ntags: [下载]\n---\n\n' + heading + '\n<p>正文&#103;</p>' * 1000
            with self.subTest(heading=heading), patch.object(
                    style, 'protected', side_effect=AssertionError('full body tokenization')):
                self.assertEqual(style.title_text(text), heading.split('\n')[0].removeprefix('# ').split(' {#')[0])

    def test_syntax_and_atx_precedence_remain_identical(self):
        cases = (
            '# Plain title {#plain}\n\ntext\n',
            'Plain title {#plain}\n===\n\ntext\n',
            'First title\n===\n\n# Later ATX title\n',
            'First title\n===\n\n```text\n# code title\n```\n',
            '<!--\n# comment title\n-->\n\n# Real title\n',
            '```text\n# code title\n```\n\nReal title\n===\n',
            '# Title `code` [link](a(b).zip) {#one}\n\nbody\n',
            '# Title <span>HTML</span> &amp; 中文\n',
            '# python -c plain text\n\nbody\n',
            '# folder/file.zip\n\nbody\n',
            '# :material-book:\n\nbody\n',
            '# {not-an-anchor}\n\nbody\n',
            'No title\n\nplain text\n',
            '    # indented code\n\n# Real title\n',
            '    indented code\n===\n',
            '# Title `unclosed\nmore`\n\nbody\n',
            '---\ntitle: fallback\n---\n\n首个标题 {#first}\n===\n',
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(style.title_text(text), legacy_title(text))


if __name__ == '__main__':
    unittest.main()
