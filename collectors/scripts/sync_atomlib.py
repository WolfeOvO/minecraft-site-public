#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""AtomResource（原子资源）非 Minecraft 库同步：泰拉瑞亚 / 铁锈战争 / Java 运行库。

2026-10-29 用户要求：AtomResource 主页除 Minecraft 外还有泰拉瑞亚、Rusted Warfare
两个版本库，以及多版本 Java（JDK / JRE / GraalVM）下载，一并收进 gamelib。

数据源与 Minecraft 侧同一个 POST 接口：`https://res.nullatom.com/api/fetch`，body `{"path": ...}`
返回目录树（`list[]`，每项含 path / name / is_file / size / created_at）。

链接规则与 Minecraft 侧一致（2026-10-29 起）：**只给原出处的文件页**
`https://res.nullatom.com<path>`，不给 `repo.res.nullatom.com` 的文件直链（会掐连接）。

输出：/data/minecraft-sources/data/atomlib.json
    {"generated": "...", "source": {...},
     "libraries": {"terraria": {...}, "rustedwarfare": {...}, "java": {...}}}

用法：/usr/bin/python3 scripts/sync_atomlib.py [--refresh]
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, unquote

DATA = Path("/data/minecraft-sources/data")
CACHE = Path("/data/minecraft-sources/cache/atomlib")
OUT = DATA / "atomlib.json"

API = "https://res.nullatom.com/api/fetch"
SITE = "https://res.nullatom.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
TTL = 1800                     # 目录树 30 分钟


def log(msg):
    print(time.strftime("[%F %T] ") + str(msg), flush=True)


# ---------------------------------------------------------------- HTTP / 缓存
def _cache_path(path):
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", path.strip("/")) or "root"
    return CACHE / (safe + ".json")


def fetch_dir(path, refresh=False):
    """取一个目录的 list[]；带 30 分钟磁盘缓存（与 sync.py 的 nullatom 同思路）。"""
    cf = _cache_path(path)
    if not refresh and cf.exists() and time.time() - cf.stat().st_mtime < TTL:
        try:
            return json.loads(cf.read_text(encoding="utf-8"))
        except ValueError:
            pass
    body = json.dumps({"path": path}).encode()
    last = ""
    for attempt in range(4):
        try:
            req = urllib.request.Request(API, data=body, method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": UA})
            payload = json.loads(urllib.request.urlopen(req, timeout=45).read())
            if payload.get("code") == 200:
                items = payload.get("list") or []
                CACHE.mkdir(parents=True, exist_ok=True)
                cf.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
                return items
            last = f"code={payload.get('code')}"
        except Exception as exc:                       # noqa: BLE001
            last = str(exc)[:90]
        time.sleep(1.2 * (attempt + 1))
    log(f"!! {path} 拉取失败：{last}")
    return []


def walk(root, refresh=False, workers=6):
    """递归整棵子树，返回 file 条目列表。"""
    files, frontier, seen = [], [(root, 0)], set()
    while frontier:
        batch, frontier = frontier, []
        with ThreadPoolExecutor(workers) as ex:
            got = list(ex.map(lambda d: (d, fetch_dir(d[0], refresh)), batch))
        for (path, depth), items in got:
            for it in items:
                p = it.get("path") or ""
                if p in seen:
                    continue
                seen.add(p)
                if it.get("is_file"):
                    files.append(it)
                elif depth < 9:
                    frontier.append((p, depth + 1))
    return files


# ---------------------------------------------------------------- 解析工具
def vkey(text):
    """版本号排序键：1.4.4.9 → (1, 4, 4, 9)；不可解析的一律排后面。"""
    nums = re.findall(r"\d+", str(text) or "")
    return tuple(int(n) for n in nums) if nums else (0,)


def entry(item, version="", variant="", os_="", arch="", note=""):
    path = str(item.get("path") or "")
    return {
        "name": str(item.get("name") or ""),
        "path": path,
        "url": SITE + quote(path, safe="/"),
        "size": int(item.get("size") or 0) or None,
        "created": str(item.get("created_at") or "")[:10],
        "version": version,
        "variant": variant,
        "os": os_,
        "arch": arch,
        "note": note,
    }


OS_LABEL = {"windows": "Windows", "linux": "Linux", "darwin": "macOS", "macos": "macOS"}
ARCH_LABEL = {"x64": "x64", "amd64": "x64", "x86": "x86", "aarch64": "arm64", "arm64": "arm64"}


def norm_os(value):
    return OS_LABEL.get((value or "").lower(), value or "")


def norm_arch(value):
    return ARCH_LABEL.get((value or "").lower(), value or "")


# ---------------------------------------------------------------- 泰拉瑞亚
def terraria(files, refresh):
    groups = {
        "client-android": {"key": "client-android", "label": "Android（PE）", "kind": "client", "files": []},
        "client-windows": {"key": "client-windows", "label": "Windows", "kind": "client", "files": []},
        "server-pc": {"key": "server-pc", "label": "原版（PC）", "kind": "server", "files": []},
        "server-mobile": {"key": "server-mobile", "label": "手机版", "kind": "server", "files": []},
        "server-tmodloader": {"key": "server-tmodloader", "label": "tModLoader", "kind": "server", "files": []},
        "server-tshock": {"key": "server-tshock", "label": "TShock", "kind": "server", "files": []},
        "server-tshock-atomcraft": {"key": "server-tshock-atomcraft", "label": "AtomCraft",
                                    "kind": "server", "files": []},
    }
    total = len(files)
    for it in files:
        p = str(it.get("path") or "")
        name = str(it.get("name") or "")
        m = re.fullmatch(r"/Terraria/PE/(\d[\d.]+)\.apk", p, re.I)
        if m:
            groups["client-android"]["files"].append(entry(it, m.group(1), "APK", "Android"))
            continue
        m = re.fullmatch(r"/Terraria/Windows/setup_terraria_v?([\d.]+)\.exe", p, re.I)
        if m:
            groups["client-windows"]["files"].append(entry(it, m.group(1), "安装包", "Windows"))
            continue
        m = re.fullmatch(r"/Terraria/Server/PC/terraria-server-([\d.]+)\.zip", p, re.I)
        if m:
            groups["server-pc"]["files"].append(entry(it, m.group(1), "", "Windows / Linux"))
            continue
        m = re.fullmatch(r"/Terraria/Server/PE/Terraria-Mobile-Server-([\d.]+)\.zip", p, re.I)
        if m:
            groups["server-mobile"]["files"].append(entry(it, m.group(1), "", "Android"))
            continue
        m = re.fullmatch(r"/Terraria/Server/TModLoader/tModLoader-([\d.]+)\.zip", p, re.I)
        if m:
            groups["server-tmodloader"]["files"].append(
                entry(it, m.group(1), "", "", "", "tModLoader 服务端（对应泰拉瑞亚 1.4.4）"))
            continue
        m = re.fullmatch(r"/Terraria/Server/TShock/AtomCraft/TShock([\d.]+)_Terraria([\d.]+)\.zip", p, re.I)
        if m:
            groups["server-tshock-atomcraft"]["files"].append(
                entry(it, m.group(1), f"泰拉瑞亚 {m.group(2)}", "", "",
                      f"TShock {m.group(1)} + 泰拉瑞亚 {m.group(2)}"))
            continue
        m = re.fullmatch(r"/Terraria/Server/TShock/(Linux|Windows)/Terraria-([\d.]+)-(linux|win)-x64-Release\.zip",
                         p, re.I)
        if m:
            groups["server-tshock"]["files"].append(
                entry(it, m.group(2), "", m.group(1), "x64", "TShock 服务端"))
            continue
        log(f"terraria: 未识别 {name}（{total} 个文件里）")
    lib = {"name": "泰拉瑞亚", "slug": "terraria",
           "intro": "泰拉瑞亚（Terraria）客户端与服务端安装包：Android / Windows 客户端，"
                    "原版 PC / 手机版 / tModLoader / TShock 服务端。",
           "groups": [g for g in groups.values() if g["files"]]}
    for g in lib["groups"]:
        g["files"].sort(key=lambda f: (vkey(f["version"]), f["os"], f["arch"]), reverse=True)
    return lib


# ---------------------------------------------------------------- 铁锈战争
def rustedwarfare(files, refresh):
    groups = {
        "client-android": {"key": "client-android", "label": "Android", "kind": "client", "files": []},
        "server-rwhps": {"key": "server-rwhps", "label": "RW-HPS 服务端", "kind": "server", "files": []},
    }
    for it in files:
        p = str(it.get("path") or "")
        m = re.fullmatch(r"/RustedWarfare/Android/(\d[\d.]*)\.apk", p, re.I)
        if m:
            groups["client-android"]["files"].append(entry(it, m.group(1), "APK", "Android"))
            continue
        m = re.fullmatch(r"/RustedWarfare/Server/RW-HPS/([\d.]+)\.jar", p, re.I)
        if m:
            groups["server-rwhps"]["files"].append(
                entry(it, m.group(1), "", "", "", "RW-HPS（Java 版专用服务端）"))
            continue
        log(f"rustedwarfare: 未识别 {it.get('name')}")
    lib = {"name": "铁锈战争", "slug": "rustedwarfare",
           "intro": "铁锈战争（Rusted Warfare）Android 客户端与 RW-HPS 服务端。",
           "groups": [g for g in groups.values() if g["files"]]}
    for g in lib["groups"]:
        g["files"].sort(key=lambda f: vkey(f["version"]), reverse=True)
    return lib


# ---------------------------------------------------------------- Java 运行库
JAVA_PRODUCTS = {
    "jdk": "JDK（开发包，服务端常用）",
    "jre": "JRE 8（老版本 Minecraft 用）",
    "graalvm-jdk": "GraalVM Community JDK",
    "graalvm-ce": "GraalVM CE（Java 17）",
    "graaljs": "GraalJS（GraalVM 的 JS 运行时）",
}


def java_lib(files, refresh):
    products = {k: {"key": k, "label": v, "files": []} for k, v in JAVA_PRODUCTS.items()}
    for it in files:
        p = str(it.get("path") or "")
        name = str(it.get("name") or "")
        # jre-8u341-windows-x64.exe / jdk-21_windows-x64_bin.exe / jdk-23.0.2_windows-x64_bin.exe
        m = re.fullmatch(r"(jre|jdk)-([\d.]+(?:u\d+)?)[_-]([A-Za-z]+)-(x64|x86|arm64)(?:_bin)?\.exe", name, re.I)
        if p.startswith("/Java/") and m:
            products[m.group(1).lower()]["files"].append(
                entry(it, m.group(2), "安装包", norm_os(m.group(3)), norm_arch(m.group(4))))
            continue
        # graalvm-community-jdk-21.0.2_<os>-<arch>_bin.(zip|tar.gz)
        m = re.fullmatch(r"graalvm-community-jdk-([\d.]+)_(windows|linux|macos|darwin)-(x64|aarch64)_bin\.(?:zip|tar\.gz)",
                         name, re.I)
        if m:
            products["graalvm-jdk"]["files"].append(
                entry(it, m.group(1), "", norm_os(m.group(2)), norm_arch(m.group(3))))
            continue
        # graalvm-ce-java17-<os>-<arch>-22.3.1.zip
        m = re.fullmatch(r"graalvm-ce-java17-(windows|linux|darwin)-(amd64|aarch64)-([\d.]+)\.(?:zip|tar\.gz)", name, re.I)
        if m:
            products["graalvm-ce"]["files"].append(
                entry(it, m.group(3), "Java 17", norm_os(m.group(1)), norm_arch(m.group(2))))
            continue
        # js-installable-svm-java17-<os>-<arch>-23.0.0.jar
        m = re.fullmatch(r"js-installable-svm-java17-(windows|linux|darwin)-(amd64|aarch64)-([\d.]+)\.jar",
                         name, re.I)
        if m:
            products["graaljs"]["files"].append(
                entry(it, m.group(3), "Java 17", norm_os(m.group(1)), norm_arch(m.group(2))))
            continue
        log(f"java: 未识别 {name}")
    lib = {"name": "Java 运行库", "slug": "java",
           "intro": "多版本 Java 运行环境（JDK / JRE / GraalVM / GraalJS），开服与老版本 Minecraft 都能对上号。",
           "products": [p for p in products.values() if p["files"]]}
    for p in lib["products"]:
        p["files"].sort(key=lambda f: (vkey(f["version"]), f["os"], f["arch"]), reverse=True)
    return lib


# ---------------------------------------------------------------- main
def main(argv):
    refresh = "--refresh" in argv
    DATA.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    terraria_files = walk("/Terraria", refresh)
    rw_files = walk("/RustedWarfare", refresh)
    java_files = walk("/Java", refresh)
    log(f"目录树：Terraria {len(terraria_files)} 个文件 · "
        f"RustedWarfare {len(rw_files)} 个 · Java {len(java_files)} 个")

    libs = {
        "terraria": terraria(terraria_files, refresh),
        "rustedwarfare": rustedwarfare(rw_files, refresh),
        "java": java_lib(java_files, refresh),
    }
    for key, lib in libs.items():
        n = sum(len(g["files"]) for g in lib.get("groups") or lib.get("products") or [])
        log(f"{key}: {len(lib.get('groups') or lib.get('products') or [])} 个分组 / {n} 个文件")

    doc = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": {"name": "NullAtom 原子资源", "site": SITE, "api": API},
        "libraries": libs,
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    log(f"写出 {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
