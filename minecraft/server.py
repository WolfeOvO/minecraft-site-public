"""服务端核心页面：总览 + 每个核心一页。

数据来自 /data/minecraft-sources/data/server.json（scripts/sync_server.py 生成），
与游戏版本库共用同一套 Material 原生版式（details + tabs + md-button + 链接检测）。

页面口径：
- 版本号 = 该核心对应的 Minecraft 版本（Paper/Spigot/Forge/BDS…）或核心自己的
  版本号（Velocity/Geyser/Floodgate/PocketMine…），由同步脚本按核心决定。
- 同一版本下按「来源站」分 tab，来源里再按构建 / 平台变体列按钮。
"""

from collections import OrderedDict

import re

from . import md, logos
from .config import BASE
from .model import fmt_size, loads

SOURCE_ORDER = ["papermc", "purpur", "geyser", "mohist", "neoforge", "forge_official",
                "mojang", "sponge", "bds", "xiaobu", "fabric", "github", "bungeecord",
                "fastmirror", "getbukkit", "nullatom", "github"]

SOURCE_NOTE = {
    "papermc": "PaperMC 官方 `fill.papermc.io` v3 接口，取该版本最新稳定构建。",
    "purpur": "Purpur 官方 API 的最新构建。",
    "geyser": "GeyserMC 官方 `download.geysermc.org` 接口，按平台变体分列。",
    "mohist": "Mohist 官方 API 的最新构建。",
    "neoforge": "NeoForge 官方 maven（`maven.neoforged.net`）的安装器，1.20.1 走 `net/neoforged/forge` 历史坐标。",
    "forge_official": "Forge 官方 maven（`maven.minecraftforge.net`）的安装器，覆盖全部历史 MC 版本。",
    "mojang": "Mojang 官方 Piston 清单给出的 `server.jar` 直链（附 SHA-1 与官方体积），是 Vanilla 的权威来源。",
    "sponge": "Sponge 官方 maven（`repo.spongepowered.org`）的 universal / 标准 jar。",
    "github": "项目官方 GitHub Releases 的构建产物。",
    "bungeecord": "SpigotMC 官方 Jenkins 的成功构建（BungeeCord 没有版本号，按构建号归档）。",
    "bds": "Mojang 官方下载清单（最新正式版 / 测试版）。",
    "mcdwei_bds": "MCDownload BDS 公开接口的 Windows / Linux 历史清单；使用官方长期地址，不保存临时签名直链。",
    "fabric": "Fabric 官方 meta 生成的服务端启动器（loader / installer 版本固定为最新稳定版）。",
    "fastmirror": "FastMirror 无极镜像：国内社区镜像，按核心与 MC 版本取最新构建。",
    "getbukkit": "getbukkit 社区镜像 CDN（Spigot 官方只发 BuildTools，成品 jar 由社区构建）。",
    "nullatom": "NullAtom 原子资源归档：老版本与历史构建的主要来源。按钮打开**原子资源库的原站文件页**（`repo.res.nullatom.com` 的文件直链会中断连接，因此本站不提供直链，需在该页内选择下载）。",
}

KIND_ORDER = ["原版", "插件服", "混合端", "模组服", "代理", "互通", "官方服务端",
              "插件加载器", "服务端", "运行环境"]

# 版本渠道：核心页按渠道分组做标签页（与客户端版本库的「正式版 / 测试版 / 快照」同口径）。
# 以前只把 channel 原样拼进标题，快照显示成英文 `snapshot`，用户以为快照/测试版没收录。
CHANNEL_ORDER = ("release", "beta", "snapshot")
CHANNEL_LABEL = {"release": "正式版", "beta": "测试版", "snapshot": "快照 / 预发布"}

# 不在 /server/ 单独成页的核心：官方 server.jar 已经按 Java 版本并列在
# /minecraft/java/（Mojang 官方 + BMCLAPI 镜像 + FastMirror，921 个版本，含快照/远古），
# 服务端视角再列 854 条官方直链是纯重复（用户 2026-10-28 两次提出）。
# 数据仍由 sync_mojang_server() 落进 server.json 作兜底，只是不渲染、不进 nav；
# build.py 会按 live 集合 rmtree 掉遗留的 docs/server/vanilla/。
HIDDEN_CORES = {"vanilla"}



def channel_of(entry):
    ch = str(entry.get("channel") or "release")
    return ch if ch in CHANNEL_LABEL else "release"


def channel_tag(entry):
    """卡片标题里的渠道后缀（正式版不写后缀）。"""
    ch = channel_of(entry)
    if ch == "beta":
        return "测试版"
    if ch == "snapshot":
        # 周更快照（26w14a）与 pre/rc 是两种东西，分开写更准确
        return "预发布" if re.search(r"-(?:pre|rc)\d*$", str(entry.get("v") or ""), re.I) else "快照"
    return ""



def _core_groups(cores):
    """核心按类别分组，类别顺序固定。"""
    groups = OrderedDict()
    for key, core in cores.items():
        groups.setdefault(core.get("kind") or "其他", []).append((key, core))
    ordered = OrderedDict()
    for kind in KIND_ORDER + [k for k in groups if k not in KIND_ORDER]:
        if kind in groups:
            ordered[kind] = groups[kind]
    return ordered


def _entry_size(entry):
    return fmt_size(entry.get("size")) or "—"


def _offers_by_source(entry):
    groups = OrderedDict()
    for offer in entry.get("offers") or []:
        groups.setdefault(offer.get("source") or "other", []).append(offer)
    ordered = OrderedDict()
    for src in SOURCE_ORDER + [s for s in groups if s not in SOURCE_ORDER]:
        if src in groups:
            ordered[src] = groups[src]
    return ordered


def _source_body(offers):
    """一个来源里的文件：每个构建 / 平台变体一个按钮，按钮文案就是变体名。"""
    lines = []
    for offer in offers:
        if 'catalog_control' in offer:
            from .catalog.render import render_control
            lines.append(render_control(offer['catalog_control']))
            continue
        if __import__('os').environ.get('MINECRAFT_CATALOG'):
            raise ValueError('Server download has no compiled catalog control')
        label = (offer.get("variant") or "").strip()
        text = "最新构建" if label == "latest" else (label or "下载")
        lines.append(md.button(offer["url"], text, True, offer.get("kind") or "").rstrip("\n"))
    return "\n".join(lines) or "_暂无下载_"


def _all_builds(entry):
    """该版本在某来源下的**全部**构建（折叠清单，纯链接、不参与链接检测）。

    「全部收录」（用户 2026-10-28）之后，一个版本可能有几百个构建：按钮只留最新几个
    （带检测胶囊），其余按上游清单原样列出。链接用原始 HTML 输出并带
    data-search-exclude —— 否则 1.5 万条「build xxx」会全部进 search_index.json
    （实测把索引从 5MB 撑到 8.3MB）。
    """
    from html import escape

    if 'catalog_all_builds' in entry:
        from .catalog.render import render_link
        groups=OrderedDict()
        for row in entry['catalog_all_builds']:
            control=row['catalog_control']
            groups.setdefault(control['source_id'],[]).append(render_link(control))
        return '\n\n'.join(md.details(f'全部 {len(items)} 个构建（{SOURCE_LABEL.get(source,source)}）',
            '<span data-search-exclude>'+ '、'.join(items)+'</span>',kind='note',open_=False)
            for source,items in groups.items())

    blocks = []
    for src, items in (entry.get("all_builds") or {}).items():
        links = "、".join(
            f'<a href="{escape(url, quote=True)}" data-search-exclude>{escape(str(lab))}</a>'
            for lab, url in items if url)
        if not links:
            continue
        blocks.append(md.details(
            f"全部 {len(items)} 个构建（{SOURCE_LABEL.get(src, src)}）",
            f'<span data-search-exclude>{links}</span>', kind="note", open_=False))
    return "\n\n".join(blocks)


def version_block(entry, open_=False, axis="version"):
    """一个版本的 details 块：文件信息 + 来源 tabs。

    axis="flavor" 的核（Geyser / Floodgate）版本轴是平台变体（Spigot / Velocity…），
    文案要写「平台变体」而不是「版本」，否则读者会以为 ViaProxy 是版本号。
    """
    title_bits = [entry["v"]]
    channel = channel_of(entry)
    tag = channel_tag(entry)
    if tag:
        title_bits.append(tag)
    if entry.get("size"):
        title_bits.append(fmt_size(entry["size"]))
    # 配色沿用客户端版本库的约定：正式版=绿、测试版=橙、快照/预发布=紫
    kind = {"beta": "warning", "snapshot": "example"}.get(channel, "success")

    axis_label = "平台变体" if axis == "flavor" else "版本"
    info = [f'- **{axis_label}**：`{entry["v"]}`']
    if entry.get("released"):
        info.append(f'- **版本库更新时间**：{entry["released"]}（各来源中最新）')
    if entry.get("size"):
        info.append(f'- **文件大小**：{fmt_size(entry["size"])}')
    srcs = _offers_by_source(entry)
    info.append(f'- **下载来源**：{len(srcs)} 个 · {len(entry.get("offers") or [])} 个文件')
    variants = [v for v in (entry.get("variants") or []) if v and v != "latest"]
    if variants and len(variants) <= 6:
        info.append("- **可选构建**：" + "、".join(variants))
    if entry.get("builds_total") and entry.get("builds_url"):
        # Forge 一个 MC 版本最多有 355 个构建（1.12.2），全站铺开会让单页到 6MB，
        # 所以页面只列最新几个，另给官方全量列表入口（用户 2026-10-28 要求「全版本」）。
        info.append(f'- **全部构建**：该 MC 版本官方共 {entry["builds_total"]} 个构建，'
                    f'[查看全量列表]({entry["builds_url"]})')

    pairs = [(logos.source_logo(src) + SOURCE_LABEL.get(src, src), _source_body(offers))
             for src, offers in srcs.items()]
    # 来源栏是版本组件的一部分，单一来源也保留相同的页签层级。
    body = "\n".join(info) + "\n\n" + md.tabs(pairs)
    extra = _all_builds(entry)
    if extra:
        body += "\n\n" + extra
    return md.details(" · ".join(title_bits), body, kind=kind, open_=open_)


SOURCE_LABEL = {
    "nullatom": "NullAtom 原子资源",
    "fastmirror": "FastMirror 无极镜像",
    "papermc": "PaperMC 官方",
    "purpur": "Purpur 官方",
    "geyser": "GeyserMC 官方",
    "mohist": "Mohist 官方",
    "neoforge": "NeoForge 官方",
    "bds": "Mojang 官方",
    "xiaobu": "小布",
    "mcdwei_bds": "MCDownload · BDS",
    "fabric": "Fabric 官方",
    "getbukkit": "getbukkit 镜像",
    "mojang": "Mojang 官方",
    "forge_official": "Forge 官方 maven",
    "sponge": "Sponge 官方 maven",
    "bungeecord": "SpigotMC Jenkins",
    "github": "GitHub Releases",
}


def server_index(doc):
    cores = doc.get("cores") or {}
    if not cores:
        return "# 服务端核心\n\n_暂无数据_\n"
    total_versions = sum(c.get("count") or 0 for c in cores.values())
    total_offers = sum(c.get("offer_count") or 0 for c in cores.values())
    chan = OrderedDict((c, 0) for c in CHANNEL_ORDER)
    for core in cores.values():
        for entry in core.get("versions") or []:
            chan[channel_of(entry)] += 1
    chan_text = " · ".join(f"{CHANNEL_LABEL[c]} {n}" for c, n in chan.items() if n)

    groups = _core_groups(cores)
    # 窄屏（390px）下 4~5 列表格会被裁切（实测 1024/820/390 的 table scrollwrap 溢出、
    # 390 下 THEAD/TR/TH 越出正文列），所以按类别分节，每节只用 3 列表格。
    sections = []
    for kind, items in groups.items():
        rows = [[f"[{core['name']}]({key}/index.md)", core.get("count") or 0,
                 f"`{core.get('latest') or '—'}`"] for key, core in items]
        sections.append(f"### {kind}\n\n"
                        + md.table(["核心", "版本数", "最新版本"], rows,
                                   ["---", "---:", "---"]))
    core_sections = "\n\n".join(sections)

    return f'''# 服务端核心

Minecraft 联机服务器用的**开服核心**：Java 版的插件服 / 模组服 / 混合端 / 群组代理，
基岩版的官方 BDS 与第三方服务端。每个核心按版本归档，同一版本并列官方构建、
社区镜像与归档站的历史文件。

!!! note "公告"

    - 共收录 **{len(cores)}** 个核心、**{total_versions}** 条版本（{chan_text}）、**{total_offers}** 个下载文件。
    - 每个核心页按渠道分成「正式版 / 测试版 / 快照·预发布」标签，切换后仅显示对应类别。
    - 版本号的含义按核心而定：Paper / Spigot / Forge / BDS 等以对应的 Minecraft 版本归档；
      Velocity / Geyser / Floodgate / PocketMine 等以核心自身的版本号归档。

!!! tip "Vanilla（原版服务端）请到 Java 版版本库"

    Mojang 官方的原版 `server.jar` 已经按 Java 版本收录在
    [Minecraft Java 版版本库](../minecraft/java/)：每个版本并列
    **Mojang 官方服务端 JAR**（附 SHA-1 与官方体积）、**BMCLAPI 镜像**与 **FastMirror 无极镜像**，
    覆盖 921 个版本的全历史，这里不再重复列一遍。

## 全部核心

按类别分组，点核心名进入该核心的版本列表。共 **{len(cores)}** 个核心、
**{total_versions}** 条版本、**{total_offers}** 个下载文件。

{core_sections}
'''


def core_page(key, cores, all_cores):
    core = cores[key]
    versions = core.get("versions") or []
    axis = core.get("axis") or "version"

    # 按渠道分组：同一渠道的版本仍保持数据里的倒序。只有一种渠道时不套标签页
    # （少一层 tabbed-set，页面更小）；两种以上才用「正式版 / 测试版 / 快照」三个标签。
    groups = OrderedDict((c, []) for c in CHANNEL_ORDER)
    for entry in versions:
        groups[channel_of(entry)].append(entry)
    groups = OrderedDict((c, items) for c, items in groups.items() if items)

    def render(items, first=False):
        # 只有第一个标签里的第一张卡默认展开，其它卡保持收起。
        return "\n\n".join(version_block(entry, open_=(first and i == 0), axis=axis)
                           for i, entry in enumerate(items)) or "_暂无数据_"

    if len(groups) > 1:
        blocks = md.tabs([(f"{CHANNEL_LABEL[c]} · {len(items)}", render(items, first=(gi == 0)))
                          for gi, (c, items) in enumerate(groups.items())])
    else:
        blocks = render(versions, first=True)
    counts = " · ".join(f"{CHANNEL_LABEL[c]} {len(items)}" for c, items in groups.items())
    channel_hint = ("    - 标签页按渠道分组：**正式版**为正式发布，**测试版**为 beta/preview，"
                    "**快照 / 预发布**为周更快照与 pre、rc 构建。\n"
                    if len(groups) > 1 else "")
    game = "基岩版" if core.get("game") == "bedrock" else "Java 版"
    desc = core.get("desc") or ""
    homepage = core.get("homepage") or ""
    home_line = f"官网：<{homepage}>" if homepage else ""

    return f'''# {core["name"]}

[← 服务端核心总览]({BASE}/server/)

{desc} {home_line}

!!! note "关于这一页"

    - 收录 **{len(versions)}** 条版本（{counts}）、**{core.get("offer_count") or 0}** 个下载文件，按版本号倒序。
{channel_hint}    - 文件类型：{game}服务端核心 / 加载器，下载后按各核心官方文档部署。

## 版本列表

{blocks or "_暂无数据_"}
'''


def build_server():
    """返回 {docs 相对路径: 页面文本}。"""
    doc = loads("server.json")
    if not doc or not doc.get("cores"):
        return {}
    cores = {k: v for k, v in doc["cores"].items() if k not in HIDDEN_CORES}
    if not cores:
        return {}
    pages = {"server/index.md": server_index({**doc, "cores": cores})}
    for key, core in cores.items():
        pages[f"server/{key}/index.md"] = core_page(key, cores, cores)
    return pages
