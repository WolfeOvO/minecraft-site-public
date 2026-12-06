"""Minecraft Wiki 版本记录内容。

两份数据：
  - data/wiki_content.json（scripts/wiki_content.py 产出，TTL 30 天）：词条正文结构
    （引言 + 各级标题 + 逐条列表），单版本页用它渲染「版本更新内容」，对齐 mcappx。
  - data/wiki_changelog.json（scripts/wiki_changelog.py 产出）：只有条目名与条目数的摘要，
    在正文结构缺失时作为兜底；两者都没有就只给词条链接，不编造内容。
"""
from __future__ import annotations
from .config import DATA as CLOUD_DATA

import json
import re
from pathlib import Path
from urllib.parse import unquote

CACHE = (CLOUD_DATA / 'wiki_changelog.json')
CONTENT = (CLOUD_DATA / 'wiki_content.json')
MAX_ITEMS = 14
_cache: dict | None = None
_content_cache: dict | None = None
_cache_norm: dict | None = None
_content_norm: dict | None = None
_canonical_aliases: dict | None = None


def _canonical_title(key: str) -> str:
    """Follow only saved API normalization/redirect edges, never version math."""
    global _canonical_aliases
    if _canonical_aliases is None:
        try:
            raw = json.loads((CLOUD_DATA / 'wiki_version_images.json').read_text())
            _canonical_aliases = {_norm(k): _norm(v['title'])
                for k, v in raw.get('pages', {}).items()
                if isinstance(v, dict) and v.get('revid') and isinstance(v.get('title'), str)
                and v.get('status') in ('found', 'no_images', 'partial')
                and _norm(k) != _norm(v['title'])}
        except (OSError, ValueError):
            _canonical_aliases = {}
    title = _norm(key)
    seen = set()
    while title in _canonical_aliases and title not in seen:
        seen.add(title)
        title = _canonical_aliases[title]
    return title if title not in seen else ''


def _norm(key: str) -> str:
    """MediaWiki 里下划线与空格等价：词条 Java版Beta_1.8 也能用「Java版Beta 1.8」命中。

    缓存键按词条原名（含下划线）写入，而 URL 解析出来的是空格形式，两边必须归一，
    否则 Classic/Alpha/Beta 这些带下划线的老版本永远只能回退成一条链接。
    """
    return " ".join(key.replace("_", " ").split())


def _index(data: dict) -> dict:
    idx: dict = {}
    for key, value in data.items():
        idx.setdefault(_norm(key), value)
    return idx


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            _cache = {}
    return _cache


def _content() -> dict:
    """完整「版本更新内容」结构（scripts/wiki_content.py 产出）。"""
    global _content_cache
    if _content_cache is None:
        try:
            raw = json.loads(CONTENT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        from .wiki_private_fixes import repair_cache
        _content_cache = repair_cache(raw)
    return _content_cache


def _lookup(data: dict, normalized: dict | None, key: str):
    if not key:
        return None
    if key in data:
        return data[key]
    hit = (normalized or {}).get(_norm(key))
    if hit:
        return hit
    canonical = _canonical_title(key)
    return data.get(canonical) or (normalized or {}).get(canonical)


def title_from_url(url: str) -> str:
    """zh.minecraft.wiki/w/基岩版26.70.21 → 基岩版26.70.21（带 # 章节的链接不算词条）。"""
    if not url or "#" in url:
        return ""
    m = re.search(r"/w/([^#?]+)", url)
    return unquote(m.group(1)).replace("_", " ") if m else ""


def _keys(version: dict, url: str):
    meta = version.get("meta") or {}
    return (title_from_url(url),
            title_from_url(str(meta.get("wiki") or "")),
            str(version.get("v") or ""))


def entry(version: dict, url: str = "") -> dict | None:
    from .catalog.wiki_queries import bounded_store,lookup
    store=bounded_store()
    if store is not None:
        for key in _keys(version,url):
            if key:
                hit=lookup(store,'wiki_changelog.json',key)
                if hit:return hit
        return None
    global _cache_norm
    data = _load()
    if _cache_norm is None:
        _cache_norm = _index(data)
    for key in _keys(version, url):
        hit = _lookup(data, _cache_norm, key)
        if hit:
            return hit
    return None


def article(version: dict, url: str = "") -> dict | None:
    from .catalog.wiki_queries import bounded_store,lookup
    store=bounded_store()
    if store is not None:
        for key in _keys(version,url):
            if key:
                hit=lookup(store,'wiki_content.json',key)
                if hit:return hit
        return None
    global _content_norm
    data = _content()
    if _content_norm is None:
        _content_norm = _index(data)
    for key in _keys(version, url):
        hit = _lookup(data, _content_norm, key)
        if hit:
            return hit
    return None


def block(version: dict, url: str = "", label: str = "") -> str:
    """摘要兜底：只有章节名与条目名。"""
    item = entry(version, url)
    if not item:
        if not url:
            return ""
        return (f'!!! note "更新内容（Minecraft Wiki）"\n\n'
                f'    该版本的更新内容见 [{label or "Minecraft Wiki 词条"}]({url})。\n')

    title = item.get("title") or label or "Minecraft Wiki"
    lines = [f'??? note "更新内容（Minecraft Wiki · {title}）"', ""]
    intro = (item.get("intro") or "").strip()
    if intro:
        lines.append(f"    {intro}")
        lines.append("")
    for sec in item.get("sections") or []:
        name = (sec.get("name") or "").strip()
        items = [str(x).strip() for x in (sec.get("items") or []) if str(x).strip()]
        if not name or not items:
            continue
        shown = items[:MAX_ITEMS]
        more = len(items) - len(shown)
        tail = f" 等 {len(items)} 项" if more > 0 else ""
        lines.append(f"    - **{name}**（{len(items)} 项）：" + "、".join(shown) + tail)
    if url:
        lines.append("")
        lines.append(f"    [在 Minecraft Wiki 查看完整条目 →]({url})")
    lines.append("")
    return "\n".join(lines)


def article_block(version: dict, url: str = "", label: str = "") -> str:
    """单版本页的「版本更新内容」：标题层级 + 正文句子，直接对齐 Wiki 词条。"""
    doc = article(version, url)
    if not doc:
        return block(version, url, label)
    chunks: list[str] = []
    cur: list[str] = []          # 连续的列表项合成一块，块与块之间一定空一行

    def flush():
        if cur:
            chunks.append("\n".join(cur))
            cur.clear()

    for b in doc.get("blocks") or []:
        kind = b.get("kind")
        text = (b.get("text") or "").strip()
        if not text:
            continue
        if kind == "li":
            cur.append("    " * int(b.get("depth") or 0) + f"- {text}")
            continue
        flush()
        if kind == "h2":
            chunks.append(f"### {text}")
        elif kind == "h3":
            chunks.append(f"#### {text}")
        elif kind == "h4":
            chunks.append(f"##### {text}")
        elif kind == "bold":
            chunks.append(f"**{text}**")
        else:
            chunks.append(text)
    flush()
    parts = ["## 版本更新内容"]
    intro = (doc.get("intro") or "").strip()
    if intro:
        parts.append(intro)
    parts.extend(chunks)
    parts.append(f"来源：[Minecraft Wiki · {doc.get('title') or label}]({doc.get('url') or url})")
    return "\n\n".join(parts)
