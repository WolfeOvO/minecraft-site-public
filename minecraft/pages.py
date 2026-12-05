from .artwork import render_artwork
from .release_identity import identity_note
from .catalog.views import CompiledReleaseView
"""核心页面：首页 / 游戏专题 / 平台页 / 大版本下载页。"""

import json
import os
import re

from .atomlib import summary as atomlib_summary
from .cards import (download_area, fileinfo, version_card, version_summary,
                    wiki_only_note)
from .config import (ARCH_NOTE, BEDROCK_DEVICES, CHANNEL_LABEL, DEVICES,
                     EDU_DEVICES, GAMES, PLATFORM_PATH, SHORT_LABEL, game_of)
from .gamewiki import index_block, summary
from .launchers import launcher_section
from .md import table, tabs
from . import wikicontent
from pathlib import Path

from .model import (fmt_size, group_majors, grouped_majors, group_slug, load, loads,
                    major_for, major_group, major_slug, newest, page_sorted, update_links,
                    update_names, sibling_versions, version_slug, version_tuple)

from .mc_catalog import CONTENT_ROOT, read_catalog
BOOKMARKS_DOWNLOAD = CONTENT_ROOT / 'download.md'

SITE_TITLE = "游戏版本库"
TAGLINE = ("把 Minecraft（Java 版、基岩版 Android/iOS/Windows、教育版 UWP/Win32）、星露谷物语、"
           "泰拉瑞亚与铁锈战争的公开版本清单汇成一个目录：按平台与大版本归档，"
           "同一个版本并列显示多个下载来源；另收录多版本 Java 运行库。")


def ReleaseView(platform,versions,mapping=None):
    """Render only already compiled release membership; mapping is not consumed."""
    return CompiledReleaseView(platform,versions,detached=False)


def _display_count(dev, fallback):
    if os.environ.get('MINECRAFT_CATALOG'):
        info=(loads('catalog.json').get('devices') or {}).get(dev) or {}
        if 'display_count' not in info:raise ValueError('Compiled display count is required')
        return info['display_count']
    mapping = loads("release_relations.json")
    if not any(g.get("platform") == dev and g.get("status") == "verified_same_release"
               for g in mapping.get("groups", [])):
        return fallback
    doc = load(dev)
    if not doc:
        return fallback
    return len(ReleaseView(dev, doc.get("versions") or [], mapping).listings(doc.get("versions") or []))


# ---------------------------------------------------------------- 升级安装须知
# 各来源会把官方包重新签名或重打包，跨来源覆盖安装必然签名不一致而被系统拒绝。
# 文案按平台分开：Android 有具体报错、iOS 讲重签证书、Windows 讲 GDK/UWP 混装、
# 星露谷讲「原版包 / 重打包包」两种包型；Java 版以 jar 分发、由启动器管理，
# 没有安装包签名问题，因此不显示该说明。
INSTALL_SHORT = {
    "android": "更新请沿用**上一次下载的同一来源**；不同来源的安装包签名可能不同，"
               "跨来源覆盖安装会因签名不一致而无法安装，须先卸载（会清除本地存档，请提前备份）。",
    "ios": "更新请沿用**上一次下载的同一来源与签名方式**；不同来源的 IPA 重签证书不同，"
           "覆盖安装会报签名错误，须先备份再卸载重装。",
    "windows": "更新请沿用**上一次下载的同一来源**；GDK（msixvc）与 UWP/Appx 的签名主体不同，"
               "跨来源覆盖安装会被拒绝，须先备份世界再卸载重装。",
    "edu_uwp": "更新请沿用**上一次下载的同一来源**；Appx 安装包的签名主体不同，跨来源覆盖会部署失败，"
               "须先导出存档再卸载重装。",
    "edu_win32": "更新请沿用**上一次下载的同一来源**；exe 安装器跨来源覆盖可能残留旧组件，"
                 "建议先备份存档再卸载重装。",
    "stardew": "更新请沿用**上一次下载的来源与包型**；原版包与去签名重打包包签名不同，"
               "不能互相覆盖安装，须先备份存档再卸载重装。",
}


def install_notice(dev, page_dir):
    """「升级安装须知」：只在平台页保留一条摘要，并链到《用前必读》的完整说明。

    大版本下载页、帮助页与首页不再重复这段文案（2026-10-29 按反馈收敛）。
    """
    text = INSTALL_SHORT.get(dev)
    if not text:
        return ""
    # 目标锚点 #upgrade 在《用前必读》（preread.md，源 gamelib/info.py 的 preread_page()）：
    # 中文标题经 Material 的 slugify 后为空串，只能按出现次序编号（_2、_3…），
    # 该页前部插入新小节就会让锚点漂移。2026-10-29 起改为显式 id；2026-10-30 整节
    # 从《关于本站》搬到《用前必读》，路径与链接文字同步改，锚点名保持不变。
    link = os.path.relpath("preread.md", page_dir) + "#upgrade"
    return ('!!! warning "升级安装须知"\n\n'
            f"    - {text}\n"
            f"    - 完整说明（各来源签名不同的原因、更换来源时如何保留存档）见 "
            f"[用前必读 · 升级与覆盖安装]({link})。\n")


# ---------------------------------------------------------------- 首页
def home_page(catalog):
    devices = catalog.get("devices") or {}
    lines = [f"# {SITE_TITLE}", "", TAGLINE, "",
             '!!! note "公告"', "",
             "    - 本站只做索引，不存储游戏文件。",
             "    - **覆盖安装**：Android / iOS / Windows / 教育版与星露谷的安装包升级请沿用"
             "同一来源与包型，跨来源覆盖安装会被系统拒绝（[详见用前必读](preread.md#upgrade)）。", "",
             '???+ tip "游戏入口"', ""]
    for key, game in GAMES.items():
        total = sum(_display_count(d, (devices.get(d) or {}).get("count", 0)) for d in game["devices"])
        lines.append(f'    [{game["title"]} · {len(game["devices"])} 个平台 · {total} 个版本]'
                     f'({key}/){{ .md-button .entry-btn }}')
    lines.append("")
    extra = atomlib_summary()
    if extra:
        lines.append('???+ tip "更多资源库"')
        lines.append("")
        lines.append("    同一份 AtomResource 原子资源归档里的其它库（泰拉瑞亚、铁锈战争、"
                     "多版本 Java 运行环境），按钮打开原站文件页：")
        lines.append("")
        for path, label, n in extra:
            lines.append(f"    [{label} · {n} 个文件]({path}){{ .md-button .entry-btn }}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 游戏专题
def bookmarks_download_section():
    """把收藏集 /games/download 的内容搬进来：去掉原标题与 front matter，H2 降为 H3。"""
    text = read_catalog('download')
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            text = parts[2]
    from scripts.markdown_style import strip_document_title
    text = strip_document_title(text)
    lines = []
    for line in text.splitlines():
        if line.startswith("# "):
            continue                      # 原标题由本页的 H2 代替
        if line.startswith("## "):
            line = "#" + line             # H2 → H3（嵌在本页 H2 之下）
        lines.append(line)
    lines = _drop_rules(lines)
    body = "\n".join(lines).strip()
    if not body:
        return ""
    return body


def _drop_rules(lines):
    """去掉储物间用来分组的 *** 行。

    这些横线搬进本页后会把一条 ul 劈成两段，条目之间留无名线。删线时连带处理两侧
    空行：下一个是标题就留一个空行；下一个还是列表项就把空行也删掉，否则整段变成
    「松散列表」，条目间距跟着变大。只认 ***：--- 紧跟正文会变 setext H2。
    """
    out = []
    i = 0
    while i < len(lines):
        if lines[i].strip() == "***":
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].lstrip().startswith("#"):
                out.append("")
            else:
                while out and not out[-1].strip():
                    out.pop()
            i = j
            continue
        out.append(lines[i])
        i += 1
    return out


def minecraft_downloads_page():
    """共享启动器目录的独立页，不复制数据，不改变任何下载目标。"""
    section = bookmarks_download_section()
    section = re.sub(r"^### ", "## ", section, flags=re.M)
    title_anchor = re.search(r'^.*\{#([^}]+)\}\n[=]+', read_catalog('download'), re.M)
    anchor = title_anchor.group(1) if title_anchor else 'download-launchers'
    return (f"# 下载与启动器大全 {{#{anchor}}}\n\n"
            "[← MC 版本库](/gamelib/minecraft/versions/)\n\n" + section + "\n")


def minecraft_entry_groups(catalog):
    """五组直达入口；帮助独立，长篇启动器清单只在独立页呈现。"""
    from .embedded_repositories import REPOSITORIES

    devices = catalog.get("devices") or {}
    groups = [
        ("java", "Java 版", ("java",), ()),
        ("bedrock", "基岩版", ("android", "ios", "windows"), ()),
        ("education", "教育版", ("edu_uwp", "edu_win32"), ()),
        ("resources", "下载与启动器", (), (
            ("下载与启动器大全", "launchers/index.md"),
        )),
        ("repositories", "独立版本库", (), REPOSITORIES),
    ]
    lines = ["## 平台入口 {#platform-entries}", "",
             '<div class="mc-entry-grid" markdown="1">', ""]
    for slug, title, platform_ids, links in groups:
        lines += [f'<section class="mc-entry-group" aria-labelledby="mc-entry-{slug}" markdown="1">',
                  "", f"### {title} {{#mc-entry-{slug}}}", ""]
        for dev in platform_ids:
            info = devices.get(dev) or {}
            count = _display_count(dev, info.get("count", 0))
            target = PLATFORM_PATH[dev].split("/", 1)[1]
            lines.append(f'[{SHORT_LABEL[dev]} · {count} 个版本]({target})'
                         '{ .md-button .entry-btn }')
        for label, target in sorted(links, key=lambda item: len(re.sub(r"\s+", "", item[0]))):
            lines.append(f'[{label}]({target}){{ .md-button .entry-btn }}')
        lines += ["", "</section>", ""]
    lines += ["</div>", "", "[使用帮助](help/) · 安装、升级与常见问题。", ""]
    return "\n".join(lines)


def game_page(key, catalog):
    if key == 'minecraft':
        from .mc_repository import repository_home
        return repository_home(catalog)
    return _legacy_game_page(key, catalog)


def _legacy_game_page(key, catalog):
    game = GAMES[key]
    devices = catalog.get("devices") or {}
    from .device import device_panel
    lines = [f"# {game['title']}", "", game["intro"], ""]
    if key in {"minecraft", "stardew"}:
        lines += [device_panel(), ""]
    if key == "minecraft":
        lines += [minecraft_entry_groups(catalog)]
    else:
        lines += ['???+ tip "平台入口"', ""]
        for dev in game["devices"]:
            info = devices.get(dev) or {}
            target = PLATFORM_PATH[dev].split("/", 1)[1]
            count = _display_count(dev, info.get("count", 0))
            lines.append(f'    [{SHORT_LABEL[dev]} · {count} 个版本]({target})'
                         f'{{ .md-button .entry-btn }}')
        if game.get("extra_path"):
            lines.append(f'    [{game["extra_tab"]}](../{game["extra_path"]}){{ .md-button .entry-btn }}')
        if game.get("help_path"):
            lines.append(f'    [{game["help_tab"]}]({game["help_path"]}){{ .md-button .entry-btn }}')
        # 非 MC 游戏：保留原有平台入口和版本记录。
        if summary(key):
            lines.append(f'    [版本记录 · {summary(key)["count"]} 条](history/index.md)'
                         f'{{ .md-button .entry-btn }}')

    rows = []
    for dev in game["devices"]:
        # newest() already consumes the sealed latest projection in compiled
        # builds; loading every full platform here revalidates/copies hundreds
        # of MB just to produce a six-row overview.
        doc = {} if os.environ.get('MINECRAFT_CATALOG') else (load(dev) or {})
        versions = page_sorted(dev, doc.get("versions") or [])
        latest = newest(versions, True, dev == "stardew", dev=dev)
        if latest:
            latest = ReleaseView(dev, versions, loads("release_relations.json")).detail(latest)
        entry = PLATFORM_PATH[dev].split("/", 1)[1]
        latest_name = ((latest or {}).get("meta") or {}).get("display_name") or (latest or {}).get("v")
        if latest:
            # 体积并进入口列：5 列在 390px 手机会撑到 500px（2026-10-30 实测）
            size = fmt_size(latest.get("size")) or ""
            status = " · 本站最近收录" if dev in EDU_DEVICES else ""
            if (latest.get("meta") or {}).get("wiki_only"):
                status += " · 本站暂未收录安装包"
            rows.append([SHORT_LABEL[dev], f'`{latest_name}`{status}', latest.get("released") or "—",
                         f"[进入]({entry})" + (f"<br><small>{size}</small>" if size else "")])
    lines += ["", "## 最新版本", "",
              table(["平台", "最新正式版", "发布日期", "入口"], rows),
              ""]
    if key != "minecraft":
        block = index_block(key, path="history/index.md")
        if block:
            lines += [block, ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- 平台页
def platform_intro(dev):
    return {
        "java": "收录 Java 版全部版本：正式版、快照与远古版本，每个版本给出官方 "
                "`client.jar` / `server.jar` 直链与 SHA-1。",
        "android": "汇总多个公开来源的 Android 安装包版本，同一版本按来源与网盘并列。",
        "ios": "收录多个公开来源的 iOS 安装包（IPA）；iOS 安装需自签或企业证书。",
        "windows": "汇总 Windows 版安装包：GDK（msixvc）与 UWP / Appx 两种构建。"
                   "GDK 安装后可选用 [GDK 功能修补应用](https://www.mcappx.com/download/gdk-launcher/)"
                   "补回磁贴、文件关联与 URL Protocol。",
        "edu_uwp": "收录 **Minecraft 教育版 UWP（Appx）** 安装包，按正式版 / 预览版 / Beta 分渠道。",
        "edu_win32": "收录 **Minecraft 教育版 Win32（exe）** 安装包，按正式版 / Beta 分渠道。",
        "stardew": "收录星露谷物语 Android 版安装包：原版 apks 与去签名重打包 apk 两套，"
                   "覆盖 armv7 / armv8 / x86 / x86_64。",
    }[dev]


def platform_notice(dev):
    if dev in EDU_DEVICES:
        return ("    - 教育版安装包内含正版验证：需要具备教育版授权的 Microsoft 账号才能完整进入游戏，"
                "否则只能游玩体验版；版权归 Mojang / Microsoft，请通过官方渠道获取授权。")
    if dev == "stardew":
        return "    - 安装包版权归 ConcernedApe 与发行方，请通过 Google Play / Steam 等官方渠道支持正版。"
    return "    - 安装包版权归 Mojang / Microsoft，请支持正版。"


# 平台页的帮助入口：只在该平台确实用了这套文档时才出现，
# 免得 iOS / Java 这类没有对应文档的平台被导流到无关页面。
HELP_HINT = {
    "android": ("安装包命名、存储路径、联机、共存与「覆盖安装失败」的处理方法见"
                " [使用帮助 · MCARC 文档站](../help/mcarc.md)；2023 年以前的旧版本见"
                " [MCARC 旧版归档说明](../help/mcarc-archive.md)。"),
    "windows": ("GDK 与 UWP 两种构建的安装步骤、依赖组件与安装/打开报错见"
                " [使用帮助 · MCAPPX](../help/mcappx.md)。"),
    "edu_uwp": ("Appx 安装、框架依赖与登录限制见"
                " [使用帮助 · MCAPPX](../help/mcappx.md)。"),
    "edu_win32": ("安装与登录问题见"
                  " [使用帮助 · MCAPPX](../help/mcappx.md)。"),
}


def help_hint(dev):
    text = HELP_HINT.get(dev)
    return f"\n\n{text}" if text else ""


# 预览发布记录与本站包库独立；不拿历史包推断当期分发状态。
TEST_TAB_NOTE = {
    "ios": "iOS / iPadOS 预览版通过 TestFlight 分发。历史归档包不代表最新预览版；"
           "本栏按该平台发布记录展示，未收录安装包时明确标注。",
}


def test_tab_note(dev):
    text = TEST_TAB_NOTE.get(dev)
    return f"\n\n{text}" if text else ""


def _version_span(items):
    """大版本段内最旧 → 最新版本号，用于说明「基础发布版本」覆盖了哪些版本。

    只认纯数字版本号：`1.13-pre10`、`26w14a` 这类预发布/快照不参与区间，
    否则 Java 页会写成「1.13 – 1.13-pre10」这种看起来比正式版还新的结论。
    """
    vs = [v.get("v") or "" for v in items if re.match(r"^\d+(?:\.\d+)*$", v.get("v") or "")]
    if not vs:
        return ""
    vs.sort(key=version_tuple)
    return f"（{vs[0]} – {vs[-1]}）" if vs[0] != vs[-1] else f"（{vs[0]}）"


def wiki_update_block(entry, items, major):
    """大版本页顶部的「更新资料（Minecraft Wiki）」块。

    三行：更新内容（更新词条）/ 玩法指南 / 基础发布版本（本大版本段所属的发布版本）。
    数据来自 `data/wiki_update_links.json`，每条都经 API 验证页面存在；缺哪条就不写哪条。
    """
    if not entry:
        return ""
    themes = entry.get('themes') or []
    rows = []
    if themes:
        for theme in themes:
            rows.append(f'    - **{theme["name"]}**')
            for kind, label in [('update', '更新内容'), ('guide', '玩法指南'), ('release', '首发版本')]:
                link = theme.get(kind)
                if link:
                    rows.append(f'        - **{label}**：[{link["page"]}]({link["url"]})')
    if entry.get("update") and not themes:
        rows.append(f'    - **更新内容**：[{entry["update"]["page"]}]'
                    f'({entry["update"]["url"]}) —— 该更新的新增特性、改动与修复总览')
    if entry.get("guide") and not themes:
        rows.append(f'    - **玩法指南**：[{entry["guide"]["page"]}]'
                    f'({entry["guide"]["url"]}) —— 对应的玩法、结构与流程指南')
    if entry.get("release") and not themes:
        rel = entry["release"]
        label = rel.get("label") or "基础发布版本"
        if rel.get("desc"):
            sentence = rel["desc"]
        else:
            sentence = (f"本页 {major} 大版本段{_version_span(items)}"
                        "对应的基础发布版本")
            if rel.get("note"):
                sentence += f"；{rel['note']}"
        rows.append(f'    - **{label}**：[{rel["page"]}]({rel["url"]}) —— {sentence}')
    if entry.get("dev"):
        dv = entry["dev"]
        label = dv.get("label") or "测试版本记录"
        sentence = dv.get("desc") or (
            f"本页 {major} 大版本段{_version_span(items)}"
            "的开发版本记录（逐条更新内容与差异）")
        rows.append(f'    - **{label}**：[{dv["page"]}]({dv["url"]}) —— {sentence}')
    if entry.get("record"):
        rec = entry["record"]
        rows.append(f'    - **版本记录**：[{rec["page"]}]({rec["url"]}) —— {rec["desc"]}')
    if not rows:
        return ""
    title = f'{entry["name"]} · 更新资料' if entry.get("name") and not themes else "更新资料"
    return f'!!! tip "{title}（Minecraft Wiki）"\n\n' + "\n".join(rows)


def version_page(dev, major, major_label, version, siblings=None):
    """单版本页（对应 mcappx 的 …/26.70/26.70.22/ 那一层）。

    文件信息 + 下载 tab（来源站 → 架构 → 网盘 → 变体）+ Minecraft Wiki 的版本记录内容。
    大版本页只留文件信息摘要，下载 tab 全部收在这里，任何一页的 tab 组都只有几十个，
    主题不再需要初始化几千个 tab 组。
    """
    offers = version.get("offers") or []
    channel = version.get("channel") or ""
    if dev == 'java':
        from .java_versions import is_special
        if is_special(version):
            channel = 'special'
    channel_label = CHANNEL_LABEL.get(channel, channel or "版本")
    meta = version.get("meta") or {}
    wiki_url = ""
    try:
        from .cards import _wiki_link
        wiki_url, _label = _wiki_link(version)
    except Exception:
        wiki_url = ""
    # 单版本页只放「下载」与「版本更新内容」：文件详情在大版本页的版本卡里，
    # 不再重复一遍（用户 2026-10-31 明确要求，按 mcappx 的单版本页排版）。
    if dev == 'java':
        from .java_versions import display_major
        catalog_major = display_major(version)
        catalog_back = os.path.relpath(f'download/{dev}/{major_slug(catalog_major)}/index.md',
                                       f'download/{dev}/{major_slug(major)}')
        catalog_label = str(catalog_major).replace('.x', '.X')
    else:
        catalog_back, catalog_label = 'index.md', major_label
    body_parts = [
        f"# {DEVICES[dev]} · {meta.get('display_name') or version['v']} · {channel_label}",
        f"[← {catalog_label} · 大版本页]({catalog_back})",
    ]
    body_parts.append(identity_note(version))
    from .wiki_binding import article_note
    body_parts.append(article_note(version))
    from .version_images import render_version_images
    body_parts.append(render_version_images(version, wiki_url))
    if meta.get("wiki_only"):
        body_parts.append(wiki_only_note(version))
        from .mcdwei import metadata_notes
        body_parts.append(metadata_notes(version))
    else:
        body_parts.append("## 下载\n\n" + download_area(version, include_metadata=True))
    if version.get('catalog_editorial'):
        from .catalog.editorial import render_editorial
        wiki_block=render_editorial(version['catalog_editorial'])
    else:
        wiki_block = wikicontent.article_block(version, wiki_url)
    if wiki_block:
        body_parts.append(wiki_block)
    body_parts.append(f"[← 返回 {catalog_label} · 大版本页]({catalog_back})")
    return "\n\n".join(part for part in body_parts if part) + "\n"


def raw_version_slugs(versions):
    """Allocate stable source-specific routes without normalizing raw tokens."""
    from collections import defaultdict
    import hashlib
    buckets = defaultdict(list)
    for version in versions:
        buckets[version_slug(version['v'])].append(version['v'])
    result = {}
    for base, names in buckets.items():
        names = sorted(set(names), key=lambda n: (not bool(re.fullmatch(r'[0-9A-Za-z._+-]+', n)), len(n), n))
        for i, name in enumerate(names):
            result[name] = base if i == 0 else base + '--raw-' + hashlib.sha256(name.encode()).hexdigest()[:10]
    return result


def presentation_majors(dev, versions):
    """Group display identities, retaining each source record and leaf token."""
    tagged = [{**v, "v": (v.get("meta") or {}).get("display_name") or v["v"],
               "_presentation_original": v} for v in versions]
    return {major: [v["_presentation_original"] for v in items]
            for major, items in group_majors(dev, tagged).items()}


def presentation_sorted(dev, versions):
    """Sort verified Wiki names without mutating source identities."""
    if dev not in BEDROCK_DEVICES and dev not in EDU_DEVICES:
        return page_sorted(dev, versions)
    def key(version):
        name = (version.get("meta") or {}).get("display_name") or version["v"]
        early = re.fullmatch(r"(0\.\d+\.\d+)\.([ab])(\d+)", name)
        if early:
            # Realms alpha builds precede the normal beta build series.
            return (version_tuple(early[1]), 0, early[2], int(early[3]), version.get("released") or "")
        return (version_tuple(name), 1, "", 0, version.get("released") or "")
    return sorted(versions, key=key, reverse=True)


def placeholder_routes():
    """Published package-less routes; see inputs/placeholder-routes.json."""
    document = json.loads((Path(__file__).resolve().parents[1]
                           / "inputs" / "placeholder-routes.json").read_text(encoding="utf-8"))
    if document.get("kind") != "package-less-public-routes":
        raise ValueError("Invalid package-less route allowlist")
    return frozenset(document.get("routes") or ())


def platform_page(dev, doc, catalog):
    """平台页 + 该平台每个大版本的下载页（一个大版本一页，不再分页）。

    返回 (平台页 Markdown, [(docs 相对路径, 该页 Markdown), ...])。
    """
    versions = page_sorted(dev, doc.get("versions") or [])
    identity = ReleaseView(dev, versions, loads("release_relations.json"))
    legacy_routes = loads("legacy_download_routes.json") or {}
    legacy_paths = set(legacy_routes.get("paths", []))
    # Raw routes are an immutable compatibility namespace. Display grouping may differ.
    original_majors = {}
    for original in versions:
        original_majors.setdefault(major_for(dev, original['v']), []).append(original)
    raw_slugs = raw_version_slugs(versions)
    display_versions = presentation_sorted(dev, identity.listings(versions))
    majors = presentation_majors(dev, display_versions)
    by_idx = dev == "stardew"
    releases = [identity.detail(v) for v in [newest(versions, True, by_idx, dev=dev)] if v]
    tests = [identity.detail(v) for v in [newest(versions, False, by_idx, dev=dev)] if v]
    release_label = "本站最近收录 · 正式版" if dev in EDU_DEVICES else "最新正式版"
    test_channel = tests[0].get("channel") if tests else ""
    test_label = ("最新快照" if test_channel == "snapshot" else
                  "最新预览版" if test_channel == "preview" else "最新测试版")
    if dev in EDU_DEVICES:
        test_label = "本站最近收录 · " + CHANNEL_LABEL.get(test_channel, "测试版")

    def blocks(items):
        return "\n\n".join(version_card(v, siblings=sibling_versions(v, versions, dev))
                           for v in items) or "_暂无数据_"

    # 年代分组（26.X / 1.2X.X / 1.1X.X / 1.X.X …）：平台页只列分组，分组页再列大版本；
    # 只有一个大版本的分组（26.X、远古版本、特殊版本、星露谷 1.x）直接链到大版本页。
    names = update_names(dev)

    def label(major):
        # 26.x / 1.x 这类整代写法显示成 26.X / 1.X，和分组标签（26.X / 1.X.X）统一；
        # 只影响显示，slug 与文件名不变。
        text = str(major)
        if text.endswith(".x"):
            text = text[:-1] + "X"
        name = names.get(major)
        return f"{text} · {name}" if name else text

    groups = grouped_majors(dev, list(majors))
    platform_rel = PLATFORM_PATH[dev]                 # 现在是 <平台>/index.md
    platform_dir = os.path.dirname(platform_rel)
    to_download = os.path.relpath(f"download/{dev}", platform_dir)
    group_pages = []
    group_links = []
    for group, group_majors_list in groups.items():
        total_group = sum(len(majors[m]) for m in group_majors_list)
        if len(group_majors_list) == 1:
            only = group_majors_list[0]
            group_links.append(
                f'### {group}\n\n'
                f'[{label(only)}]({to_download}/{major_slug(only)}/index.md)'
                + (f'{{ .md-button .button-all data-major-count="1" data-version-count="{total_group}" }}'
                 if dev != "stardew" else '{ .md-button .button-all }'))
            continue
        # 分组页写成 <分组>/index.md：URL 不变（…/groups/v1-1x/），但 is_index 为真，
        # 侧边栏里分组标题才是可点的索引页而不是又一行子页面。
        rel = f"download/{dev}/groups/{group_slug(group)}/index.md"
        back = os.path.relpath(platform_rel, os.path.dirname(rel))
        chips_group = "\n".join(
            f'[{label(m)}]({os.path.relpath(f"download/{dev}/{major_slug(m)}/index.md", os.path.dirname(rel))})'
            + (f'{{ .md-button .button-all data-version-count="{len(majors[m])}" }}'
             if dev != "stardew" else '{ .md-button .button-all }')
            for m in group_majors_list)
        group_order_note = "按年份倒序" if group == "快照" else "按版本号倒序"
        group_pages.append((rel, f'''# {DEVICES[dev]} · {group}

[← {DEVICES[dev]} 版本库]({back})

共 **{len(group_majors_list)}** 个大版本、{total_group} 个版本，{group_order_note}。

{chips_group}
'''))
        group_links.append(
            f'### {group}\n\n'
            f'[{group} · {len(group_majors_list)} 个大版本 · {total_group} 个版本]'
            f'({os.path.relpath(rel, platform_dir)}){{ .md-button .button-group }}')
    group_block = "\n\n".join(group_links)

    game_key = game_of(dev)
    h1 = f"{GAMES[game_key]['title']} {DEVICES[dev]}" if dev != "stardew" else "星露谷物语 · Android"
    arch_rows = [[f"`{arch}`", note] for arch, note in ARCH_NOTE[dev]]
    # 页面不再写同步时间、上游收录范围、上游缺陷与链接检测长说明：同步时间在《关于本站》，
    # 链接检测与数值口径在《用前必读》。
    hint = help_hint(dev)

    page = f'''# {h1} 版本库

[← {GAMES[game_key]["title"]} 专题]({os.path.relpath(f"{game_key}/index.md", platform_dir)})

{platform_intro(dev)}{hint}

{install_notice(dev, platform_dir)}

???+ warning "注意"

{platform_notice(dev)}

{launcher_section(dev)}
## 最新版本

{tabs([(release_label, blocks(releases)),
       (test_label, blocks(tests) + test_tab_note(dev))])}

## 全部大版本

按版本号年代分组，共 **{len(majors)}** 个大版本、{len(display_versions)} 个版本。

{group_block}

## 架构说明

{table(["架构", "适用情况"], arch_rows)}
'''
    major_pages = []
    version_pages = []
    wiki_links = update_links(dev)
    artwork_data = loads("wiki_artwork.json")
    for major, items in majors.items():
        def leaf_href(version):
            raw_major = major_slug(major_for(dev, version["v"]))
            raw_leaf = f"download/{dev}/{raw_major}/{raw_slugs[version['v']]}.md"
            return os.path.relpath(raw_leaf, f"download/{dev}/{major_slug(major)}")
        order_note = ("按发布顺序（新 → 旧）" if dev == "stardew"
                      else "按版本号倒序" if dev in BEDROCK_DEVICES or dev in EDU_DEVICES
                      else "按发布时间倒序")
        # 无任何安装包的占位卡（上游已丢失 / 待证实 / Wiki 有记录但渠道无包）不与正常版本混排：
        # 收到页尾一个独立小节，避免用户误以为正常版本少了（2026-10-29 用户要求，2026-10-31 去掉折叠框）。
        real_items, empty_items = [], []
        for v in items:
            placeholder = (not (v.get("offers") or [])
                           and (v.get("meta") or {}).get("wiki_only"))
            (empty_items if placeholder else real_items).append(v)
        # 大版本页只列「小版本」摘要（文件信息 + 去独立下载页的按钮），不再把下载 tab 铺在这一页：
        # 参考 mcappx 的三级结构（大版本 → 小版本 → 单版本），首屏节点从 18 万降到几千。
        pending_items = [v for v in real_items if v.get("channel") == "unknown"]
        confirmed_items = [v for v in real_items if v.get("channel") != "unknown"]
        cards = "\n\n".join(
            version_summary(v, href=leaf_href(v),
                            siblings=sibling_versions(v, items, dev), filterable=dev != 'stardew')
            for v in confirmed_items)
        pending_block = ""
        if pending_items:
            pending_cards = "\n\n".join(
                re.sub(r"\A## (.+)", r"### \1",
                       version_summary(v, href=leaf_href(v),
                                       siblings=sibling_versions(v, items, dev), filterable=dev != 'stardew'), count=1)
                for v in pending_items)
            pending_block = (
                f"\n\n## 渠道待核 · {len(pending_items)}个版本\n\n"
                '!!! warning "渠道说明"\n\n'
                "    以下版本的发行渠道（正式版、测试版或预览版）暂未核实，单独列在此处；"
                "文件详情和下载入口照常保留。\n\n"
                + pending_cards)
        empty_block = ""
        if empty_items:
            # 占位版本不再用折叠高亮框（用户 2026-10-31 要求全站去掉这类框），
            # 收到页尾一个普通小节里，逐条列出。
            rows = []
            for v in empty_items:
                meta = v.get("meta") or {}
                wpage = str(meta.get("wiki_page") or "")
                name = v["v"]
                # wiki_page 有两种形态：占位条目存的是完整 URL（model.wiki_only_versions
                # 直接拼好 https://zh.minecraft.wiki/w/…），其它条目存词条名。别再套一层前缀，
                # 否则会出现 .../w/https://zh.minecraft.wiki/w/… 这种双前缀链接。
                if wpage.startswith("http"):
                    vlabel = f"[{name}]({wpage})"
                elif wpage:
                    vlabel = f"[{name}](https://zh.minecraft.wiki/w/{wpage})"
                else:
                    vlabel = name
                channel = CHANNEL_LABEL.get(v.get("channel") or "", "版本")
                reason = ("上游标注「已丢失」" if meta.get("mcappx_lost")
                          else "上游标注「未发布 / 待证实」" if meta.get("mcappx_unconfirmed")
                          else "公开渠道暂无安装包")
                from .cards import _catalog_filter_attributes
                marker = ('<span class="ore-filter-placeholder" ' + _catalog_filter_attributes(v) + '></span> ' if dev != 'stardew' else '')
                rows.append(f"- {marker}{vlabel} · {channel} —— {reason}")
            empty_block = (
                f"\n\n### 暂无安装包 · 上游已丢失 / 待证实（{len(empty_items)} 个）\n\n"
                "这些版本上游标注为「已丢失」或「未发布待证实」，本站没有任何安装包，"
                "仅保留条目备查；可下载的正常版本见上方。\n\n"
                + "\n".join(rows))
        grp = major_group(major)
        siblings_in_group = groups.get(grp) or [major]
        if len(siblings_in_group) > 1:
            up = f"../groups/{group_slug(grp)}/index.md"
            up_label = grp
        else:
            up = os.path.relpath(platform_rel, f"download/{dev}/{major_slug(major)}")
            up_label = f"{DEVICES[dev]} 版本库"
        # 顶部区块按「有内容才列」拼：大版本页最上面是大版本标题与计数，
        # 有 Wiki 更新资料时再挂一块；来源说明在《关于本站》，口径与链接检测说明在《用前必读》。
        top = [f"# {DEVICES[dev]} · {label(major)}",
               f"[← {up_label}]({up})",
               f"共 **{len(items)}** 个版本，{order_note}。每个版本的文件信息在本页，"
               f"下载 tab 在各自的「下载页」里。"]
        if empty_items:
            top.append(f"其中 **{len(empty_items)}** 个暂无安装包（上游已丢失 / 待证实），"
                       "列在页尾小节里。")
        artwork_block = render_artwork(dev, major, artwork_data)
        if artwork_block:
            top.append(artwork_block)
        wiki_block = wiki_update_block(wiki_links.get(str(major)), items, major)
        if wiki_block:
            top.append(wiki_block)
        head = "\n\n".join(part for part in top if part)
        slug = major_slug(major)
        major_pages.append((f"download/{dev}/{slug}/index.md",
                            f"{head}\n\n{cards}{empty_block}{pending_block}\n"))
    # Historical routes are owned by raw identities, never by display buckets.
    # A verified source number can belong to another Wiki major (0.15.90 -> 0.16).
    for major, originals in original_majors.items():
        slug = major_slug(major)
        if major not in majors:
            links = []
            for original in originals:
                shown = identity.detail(original)
                display = (shown.get("meta") or {}).get("display_name") or shown["v"]
                links.append(f"- [{display}]({raw_slugs[original['v']]}.md)")
            if dev == 'java':
                from .java_versions import display_major
                destinations = {}
                for original in originals:
                    shown = identity.detail(original)
                    family = display_major(shown)
                    destinations.setdefault(family, []).append(original)
                entries = []
                for family, family_rows in destinations.items():
                    target = os.path.relpath(f'download/{dev}/{major_slug(family)}/index.md',
                                             f'download/{dev}/{slug}')
                    entries.append(f'## [{family}]({target})\n\n' + '\n'.join(
                        f"- [{(v.get('meta') or {}).get('display_name') or v['v']}]({raw_slugs[v['v']]}.md)"
                        for v in family_rows))
                major_pages.append((f"download/{dev}/{slug}/index.md",
                                    f"# {DEVICES[dev]} · 历史目录兼容入口\n\n"
                                    "此旧地址保留。普通开发版本已归入对应大版本，特殊版本独立列出；原下载地址不变。\n\n"
                                    + '\n\n'.join(entries) + '\n'))
            else:
                major_pages.append((f"download/{dev}/{slug}/index.md",
                                    f"# {DEVICES[dev]} · {label(major)}\n\n"
                                    "版本已按 Wiki 发布身份整理；原下载地址继续保留。\n\n"
                                    + "\n".join(links) + "\n"))
        for original in originals:
            v = identity.detail(original)
            leaf_rel = f"download/{dev}/{slug}/{raw_slugs[original['v']]}.md"
            if not v.get("offers"):
                # A version with no package keeps its page only when that exact
                # URL is already public; the allowlist is a reviewable file, not
                # a wildcard (WOLFE-70). Anything else must fail the build
                # instead of quietly dropping a published route.
                route = leaf_rel.removesuffix(".md") + "/index.html"
                if route not in placeholder_routes():
                    raise ValueError("Package-less version is not an allowed public route: " + route)
            siblings = sibling_versions(v, originals, dev)
            version_pages.append((leaf_rel, version_page(dev, major, label(major), v, siblings)))
    written = {rel for rel, _body in version_pages}
    # Explicit source renames retain a real page at the former raw address.
    for original in versions:
        previous = (original.get('meta') or {}).get('renamed_from')
        if not isinstance(previous, str) or not previous or previous == original['v']:
            continue
        former_major = major_for(dev, previous)
        former_rel = f'download/{dev}/{major_slug(former_major)}/{version_slug(previous)}.md'
        if former_rel in written:
            continue
        shown = identity.detail(original)
        version_pages.append((former_rel, version_page(dev, former_major, label(former_major), shown,
                                                      sibling_versions(shown, versions, dev))))
        written.add(former_rel)
    for rel in sorted(legacy_paths):
        if not rel.startswith(f"download/{dev}/") or rel in written:
            continue
        title = (legacy_routes.get("titles") or {}).get(rel)
        if not title:
            continue
        version_pages.append((rel, "# " + title + "\n\n[← 返回大版本页](index.md)\n\n"
                              '!!! warning "此平台暂未收录安装包"\n\n'
                              "    此历史地址予以保留。当前数据未收录此平台此版本的已确认安装包，不会用其他平台文件替代。\n"))
    if dev == 'java':
        # Keep the former group URL reachable, without exposing a second snapshot catalogue.
        former = 'download/java/groups/snapshots/index.md'
        group_pages.append((former,
                            '# Java 版 · 历史目录兼容入口\n\n'
                            '普通快照已与正式版一起归入对应的大版本，不再单独按年份建目录。'
                            '愚人节等特殊版本独立收录；所有历史下载页地址保持不变。\n\n'
                            '[返回 Java 版本库](../../../../minecraft/java/index.md)\n\n'
                            '[查看特殊版本](../../special/index.md)\n'))
    return page, group_pages + major_pages + version_pages

