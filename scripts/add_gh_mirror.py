#!/usr/bin/env python3
"""给站内所有 GitHub 资源直链补一条 ghfast.top 镜像链接。

构建后处理：扫 site/ 下的 HTML，凡是 release 附件、raw 文件、源码压缩包的
github.com / raw.githubusercontent.com 直链，都在同一位置追加一个「镜像」链接，
指向 https://ghfast.top/<原地址>。这样国内网络打不开 GitHub 时还有备用通道。

用法：python3 scripts/add_gh_mirror.py site [zpreview-site ...]
幂等：同一 href 后面已经有 ghfast.top 链接就不再插。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

MIRROR = "https://ghfast.top/"
ANCHOR = re.compile(r'<a\b[^>]*href="(https?://(?:github\.com|raw\.githubusercontent\.com|objects\.githubusercontent\.com)/[^"]+)"[^>]*>.*?</a>', re.S)
DOWNLOADS = (
    "/releases/download/",
    "/releases/latest/download/",
    "/raw/",
    "/archive/",
    "raw.githubusercontent.com/",
    "objects.githubusercontent.com/",
)
INLINE = ('<a class="gh-mirror" href="{url}" target="_blank" rel="noopener" '
          'title="ghfast.top 加速镜像（GitHub 直连打不开时用）" '
          'style="display:inline-block;margin-left:.35rem;padding:0 .3rem;'
          'border:1px solid rgba(128,128,128,.35);border-radius:.2rem;font-size:.62rem;'
          'line-height:1.5;text-decoration:none;vertical-align:.05rem;opacity:.8">镜像</a>')


def is_download(href: str) -> bool:
    low = href.lower()
    return any(key in low for key in DOWNLOADS)


def patch_html(text: str) -> tuple[str, int]:
    added = 0
    already = set(re.findall(r'ghfast\.top/(https?://[^"\s]+)', text))

    def repl(match: re.Match) -> str:
        nonlocal added
        href = match.group(1)
        block = match.group(0)
        if not is_download(href) or href in already:
            return block
        # md-button 由「下载选项」下拉接管（源站 + 镜像两项），不再单独插镜像标签
        if "md-button" in block:
            return block
        already.add(href)
        added += 1
        return block + " " + INLINE.format(url=MIRROR + href)

    return ANCHOR.sub(repl, text), added


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: add_gh_mirror.py <site_dir> [...]", file=sys.stderr)
        return 2
    total_files = 0
    total_links = 0
    for raw in argv:
        root = Path(raw)
        if not root.is_dir():
            print(f"[mirror] skip {root} (不存在)", file=sys.stderr)
            continue
        files = links = 0
        for path in root.rglob("*.html"):
            text = path.read_text("utf-8", "replace")
            if "github.com" not in text and "raw.githubusercontent.com" not in text:
                continue
            new, added = patch_html(text)
            if added:
                path.write_text(new, "utf-8")
                files += 1
                links += added
        print(f"[mirror] {root}: {links} 条镜像 / {files} 个页面")
        total_files += files
        total_links += links
    print(f"MIRROR_OK {total_links} links in {total_files} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
