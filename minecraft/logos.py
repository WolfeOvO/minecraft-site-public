"""来源站 / 网盘的小图标（favicon 本地化）。

图标由 `scripts/fetch_logos.py` 抓上游站点自己的 favicon，缩成 32×32 存在
`docs/img/logos/`，清单写 `data/logos.json`。页面里只引用本地文件：

- 上游 favicon 普遍有 Referer 防盗链（123 云盘 / 夸克 / OneDrive 都会 403），
  跨域 hotlink 会出现「图标裂开」；
- 上游图标经常是 1MB 级的 .ico，标签旁只要 16px。

渲染成 HTML `<img>`（属性一律用单引号）：tab 标签写在 `=== "…"` 里，标签两端用双引号
包着，属性里的双引号会把标签提前截断。带 width/height 属性是为了图片加载前就把 tab 行
高度定住（否则 32px 原图会把标签撑到 57px，加载完再跳回 40px）。
"""
from .config import DATA as CLOUD_DATA

import json
from pathlib import Path

from .config import BASE

MANIFEST = (CLOUD_DATA / 'logos.json')
_CACHE = None

# 来源站 key → 图标 key
SOURCE_LOGO = {
    "mojang": "minecraft",
    "bmclapi": "bmclapi",
    "fastmirror": "fastmirror",
    "mcdl": "minebbs",
    "mcdwei": "mcdwei",
    "mcdwei_bds": "mcdwei",
    "bds": "minecraft",
    "papermc": "papermc",
    "purpur": "purpur",
    "geyser": "geyser",
    "mohist": "mohist",
    "neoforge": "neoforge",
    "forge_official": "forge",
    "sponge": "sponge",
    "bungeecord": "spigotmc",
    "github": "github",
    "fabric": "fabric",
    "getbukkit": "getbukkit",
    "mcapks": "mcapks",
    "mcappx": "mcappx",
    "mcappx_edu": "mcappx",
    "gdklinks": "github",
    "mcarc": "mcarc",
    "xiaobu": "xiaobu",
    "ganquan": "ganquan",
    "mcpelife": "mcpelife",
    "iaarchive": "archive",
    "ipaarchive": "github",
    "nullatom": "nullatom",
    "mcarc_static": "mcarc",
    "spectro": "spectro",
    "effently_archive": "archive",
    "github_mcpe_archive": "github",
    "stardew": "spectro",
}

# 网盘名（`split_provider()` 之后的名字）→ 图标 key；按顺序做子串匹配
NETDISK_LOGO = (
    ("123云盘", "123pan"), ("123盘", "123pan"), ("123865", "123pan"),
    ("百度", "baidu"), ("夸克", "quark"), ("UC", "uc"), ("迅雷", "xunlei"),
    ("OneDrive", "onedrive"), ("猫盘", "nyan"), ("Huang1111", "huang1111"),
    ("天翼", "189"), ("移动云盘", "139"), ("阿里", "aliyun"), ("PikPak", "pikpak"),
    ("光鸭", "guangya"), ("城通", "ctfile"), ("Xbox", "xbox"),
    ("Microsoft Store", "microsoft"), ("MCAPPX", "mcappx"),
    ("日本", "mcappx"), ("美国", "mcappx"),
    ("archive.org", "archive"), ("GitHub", "github"), ("GDK", "github"),
    ("MCDL", "minebbs"), ("MineBBS", "minebbs"), ("APK", "mcpelife"),
)


def _keys():
    """来源图标清单：原始 state 文件优先，其次读分片 catalog 的 logos.json 载荷。

    full_build 把 MINECRAFT_DATA 指向 catalog payloads，那里 logos 是分片目录，
    没有 logos.json 文件；只读原始路径会得到空清单，所有页签图标都会消失。
    """
    global _CACHE
    if _CACHE is None:
        doc = {}
        try:
            doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            try:
                from .model import loads
                doc = loads("logos.json") or {}
            except Exception:
                doc = {}
        _CACHE = (doc or {}).get("keys") or {}
    return _CACHE


def logo_img(key):
    rec = _keys().get(key or "") or {}
    name = rec.get("file")
    if not name:
        return ""
    # 不要 loading=lazy：卡片里的 tab 行常常在折叠区/横向溢出区，懒加载会一直不触发，
    # 切过去时图标先是空白再突然出现。29 个小文件（39KB）由浏览器缓存去重，直接同步加载。
    return (f"<img class='tab-logo' src='{BASE}/img/logos/{name}' width=16 height=16 alt=''> ")


def _img(key):
    return logo_img(key)


def netdisk_key(name):
    """网盘名 → 图标 key；认不出返回空串（用于只给真正的网盘页签加图标）。

    标签里常带空格（「123 云盘」「UC 网盘」），比较前统一去空格。
    """
    low = (name or "").lower()
    compact = "".join(low.split())
    for pattern, key in NETDISK_LOGO:
        needle = pattern.lower()
        if needle in low or "".join(needle.split()) in compact:
            return key
    return ""


def source_logo(source):
    """来源站页签前的站点图标；没抓到就返回空串（标签退回纯文字）。"""
    return _img(SOURCE_LOGO.get(source or "", ""))


def netdisk_logo(source, name):
    """网盘页签前的网盘图标；认不出网盘名时退回该来源站的图标。"""
    key = netdisk_key(name)
    if key:
        return _img(key)
    return _img(SOURCE_LOGO.get(source or "", ""))
