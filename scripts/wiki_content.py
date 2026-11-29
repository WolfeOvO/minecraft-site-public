#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把中文 Minecraft Wiki 的版本词条解析成「版本更新内容」结构，供单版本页直接渲染。

与 scripts/wiki_changelog.py 的区别：那个只留「条目名 + 条目数」给 Telegram 摘要用；
这里保留**正文句子**（修复了什么、改了什么），并按 Wiki 的标题层级输出，
效果对齐 mcappx 单版本页的「版本更新内容」。

产出：/data/minecraft-sources/data/wiki_content.json（按词条标题，TTL 30 天）

用法：
    /usr/bin/python3 scripts/wiki_content.py show 基岩版26.13
    /usr/bin/python3 scripts/wiki_content.py refresh 基岩版26.13 …
    /usr/bin/python3 scripts/wiki_content.py backfill [--limit N] [--dev android]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wiki_changelog as wc  # noqa: E402  复用 API 抓取与词条名解析

ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def title_for(dev: str, version: dict) -> str | None:
    """词条名必须和渲染时用的完全一致（cards._wiki_link → wikicontent.title_from_url）。

    只按命名规则猜会漏掉教育版（page_title 不认识 edu_uwp/edu_win32），
    也会和 wiki_pages.json 里解析好的词条对不上，页面就只剩一条链接。
    """
    try:
        from minecraft import cards, wikicontent
        url, _label = cards._wiki_link(version)
        # 章节/版本记录不是该版本的独立词条，禁止退回猜名后抓整篇。
        if url:
            return wikicontent.title_from_url(url) or None
    except Exception:
        pass
    return wc.page_title(dev, version["v"])


DATA = Path("/data/minecraft-sources/data")
CACHE = DATA / "wiki_content.json"
TTL = 30 * 86400
KEEP_SECTIONS = ("新内容", "更改", "修复", "修复与更改", "更改与修复", "其他更改", "技术性",
                 "实验性", "实验性玩法", "新增内容", "变更", "修复漏洞")
DROP_SECTIONS = ("参考", "导航", "画廊", "视频", "漏洞", "历史", "你知道吗", "注释", "外部链接",
                 "参见", "另见", "图集", "音效", "数据值", "进度", "成就")
SUBS = []

# ---------------------------------------------------------------- 清洗
def _clean_inline(text: str) -> str:
    t = text
    # 文件 / 分类 / 跨语言链接整条丢弃
    t = re.sub(r"\[\[(File|文件|Image|Category|分类):[^\]]*\]\]", "", t, flags=re.I)
    # {{bug|MCPE-xxx}} → （MCPE-xxx 链接）
    def bug(m):
        key = m.group(1).strip()
        return f"[{key}](https://bugs.mojang.com/browse/{key})"
    t = re.sub(r"\{\{\s*bug\s*\|\s*([A-Za-z]+-\d+)[^}]*\}\}", bug, t, flags=re.I)
    # {{cmd|link=none|effect @e}} → `effect @e`
    def cmd(m):
        parts = [p for p in m.group(1).split("|") if "=" not in p]
        return "`" + (parts[-1].strip() if parts else "") + "`"
    t = re.sub(r"\{\{\s*cmd\s*\|([^}]*)\}\}", cmd, t, flags=re.I)
    # {{tr|a|b}} / {{tp|a|b}} → a
    t = re.sub(r"\{\{\s*(tr|tp|tt|ucfirst)\s*\|([^|}]*)[^}]*\}\}",
               lambda m: m.group(2).strip(), t, flags=re.I)
    # {{el|be|je}} → 基岩版 / Java版
    def el(m):
        names = {"be": "基岩版", "je": "Java版", "bedrock": "基岩版", "java": "Java版",
                 "ee": "教育版", "ce": "原主机版"}
        out = [names[p.strip().lower()] for p in m.group(1).split("|") if p.strip().lower() in names]
        return "、".join(dict.fromkeys(out)) or ""
    t = re.sub(r"\{\{\s*el\s*\|([^}]*)\}\}", el, t, flags=re.I)
    # 其余模板：有位置的保留第一个位置参数，否则丢弃
    def tmpl(m):
        body = m.group(1)
        parts = [p for p in body.split("|")[1:] if "=" not in p]
        return parts[0].strip() if parts else ""
    for _ in range(3):                       # 嵌套模板多清几轮
        t = re.sub(r"\{\{([^{}]*)\}\}", tmpl, t)
    # [[A|B]] → B ; [[A]] → A
    t = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", lambda m: m.group(2), t)
    t = re.sub(r"\[\[([^\]]+)\]\]", lambda m: m.group(1), t)
    # [https://x y] → y
    t = re.sub(r"\[https?://\S+\s+([^\]]+)\]", lambda m: m.group(1), t)
    t = re.sub(r"\[(https?://\S+)\]", lambda m: m.group(1), t)
    # 粗体/斜体
    t = re.sub(r"'{2,}", "", t)
    # HTML 标签与实体
    t = re.sub(r"<[^>]+>", "", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"[ \t]+", " ", t).strip()


def _split_top(text: str) -> list[str]:
    """按顶层 | 切分模板参数（不切进 {{…}} / [[…]] 里）。"""
    parts: list[str] = []
    cur = ""
    depth_t = depth_l = 0
    i = 0
    while i < len(text):
        if text.startswith("{{", i):
            depth_t += 1; cur += "{{"; i += 2; continue
        if text.startswith("}}", i):
            depth_t -= 1; cur += "}}"; i += 2; continue
        if text.startswith("[[", i):
            depth_l += 1; cur += "[["; i += 2; continue
        if text.startswith("]]", i):
            depth_l -= 1; cur += "]]"; i += 2; continue
        ch = text[i]
        if ch == "|" and depth_t == 0 and depth_l == 0:
            parts.append(cur); cur = ""; i += 1; continue
        cur += ch; i += 1
    parts.append(cur)
    return parts


def _base_version(fixedin: str) -> str:
    return (fixedin or "").split()[0] if fixedin else ""


def _parse_fixes(buf: str) -> list[dict]:
    """保留公开工单号及 priv/private 下仅有序号的修复说明。"""
    body = re.sub(r"</?onlyinclude>", "", buf).strip()
    if body.startswith("{{"):
        body = body[2:]
    if body.endswith("}}"):
        body = body[:-2]
    params = _split_top(body)
    if params and params[0].strip().lower().startswith("fixes"):
        params = params[1:]
    fixedin = ""
    project = "MC"
    positional = []
    for raw in params:
        p = re.sub(r"</?onlyinclude>", "", raw.strip()).strip()
        named = re.match(r"^([A-Za-z_]+)=(.*)$", p, re.S)
        if named:
            k, v = named.groups()
            if k == "fixedin":
                fixedin = v.strip()
            elif k == "project" and re.fullmatch(r"[A-Z][A-Z0-9]+", v.strip()):
                project = v.strip()
        else:
            positional.append(p)
    out: list[dict] = []
    i = 0
    while i < len(positional):
        p = positional[i]
        i += 1
        if p.startswith(";"):
            key = p[1:].strip()
            label = {"dev": f"{_base_version(fixedin)}开发版本的漏洞",
                     "prev": "上个开发版本的漏洞", "previous": "上个开发版本的漏洞",
                     "old": "更早开发版本的漏洞", "priv": "未公开漏洞", "private": "未公开漏洞",
                     "hotfix": "当前版本的热修复漏洞", "hotfix-launcher": "通过启动器更新热修复的漏洞",
                     "other": "其他漏洞"}.get(key, key)
            if label:
                out.append({"kind": "bold", "text": label})
            continue
        if not p:
            continue
        description = ""
        if i < len(positional) and not positional[i].startswith(";"):
            description = _clean_inline(positional[i].removeprefix("\\"))
            i += 1
        # Mirror Module:Fixes: numeric or project-qualified IDs have public bug
        # identities; placeholders such as ``1.`` are unordered descriptions.
        if re.fullmatch(r"(?:[A-Z][A-Z0-9]+-)?\d+", p):
            ident = p if "-" in p else f"{project}-{p}"
            out.append({"kind": "li", "text": ident + (" — " + description if description else "")})
        elif description:
            out.append({"kind": "li", "text": description})
    return out


def parse(wikitext: str) -> dict:
    """wikitext → {intro, blocks:[{kind,text,depth}]}"""
    lines = wikitext.splitlines()
    intro: list[str] = []
    blocks: list[dict] = []
    dropping = False
    i = 0
    # 首段：第一个 == 之前、非模板/非列表的正文
    while i < len(lines) and not lines[i].startswith("=="):
        raw = lines[i].strip()
        if raw and not raw.startswith(("{{", "|", "[[", "__", "<")):
            txt = _clean_inline(raw)
            if txt and not txt.startswith("{{"):
                intro.append(txt)
        i += 1

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        # 多行 {{fixes|…}}（Java 版的「修复」全靠它，之前整段被丢掉）
        if stripped.lower().startswith("{{fixes"):
            buf = stripped
            while buf.count("{{") > buf.count("}}") and i + 1 < len(lines):
                i += 1
                buf += "\n" + lines[i]
            if not dropping:
                blocks.extend(_parse_fixes(buf))
            i += 1
            continue

        m = re.match(r"^(={2,4})\s*(.+?)\s*\1\s*$", line)
        if m:
            level = len(m.group(1))
            title = _clean_inline(m.group(2))
            if level == 2:
                dropping = any(d in title for d in DROP_SECTIONS)
                if not dropping and title:
                    blocks.append({"kind": "h2", "text": title})
            elif not dropping and title:
                blocks.append({"kind": "h3" if level == 3 else "h4", "text": title})
            i += 1
            continue

        if dropping:
            i += 1
            continue

        if not stripped or stripped.startswith(("{{", "|", "<", "__", "[[Category", "[[分类")):
            i += 1
            continue

        if stripped.startswith("'''") and stripped.endswith("'''") and len(stripped) > 6:
            txt = _clean_inline(stripped)
            if txt:
                blocks.append({"kind": "bold", "text": txt})
            i += 1
            continue

        m = re.match(r"^(\*+)\s*(.+)$", stripped)
        if m:
            depth = len(m.group(1)) - 1
            txt = _clean_inline(m.group(2))
            if txt:
                blocks.append({"kind": "li", "text": txt, "depth": min(depth, 2)})
            i += 1
            continue

        if stripped.startswith((";", ":")):
            txt = _clean_inline(stripped[1:])
            if txt:
                blocks.append({"kind": "p", "text": txt})
        i += 1

    intro_txt = ""
    try:
        intro_txt = (wc.parse(wikitext).get("intro") or "").strip()
    except Exception:
        intro_txt = ""
    if not intro_txt and intro:
        intro_txt = _clean_inline(" ".join(intro[:3]))
    return {"intro": intro_txt, "blocks": _trim(blocks)}


def _trim(blocks: list[dict]) -> list[dict]:
    """去掉连续的重复标题、空标题。"""
    out: list[dict] = []
    for b in blocks:
        if not b.get("text"):
            continue
        if out and b["kind"] in ("h2", "h3", "h4", "bold") and out[-1]["text"] == b["text"] \
                and out[-1]["kind"] == b["kind"]:
            continue
        out.append(b)
    return out


# ---------------------------------------------------------------- 缓存
def load_cache() -> dict:
    if CACHE.exists():
        try:
            raw = json.loads(CACHE.read_text(encoding="utf-8"))
        except ValueError:
            return {}
        return raw
    return {}


def save_cache(cache: dict):
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def fetch(title: str, force: bool = False) -> dict | None:
    cache = load_cache()
    hit = cache.get(title)
    if hit and not force and time.time() - hit.get("fetched", 0) < TTL:
        return hit
    wikitext = wc.api_wikitext(title)
    if not wikitext:
        return None
    parsed = parse(wikitext)
    if not parsed["blocks"] and not parsed["intro"]:
        return None
    parsed["title"] = title
    parsed["url"] = "https://zh.minecraft.wiki/w/" + urllib.parse.quote(title.replace(" ", "_"))
    parsed["fetched"] = int(time.time())
    cache[title] = parsed
    save_cache(cache)
    return parsed


def backfill(dev: str = "", limit: int = 0, force: bool = False, workers: int = 5,
             missing_only: bool = False, retry_state: Path | None = None,
             retry_after: int = 86400) -> None:
    """同步只补缺失正文和已知的旧解析错误；抓取失败独立退避。"""
    cache = load_cache()
    retry_state = retry_state or DATA / "wiki_content_retry.json"
    attempts = {}
    if missing_only:
        try:
            attempts = json.loads(retry_state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    now = time.time()
    from minecraft.wikicontent import _norm
    cached_titles = {_norm(key) for key, value in cache.items()
                     if value and (value.get("intro") or value.get("blocks"))}
    legacy_keys: dict[str, list[str]] = {}
    if missing_only:
        for key, value in cache.items():
            if any(b.get("kind") == "bold" and b.get("text") in ("priv", "private")
                   for b in (value or {}).get("blocks") or []):
                legacy_keys.setdefault(_norm(key), []).append(key)
    deps = (dev,) if dev else ("android", "windows", "ios", "java", "edu_uwp", "edu_win32", "stardew")
    repairs: list[str] = []
    todo: list[str] = []
    seen: set[str] = set()
    for d in deps:
        path = DATA / f"{d}.json"
        if not path.exists():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        for v in doc.get("versions") or []:
            # wiki_only 占位版本页同样会渲染正文，不能按 offers 过滤。
            title = title_for(d, v)
            if not title:
                continue
            key = _norm(title) if missing_only else title
            if key in seen:
                continue
            seen.add(key)
            if missing_only:
                if now - attempts.get(title, 0) < retry_after:
                    continue
                if key in legacy_keys:
                    repairs.append(title)
                elif key not in cached_titles:
                    todo.append(title)
                continue
            hit = cache.get(title)
            if hit and not force and now - hit.get("fetched", 0) < TTL:
                continue
            todo.append(title)
    todo = repairs + todo
    if limit:
        todo = todo[:limit]
    print(f"[wiki-content] 待抓 {len(todo)}（已有 {len(cache)}）", flush=True)
    from concurrent.futures import ThreadPoolExecutor, as_completed
    ok = miss = 0
    done = 0
    def work(title: str):
        try:
            wikitext = wc.api_wikitext(title)
        except Exception as exc:
            print(f"[wiki-content] {title}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return title, None
        if not wikitext:
            return title, None
        parsed = parse(wikitext)
        if not (parsed["blocks"] or parsed["intro"]):
            return title, None
        parsed["title"] = title
        parsed["url"] = ("https://zh.minecraft.wiki/w/"
                         + urllib.parse.quote(title.replace(" ", "_")))
        parsed["fetched"] = int(time.time())
        return title, parsed

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, t) for t in todo]
        for fut in as_completed(futures):
            title, parsed = fut.result()
            done += 1
            if parsed:
                cache[title] = parsed
                for key in legacy_keys.get(_norm(title), []):
                    cache[key] = parsed
                ok += 1
            else:
                miss += 1
            if missing_only:
                if parsed:
                    attempts.pop(title, None)
                else:
                    attempts[title] = int(time.time())
                retry_state.write_text(json.dumps(attempts, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
            if done % 50 == 0:
                save_cache(cache)
                print(f"[wiki-content] {done}/{len(todo)} ok={ok} miss={miss}", flush=True)
            time.sleep(0.05)
    save_cache(cache)
    print(f"[wiki-content] 完成：成功 {ok} · 无内容 {miss} · 缓存 {len(cache)}", flush=True)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("show", "refresh", "backfill"))
    ap.add_argument("titles", nargs="*")
    ap.add_argument("--dev", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--missing-only", action="store_true",
                    help="只补缺失正文和已知的旧解析错误；忽略缓存 TTL，失败退避")
    ap.add_argument("--retry-after", type=int, default=86400)
    ap.add_argument("--retry-state", type=Path)
    a = ap.parse_args(argv[1:])
    if a.missing_only and (a.cmd != "backfill" or a.limit <= 0 or a.force):
        ap.error("--missing-only 仅支持 backfill，必须 --limit > 0，不能 --force")
    if a.retry_after < 0:
        ap.error("--retry-after 必须 >= 0")
    if a.cmd == "show":
        for t in a.titles:
            doc = fetch(t, force=True)
            print(json.dumps(doc, ensure_ascii=False, indent=1)[:4000] if doc else "MISS")
    elif a.cmd == "refresh":
        for t in a.titles:
            doc = fetch(t, force=True)
            print(("ok " if doc else "miss ") + t)
    else:
        backfill(a.dev, a.limit, a.force, a.workers, a.missing_only,
                 a.retry_state, a.retry_after)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
