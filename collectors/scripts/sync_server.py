#!/usr/bin/python3
"""服务端核心（开服核心）数据同步。

来源分三类，全部真实抓取，失败只记日志、不编造条目：

1. 归档站：NullAtom 原子资源 `/Minecraft/Server` 目录树（BDS / Paper / Spigot / Forge /
   Fabric / Mohist / Waterfall / Velocity / Geyser / FloodGate / NukkitX / PowerNukkit(X) /
   PocketMine-MP / Vanilla），链接导向原出处的文件页 `res.nullatom.com`。
2. 官方接口：PaperMC fill v3（paper / velocity / waterfall / folia）、Purpur、
   GeyserMC（geyser / floodgate）、Mohist、Mojang BDS 官方下载清单、
   Fabric 服务端启动器 meta。
3. 社区镜像：FastMirror 无极镜像（16 个核心的 per-version 构建）、
   getbukkit（Spigot / CraftBukkit 的 CDN 镜像）。

输出：/data/minecraft-sources/data/server.json
    {"generated": "...", "sources": {...}, "cores": {key: {name, kind, game, ...,
     "versions": [{v, channel, released, size, offers[], sources[]}]}}}

用法：/usr/bin/python3 scripts/sync_server.py [--only nullatom,fastmirror,...]
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
CACHE = Path("/data/minecraft-sources/cache/server")
OUT = DATA / "server.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

NULLATOM_API = "https://res.nullatom.com/api/fetch"
# 2026-10-29：repo.res.nullatom.com 直链会掐连接 → 服务端核心的 NullAtom 归档
# 也一律导向原出处的文件页 https://res.nullatom.com<path>。
NULLATOM_SITE = "https://res.nullatom.com"


def nullatom_page(path):
    from urllib.parse import quote
    return NULLATOM_SITE + quote(str(path or ""), safe="/")

# 缓存有效期（秒）：官方接口与镜像每日刷新即可，NullAtom 目录树 30 分钟一刷。
TTL = {"nullatom": 1800, "fastmirror": 3 * 86400, "papermc": 2 * 86400,
       "forge_official": 3 * 86400, "sponge": 3 * 86400, "github": 86400,
       "bungeecord": 12 * 3600,
       "purpur": 2 * 86400, "geyser": 2 * 86400, "mohist": 3 * 86400,
       "bds": 12 * 3600, "fabric": 7 * 86400, "getbukkit": 7 * 86400}


def log(msg):
    print(time.strftime("[%F %T] ") + str(msg), flush=True)


# ---------------------------------------------------------------- HTTP
def _cache_path(key):
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", key)[:150]
    return CACHE / (safe + ".json")


def _gh_token():
    """GitHub API 令牌：优先环境变量，其次 gh CLI 的 hosts.yml。

    未认证只有 60 次/小时，新增分支核心后一轮同步要 50+ 次请求，很容易 403。
    """
    tok = os.environ.get("GITHUB_TOKEN") or ""
    if tok:
        return tok
    hosts = Path.home() / ".config/gh/hosts.yml"
    try:
        m = re.search(r"oauth_token:\s*(\S+)", hosts.read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


GH_TOKEN = _gh_token()


def http_json(url, key, ttl=86400, method="GET", payload=None, pace=0.0):
    path = _cache_path(key)
    if path.exists() and time.time() - path.stat().st_mtime < ttl:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if "api.github.com" in url and GH_TOKEN:
        headers["Authorization"] = f"Bearer {GH_TOKEN}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=45) as rsp:
                raw = rsp.read()
            data = json.loads(raw)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
            if pace:
                time.sleep(pace)
            return data
        except urllib.error.HTTPError as exc:
            # FastMirror api/v3 的硬配额是 HTTP 403 + err::permission::request_limit，
            # 重试没有意义（只会把等待拖长），必须立刻上抛让调用方熔断。
            try:
                detail = exc.read()[:200].decode("utf-8", "replace")
            except Exception:                          # noqa: BLE001
                detail = ""
            if exc.code == 403 and "request_limit" in detail:
                raise QuotaExceeded(f"{url} 触发 FastMirror api/v3 配额") from exc
            last = exc
            time.sleep(1.5 * (attempt + 1))
        except Exception as exc:                       # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{url} → {last}")


class QuotaExceeded(RuntimeError):
    """上游按 IP 限流（FastMirror api/v3），本轮直接放弃、保留已有缓存。"""


def curl_head(url, timeout=40):
    """返回 (status, content-length, filename)。

    必须用系统 curl：Python 的 urllib/requests 打部分 CDN（FastMirror、mcappx）
    会被 CF 或防盗链直接 403。
    """
    proc = subprocess.run(["curl", "-sSIL", "-m", str(timeout), "-A", UA, url],
                          capture_output=True, text=True)
    status, length, name = 0, None, ""
    for line in proc.stdout.splitlines():
        low = line.lower()
        if low.startswith("http/"):
            parts = line.split()
            status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
            length = None
        elif low.startswith("content-length:"):
            val = line.split(":", 1)[1].strip()
            if val.isdigit():
                length = int(val)
        elif low.startswith("content-disposition:"):
            m = re.search(r'filename="?([^";]+)', line)
            if m:
                name = m.group(1).strip()
    return status, length, name


# ---------------------------------------------------------------- 版本工具
def vtuple(text):
    return [int(x) for x in re.findall(r"\d+", str(text))[:5]]


def clean_ver(text):
    s = str(text or "").strip()
    s = re.sub(r"^[vV](?=\d)", "", s)
    s = re.sub(r"^[Bb]eta[_\-:]?", "", s)
    return s.strip("._- ")


def is_version(text):
    return bool(re.fullmatch(r"\d+(?:\.\d+){0,4}[a-z]?", str(text or "")))


def channel_of(ver, default="release"):
    """版本号 → 渠道：快照 / 预发布 / RC 不能标成正式版。"""
    v = str(ver)
    if re.search(r"\d{2}w\d{2}[a-z]$", v) or re.search(r"-(pre|rc|snapshot)", v, re.I):
        return "snapshot"
    return default or "release"


# ---------------------------------------------------------------- 核心登记表
CORES = OrderedDict([
    ("vanilla", dict(name="Vanilla 原版服务端", kind="原版", game="java",
                     homepage="https://www.minecraft.net/download/server",
                     desc="Mojang 官方原版服务端（server.jar）：正式版、快照与远古版本都给官方直链，"
                          "附 SHA-1 与官方体积。与「Minecraft Java 版」版本库同一批官方文件，"
                          "这里按服务端视角再列一遍方便开服时直接取用。")),
    ("paper", dict(name="Paper", kind="插件服", game="java",
                   homepage="https://papermc.io/downloads/paper",
                   desc="Spigot 的高性能分支，Bukkit/Spigot 插件生态的事实标准，另有 Folia 分支。")),
    ("folia", dict(name="Folia", kind="插件服", game="java",
                   homepage="https://papermc.io/downloads/folia",
                   desc="Paper 的多线程区域化分支，适用于大型多人生存服，插件需专门适配。")),
    ("lophine", dict(name="Lophine", kind="插件服", game="java",
                     homepage="https://github.com/LophineLabs/Lophine",
                     desc="Folia 的下游分支，面向生电与性能，构建发布在官方 GitHub Releases。")),
    ("deerfolia", dict(name="DeerFolia", kind="插件服", game="java",
                       homepage="https://github.com/LunaDeerMC/DeerFolia",
                       desc="Folia 的下游分支，主打快速跟进新版本与稳定性。")),
    ("deerfoliaplus", dict(name="DeerFoliaPlus", kind="插件服", game="java",
                           homepage="https://github.com/LunaDeerMC/DeerFoliaPlus",
                           desc="DeerFolia 的增强分支，构建发布在官方 GitHub Releases。")),
    ("leaf", dict(name="Leaf", kind="插件服", game="java",
                  homepage="https://github.com/Winds-Studio/Leaf",
                  desc="Paper 的高性能分支（Winds-Studio），构建发布在官方 GitHub Releases。")),
    ("gale", dict(name="Gale", kind="插件服", game="java",
                  homepage="https://github.com/GaleMC/Gale",
                  desc="Paper 的性能优化分支，构建发布在官方 GitHub Releases。")),
    ("craftbukkit", dict(name="CraftBukkit", kind="插件服", game="java",
                         homepage="https://www.spigotmc.org/wiki/buildtools/",
                         desc="MC 第一代插件服务端，现已并入 Spigot 继续开发；本站收录社区镜像构建的成品 jar（1.8.8 起）。")),
    ("leaves", dict(name="Leaves", kind="插件服", game="java",
                    homepage="https://leavesmc.org/",
                    desc="面向生电（技术生存）的 Paper 分支：还原 Paper 修掉的原版特性，"
                         "同时兼容 Bukkit 插件。构建发布在官方 GitHub Releases。")),
    ("spigot", dict(name="Spigot", kind="插件服", game="java",
                    homepage="https://www.spigotmc.org/",
                    desc="CraftBukkit 的性能优化分支，插件服基础核心；官方只发布构建工具（BuildTools），"
                         "成品 jar 来自社区镜像。")),
    ("purpur", dict(name="Purpur", kind="插件服", game="java",
                    homepage="https://purpurmc.org/",
                    desc="Paper 的下游分支，额外提供大量可配置的游戏机制开关。")),
    ("arclight", dict(name="Arclight", kind="混合端", game="java",
                      homepage="https://github.com/IzzelAliz/Arclight",
                      desc="Forge / NeoForge / Fabric 与 Bukkit 插件共存的混合端。")),
    ("catserver", dict(name="CatServer", kind="混合端", game="java",
                       homepage="https://github.com/Luohuayu/CatServer",
                       desc="Forge 与 Bukkit 插件共存的混合端，国内服务器常用。")),
    ("mohist", dict(name="Mohist", kind="混合端", game="java",
                    homepage="https://mohistmc.com/",
                    desc="Forge 与 Bukkit 插件共存的混合端，国内服务器常用。",
                    notice="官方 API 的下载端点目前返回空文件（HTTP 200 但 content-length 为 0），"
                           "同步脚本按真实字节数判定，因此暂时只挂归档直链；官方恢复后下一轮同步会自动补上。")),
    ("forge", dict(name="Forge", kind="模组服", game="java",
                   homepage="https://files.minecraftforge.net/",
                   desc="模组服基础核心（universal / installer），与 Forge 客户端模组配套。")),
    ("neoforge", dict(name="NeoForge", kind="模组服", game="java",
                      homepage="https://neoforged.net/",
                      desc="Forge 的现代分支（1.20.2 起），新版模组生态主推；"
                           "1.20.1 的构建发布在 net/neoforged/forge 历史坐标下。")),
    ("fabric", dict(name="Fabric", kind="模组服", game="java",
                    homepage="https://fabricmc.net/use/server/",
                    desc="Fabric 服务端启动器（fabric-server-launch.jar）：加载器与 MC 版本解耦，"
                         "启动时按 loader 版本生成对应配置。")),
    ("bungeecord", dict(name="BungeeCord", kind="代理", game="java",
                        homepage="https://www.spigotmc.org/wiki/bungeecord/",
                        desc="SpigotMC 官方群组代理，仅提供 Jenkins 构建（无独立版本号，按构建号归档）。")),
    ("spongeforge", dict(name="SpongeForge", kind="混合端", game="java",
                         homepage="https://www.spongepowered.org/downloads/spongeforge",
                         desc="Sponge 的 Forge 混合端：跑 Forge 模组 + SpongeAPI 插件（不兼容 Bukkit 插件）。")),
    ("spongevanilla", dict(name="SpongeVanilla", kind="插件服", game="java",
                           homepage="https://www.spongepowered.org/downloads/spongevanilla",
                           desc="Sponge 的原版实现：只装 SpongeAPI 插件，不依赖 Forge。")),
    ("spongeneo", dict(name="SpongeNeo", kind="混合端", game="java",
                       homepage="https://www.spongepowered.org/downloads/spongeneo",
                       desc="Sponge 的 NeoForge 混合端（1.20.2+）。")),
    ("velocity", dict(name="Velocity", kind="代理", game="java",
                      homepage="https://papermc.io/downloads/velocity",
                      desc="PaperMC 出品的现代群组代理，版本号与 MC 版本解耦。")),
    ("waterfall", dict(name="Waterfall", kind="代理", game="java",
                       homepage="https://papermc.io/downloads/waterfall",
                       desc="BungeeCord 的 PaperMC 分支（已停止功能更新，仅安全修复）。")),
    ("geyser", dict(name="Geyser", kind="互通", game="java", axis="flavor",
                    homepage="https://geysermc.org/download",
                    desc="让基岩版客户端连入 Java 服务端的桥接层，按平台分 Spigot / Velocity / "
                         "Standalone / Fabric / NeoForge 等变体。")),
    ("floodgate", dict(name="Floodgate", kind="互通", game="java", axis="flavor",
                       homepage="https://geysermc.org/download#floodgate",
                       desc="Geyser 的配套插件：让基岩版玩家免 Java 账号登录正版验证服务器。")),
    ("bds", dict(name="Bedrock Dedicated Server", kind="官方服务端", game="bedrock",
                 homepage="https://www.minecraft.net/download/server/bedrock",
                 desc="Mojang 官方基岩版专用服务端（BDS），分 Linux / Windows 两套与测试版通道。")),
    ("bds_preview", dict(name="BDS Preview（测试版）", kind="官方服务端", game="bedrock",
                         homepage="https://www.minecraft.net/download/server/bedrock",
                         desc="基岩版预览版专用服务端：跟随 Preview 版本更新，用于提前验证新版本行为，"
                              "正式服请用上面的 BDS 正式版。")),
    ("liteloader", dict(name="LeviLamina / LiteLoader", kind="插件加载器", game="bedrock",
                        homepage="https://github.com/LiteLDev/LeviLamina",
                        desc="BDS 的原生插件加载器（LiteLoaderBDS 的后继 LeviLamina），需要先有对应版本 BDS。")),
    ("levilamina", dict(name="LeviLamina", kind="插件加载器", game="bedrock",
                        homepage="https://github.com/LiteLDev/LeviLamina",
                        desc="LeviLamina 本体（版本号自成体系），装到对应版本的 BDS 上。")),
    ("php", dict(name="PHP 运行时（PocketMine）", kind="运行环境", game="bedrock",
                 homepage="https://pmmp.io/",
                 desc="PocketMine-MP 官方推荐的 PHP 二进制运行时（Linux x86_64），"
                      "解包即用，不用另装 PHP。")),
    ("nukkit", dict(name="NukkitX", kind="服务端", game="bedrock",
                    homepage="https://cloudburstmc.org/",
                    desc="CloudburstMC 的基岩版服务端（Java 编写），插件生态独立于 BDS。")),
    ("powernukkit", dict(name="PowerNukkit", kind="服务端", game="bedrock",
                         homepage="https://github.com/PowerNukkit/PowerNukkit",
                         desc="Nukkit 的功能增强分支，支持较多原版特性。")),
    ("powernukkitx", dict(name="PowerNukkitX", kind="服务端", game="bedrock",
                          homepage="https://github.com/PowerNukkitX/PowerNukkitX",
                          desc="PowerNukkit 的活跃分支，面向较新基岩版协议。")),
    ("pocketmine", dict(name="PocketMine-MP", kind="服务端", game="bedrock",
                        homepage="https://pmmp.io/",
                        desc="PHP 编写的基岩版服务端，插件以 phar 分发，另外提供配对的 PHP 运行时。")),
])

SOURCE_LABEL = {
    "nullatom": "NullAtom 原子资源",
    "fastmirror": "FastMirror 无极镜像",
    "papermc": "PaperMC 官方",
    "purpur": "Purpur 官方",
    "geyser": "GeyserMC 官方",
    "mohist": "Mohist 官方",
    "neoforge": "NeoForge 官方",
    "bds": "Mojang 官方",
    "mcdwei_bds": "MCDownload · BDS",
    "fabric": "Fabric 官方",
    "getbukkit": "getbukkit 镜像",
    "mojang": "Mojang 官方",
    "forge_official": "Forge 官方 maven",
    "sponge": "Sponge 官方 maven",
    "bungeecord": "SpigotMC Jenkins",
    "github": "GitHub Releases",
}


# ---------------------------------------------------------------- 存储
def add(stores, core, ver, channel="release", released="", note=""):
    ver = clean_ver(ver)
    if not ver:
        return None
    bucket = stores.setdefault(core, {})
    entry = bucket.get(ver)
    if entry is None:
        entry = bucket[ver] = {"v": ver, "channel": channel, "released": released,
                               "offers": [], "sources": [], "size": None,
                               "note": note, "variants": []}
    else:
        if channel == "release" and entry.get("channel") != "release":
            entry["channel"] = "release"
        if released and not entry.get("released"):
            entry["released"] = released
    return entry


def add_offer(entry, source, provider, url, kind="direct", variant="", size=None,
              sha256="", note=""):
    if not entry or not url:
        return
    if any(o["url"] == url and o.get("source") == source for o in entry["offers"]):
        return
    entry["offers"].append({"source": source, "provider": provider, "url": url,
                            "kind": kind, "variant": variant,
                            "size": int(size) if size else None,
                            "sha256": sha256, "note": note})
    if source not in entry["sources"]:
        entry["sources"].append(source)
    if size and (not entry["size"] or int(size) > entry["size"]):
        entry["size"] = int(size)
    if variant and variant not in entry["variants"]:
        entry["variants"].append(variant)


def set_all_builds(entry, source, items):
    """记录该版本在某来源下的**全部**构建（页面折叠成一条清单，不逐条 HEAD）。

    用户 2026-10-28 要求「全部收录，越多越好」：卡片顶部仍只放最新几个带检测胶囊
    的按钮（避免一张卡几百个按钮、展开就探测几百条链接），其余构建按上游清单
    原样列在「全部 N 个构建」折叠块里，链接是原文可点的。
    """
    if not entry or not items:
        return
    entry.setdefault("all_builds", {})[source] = items


# ---------------------------------------------------------------- 1. NullAtom
# (目录, 核心, 解析器名, 固定变体, 通道, 允许后缀)
NULLATOM_SPECS = [
    ("/Minecraft/Server/Vanilla", "vanilla", "bare", "", "release", (".jar",)),
    ("/Minecraft/Server/Paper", "paper", "paper", "", "release", (".jar",)),
    ("/Minecraft/Server/Spigot", "spigot", "paper", "", "release", (".jar",)),
    # 1.1–1.5.2 的 forge 只有 -server.zip / -universal.zip（.jar 从 1.6 起才有）
    ("/Minecraft/Server/Forge", "forge", "forge", "", "release", (".jar", ".zip")),
    ("/Minecraft/Server/Fabric", "fabric", "fabric", "", "release", (".jar",)),
    ("/Minecraft/Server/Mohist", "mohist", "mohist", "", "release", (".jar",)),
    ("/Minecraft/Server/Waterfall", "waterfall", "waterfall", "", "release", (".jar",)),
    ("/Minecraft/Server/Velocity", "velocity", "velocity", "", "release", (".jar",)),
    ("/Minecraft/Server/Geyser", "geyser", "flavor", "", "release", (".jar",)),
    ("/Minecraft/Server/FloodGate", "floodgate", "flavor", "", "release", (".jar",)),
    ("/Minecraft/Server/NukkitX", "nukkit", "nukkit", "", "release", (".jar",)),
    ("/Minecraft/Server/NukkitX/PM1E", "nukkit", "nukkit", "PM1E", "release", (".jar",)),
    ("/Minecraft/Server/PowerNukkit", "powernukkit", "powernukkit", "", "release", (".jar",)),
    ("/Minecraft/Server/PowerNukkit/Beta", "powernukkit", "powernukkit", "Beta", "beta", (".jar",)),
    ("/Minecraft/Server/PowerNukkitX", "powernukkitx", "powernukkitx", "", "release", (".zip",)),
    # 二进制包在 Core/ 子目录（1.19.80-r3.jar 这种），以前只扫了上一层目录，12 个主构建整批漏掉
    ("/Minecraft/Server/PowerNukkitX/Core", "powernukkitx", "powernukkitx_core", "", "release", (".jar",)),
    ("/Minecraft/Server/PocketMine-MP/Core", "pocketmine", "pocketmine", "", "release", (".phar",)),
    ("/Minecraft/Server/PocketMine-MP/Binary", "php", "php", "", "release", (".tar.gz", ".zip")),
    ("/Minecraft/Server/BDS/Linux", "bds", "bds", "Linux", "release", (".zip",)),
    ("/Minecraft/Server/BDS/Windows", "bds", "bds", "Windows", "release", (".zip",)),
    ("/Minecraft/Server/BDS/Beta", "bds_preview", "bds", "", "beta", (".zip",)),
    ("/Minecraft/Server/BDS/LiteLoader", "liteloader", "liteloader", "", "release", (".zip",)),
    ("/Minecraft/Server/BDS/LiteLoader/Beta", "liteloader", "liteloader", "", "beta", (".zip",)),
    ("/Minecraft/Server/BDS/LiteLoader/LeviLamina", "levilamina", "levilamina", "", "release",
     (".zip", ".tar.gz")),
]


def parse_nullatom_name(kind, fname):
    """文件名 → (版本, 变体, 说明)；解析不了返回 (None, '', '')。

    各核心命名完全不同（Paper 带构建号、Forge 带 loader 号、Geyser 按平台分变体、
    LeviLamina 自成版本体系），所以按核心分别解析，不做「通用猜测」。
    """
    # 上游有 `Bedrock-1.19.81.01-LL-2.zip.zip` 这种双扩展名，先归一
    name = re.sub(r"\.(zip|jar|phar)\.\1$", r".\1", fname.strip(), flags=re.I)

    if kind == "bare":                       # Vanilla: 26.3.jar / 1.9.2.jar
        m = re.fullmatch(r"(\d+(?:\.\d+){0,3})\.jar", name, re.I)
        return (m.group(1), "", "") if m else (None, "", "")

    if kind == "paper":                      # paper-1.19.2-127.jar / paper-1.21.11-pre5.jar
        m = re.fullmatch(r"(?:paper|spigot)-(\d+(?:\.\d+)+)(?:-(.+?))?\.jar", name, re.I)
        if not m:
            return None, "", ""
        tail = (m.group(2) or "").strip()
        if not tail:
            return m.group(1), "", ""
        label = tail if re.search(r"[a-z]", tail, re.I) else f"build {tail}"
        return m.group(1), label, f"构建 {tail}"

    if kind == "forge":                      # forge-1.7.10-10.12.2.1161-mc172-universal.jar
        m = re.fullmatch(r"forge-(\d+(?:\.\d+){1,2}(?:_pre\d+)?)-(.+?)\.(?:jar|zip)", name, re.I)
        if not m:
            return None, "", ""
        mc, tail = m.group(1), m.group(2)
        kind_label = ""
        # 老版本（1.1–1.5.2）上游只有 -server.zip / -universal.zip，扩展名不同而已
        for suf, label in (("-installer", "安装器"), ("-universal", ""), ("-server", "服务端包")):
            if tail.endswith(suf):
                tail = tail[: -len(suf)]
                kind_label = label
        pre = ""
        mp = re.fullmatch(r"(\d+(?:\.\d+){1,2})_(pre\d+)", mc)
        if mp:
            mc, pre = mp.group(1), mp.group(2)
        parts = [tail, pre, kind_label]
        variant = " · ".join(x for x in parts if x)
        return mc, variant, f"Forge {tail}"

    if kind == "fabric":
        m = re.fullmatch(r"fabric-server-mc\.([\d.]+)-loader\.([\d.]+)-launcher\.([\d.]+)\.jar",
                         name, re.I)
        if not m:
            return None, "", ""
        return (m.group(1), f"loader {m.group(2)}",
                f"Fabric loader {m.group(2)} / 启动器 {m.group(3)}")

    if kind == "mohist":
        m = re.fullmatch(r"mohist-(\d+(?:\.\d+)+)-(\d+)-server\.jar", name, re.I)
        return (m.group(1), f"build {m.group(2)}", f"Mohist build {m.group(2)}") if m else (None, "", "")

    if kind == "waterfall":                  # waterfall-1.19-500.jar
        m = re.fullmatch(r"waterfall-(\d+(?:\.\d+)+)(?:-(\d+))?\.jar", name, re.I)
        if not m:
            return None, "", ""
        return m.group(1), (f"build {m.group(2)}" if m.group(2) else ""), ""

    if kind == "velocity":                   # velocity-3.1.2-SNAPSHOT-172.jar
        m = re.fullmatch(r"velocity-(\d+(?:\.\d+)+)(?:-(.+))?\.jar", name, re.I)
        if not m:
            return None, "", ""
        return m.group(1), (m.group(2) or ""), ""

    if kind == "flavor":
        # Geyser-Spigot-latest.jar / Geyser-Spigot.1244.jar / Geyser-Spigot-1.19.2.jar
        # / floodgate-Geyser-Spigot-latest.jar
        # 版本轴 = 平台变体（Spigot / Velocity / Standalone …），构建号放变体。
        m = re.fullmatch(r"(?:geyser|floodgate)-(.+)\.jar", name, re.I)
        if not m:
            return None, "", ""
        # 版本轴统一用 Geyser / Floodgate 自己的版本号（官方 API 给的就是这个），
        # 归档站里只有「平台 + 构建号」的文件统一挂到 latest 条目，平台进变体，
        # 否则会出现「Spigot」「ViaProxy」这种把平台当版本号的条目。
        body = m.group(1)
        if body.lower().endswith("-latest"):
            return "latest", body[:-7], "最新构建"
        mv = re.fullmatch(r"(.+?)-(\d+(?:[.\-]\d+)+)$", body)      # Geyser-Spigot-1.19.2
        if mv:
            return "latest", f"{mv.group(1)} · 旧版 {mv.group(2)}", ""
        mb = re.fullmatch(r"(.+)\.(\d+)$", body)                    # Geyser-Spigot.1244 / fabric.90
        if mb:
            return "latest", f"{mb.group(1)} · build {mb.group(2)}", ""
        md = re.fullmatch(r"(.+)-(\d{6,})$", body)                  # floodgate-spigot-20220811
        if md:
            return "latest", f"{md.group(1)} · 构建 {md.group(2)}", ""
        return "latest", body, ""

    if kind == "nukkit":
        m = re.fullmatch(r"nukkitx?[\s.\-_]*(?:PM1E[\s.\-_]*)?(latest|\d+(?:\.\d+)+)\.jar", name, re.I)
        return (m.group(1), "", "") if m else (None, "", "")

    if kind == "powernukkit":
        # powernukkit-1.6.1.0-PN-shaded.jar / -PN-20220925.195118-14-shaded.jar / 1.19.10.jar
        m = re.fullmatch(r"(?:powernukkit[- ]?)?(\d+(?:\.\d+)+)"
                         r"(?:-PN(?:-ALPHA\.\d+)?)?(?:-\d{8}\.\d+-\d+)?(?:-shaded)?\.jar", name, re.I)
        return (m.group(1), "", "") if m else (None, "", "")

    if kind == "powernukkitx":
        m = re.fullmatch(r"PowerNukkitX-(\d+(?:\.\d+)+)\.zip", name, re.I)
        return (m.group(1), "", "") if m else (None, "", "")

    if kind == "powernukkitx_core":       # Core/1.19.80-r3.jar
        m = re.fullmatch(r"(\d+(?:\.\d+)+)-r(\d+)\.jar", name, re.I)
        if not m:
            return None, "", ""
        return m.group(1), f"build r{m.group(2)}", f"PowerNukkitX build r{m.group(2)}"

    if kind == "pocketmine":
        m = re.fullmatch(r"(?:PocketMine(?:MP)?[-\s])?(\d+(?:\.\d+)+)\.phar", name, re.I)
        return (m.group(1), "", "") if m else (None, "", "")

    if kind == "php":
        m = re.fullmatch(r"PHP-(\d+(?:\.\d+)+)-Linux-x86_64\.(?:tar\.gz|zip)", name, re.I)
        return (m.group(1), "", f"PHP {m.group(1)} 运行时") if m else (None, "", "")

    if kind == "bds":                        # bedrock-server-1.26.60.6.zip / -1.26.70.21-Linux.zip
        m = re.fullmatch(r"bedrock-server-(\d+(?:\.\d+)+?)(?:-(Linux|Windows?))?\s*\.zip", name, re.I)
        if not m:
            return None, "", ""
        plat = {"linux": "Linux", "window": "Windows", "windows": "Windows"}.get(
            (m.group(2) or "").lower(), "")
        return m.group(1), plat, ""

    if kind == "liteloader":                 # Bedrock-1.19.41.01-LL.zip / -LL-Beta-2.zip
        # 命名有两套：Bedrock-1.19.41.01-LL-Beta-2.zip / Bedrock-1.17.32-LXL2.zip
        m = re.fullmatch(r"Bedrock-(\d+(?:\.\d+)+)-(?:LL|LXL)-?(.+)?\.zip", name, re.I)
        if not m:
            return None, "", ""
        tail = (m.group(2) or "").strip()
        if not tail:
            variant = "稳定版"
        elif tail.lower().startswith("beta"):
            rest = tail[4:].lstrip("-")
            variant = "Beta" + (f" 修订 {rest}" if rest else "")
        else:
            variant = f"修订 {tail}"
        return m.group(1), variant, "LiteLoader 补丁包"

    if kind == "levilamina":                 # LeviLamina-v0.8.1.zip / -v1.2.0-rc.1.zip
        m = re.fullmatch(r"LeviLamina-v(\d+(?:\.[\d]+)+(?:-[\w.]+)?)\.(?:zip|tar\.gz)", name, re.I)
        return (m.group(1), "", "LeviLamina 本体") if m else (None, "", "")

    return None, "", ""


def sync_nullatom():
    stores, count, skipped = {}, 0, []
    for path, core, kind, fixed_variant, channel, exts in NULLATOM_SPECS:
        try:
            payload = http_json(NULLATOM_API, "nullatom/" + path.strip("/").replace("/", "_"),
                                ttl=TTL["nullatom"], method="POST", payload={"path": path})
        except Exception as exc:                       # noqa: BLE001
            log(f"nullatom {path}: 请求失败 {str(exc)[:90]}")
            continue
        if payload.get("code") != 200:
            log(f"nullatom {path}: code={payload.get('code')}")
            continue
        for item in payload.get("list") or []:
            if not item.get("is_file"):
                continue
            name = str(item.get("name") or "")
            if not name.lower().endswith(exts):
                continue
            size = int(item.get("size") or 0)
            if 0 < size < 4096:           # 占位文件
                continue
            ver, variant, note = parse_nullatom_name(kind, name)
            if not ver:
                skipped.append(f"{path}/{name}")
                continue
            parts = [fixed_variant, variant] if fixed_variant else [variant]
            variant = " · ".join(p for p in parts if p)
            entry = add(stores, core, ver, channel=channel,
                        released=str(item.get("created_at") or "")[:10], note=note)
            add_offer(entry, "nullatom", "NullAtom · 原站页面",
                      nullatom_page(item.get("path")),
                      kind="site", variant=variant, size=size or None,
                      note=note or "原子资源归档")
            count += 1
    log(f"nullatom: {sum(len(v) for v in stores.values())} 条版本 / {count} 个文件")
    if skipped:
        log(f"nullatom: {len(skipped)} 个文件名未识别，例如 {skipped[:6]}")
    return stores


# ---------------------------------------------------------------- 2. FastMirror
FM_CORES = {
    "paper": "Paper", "purpur": "Purpur", "velocity": "Velocity", "folia": "Folia",
    "arclight": "Arclight", "catserver": "CatServer", "bungeecord": "BungeeCord",
    "nukkit": "Nukkit", "pocketmine": "PocketMine", "leaves": "Leaves",
    "forge": "Forge", "fabric": "Fabric", "vanilla": "Vanilla",
}
FM_MAX_VERSIONS = 0           # 0 = 该核心的全部 MC 版本；api/v3 按 IP 限流，靠多轮缓存逐轮填满
FM_HEAD_PACE = 0.35           # 每次 HEAD 之间留间隔，避免 CDN 把突发请求判成爬虫回 403


def sync_fastmirror():
    stores, count = {}, 0
    for core, fm_name in FM_CORES.items():
        try:
            meta = http_json(f"https://download.fastmirror.net/api/v3/{fm_name}",
                             f"fastmirror/meta_{fm_name}", ttl=TTL["fastmirror"])
        except QuotaExceeded as exc:
            log(f"fastmirror: {str(exc)[:90]}，本轮熔断")
            return stores
        except Exception as exc:                       # noqa: BLE001
            log(f"fastmirror {fm_name}: 清单失败 {str(exc)[:80]}")
            continue
        versions = [v for v in ((meta.get("data") or {}).get("mc_versions") or [])
                    if v and v != "general"]
        versions = sorted(versions, key=vtuple, reverse=True)
        if FM_MAX_VERSIONS:
            versions = versions[:FM_MAX_VERSIONS]
        for mcver in versions:
            try:
                detail = http_json(f"https://download.fastmirror.net/api/v3/{fm_name}/{mcver}",
                                   f"fastmirror/{fm_name}_{mcver}", ttl=TTL["fastmirror"],
                                   pace=0.35)
            except QuotaExceeded as exc:
                log(f"fastmirror: {str(exc)[:90]}，本轮熔断（已缓存版本保留，下一轮继续）")
                return stores
            except Exception as exc:                   # noqa: BLE001
                log(f"fastmirror {fm_name}/{mcver}: 失败 {str(exc)[:70]}")
                continue
            builds = (detail.get("data") or {}).get("builds") or []
            if not builds:
                continue
            build = builds[0]
            core_ver = str(build.get("core_version") or "")
            # 只有加载器后缀（1.21.1-neoforge / 1.21-forge / 1.20-fabric）才拆开；
            # `26.3-snapshot-3`、`1.21.5-pre1` 是真实的快照/预发布版本号，
            # 拆开会把它们并进正式版里，导致页面上看不到快照。
            ml = re.fullmatch(r"(.+?)-(forge|neoforge|fabric)", mcver)
            if ml:
                base, flavor = ml.group(1), ml.group(2)
            else:
                base, flavor = mcver, ""
            label = " · ".join(x for x in (flavor, core_ver) if x)
            url = f"https://download.fastmirror.net/download/{fm_name}/{mcver}/{core_ver}"
            # CDN 对密集 HEAD 会回 403（不是文件不存在）。410/404 直接跳过，
            # 403 冷却 20s 重试一次，仍失败才放弃——否则一轮跑下来会白白丢掉版本。
            status, length, fname = curl_head(url)
            if status == 403:
                time.sleep(20)
                status, length, fname = curl_head(url)
            if status != 200:
                log(f"fastmirror {fm_name}/{mcver}: HEAD {status}")
                continue
            time.sleep(FM_HEAD_PACE)
            entry = add(stores, core, base,
                        released=str(build.get("update_time") or "")[:10])
            add_offer(entry, "fastmirror", "FastMirror 无极镜像", url,
                      variant=label, size=length,
                      sha256=str(build.get("sha1") or ""),
                      note=f"{core_ver}{' · ' + fname if fname else ''}")
            count += 1
    log(f"fastmirror: {sum(len(v) for v in stores.values())} 条版本 / {count} 个构建")
    return stores


# ---------------------------------------------------------------- 2b. NeoForge
NEOFORGE_META = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"
NEOFORGE_LEGACY = "https://maven.neoforged.net/releases/net/neoforged/forge/maven-metadata.xml"
NEOFORGE_BASE = "https://maven.neoforged.net/releases/net/neoforged"
NEOFORGE_MAX_BUILDS = 3


def curl_text(url, key, ttl):
    """带缓存的纯文本抓取（maven-metadata.xml 不是 JSON）。"""
    path = CACHE / (re.sub(r"[^0-9A-Za-z._-]+", "_", key)[:150] + ".xml")
    if path.exists() and time.time() - path.stat().st_mtime < ttl:
        return path.read_text(encoding="utf-8", errors="replace")
    proc = subprocess.run(["curl", "-sS", "-m", "60", "-A", UA, "-L", url],
                          capture_output=True, text=True)
    if not proc.stdout:
        raise RuntimeError(f"{url} 空响应: {proc.stderr[:80]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(proc.stdout, encoding="utf-8")
    return proc.stdout


def mc_of_neoforge(ver):
    """NeoForge 版本号 → 对应 MC 版本。

    21.1.265 → 1.21.1、20.4.123 → 1.20.4、21.0.5 → 1.21（前两段是 MC 版本，
    第三段是构建号）；26.3.0.99 → 26.3、26.1.2.123 → 26.1.2（26.x 起四段式，
    第三段是 MC 补丁号）。
    """
    m = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(ver))
    if not m:
        return None
    a, b, c, d = m.groups()
    if int(a) >= 26:
        if d is not None:
            return f"{a}.{b}" + (f".{c}" if c and c != "0" else "")
        return f"{a}.{b}"
    return f"1.{a}" + (f".{b}" if b != "0" else "")


def sync_neoforge():
    stores, count = {}, 0
    groups = []
    try:
        meta = curl_text(NEOFORGE_META, "neoforge/neoforge", TTL["fabric"])
        groups.append(("neoforge", [v for v in re.findall(r"<version>([^<]+)</version>", meta)
                                    if re.fullmatch(r"\d+(?:\.\d+){1,3}", v)]))
    except Exception as exc:                           # noqa: BLE001
        log(f"neoforge: 官方 maven 元数据失败 {str(exc)[:90]}")
    try:
        legacy = curl_text(NEOFORGE_LEGACY, "neoforge/forge", TTL["fabric"])
        groups.append(("forge", [v for v in re.findall(r"<version>([^<]+)</version>", legacy)
                                 if re.fullmatch(r"\d+(?:\.\d+)+-[\d.]+", v)]))
    except Exception as exc:                           # noqa: BLE001
        log(f"neoforge: 1.20.1 历史元数据失败 {str(exc)[:90]}")

    for coord, versions in groups:
        by_mc = {}
        for ver in versions:
            mc = mc_of_neoforge(ver) if coord == "neoforge" else str(ver).split("-")[0]
            if not mc:
                continue
            by_mc.setdefault(mc, []).append(ver)
        for mc, vers in by_mc.items():
            ordered = sorted(vers, key=vtuple, reverse=True)
            mc_entry = None
            for ver in ordered[:NEOFORGE_MAX_BUILDS]:
                url = f"{NEOFORGE_BASE}/{coord}/{ver}/{coord}-{ver}-installer.jar"
                status, length, _ = curl_head(url)
                if status != 200 or not length:
                    log(f"neoforge {ver}: HEAD {status}/{length}")
                    continue
                mc_entry = add(stores, "neoforge", mc)
                add_offer(mc_entry, "neoforge", "NeoForge 官方 maven", url,
                          variant=f"{ver} · 安装器", size=length,
                          note=f"NeoForge {ver} 安装器（java -jar … -installServer）")
                count += 1
            if mc_entry is not None:
                listed = [[ver, f"{NEOFORGE_BASE}/{coord}/{ver}/{coord}-{ver}-installer.jar"]
                          for ver in ordered]
                seen = {u for _, u in listed}
                for item in (mc_entry.get("all_builds") or {}).get("neoforge") or []:
                    if item[1] not in seen:
                        listed.append(item)
                set_all_builds(mc_entry, "neoforge", listed)
    log(f"neoforge: {count} 个安装器 / {sum(len(v) for v in stores.values())} 条版本")
    return stores


# ---------------------------------------------------------------- 2c. Mojang 官方服务端
def sync_mojang_server():
    """Vanilla 官方 server.jar。

    直接读 sync.py 已经抓好的 Mojang 版本 JSON（`cache/mojang/<版本>.json` 共 922 份），
    里面有 `downloads.server` 的官方直链、体积与 SHA-1——这是 Vanilla 的**官方来源**，
    比归档站/国内镜像都权威，而且覆盖全部历史版本。
    """
    stores, count = {}, 0
    try:
        doc = json.loads((DATA / "java.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log("mojang_server: 缺少 data/java.json，跳过")
        return stores
    cache_dir = Path("/data/minecraft-sources/cache/mojang")
    for ver in doc.get("versions") or []:
        vid = ver.get("v") or ""
        info = None
        cache = cache_dir / f"{vid}.json"
        if cache.exists():
            try:
                info = json.loads(cache.read_text(encoding="utf-8"))
            except ValueError:
                info = None
        if info is None:
            meta = ver.get("meta") or {}
            url = meta.get("manifest") or (meta.get("mojang") or {}).get("manifest")
            if not url:
                continue
            try:
                info = http_json(url, f"mojang_version/{vid}", ttl=30 * 86400)
            except Exception as exc:                   # noqa: BLE001
                log(f"mojang_server {vid}: {str(exc)[:60]}")
                continue
        srv = (info.get("downloads") or {}).get("server") or {}
        if not srv.get("url"):
            continue
        entry = add(stores, "vanilla", vid, channel=ver.get("channel") or "release",
                    released=ver.get("released") or "")
        add_offer(entry, "mojang", "Mojang 官方 · 服务端 JAR", srv["url"],
                  variant="官方 server.jar", size=srv.get("size"),
                  note=f"官方直链 · SHA-1 {srv.get('sha1') or ''}")
        count += 1
    log(f"mojang_server: {count} 个官方 server.jar")
    return stores


# ---------------------------------------------------------------- 2d. Forge 官方 maven
FORGE_META = "https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml"
FORGE_BUILDS = 3          # 每个 MC 版本保留最新 N 个构建（元数据里有 5000+ 个）
# 1.6 以前没有 installer，官方产物是 -universal.zip；只试 installer 会让
# 1.1–1.5.1 这 15 个 MC 版本整段缺失（2026-10-28 实测：78 个里只收录 63 个）。
FORGE_ARTIFACTS = (("-installer.jar", "安装器"), ("-universal.zip", "universal 包"))


def sync_forge_official():
    """Forge 官方 maven：maven-metadata 里是 `MC版本-Forge版本`，覆盖全部历史。"""
    stores, count = {}, 0
    try:
        xml = curl_text(FORGE_META, "forge/maven-metadata", TTL["forge_official"])
    except Exception as exc:                           # noqa: BLE001
        log(f"forge_official: 元数据失败 {str(exc)[:90]}")
        return stores
    by_mc = {}
    for item in re.findall(r"<version>([^<]+)</version>", xml):
        mc, _, fv = item.partition("-")
        if not mc or not fv:
            continue
        by_mc.setdefault(mc, []).append(fv)
    for mc, builds in by_mc.items():
        ordered = sorted(builds, key=vtuple, reverse=True)
        mc_entry, chosen = None, None
        for fv in ordered[:FORGE_BUILDS]:
            for suffix, label in FORGE_ARTIFACTS:
                url = (f"https://maven.minecraftforge.net/net/minecraftforge/forge/"
                       f"{mc}-{fv}/forge-{mc}-{fv}{suffix}")
                status, length, _ = curl_head(url)
                if status != 200 or not length:
                    continue
                mc_entry = add(stores, "forge", mc)
                add_offer(mc_entry, "forge_official", "Forge 官方 maven", url,
                          variant=f"{fv} · {label}", size=length,
                          note=f"Forge {mc}-{fv} {label}")
                count += 1
                chosen = suffix
                break
        if mc_entry is not None and chosen:
            # 官方 maven 里该 MC 版本共有多少个构建 + 官方文件页（全量列表入口）
            mc_entry["builds_total"] = len(builds)
            mc_entry["builds_url"] = ("https://files.minecraftforge.net/net/minecraftforge/"
                                      f"forge/index_{mc}.html")
            # 全部构建：产物后缀按该版本实际可用的那个（新版本 installer、1.6 以前 universal）
            set_all_builds(mc_entry, "forge_official", [
                [fv, f"https://maven.minecraftforge.net/net/minecraftforge/forge/"
                     f"{mc}-{fv}/forge-{mc}-{fv}{chosen}"] for fv in ordered])
    log(f"forge_official: {count} 个构建 / {len(by_mc)} 个 MC 版本")
    return stores


# ---------------------------------------------------------------- 2e. Leaves
def sync_leaves():
    """Leaves（生电向 Paper 分支）官方 GitHub Releases，逐页取全部历史构建。"""
    stores, count = {}, 0
    for page in range(1, 6):
        try:
            rel = http_json(
                "https://api.github.com/repos/LeavesMC/Leaves/releases"
                f"?per_page=100&page={page}", f"github/leaves_{page}", ttl=TTL["github"])
        except Exception as exc:                       # noqa: BLE001
            log(f"leaves p{page}: {str(exc)[:70]}")
            break
        if not isinstance(rel, list) or not rel:
            break
        for item in rel:
            for asset in item.get("assets") or []:
                m = re.fullmatch(r"leaves-(\d+(?:\.\d+)+)\.jar",
                                 str(asset.get("name") or ""), re.I)
                if not m:
                    continue
                entry = add(stores, "leaves", m.group(1),
                            released=str(item.get("published_at") or "")[:10])
                add_offer(entry, "github", "Leaves 官方 GitHub Releases",
                          asset.get("browser_download_url") or "",
                          variant=str(item.get("tag_name") or ""),
                          size=asset.get("size"),
                          note=f"Leaves {item.get('tag_name')}")
                count += 1
        if len(rel) < 100:
            break
    log(f"leaves: {count} 个构建 / {sum(len(v) for v in stores.values())} 条版本")
    return stores


# ---------------------------------------------------------------- 2f. Sponge
SPONGE_PROJECTS = {"spongeforge": "spongeforge", "spongevanilla": "spongevanilla",
                   "spongeneo": "spongeneo"}
SPONGE_REPO = "https://repo.spongepowered.org/repository/maven-public/org/spongepowered"
SPONGE_BUILDS = 1         # 每个 MC 版本保留最新 1 个构建


def _sponge_url(artifact, ver):
    """Sponge 的成品是 `-universal.jar`（混合端），SpongeVanilla 可能只有普通 jar。"""
    base = f"{SPONGE_REPO}/{artifact}/{ver}/{artifact}-{ver}"
    for suffix in ("-universal.jar", ".jar"):
        status, length, _ = curl_head(base + suffix)
        if status == 200 and length:
            return base + suffix, length
    return "", 0


def sync_sponge():
    stores, count = {}, 0
    for core, artifact in SPONGE_PROJECTS.items():
        try:
            xml = curl_text(f"{SPONGE_REPO}/{artifact}/maven-metadata.xml",
                            f"sponge/{artifact}", TTL["sponge"])
        except Exception as exc:                       # noqa: BLE001
            log(f"sponge {artifact}: 元数据失败 {str(exc)[:80]}")
            continue
        by_mc = {}
        for ver in re.findall(r"<version>([^<]+)</version>", xml):
            mc = ver.split("-")[0]
            if not re.fullmatch(r"\d+(?:\.\d+)+", mc):
                continue
            by_mc.setdefault(mc, []).append(ver)
        for mc, vers in by_mc.items():
            for ver in sorted(vers, key=vtuple, reverse=True)[:SPONGE_BUILDS]:
                url, length = _sponge_url(artifact, ver)
                if not url:
                    continue
                entry = add(stores, core, mc)
                add_offer(entry, "sponge", "Sponge 官方 maven", url,
                          variant=ver, size=length, note=f"{artifact} {ver}")
                count += 1
    log(f"sponge: {count} 个构建 / {sum(len(v) for v in stores.values())} 条版本")
    return stores


# ---------------------------------------------------------------- 2g. BungeeCord
def sync_bungeecord():
    """BungeeCord 只有 Jenkins 构建（没有版本号），取最近 8 个成功构建。"""
    stores, count = {}, 0
    try:
        info = http_json("https://hub.spigotmc.org/jenkins/job/BungeeCord/api/json"
                         "?tree=lastSuccessfulBuild[number]", "bungeecord/last",
                         ttl=TTL["bungeecord"])
    except Exception as exc:                           # noqa: BLE001
        log(f"bungeecord: Jenkins 失败 {str(exc)[:80]}")
        return stores
    last = int((info.get("lastSuccessfulBuild") or {}).get("number") or 0)
    # 全部构建清单（BungeeCord 没有版本号，上游已有 2000+ 个成功构建）
    try:
        listing = http_json("https://hub.spigotmc.org/jenkins/job/BungeeCord/api/json"
                            "?tree=builds[number,result]{0,4000}", "bungeecord/builds",
                            ttl=TTL["bungeecord"])
        nums = sorted([int(b["number"]) for b in (listing.get("builds") or [])
                       if b.get("number") and b.get("result") in (None, "SUCCESS")],
                      reverse=True)
    except Exception as exc:                           # noqa: BLE001
        log(f"bungeecord: 构建清单失败 {str(exc)[:70]}")
        nums = []
    for build in range(last, last - 8, -1):
        if build <= 0:
            break
        url = (f"https://hub.spigotmc.org/jenkins/job/BungeeCord/{build}"
               f"/artifact/bootstrap/target/BungeeCord.jar")
        status, length, _ = curl_head(url)
        if status != 200 or not length:
            continue
        entry = add(stores, "bungeecord", str(build))
        add_offer(entry, "bungeecord", "SpigotMC Jenkins", url,
                  variant=f"构建 {build}", size=length,
                  note=f"BungeeCord build {build}")
        count += 1
    # 全部构建挂到「最新那个卡片」上：BungeeCord 的 2000+ 个构建没有版本语义，
    # 每个卡片都复制一份会让数据量翻几十倍。
    newest = stores.get("bungeecord", {}).get(str(last))
    if newest is not None and nums:
        set_all_builds(newest, "bungeecord", [
            [f"构建 {n}", f"https://hub.spigotmc.org/jenkins/job/BungeeCord/{n}"
                          f"/artifact/bootstrap/target/BungeeCord.jar"] for n in nums])
    log(f"bungeecord: {count} 个构建（最新 {last}，上游共 {len(nums)} 个成功构建）")
    return stores


# ---------------------------------------------------------------- 2h. 基岩版官方 GitHub Releases
GITHUB_SPECS = [
    ("pocketmine", "pmmp/PocketMine-MP", r"PocketMine-MP\.phar", "PocketMine-MP"),
]


def sync_github_bedrock():
    """基岩版服务端的官方发布页（GitHub Releases），补归档站缺的历史版本。"""
    stores, count = {}, 0
    for core, repo, pattern, label in GITHUB_SPECS:
        for page in range(1, 4):
            try:
                rel = http_json(
                    f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}",
                    f"github/{repo.replace('/', '_')}_{page}", ttl=TTL["github"])
            except Exception as exc:                   # noqa: BLE001
                log(f"github {repo} p{page}: {str(exc)[:70]}")
                break
            if not isinstance(rel, list) or not rel:
                break
            for item in rel:
                tag = str(item.get("tag_name") or "")
                if not is_version(tag):
                    continue
                for asset in item.get("assets") or []:
                    if not re.fullmatch(pattern, str(asset.get("name") or ""), re.I):
                        continue
                    entry = add(stores, core, tag,
                                released=str(item.get("published_at") or "")[:10])
                    add_offer(entry, "github", f"{label} 官方 GitHub Releases",
                              asset.get("browser_download_url") or "",
                              size=asset.get("size"), note=f"{label} {tag}")
                    count += 1
            if len(rel) < 100:
                break
    log(f"github_bedrock: {count} 个构建 / {sum(len(v) for v in stores.values())} 条版本")
    return stores


# ---------------------------------------------------------------- 2i. 其它核心的官方 GitHub Releases
GITHUB_CORES = [
    # Arclight：arclight-<loader>-<mcver>-<modver>.jar（同一 release 里 fabric/forge/neoforge 三选一）
    dict(core="arclight", repo="IzzelAliz/Arclight", label="Arclight",
         asset=r"arclight-(fabric|forge|neoforge)-(\d+(?:\.\d+)+)-(.+)\.jar"),
    # CatServer：CatServer-<mcver>-<hash>-server.jar / CatServer-<hash>-universal.jar
    dict(core="catserver", repo="Luohuayu/CatServer", label="CatServer",
         asset=r"CatServer-(?:(\d+(?:\.\d+)+)-)?([0-9a-f]+)-(?:server|universal)\.jar"),
    # LeviLamina：只收 server-release 包
    dict(core="levilamina", repo="LiteLDev/LeviLamina", label="LeviLamina",
         asset=r"levilamina-v(.+)-server-release-windows-x64\.zip"),
    dict(core="powernukkit", repo="PowerNukkit/PowerNukkit", label="PowerNukkit",
         asset=r"powernukkit-(\d+(?:\.\d+)+)-PN-shaded\.jar"),
    dict(core="powernukkitx", repo="PowerNukkitX/PowerNukkitX", label="PowerNukkitX",
         asset=r"powernukkitx\.jar"),
    # PHP-Binaries 是 PocketMine 官方维护的 PHP 运行时（Linux x86_64 / PM5）
    dict(core="php", repo="pmmp/PHP-Binaries", label="PHP-Binaries",
         asset=r"PHP-(\d+(?:\.\d+)+)(?:-Linux-x86_64-PM5\.tar\.gz)"),
    # Paper / Folia 的热门下游分支：官方只发 GitHub Releases，没有独立下载站
    dict(core="leaf", repo="Winds-Studio/Leaf", label="Leaf",
         asset=r"leaf-(\d+(?:\.\d+)+)-(\d+)\.jar"),
    dict(core="gale", repo="GaleMC/Gale", label="Gale",
         asset=r"gale-(\d+(?:\.\d+)+)-R([\d.]+)\.jar"),
    dict(core="lophine", repo="LophineLabs/Lophine", label="Lophine",
         asset=r"lophine-(\d+(?:\.\d+)+)-paperclip\.jar"),
    dict(core="deerfolia", repo="LunaDeerMC/DeerFolia", label="DeerFolia",
         asset=r"deerfolia-(\d+(?:\.\d+)+)-([0-9a-f]+)\.jar"),
    dict(core="deerfoliaplus", repo="LunaDeerMC/DeerFoliaPlus", label="DeerFoliaPlus",
         asset=r"deerfoliaplus-(\d+(?:\.\d+)+)-([0-9a-f]+)\.jar"),
]
GITHUB_MAX_PAGES = 5


def sync_github_cores():
    """Arclight / CatServer / LeviLamina / PowerNukkit(X) 的官方 GitHub Releases。

    这些核心没有独立下载站，官方二进制就发在 GitHub Releases；归档站只有零星版本，
    补上官方源后它们的「官方覆盖率」才不是 0。
    """
    stores, count = {}, 0
    for spec in GITHUB_CORES:
        core, repo, label = spec["core"], spec["repo"], spec["label"]
        pattern = re.compile(spec["asset"], re.I)
        for page in range(1, GITHUB_MAX_PAGES + 1):
            try:
                rel = http_json(
                    f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}",
                    f"github/{repo.replace('/', '_')}_{page}", ttl=TTL["github"])
            except Exception as exc:                   # noqa: BLE001
                log(f"github {repo} p{page}: {str(exc)[:70]}")
                break
            if not isinstance(rel, list) or not rel:
                break
            for item in rel:
                tag = str(item.get("tag_name") or "")
                for asset in item.get("assets") or []:
                    m = pattern.fullmatch(str(asset.get("name") or ""))
                    if not m:
                        continue
                    groups = m.groups()
                    if core == "arclight":
                        ver, variant = groups[1], f"{groups[0]} · {groups[2]}"
                    elif core == "catserver":
                        ver, variant = groups[0], f"构建 {groups[1]}"
                        if not ver:
                            continue                    # universal 包没有 MC 版本，无法归档
                    elif core in ("powernukkit", "levilamina"):
                        ver, variant = groups[0], ""
                    elif core == "php":
                        # PHP 每个 minor 有几十个补丁构建，变体必须带 tag 才分得清
                        ver, variant = groups[0], tag
                    elif core == "leaf":
                        ver, variant = groups[0], f"build {groups[1]}"
                    elif core == "gale":
                        ver, variant = groups[0], f"R{groups[1]}"
                    elif core == "lophine":
                        # lophine-<mc>-paperclip.jar，构建标识只在 tag 里
                        ver, variant = groups[0], tag
                    elif core in ("deerfolia", "deerfoliaplus"):
                        ver, variant = groups[0], groups[1]
                    else:                               # powernukkitx：版本取 tag
                        ver, variant = tag, ""
                        if not is_version(ver):
                            continue
                    entry = add(stores, core, ver,
                                released=str(item.get("published_at") or "")[:10])
                    add_offer(entry, "github", f"{label} 官方 GitHub Releases",
                              asset.get("browser_download_url") or "",
                              variant=variant or "", size=asset.get("size"),
                              note=f"{label} {tag}")
                    count += 1
            if len(rel) < 100:
                break
    log(f"github_cores: {count} 个构建 / {sum(len(v) for v in stores.values())} 条版本")
    return stores


# ---------------------------------------------------------------- 3. PaperMC
PAPER_PROJECTS = {"paper": "paper", "velocity": "velocity", "waterfall": "waterfall",
                  "folia": "folia"}


def sync_papermc():
    stores, count = {}, 0
    for core, project in PAPER_PROJECTS.items():
        try:
            info = http_json(f"https://fill.papermc.io/v3/projects/{project}",
                             f"papermc/project_{project}", ttl=TTL["papermc"])
        except Exception as exc:                       # noqa: BLE001
            log(f"papermc {project}: 版本清单失败 {str(exc)[:80]}")
            continue
        versions = []
        for bucket in (info.get("versions") or {}).values():
            versions.extend(bucket if isinstance(bucket, list) else [bucket])
        # 官方 fill v3 的版本清单里既有正式版，也有 `1.21.11-pre5` / `26.3-rc-3` 这类
        # 预发布与 RC——它们同样是官方构建，之前被「只留纯数字」的正则整批丢掉。
        versions = [v for v in dict.fromkeys(versions)
                    if re.fullmatch(r"\d+(?:\.\d+)+(?:-(?:pre|rc)\d+)?", v)]
        for ver in versions:
            try:
                builds = http_json(
                    f"https://fill.papermc.io/v3/projects/{project}/versions/{ver}/builds",
                    f"papermc/{project}_{ver}", ttl=TTL["papermc"], pace=1.05)
            except Exception as exc:                   # noqa: BLE001
                log(f"papermc {project}/{ver}: 构建失败 {str(exc)[:70]}")
                continue
            if not isinstance(builds, list) or not builds:
                continue
            stable = [b for b in builds if str(b.get("channel")).upper() == "STABLE"]
            build = (stable or builds)[0]
            dl = (build.get("downloads") or {}).get("server:default") or {}
            if not dl.get("url"):
                continue
            entry = add(stores, core, ver, released=str(build.get("time") or "")[:10])
            add_offer(entry, "papermc", "PaperMC 官方 API", dl["url"],
                      variant=f"build {build.get('id')}", size=dl.get("size"),
                      sha256=((dl.get("checksums") or {}).get("sha256") or ""),
                      note=f"build {build.get('id')} · {dl.get('name') or ''}")
            # 该版本的全部构建（Paper 1.12.2 就有 403 个），按构建号倒序列全
            listed = []
            for b in sorted(builds, key=lambda x: int(x.get("id") or 0), reverse=True):
                d = (b.get("downloads") or {}).get("server:default") or {}
                if d.get("url"):
                    listed.append([f"build {b.get('id')}", d["url"]])
            set_all_builds(entry, "papermc", listed)
            count += 1
    log(f"papermc: {sum(len(v) for v in stores.values())} 条版本 / {count} 个构建")
    return stores


# ---------------------------------------------------------------- 4. Purpur
def sync_purpur():
    stores, count = {}, 0
    try:
        meta = http_json("https://api.purpurmc.org/v2/purpur", "purpur/versions",
                         ttl=TTL["purpur"])
    except Exception as exc:                           # noqa: BLE001
        log(f"purpur: 版本清单失败 {str(exc)[:90]}")
        return stores
    for ver in meta.get("versions") or []:
        try:
            latest = http_json(f"https://api.purpurmc.org/v2/purpur/{ver}/latest",
                               f"purpur/{ver}", ttl=TTL["purpur"], pace=0.4)
        except Exception as exc:                       # noqa: BLE001
            log(f"purpur/{ver}: 失败 {str(exc)[:70]}")
            continue
        build = latest.get("build")
        if not build:
            continue
        url = f"https://api.purpurmc.org/v2/purpur/{ver}/{build}/download"
        stamp = latest.get("timestamp")
        released = time.strftime("%Y-%m-%d", time.localtime(int(stamp) / 1000)) if stamp else ""
        entry = add(stores, "purpur", ver, released=released)
        add_offer(entry, "purpur", "Purpur 官方 API", url,
                  variant=f"build {build}", note=f"build {build}")
        # Purpur 每个版本也有上百个构建（1.21.x 常见 100+），全量按构建号倒序列出
        try:
            full = http_json(f"https://api.purpurmc.org/v2/purpur/{ver}",
                             f"purpur/{ver}_builds", ttl=TTL["purpur"], pace=0.4)
            ids = [str(b) for b in ((full.get("builds") or {}).get("all") or [])]
        except Exception as exc:                       # noqa: BLE001
            log(f"purpur/{ver}: 全部构建失败 {str(exc)[:60]}")
            ids = []
        ids = [b for b in ids if b.isdigit()]
        set_all_builds(entry, "purpur",
                       [[f"build {b}",
                         f"https://api.purpurmc.org/v2/purpur/{ver}/{b}/download"]
                        for b in sorted(ids, key=int, reverse=True)])
        count += 1
    log(f"purpur: {count} 个构建")
    return stores


# ---------------------------------------------------------------- 5. GeyserMC
GEYSER_PROJECTS = {"geyser": "geyser", "floodgate": "floodgate"}
GEYSER_MAX = 24


def sync_geyser():
    stores, count = {}, 0
    for core, project in GEYSER_PROJECTS.items():
        try:
            meta = http_json(f"https://download.geysermc.org/v2/projects/{project}",
                             f"geyser/project_{project}", ttl=TTL["geyser"])
        except Exception as exc:                       # noqa: BLE001
            log(f"geyser {project}: 清单失败 {str(exc)[:80]}")
            continue
        versions = sorted([v for v in meta.get("versions") or [] if is_version(v)],
                          key=vtuple, reverse=True)[:GEYSER_MAX]
        for ver in versions:
            try:
                builds = http_json(
                    f"https://download.geysermc.org/v2/projects/{project}/versions/{ver}/builds",
                    f"geyser/{project}_{ver}", ttl=TTL["geyser"], pace=0.4)
            except Exception as exc:                   # noqa: BLE001
                log(f"geyser {project}/{ver}: 失败 {str(exc)[:70]}")
                continue
            items = builds.get("builds") or []
            if not items:
                continue
            build = items[0]
            downloads = build.get("downloads") or {}
            if not downloads:
                continue
            entry = add(stores, core, ver, released=str(build.get("time") or "")[:10])
            for flavor, info in downloads.items():
                add_offer(entry, "geyser", "GeyserMC 官方 API",
                          f"https://download.geysermc.org/v2/projects/{project}/versions/"
                          f"{ver}/builds/{build.get('build')}/downloads/{flavor}",
                          variant=flavor, note=f"build {build.get('build')} · {flavor}")
                count += 1
    log(f"geyser: {sum(len(v) for v in stores.values())} 条版本 / {count} 个下载")
    return stores


# ---------------------------------------------------------------- 6. Mohist
def sync_mohist():
    stores, count = {}, 0
    try:
        meta = http_json("https://mohistmc.com/api/v2/projects", "mohist/projects",
                         ttl=TTL["mohist"])
    except Exception as exc:                           # noqa: BLE001
        log(f"mohist: 清单失败 {str(exc)[:90]}")
        return stores
    versions = []
    for project in meta if isinstance(meta, list) else []:
        if project.get("project") == "mohist":
            versions = project.get("versions") or []
    for ver in versions:
        try:
            payload = http_json(f"https://mohistmc.com/api/v2/projects/mohist/{ver}/builds",
                                f"mohist/{ver}", ttl=TTL["mohist"], pace=0.4)
        except Exception as exc:                       # noqa: BLE001
            log(f"mohist/{ver}: 失败 {str(exc)[:70]}")
            continue
        builds = payload.get("builds") or []
        if not builds:
            continue
        build = max(builds, key=lambda b: int(b.get("number") or 0))
        released = ""
        if build.get("createdAt"):
            released = time.strftime("%Y-%m-%d",
                                     time.localtime(int(build["createdAt"]) / 1000))
        url = build.get("url") or ""
        entry = add(stores, "mohist", ver, released=released)
        # 每个 MC 版本上游有一两百个 build，全量列出来（按钮只保留最新一个：
        # mohistmc 的下载端点常有 0 字节，逐条 HEAD 没有意义）。清单先挂上，
        # 即使最新构建验活失败也要保留历史构建入口。
        listed = [[str(b.get("number")), b.get("url")]
                  for b in builds if b.get("number") and b.get("url")]
        listed.sort(key=lambda x: int(x[0]) if x[0].isdigit() else 0, reverse=True)
        set_all_builds(entry, "mohist", listed)
        # 2026-10-28 实测：mohistmc 的下载端点（含 originUrl 代理）回 200 但
        # content-length: 0，等于死链；没有真实字节数就不挂按钮。
        status, length, _ = curl_head(url)
        if status != 200 or not length or length < 1_000_000:
            log(f"mohist/{ver}: 上游返回 {status} / {length} 字节，跳过该构建")
            continue
        add_offer(entry, "mohist", "Mohist 官方 API", url,
                  variant=f"build {build.get('number')}", size=length,
                  sha256=str(build.get("fileSha256") or ""),
                  note=f"build {build.get('number')} · Forge {build.get('forgeVersion') or ''}")
        count += 1
    log(f"mohist: {count} 个构建")
    return stores


# MCDownload BDS public history, independent from Mojang latest links.
def sync_mcdwei_bds():
    from mcdwei_bds import sync_stores
    return sync_stores(CACHE / "mcdwei-bds")

# ---------------------------------------------------------------- 7. Mojang BDS
def sync_bds():
    stores, count = {}, 0
    try:
        payload = http_json("https://net-secondary.web.minecraft-services.net/api/v1.0/download/links",
                            "bds/links", ttl=TTL["bds"])
    except Exception as exc:                           # noqa: BLE001
        log(f"bds: 官方清单失败 {str(exc)[:90]}")
        return stores
    mapping = {"serverBedrockWindows": ("Windows", "release"),
               "serverBedrockLinux": ("Linux", "release"),
               "serverBedrockPreviewWindows": ("Windows", "beta"),
               "serverBedrockPreviewLinux": ("Linux", "beta")}
    for link in ((payload.get("result") or {}).get("links") or []):
        kind = link.get("downloadType")
        if kind not in mapping:
            continue
        variant, channel = mapping[kind]
        url = link.get("downloadUrl") or ""
        m = re.search(r"bedrock-server-([\d.]+)\.zip", url)
        if not m:
            continue
        status, length, _ = curl_head(url)
        if status not in (200, 206):
            log(f"bds {variant}/{m.group(1)}: HEAD {status}")
            continue
        core = "bds_preview" if channel == "beta" else "bds"
        entry = add(stores, core, m.group(1), channel=channel)
        add_offer(entry, "bds", "Mojang 官方下载清单", url, variant=variant,
                  size=length, note="官方最新" + ("测试" if channel == "beta" else "正式"))
        count += 1
    log(f"bds: {count} 条官方直链")
    return stores


# ---------------------------------------------------------------- 小布 BDS
XBU_SITE = "https://mcdl.xbu.hk"


def sync_xiaobu_bds():
    """小布のMC版本库 `/api/data` 的 versions.bds（正式版 / 测试版）。

    上游只给 version 与 avail(win/linux)，**不给文件链接**：小布 2026-10 起把
    123 云盘直链改成站内 Turnstile + 服务端签发的一次性 gate 令牌，前端没有可抓的
    URL。所以这里只写源站入口 `kind="site"`，每个可用平台一条，链接指向该版本的
    深链 `#/bds/<stable|beta>?v=<上游原始版本号>`。`v` 是上游复制链接同款的身份标记：
    实测（2026-11-24）线上列表既不过滤也不高亮，所以只承诺「落到该版本所在的列表页」，
    不承诺自动定位。直链一律不编造；等上游放行白名单时另走探测分支。
    """
    from urllib.parse import quote

    stores, count = {}, 0
    try:
        payload = http_json(f"{XBU_SITE}/api/data", "xiaobu/data.json", ttl=TTL["bds"])
    except Exception as exc:                           # noqa: BLE001
        log(f"xiaobu_bds: api/data 失败 {str(exc)[:90]}")
        return stores
    buckets = (payload.get("versions") or {}).get("bds") or {}
    for bucket, channel in (("stable", "release"), ("beta", "beta")):
        base = f"{XBU_SITE}/#/bds/{bucket}"
        for it in buckets.get(bucket) or []:
            if not isinstance(it, dict):
                continue
            raw = str(it.get("version") or "").strip()
            if not raw:
                continue
            avail = it.get("avail") or {}
            core = "bds_preview" if channel == "beta" else "bds"
            entry = add(stores, core, raw, channel=channel)
            for flag, variant in (("win", "Windows"), ("linux", "Linux")):
                if not avail.get(flag):
                    continue
                # 同一版本的两个平台指向同一个源站页，但 add_offer / merge_all 都按
                # (source, url) 去重，URL 完全相同会让第二个平台被吞掉；加一个
                # 小布前端不读的平台参数（handleRoute 只取 `v`）让条目可区分。
                page = f"{base}?v={quote(raw, safe='')}&plat={flag}"
                add_offer(entry, "xiaobu", f"小布 · {variant}", page, kind="site",
                          variant=variant, note="去小布源站下载")
                count += 1
    log(f"xiaobu_bds: {sum(len(v) for v in stores.values())} versions, {count} offers")
    return stores


# ---------------------------------------------------------------- 8. Fabric
FABRIC_MAX = 24


def sync_fabric():
    stores, count = {}, 0
    try:
        loader = http_json("https://meta.fabricmc.net/v2/versions/loader", "fabric/loader",
                           ttl=TTL["fabric"])
        installer = http_json("https://meta.fabricmc.net/v2/versions/installer",
                              "fabric/installer", ttl=TTL["fabric"])
        # Fabric 自己的 game 清单才是「Fabric 支持哪些 MC 版本」的权威口径
        # （533 个，含快照）；用 Mojang 的 release 清单再截断会漏掉一大堆。
        games = http_json("https://meta.fabricmc.net/v2/versions/game", "fabric/game",
                          ttl=TTL["fabric"])
    except Exception as exc:                           # noqa: BLE001
        log(f"fabric: 元数据失败 {str(exc)[:90]}")
        return stores
    stable = next((x for x in loader if x.get("stable")), None) or (loader or [None])[0]
    inst = (installer or [{}])[0]
    if not stable or not inst:
        log("fabric: 缺少 loader/installer 版本")
        return stores
    lver, iver = stable.get("version"), inst.get("version")
    vers = [g.get("version") for g in (games or []) if g.get("version")]
    for ver in vers:
        url = (f"https://meta.fabricmc.net/v2/versions/loader/{ver}/{lver}/{iver}/server/jar")
        status, length, fname = curl_head(url)
        if status != 200:
            continue
        entry = add(stores, "fabric", ver)
        add_offer(entry, "fabric", "Fabric 官方 meta", url,
                  variant=f"loader {lver}", size=length,
                  note=f"loader {lver} · installer {iver} · {fname}")
        count += 1
    log(f"fabric: {count}/{len(vers)} 个版本（loader {lver} / installer {iver}）")
    return stores


# ---------------------------------------------------------------- 9. getbukkit
GB_MAX = 90


def sync_getbukkit():
    stores, count = {}, 0
    try:
        manifest = http_json("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json",
                             "getbukkit/manifest", ttl=TTL["getbukkit"])
    except Exception as exc:                           # noqa: BLE001
        log(f"getbukkit: 版本清单失败 {str(exc)[:90]}")
        return stores
    releases = [v["id"] for v in (manifest.get("versions") or [])
                if v.get("type") == "release" and vtuple(v["id"]) >= [1, 8, 8]]
    jobs = [(core, ver) for core in ("spigot", "craftbukkit") for ver in releases[:GB_MAX]]
    results = []

    def probe(job):
        core, ver = job
        status, length, _ = curl_head(f"https://cdn.getbukkit.org/{core}/{core}-{ver}.jar")
        return core, ver, status, length

    with ThreadPoolExecutor(max_workers=4) as pool:
        for res in pool.map(probe, jobs):
            results.append(res)
    for core, ver, status, length in results:
        if status != 200:
            continue
        entry = add(stores, core, ver)
        add_offer(entry, "getbukkit", "getbukkit 镜像 CDN",
                  f"https://cdn.getbukkit.org/{core}/{core}-{ver}.jar",
                  variant="", size=length, note=f"{core}-{ver}.jar")
        count += 1
    log(f"getbukkit: {count} 个构建（{len(results)} 次探测）")
    return stores


# ---------------------------------------------------------------- 合并输出
SYNCERS = OrderedDict([
    ("nullatom", sync_nullatom),
    ("fastmirror", sync_fastmirror),
    ("papermc", sync_papermc),
    ("purpur", sync_purpur),
    ("geyser", sync_geyser),
    ("mohist", sync_mohist),
    ("neoforge", sync_neoforge),
    ("mojang_server", sync_mojang_server),
    ("forge_official", sync_forge_official),
    ("leaves", sync_leaves),
    ("sponge", sync_sponge),
    ("bungeecord", sync_bungeecord),
    ("github_bedrock", sync_github_bedrock),
    ("github_cores", sync_github_cores),
    ("bds", sync_bds),
    ("xiaobu_bds", sync_xiaobu_bds),
    ("mcdwei_bds", sync_mcdwei_bds),
    ("fabric", sync_fabric),
    ("getbukkit", sync_getbukkit),
])


def merge_all(parts):
    merged = OrderedDict()
    for stores in parts:
        for core, versions in stores.items():
            for ver, entry in versions.items():
                target = add(merged, core, ver, channel=entry.get("channel") or "release",
                             released=entry.get("released") or "",
                             note=entry.get("note") or "")
                # builds_total / builds_url 是「该 MC 版本官方共有多少构建」的全量入口，
                # merge 时必须跟着走，否则页面上的「全部构建」一行会消失。
                for extra in ("builds_total", "builds_url"):
                    if entry.get(extra) and not target.get(extra):
                        target[extra] = entry[extra]
                for src, items in (entry.get("all_builds") or {}).items():
                    bucket = target.setdefault("all_builds", {}).setdefault(src, [])
                    seen = {u for _, u in bucket}
                    bucket.extend([it for it in items if it[1] not in seen])
                for offer in entry["offers"]:
                    add_offer(target, offer["source"], offer["provider"], offer["url"],
                              kind=offer.get("kind") or "direct",
                              variant=offer.get("variant") or "",
                              size=offer.get("size"), sha256=offer.get("sha256") or "",
                              note=offer.get("note") or "")
    return merged


def sort_versions(entries):
    """数字版本按版本号倒序；`latest` / 平台变体这类非版本号排最后。

    注意 `1.7.10_pre4`、`26.3-rc-3` 这类带后缀的版本仍然是数字版本，
    必须按 vtuple 参与排序，否则会被当成「非数字」顶到最前面（Forge 页曾因此把
    1.7.10 的预发布版排到 26.3 前面）。
    """
    def key(item):
        v = str(item["v"])
        if v == "latest":
            return (-1, [], item.get("released") or "")
        if re.match(r"^\d", v):
            return (0, vtuple(v), item.get("released") or "")
        return (-2, [], item.get("released") or "")
    return sorted(entries, key=key, reverse=True)


def main(argv):
    only = "all"
    for i, arg in enumerate(argv):
        if arg == "--only" and i + 1 < len(argv):
            only = argv[i + 1]
    wanted = list(SYNCERS) if only == "all" else [x.strip() for x in only.split(",") if x.strip()]

    parts, status = [], {}
    for name in wanted:
        fn = SYNCERS.get(name)
        if not fn:
            log(f"跳过未知来源 {name}")
            continue
        started = time.time()
        try:
            stores = fn()
            parts.append(stores)
            status[name] = {"ok": True, "versions": sum(len(v) for v in stores.values()),
                            "seconds": round(time.time() - started, 1)}
        except Exception as exc:                       # noqa: BLE001
            log(f"{name}: 整体失败 {str(exc)[:120]}")
            status[name] = {"ok": False, "error": str(exc)[:200]}

    merged = merge_all(parts)
    # --only 时保留未参与本轮同步的来源（与 sync.py 的 merge_previous 同思路），
    # 否则只跑一个来源会把 server.json 里其它来源的数据整批覆盖掉。
    if only != "all" and OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
        except ValueError:
            previous = {}
        kept = 0
        for core, cdoc in (previous.get("cores") or {}).items():
            for entry in cdoc.get("versions") or []:
                target = None
                for offer in entry.get("offers") or []:
                    src = offer.get("source") or ""
                    if target is None:
                        target = add(merged, core, entry["v"],
                                     channel=entry.get("channel") or "release",
                                     released=entry.get("released") or "")
                        for extra in ("builds_total", "builds_url"):
                            if entry.get(extra) and not target.get(extra):
                                target[extra] = entry[extra]
                        for s2, items in (entry.get("all_builds") or {}).items():
                            bucket = target.setdefault("all_builds", {}).setdefault(s2, [])
                            seen = {u for _, u in bucket}
                            bucket.extend([it for it in items if it[1] not in seen])
                    # 本轮已抓到该来源的链接 → 用新的；该来源在这个版本上一条都没抓到
                    # （api/v3 配额熔断、CDN 403）→ 保留上一轮的，别让版本凭空消失。
                    if src in wanted and any(o.get("source") == src for o in target["offers"]):
                        continue
                    add_offer(target, src, offer.get("provider") or "",
                              offer.get("url") or "", kind=offer.get("kind") or "direct",
                              variant=offer.get("variant") or "", size=offer.get("size"),
                              sha256=offer.get("sha256") or "", note=offer.get("note") or "")
                    kept += 1
        log(f"保留上一份数据里其它来源的 {kept} 条下载")
    # 同一 MC 版本下构建数过多的核心（Mohist 80 个 build、Forge 带安装器/universal、
    # Geyser 每个平台几十个构建）只保留最新 N 条，页面才不至于刷出一百个按钮。
    caps = {"mohist": 8, "forge": 10, "geyser": 12, "floodgate": 12, "liteloader": 8,
            "php": 4}
    for core, versions in merged.items():
        cap = caps.get(core)
        if not cap:
            continue
        for entry in versions.values():
            by_src = OrderedDict()
            for offer in entry["offers"]:
                by_src.setdefault(offer["source"], []).append(offer)
            kept = []
            for src, offers in by_src.items():
                dropped = []
                if len(offers) > cap:
                    # `*-latest.jar` 这类别名永远保留（Geyser / Floodgate 的平台入口就靠它）
                    pinned = [o for o in offers if "-latest" in (o.get("url") or "").lower()]
                    rest = [o for o in offers if o not in pinned]
                    rest = sorted(rest,
                                  key=lambda o: (999, []) if "latest" in (o.get("variant") or "").lower()
                                  else (0, vtuple(o.get("variant") or "")), reverse=True)
                    offers = pinned + rest[:max(cap - len(pinned), 0)]
                    dropped = [o for o in by_src[src] if o not in offers]
                kept.extend(offers)
                if dropped and src == "nullatom":
                    # 被按钮上限挤掉的构建不要丢：并进「全部 N 个构建」折叠清单
                    # （用户 2026-10-28「全部收录 越多越好」，别让它们静默消失）
                    from urllib.parse import unquote
                    items = entry.setdefault("all_builds", {}).setdefault("nullatom", [])
                    have = {u for _l, u in items}
                    for o in dropped:
                        if o["url"] in have:
                            continue
                        items.append((unquote(o["url"].rsplit("/", 1)[-1]),
                                      o["url"]))
            entry["offers"] = kept

    # 只保留登记过的核心，并按登记顺序输出
    cores = OrderedDict()
    for key, spec in CORES.items():
        versions = merged.get(key) or {}
        if not versions:
            continue
        entries = sort_versions(list(versions.values()))
        for entry in entries:
            entry["sources"] = [s for s in entry["sources"] if s in SOURCE_LABEL]
            entry["offer_count"] = len(entry["offers"])
            entry["channel"] = channel_of(entry["v"], entry.get("channel"))
        # 以平台变体为版本轴的核（Geyser / Floodgate）没有「最新版本」概念，
        # 只有数字版本号才填 latest，免得把 "ViaProxy" 当成最新版。
        latest = next((e["v"] for e in entries
                       if re.match(r"\d", e["v"]) and e.get("channel") == "release"), "")
        cores[key] = dict(spec, versions=entries, count=len(entries),
                          offer_count=sum(len(e["offers"]) for e in entries),
                          latest=latest)

    doc = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "sources": status,
           "source_label": SOURCE_LABEL,
           "cores": cores}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    total = sum(c["count"] for c in cores.values())
    offers = sum(c["offer_count"] for c in cores.values())
    log(f"写出 {OUT}：{len(cores)} 个核心 / {total} 条版本 / {offers} 条下载链接")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
