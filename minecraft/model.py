"""数据层：读 catalog / 平台 JSON，给出排序、分组与来源拆解。

这里只做「数据 → 结构」的转换，不产生任何 Markdown。
"""

import json
import re
import urllib.parse
from collections import OrderedDict

from .config import (ARCH_LABEL, BEDROCK_DEVICES, DATA, EDU_DEVICES, PROVIDER_PREFIX,
                     SOURCE_ORDER)


# ---------------------------------------------------------------- 基础格式化
def esc(text):
    """表格单元格转义：竖线会切断 Markdown 表格。"""
    return str(text).replace("|", "\\|")


def fmt_size(num):
    if not num:
        return ""
    units = ["B", "KB", "MB", "GB"]
    i, x = 0, float(num)
    while x >= 1024 and i < len(units) - 1:
        x /= 1024
        i += 1
    return (f"{x:.1f}" if x < 10 and i else f"{round(x)}") + " " + units[i]


def version_tuple(vstr):
    """版本号 → 数字元组（取前 4 段），用于排序与比较。"""
    return [int(n) for n in re.findall(r"\d+", str(vstr))[:4]]


# ---------------------------------------------------------------- 大版本
def major_of(version):
    """版本号 → 大版本。

    - 远古版本：`c0.30_01c`、`a1.2.6`、`b1.7.3`、`rd-132211`、`inf-20100618`
    - 快照：周更快照号 `26w14a`、`24w14a`（这是玩家找快照的入口，不能混进「其他」）
    - 26.*：基岩版 2026 起的两段编号整代合并成 `26.x`
    - 其余保持 `主.次`（1.21）

    注意同步脚本 sync.py 里也有同名函数，改规则要两边一起改。
    """
    v = str(version)
    if re.match(r"^(?:[abc]\d|rd-|inf-|pre-?classic)", v, re.I):
        return "远古版本"
    ms = re.match(r"^(\d{2})w\d{2}[a-z]$", v, re.I)
    if ms:
        # 周更快照按年份分页：436 条挤一页会是 1.9MB 的巨型页面
        return f"快照 · 20{ms.group(1)}"
    m = re.match(r"^(\d+)\.(\d+)", v)
    if not m:
        # 愚人节/彩蛋版本：25w14craftmine、24w14potato、3D Shareware v1.34、1.RV-Pre1 …
        return "特殊版本"
    if m.group(1) == "26":
        return "26.x"
    return f"{m.group(1)}.{m.group(2)}"


def major_for(dev, version):
    """星露谷的版本号不是小数（1.34 > 1.331 > 1.321），整代只归 1.x。"""
    if dev == "stardew":return "1.x"
    if dev != "java":
        early=re.match(r'^a(0\.\d+)',str(version))
        if early:return early[1]
    return major_of(version)


def major_slug(major):
    """大版本 → URL 片段（1.21 → 1-21，26.x → 26-x）。"""
    if major == "远古版本":
        return "legacy"
    if major.startswith("快照"):
        year = re.sub(r"\D", "", str(major))
        return f"snapshots-{year}" if year else "snapshots"
    if major == "特殊版本":
        return "special"
    s = str(major).replace(".", "-").replace(" ", "-")
    s = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]", "", s)
    return s or "other"


def version_slug(vstr):
    """版本号 → 单版本页文件名（1.21.131.1 → 1-21-131-1，26w14a → 26w14a）。"""
    s = str(vstr).strip().lower()
    s = s.replace(".", "-").replace("_", "-").replace(" ", "-")
    s = re.sub(r"[^0-9a-z\-+]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "version"


def group_majors(dev, versions):
    """版本列表 → 有序 {大版本: [版本]}（新 → 旧）。"""
    buckets = OrderedDict()
    for v in versions:
        if dev == 'java':
            from .java_versions import display_major
            major = display_major(v)
        else:
            major = major_for(dev, v['v'])
        buckets.setdefault(major, []).append(v)

    def key(major):
        return [int(n) for n in re.findall(r"\d+", major)[:3]] or [0]

    order = sorted(buckets, key=key, reverse=True)
    # 快照 / 远古 / 特殊 / 其他 统一排到最后（内部仍按版本号倒序）
    order.sort(key=lambda m: m.startswith(("快照", "远古", "特殊", "其他")))
    return OrderedDict((m, buckets[m]) for m in order)


# ------------------------------------------------- 年代分组（26.X / 1.2X.X / 1.1X.X / 1.X.X）
# 参考站的归类法：按版本号第二段的首位分箱，1.20–1.29 归 1.2X.X，1.10–1.19 归 1.1X.X，
# 1.0–1.9 归 1.X.X；基岩版 2026 起的两段编号（26.x）单独一箱，0.x 归 0.X.X。
# 快照 / 远古 / 特殊 各自成箱，排在数字分组之后。

GROUP_ORDER = ("26.X", "1.2X.X", "1.1X.X", "1.X.X", "0.X.X", "2.X.X",
               "快照", "特殊版本", "远古版本", "其他")


def major_group(major):
    """大版本 → 年代分组标签。"""
    s = str(major)
    if s.startswith("快照"):
        return "快照"
    if s in ("远古版本", "特殊版本", "其他"):
        return s
    mx = re.match(r"^(\d+)\.x$", s)          # 基岩版 26 起的整代写法（26.x）、星露谷 1.x
    if mx:
        a = int(mx.group(1))
        return "26.X" if a == 26 else f"{a}.X.X"
    m = re.match(r"^(\d+)\.(\d+)$", s)
    if not m:
        return "其他"
    a, b = int(m.group(1)), int(m.group(2))
    if a == 26:
        return "26.X"
    if a == 0:
        return "0.X.X"
    if a == 1:
        if b >= 20:
            return "1.2X.X"
        if b >= 10:
            return "1.1X.X"
        return "1.X.X"
    return f"{a}.X.X"


def group_slug(group):
    """分组 → URL 片段（1.2X.X → v1-2x），避免和大版本页（1-21）撞名。"""
    return {
        "26.X": "v26-x", "1.2X.X": "v1-2x", "1.1X.X": "v1-1x", "1.X.X": "v1-x",
        "0.X.X": "v0-x", "2.X.X": "v2-x",
        "快照": "snapshots", "特殊版本": "special", "远古版本": "legacy", "其他": "others",
    }.get(group) or major_slug(group)


def ordered_majors(dev, versions):
    """版本列表 → 有序大版本名（与页面生成同一个排序）。"""
    return list(group_majors(dev, versions).keys())


def grouped_majors(dev, majors):
    """有序 {分组: [大版本, ...]}：分组按年代新 → 旧，组内保持传入顺序（也是新 → 旧）。"""
    buckets = OrderedDict()
    for major in majors:
        buckets.setdefault(major_group(major), []).append(major)
    order = [g for g in GROUP_ORDER if g in buckets]
    order += [g for g in buckets if g not in order]
    return OrderedDict((g, buckets[g]) for g in order)


# ---------------------------------------------------------------- 排序
def page_sorted(dev, versions):
    """页面里的版本顺序。

    - 星露谷：按上游数组下标（0 = 最新；1.00 在最后），点号不是小数，不能按数字排。
    - 基岩版：按版本号倒序（26.x 起单调递增），日期只做同位 tiebreak——
      各来源给的 released 互相冲突，按日期会把 26.52.3 夹进 26.60.x 中间。
    - Java：按发布日期倒序（`26w14a` 这类快照号不能按数字排）。
    """
    if dev == "stardew":
        return sorted(versions, key=lambda v: int((v.get("meta") or {}).get("idx", 0)))
    if dev in BEDROCK_DEVICES or dev in EDU_DEVICES:
        return sorted(versions, key=lambda v: (version_tuple(v["v"]), v.get("released") or ""),
                      reverse=True)
    return sorted(versions, key=lambda v: (v.get("released") or "", version_tuple(v["v"])),
                  reverse=True)


def newest(versions, release=True, by_idx=False, dev=None):
    """本站最近收录；Minecraft 平台「最新已发布」请传 dev。

    无 dev 保持包库回退语义；不把 unknown/old 当测试渠道。
    """
    if dev and __import__('os').environ.get('MINECRAFT_CATALOG'):
        from copy import deepcopy
        return deepcopy(loads('latest-projections.json')[dev]['release' if release else 'development'])
    if dev in ("java", "android", "ios", "windows"):
        from .latest import select_published
        return select_published(versions, dev, release, loads("latest_releases.json"))
    if dev in EDU_DEVICES:
        from copy import deepcopy
        item = newest(versions, release, by_idx)
        if item:
            item = deepcopy(item)
            item.setdefault("meta", {})["latest"] = {"scope": "collected"}
        return item
    pool = [v for v in versions if v.get("channel") in
            (("release",) if release else ("beta", "preview", "snapshot"))]
    pool = [v for v in pool if not (v.get("meta") or {}).get("wiki_only")]
    if not pool:
        return None
    if by_idx:
        return min(pool, key=lambda v: int((v.get("meta") or {}).get("idx", 0)))
    if all(v.get("device") == "java" for v in pool):
        return max(pool, key=lambda v: (v.get("released") or "", version_tuple(v["v"])))
    return max(pool, key=lambda v: (version_tuple(v["v"]), v.get("released") or ""))


# ---------------------------------------------------------------- 来源拆解
def strip_prefix(provider):
    """去掉 `MCARC · ` / `小布 · ` 这类来源前缀。"""
    prov = (provider or "").strip()
    for pre in PROVIDER_PREFIX:
        if prov.startswith(pre):
            return prov[len(pre):].strip()
    return prov


def split_provider(source, offer):
    """offer.provider → (网盘名, 变体名)。

    `123云盘(原OneDrive_365)` → (`123云盘`, `原OneDrive_365`)
    `小布 · 123云盘直链 · 原版 (APKS)` → (`123云盘`, `原版 (APKS)`)
    Mojang / BMCLAPI / FastMirror 一律归到「直链」。
    """
    prov = strip_prefix(offer.get("provider"))
    note = (offer.get("note") or "").strip()
    if source == "mcdwei":
        from .mcdwei_downloads import archive_item
        item = archive_item(offer)
        if item:
            return "移动云盘", "存档分享页" if item.get("type") == "mcpe-archive" else "解析页"
    if source == "mojang":
        return "官方直链", prov or "文件"
    if source in ("bmclapi", "fastmirror"):
        return "镜像直链", prov or "文件"

    variant = ""
    m = re.match(r"^(.*?)\((原[^)]*)\)\s*$", prov)
    if m:
        prov, variant = m.group(1).strip(), m.group(2).strip()
    if " · " in prov:
        head, tail = prov.split(" · ", 1)
        prov, variant = head.strip(), (variant or tail.strip())
    if prov.endswith("直链") and len(prov) > 2:
        prov = prov[:-2]
    if not variant:
        ch = re.search(r"(通道\s*\d+|线路\s*\d+)", note)
        if ch:
            variant = ch.group(1)
    if re.match(r"^(通道|线路)\s*\d+$", variant or ""):
        variant = ""      # 同一网盘的多条线路：渲染成多个按钮，不占 tab
    return prov or "下载", variant


def source_groups(version):
    """offers → 来源 → 网盘 → 变体 → 架构 → [(label, url, kind)]。"""
    from .mcappx_entry import present_offers
    groups = OrderedDict()
    for offer in present_offers(version):
        url = offer.get("url")
        if not url:
            continue
        src = offer.get("source") or "other"
        netdisk, variant = split_provider(src, offer)
        arch = offer.get("arch") or ""
        bucket = (groups.setdefault(src, OrderedDict())
                  .setdefault(netdisk, OrderedDict())
                  .setdefault(variant, OrderedDict())
                  .setdefault(arch, []))
        if all(u != url for _l, u, _k in bucket):
            from .download_labels import offer_caption
            label = offer_caption(version, offer)
            bucket.append((label, url, offer.get("kind") or ""))
    ordered = OrderedDict()
    for src in SOURCE_ORDER + [s for s in groups if s not in SOURCE_ORDER]:
        if src in groups:
            ordered[src] = groups[src]
    return ordered


def sibling_versions(version, pool, dev):
    """同为一次发布的构建号版本（1.4.0 ↔ 1.4.0.5、26.52 ↔ 26.52.3）；Java 不适用。"""
    if dev == "java":
        return []
    name = version.get("v") or ""
    if len(re.split(r"[.\-]", name)) >= 4:      # 本身就是构建号
        return []
    evidence = (version.get("meta") or {}).get("latest") or {}
    # 前缀不能证明同批发布；仅最新卡的精确平台证据可提供关系。
    if evidence.get("scope") != "platform_exact":
        return []
    keys = set(evidence.get("keys") or [])
    sibs = sorted({x["v"] for x in pool if x["v"] in keys and x["v"] != name
                   and x.get("device") == dev
                   and x.get("channel") == version.get("channel")},
                  key=lambda s: [int(t) for t in re.findall(r"\d+", s)][:5])
    return sibs[:6]


# ---------------------------------------------------------------- 装载
def record_only_versions(dev, versions, data=None):
    """iOS：「基岩版版本记录」里有发布日、但全站没有任何来源的正式版 → 占位条目。

    iOS 的版本号就是发布名（没有 Android/Windows 那种构建号后缀），所以版本记录命中
    即可断言该版本存在。最新一版（如 26.60）上游归档站还没收录 IPA，页面上就按
    「目前公开渠道暂未收录此版本的安装包」列出来，而不是整条缺席。
    """
    if dev != "ios":
        return []
    p = (DATA if data is None else data) / "wiki_record_dates.json"
    if not p.exists():
        return []
    try:
        rec = (json.loads(p.read_text(encoding="utf-8")) or {}).get("dates") or {}
    except (OSError, ValueError):
        return []
    known = {v.get("v") for v in versions}
    out = []
    for ver, item in rec.items():
        if not isinstance(item, dict) or not item.get("ios"):
            continue
        if ver in known or any(k.startswith(ver + ".") for k in known):
            continue
        out.append({
            "v": ver,
            "device": dev,
            "channel": "release",
            "channels": ["release"],
            "released": item["ios"],
            "notes": "",
            "meta": {"wiki_only": True,
                     "wiki_page": "https://zh.minecraft.wiki/w/" + urllib.parse.quote("基岩版" + ver)},
            "sources": [],
            "offers": [],
            "major": major_of(ver),
            "size": None,
            "offer_count": 0,
            "providers": [],
        })
    return out


def wiki_only_versions(dev, versions, data=None):
    """Wiki 有词条、但所有上游都没有安装包的测试版本 → 占位条目。

    用户 2026-10-27 要求：这类版本不能「因为没包就不显示」，要像其它版本一样
    逐条列出来，卡片里用高亮框写明本站未收录，并给中文 Wiki 链接（不编造下载链接）。
    只对基岩版（Android / Windows）生效：iOS 的版本号体系与基岩版构建号不同，
    拿构建号去套会造出并不存在的 iOS 版本。
    """
    if dev not in ("android", "windows"):
        return []
    try:
        builds = json.loads(((DATA if data is None else data) / "wiki_dev.json").read_text(encoding="utf-8")).get("builds") or {}
    except (OSError, ValueError):
        return []
    if not builds:
        return []
    known = {v.get("v") for v in versions}
    folded = {b for v in versions for b in ((v.get("meta") or {}).get("merged_builds") or [])}
    out = []
    for ver, info in builds.items():
        if ver in known or ver in folded:
            continue
        out.append({
            "v": ver,
            "device": dev,
            "channel": "beta",
            "channels": ["beta"],
            "released": "",
            "notes": "",
            "meta": {"wiki_only": True,
                     "wiki_parent": (info or {}).get("parent", ""),
                     # 占位条目一定要能点进 Wiki：直接带上开发版本页里给出的词条名，
                     # 不依赖 wiki_resolve 的缓存（缓存要等下一次同步才刷新）。
                     "wiki_page": ("https://zh.minecraft.wiki/w/" + urllib.parse.quote(
                         str((info or {}).get("page") or "").replace(" ", "_")))
                     if (info or {}).get("page") else ""},
            "sources": [],
            "offers": [],
            "major": major_of(ver),
            "size": None,
            "offer_count": 0,
            "providers": [],
        })
    return out


def spread_directories(dev, doc):
    """星月「整分支目录」分享 → 覆盖到的每个版本都要显示（用户 2026-10-27 要求）。

    sync 的 attach_spectro_dirs() 只把目录挂在该分支**最新精确版**上（一个 URL 只出现
    一次，省体积）；但目录里其实装着 1.1.0–1.1.7 全部安装包，只挂 1.1.7 会让其它版本
    看起来「没有源」。这里在渲染期把同一份目录分享挂到它 release 字段覆盖的每个版本，
    按 URL 去重，重复运行幂等（下一次 sync 之后这里就什么都不用做了）。
    """
    dirs = doc.get("directories") or []
    versions = doc.get("versions") or []
    if not dirs or not versions:
        return 0
    by_name = {v.get("v"): v for v in versions}
    added = 0
    for d in dirs:
        offers = d.get("offers") or []
        if not offers:
            continue
        covered = [re.sub(r"[（(][^）)]*[）)]", "", p).strip()
                   for p in re.split(r"[,，]", str(d.get("release") or ""))]
        covered = [p for p in dict.fromkeys(covered)
                   if re.fullmatch(r"\d+(?:\.\d+)+", p)]
        rel = d.get("releases") or []
        branch = str(d.get("branch") or "").strip()
        if len(rel) > 1:
            note = f"整分支目录 {rel[0]}–{rel[-1]}（非单文件）"
        elif rel:
            note = f"整分支目录 {rel[0]}（非单文件）"
        elif branch:
            note = f"整分支目录 {branch} 系列（非单文件）"
        else:
            note = "整分支目录（非单文件）"
        for name in covered:
            target = by_name.get(name)
            if not target:
                continue
            for o in offers:
                url = o.get("url")
                if not url:
                    continue
                if any((x.get("url") or "") == url for x in target.get("offers") or []):
                    continue
                oo = dict(o)
                variant = (o.get("note") or "").strip()
                if variant:
                    oo["provider"] = f'{o.get("provider") or "星月"} · {variant}'
                oo["note"] = note
                oo["kind"] = "site" if o.get("access")=="donation_required" else "directory"
                oo["scope"] = "directory"
                target.setdefault("offers", []).append(oo)
                if "spectro" not in (target.get("sources") or []):
                    target.setdefault("sources", []).append("spectro")
                added += 1
    return added


def load(dev,*,detached=True):
    """Read one sealed revision; source discovery belongs to catalog compilation."""
    import os
    from .catalog.store import CatalogStore
    root=__import__('pathlib').Path(os.environ.get('MINECRAFT_CATALOG') or DATA)
    if not (root/'manifest.json').is_file():
        raise ValueError('Sealed download catalog is required; raw-data fallback is forbidden')
    return CatalogStore(root).platform(dev,detached=detached)


def load_catalog():
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        return loads('catalog.json')
    return json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))


def loads(name):
    import os
    catalog=os.environ.get('MINECRAFT_CATALOG')
    if catalog:
        from .catalog.store import CatalogStore
        store=CatalogStore(catalog)
        if store.manifest['schema_version']==2:
            from .catalog.payload_views import concrete
            return concrete(store,name)
        return store.payload(name)
    path = DATA / name
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def update_links(dev):
    """大版本 → 中文 Wiki 的更新词条 / 玩法指南 / 基础发布版本链接。

    数据由 `scripts/wiki_update_links.py` 逐条用 API 验证页面存在后写成
    `data/wiki_update_links.json`（键是平台，因为教育版与基岩版的词条前缀不同）。
    没有验证到的大版本不在表里，页面就不显示——绝不自己拼链接。
    """
    doc = loads("wiki_update_links.json") or {}
    return (doc.get("devices") or {}).get(dev) or {}


def update_names(dev):
    """大版本 → 更新名（荒野更新、足迹与故事…）。

    数据由 `scripts/wiki_update_names.py` 从中文 Wiki 版本记录页提取，写在
    `data/update_names.json`：基岩版（android/ios/windows）用 bedrock 表，Java 用 java 表。
    没有名字的大版本不在表里，页面就不显示——绝不自己编。
    """
    doc = loads("update_names.json") or {}
    key = "bedrock" if dev in BEDROCK_DEVICES else "java"
    if dev == "stardew" or dev in EDU_DEVICES:
        return {}      # 教育版的更新名在「教育版X」词条里，与基岩版不是同一套，宁可留空
    return doc.get(key) or {}


def arch_label(arch):
    return ARCH_LABEL.get(arch, arch)
