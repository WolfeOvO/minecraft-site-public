#!/usr/bin/env python3
"""构建后处理：注入自定义脚本 + 给自定义 CSS/JS 加内容哈希。

取代原来的两个 MkDocs hook（hooks/inject_scripts.py 与 hooks/hash_assets.py）。
动机：Zensical 不支持 hooks（静默忽略），而这两个动作本质上都是「对 site/ 做后处理」，
搬到构建之后就能同时适配 mkdocs 与 zensical 两种构建器。

处理顺序与旧的 hook 链一致：
  1. 按页面内容注入 1px 图片（用 onerror/onload 动态 append <script>，绕 Cloudflare
     Rocket Loader —— 外链 <script src> 会被 RL 接管，实测「资源 200、代码不执行」）。
  2. 给 stylesheets/ 与 javascripts/ 里的 .css/.js 算 sha256 前 8 位另存副本，
     并改写 HTML 里的引用（CF 对未哈希的 .css 给 7 天 TTL、.js 给 4 小时，
     本账号 token 无 purge 权限）。注意：注入的 img 在步骤 1 里写的是未哈希路径，
     步骤 2 的字符串替换会一并改写成哈希后的路径，和旧 hook 的产物一致。

用法：
    python3 scripts/postbuild.py [site_dir]      # 默认 site
    python3 scripts/postbuild.py site --no-inject
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import os

ASSET_DIRS = ("stylesheets", "javascripts")

# 子路径部署前缀（deploy.sh 导出 SITE_BASE=/gamelib）：注入的 <script src> 与 1px img
# 都写成 /gamelib/javascripts/...，否则页面挂到子路径后全部 404。
PREFIX = (os.environ.get("SITE_BASE") or "").rstrip("/")
HASHED = re.compile(r"\.[0-9a-f]{8}\.")


TABSCROLL_SRC = PREFIX + "/javascripts/tabscroll.v4.js"
TABHYDRATE_SRC = PREFIX + "/javascripts/tabhydrate.v1.js"
DLCOUNT_SRC = PREFIX + "/javascripts/dlcount.v1.js"
# 动效层（阅读进度条 / 滚动揭示 / 涟漪 / 展开动画），全站每页都加载
UX_SRC = PREFIX + "/javascripts/ux.v1.js"
SEARCH_SRC = PREFIX + "/javascripts/search.v1.js"
# 游戏版本库独立音效层；不放进与储物间共用的 ux.v1.js。
SOUND_SRC = PREFIX + "/javascripts/sounds.v1.js"
DEVICE_SRC = PREFIX + "/javascripts/device.v1.js"

# 页面 → 游戏主题。data-game 写在 <body> 上，CSS（theme.v3.css 的
# 「游戏主题」段）据此整套换色；没匹配到游戏的公共页（首页、用前必读、
# 服务端核心、关于）保持站点原来的石板蓝灰。
GAME_BY_DEV = {
    "java": "minecraft",
    "android": "minecraft",
    "ios": "minecraft",
    "windows": "minecraft",
    "edu-uwp": "minecraft",
    "edu-win32": "minecraft",
    "stardew": "stardew",
    "terraria": "terraria",
    "rustedwarfare": "rustedwarfare",
}
_GAME_DIRS = ("minecraft", "stardew", "terraria", "rustedwarfare")


def game_of(rel: str) -> str:
    """按输出页面相对 site/ 的路径判定游戏；返回空串表示公共页。"""
    parts = rel.replace("\\", "/").lstrip("./").split("/")
    head = parts[0] if parts else ""
    if head in _GAME_DIRS:
        return head
    if head == "resources":          # 模组加载器（Fabric/Quilt/Forge…）属于 Minecraft
        return "minecraft"
    if head == "download" and len(parts) > 1:
        return GAME_BY_DEV.get(parts[1], "")
    return ""

DLOPTS_SRC = PREFIX + "/javascripts/dl-options.js"
EARLY_SRC = PREFIX + "/javascripts/early.v1.js"

# 极早期补丁（querySelector 的 label[for] 快路径）：必须早于 Material 的
# DOMContentLoaded 初始化，所以 head 里放一个极小 bootstrap；body 末尾另有一次
# 同文件加载作为 Rocket Loader 把 head 内联脚本接管时的兜底（两条路都幂等）。
_HEAD_BOOT = (
    '<script data-cfasync="false">(function(){if(window.__qsBoot)return;window.__qsBoot=1;'
    "var s=document.createElement('script');s.src='" + EARLY_SRC + "';"
    's.setAttribute("data-cfasync","false");document.head.appendChild(s);})()</script>'
)


def _boot(src: str, flag: str) -> str:
    return (
        "(function(){if(window." + flag + ")return;window." + flag + "=1;"
        'var s=document.createElement(&quot;script&quot;);s.src=&quot;' + src + '&quot;;'
        "s.setAttribute(&quot;data-cfasync&quot;,&quot;false&quot;);document.body.appendChild(s);})()"
    )


def _img(src: str, flag: str) -> str:
    # data URL 在 Chrome 里可能触发 load 而不是 error，两个都绑，谁先到算谁
    boot = _boot(src, flag)
    return (
        '<img src="data:image/gif;base64,R0lGOD" alt="" width="1" height="1" '
        'style="position:absolute;left:-9999px" '
        'onerror="' + boot + '" onload="' + boot + '">'
    )


_DETAILS_OPEN = re.compile(r"<details\b[^>]*>", re.I)
_DETAILS_CLOSE = re.compile(r"</details\s*>", re.I)
_DATA_TABS = re.compile(r'data-tabs="', re.I)


def defer_tabs(site: Path) -> tuple[int, int]:
    """把「收起状态的卡片」里的 data-tabs 改成 data-tabs-lazy，返回 (页数, 组数)。

    Material 的 tab 组件对每个 [data-tabs] 都挂观察器并强制布局，2500+ 组 / 18 万节点
    的页面上主线程会一直占满、load 事件永不触发（浏览器标签一直转圈）。改成 lazy 后
    Material 不初始化它们，展开时由 javascripts/tabhydrate.v1.js 补上同样的增强
    （指示条过渡 + 左右角标），视觉与交互不变。
    """
    pages = groups = 0
    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        if 'data-tabs="' not in text or "<details" not in text:
            continue
        events: list[tuple[int, int, bool]] = []
        for m in _DETAILS_OPEN.finditer(text):
            is_open = re.search(r"\bopen\b", m.group(0), re.I) is not None
            events.append((m.start(), 0, is_open))
        for m in _DETAILS_CLOSE.finditer(text):
            events.append((m.start(), 1, False))
        for m in _DATA_TABS.finditer(text):
            events.append((m.start(), 2, False))
        events.sort(key=lambda e: e[0])
        stack: list[bool] = []
        edits: list[int] = []
        for pos, kind, flag in events:
            if kind == 0:
                stack.append(flag)
            elif kind == 1:
                if stack:
                    stack.pop()
            elif stack and not all(stack):
                edits.append(pos)
        if not edits:
            continue
        for pos in reversed(edits):
            text = text[:pos] + 'data-tabs-lazy="' + text[pos + len('data-tabs="'):]
        page.write_text(text, encoding="utf-8")
        pages += 1
        groups += len(edits)
    return pages, groups


_CONFIG_JSON = re.compile(r'(<script\b[^>]*\bid=["\']__config["\'][^>]*>)(.*?)(</script\s*>)', re.I | re.S)


def configure_game_ui(text: str, game: str) -> str:
    """The shared MC/Stardew outline owns anchors, not the hidden native TOC.

    Disable only its native tracker BEFORE bundle initialization. Other games and
    all unrelated features remain untouched; repeat application is idempotent.
    """
    if game not in {"minecraft", "stardew"}:
        return text

    def replace_config(match: re.Match[str]) -> str:
        try:
            config = json.loads(match.group(2))
        except (ValueError, TypeError):
            return match.group(0)
        if not isinstance(config, dict) or not isinstance(config.get("features"), list):
            return match.group(0)
        features = config["features"]
        if "navigation.tracking" not in features:
            return match.group(0)
        config["features"] = [value for value in features if value != "navigation.tracking"]
        return match.group(1) + json.dumps(config, ensure_ascii=False) + match.group(3)

    return _CONFIG_JSON.sub(replace_config, text, count=1)


_CUSTOM_SEARCH_LOADER = re.compile(r'<img\b[^>]*\b__searchLoader\b[^>]*>', re.I)
_GAME_UX_LOADER = re.compile(r'<img\b[^>]*\b__uxLoader\b[^>]*>', re.I)
_GAME_BOOT_BLOCK = re.compile(r'<!-- game-ui-boot:start -->[\s\S]*?<!-- game-ui-boot:end -->')


def game_ui_boot(text: str, game: str, ux_src: str = UX_SRC) -> str:
    """Start game chrome in head; reveal only the completed UI, with fail-open."""
    if game not in {"minecraft", "stardew"}:
        return text
    text = _GAME_UX_LOADER.sub("", text)
    boot = (
        '<!-- game-ui-boot:start -->'
        '<style id="game-ui-first-paint">html[data-ore-boot="pending"] body{opacity:0!important;pointer-events:none!important}</style>'
        '<script id="game-ui-boot" data-cfasync="false">(function(){'
        'var root=document.documentElement;root.dataset.oreBoot="pending";'
        'window.__oreReveal=function(state){if(root.dataset.oreBoot!=="pending")return;'
        'root.dataset.oreBoot=state;clearTimeout(window.__oreBootTimer);};'
        'window.__oreBootTimer=setTimeout(function(){window.__oreReveal("fallback");},12000);'
        '})()</script>'
        '<script id="game-ui-script" data-cfasync="false" defer src="' + ux_src + '" '
        'onerror="window.__oreReveal&amp;&amp;window.__oreReveal(\'fallback\')"></script>'
        '<noscript><style>html[data-ore-boot="pending"] body{opacity:1!important;pointer-events:auto!important}</style></noscript>'
        '<!-- game-ui-boot:end -->'
    )
    if _GAME_BOOT_BLOCK.search(text):
        return _GAME_BOOT_BLOCK.sub(lambda match: boot, text, count=1)
    return text.replace('</head>', boot + '</head>', 1)


def inject(site: Path) -> int:
    """按页面内容注入脚本加载器、写游戏主题标记，返回处理的页面数。"""
    touched = 0
    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        original = text
        if 'data-renderer="standalone-ore"' in text:
            continue
        rel = page.relative_to(site).as_posix()
        head = ""
        body = ""
        if "tabbed-labels" in text:
            if "__qsBoot" not in text:
                head += _HEAD_BOOT
            if "__qsLoader" not in text:
                body += _img(EARLY_SRC, "__qsLoader")

        if "mc-button" in text and "__dlOptsLoader" not in text:
            body += _img(DLOPTS_SRC, "__dlOptsLoader")
        if "tabbed-labels" in text and "__tsLoader" not in text:
            body += _img(TABSCROLL_SRC, "__tsLoader")
        if "data-tabs-lazy" in text and "__thLoader" not in text:
            body += _img(TABHYDRATE_SRC, "__thLoader")
        if 'class="dlc"' in text and "__dlcLoader" not in text:
            body += _img(DLCOUNT_SRC, "__dlcLoader")

        if "data-device-panel" in text and "__deviceLoader" not in text:
            body += _img(DEVICE_SRC, "__deviceLoader")

        # Game chrome must start downloading in head, not after native first paint.
        if game_of(rel) in {"minecraft", "stardew"}:
            text = game_ui_boot(text, game_of(rel))
        elif "__uxLoader" not in text:
            body += _img(UX_SRC, "__uxLoader")
        # 官方搜索用于普通页面；MC/星露谷自定义版本库保留原有搜索。
        if game_of(rel) in {"minecraft", "stardew"}:
            if "__searchLoader" not in text:
                body += _img(SEARCH_SRC, "__searchLoader")
        else:
            text = _CUSTOM_SEARCH_LOADER.sub("", text)
        if "__soundLoader" not in text:
            body += _img(SOUND_SRC, "__soundLoader")

        # 游戏主题：<body data-game="minecraft|stardew|terraria|rustedwarfare">
        game = game_of(rel)
        body_tag = re.search(r"<body\b[^>]*>", text, re.I)
        if game and body_tag and not re.search(
            r"(?<![\w:-])data-game\s*=", body_tag.group(0), re.I
        ):
            start = body_tag.start() + len("<body")
            text = text[:start] + ' data-game="%s"' % game + text[start:]

        text = configure_game_ui(text, game_of(rel))
        if head:
            text = text.replace("</head>", head + "</head>", 1)
        if body:
            text = text.replace("</body>", body + "\n</body>", 1)
        if text == original:
            continue
        page.write_text(text, encoding="utf-8")
        touched += 1
    return touched


def hash_assets(site: Path) -> dict[str, str]:
    """给自定义资源加内容哈希并改写 HTML 引用，返回 {旧引用: 新引用}。"""
    renames: dict[str, str] = {}
    for sub in ASSET_DIRS:
        folder = site / sub
        if not folder.is_dir():
            continue
        for asset in sorted(folder.iterdir()):
            if not asset.is_file() or asset.suffix.lower() not in (".css", ".js"):
                continue
            if HASHED.search(asset.name):  # 已经哈希过，别叠加
                continue
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()[:8]
            target = asset.with_name(f"{asset.stem}.{digest}{asset.suffix}")
            if not target.exists():
                target.write_bytes(asset.read_bytes())
            renames[f"/{sub}/{asset.name}"] = f"/{sub}/{target.name}"
            renames[asset.name] = target.name

    if not renames:
        return renames

    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        updated = text
        for old, new in renames.items():
            updated = updated.replace(old, new)
        if updated != text:
            page.write_text(updated, encoding="utf-8")
    return renames


# 上游 CDN 的防盗链策略是两套逻辑，别混为一谈（2026-10-29 实测）：
#   dl.mcappx.com —— 只挡「外来 Referer」：带本站 Referer → 301 回 www.mcappx.com，
#                    空 Referer → 放行（首次过一下 CF 托管校验，拿到 cf_clearance 后直下）。
#                    浏览器侧唯一的办法就是让链接不发 Referer，所以下面加 referrerpolicy。
#   小布 123 云盘直链（*.cdn.123clouddisk.cn）—— 相反：Referer 白名单强制，缺 Referer
#                    直接 403 {"code":1032}，只有 https://mcdl.xbu.hk/ 放行且浏览器无法
#                    伪造跨域 Referer。给这类链接加 noreferrer 毫无用处，别加。
NOREFER_HOSTS = ("mcappx.com",)
_ANCHOR = re.compile(r"<a\b[^>]*>", re.I)
_AHREF = re.compile(r'href\s*=\s*"https?://([^/"]+)', re.I)


_VERSION_PAGE = re.compile(r"^download/[^/]+/(?!groups/)[^/]+/[^/]+/?$")


def _is_leaf_version_page(location: str) -> bool:
    """Zensical 侧判定单版本页：按路径段数算，忽略 #锚点。

    Zensical 的 location 是目录式（`download/android/0-1/0-1-0/` + `#_1`），
    和 Material 的 `_VERSION_PAGE` 正则不兼容：后者被锚点后缀一挂就永远匹配不到，
    于是单版本页一条不裁（实测 34,657 条里 30,838 条是叶子）。
    `download/<dev>/<slug>/<version>/` = 4 段；`download/<dev>/<slug>/`（大版本页）
    和 `download/<dev>/groups/<g>/`（分组页）都不算。
    """
    path = str(location or "").split("#", 1)[0].rstrip("/")
    parts = path.split("/")
    return len(parts) == 4 and parts[0] == "download" and parts[2] != "groups"


def trim_search(site: Path) -> tuple[int, int]:
    """把单版本页从搜索索引里去掉，返回 (原文档数, 保留数)。

    单版本页是叶子（3,214 个，每个还有若干标题锚点），内容与大版本页重复，却把
    search_index.json 从 ~7MB 顶到 13MB —— 而 Material 每次打开页面都会拉这份索引。
    版本号仍能在所属大版本页里搜到（那页列了全部版本的文件信息）。

    两种构建器的产物格式不同，判定规则也分开：
      - MkDocs Material：`search/search_index.json`，顶层 `docs[]`，用 `_VERSION_PAGE`
        （**保持原样，不动生产口径**——改成路径段规则会一次性删掉 2.7 万条，
        生产搜索行为变化太大，要改单独评估）。
      - Zensical（≥0.0.73）：`search.json`，顶层 `{config, items[]}`，用
        `_is_leaf_version_page()`，因为它的 location 带目录斜杠和 #锚点。
    """
    plans = (
        ("search" / Path("search_index.json"), "docs",
         lambda loc: bool(_VERSION_PAGE.match(str(loc)))),
        (Path("search.json"), "items",
         lambda loc: _is_leaf_version_page(str(loc))),
    )
    for rel, key, is_leaf in plans:
        index = site / rel
        if not index.exists():
            continue
        try:
            data = json.loads(index.read_text(encoding="utf-8"))
        except ValueError:
            continue
        docs = data.get(key) or []
        keep = [d for d in docs if not is_leaf(d.get("location"))]
        if len(keep) == len(docs):
            continue
        data[key] = keep
        index.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return len(docs), len(keep)
    return 0, 0


def set_no_referrer(site: Path) -> int:
    """给指向 NOREFER_HOSTS 的下载链接补 referrerpolicy="no-referrer"，返回改写条数。

    放在构建后处理里做，md 源文件由多条流水线（sync.py / gen_mkdocs）生成，
    在这里改一次就能覆盖全站，且两种构建器（mkdocs / zensical）都适用。
    """
    changed = 0
    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        if ".mcappx.com" not in text:
            continue
        hits: list[tuple[int, int, str]] = []
        for m in _ANCHOR.finditer(text):
            tag = m.group(0)

            hm = _AHREF.search(tag)
            if not hm:
                continue
            host = hm.group(1).lower().split(":")[0]
            if not any(host == h or host.endswith("." + h) for h in NOREFER_HOSTS):
                continue
            updated = re.sub(r'\s+referrerpolicy\s*=\s*(?:"[^"]*"|\x27[^\x27]*\x27|[^\s>]+)', '', tag, flags=re.I)
            updated = updated[:-1].rstrip() + ' referrerpolicy="no-referrer">'
            if host == "dl.mcappx.com":
                rel_match = re.search(r'\s+rel\s*=\s*"([^"]*)"', updated, re.I)
                rel = set(rel_match.group(1).split()) if rel_match else set()
                rel.update(("noopener", "noreferrer"))
                updated = re.sub(r'\s+rel\s*=\s*"[^"]*"', '', updated, flags=re.I)
                updated = updated[:-1].rstrip() + ' rel="' + ' '.join(sorted(rel)) + '">'
                updated = re.sub(r'\s+target\s*=\s*"[^"]*"', '', updated, flags=re.I)
                updated = updated[:-1].rstrip() + ' target="_blank">'
            if updated != tag:
                hits.append((m.start(), m.end(), updated))
        for start, end, tag in reversed(hits):
            text = text[:start] + tag + text[end:]
        if hits:
            page.write_text(text, encoding="utf-8")
            changed += len(hits)
    return changed


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("-")]
    flags = {a for a in argv[1:] if a.startswith("-")}
    site = Path(args[0] if args else "site")
    if not site.is_dir():
        print(f"[postbuild] site 目录不存在：{site}", file=sys.stderr)
        return 1

    deferred = defer_tabs(site)

    pages = 0 if "--no-inject" in flags else inject(site)
    refs = 0 if "--no-referrer" in flags else set_no_referrer(site)
    trashed, kept = trim_search(site)
    from ore_index import write_index
    ore_pages = write_index(site)
    print(f"[postbuild] Ore UI title index: {ore_pages} pages")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from minecraft.embedded_repositories import navigation_links
    for page in site.rglob("*.html"):
        before = page.read_text(encoding="utf-8")
        if 'aria-labelledby="__nav_3_label"' not in before:
            continue
        after = navigation_links(before)
        if after != before:
            page.write_text(after, encoding="utf-8")
    from public_navigation import flatten_public_sidebar
    public_nav_pages = 0
    for page in site.rglob("*.html"):
        before = page.read_text(encoding="utf-8")
        after = flatten_public_sidebar(before, page.relative_to(site).as_posix())
        if after != before:
            page.write_text(after, encoding="utf-8")
            public_nav_pages += 1
    print(f"[postbuild] public portal links: {public_nav_pages} pages")
    renames = hash_assets(site)
    names = sorted({v.rsplit("/", 1)[-1] for v in renames.values()})
    print(f"[postbuild] lazy-tabs={deferred[1]} in {deferred[0]} pages  injected={pages} html  "
          f"noreferrer={refs} links  search docs {trashed} -> {kept}  hashed={len(renames) // 2} files")
    for name in names:
        print(f"[postbuild]   {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
