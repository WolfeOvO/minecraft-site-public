"""AtomResource（原子资源）非 Minecraft 库的页面：泰拉瑞亚 / 铁锈战争 / Java 运行库。

数据来自 `scripts/sync_atomlib.py` → `data/atomlib.json`（同一份 POST API 目录树）。

链接策略与 Minecraft 侧一致（2026-10-29）：**只给原出处的文件页**
`https://res.nullatom.com<path>`，不给 `repo.res.nullatom.com` 的文件直链（会掐连接）。
因此表格里的动作列一律是「原站页」文本链接，不用大按钮——30 行的 Java 表挂按钮在窄屏会撑破。
"""

import json

from . import md
from .config import DATA
from .gamewiki import index_block, match_date
from .model import fmt_size


def load():
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        from .model import loads
        return loads('atomlib.json')
    path = DATA / "atomlib.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _table(files, with_os="auto", game=None):
    """表格：版本（含文件名小字）| 平台 | 大小 | 归档 | 下载。

    文件名放进版本格里的小字：单独一列会在窄屏把表格撑出 250px（文件名长且不可断行）。
    「平台」列只在同一张表里真的混了系统/架构时出现——泰拉瑞亚客户端已按 Android / Windows
    分了 tab，再列一遍是噪音。
    """
    if with_os == "auto":
        with_os = len({(f.get("os") or "", f.get("arch") or "") for f in files}) > 1
    # 「体积 · 归档」并成一列：390px 下 5 列必横向滚动，合并后 3–4 列可整表显示
    headers = ["版本 / 文件", "体积 · 归档", "下载"]
    align = ["---", "---:", "---"]
    if with_os:
        headers.insert(1, "平台")
        align.insert(1, "---")
    rows = []
    for f in files:
        cell = f"`{f['version']}`" if f.get("version") else "—"
        # 官方发布日期（来自各游戏官方 Wiki）：只在该版本确实能在 Wiki 上找到时写，
        # 找不到就不显示 —— 不拿文件入库时间冒充发布日期。
        if game and f.get("version"):
            order = ("mobile", "desktop", "all") if (f.get("os") or "") == "Android" \
                else ("desktop", "all", "mobile")
            date, _src, _hit = match_date(game, f["version"], order)
            if date:
                cell += f"<br><small>{date} 发布</small>"
        extra = f["name"]
        if f.get("variant") and f["variant"] not in ("安装包", "APK"):
            extra += f"（{f['variant']}）"
        cell += f"<br><small>{extra}</small>"
        if f.get("note"):
            cell += f"<br><small>{f['note']}</small>"
        row = [cell]
        if with_os:
            plat = " / ".join(x for x in (f.get("os"), f.get("arch")) if x) or "—"
            row.append(plat)
        vol = fmt_size(f.get("size")) or "—"
        if f.get("created"):
            vol += f"<br><small>{f['created']}</small>"
        if 'catalog_control' in f:
            from .catalog.render import render_link
            download=render_link(f['catalog_control'],'原站页')
        elif __import__('os').environ.get('MINECRAFT_CATALOG'):
            raise ValueError('Runtime/library download has no compiled catalog control')
        else:
            download=f"[原站页]({f['url']})"
        row += [vol,download]
        rows.append(row)
    return md.table(headers, rows, align)


def _group_tabs(groups, with_os="auto", game=None):
    pairs = [(g["label"], _table(g["files"], with_os, game)) for g in groups]
    return md.tabs(pairs)


def terraria_page(doc):
    lib = (doc.get("libraries") or {}).get("terraria") or {}
    if not lib:
        return None, "# 泰拉瑞亚\n\n_暂无数据_（等待 `scripts/sync_atomlib.py` 同步）。\n"
    groups = lib.get("groups") or []
    clients = [g for g in groups if g.get("kind") == "client"]
    servers = [g for g in groups if g.get("kind") == "server"]
    n_client = sum(len(g["files"]) for g in clients)
    n_server = sum(len(g["files"]) for g in servers)
    lines = [
        "# 泰拉瑞亚",
        "",
        lib.get("intro") or "",
        "",
        index_block("terraria", path="history/index.md").rstrip(),
        "",
        "## 客户端",
        "",
        f"共 {n_client} 个安装包（Android / Windows）。",
        "",
        _group_tabs(clients, game="terraria") if clients else "_暂无客户端安装包。_",
        "",
        "## 服务端",
        "",
        f"共 {n_server} 个服务端包（原版 PC / 手机版 / tModLoader / TShock 及其整合包）。",
        "",
        _group_tabs(servers, game="terraria") if servers else "_暂无服务端包。_",
        "",
    ]
    return "terraria/index.md", "\n".join(lines)


def rustedwarfare_page(doc):
    lib = (doc.get("libraries") or {}).get("rustedwarfare") or {}
    if not lib:
        return None, "# 铁锈战争\n\n_暂无数据_（等待 `scripts/sync_atomlib.py` 同步）。\n"
    groups = lib.get("groups") or []
    lines = [
        "# 铁锈战争",
        "",
        lib.get("intro") or "",
        "",
        index_block("rustedwarfare", path="history/index.md").rstrip(),
        "",
        "## 下载",
        "",
        _group_tabs(groups, game="rustedwarfare"),
        "",
        "!!! tip \"RW-HPS 是什么\"",
        "",
        "    RW-HPS 是铁锈战争的 Java 版专用服务端（在 PC 上开服、手机端联机），"
        "运行需要 Java 17+，可在[服务端核心 · Java 运行库](../runtime/java/)里取安装包。",
        "",
    ]
    return "rustedwarfare/index.md", "\n".join(lines)


def java_page(doc):
    lib = (doc.get("libraries") or {}).get("java") or {}
    if not lib:
        return None, "# Java 运行库\n\n_暂无数据_（等待 `scripts/sync_atomlib.py` 同步）。\n"
    products = lib.get("products") or []
    total = sum(len(p["files"]) for p in products)
    lines = [
        "# Java 运行库",
        "",
        lib.get("intro") or "",
        "",
        "## 选择建议",
        "",
        "- **开服务端（1.17 及以上）**：JDK 21 或 JDK 17 的 Windows 安装包，安装后即可使用。",
        "- **老版本（1.12 及更早）**：这些版本仅支持 Java 8，应选用 JRE 8（8u361 为最新版本）。",
        "- **跨平台 / Linux 服务器**：GraalVM Community JDK 21.0.2 提供 Windows / macOS / Linux "
        "的 x64 与 arm64 包（`.zip` / `.tar.gz` 解压后即可使用）。",
        "- **需要使用 GraalVM JavaScript 引擎**：GraalJS 的可安装包（依赖 GraalVM Java 17）。",
        "",
        f"共 {total} 个安装包 / {len(products)} 个产品线。",
        "",
    ]
    for p in products:
        lines += [f"## {p['label']}", "", _table(p["files"]), ""]
    return "runtime/java/index.md", "\n".join(lines)


def build_atomlib():
    """返回 {docs 相对路径: markdown}，由 build.py 一并写出。"""
    doc = load()
    pages = {}
    for fn in (terraria_page, rustedwarfare_page, java_page):
        rel, text = fn(doc)
        if rel:
            pages[rel] = text
    return pages


def summary(doc=None):
    """首页「更多资源库」用：各库的文件数与入口。"""
    doc = doc or load()
    libs = doc.get("libraries") or {}
    out = []
    for key, path, label in (("terraria", "terraria/", "泰拉瑞亚"),
                             ("rustedwarfare", "rustedwarfare/", "铁锈战争"),
                             ("java", "runtime/java/", "Java 运行库")):
        lib = libs.get(key) or {}
        groups = lib.get("groups") or lib.get("products") or []
        n = sum(len(g.get("files") or []) for g in groups)
        out.append((path, label, n))
    return out
