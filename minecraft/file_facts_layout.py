"""Presentation-only structure for existing, already escaped file facts.

The collector and timestamp policy stay in file_metadata. Keeping this adapter
separate also lets retained historical pages get the same readable layout
without inventing new object bindings or rebuilding their download controls.
"""
import html
import re

_HEADERS = ('文件名', '文件大小', '修改时间', '创建时间')
_SIZE = re.compile(r'\d+ 字节（[^）]+）')
_BREAK = re.compile(r'<br\s*/?>', re.I)


def _text(value):
    """Keep the input's text, but never carry executable legacy markup."""
    value = re.sub(r'<[^>]*>', '', value)
    return html.escape(html.unescape(value), quote=False)


def _value(value, label):
    value = _text(value)
    if label in ('修改时间', '创建时间'):
        # Keep date and clock together; the complete timezone can wrap as a
        # unit on a phone instead of breaking into isolated CJK characters.
        match = re.fullmatch(r'(.*?)(（(?:台北时间|日期精度)）)', value)
        if match:
            return '<span class="mc-fact-date">' + match[1] + '</span>' + match[2]
    return value


def _definition(lines):
    fields = []
    expanded = []
    for line in lines:
        if line.startswith('来源原编号：'):
            expanded.extend(re.split(r' · (?=架构：|交付渠道：)', line))
        else:
            expanded.append(line)
    for line in expanded:
        label, separator, value = line.partition('：')
        if separator:
            fields.append('<dt>' + _text(label) + '</dt><dd>'
                          + _value(value, html.unescape(label)) + '</dd>')
        elif line:
            fields.append('<dt>说明</dt><dd>' + _text(line) + '</dd>')
    return '<dl class="mc-file-fact-list">' + ''.join(fields) + '</dl>' if fields else ''


def _file_row(line):
    prefix = '目录：' if line.startswith('目录：') else '文件：'
    payload = line[len(prefix):]
    # A filename may itself contain " · ": split only where the next token is
    # an observed size/date/status field, never on arbitrary filename text.
    parts = re.split(r' · (?=\d+ 字节（|修改时间：|创建时间：|文件时间：)', payload)
    name = parts.pop(0)
    fields = {}
    notes = []
    for part in parts:
        if _SIZE.fullmatch(part):
            fields['文件大小'] = part
        elif part.startswith(('修改时间：', '创建时间：')):
            label, _, value = part.partition('：')
            fields[label] = value
        else:
            notes.append(part)
    cells = []
    for label in _HEADERS:
        if label == '文件名':
            content = _text(name)
            if prefix == '目录：':
                content += '<span class="mc-file-object-kind">目录</span>'
            if notes:
                content += '<span class="mc-file-object-note">' + _text(' · '.join(notes)) + '</span>'
        else:
            content = _value(fields[label], label) if label in fields else '<span aria-label="未提供">—</span>'
        cells.append('<td>' + content + '</td>')
    return '<tr>' + ''.join(cells) + '</tr>'


def collapse_directory_facts(body):
    """Keep long directory listings behind a native, default-closed control."""
    if 'mc-file-facts-table' not in body or 'mc-file-facts-disclosure' in body:
        return body
    table = re.search(r'<tbody\b[^>]*>(.*?)</tbody>', body, re.S)
    count = len(re.findall(r'<tr\b', table[1])) if table else 0
    if count <= 1:
        # One file needs no "目录文件详情（已记录 1 项）" wrapper (WOLFE-70).
        return body
    return ('<details class="mc-file-facts-disclosure"><summary>目录文件详情（已记录 '
            + str(count) + ' 项）</summary>' + body + '</details>')


def structure_legacy_facts(body):
    """Turn old br-delimited facts into a definition list or file table.

    This is idempotent. Inputs are only the existing facts block body, not an
    entire page. No URL, account, package, date or source lookup happens here.
    """
    if re.search(r'data-file-facts-layout=["\']2["\']', body):
        return collapse_directory_facts(body)
    lines = [line.strip() for line in _BREAK.split(body) if line.strip()]
    if not lines:
        return ''
    # Multiple source-file records use a blank line between complete records.
    # Preserve that grouping rather than mixing two files into one field list.
    file_lines = [line for line in lines if line.startswith(('文件：', '目录：'))]
    provenance = [line for line in lines if line.startswith('数据来源：')]
    other = [line for line in lines
             if not line.startswith(('文件：', '目录：', '数据来源：'))]
    if file_lines:
        notice = ''.join('<p class="mc-file-facts-status">' + _text(line) + '</p>' for line in other)
        head = ''.join('<th scope="col">' + label + '</th>' for label in _HEADERS)
        table = ('<table class="mc-file-facts-table" aria-label="目录内文件信息">'
                 '<thead><tr>' + head + '</tr></thead><tbody>'
                 + ''.join(_file_row(line) for line in file_lines) + '</tbody></table>')
        content = notice + table
        content += ''.join('<p class="mc-file-facts-source">' + _text(line) + '</p>'
                           for line in dict.fromkeys(provenance))
    else:
        groups = re.split(r'(?:<br\s*/?>\s*){2,}', body, flags=re.I)
        content = ''
        for group in groups:
            all_lines = [line.strip() for line in _BREAK.split(group) if line.strip()]
            group_lines = [line for line in all_lines if not line.startswith('数据来源：')]
            group_sources = [line for line in all_lines if line.startswith('数据来源：')]
            if group_lines:
                source = ''.join('<p class="mc-file-facts-source">' + _text(line) + '</p>'
                                 for line in group_sources)
                content += ('<section class="mc-file-facts-record">'
                            + _definition(group_lines) + source + '</section>')
    return collapse_directory_facts('<section data-file-facts-layout="2">' + content + '</section>')
