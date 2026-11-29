"""版本卡：文件信息网格 + 层级化下载区（来源站 → 架构 → 网盘 → 变体 → 按钮）。"""

from collections import OrderedDict
from html import escape as html_escape
import json
from pathlib import Path
from urllib.parse import quote, urlparse

from .config import ARCH_LABEL, ARCH_ORDER, CHANNEL_ADMONITION, CHANNEL_LABEL, SOURCE_LABEL
from . import logos
from .md import details, render_urls, tabs
from .model import arch_label, fmt_size, source_groups
from .release_identity import identity_note

def _page_label(host):
    """版本页标签按真实域名给，不能不分青红皂白写「MCAPPX 版本页」。"""
    host = (host or "").lower()
    table = (
        ("mcappx.com", "MCAPPX 版本页"),
        ("mcpelife.com", "MCPELIFE 版本页"),
        ("mcarc.github.io", "MCARC 归档页"),
        ("mcarc.gitee.io", "MCARC 归档页"),
        ("mc.minebbs.com", "MineBBS 资源页"),
        ("res.nullatom.com", "NullAtom 目录"),
        ("spectrollay.com", "星月版本库"),
        ("mcapks.", "MCAPKS 版本页"),
    )
    for key, label in table:
        if key in host:
            return label
    return host or "上游页面"


# MCAPPX 只有 Windows（UWP/GDK）版本页，不能挂到 Android / iOS 的卡片上
WINDOWS_ONLY_HOSTS = ("mcappx.com",)


from .config import DATA as CLOUD_DATA
HISTORY_FILE = CLOUD_DATA / "wiki_history.json"
_DATES_FILE = CLOUD_DATA / "wiki_dates.json"
_HISTORY_CACHE = None
_DATES_CACHE = None


def _wiki_date(version):
    """游戏发布时间：来自 Minecraft Wiki（词条 infobox / 测试版本子页 / 版本记录表格）。

    由 /data/minecraft-sources/scripts/wiki_dates.py 抓取、缓存成 data/wiki_dates.json；
    没有记录就返回空串，页面不显示该行（不拿上游的日期冒充 Wiki）。
    """
    evidence=(version.get('meta') or {}).get('wiki_repair',{}).get('evidence',{})
    if evidence.get('date'):return evidence['date']
    if evidence.get('date_conflict') or evidence.get('presentation_date_unknown'):return ''
    if evidence.get('releaseTime'):return evidence['releaseTime'][:10]
    global _DATES_CACHE
    if _DATES_CACHE is None:
        try:
            _DATES_CACHE = json.loads(_DATES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _DATES_CACHE = {}
    dev = version.get("device") or ""
    return (_DATES_CACHE.get(dev) or {}).get(version.get("v") or "") or ""


def _game_wiki_date(version):
    """非 MC 游戏的官方发布日期：星露谷等由官方 Wiki 整理的版本记录表。

    `match_date` 会做前缀回退（1.6.15.3 → 1.6.15），返回值里带「实际对上的官方版本号」，
    页面把它写出来，避免把打包号的日期说成这个构建自己的发布日期。
    """
    dev = version.get("device") or ""
    game = {"stardew": "stardew"}.get(dev)
    if not game:
        return "", "", ""
    from .gamewiki import match_date
    return match_date(game, version.get("v") or "", ("android", "pc"))


def _history_url(version):
    """没有独立词条的版本 → Wiki 的「版本记录」历史页（带大版本锚点）。"""
    global _HISTORY_CACHE
    if _HISTORY_CACHE is None:
        try:
            _HISTORY_CACHE = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _HISTORY_CACHE = {}
    dev = version.get("device") or ""
    return (_HISTORY_CACHE.get(dev) or {}).get(version.get("v") or "") or ""


def _wiki_link(version):
    """更新日志跳转：优先该版本的独立词条，其次版本记录页；都没有就不显示。"""
    url = _wiki_url(version)
    if url:
        return url, "中文 Wiki"
    history = _history_url(version)
    return (history, "版本记录") if history else ("", "")


def _detail_link(version):
    """文件详情：按平台挑合适的上游版本页，标签取自真实域名。

    Android / iOS 会跳过 MCAPPX（它只有 Windows 包），Java 没有版本页时用 Mojang 清单，
    星露谷没有页面就用上游目录分享。
    """
    if version.get('version_id'):
        if 'catalog_detail_reference'not in version:raise ValueError('Compiled file-info reference required')
        row=version['catalog_detail_reference']
        return (row['href'],row['label'])if row else ('','')
    meta = version.get("meta") or {}
    dev = version.get("device")
    candidates = []
    page = _first_url(meta.get("page"))
    if page:
        candidates.append(page)
    for key in ("mcpelife", "mcarc_static", "nullatom", "mcappx_edu"):
        sub = meta.get(key) or {}
        url = _first_url(sub.get("page"))
        if url:
            candidates.append(url)

    for url in candidates:
        from .source_references import retired_detail
        if retired_detail(url):
            continue
        parsed = urlparse(url)
        if parsed.hostname == "www.spectrollay.com" and parsed.path == "/download/bedrock/versions.html":
            url = parsed._replace(path="/minecraft_repository" + parsed.path).geturl()
        from .mcappx_entry import is_node, landing_for, valid_page, canonical_page
        if is_node(url):
            url = landing_for(url)
            if not url:
                continue
        elif valid_page(url):
            url = canonical_page(url)
        host = (urlparse(url).hostname or "").lower()
        if dev in ("android", "ios", "stardew") and any(h in host for h in WINDOWS_ONLY_HOSTS):
            continue
        return url, _page_label(host)

    resource_id = meta.get("id")
    if resource_id:
        return f"https://mc.minebbs.com/#/resources/{resource_id}", "MineBBS 资源页"

    manifest = _first_url(meta.get("manifest"), (meta.get("mojang") or {}).get("manifest"))
    if manifest:
        return manifest, "Mojang 版本清单"

    from .mcappx_entry import present_offers
    for offer in present_offers(version):
        if offer.get('source') == 'mcarc_static':
            continue
        if offer.get("url"):
            url = offer["url"]
            from .source_references import retired_detail
            if retired_detail(url):
                continue
            # MCAPPX fallback shares the same exact-page presentation contract.
            return url, _page_label(urlparse(url).hostname or "")
    return "", ""



# 文件信息（体积 / 日期）的参考源：按平台给优先级。
# Android / iOS 按用户要求取 zihao（MCARC 动态库）→ MCAPKS；Windows 取 MCAPPX。
REFERENCE_ORDER = {
    "android": ("mcarc", "mcapks", "mcdl", "mcpelife", "mcdwei", "nullatom", "spectro", "xiaobu"),
    "ios": ("mcarc", "mcapks", "mcdl", "nullatom", "spectro", "xiaobu", "ipaarchive"),
    "windows": ("mcappx", "mcdl", "mcapks", "mcdwei", "nullatom", "ganquan", "gdklinks"),
    "java": ("mojang", "bmclapi", "fastmirror"),
    "edu_uwp": ("mcappx_edu",),
    "edu_win32": ("mcappx_edu",),
    "stardew": ("stardew",),
}
DEFAULT_REFERENCE = ("mcdl", "mcapks", "mcappx", "mcdwei", "mcarc", "ganquan",
                     "nullatom", "mcpelife", "spectro", "stardew")


def _sizes_by_arch(offers):
    """每个架构取体积的众数（不是最大值：重打包站的 999MB 不该盖过官方 722MB）。"""
    votes = {}
    for offer in offers:
        size = offer.get("size")
        if isinstance(size, int) and size > 0:
            arch = arch_label(offer.get("arch") or "")
            votes.setdefault(arch, {})
            votes[arch][size] = votes[arch].get(size, 0) + 1
    return {arch: max(counter.items(), key=lambda kv: kv[1])[0]
            for arch, counter in votes.items()}


def _size_text(version, offers, device=None, detail=False, with_src=False):
    """体积文本；with_src=True 时返回 (文本, 来源)，来源统一由卡片末尾的「数据来源」行声明。

    2026-11-01 用户要求：不再逐行写「（来源：X）」，改成末尾一行声明，故 detail 参数保留兼容。
    """
    def out(text, src=""):
        return (text, src) if with_src else text

    # Java client JAR / server JAR / 旧 Windows EXE 按 artifact 隔离体积。
    arts = {}
    for offer in offers:
        artifact = offer.get("artifact")
        artifact = artifact.lower() if isinstance(artifact,str) else ""
        size = offer.get("size")
        if artifact in ("client", "server", "windows_server") and isinstance(size, int) and size > 0:
            counter = arts.setdefault(artifact, {})
            counter[size] = counter.get(size, 0) + 1
    if arts:
        parts = []
        for key, label in (("client", "客户端 JAR"), ("server", "服务端 JAR"),
                           ("windows_server", "旧版 Windows 服务端 EXE")):
            if key in arts:
                size = max(arts[key].items(), key=lambda kv: kv[1])[0]
                parts.append(f"{label} {fmt_size(size)}")
        return out(" / ".join(parts), _artifact_sources(offers) or "上游清单")

    ref_name, ref_size = _reference(offers, device)
    if ref_size:
        text = fmt_size(ref_size)
        alts = _size_alternatives(offers, ref_name, ref_size)
        if alts:
            text += "；参考：" + "、".join(f"{' / '.join(n)} {fmt_size(s)}" for s, n in alts)
        return out(text, ref_name)
    by_arch = _sizes_by_arch(offers)
    pairs = [(a, by_arch[a]) for a in ARCH_ORDER if a in by_arch]
    if not pairs and "通用" in by_arch:
        pairs = [("通用", by_arch["通用"])]
    if pairs and len({s for _a, s in pairs}) == 1:
        return out(fmt_size(pairs[0][1]), "各下载条目")
    if pairs:
        return out(" / ".join(f"{a} {fmt_size(s)}" for a, s in pairs), "各下载条目")
    if version.get("size"):
        return out(fmt_size(version["size"]), "各下载条目")
    return out("—")


def _artifact_sources(offers):
    """提供 client/server/windows_server 体积的来源站（Java 版一般就是 Mojang + 镜像）。"""
    labels = []
    for offer in offers:
        if offer.get("artifact") not in ("client", "server", "windows_server"):
            continue
        if not isinstance(offer.get("size"), int):
            continue
        label = SOURCE_LABEL.get(offer.get("source") or "", offer.get("source") or "")
        if label and label not in labels:
            labels.append(label)
    return " / ".join(labels[:3])


def _size_alternatives(offers, chosen, ref_size, limit=2):
    """其它来源给出的体积：差异 >1% 才作为「参考」列出。

    多个来源给出同一个体积时合并成「A / B 722 MB」，避免同一数字重复列。
    """
    by_source = {}
    for offer in offers:
        size = offer.get("size")
        if not isinstance(size, int) or size <= 0:
            continue
        label = SOURCE_LABEL.get(offer.get("source") or "", offer.get("source") or "")
        if not label or label == chosen:
            continue
        counter = by_source.setdefault(label, {})
        counter[size] = counter.get(size, 0) + 1
    merged = {}
    for label, counter in by_source.items():
        size = max(counter.items(), key=lambda kv: kv[1])[0]
        if ref_size and abs(size - ref_size) / max(ref_size, 1) <= 0.01:
            continue
        merged.setdefault(size, []).append(label)
    out = [(size, labels) for size, labels in merged.items()]
    out.sort(key=lambda item: abs(item[0] - ref_size))
    return out[:limit]


def _reference(offers, device=None):
    """文件信息的参考源：按平台优先级取第一个给出体积的来源，并标注出来（可追溯）。"""
    by_source = {}
    for offer in offers:
        size = offer.get("size")
        if isinstance(size, int) and size > 0:
            counter = by_source.setdefault(offer.get("source") or "", {})
            counter[size] = counter.get(size, 0) + 1
    for key in REFERENCE_ORDER.get(device or "", DEFAULT_REFERENCE):
        if key in by_source:
            size = max(by_source[key].items(), key=lambda kv: kv[1])[0]
            return SOURCE_LABEL.get(key, key), size
    return "", 0


def _checksums(offers, limit=3):
    """校验值：同值只列一次，最多展示 limit 条。

    部分来源（MCAPPX 教育版）同一份包同时给了 MD5 与 SHA-256，两样都要显示；
    主校验值仍按 `checksum/checksum_type` 取，`md5` 作为补充字段。
    """
    out, seen = [], set()

    def push(kind, value, src):
        key = (kind, (value or "").lower())
        if not value or key in seen:
            return
        seen.add(key)
        out.append((kind, value, src))

    for offer in offers:
        src = SOURCE_LABEL.get(offer.get("source") or "", offer.get("source") or "")
        push((offer.get("checksum_type") or "checksum").upper(),
             (offer.get("checksum") or "").strip(), src)
        push("MD5", (offer.get("md5") or "").strip(), src)
        # MCAPPX 版本页的「校验信息」同时给 MD5 与 SHA-256（2026-10-29 起入库）
        push("SHA256", (offer.get("sha256") or "").strip(), src)
    return out[:limit], max(0, len(seen) - limit)


def _row(key, value_html, wide=False):
    cls = "fi-row fi-wide" if wide else "fi-row"
    return (f'<div class="{cls}"><span class="fi-k">{html_escape(key)}</span>'
            f'<span class="fi-v">{value_html}</span></div>')


WIKI_HOSTS = ("zh.minecraft.wiki", "minecraft.wiki", "minecraft.fandom.com")
WIKI_CACHE_FILE = CLOUD_DATA / "wiki_pages.json"
_WIKI_CACHE = None


def _first_url(*values):
    """从若干字段里挑第一个 http(s) 地址（值可能是 str 或 list）。"""
    for value in values:
        if isinstance(value, str) and value.startswith("http"):
            return value
        if isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, str) and item.startswith("http"):
                    return item
    return ""


def _wiki_url(version):
    """中文 Wiki 版本页：data 里散落在 links.wiki / meta.wiki / meta.<源>.wiki / meta.news。"""
    from .wiki_binding import article_binding
    exact = article_binding(version)
    if exact:
        return exact['url']
    meta = version.get("meta") or {}
    links = version.get("links") or {}
    evidence = (meta.get("wiki_repair") or {}).get("evidence") or {}
    # A platform/raw-version-specific verified relationship may retain an a0.*
    # source token while linking its canonical Pocket Edition article.
    verified_wiki = ""
    if (isinstance(evidence, dict)
            and evidence.get("platform") == version.get("device")
            and evidence.get("rawVersion") == version.get("v")
            and evidence.get("source_relationship")
            and evidence.get("revid") and evidence.get("wikiTitle")):
        exact_url = evidence.get("url") or ""
        parsed = urlparse(exact_url)
        if (parsed.scheme == "https" and parsed.hostname == "zh.minecraft.wiki"
                and parsed.path.startswith("/w/") and not parsed.fragment
                and not parsed.username and not parsed.password):
            verified_wiki = exact_url
    candidates = [
        meta.get("wiki_page"),      # wiki 占位条目自带的词条（最准）
        verified_wiki,             # exact authoritative source-token relationship
        links.get("wiki"),
        meta.get("wiki"),
        (meta.get("mcdl") or {}).get("wiki"),
        (meta.get("xiaobu") or {}).get("wiki"),
        meta.get("news"),
        (meta.get("mcdl") or {}).get("news"),
        (meta.get("mcappx_edu") or {}).get("wiki"),
    ]
    for candidate in candidates:
        url = _first_url(candidate)
        if url and any(host in url for host in WIKI_HOSTS):
            return url
    return _wiki_from_cache(version)


def _wiki_from_cache(version):
    """上游没给链接时用 scripts/wiki_resolve.py 解析好的词条映射（构建期只读不联网）。"""
    global _WIKI_CACHE
    if _WIKI_CACHE is None:
        try:
            _WIKI_CACHE = json.loads(WIKI_CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _WIKI_CACHE = {}
    dev = version.get("device") or ""
    return (_WIKI_CACHE.get(dev) or {}).get(version.get("v") or "") or ""


def _official_url(version):
    meta = version.get("meta") or {}
    return _first_url(meta.get("official"), (meta.get("mcdl") or {}).get("official"),
                      (version.get("links") or {}).get("official"))


def fileinfo(version, offers, siblings, publication=None):
    """文件信息：保持 Material 原生列表样式（用户要求多用 mkdocs 原样式）。

    来源标注方式（2026-11-01 用户要求「不要老是打括号，在最后一行声明来源」）：
    每行只写值，所有字段的来源统一收进末尾的「数据来源」一行，按来源分组：
    `NullAtom — 版本库更新时间、文件大小、文件详情；Minecraft Wiki — 游戏发布时间`。
    """
    channel = version.get("channel") or ""
    device = version.get("device")
    if device == 'java':
        from .java_versions import is_special
        if is_special(version):
            channel = 'special'
    fsrc = version.get("fsrc") or {}
    repair=(version.get('meta') or {}).get('wiki_repair',{})
    source_date=repair.get('original',{}).get('released',version.get('released'))
    if (version.get('meta') or {}).get('latest', {}).get('scope') == 'platform_exact':
        source_date = (version.get('meta') or {})['latest'].get('source_archive_released')
    released = (source_date or "").strip()
    if released in ("未知", "未知日期", "-", "—"):
        released = ""
    rel_src = SOURCE_LABEL.get(fsrc.get("released") or "", "")

    src_map = []

    def add_src(field, src):
        src = (src or "").strip()
        if src:
            src_map.append((field, src))

    # 每行前面挂一个 Material 图标，对齐参考站「包信息卡」的小图标（用户 2026-10-29 要求）
    lines = [
        f'- :material-tag-outline: **版本**：{(version.get("meta") or {}).get("display_name") or version["v"]} · '
        f'{CHANNEL_LABEL.get(channel, channel or "版本")}',
    ]
    latest = (version.get("meta") or {}).get("latest") or {}
    if identity_note(version):
        lines.append('- ' + identity_note(version))
    if latest.get("name"):
        lines.append(f'- **来源原版本号**：`{version["v"]}`')
        if latest.get("internal"):
            lines.append('- **平台内部编号**：' + '、'.join(f'`{n}`' for n in latest['internal']))
        lines.append(f'- **游戏发布日期**：{latest["date"]}（发布记录）')
        lines.append(f'- **发布依据**：[发布记录]({latest["url"]})' +
                     (f' · Wiki revision `{latest["revid"]}`' if latest.get('revid') else ' · Mojang Piston'))
    # 安装包 ID/类型（Appx / exe）与最低系统版本是 MCAPPX 版本页独有的字段。
    # 教育版写在 meta.mcappx_edu，Windows 基岩版写在 meta.mcappx_pkg（同一套页面模板）。
    edu_meta = ((version.get("meta") or {}).get("mcappx_edu") or {})
    pkg_meta = edu_meta or ((version.get("meta") or {}).get("mcappx_pkg") or {})
    if pkg_meta.get("package"):
        lines.append(f'- :material-package-variant-closed: **安装包**：`{pkg_meta["package"]}`')
        add_src("安装包", "MCAPPX")
    if pkg_meta.get("min_os"):
        lines.append(f'- :material-microsoft-windows: **最低系统版本**：{pkg_meta["min_os"]}')
        add_src("最低系统版本", "MCAPPX")
    # 游戏发布时间（Minecraft Wiki）：与「版本库更新时间」区分开——前者是游戏本身的发布日，
    # 后者是各上游来源站标注的日期。星露谷没有 MC Wiki 数据，不显示。
    wiki_date = "" if latest.get("name") else _wiki_date(version)
    if publication is not None:
        published = publication.get('date') or '日期未核实'
        lines.append(f'- :material-calendar-star: **游戏发布时间**：{published}')
        if publication.get('date'):
            add_src('游戏发布时间', 'Mojang 发布清单' if publication.get('source', '').startswith('mojang.') else 'Minecraft Wiki')
    elif wiki_date:
        lines.append(f"- :material-calendar-star: **游戏发布时间**：{wiki_date}")
        add_src("游戏发布时间", "Minecraft Wiki")
    else:
        gdate, gsrc, ghit = _game_wiki_date(version)
        if gdate:
            extra = f" · 对应官方版本 {ghit}" if ghit and ghit != (version.get("v") or "") else ""
            lines.append(f"- :material-calendar-star: **游戏发布时间**：{gdate}{extra}")
            add_src("游戏发布时间", gsrc)
    if released:
        # 所有来源都没标注日期时不写这一行：以前写「—」会被当成「站点没更新」的 bug
        # （用户 2026-10-28 拿 26.60 的卡片问「已经更新且有了发布时间，为什么是一条杠」）。
        lines.append(f'- :material-update: **版本库更新时间**：{released}')
        # 老数据（加 fsrc 之前的同步结果）没记来源：照实写取值规则，不编一个来源站
        add_src("版本库更新时间", rel_src or "未记录来源（取各来源中最新发布日期）")
    if offers:
        size_text, size_src = _size_text(version, offers, device, with_src=True)
        lines.append(f'- :material-weight: **文件大小**：{size_text}')
        add_src("文件大小", size_src)
    # 没有任何下载条目（「暂无安装包」占位）时不写「文件大小：—」，标题已写明占位状态
    arches = sorted({o.get("arch") for o in offers if o.get("arch")})
    if arches:
        lines.append("- :material-memory: **架构**：" + " / ".join(arch_label(a) for a in arches))
    src_names = [SOURCE_LABEL.get(s, s) for s in (version.get("sources") or [])]
    if offers:
        # Count displayed entries; source-file metadata still uses raw offers.
        if version.get('version_id'):
            shown=version['presentation']['entries']
            src_names={row['source_id']for row in shown}
        else:
            from .mcappx_entry import present_offers
            shown = present_offers(version)
            src_names = {o.get('source') or 'other' for o in shown}
        lines.append(f'- :material-cloud-download-outline: **下载链接**：{len(shown)} 条 · {len(src_names)} 个来源')

    logs = []
    wiki_url, wiki_label = _wiki_link(version)
    if wiki_url:
        logs.append(f"[{wiki_label}]({wiki_url})")
    official = _official_url(version)
    if official:
        logs.append(f"[官方更新日志]({official})")
    if logs:
        lines.append("- :material-history: **更新日志**：" + " · ".join(logs))

    detail_url, detail_label = _detail_link(version)
    if detail_url and not (version.get("meta") or {}).get("wiki_only"):
        if version.get('version_id'):
            from .catalog.render import render_link
            detail_reference=render_link(version['catalog_detail_reference'],detail_label)
        else:
            detail_reference=f'[{detail_label}]({detail_url})'
        lines.append(f'- :material-file-document-outline: **文件详情**：抓取自 '
                     +detail_reference)
        add_src("文件详情", detail_label)

    checks, more = _checksums(offers)
    if checks:
        parts = "；".join(f"{kind} `{value}`" for kind, value, _src in checks)
        if more:
            parts += f"（另有 {more} 项）"
        lines.append(f"- :material-shield-check-outline: **校验**：{parts}")
        for kind, _value, src in checks:
            add_src(f"校验（{kind}）", src)

    if siblings:
        codes = "、".join(f"`{s}`" for s in siblings)
        lines.append(f"- **同批构建**：{codes}")

    dir_notes = sorted({o.get("note") for o in offers
                        if o.get("kind") == "directory" and o.get("note")})
    if dir_notes:
        # 2026-10-29 用户要求：不再写出具体版本范围（0.6.0–0.6.1 这类），
        # 统一只说「含整分支目录分享」。目录分享本来就补挂到覆盖的每个版本卡上，
        # 分支范围由页面自身的版本列表体现，卡片里再重复一遍只是噪声。
        lines.append("- 含**整分支目录**分享（非单文件），请以目录内实际内容为准。")

    # 末尾一行统一声明来源（2026-11-01）：按来源分组，来源内按字段出现顺序排列。
    if src_map:
        order, groups = [], {}
        for field, src in src_map:
            if src not in groups:
                groups[src] = []
                order.append(src)
            if field not in groups[src]:
                groups[src].append(field)
        def _fields(src):
            """同一来源的多个校验合并成「校验（MD5 / SHA256）」，其余字段保持出现顺序。"""
            out, kinds, placed = [], [], False
            for field in groups[src]:
                if field.startswith("校验（"):
                    kinds.append(field[len("校验（"):-1])
                    if not placed:
                        out.append(None)   # 占位，稍后填合并结果
                        placed = True
                    continue
                out.append(field)
            if kinds:
                merged = f"校验（{' / '.join(kinds)}）"
                if None in out:
                    out[out.index(None)] = merged
                else:
                    out.append(merged)
            return out

        parts = "；".join(f"{src} — {'、'.join(_fields(src))}" for src in order)
        lines.append(f"- :material-database-eye-outline: **数据来源**：{parts}")

    from .source_fields import file_metadata
    extra=file_metadata(version)
    if extra:lines.append(extra)
    return "\n".join(lines)


def fileinfo_note():
    """已停用：文件信息各字段的口径统一放在《用前必读 · 文件信息口径》。"""
    return ""


def _netdisk_view(netdisks, source=""):
    """网盘 → 变体 → 按钮；同一网盘有多个变体时变体进二级 tab。

    网盘页签前挂该网盘自己的 favicon（用户 2026-10-29 要求「哪个网盘就给那个网盘的 logo」），
    图标文件由 scripts/fetch_logos.py 从上游抓取后本地化。
    """
    pairs = []
    for netdisk, variants in netdisks.items():
        label = logos.netdisk_logo(source, netdisk) + netdisk
        if len(variants) > 1:
            default = "分享页" if source == "mcdwei" and netdisk == "移动云盘" else "默认"
            pairs.append((label, tabs([(var or default, render_urls(urls))
                                       for var, urls in variants.items()])))
        else:
            _var, urls = next(iter(variants.items()))
            pairs.append((label, render_urls(urls)))
    return tabs(pairs, collapse=True)


def _flatten(variants, arch=None):
    """变体 → 架构 → 链接，压平成 变体 → 链接；给 arch 时只留该架构。"""
    out = OrderedDict()
    for variant, archs in variants.items():
        urls = []
        for a, lst in archs.items():
            if arch is None or a == arch:
                urls.extend(lst)
        if urls:
            out[variant] = urls
    return out


def _download_source(src, netdisks):
    arches = sorted({a for nd in netdisks.values() for var in nd.values() for a in var if a})
    if len(arches) > 1:
        arch_pairs = []
        for arch in arches:
            sub = OrderedDict((nd, _flatten(var, arch)) for nd, var in netdisks.items())
            sub = OrderedDict((nd, var) for nd, var in sub.items() if var)
            if sub:
                arch_pairs.append((ARCH_LABEL.get(arch, arch), _netdisk_view(sub, src)))
        generic = OrderedDict((nd, _flatten(var, "")) for nd, var in netdisks.items())
        generic = OrderedDict((nd, var) for nd, var in generic.items() if var)
        if generic:
            arch_pairs.append(("通用", _netdisk_view(generic, src)))
        return tabs(arch_pairs, collapse=True)
    sub = OrderedDict((nd, _flatten(var)) for nd, var in netdisks.items())
    sub = OrderedDict((nd, var) for nd, var in sub.items() if var)
    return _netdisk_view(sub, src)


def download_area(version, include_metadata=False):
    """下载区：来源站 →（多架构时）架构 → 网盘 →（多变体时）变体 → 按钮。"""
    if version.get('version_id'):
        from .catalog.render import render_downloads
        body=render_downloads(version)
        if include_metadata:
            from .mcdwei import metadata_notes
            body+='\n\n'+metadata_notes(version)
        return body
    groups = source_groups(version)
    from .mcapks_directories import render_directories
    mcapks_directories = render_directories(version)
    if mcapks_directories:
        groups.setdefault('mcapks', OrderedDict())
    if not groups:
        body = "_暂无可用下载链接。_\n"
        if include_metadata:
            from .mcdwei import metadata_notes
            body += "\n" + metadata_notes(version)
        return body

    source_pairs = []
    for src, netdisks in groups.items():
        if src == 'wolfe':
            from .wolfe_mirror import render
            source_pairs.append(('Wolfe', render(version)))
            continue
        content = _download_source(src, netdisks) if netdisks else ''
        if src == 'mcapks' and mcapks_directories:
            content = (tabs([('此版本下载', content), ('全版本目录', mcapks_directories)])
                       if content else mcapks_directories)
        # A Wiki release may contain distinct source package revisions. Keep
        # those raw identities selectable beneath their real source label.
        members = (version.get('meta') or {}).get('release_members') or []
        member_pairs = []
        for member in members:
            own_groups = source_groups(member)
            own_disks = own_groups.get(src)
            own_dirs = render_directories(member) if src == 'mcapks' else ''
            if not own_disks and not own_dirs:
                continue
            own = _download_source(src, own_disks) if own_disks else ''
            if own_dirs:
                own = (tabs([('此版本下载', own), ('全版本目录', own_dirs)])
                       if own else own_dirs)
            member_pairs.append((member['v'], own))
        if len(member_pairs) > 1:
            content = tabs(member_pairs)
        if src == 'mcapks':
            from .mcapks_details import render_source_details
            source_details = render_source_details(version)
            if source_details:
                content += '\n\n' + source_details
        if src == 'mcdwei':
            from .mcdwei_downloads import archive_note
            note = archive_note(version)
            if note:
                content = note + '\n\n' + content
        if src == 'spectro':
            policies = [o for o in version.get('offers', []) if o.get('source') == 'spectro' and o.get('frontend_policy')]
            if policies:
                content = ('**上游前端策略与分享权限**：星月原站 OneDrive 入口设有捐赠提示；'
                           '此处保留其原始清单中的分享目录地址，不代表匿名公开下载。'
                           '目标目录可能要求 Microsoft 登录或授权，实际权限以上游为准，不绕过认证。\n\n' + content)
        source_pairs.append((logos.source_logo(src) + SOURCE_LABEL.get(src, src), content))
    # 来源是溯源标识：只有一个来源时也必须保留。
    body = tabs(source_pairs)
    if include_metadata:
        from .mcdwei import metadata_notes
        body += "\n\n" + metadata_notes(version)
    return body


def wiki_only_note(version):
    """「Wiki 有词条、公开渠道无包」版本的说明高亮框。

    措辞按用户 2026-10-27 给的书面表达：一句话讲清「Wiki 有记录 + 公开渠道暂未收录 +
    以后渠道更新会同步」，中间带该版本自己的 Wiki 链接。不要点名具体上游来源。
    """
    url, _label = _wiki_link(version)
    ver = version["v"]
    link = f"[{ver}]({url})" if url else ver
    if (version.get("meta") or {}).get("latest", {}).get("scope") == "platform_exact":
        return f'**本站暂未收录此平台此版本的安装包。** 已发布信息见{link}；不会以旧包代替。'
    if (version.get("meta") or {}).get("mcappx_lost"):
        # 上游（MCAPPX 档案表）把该版本标成 ArchivalStatus 0「已丢失」：
        # 曾公开发布，但当前没有任何公开可下载的安装包。
        text = (f"{link} 已被上游归档站标记为「已丢失」——该版本曾经公开发布，"
                "但当前已知公开渠道都没有可下载的安装包，因此本站不提供下载入口；"
                "若此后渠道更新或重新归档，本版本库也将同步更新。")
    elif (version.get("meta") or {}).get("mcappx_unconfirmed"):
        text = (f"{link} 被上游归档站标注为「未发布 / 待证实」——无法确认该版本曾公开发布，"
                "当前也没有公开可下载的安装包，因此本站不提供下载入口；"
                "若此后有确切记录或渠道更新，本版本库也将同步更新。")
    else:
        text = (f"该版本在 Minecraft Wiki 的版本记录中存在（详见{link}），"
                "但目前已知公开渠道暂未收录和提供此版本的安装包，"
                "若此后渠道更新，本版本库也将同步更新。")
    return "\n".join(['!!! warning "目前公开渠道暂未收录此版本的安装包"', "",
                      f"    {text}"])


def _version_title(version):
    """版本卡的标题行（渠道 / 合并构建 / 平台版本别名 / 体积 / 占位标记）。"""
    offers = version.get("offers") or []
    channel = version.get("channel") or ""
    if version.get('device') == 'java':
        from .java_versions import is_special
        if is_special(version):
            channel = 'special'
    title = f'{(version.get("meta") or {}).get("display_name") or version["v"]} · {CHANNEL_LABEL.get(channel, channel or "版本")}'
    merged = ((version.get("meta") or {}).get("merged_builds") or [])
    if merged:                      # 平台版本条目带上构建号，搜 26.52.3 也能命中
        title += "（构建 " + "、".join(merged) + "）"
    aliases = ((version.get("meta") or {}).get("aliases") or [])
    if aliases:                     # 构建号条目带上平台版本名，搜 26.60 也能命中
        title += "（平台版本 " + "、".join(aliases) + "）"
    if (version.get("meta") or {}).get("wiki_only"):
        title += " · 暂无安装包"
    size_hint = _size_text(version, offers, version.get("device"))
    if size_hint and size_hint != "—":
        title += f" · {size_hint}"
    return title


def _catalog_filter_attributes(version):
    from .version_filters import publication_info
    info = publication_info(version)
    channel = version.get('channel') or 'unknown'
    if version.get('device') == 'java':
        from .java_versions import is_special
        if is_special(version):
            channel = 'special'
    fields = {'data-filter-version': (version.get('meta') or {}).get('display_name') or version['v'],
              'data-filter-date': info.get('date') or '',
              'data-filter-channel': channel,
              'data-filter-date-source': info.get('source') or 'unknown'}
    return ' '.join(key + '=\"' + html_escape(str(value), quote=True) + '\"' for key, value in fields.items())


def version_summary(version, href, siblings=None, filterable=False):
    """大版本页里的「小版本」条目：标题 + 文件详情高亮框 + 撑满宽的「查看下载页」按钮。

    2026-10-31 用户二轮定稿：文件详情要装进 `!!! info` 高亮框（**不折叠**，框外是
    二级标题和整行按钮）。首轮 «不要折叠高亮框» 指的是别用 `???+` 把整段收起来，
    不是不要高亮框——所以这里用非折叠的 admonition，正文仍在框内正常展开。

    口径确认（2026-11-01）：主站就是这个平铺形态，用户当晚说的「折叠页面没了」指的是
    `/new` 预览（Zensical 不跑 hooks，侧边栏丢了大版本子树），不是这一层，别再改回折叠卡。
    """
    offers = version.get("offers") or []
    wiki_only = bool((version.get("meta") or {}).get("wiki_only"))
    # admonition 正文必须整体缩进 4 格；空行留空（带空格的空行会提前结束块）。
    from .version_filters import publication_info
    publication = publication_info(version) if filterable else None
    info_lines = fileinfo(version, offers, siblings, publication=publication).splitlines()
    info_block = "\n".join(("    " + ln) if ln.strip() else "" for ln in info_lines).rstrip()
    from .version_images import render_version_images
    wiki_url, _label = _wiki_link(version)
    image_block = render_version_images(version, wiki_url)
    lines = [
        f"## {_version_title(version)}" + (' { .ore-filter-heading ' + _catalog_filter_attributes(version) + ' }' if filterable else ''),
        "",
        image_block,
        "",
        '!!! info "文件详情"',
        "",
        info_block,
        "",
    ]
    if wiki_only:
        lines.append("_该版本暂无公开安装包，仅留条目备查。_" if not href else wiki_only_note(version))
    elif href:
        if version.get('version_id'):shown=version['presentation']['entries']
        else:
            from .mcappx_entry import present_offers
            shown = present_offers(version)
        lines.append(f"[查看下载页 · {len(shown)} 条链接 :material-download:]({href})"
                     "{ .md-button .button-wide }")
    return "\n".join(line for line in lines if line is not None)


def version_card(version, open_=True, siblings=None):
    """一个版本 = 一张卡片：文件信息卡 + 下载层级。"""
    offers = version.get("offers") or []
    channel = version.get("channel") or ""
    wiki_only = bool((version.get("meta") or {}).get("wiki_only"))
    title = _version_title(version)

    if wiki_only:
        body = fileinfo(version, offers, siblings) + "\n\n" + wiki_only_note(version)
    else:
        body = fileinfo(version, offers, siblings) + "\n\n" + download_area(version)
    return details(title, body, CHANNEL_ADMONITION.get(channel, "info"), open_)
