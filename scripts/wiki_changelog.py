#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓 Minecraft Wiki（中文）版本词条的「更新日志」摘要，供 Telegram 推送与人工查看。

数据来源：`https://zh.minecraft.wiki/api.php?action=parse&prop=wikitext&page=<词条>`，
只读 wikitext（页面本体被 Anubis 挡在浏览器后面，API 用浏览器 UA 正常返回）。

解析出：
    intro     词条首段（「X是基岩版的一次次要更新，发布于…，加入了…」）
    sections  二级章节（新内容 / 更改 / 修复 / …），每节的条目名与条目数
产出缓存：/data/minecraft-sources/data/wiki_changelog.json（按词条标题，TTL 7 天）

用法：
    /usr/bin/python3 scripts/wiki_changelog.py show <词条>        打印解析结果
    /usr/bin/python3 scripts/wiki_changelog.py digest <dev> <ver> 打印 Telegram 摘要
    /usr/bin/python3 scripts/wiki_changelog.py refresh <dev> <ver> [<ver> …]  重新抓取
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
CACHE = DATA / "wiki_changelog.json"
API = "https://zh.minecraft.wiki/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TTL = 7 * 86400
SECTIONS_OF_INTEREST = ("新内容", "更改", "修复", "修复与更改", "更改与修复", "其他更改", "技术性")

# ---------------------------------------------------------------- 抓取
def api_wikitext(title: str) -> str | None:
    params = {
        "action": "parse", "format": "json", "prop": "wikitext",
        "page": title, "redirects": "1",
    }
    cmd = ["curl", "-sS", "-A", UA, "--max-time", "25", API]
    for key, val in params.items():
        cmd += ["--data-urlencode", f"{key}={val}"]
    raw = subprocess.run(cmd + ["--get"], capture_output=True, text=True, timeout=40).stdout
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    parse = payload.get("parse") or {}
    node = parse.get("wikitext") or {}
    if isinstance(node, dict):
        return node.get("*")
    return None


def load_cache() -> dict:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def save_cache(cache: dict):
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 词条名
def page_title(dev: str, version: str) -> str | None:
    """优先用已有解析结果里的真实词条名，其次按命名规则猜。"""
    try:
        pages = json.loads((DATA / "wiki_pages.json").read_text(encoding="utf-8"))
        url = (pages.get(dev) or {}).get(version)
        if url:
            name = urllib.parse.unquote(url.rsplit("/w/", 1)[-1])
            if name:
                return name
    except (OSError, ValueError):
        pass
    try:
        devdoc = json.loads((DATA / "wiki_dev.json").read_text(encoding="utf-8"))
        hit = (devdoc.get("builds") or {}).get(version)
        if hit and hit.get("page"):
            return hit["page"]
    except (OSError, ValueError):
        pass
    if dev == "java":
        return f"Java版{version}"
    if dev in ("android", "ios", "windows"):
        if re.match(r"^(0\.|1\.0\.0)", version) or version.startswith("Alpha"):
            return f"携带版{version}"
        return f"基岩版{version}"
    return None


# ---------------------------------------------------------------- 解析
SIMPLE_TEMPLATES = {
    "el": lambda a: {"be": "基岩版", "je": "Java版", "bedrock": "基岩版",
                     "java": "Java版", "pe": "携带版", "edu": "教育版"}.get(a[0].strip().lower(), a[0]) if a else "",
    "cmd": lambda a: "".join(f"/{x.strip()}" for x in a if x.strip()),
    "cd": lambda a: a[0] if a else "",
    "pa": lambda a: a[0] if a else "",
    "tr": lambda a: a[0] if a else "",
    "tooltip": lambda a: a[0] if a else "",
    "frac": lambda a: f"{a[0]}/{a[1]}" if len(a) > 1 else (a[0] if a else ""),
    "nbsp": lambda a: " ",
    "code": lambda a: a[0] if a else "",
}


def split_params(body: str) -> list[str]:
    """按顶层 `|` 切模板参数（忽略嵌套模板/链接里的竖线）。"""
    out, depth, buf, link = [], 0, [], 0
    i = 0
    while i < len(body):
        ch = body[i]
        if body.startswith("{{", i):
            depth += 1
            buf.append("{{")
            i += 2
            continue
        if body.startswith("}}", i) and depth:
            depth -= 1
            buf.append("}}")
            i += 2
            continue
        if body.startswith("[[", i):
            link += 1
            buf.append("[[")
            i += 2
            continue
        if body.startswith("]]", i) and link:
            link -= 1
            buf.append("]]")
            i += 2
            continue
        if ch == "|" and depth == 0 and link == 0:
            out.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    out.append("".join(buf))
    return out


def expand_templates(text: str) -> str:
    """把白名单模板换成正文，其余模板整体丢弃（含嵌套）。"""
    out = []
    i = 0
    while i < len(text):
        if text.startswith("{{", i):
            depth, j = 0, i
            while j < len(text):
                if text.startswith("{{", j):
                    depth += 1
                    j += 2
                    continue
                if text.startswith("}}", j):
                    depth -= 1
                    j += 2
                    if depth == 0:
                        break
                    continue
                j += 1
            body = text[i + 2:j - 2]
            parts = split_params(body)
            name = parts[0].strip().lower() if parts else ""
            args = [p.strip() for p in parts[1:]]
            args = [a for a in args if "=" not in a or a.split("=", 1)[1].strip()]
            fn = SIMPLE_TEMPLATES.get(name)
            out.append(fn(args) if fn else "")
            i = j
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def clean(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<ref[^>/]*/>", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"\[\[(?:File|Image|文件|图像|分类|Category):[^\]]*\]\]", "", text, flags=re.I)
    text = re.sub(r"</?(onlyinclude|noinclude|includeonly|div|span|br|small|big|center|code|tt|pre)[^>]*>", "", text)
    text = expand_templates(text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]+\s+([^\]]*)\]", r"\1", text)
    text = re.sub(r"\[https?://[^\]]+\]", "", text)
    text = text.replace("'''", "").replace("''", "")
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def fixes_count(raw: str) -> int:
    """Java 版的「修复」章节用 {{fixes|id|描述|…}} 模板，条目是纯数字参数。"""
    m = re.search(r"\{\{fixes\b", raw, re.I)
    if not m:
        return 0
    depth, j, i = 0, m.start(), m.start()
    while j < len(raw):
        if raw.startswith("{{", j):
            depth += 1
            j += 2
            continue
        if raw.startswith("}}", j):
            depth -= 1
            j += 2
            if depth == 0:
                break
            continue
        j += 1
    parts = split_params(raw[i + 2:j - 2])
    return sum(1 for p in parts[1:] if re.fullmatch(r"\d+", p.strip()))


def parse(wikitext: str) -> dict:
    text = re.sub(r"<!--.*?-->", "", wikitext, flags=re.S)
    lines = text.split("\n")
    intro_lines, sections = [], []
    current = None
    sub = None
    in_infobox = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("{{Infobox") or stripped.startswith("{{infobox"):
            in_infobox = 1
            continue
        if in_infobox:
            in_infobox += stripped.count("{{") - stripped.count("}}")
            if stripped.startswith("}}") and in_infobox <= 0:
                in_infobox = 0
            continue
        m2 = re.match(r"^==\s*([^=\s][^=]*?)\s*==\s*$", stripped)
        if m2:
            current = {"name": clean(m2.group(1)), "subs": [], "items": [], "bullets": 0, "raw": []}
            sections.append(current)
            sub = None
            continue
        m3 = re.match(r"^===\s*([^=\s][^=]*?)\s*===\s*$", stripped)
        if m3:
            sub = clean(m3.group(1)) if current else None
            if current:
                current["subs"].append(sub)
            continue
        if current is None:
            intro_lines.append(line)
            continue
        current["raw"].append(line)
        item = re.match(r"^'''(.+?)'''", stripped)
        if item:
            label = clean(item.group(1))
            if label and label not in current["items"]:
                current["items"].append(label)
            current["bullets"] += 1
            continue
        if re.match(r"^\*\s", stripped):
            current["bullets"] += 1

    intro = ""
    for block in re.split(r"\n\s*\n", "\n".join(intro_lines)):
        cand = clean(block)
        cand = re.sub(r"\s+", " ", cand).strip()
        if len(cand) >= 30 and not cand.startswith("{{"):
            intro = cand
            break
    out_sections = []
    for sec in sections:
        raw = "\n".join(sec["raw"])
        count = len(sec["items"]) or fixes_count(raw) or sec["bullets"]
        out_sections.append({
            "name": sec["name"],
            "subs": sec["subs"],
            "items": sec["items"][:40],
            "count": count,
        })
    return {"intro": intro, "sections": out_sections}


def fetch(title: str, force: bool = False) -> dict | None:
    cache = load_cache()
    hit = cache.get(title)
    if hit and not force and time.time() - hit.get("fetched", 0) < TTL:
        return hit
    wikitext = api_wikitext(title)
    if not wikitext:
        return None
    parsed = parse(wikitext)
    if not parsed["intro"] and not parsed["sections"]:
        return None
    parsed["title"] = title
    parsed["url"] = "https://zh.minecraft.wiki/w/" + urllib.parse.quote(title.replace(" ", "_"))
    parsed["fetched"] = int(time.time())
    cache[title] = parsed
    save_cache(cache)
    return parsed


# ---------------------------------------------------------------- 摘要
def summary_counts(doc: dict) -> list[tuple[str, int, list[str]]]:
    out = []
    for sec in doc.get("sections") or []:
        name = sec.get("name") or ""
        count = sec.get("count") or 0
        if not count or not any(k in name for k in SECTIONS_OF_INTEREST):
            continue
        out.append((name, count, sec.get("items") or []))
    return out


def trim_intro(intro: str, limit: int = 190) -> str:
    intro = re.sub(r"^(beta|preview|Beta|Preview)\s*", "", intro).strip()
    if len(intro) <= limit:
        return intro
    cut = intro[:limit]
    for sep in ("。", "；", "，", " "):
        idx = cut.rfind(sep)
        if idx > limit * 0.55:
            return cut[:idx] + "…"
    return cut + "…"


def digest_html(dev: str, version: str, intro_limit: int = 190, name_limit: int = 5) -> str | None:
    """给 Telegram 用的 HTML 片段（1–3 行）。没有词条或解析失败返回 None。"""
    title = page_title(dev, version)
    if not title:
        return None
    doc = fetch(title)
    if not doc:
        return None
    url = doc.get("url") or ""
    counts = summary_counts(doc)
    head = f'📋 <a href="{url}">Wiki 更新日志</a>'
    prefix = "Java版" if dev == "java" else ("携带版" if re.match(r"^(0\.|1\.0\.0)", str(version)) else "基岩版")
    if title != f"{prefix}{version}":
        head += f"（{html_escape(title)}）"
    if counts:
        head += " · " + " / ".join(f"{name} {n} 项" for name, n, _ in counts)
    lines = [head]
    intro = trim_intro(doc.get("intro") or "", intro_limit)
    if intro:
        lines.append(f"<i>{html_escape(intro)}</i>")
    picks = []
    for name, _n, items in counts:
        if name not in ("新内容", "更改"):
            continue
        names = [i for i in items if i][:name_limit]
        if names:
            picks.append(f"{name}：" + "、".join(names) + ("…" if len(items) > len(names) else ""))
        if len(picks) >= 2:
            break
    if picks:
        lines.append("<i>" + html_escape("　".join(picks)) + "</i>")
    return "\n".join(lines)


def html_escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "show" and len(argv) > 1:
        doc = fetch(argv[1])
        print(json.dumps(doc, ensure_ascii=False, indent=1) if doc else "（无词条/抓取失败）")
        return 0
    if cmd == "digest" and len(argv) > 2:
        print(digest_html(argv[1], argv[2]) or "（无词条/抓取失败）")
        return 0
    if cmd == "refresh" and len(argv) > 2:
        dev = argv[1]
        for ver in argv[2:]:
            title = page_title(dev, ver)
            doc = fetch(title, force=True) if title else None
            print(f"{dev} {ver} → {title} {'ok' if doc else 'fail'}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
