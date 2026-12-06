"""Minecraft integrated repositories and one shared entry/sidebar order."""
from html import escape, unescape
import re

REPOSITORIES = (
    ('星月 Minecraft 版本库 · 自部署', '/gamelib/minecraft/spectrollay/'),
    ('zihao_il 版本库 · 自部署', '/gamelib/minecraft/bbk/'),
)
MC_ENTRIES = (
    ('Java 版', '/gamelib/minecraft/java/'),
    ('基岩版 · Android', '/gamelib/minecraft/android/'),
    ('基岩版 · iOS', '/gamelib/minecraft/ios/'),
    ('基岩版 · Windows', '/gamelib/minecraft/windows/'),
    ('教育版 · UWP', '/gamelib/minecraft/edu-uwp/'),
    ('教育版 · Win32', '/gamelib/minecraft/edu-win32/'),
    ('下载与启动器大全', '/gamelib/minecraft/launchers/'),
    ('FCL 历史版本下载', '/gamelib/minecraft/launchers/fcl/'),
    ('模组加载器', '/gamelib/resources/'),
    *REPOSITORIES,
    ('使用帮助', '/gamelib/minecraft/help/'),
)
MC_ORDER = tuple(name for name, _ in MC_ENTRIES)


def entry_buttons():
    return [f'    [{name}]({url}){{ .md-button .entry-btn }}' for name, url in REPOSITORIES]


def order_entry_buttons(lines):
    """Keep platform counts/URLs; order only entry-button lines, help last."""
    def rank(line):
        label = line.split('[', 1)[-1].split(']', 1)[0]
        return next((i for i, name in enumerate(MC_ORDER) if label == name or label.startswith(name + ' · ')), len(MC_ORDER) - 1)
    positions = [i for i, line in enumerate(lines) if '.entry-btn' in line]
    ordered = sorted((lines[i] for i in positions), key=rank)
    result = list(lines)
    for i, line in zip(positions, ordered):
        result[i] = line
    return result


def _top_rows(text):
    """Return direct LI spans and the closing UL, preserving nested nav bytes."""
    depth = 0
    start = None
    rows = []
    for match in re.finditer(r'<(/?)(ul|li)\b[^>]*>', text, re.I):
        closing, tag = match[1], match[2].lower()
        if tag == 'ul':
            depth += -1 if closing else 1
            if depth == 0:
                return rows, match.start()
        elif depth == 1:
            if not closing:
                start = match.start()
            elif start is not None:
                rows.append((start, match.end()))
                start = None
    raise AssertionError('Minecraft primary navigation list is not balanced')


def navigation_links(text):
    """Normalize direct Minecraft rows without changing nested links or articles."""
    marker = re.search(r'<nav class="md-nav" data-md-level="1" aria-labelledby="__nav_3_label"[^>]*>[\s\S]*?<ul class="md-nav__list"[^>]*>', text)
    if not marker:
        raise AssertionError('Minecraft primary navigation pattern not found')
    # Include the UL opener for a balanced lightweight scanner.
    ul_start = text.rfind('<ul', marker.start(), marker.end())
    source = text[ul_start:]
    spans, close = _top_rows(source)
    rows = []
    for start, end in spans:
        row = source[start:end]
        row = re.sub(r'(<span\b[^>]*class="md-ellipsis"[^>]*>\s*)FCL 历史版本(\s*</span>)', r'\g<1>FCL 历史版本下载\2', row)
        label = re.search(r'<span\b[^>]*class="md-ellipsis"[^>]*>([\s\S]*?)</span>', row)
        name = re.sub(r'\s+', ' ', unescape(re.sub('<[^>]+>', '', label[1]))).strip() if label else ''
        rows.append((name, row))
    names = [name for name, _ in rows]
    for name, url in REPOSITORIES:
        if name not in names:
            rows.append((name, f'<li class="md-nav__item"><a href="{escape(url, quote=True)}" class="md-nav__link"><span class="md-ellipsis">{escape(name)}</span></a></li>'))
    def rank(item):
        name = item[0]
        if name == '专题':
            return -1
        return MC_ORDER.index(name) if name in MC_ORDER else len(MC_ORDER) - 1.5
    rows.sort(key=rank)
    opener_end = source.index('>') + 1
    replacement = source[:opener_end] + ''.join(row for _, row in rows)
    return text[:ul_start] + replacement + source[close:]
