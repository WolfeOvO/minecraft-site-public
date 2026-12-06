"""Markdown 构件：tabs / details / 下载按钮。

所有构件都直接返回 Markdown 文本，缩进规则集中在这里，
页面模块只负责「放什么内容、放哪个层级」。
"""

from . import counter
import re


INDENT = "    "


def indent(text, spaces):
    pad = " " * spaces
    return "\n".join((pad + line) if line.strip() else "" for line in text.splitlines())


def tabs(pairs, collapse=False):
    """pymdownx.tabbed（alternate_style）块：[(标签, 正文)]。

    collapse=True 且只有一个选项时不渲染 tab 栏，直接返回正文：单个选项不是选择，
    只留一条只有一项的 tab 行是死控件（用户 2026-11-16 要求省略）。
    """
    pairs = list(pairs)
    if collapse and len(pairs) == 1:
        return pairs[0][1]
    out = []
    for label, body in pairs:
        out.append(f'=== "{label}"')
        out.append("")
        for line in body.splitlines():
            out.append((INDENT + line) if line.strip() else "")
        out.append("")
    return "\n".join(out)


def details(title, body, kind="info", open_=True):
    """pymdownx.details 折叠块；kind 决定配色（success/warning/example/quote/info）。"""
    head = f'???{"+" if open_ else ""} {kind} "{title}"'
    return head + "\n" + indent(body, 4)


def table(headers, rows, align=None):
    """简单表格：align 形如 ["---", "---:", "---"]。"""
    align = align or ["---"] * len(headers)
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join(align) + " |"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


# ---------------------------------------------------------------- 下载按钮

# 下载计数：按钮最右侧的「下载图标 + 次数」（用户 2026-10-27 要求）。
# 数字由构建期从 counts.db 读出（minecraft.counter），点击时由 dlcount.js +1；
# 每 3 位半角逗号、不缩略。图标用 Material 的 download 路径内联，避免依赖 emoji 字体。
DLC_ICON = ('<svg class="dlc-i" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<path fill="currentColor" d="M5,20H19V18H5M19,9H15V3H9V9H5L12,16L19,9Z"/></svg>')


def dlc(url):
    key = counter.key_for(url)
    n = counter.count_for(url)
    # data-search-exclude：运行时统计信息不进入搜索索引。
    return (f'<span class="dlc" data-search-exclude data-k="{key}" data-n="{n}" '
            f'title="本站统计的下载次数：{counter.fmt(n)} 次">'
            f'{DLC_ICON}<span class="dlc-n">{counter.fmt(n)}</span></span>')


def button(url, label="", multi=False, kind="", metadata_caption=False):
    """下载按钮。

    kind="site"  上游不提供直链（防盗链/人机验证）→ 送到源站；
    kind="page"  只有版本页/原帖 → 打开页面；
    其它         → 直链下载按钮。

    计数只加在真正指向下载的按钮上（直链 / 去源站）；「查看原帖」是跳转动作，
    不计入下载次数。
    """
    from .mcappx_entry import is_node, landing_for, valid_page
    from .file_metadata import cache
    saved = cache().get(url)
    if not metadata_caption and saved is not None:
        from .file_metadata import caption
        # Keep an explicitly supplied package identity; URL cache has no owner version.
        version = str(label).split(' · ', 1)[0] if re.search(r'\d+(?:\.\d+)+', str(label)) else ''
        label = caption({'url': url}, version, with_time=False)
        metadata_caption = True
    if metadata_caption:
        from html import escape
        target = landing_for(url) if is_node(url) else canonical_target(url)
        if not target:
            return '_MCAPPX 对应下载页尚未确认。_\n'
        text = escape(str(label or '下载'), quote=False)
        # Escape Markdown syntax and raw HTML; preserve only a text caption.
        text = re.sub(r'([\\\[\]_*`|])', lambda m: '&#' + str(ord(m.group())) + ';', text)
        from .file_metadata import file_title
        title = file_title(url)
        tooltip = ' title="' + escape(title, quote=True).replace('\n', '&#10;') + '"' if title else ''
        facts = getattr(label, 'file_facts', '')
        return (f"[{text} :material-download:{dlc(url)}]({target})"
                '{ .md-button .mc-button .mc-has-dlc' + tooltip + ' }\n'
                + ('\n' + facts + '\n' if facts else ''))
    if is_node(url):
        page = landing_for(url)
        if not page:
            return '_MCAPPX 对应下载页尚未确认。_\n'
        return (f"[MCAPPX 下载页 :material-arrow-top-right:{dlc(url)}]({page})"
                '{ .md-button .mc-button .mc-has-dlc target=_blank rel=noopener }\n')
    if valid_page(url):
        from .mcappx_entry import canonical_page
        url = canonical_page(url)
        return (f"[MCAPPX 下载页 :material-arrow-top-right:{dlc(url)}]({url})"
                '{ .md-button .mc-button .mc-has-dlc target=_blank rel=noopener }\n')
    if kind == "site":
        # 不再挂「↗ 源站」胶囊：按钮文案已经写明去向，胶囊是噪音（用户 2026-10-27）。
        # 高度由 .mc-button 的 min-height 兜住，与下载按钮一致。
        return (f"[{label or '去源站下载'} :material-arrow-top-right:{dlc(url)}]({url})"
                f"{{ .md-button .mc-button .mc-has-dlc }}\n")
    if kind == "page":
        # 「查看原帖」与普通下载按钮同版式（用户 2026-11-16：之前文案居中、也没有次数）：
        # 挂上 dlc() 后由 .dlc 的 margin-left:auto 把文案推到左边、次数贴到右边缘，
        # 高度与左右内边距跟 .mc-has-dlc 按钮完全一致。
        return (f"[查看原帖 :material-arrow-top-right:{dlc(url)}]({url})"
                f"{{ .md-button .mc-button .mc-has-dlc }}\n")
    from html import escape
    text = escape(str(label), quote=False).replace('[', '&#91;').replace(']', '&#93;') if (multi and label) else "下载"
    return (f"[{text} :material-download:{dlc(url)}]({url})"
            f"{{ .md-button .mc-button .mc-has-dlc }}\n")


def canonical_target(url):
    from .mcappx_entry import valid_page, canonical_page
    return canonical_page(url) if valid_page(url) else url


def render_urls(urls, metadata_caption=False):
    """逐条按钮。有明确版本时写版本；没有版本标签时只写「下载」。"""
    total = len(urls)
    from .file_metadata import Caption
    metadata_caption = metadata_caption or any(isinstance(label, Caption) for label, _url, _kind in urls)
    if metadata_caption:
        return '\n'.join(button(url, label, kind=kind, metadata_caption=True)
                         for label, url, kind in urls)
    captions = [str(label or '').strip() for label, _u, _k in urls]
    counts = {}
    for caption in captions:
        counts[caption] = counts.get(caption, 0) + 1

    def resolved(index, caption):
        if not caption:
            return '下载'
        if counts[caption] > 1:
            return f'{caption} · 第 {index}/{total} 条'
        return caption

    if total > 1:
        return "\n".join(button(url, resolved(i + 1, captions[i]), True, kind)
                         for i, (_label, url, kind) in enumerate(urls))
    label, url, kind = urls[0]
    caption = resolved(1, label)
    meaningful = bool(re.search(r'\d+(?:\.\d+)+|来源原编号|来源共用链接|克隆版|已压缩|原始包', caption))
    return button(url, caption if meaningful or kind == "site" else "", meaningful, kind)


