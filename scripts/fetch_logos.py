#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取各来源站 / 网盘自己的 favicon，落成本地小图标（docs/img/logos/）。

为什么本地化而不是直接 hotlink 上游 favicon：
- 123 云盘 / 夸克 / OneDrive 这些站点对图片有 Referer 防盗链，跨域 <img> 会 403；
- 上游 favicon 经常是 1MB 级的 .ico 或 192×192 PNG，标签旁只需 16px；
- 本站要保证「离线/上游挂掉」时标签仍然有图标。

输出：
    docs/img/logos/<key>.png|svg     32×32（SVG 原样）
    data/logos.json                  {key: {file, from, w, h}} + 未命中的 key

用法：cd /data/minecraft-site && .venv/bin/python scripts/fetch_logos.py [--force]
（Pillow 只在这里用；站点构建本身不依赖它）
"""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "img" / "logos"
DATA = Path("/data/minecraft-sources/data")
MANIFEST = DATA / "logos.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# key: 来源站 / 网盘标识 → 首页；额外候选路径用于首页里拿不到 <link rel=icon> 的情况
SITES = {
    "minecraft": ("https://www.minecraft.net/zh-hans", ["/favicon.ico"]),
    "bmclapi": ("https://www.bangbang93.com/", ["/favicon.ico"]),
    "fastmirror": ("https://www.fastmirror.net/", ["/logo.png", "/img/logo.png", "/favicon.png"]),
    "minebbs": ("https://mc.minebbs.com/", ["/favicon.ico"]),
    "mcdwei": ("https://mcd.wei.qzz.io/", ["/favicon.svg"]),
    "mcapks": ("https://mcapks.net/", ["/favicon.ico"]),
    "mcappx": ("https://www.mcappx.com/", ["/images/logo/favicon.ico"]),
    "mcarc": ("https://bbk.endyun.ltd/main", ["/favicon.ico"]),
    # 小布站自带的 favicon 只是一个 #4F9DFF 的圆角方块（内联 data URL，没有任何图形），
    # 16px 下看起来像空白块；宁可不放图标，也不自己画一个「布」字冒充。
    "xiaobu": ("https://mcdl.xbu.hk/", []),
    "ganquan": ("https://mc.mcsc.top/", ["/assets/img/logo.png", "/favicon.ico"]),
    "mcpelife": ("https://mcpelife.com/", ["/favicon.ico"]),
    "archive": ("https://archive.org/", ["/favicon.ico"]),
    "github": ("https://github.com/", []),
    "nullatom": ("https://res.nullatom.com/", ["/favicon.ico"]),
    # 服务端来源也使用各官方站点自己的 favicon，禁止用通用 Minecraft 标识替代。
    "papermc": ("https://papermc.io/", ["/favicon.ico"]),
    "purpur": ("https://purpurmc.org/", ["/favicon.ico"]),
    "geyser": ("https://geysermc.org/", ["/img/favicon.ico"]),
    "mohist": ("https://mohistmc.com/", ["/mohistLogo.png"]),
    "neoforge": ("https://neoforged.net/", ["/favicon.ico"]),
    "forge": ("https://files.minecraftforge.net/", ["/static/images/favicon-32x32.png"]),
    "sponge": ("https://spongepowered.org/", ["/favicon.ico"]),
    "spigotmc": ("https://www.spigotmc.org/", ["/favicon.ico"]),
    "fabric": ("https://fabricmc.net/", ["/assets/favicon.png"]),
    "getbukkit": ("https://getbukkit.org/", ["/favicon-32x32.png"]),
    # 星月站是 SPA，站点根下没有任何 favicon（/favicon.ico 全 404）；用它自己的
    # GitHub 头像（Spectrollay/minecraft_repository 就是「星月 Minecraft 版本库」）。
    # 星月站是 SPA，站点根下没有任何 favicon（/favicon.ico 全 404）；用它 GitHub Pages
    # 镜像站首页声明的站点图标（Minecraft_Repository_icon.jpg）。
    "spectro": ("https://spectrollay.github.io/minecraft_repository/",
                ["/images/logo/Minecraft_Repository_icon.jpg"]),
    "123pan": ("https://www.123pan.com/", ["/favicon.ico"]),
    # 官方 App Store 图标（经 appicons.co 核对）：baidu.com 的 favicon 是百度主品牌爪印，
    # 不是「百度网盘」；App Store 图标才是云 + 三色花瓣
    "baidu": ("https://www.baidu.com/",
              ["https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/ba/8b/68/ba8b6852-3b4a-05b4-f9d4-d37d1a6bf580/"
               "AppIcon-0-0-1x_U007ephone-0-1-0-0-sRGB-85-220.png/1024x1024bb.jpg"]),
    "quark": ("https://pan.quark.cn/",
              ["https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/77/4c/30/774c3088-e159-0c57-058d-9664c92fec01/"
               "AppIcon-0-0-1x_U007ephone-0-1-0-sRGB-85-220.png/1024x1024bb.jpg"]),
    "uc": ("https://drive.uc.cn/", ["/favicon.ico"]),
    "xunlei": ("https://pan.xunlei.com/", ["/icon.png", "/favicon.ico"]),
    # onedrive.live.com 的 <link rel=icon> 指向 microsoft.com 的四色方块；
    # onedrive.com 才是蓝色的 OneDrive 云朵
    "onedrive": ("https://onedrive.com/", ["/favicon.ico"]),
    # 猫盘站内的 favicon 是 16px 的淡色小云，缩到 16px 几乎看不见；站里还有一张
    # 192px 的「云 + 猫脸」图标（网盘192.png），用它缩到 32px 才认得出来
    "nyan": ("https://cloud.nyan.run/",
             ["https://maocloud.oss-cn-shanghai.aliyuncs.com/webimg/%E7%BD%91%E7%9B%98192.png",
              "https://maocloud.oss-cn-shanghai.aliyuncs.com/webimg/favicon.ico"]),
    "huang1111": ("https://pan.huang1111.cn/", ["/favicon.ico"]),
    "189": ("https://cloud.189.cn/", ["/favicon.ico"]),
    # 139.com 的 favicon 是「139」文字标识（139 邮箱），不是移动云盘；用 App Store 图标
    "139": ("https://www.139.com/",
            ["https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/9f/d6/68/9fd668a7-6b52-8e51-31e1-4cdd96d2e47e/"
             "AppIcon-0-0-1x_U007ephone-0-5-0-85-220-0.png/1024x1024bb.jpg"]),
    "aliyun": ("https://www.alipan.com/", ["/favicon.ico"]),
    "pikpak": ("https://mypikpak.com/", ["/favicon.ico"]),
    "guangya": ("https://www.guangyapan.com/", ["/favicon.ico"]),
    "ctfile": ("https://ctfile.com/", ["/favicon.ico"]),
    "xbox": ("https://www.xbox.com/", ["/favicon.ico"]),
    "microsoft": ("https://www.microsoft.com/", ["/favicon.ico"]),
}


# 官方 App Store 图标（2026-10-29 起按用户要求逐个在 appicons.co 核对；国家 CN/US）。
# 站点 favicon 经常是集团主品牌或旧版标识——baidu.com 是爪印、139.com 是「139」文字、
# 123pan 的 favicon 是浅蓝站标、UC 是黑底字标——和 App 图标不是一回事。
_AS = "https://is1-ssl.mzstatic.com/image/thumb/"
APPSTORE = {
    "123pan": _AS + "Purple211/v4/77/5d/3d/775d3ddc-4442-6c34-5fba-056166906af0/"
                     "AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/1024x1024bb.jpg",
    "baidu": _AS + "Purple221/v4/ba/8b/68/ba8b6852-3b4a-05b4-f9d4-d37d1a6bf580/"
                    "AppIcon-0-0-1x_U007ephone-0-1-0-0-sRGB-85-220.png/1024x1024bb.jpg",
    "quark": _AS + "Purple221/v4/77/4c/30/774c3088-e159-0c57-058d-9664c92fec01/"
                    "AppIcon-0-0-1x_U007ephone-0-1-0-sRGB-85-220.png/1024x1024bb.jpg",
    "uc": _AS + "Purple221/v4/fd/29/15/fd29150d-f4eb-dd56-a45c-b9a9588746a1/"
                 "AppIcon-0-0-1x_U007emarketing-0-5-0-sRGB-85-220.png/1024x1024bb.jpg",
    "xunlei": _AS + "Purple211/v4/e4/f5/25/e4f5250a-c64f-ad42-6ce6-8f60f3111464/"
                     "AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/1024x1024bb.jpg",
    "onedrive": _AS + "Purple211/v4/8f/8a/0c/8f8a0c84-9048-602d-cc08-69923d6b8c41/"
                       "AppIcon-0-0-1x_U007epad-0-1-0-85-220.png/1024x1024bb.jpg",
    "189": _AS + "Purple221/v4/9f/9f/2d/9f9f2da8-723b-02c9-8bf6-92d01d9e9d8f/"
                  "AppIcon-0-0-1x_U007emarketing-0-8-0-sRGB-85-220.png/1024x1024bb.jpg",
    "139": _AS + "Purple211/v4/9f/d6/68/9fd668a7-6b52-8e51-31e1-4cdd96d2e47e/"
                  "AppIcon-0-0-1x_U007ephone-0-5-0-85-220-0.png/1024x1024bb.jpg",
    "aliyun": _AS + "Purple221/v4/a0/04/27/a00427a7-3af6-9f87-176e-d554b3630559/"
                     "AppIcon-0-1x_U007epad-0-1-0-85-220-0.png/1024x1024bb.jpg",
    "guangya": _AS + "Purple211/v4/1d/5d/cf/1d5dcf29-3978-e821-9de7-052b56639cf6/"
                      "AppIcon-0-0-1x_U007epad-0-1-0-sRGB-85-220.png/1024x1024bb.jpg",
    "ctfile": _AS + "Purple211/v4/00/90/b2/0090b248-e0ac-9f35-6bf9-a7ed5af80b1c/"
                     "AppIcon-0-0-1x_U007epad-0-1-85-220.png/1024x1024bb.jpg",
    "pikpak": _AS + "Purple211/v4/33/f1/5e/33f15edd-eadb-76d4-5083-e0fdb7f7c692/"
                     "AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/1024x1024bb.jpg",
}
for _k, _u in APPSTORE.items():
    _home, _extras = SITES[_k]
    SITES[_k] = (_home, [_u] + [e for e in _extras if e != _u])


def curl_bytes(url, timeout=30, tries=2):
    """下载二进制；空响应重试一次（对象存储偶发 000）。"""
    for _ in range(tries):
        try:
            r = subprocess.run(["curl", "-sL", "--compressed", "-A", UA, "--max-time", str(timeout), url],
                               capture_output=True, timeout=timeout + 10)
            if r.returncode == 0 and r.stdout:
                return r.stdout
        except Exception:
            pass
    return b""


def curl_text(url, timeout=30):
    return curl_bytes(url, timeout).decode("utf-8", "ignore")


def icon_links(html, home):
    """首页里带 rel=icon 的候选，SVG 优先，其次尺寸大的。"""
    out = []
    for tag in re.findall(r"<link[^>]+>", html, re.I):
        rel = re.search(r'rel=["\']([^"\']+)', tag, re.I)
        if not rel or "icon" not in rel.group(1).lower():
            continue
        href = re.search(r'href=(["\'])(.*?)\1', tag, re.I)
        if not href:
            continue
        url = urljoin(home, href.group(2))
        is_svg = url.lower().split("?")[0].endswith(".svg")
        sizes = re.search(r'sizes=["\'](\d+)x', tag, re.I)
        out.append((0 if is_svg else 1, -(int(sizes.group(1)) if sizes else 0), url))
    out.sort()
    return [u for _a, _b, u in out]


def decode_data_url(url):
    """`data:image/svg+xml,%3Csvg…` → bytes（小布站把图标内联成 data URL）。"""
    from urllib.parse import unquote
    head, _, payload = url.partition(",")
    if not payload:
        return b""
    if "base64" in head:
        import base64
        try:
            return base64.b64decode(payload)
        except Exception:
            return b""
    return unquote(payload).encode("utf-8", "ignore")


def _hash_name(key, data, ext):
    """图标文件名带内容哈希：/img/** 不由 postbuild 改哈希，改图后浏览器/CF 会一直用旧图。"""
    return f"{key}.{hashlib.sha256(data).hexdigest()[:8]}{ext}"


def shrink(raw, key):
    """位图 → 32×32 PNG（保持透明）；SVG 原样。返回 (filename, bytes, w, h) 或 None。"""
    head = raw[:400].lstrip()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in raw[:2000]):
        return _hash_name(key, raw, ".svg"), raw, 32, 32
    if head.startswith(b"<"):
        return None                      # 命中的是 HTML 报错页 / 登录页
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except Exception:
        return None
    im = im.convert("RGBA")
    im.thumbnail((32, 32), Image.LANCZOS)
    canvas = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    canvas.paste(im, ((32 - im.width) // 2, (32 - im.height) // 2), im)
    buf = io.BytesIO()
    canvas.save(buf, "PNG", optimize=True)
    data = buf.getvalue()
    return _hash_name(key, data, ".png"), data, canvas.width, canvas.height


SKIP = {"xiaobu"}      # 自带 favicon 只是纯色方块，见 SITES 注释


def _existing(key):
    """已抓过的图标（文件名带哈希）：<key>.<8hex>.png|svg。"""
    for p in sorted(OUT_DIR.glob(f"{key}.*.png")) + sorted(OUT_DIR.glob(f"{key}.*.svg")):
        if p.stat().st_size > 100:
            return p
    return None


def fetch_one(key, force=False):
    if key in SKIP:
        return None
    home, extras = SITES[key]
    old = _existing(key)
    if old and not force:
        return {"file": old.name, "from": "cached", "w": 32, "h": 32}
    # 显式候选优先于页面声明的 <link rel=icon>：有些站点的声明指向集团主站图标
    # （onedrive.com → microsoft.com 四色方块），而它自己的 /favicon.ico 才是对的
    cands = [e if e.startswith("http") else urljoin(home, e) for e in extras]
    cands += icon_links(curl_text(home), home)
    cands += [urljoin(home, "/favicon.ico"), urljoin(home, "/apple-touch-icon.png")]
    for url in dict.fromkeys(cands):
        if url.startswith("data:"):
            raw = decode_data_url(url)
        else:
            raw = curl_bytes(url)
        if not raw or len(raw) < 60 or len(raw) > 2_500_000:
            continue
        got = shrink(raw, key)
        if not got:
            continue
        # 有些站的 favicon.svg 是把整幅插画塞进 SVG（Xbox 712KB），16px 图标用不上
        if got[0].endswith(".svg") and len(got[1]) > 20_000:
            continue
        name, data, w, h = got
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / name).write_bytes(data)
        for p in list(OUT_DIR.glob(f"{key}.*.png")) + list(OUT_DIR.glob(f"{key}.*.svg")):
            if p.name != name:
                p.unlink()          # 旧哈希版本删掉，别把 site/img/logos 越堆越大
        return {"file": name, "from": url, "w": w, "h": h}
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略已存在的图标重新抓")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*"):
        if old.is_file() and old.stat().st_size < 60:
            old.unlink()

    got, missed = {}, []
    for key in SITES:
        rec = fetch_one(key, args.force)
        if rec:
            got[key] = rec
            print(f"OK   {key:12s} {rec['file']:16s} {rec['w']}x{rec['h']}  {rec['from'][:70]}")
        else:
            missed.append(key)
            print(f"MISS {key}")

    payload = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "note": "各来源站 / 网盘自己的 favicon，缩成 32px 存本地（不 hotlink 上游）",
        "keys": got,
        "missed": missed,
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum((OUT_DIR / f["file"]).stat().st_size for f in got.values())
    print(f"\n{len(got)}/{len(SITES)} 命中，共 {total / 1024:.1f} KB → {OUT_DIR}")
    if missed:
        print("未命中（页面会退回纯文字标签）：", "、".join(missed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
