"""非 Minecraft 游戏的「版本记录」页：泰拉瑞亚 / 星露谷物语 / 铁锈战争。

数据来自 `data/game_history.json`（由 `scripts/wiki_game_history.py` 从各游戏**官方**
Wiki / 官方更新日志抓取并归一化）。这里只负责排版与「本站有没有包」的对照：

- 版本号、发布日期、更新要点一律照抄官方来源，不做推断；官方没写日期的老条目显示「—」。
- `本站有包` 标记按 `data/atomlib.json` / `data/stardew.json` 的真实文件清单匹配，
  点了直接回下载页 —— 这就是「版本记录」与「下载页」之间的桥。
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import md
from .config import DATA, bjt

FILE = DATA / "game_history.json"
ATOM = DATA / "atomlib.json"

# 游戏 → (下载页相对路径, 本站文件清单里的版本集合来源)
# 下载页用 Markdown 能解析的文档路径（../index.md），写成 "../" 虽然浏览器也能走通，
# 但 MkDocs 会当成「未识别的相对链接」刷一屏告警，且换构建器时容易翻车。
GAME_PAGE = {
    "terraria": ("../index.md", "atomlib:terraria"),
    "stardew": ("../android/index.md", "stardew"),
    "rustedwarfare": ("../index.md", "atomlib:rustedwarfare"),
}
# 分组深度：按前 N 段版本号折叠成一段（泰拉瑞亚 1.4.5 这一层才是「大版本」，
# 星露谷/铁锈战争用 1.6、1.15 这层就够；数太大会出现一堆单条折叠块）
GROUP_DEPTH = {"terraria": 3, "stardew": 2, "rustedwarfare": 2}

# 各平台在本站文件清单里对应哪些组（只有这些组里的版本才算「本站有包」）
PLATFORM_LOCAL = {
    "terraria": {"desktop": {"Windows", "原版（PC）"}, "mobile": {"Android（PE）", "手机版"}},
    "stardew": {"android": {"stardew"}, "pc": set()},
    "rustedwarfare": {"all": {"Android", "RW-HPS 服务端"}},
}

_CACHE = {}


def load() -> dict:
    """Game history document: raw source-state file, else the sealed catalog payload.

    Sharded catalogs expose it as payload `game_history.json`; reading only the
    raw path silently yields no documents and drops every history page.
    """
    if "doc" not in _CACHE:
        doc = {}
        try:
            doc = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            try:
                from .model import loads
                doc = loads("game_history.json") or {}
            except Exception:
                doc = {}
        _CACHE["doc"] = doc if isinstance(doc, dict) else {}
    return _CACHE["doc"]


def games() -> dict:
    return (load().get("games") or {})


def generated() -> str:
    return load().get("generated") or ""


def local_versions(game: str, platform: str) -> dict:
    """本站该平台确实有哪些版本 → {版本号: 文件名列表}。"""
    key = ("local", game, platform)
    if key in _CACHE:
        return _CACHE[key]
    groups = PLATFORM_LOCAL.get(game, {}).get(platform) or set()
    out = {}
    if game == "stardew":
        try:
            doc = json.loads((DATA / "stardew.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        for v in doc.get("versions") or []:
            name = v.get("v") or ""
            if name:
                out.setdefault(name, []).append(name)
    else:
        try:
            doc = json.loads(ATOM.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        lib = (doc.get("libraries") or {}).get(game) or {}
        for group in lib.get("groups") or []:
            if groups and group.get("label") not in groups:
                continue
            for f in group.get("files") or []:
                ver = f.get("version") or ""
                if ver:
                    out.setdefault(ver, []).append(f.get("name") or ver)
    _CACHE[key] = out
    return out


def stats(platform: dict) -> dict:
    """平台统计。oldest 按列表位置取最后一条（官方没标日期的老条目也算版本），
    span 只表示**有日期**的那段区间，缺日期的老条目在页面上单独说明。"""
    vs = platform.get("versions") or []
    dated = [v for v in vs if v.get("date")]
    oldest = vs[-1] if vs else {}
    newest = dated[0] if dated else {}
    oldest_dated = dated[-1] if dated else {}
    return {
        "count": len(vs),
        "latest": vs[0]["v"] if vs else "",
        "latest_date": vs[0].get("date") if vs else "",
        "oldest": oldest.get("v", ""),
        "oldest_date": oldest.get("date", ""),
        "newest_date": newest.get("date", ""),
        "span": (f"{oldest_dated.get('date')} → {newest.get('date')}"
                 if oldest_dated.get("date") and newest.get("date") else ""),
        "undated": sum(1 for v in vs if not v.get("date")),
    }


def summary(game: str) -> dict | None:
    """专题页/首页用：最新版本、日期、版本数与入口。"""
    g = games().get(game)
    if not g:
        return None
    total = sum(len(p.get("versions") or []) for p in g.get("platforms") or [])
    main = (g.get("platforms") or [{}])[0]
    st = stats(main)
    return {
        "title": g.get("title") or game,
        "count": total,
        "latest": st["latest"],
        "date": st["latest_date"],
        "platform": main.get("label") or "",
        "source": (g.get("sources") or [{}])[0].get("label", ""),
        "path": f"{game}/history/",
    }


# ---------------------------------------------------------------- 版本号匹配
def _vparts(v: str) -> list[str]:
    return [p for p in re.split(r"[.\-_( ]+", str(v)) if p]


def match_date(game: str, version: str, platform_order=("android", "pc", "all")) -> tuple[str, str, str]:
    """给下载卡片回查官方发布日期 → (日期, 来源名, 匹配到的官方版本号)。

    先精确匹配，再逐段去掉尾部（1.6.15.3 → 1.6.15 → 1.6），
    这样 Android 包的构建号能对到 Wiki 上的发布版本；跨平台按 platform_order 兜底
    （星露谷 Android 1.6.15.x 在移动版页没有条目，只能对到 PC 1.6.15）。
    """
    g = games().get(game) or {}
    plats = {p.get("key"): p for p in g.get("platforms") or []}
    src = (g.get("sources") or [{}])[0].get("label", "")
    parts = _vparts(version)
    for pk in platform_order:
        p = plats.get(pk)
        if not p:
            continue
        table = {v["v"]: v for v in p.get("versions") or []}
        for i in range(len(parts), 0, -1):
            cand = ".".join(parts[:i])
            hit = table.get(cand)
            if hit:
                return hit.get("date") or "", src, cand
    return "", src, ""


def resolve(game: str, version: str) -> dict | None:
    g = games().get(game) or {}
    for p in g.get("platforms") or []:
        for v in p.get("versions") or []:
            if v["v"] == version:
                return v
    return None


# ---------------------------------------------------------------- 渲染
def _cell(text: str) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip()


def _version_row(v: dict, local: dict, download: str, with_badge: bool = True) -> list[str]:
    ver = v.get("v") or ""
    url = v.get("wiki") or ""
    cell = f"[`{ver}`]({url})" if url else f"`{ver}`"
    if with_badge and ver in local:
        cell += f' <small>· [本站有包]({download})</small>'
    date = v.get("date") or "—"
    body = []
    if v.get("name"):
        body.append(f"**{_cell(v['name'])}**")
    notes = [_cell(n) for n in (v.get("notes") or []) if n][:3]
    if notes:
        body.append("<br>".join(f"<small>{n}</small>" for n in notes))
    if not body:
        body.append("<small>官方条目未列要点</small>")
    if v.get("channel") == "beta":
        body.insert(0, ":material-flask-outline: **测试版**")
    if v.get("also"):
        extra = "、".join(f"{k} {val}" for k, val in list(v["also"].items())[:2])
        body.append(f"<small>同一发布：{_cell(extra)}</small>")
    return [cell, date, "<br>".join(body)]


def _major(v: str, depth: int = 2) -> str:
    parts = _vparts(v)
    if not parts or not parts[0][:1].isdigit():
        # 官方没给版本号的条目（铁锈战争「未标注①」）单独归一段，不要拼成 "未标注①.x"
        return "早期 · 未标注版本号"
    return ".".join(parts[:depth]) if len(parts) > 1 else parts[0]


def platform_block(game: str, platform: dict, download: str) -> list[str]:
    vs = platform.get("versions") or []
    st = stats(platform)
    local = local_versions(game, platform.get("key", ""))
    lines = [f"## {platform.get('label') or platform.get('key')}", ""]
    span = (f"{st['oldest']}（{st['oldest_date'] or '日期未标注'}）→ "
            f"{st['latest']}（{st['latest_date'] or '日期未标注'}）")
    lines.append(f"共 **{st['count']}** 个版本，{span}。")
    if st.get("undated"):
        lines.append("")
        lines.append(f"其中 **{st['undated']}** 个早期条目官方来源没有标注发布日期，"
                     "发布日期列照实显示「—」。")
    lines.append("")
    if platform.get("note"):
        lines += [f'!!! info "口径说明"', "", f"    {platform['note']}", ""]
    have = [v for v in vs if v["v"] in local]
    if have:
        listed = "、".join(f"`{v['v']}`" for v in have[:8])
        more = f" 等 {len(have)} 个" if len(have) > 8 else ""
        lines += [f'!!! success "本站有安装包的版本：{listed}{more}"',
                  "",
                  f"    在 [下载页]({download}) 里取对应文件；其余版本本站没有包，"
                  "以下记录用于查阅各版本的更新内容。",
                  ""]
    # 按大版本分组：本页按来源顺序（新→旧）切段，不重排
    groups: list[tuple[str, list[dict]]] = []
    for v in vs:
        key = _major(v["v"], GROUP_DEPTH.get(game, 2))
        if groups and groups[-1][0] == key:
            groups[-1][1].append(v)
        else:
            groups.append((key, [v]))
    for i, (key, items) in enumerate(groups):
        dated = [v["date"] for v in items if v.get("date")]
        head = (f"{key}.x" if key[:1].isdigit() else key) + f" · {len(items)} 个版本"
        if dated:
            head += f"（{items[-1]['date'] or dated[-1]} → {items[0]['date'] or dated[0]}）"
        rows = [_version_row(v, local, download) for v in items]
        body = md.table(["版本", "发布日期", "更新内容"], rows, ["---", "---", "---"])
        lines += [md.details(head, body, "note", open_=(i == 0)), ""]
    return lines


def history_page(game: str) -> tuple[str, str] | tuple[None, None]:
    g = games().get(game)
    if not g:
        return None, None
    download = GAME_PAGE.get(game, ("../", ""))[0]
    title = g.get("title") or game
    lines = [f"# {title} 版本记录", "",
             f"[← {title} 下载]({download})", "",
             g.get("lead") or "", ""]
    srcs = g.get("sources") or []
    src_lines = [f'- [{s["label"]}]({s["url"]})' for s in srcs]
    note = [f"    - 版本号、发布日期与更新要点均取自上述**官方**来源，本站只做整理与排版；"
            f"官方未标注日期的早期条目按原样显示「—」，不作推断。",
            f"    - 点击版本号可跳转至官方对应词条。"]
    if g.get("note"):
        note.append(f"    - {g['note']}")
    lines += ['???+ info "数据来源与口径"', ""] + [f"    {s}" for s in src_lines] + note + [""]

    # 概览
    rows = []
    for p in g.get("platforms") or []:
        st = stats(p)
        # 概览表控制在 4 列：6 列在 390px 手机会被撑到 600px（2026-10-30 实测），
        # 所以把「发布时间」并进最新记录、「时间跨度」并进收录数
        latest = f"`{st['latest']}`" if st["latest"] else "—"
        if st["latest_date"]:
            latest += f"<br><small>{st['latest_date']}</small>"
        count = f"{st['count']} 个"
        if st["span"]:
            count += f"<br><small>{st['span']}</small>"
        # 概览用短名（去掉括号里的平台说明），小节标题仍用全名：
        # 「桌面版（Windows / macOS / Linux）」这种长名会把 390px 的表格顶宽 12px
        short = re.sub(r"（[^）]*）", "", p.get("label") or p.get("key") or "").strip()
        rows.append([short or p.get("key"), latest, count,
                     f"[官方页面]({p['wiki']})" if p.get("wiki") else "—"])
    lines += ["## 概览", "",
              md.table(["平台", "最新记录", "收录版本", "官方"], rows,
                       ["---", "---", "---:", "---"]),
              ""]

    for p in g.get("platforms") or []:
        lines += platform_block(game, p, download)
    return f"{game}/history/index.md", "\n".join(lines)


def build_history() -> dict:
    pages = {}
    for game in GAME_PAGE:
        rel, text = history_page(game)
        if rel:
            pages[rel] = text
    return pages


def index_block(game: str, path: str | None = None) -> str:
    """游戏下载页顶部的「版本记录」摘要块。

    path 用页面自己的相对路径（`docs/<game>/index.md` 里是 `history/`），
    不能直接拼 `terraria/history/` —— 那会变成 `/terraria/terraria/history/`。
    """
    s = summary(game)
    if not s:
        return ""
    return "\n".join([
        '???+ abstract "版本记录（来源：官方 Wiki / 官方更新日志）"',
        "",
        # 不在这里报「最新版本」：各平台的「最新」并不一致（星露谷 Android 官方列表止于
        # 1.6.9，PC 是 1.6.15），一句话概括必然误导；细节留给版本记录页的分平台概览。
        f"    官方版本记录共 **{s['count']}** 条，按平台分列（含本站没有安装包的）。",
        "",
        f"    [查看完整版本记录（发布日期 · 更新要点 · 本站有包对照）]({path or s['path']})"
        "{ .md-button .entry-btn }",
        "",
    ])
