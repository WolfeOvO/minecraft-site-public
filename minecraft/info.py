"""信息页：来源与致谢（/sources/）、关于本站（/about/）与用前必读（/preread/）。"""

from .config import SOURCE_GAME, SOURCE_NAME, bjt
from .md import table
from .model import esc, loads


def source_table(catalog, dev=None, versions=None, game=None):
    """来源表。

    传 dev/versions：只列该平台实际用到的来源，版本数按该平台统计（星露谷页不该出现 MC 的源）。
    不传：全站来源页，列 catalog 里每个来源的全局版本数。
    """
    per = {}
    for version in versions or []:
        for key in set(version.get("sources") or []):
            per[key] = per.get(key, 0) + 1

    rows, seen = [], set()
    for src in catalog.get("sources") or []:
        key = src.get("key")
        if dev and key not in per:
            continue
        if game and SOURCE_GAME.get(key, "Minecraft") != game:
            continue
        seen.add(key)
        count = per.get(key, 0) if dev else src.get("count", 0)
        rows.append([f'[{esc(src["name"])}]({src["homepage"]})', count,
                     "正常" if src.get("ok") else "失败",
                     bjt(src.get("last_sync"), label=False)])
    for key in sorted(set(per) - seen):     # 该平台用到、但 catalog.sources 里没有的源
        rows.append([esc(SOURCE_NAME.get(key, key)), per[key], "—", "—"])
    return table(["来源", "版本数", "状态", "最后同步（北京时间）"], rows,
                 ["---", "---:", "---", "---"])


def _spectro_section():
    cov = loads("spectro_platforms.json")
    platforms = cov.get("platforms") or {}
    if not platforms:
        return ""
    names = {"android": "Android", "ios": "iOS", "windows": "Windows", "linux": "Linux"}
    rows = []
    for dev, info in platforms.items():
        if not info.get("branches"):
            continue
        rows.append([names.get(dev, dev), info.get("branches"), info.get("branches_with_links"),
                     info.get("links"), info.get("blank_links"),
                     "已收录" if info.get("links") else "上游未开放"])
    editions = cov.get("editions") or {}
    ed_names = {"bedrock": "基岩版", "java": "Java 版", "education": "教育版", "trial": "试玩版",
                "server": "服务端", "story_mode": "故事模式", "earth": "Earth",
                "dungeons": "Dungeons", "legends": "Legends"}

    def state(value):
        return " 已公开" if value else (" 未公开" if value is False else " 探测失败")

    ed_bits = "、".join(f"{ed_names.get(k, k)}{state(v)}" for k, v in editions.items())
    return f'''## 星月版本库覆盖明细

星月（Spectrollay）把下载条目按「分支 → 平台 → 网盘」组织，Android 与 iOS 已给出真实分享链接，
Windows 只先建了条目、四个网盘位置全为空链接（其站内 Windows 页直接跳「即将推出」），因此本站在 Windows
页只展示其他来源，待上游补齐链接后自动收录。

{table(["平台", "分支目录", "有链接分支", "分享链接", "空占位", "状态"], rows,
       ["---", "---:", "---:", "---:", "---:", "---"])}

- 版本库发布状态（探测 `*_versions.json`）：{ed_bits}。
- 数据入口 `{cov.get("source", "")}`。
'''


MC_SOURCE_NOTE_ROWS = [
    ["MineBBS · MCDL", "API + 短链即时解析", "收录（短链 token 只在同步时有效，存解析后的网盘地址）"],
    ["MCAPKS", "开放 API", "收录"],
    ["MCAPPX", "JSON 数据源 + 站点 sitemap 版本页", "收录（GDK msixvc / UpdateID + 版本页的 123云盘与日美加速节点）"],
    ["MCAPPX · 教育版", "网页（教育版无 JSON 接口）", "收录 UWP / Win32 教育版：123云盘（中国节点）与日本 / 美国节点"],
    ["星月版本库", "JSONC 静态", "收录 Android / iOS 整分支目录分享；Windows 上游只有占位空链"],
    ["MCARC / zihao 动态库", "POST API", "收录"],
    ["mc233 / zihao 静态站", "—", "与 MCARC 同源，不重复收录"],
    ["mcarc.github.io（旧版归档）", "网页抓取", "收录（0.1–1.20 旧版，OneDrive 直链）。"
     "**2026-10-25 检测：其 OneDrive 租户 `0hqk5-my.sharepoint.com` / `remycn-my.sharepoint.cn` "
     "已从 Azure DNS 删除（NXDOMAIN），4336 条链接全部失效**，仅作存档保留；镜像 mcarc.gitee.io 亦 404"],
    ["NullAtom 原子资源", "POST API + 原站文件页",
     "收录（iOS IPA / UWP / Android）。`repo.res.nullatom.com` 直链会中断连接，按钮统一打开"
     "原出处的文件页（在该页内选择下载）"],
    ["互联网档案馆（archive.org）", "元数据 API",
     "收录 Minecraft PE **0.1.0–0.10.x 原包**（130 个文件 / 32 个版本，sha1 与体积直接取 archive.org "
     "元数据，`archive.org/download` 永久直链）"],
    ["iOS IPA 归档（GitHub Releases）", "GitHub API",
     "收录 Apple App Store 官方 IPA（`Minecraft.<ver>.ipa`，含体积，`releases/download` 永久直链）"],
    ["MCBED Archiver GDK 链接库", "GitHub JSON",
     "收录 **GDK 直链**（1.21.120 起 Windows 改用 GDK 分发；`urls.min.json` 给 assets1 / assets2 两条微软 CDN）"],
    ["甘泉版本库", "网页 + AJAX 分页", "收录（49 页 / 585 个版本）"],
    ["小布のMC版本库", "API",
     "收录为**源站入口**：其 123 云盘直链启用了 Referer 防盗链（只放行 `mcdl.xbu.hk`，其它来源一律 403 "
     "`code:1032 非法访问`），下载还需在其站通过 Cloudflare 人机验证，故本站不再镜像直链，按钮直达源站"],
    ["MCPELIFE", "索引分页 + 版本子页", "收录（37 页索引 + sitemap 并集，694 个版本页）"],
    ["MCVersions", "—", "Java 官方镜像，Mojang/BMCLAPI 已覆盖"],
    ["Omniarchive", "—", "归档目录，无版本包直链，仅外链"],
    ["MCArchive", "—", "模组归档 API，非游戏版本库"],
    ["BMCLAPI", "API", "原版镜像 + 模组加载器（Forge/NeoForge/OptiFine/LiteLoader）"],
    ["FastMirror 无极镜像", "API v3", "收录 Vanilla 服务端 JAR（逐版本大小 / 抽样 sha1 与官方一致才上线）"],
    ["Fabric（FabricMC meta）", "API v2", "收录加载器与安装器（官方 maven 直链）"],
    ["Quilt（QuiltMC meta）", "API v3", "收录加载器与安装器（官方 maven 直链）"],
]


def preread_page():
    """《用前必读》（/preread/）：安装包签名与覆盖安装、页面数值口径与下载说明。

    这三节原在《关于本站》里（2026-10-30 按用户要求移到本页）：「关于本站」只留站点性质、
    来源与鸣谢、数据更新与免责声明，「用前必读」承载下载安装前必须知道的事。
    锚点 `#upgrade` 是平台页 / 首页公告 / 使用帮助里链接的目标，改名或删除章节要同步改
    `pages.install_notice()` 与 `home_page()`。
    """
    return f'''# 用前必读

下载与安装之前先看这一页：安装包签名与覆盖安装、页面数字与下载方式的说明。
站点性质、数据来源与免责声明在[关于本站](about.md)。

## 升级与覆盖安装 {{: #upgrade }}

Android 的 APK、iOS 的 IPA、Windows 的 msixvc / Appx，以及星露谷物语的 APK 都属于「签名安装包」：
系统在覆盖安装时会校验新包与已安装应用的签名是否一致，一致才允许原地升级，不一致则直接拒绝安装。

同一个版本号在不同来源下往往不是同一份文件：有的来源分发官方原包，有的来源为了方便安装而重新打包、
去除校验，或改用自建证书签名；上游版本库本身也可能同时提供「原版包」与「重打包包」两种包型。
因此**跨来源覆盖安装通常无法成功**，常见表现为 Android 提示「应用未安装」、iOS 报签名或描述文件错误、
Windows 报应用包签名无效。

建议的做法：

- 更新版本时回到**上一次下载安装包的同一网站/平台/来源**，取该来源发布的新版本。
- 同一来源内部若区分原版包、去验证版、精简版、多架构版等包型，也请沿用上次安装的那一种。
- 确需更换来源或包型时，先在游戏内或通过系统备份导出世界存档，再卸载旧版本后安装新版本；
  卸载会一并清除应用数据。
- Java 版以 `client.jar` 形式分发、由启动器管理，不存在安装包签名问题，本节说明不适用。

## 文件信息口径

页面上的版本号、发布日期、体积、校验值与下载链接都按**各来源站原样展示**，本站未逐条人工验证；
某个字段上游未给出时不显示该行，不以其他值替代。

- **游戏发布时间**取自 [Minecraft Wiki](https://zh.minecraft.wiki/) 的对应版本词条、测试版本子页或版本记录页，
  是游戏本身的发布日；Wiki 没有记录时不显示，星露谷物语不适用。
- **版本库更新时间**是各来源标注的日期（取最新的一个），即该来源收录 / 更新这个版本的时间，
  与游戏发布时间并非同一概念。
- **体积**按本平台的主来源（Java = Mojang，Android / iOS = MCARC / zihao_il → MCAPKS，
  Windows / 教育版 = MCAPPX，星露谷 = 星露谷版本库）标注的众数取值，其它来源差超过 1% 时作为「参考」列出。
- **校验值**标注提供该值的来源；**文件详情**指向抓取这条信息的来源页面。
- 每个字段括号里的「来源：X」就是该值的出处；下载条目按来源站分组，每条都标了来源站与网盘。

## 下载链接与计数

全部下载链接指向原始上游，本站不转存任何文件。有的归档站只提供原出处的文件页，
此类条目统一打开**原站页**，再在该页内选择下载。


- 按钮右侧的「下载图标 + 数字」是**本站统计的按钮点击次数**（全站累计），不代表上游站点的真实下载量。
'''


def about_page(catalog):
    return f'''# 关于本站

这是一个**游戏版本库**：把公开可访问的版本库汇总成「按平台 / 大版本 / 版本」的目录。
目前收录 Minecraft（Java 版、基岩版 Android/iOS/Windows、教育版 UWP / Win32）、星露谷物语（Android）、泰拉瑞亚（Android / Windows 客户端 + 服务端）、铁锈战争（Android + RW-HPS 服务端），以及服务端常用的多版本 Java 运行库（JDK / JRE / GraalVM）。

本站**不是** Mojang、Microsoft、MineBBS、MCAPKS、MCAPPX、星月或星露谷版本库的官方站点，与上述主体无隶属关系。

下载与安装（安装包签名、覆盖安装、页面数值与下载方式）的说明见[用前必读](preread.md)。

## 来源与鸣谢

本站只做索引：版本清单、文件信息与下载链接都来自下列公开来源，全部指向原始上游，本站不转存任何文件。
各来源的名称、版权与商标归其站点与作者所有，在此一并致谢。

**Minecraft · 官方与镜像**

- [Mojang Piston](https://piston-meta.mojang.com/mc/game/version_manifest_v2.json)（Java 版官方清单）、
  [Mojang 服务端下载](https://www.minecraft.net/download/server)（原版服务端）
- [BMCLAPI](https://bmclapi2.bangbang93.com)（官方文件镜像；Forge / NeoForge / OptiFine / LiteLoader）、
  [FastMirror 无极镜像](https://www.fastmirror.net)（服务端核心）、getbukkit 镜像
- 模组加载器官方接口：[Fabric](https://meta.fabricmc.net/v2/versions/loader)、
  [Quilt](https://meta.quiltmc.org/v3/versions/loader)

**Minecraft · 版本库与归档**

- [MineBBS · MCDL](https://mc.minebbs.com)、[MCDownload](https://mcd.wei.qzz.io)、[MCAPKS](https://mcapks.net)、
  [MCAPPX](https://www.mcappx.com)（含[教育版档案表](https://www.mcappx.com/education-uwp/)，按其开发者文档要求标注）、
  [星月版本库](https://www.spectrollay.com/minecraft_repository)、[MCARC / zihao_il](https://bbk.endyun.ltd/main)、
  [MCARC 旧版归档](https://mcarc.github.io)、[小布のMC版本库](https://mcdl.xbu.hk)、
  [甘泉版本库](https://mc.mcsc.top/resources/bedrock.php)、[MCPELIFE](https://mcpelife.com)、
  [NullAtom 原子资源](https://res.nullatom.com/Minecraft)
- [互联网档案馆 MCPE 归档](https://archive.org/details/minecraft-bedrock-edition)、
  [iOS IPA 归档](https://github.com/YoVariable/minecraft_ios/releases)、
  [MCBED Archiver GDK 链接库](https://github.com/MinecraftBedrockArchiver/GdkLinks)
- 服务端核心官方项目：PaperMC、Purpur、GeyserMC、Mohist、NeoForge、Sponge、SpigotMC（Jenkins）与 GitHub Releases

**其他游戏与工具**

- [星露谷版本库](https://stardewvalley.spectrollay.com/repository/) —— 星露谷物语 Android
- [AtomResource 原子资源](https://res.nullatom.com) —— 泰拉瑞亚、铁锈战争与 Java 运行库（JDK / JRE / GraalVM / GraalJS）
- [Minecraft Wiki](https://zh.minecraft.wiki) —— 发布版本、更新名称与「更新资料」
- [Terraria Wiki（官方）](https://terraria.wiki.gg/zh/) —— 泰拉瑞亚桌面版 / 移动版 / 主机版版本历史，
  本站[泰拉瑞亚版本记录](terraria/history/index.md)据此整理
- [Stardew Valley Wiki（官方）](https://zh.stardewvalleywiki.com/) —— 星露谷物语 PC / 移动版 / 主机版版本历史，
  本站[星露谷版本记录](stardew/history/index.md)据此整理
- [Corroding Games · 官方 changelog](https://corrodinggames.com/rusted_warfare_changelog) 与
  [Steam 官方公告](https://store.steampowered.com/news/app/647960) —— 铁锈战争更新记录，
  本站[铁锈战争版本记录](rustedwarfare/history/index.md)据此整理
- [MC 仓库 · 下载与启动器大全](https://mc.wolfeovo.top/launchers/) —— 由 MC 仓库自己的编辑源维护

**文档与帮助**

- 「使用帮助」里的文档由各来源自己维护：[MCAPPX 帮助中心](https://www.mcappx.com/)、
  [MCARC 文档站](https://docs.mcarc.top/)（MIT 许可，按原文摘编并标注）、[mcarc.github.io 旧版归档](https://mcarc.github.io)

**鸣谢**

- 感谢上述版本库、归档站与镜像站的维护者：这些早已下架的历史版本得以留存，有赖于其长期的整理与托管。
- 感谢 MCARC / zihao_il 以 MIT 许可开放文档，本站的使用帮助据此摘编。
- 感谢 Mojang / Microsoft 与 ConcernedApe；游戏本体、名称与商标归其所有，请支持正版。

## 数据更新

- 同步周期（**全部按台北时间 UTC+8**）：全量同步每日一次（09:00）；客户端版本库更新最频繁的几路来源
  （MCAPKS / 小布 / MCARC / MCPELIFE / 甘泉 / 星月）在 02:17 / 05:17 / 08:17 / 11:17 / 14:17 / 17:17 / 23:17
  各做一次增量探测，有版本或文件元数据变化才重新构建页面。（调度与文件日期按台北时间 UTC+8；全量任务运行时增量任务跳过）
- 同步失败时保留上一次成功的数据，不会因为单次同步失败把页面清空

## 站点改动记录

本站自建立以来的版式改版、功能增删、数据源接入与缺陷修复，都按日期记在[更新日志](changelog.md)里；本页只说明站点性质、来源与鸣谢、免责声明。

## 免责声明

- 本站不存储、不上传任何游戏文件，全部下载链接指向原始上游。
- 页面上的版本号、日期、体积与校验值均按来源站原样展示，未逐条人工验证；下载前请自行核对。
- 请支持正版：https://www.minecraft.net/ ／ https://www.stardewvalley.net/
'''
