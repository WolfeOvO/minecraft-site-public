"""Cache only generated four-cell metadata tables; never hide active content.

Runs after Markdown and restores before signature/audit. The public output still
contains every cell, exactly as BeautifulSoup's existing serializer emitted it.
"""
from collections import Counter
from functools import lru_cache
import hashlib
import re
from bs4 import BeautifulSoup

_HEADER = ('<table class="mc-file-facts-table"><thead><tr>'
           '<th>文件名</th><th>字节大小</th><th>修改时间</th><th>创建时间</th>'
           '</tr></thead><tbody>')
_CELL = r'<td>[^<>]*</td>'
_TABLE = re.compile(re.escape(_HEADER) + r'(?:<tr>(?:' + _CELL + r'){4}</tr>)+</tbody></table>')
_MARKER = re.compile(r'<!--ORE_INERT_TABLE_[0-9a-f]{64}-->')
_PARTS = re.compile(
    r'(?P<opaque><!--.*?(?:-->|$)|<(?P<raw>script|style|pre|code|textarea)\b[^>]*>.*?(?:</(?P=raw)\s*>|$))'
    r'|(?P<table>' + _TABLE.pattern + r')'
    r'|<[A-Za-z/!?](?:[^>\"\']|\"[^\"]*\"|\'[^\']*\')*>', re.S | re.I)


@lru_cache(maxsize=64)
def _canonical(table):
    # The strict grammar has no elements/attributes/IDs/links or Markdown.
    # Reject the resource channel-presentation trigger even in a filename cell.
    if re.search(r'<td>(?:稳定|测试)</td>', table):
        return None
    return str(BeautifulSoup(table, 'html.parser'))


def mask_tables(text):
    if _MARKER.search(text):
        raise ValueError('Reserved inert-table marker in source HTML')
    saved = {}
    counts = Counter()
    def replace(match):
        if not match['table'] or not _TABLE.fullmatch(match[0]):
            return match[0]
        table = _canonical(match[0])
        if table is None:
            return match[0]
        marker = '<!--ORE_INERT_TABLE_' + hashlib.sha256(table.encode()).hexdigest() + '-->'
        counts[marker] += 1
        saved[marker] = (table, counts[marker])
        return marker
    return _PARTS.sub(replace, text), saved


def restore_tables(text, saved):
    counts = Counter(_MARKER.findall(text))
    if counts != Counter({key: count for key, (_, count) in saved.items()}):
        raise ValueError('Lost, duplicated or foreign inert-table marker')
    return _MARKER.sub(lambda match: saved[match[0]][0], text)
