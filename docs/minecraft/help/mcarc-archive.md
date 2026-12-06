---
tags:
  - "Minecraft"
  - "帮助"
---

使用帮助 · MCARC 旧版归档 {#mcarc}
==========================

<span class="wtags">本站对应 · Android / Windows 的旧版本条目</span>

[← 使用帮助总览](index.md)

该静态归档站首页的《使用说明》说明这批旧版安装包的选择与安装方法，其中以**指令集架构**与 **apks 格式**两处最易出错。

!!! note "适用与许可"

    - 该档案只收录 **Minecraft 国际版**，提供谷歌商店与微软商店发布的官方原版包，安装包本身未经修改；安卓版有正版验证，未购买无法进入游戏。
    - 上游页面没有标注再许可协议，因此本页只摘编**事实性内容**（架构对照、格式、命名规则、安装依赖），不转载原文叙述；原文见 [mcarc.GitHub.io](https://mcarc.github.io/)。

## 档案内容 {#_1}

仓库分五栏：**安卓版**、**Windows 版**、**安卓试玩版（Trial）**、**安卓演示版（Demo）**、**安卓教育版**。每个版本下并列多个网盘（OneDrive 世纪互联 / OneDrive for Business / 阿里云 OSS）与提供者。

!!! tip "Windows 版属于基岩版"

    此处的 Windows 安装包属于基岩版（旧称 Windows 10 版），与 Java 版不同。

## 按指令集架构选择安装包 {#_2}

**Android**（四种指令集）：

| 架构 | 适用情况 |
| --- | --- |
| `armv8` | 多数手机与平板；Minecraft 1.16 及以上优先选用（2016 年以前的机型可能无法流畅运行）|
| `armv7` | 几乎所有手机与平板；Minecraft 0.1–1.14 优先选用 |
| `x86` | 模拟器、极少数平板 |
| `x64` | 64 位模拟器 |

简称对应关系：`armv8` = `arm64-v8a`，`armv7` = `armeabi-v7a`，`x64` = `x86_64`，`x86` = `x86`。

查看设备架构：安装 Devcheck → 顶部「系统」→「操作系统」中的「指令集架构」。该字段会列出设备支持的全部架构，任选其一即可（例如 `arm64-v8a armeabi-v7a armeabi` 表示 armv8 与 armv7 均可使用）。

**Windows**：只支持 Windows 10 及以上，架构分 `x64` / `x86` / `arm`。查看方式：按 `Win` 键 → 搜索并打开「系统信息」→ 查看「系统类型」（例如「基于 x64 的电脑」）。

## apks 安装包需借助专用工具安装 {#apks}

部分版本以 Android App Bundle 打包，只提供 `.apks` 而非 `.apk`：

- 此类安装包无法直接安装，需使用 **MT 管理器** 或 **Split APKs Installer（SAI）**。
- 也可使用 **Apktool M** 或 **NP 管理器**将 apks 合并为单个 apk 后再安装；合并会改变安装包签名，此后无法与原包相互覆盖安装。

## Windows 版需先安装依赖组件 {#windows}

首次安装 Windows 版可能缺少运行组件，上游建议**先安装「游戏框架」**，并按系统架构选择对应的安装包：

- `x64` 与 `x86` 共用一份，`arm` 单独一份。
- 安装框架时若出现 `0x80073D02`、`0x80073D10`，上游注明可以忽略；出现其他错误代码则需处理。
- Windows Phone / Mobile 可直接安装；Windows on ARM 需解压后运行 `cmd` 批处理文件（Services Store Engagement 与 VCLibs 各一份，分 arm32/armv7 与 arm64/armv8）。

## 文件命名格式 {#_3}

| 类型 | 格式 | 示例 |
| --- | --- | --- |
| 安卓版 | `Minecraft_ID_指令集架构_版本代码.apk(s)` | `Minecraft_1.19.30.22_armv8_971903022.apk` |
| 安卓试玩版 | `Minecraft-Trial_ID_指令集架构_版本代码.apk(s)` | `Minecraft-Trial_1.19.20.02_armv8_971903022.apk` |
| 安卓演示版 | `Minecraft-Demo_ID_指令集架构_版本代码.apk(s)` | `Minecraft-Demo_0.2.1j_armv7_2011.apk` |
| Windows 版 | `Microsoft.MinecraftUWP_ID_指令集架构__8wekyb3d8bbwe.Appx`<br>`Microsoft.MinecraftWindowsBeta_ID_指令集架构__8wekyb3d8bbwe.Appx` | `Microsoft.MinecraftUWP_1.2.1354.0_x64__8wekyb3d8bbwe.Appx` |

## 与本站的关系 {#_4}

- 本站「MCARC 旧版归档」条目抓取于该静态版本库，覆盖 Android 与 Windows 的旧版本；2023 年之后的版本请使用 [MCARC / zihao_il](mcarc.md) 或其他来源。
- 安装包签名与覆盖安装的通用规则见 [用前必读 · 升级与覆盖安装](../../preread.md#upgrade)。
