"""站点级常量：游戏 / 平台 / 渠道 / 架构 / 来源登记表。

2026-10-26 重构版（版式基线 = 当天 19:30 的线上观感）：
所有标签与顺序都集中在这里，页面模块不再各自硬编码文案。
"""

from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = Path(__import__('os').environ.get('MINECRAFT_DOCS') or ROOT/'build/docs')
DATA = Path(__import__('os').environ.get('MINECRAFT_DATA') or '/data/minecraft-sources/data')

# 页面上展示的时间**一律北京时间（UTC+8）**并带「北京时间」字样（2026-10-29 用户要求
# 「所有时间统一」）。数据文件里的时间戳都是 UTC ISO，展示前统一过这个函数，
# 不要再在页面代码里手写 `[:16].replace("T", " ") + " UTC"`。
BJT = timezone(timedelta(hours=8))

# 站点挂载前缀（子路径部署）：docs.wolfeovo.top/gamelib/ → SITE_BASE=/gamelib。
# 页面里少数必须写绝对路径的资源（tab 图标、注入脚本、/server/ 回链）都拼这个前缀，
# 由 deploy.sh 导出；本地构建不设 = 空串（仍是根路径，行为不变）。
import os as _os
BASE = (_os.environ.get("SITE_BASE") or "").rstrip("/")



def bjt(ts, label: bool = True) -> str:
    """UTC ISO 时间戳 → 北京时间文本（可带「（北京时间）」后缀）。"""
    if not ts:
        return "—"
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        text = dt.astimezone(BJT).strftime("%Y-%m-%d %H:%M")
    except Exception:
        text = str(ts)[:16].replace("T", " ")
    return f"{text}（北京时间）" if label else text

# ---------------------------------------------------------------- 平台
DEVICES = OrderedDict([
    ("java", "Java 版"),
    ("android", "基岩版 · Android"),
    ("ios", "基岩版 · iOS"),
    ("windows", "基岩版 · Windows"),
    ("edu_uwp", "教育版 · UWP"),
    ("edu_win32", "教育版 · Win32"),
    ("stardew", "星露谷物语"),
])
DEVICE_LABEL = dict(DEVICES)

# 平台页路径（docs 相对）：游戏 → 平台
# 平台页一律写成目录索引（`<平台>/index.md`）：URL 不变，但 MkDocs 的
# Page.is_index 只有 `index.md` 才为真，配合 navigation.indexes 才能让
# 侧边栏的栏目标题本身可点（2026-10-29 三级导航）。
PLATFORM_PATH = {
    "java": "minecraft/java/index.md",
    "android": "minecraft/android/index.md",
    "ios": "minecraft/ios/index.md",
    "windows": "minecraft/windows/index.md",
    "edu_uwp": "minecraft/edu-uwp/index.md",
    "edu_win32": "minecraft/edu-win32/index.md",
    "stardew": "stardew/android/index.md",
}
# 导航/表格里的短名（MC 专题下不再重复 "Minecraft"）
SHORT_LABEL = {"java": "Java 版", "android": "基岩版 · Android",
               "ios": "基岩版 · iOS", "windows": "基岩版 · Windows",
               "edu_uwp": "教育版 · UWP", "edu_win32": "教育版 · Win32",
               "stardew": "Android"}

BEDROCK_DEVICES = {"android", "ios", "windows"}
# 教育版（MCAPPX）：版本号与基岩版同一套编排，排序按版本号倒序；但它没有可用的
# Wiki 渠道/更新名数据（词条前缀是「教育版」），所以不并进 BEDROCK_DEVICES。
EDU_DEVICES = {"edu_uwp", "edu_win32"}

# ---------------------------------------------------------------- 游戏
GAMES = OrderedDict([
    ("minecraft", {
        "title": "Minecraft",
        "devices": ["java", "android", "ios", "windows", "edu_uwp", "edu_win32"],
        "extra_tab": "模组加载器",
        "extra_path": "resources/",
        # 上游帮助文档（docs/minecraft/help/）：路径相对于本游戏专题页 minecraft/index.md
        "help_tab": "使用帮助",
        "help_path": "help/",
        "intro": ("Minecraft 由 Mojang 开发。这里把 **Java 版**、**基岩版（Android / iOS / Windows）**与 "
                  "**教育版（UWP / Win32）**的公开版本库汇到一处：官方 Piston 清单 + 十余个公开来源，"
                  "按平台与大版本归档，同一版本并列多个下载来源。"),
    }),
    ("stardew", {
        "title": "星露谷物语",
        "devices": ["stardew"],
        "extra_tab": None,
        "extra_path": None,
        "help_tab": None,
        "help_path": None,
        "intro": ("《星露谷物语》（Stardew Valley）Android 版全版本归档：原版 apks（按架构拆分）与"
                  "去签名重打包 apk 两套，下载走版本库官方 Huang1111 Drive 目录。"),
    }),
])


def game_of(dev):
    """平台 → 所属游戏 key。"""
    return "stardew" if dev == "stardew" else "minecraft"


# ---------------------------------------------------------------- 渠道 / 架构
CHANNEL_LABEL = {"release": "正式版", "beta": "测试版", "preview": "预览版",
                 "snapshot": "快照", "special": "特殊版本", "old": "远古版本", "unknown":"渠道待核"}

# admonition 类型：正式版绿、测试/预览橙、快照紫、远古灰
CHANNEL_ADMONITION = {"release": "success", "beta": "warning", "preview": "warning",
                      "snapshot": "example", "special": "info", "old": "quote"}

ARCH_LABEL = {"arm64-v8a": "ARMv8", "armeabi-v7a": "ARMv7", "x64": "x64", "x86": "x86",
              "arm": "ARM64", "": "通用"}
ARCH_ORDER = ["ARMv8", "ARMv7", "x64", "x86", "ARM64"]
ARCH_NOTE = {
    "java": [("通用", "官方 client.jar / server.jar，任意平台可用"),
             ("Windows", "旧版 Windows 服务端 EXE，仅适用于 Windows，与 JAR 分开收录")],
    "android": [("ARMv7", "32 位、老旧手机与平板首选"), ("ARMv8", "64 位、较新手机与平板首选")],
    "ios": [("ARM64", "iOS 设备通用，需自签或企业证书安装")],
    "windows": [("x64", "64 位 Windows 10/11 首选"), ("x86", "32 位系统 / 旧设备"),
                ("ARM64", "Windows on ARM 设备")],
    "edu_uwp": [("x64", "64 位 Windows 10/11（Appx 安装包）"),
                ("x86", "32 位系统 / 旧设备（Appx 安装包）")],
    "edu_win32": [("x64", "64 位 Windows 10/11（exe 安装器）"),
                  ("x86", "32 位系统 / 旧设备（exe 安装器）")],
    "stardew": [("armv7", "32 位 Android 手机 / 老旧设备"),
                ("armv8", "64 位 Android 手机 / 平板首选"),
                ("x86", "模拟器 / 32 位 x86 设备"),
                ("x86_64", "模拟器 / 64 位 x86 设备")],
}

# ---------------------------------------------------------------- 来源
# 下载层级第一层（来源站）的展示名，顺序即 tab 顺序
SOURCE_LABEL = {
    "omniarchive": "Omniarchive 历史保存库",
    "mojang": "Mojang 官方", "bmclapi": "BMCLAPI 镜像", "fastmirror": "FastMirror 无极镜像",
    "mcdl": "MineBBS MCDL", "mcdwei": "MCDownload",
    "mcapks": "MCAPKS", "mcappx": "MCAPPX", "mcappx_edu": "MCAPPX · 教育版",
    "gdklinks": "MCBED Archiver GDK",
    "mcarc": "MCARC / zihao_il",
    "xiaobu": "小布", "ganquan": "甘泉", "mcpelife": "MCPELIFE",
    "iaarchive": "互联网档案馆", "ipaarchive": "iOS IPA 归档",
    "floatingtrees": "Floating Trees", "github_mcpe_archive": "GitHub MCPE 保存库",
    "effently_archive": "Effently 保存镜像", "github_java_archive": "GitHub Java 保存镜像",
    "nullatom": "NullAtom", "mcarc_static": "MCARC 旧版归档", "spectro": "星月",
    "stardew": "星露谷版本库",
    "wolfe": "Wolfe",
}
SOURCE_ORDER = list(SOURCE_LABEL)

SOURCE_NAME = {
    "omniarchive": "Omniarchive 历史保存库",
    "mojang": "Mojang Piston", "mcdl": "MineBBS MCDL", "mcapks": "MCAPKS",
    "mcappx": "MCAPPX", "mcappx_edu": "MCAPPX · 教育版",
    "spectro": "星月版本库", "mcarc": "MCARC / zihao_il",
    "xiaobu": "小布のMC版本库", "ganquan": "甘泉版本库", "mcpelife": "MCPELIFE",
    "nullatom": "NullAtom 原子资源", "bmclapi": "BMCLAPI 镜像",
    "mcarc_static": "MCARC 旧版归档", "fastmirror": "FastMirror 无极镜像",
    "iaarchive": "互联网档案馆", "floatingtrees": "Floating Trees",
    "github_mcpe_archive": "GitHub MCPE 保存库", "effently_archive": "Effently 保存镜像",
    "github_java_archive": "GitHub · MagicDippyEgg Java 保存镜像",
    "stardew": "星露谷版本库",
}
SOURCE_GAME = {"stardew": "星露谷物语"}

# provider 前缀：拆掉之后剩下的才是网盘名
PROVIDER_PREFIX = ("MCARC · ", "小布 · ", "甘泉 · ", "MCAPPX 加速节点 · ", "MCAPPX · ",
                   "NullAtom · ", "MCPELIFE · ", "Mojang 官方 · ", "BMCLAPI 镜像 · ",
                   "FastMirror 无极镜像 · ")

NAMED_NETDISKS = ("OneDrive", "夸克", "123", "百度", "迅雷", "光鸭", "UC", "阿里", "天翼", "移动")
