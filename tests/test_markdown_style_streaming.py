"""Large non-link text should not be scanned character-by-character."""
from unittest.mock import patch
import unittest
from scripts import markdown_style as style


class NoCharacterScan(str):
    def startswith(self, prefix, *args):
        if prefix == '](':
            raise AssertionError('character-by-character link scan')
        return super().startswith(prefix, *args)


class MarkdownStyleStreamingTests(unittest.TestCase):
    def test_contiguous_literal_entities_are_one_opaque_span(self):
        text = '<p>中文' + '&#103;&#105;&#116;&#104;&#117;&#98;' * 100 + '</p>'
        masked, saved = style.protected(text)
        self.assertEqual(style.restore(masked, saved), text)
        self.assertEqual(sum(kind == 'entity' for kind, _ in saved), 1)

    def test_non_link_payload_uses_bounded_search_not_character_loop(self):
        # re.sub returns a plain str; preserve its value while exposing the
        # input to the link scanner as an instrumented string.
        original_sub = style.re.sub
        def instrument(pattern, replacement, text, *args, **kwargs):
            result = original_sub(pattern, replacement, text, *args, **kwargs)
            if pattern == r'\\[\\`*{}\[\]()#+.!_>~-]':
                return NoCharacterScan(result)
            return result
        text = '<p>来源 Source&#95;name</p>' * 1000
        with patch.object(style.re, 'sub', side_effect=instrument):
            masked, saved = style.protected(text)
        self.assertEqual(style.restore(masked, saved), text)

    def test_balanced_escaped_unclosed_and_quoted_destinations_are_preserved(self):
        for text in ('[文字](https://example.test/a(b).zip "a title")',
                     r'[文字]\(not-a-link) [next](b)',
                     '[broken](one [next](two)',
                     r'\](ignored) [real](<a b(c)> "title")',
                     '一段没有链接的正文' * 100,
                     '`[code](https://example.test)`\n\n[real](a\\)b)'):
            with self.subTest(text=text[:80]):
                masked, saved = style.protected(text)
                self.assertEqual(style.restore(masked, saved), text)


if __name__ == '__main__':
    unittest.main()
