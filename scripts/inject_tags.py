#!/usr/bin/env python3
"""给 Zensical 产物补 tags：页面顶部胶囊 + /tags/ 索引页。

为什么不用 zensical 自带的 tags 插件：0.0.74 在 3,500+ 个带 tags 的页面上
内存会爆（实测峰值 6G+，加 12G swap 仍被 OOM）；去掉插件后同一份文档
17 分钟、峰值 1.56G 就能构建完。搜索索引的 tags 来自 front matter，与插件无关，
所以筛选面板（Filters → Tags）不启用插件也照常工作；本脚本只补两处可见 UI：

  1. 每个页面 <article> 开头插入 <nav class="md-tags"> 胶囊（与 Material 同款 DOM，
     modern 主题自带 .md-tag 样式），链接指向 /tags/#tag:<slug>。
  2. /tags/ 页面原本只有一句说明，这里填成「标签 → 页面列表」，锚点与胶囊一致。

用法：python3 scripts/inject_tags.py <site_dir> [--docs docs]
"""
from __future__ import annotations

import html
import os
import pathlib
import re
import sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = pathlib.Path(os.environ.get('MINECRAFT_DOCS') or ROOT/'build/docs')

FM = re.compile(r"^---\n(.*?)\n---\n", re.S)
H1 = re.compile(r"^#\s+(.+?)\s*$", re.M)
TAG_LINE = re.compile(r"^\s+-\s+(.*?)\s*$")


def parse_front_matter(text: str) -> dict[str, object]:
    m = FM.match(text)
    if not m:
        return {}
    out: dict[str, object] = {}
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line or line.startswith((" ", "\t", "#")):
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, _, rest = line.partition(":")
        key, rest = key.strip(), rest.strip()
        if key == "tags":
            if rest.startswith("["):
                vals = [v.strip().strip("\"'") for v in rest.strip("[]").split(",") if v.strip()]
                out["tags"] = vals
                i += 1
                continue
            vals = []
            i += 1
            while i < len(lines):
                tm = TAG_LINE.match(lines[i])
                if not tm:
                    break
                vals.append(tm.group(1).strip().strip("\"'"))
                i += 1
            out["tags"] = vals
            continue
        i += 1
    return out


def page_url(md: pathlib.Path) -> str:
    rel = md.relative_to(DOCS)
    if rel.name == "index.md":
        parts = rel.parts[:-1]
    else:
        parts = rel.parts[:-1] + (rel.stem,)
    return "/".join(parts) + "/" if parts else ""


def slug(tag: str) -> str:
    return tag.lower().replace(" ", "-")


def collect() -> tuple[dict[pathlib.Path, list[str]], dict[str, list[tuple[str, str]]]]:
    """返回 (md 文件 → 标签, 标签 → [(标题, URL)])。"""
    by_md: dict[pathlib.Path, list[str]] = {}
    by_tag: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for md in sorted(DOCS.rglob("*.md")):
        if md.relative_to(DOCS).parts[0] == "superpowers":
            continue
        try:
            text = md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = parse_front_matter(text)
        tags = [str(t) for t in (fm.get("tags") or [])]
        if not tags:
            continue
        by_md[md] = tags
        h1 = H1.search(text[FM.match(text).end():] if FM.match(text) else text)
        from markdown_style import title_text
        title = title_text(text) or md.stem
        url = page_url(md)
        for tag in tags:
            by_tag[tag].append((title, url))
    for tag in by_tag:
        by_tag[tag].sort(key=lambda x: x[0])
    return by_md, dict(by_tag)


def chips(tags: list[str], up: str) -> str:
    links = "".join(
        f'<a href="{up}tags/#tag:{html.escape(slug(t), quote=True)}" class="md-tag">{html.escape(t)}</a>'
        for t in tags
    )
    return f'<nav class="md-tags">{links}</nav>'


def inject_chips(site: pathlib.Path, by_md: dict[pathlib.Path, list[str]]) -> int:
    touched = 0
    marker = '<article class="md-content__inner md-typeset">'
    nav_re = re.compile(r'<nav class="md-tags">.*?</nav>', re.S)
    for page in site.rglob("*.html"):
        rel = page.relative_to(site)
        if rel.name == "index.html":
            d = rel.parent
            md = DOCS / d / "index.md"
            if not md.exists():
                md = DOCS / (str(d) + ".md")
        else:
            md = DOCS / rel.with_suffix(".md")
        tags = by_md.get(md)
        if not tags:
            continue
        text = page.read_text(encoding="utf-8", errors="replace")
        pos = text.find(marker)
        if pos < 0:
            continue
        body_start = pos + len(marker)
        end = text.find("</article>", body_start)
        if end < 0:
            continue
        body = text[body_start:end]
        cleaned = nav_re.sub("", body).lstrip("\n")
        up = "../" * len(rel.parts[:-1])
        new_body = "\n" + chips(tags, up) + cleaned
        if new_body == body:
            continue
        text = text[:body_start] + new_body + text[end:]
        page.write_text(text, encoding="utf-8")
        touched += 1
    return touched


def fill_tags_page(site: pathlib.Path, by_tag: dict[str, list[tuple[str, str]]]) -> int:
    page = site / "tags" / "index.html"
    if not page.exists():
        return 0
    text = page.read_text(encoding="utf-8", errors="replace")
    if 'id="tag:' in text:
        return 0
    start = text.find('<article class="md-content__inner md-typeset">')
    if start < 0:
        return 0
    body_start = start + len('<article class="md-content__inner md-typeset">')
    end = text.find("</article>", body_start)
    if end < 0:
        return 0

    total = sum(len(v) for v in by_tag.values())
    parts = [
        '<h1 id="tags">标签<a class="headerlink" href="#tags" title="Permanent link">&para;</a></h1>',
        f"<p>按标签浏览版本库页面：{len(by_tag)} 个标签、{total} 个页面条目。</p>",
    ]
    for tag in sorted(by_tag, key=lambda t: (-len(by_tag[t]), t.lower())):
        pages = by_tag[tag]
        parts.append(
            f'<h2 id="tag:{html.escape(slug(tag), quote=True)}">{html.escape(tag)}'
            f'<span class="tag-count"> · {len(pages)}</span></h2>'
        )
        parts.append("<ul>")
        for title, url in pages:
            href = "../" + url if url else "../"
            parts.append(f'<li><a href="{html.escape(href, quote=True)}">{html.escape(title)}</a></li>')
        parts.append("</ul>")
    page.write_text(text[:body_start] + "\n" + "\n".join(parts) + "\n" + text[end:], encoding="utf-8")
    return 1


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("-")]
    if not args:
        print("用法：inject_tags.py <site_dir>", file=sys.stderr)
        return 2
    site = pathlib.Path(args[0])
    if not (site / "index.html").exists():
        print(f"[inject_tags] 不是站点目录：{site}", file=sys.stderr)
        return 1
    by_md, by_tag = collect()
    n_chips = inject_chips(site, by_md)
    n_page = fill_tags_page(site, by_tag)
    print(f"[inject_tags] 胶囊 {n_chips} 页 / 标签 {len(by_tag)} 个 / tags 索引页 {n_page}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
