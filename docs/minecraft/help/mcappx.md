---
tags:
  - "Minecraft"
  - "帮助"
---

使用帮助 · MCAPPX {#mcappx}
==========================

<span class="wtags">本站对应 · Windows 版 / 教育版 UWP / 教育版 Win32</span>

[← 使用帮助总览](index.md)

本站 **Windows 版**中的 MCAPPX 条目，以及 **教育版 UWP / Win32** 的安装包，均以其帮助中心为第一手文档：GDK 与 UWP 两种构建各自的安装步骤、所需框架与各错误代码的处理方式，均在其中说明。

!!! warning "本页是导航与要点摘编，不是转载"

    MCAPPX 帮助中心首页写明「帮助中心文案禁止抄袭」。因此本页**不复制其正文**，仅做两件事：将其章节结构整理为可点击的索引（错误代码直接深链至对应条目），并以本站措辞概括「安装前必须了解的结论」。需按步骤操作或查看截图时，请参阅原文。

## 文档索引（mcappx.com） {#mcappxcom}

| 小节 | 内容 | 原文 |
| --- | --- | --- |
| 帮助中心 | 总入口；页内右侧目录可跳转，蓝色字是交叉引用 | [打开](https://www.mcappx.com/help/) |
| 游戏安装 | 安装前须知；按构建类型分流到 GDK / UWP 两套教程 | [打开](https://www.mcappx.com/help/#_3) |
| 有关游戏构建类型 | 如何判断安装包属于 GDK 还是 UWP | [打开](https://www.mcappx.com/help/build-type/) |
| GDK 构建的安装方法 | 2025-09-03 之后的版本（安装包是 exe）| [打开](https://www.mcappx.com/help/gdk-install/) |
| UWP 构建的安装方法 | 2025-09-03 之前的版本（安装包是 Appx）| [打开](https://www.mcappx.com/help/uwp-install/) |
| UWP 安装（旧版 Win10）| 系统版本过旧、无法满足新版系统要求时使用 | [打开](https://www.mcappx.com/help/old-win10/) |
| 游戏运行环境 | 系统要求、本机架构与系统信息的查看方式 | [打开](https://www.mcappx.com/help/environment/) |
| 登录账户与游戏启动 | Store 账号、Preview 地区设置、教育版的账号限制 | [打开](https://www.mcappx.com/help/#_4) |
| 修复 Minecraft 0.15.0 崩溃 | 仅在该版本出现闪退时的专用处理方法 | [打开](https://www.mcappx.com/help/fix-mc015-crash/) |
| 下载附件 | MCDP 辅助部署程序、Minecraft 框架、Microsoft Store、应用安装程序、Xbox Identity Provider、Xbox Gaming Services、GDK 修补应用、根证书 | [打开](https://www.mcappx.com/download/) |
| 档案表 | 基岩版 / UWP 教育版 / Win32 教育版三个总表（本站数据同源）| [打开](https://www.mcappx.com/table/) |
| 开发者文档 · JSON 数据源 | 版本库 JSON 接口说明 | [打开](https://www.mcappx.com/dev-docs/data-source/) |
| 求助与反馈 | 用户协助中心（反馈频道）| [打开](https://www.mcappx.com/feedback/) |

## 安装前的准备：区分构建类型 {#_1}

Minecraft 的 Windows 版有两套构建，安装方式完全不同，选错教程会导致安装失败：

- **GDK 构建**：2025-09-03 起（Release 1.21.120、Preview 1.21.120.21 及以后）发布的版本，安装包类型是 **exe**。
- **UWP 构建**：2025-09-03 之前（Release 1.21.114、Preview 1.21.120.20 及以前）的版本，安装包类型是 **Appx**。

无法确定时可参考「有关游戏构建类型」中的界面特征，或直接查看安装包的扩展名。本站 [Windows 版](../windows/index.md) 页首的说明亦由此而来：GDK 构建可提供 msixvc 原始包直链，UWP 构建仅提供 UpdateID 与版本页。

## 下载环节：上游列出的三个常见问题 {#_2}

- **下载速度慢**：选择距离最近的节点；Chromium 内核浏览器可访问 `chrome://flags/#enable-parallel-downloading` 启用并行下载；或改用 IDM 等多线程下载器。
- **下载得到的是 zip 而非 Appx**：右键重命名，将扩展名由 `zip` 改为 `Appx`（注意保留扩展名前的点，否则系统仍无法识别）。
- **浏览器拦截下载**：以 Edge 为例，在下载项右侧「…」中选择「保留」，再展开「显示详细信息」并选择「仍然保留」。

## 安装环节：错误代码索引 {#_3}

上游将每条报错单独成节，此处仅做索引，具体步骤见对应条目：

| 现象 / 错误代码 | 环节 | 上游条目 |
| --- | --- | --- |
| 安装程序被 Defender SmartScreen 阻止 | 运行安装包 | [#defender-smartscreen](https://www.mcappx.com/help/#defender-smartscreen) |
| 双击 Appx 无响应 / 图标异常 | 运行安装包 | [#appx](https://www.mcappx.com/help/#appx) |
| 安装框架时进度条停滞 | 装框架 | [#_10](https://www.mcappx.com/help/#_10) |
| 在应用安装程序中点击「安装」后卡住 / 闪退 | 装框架 | [#_11](https://www.mcappx.com/help/#_11) |
| 需要修改 Minecraft 安装位置 | 安装前 | [#minecraft](https://www.mcappx.com/help/#minecraft) |
| 状态长时间显示 Queued（已排队）| 安装 | [#queued](https://www.mcappx.com/help/#queued) |
| `0x80073CFD` · `0x80073D10` · `0x80073CF3` · `0x80073CFB` · `0x80073D0A` | 安装 | [#0x80073cfd](https://www.mcappx.com/help/#0x80073cfd) · [#0x80073d10](https://www.mcappx.com/help/#0x80073d10) · [#0x80073cf3](https://www.mcappx.com/help/#0x80073cf3) · [#0x80073cfb](https://www.mcappx.com/help/#0x80073cfb) · [#0x80073d0a](https://www.mcappx.com/help/#0x80073d0a) |
| `0x80040154` · `0x8007007E` · `0x80073D28` | 安装 | [#0x80040154](https://www.mcappx.com/help/#0x80040154) · [#0x8007007e](https://www.mcappx.com/help/#0x8007007e) · [#0x80073d28](https://www.mcappx.com/help/#0x80073d28) |
| `0x80070570` · `0x800700B` · `0x80073CF0` | 安装 | [#0x80070570…](https://www.mcappx.com/help/#0x800705700x800700b0x80073cf0) |
| 部署 Add 操作失败 | 安装 | [#add](https://www.mcappx.com/help/#add) |
| 进度条长时间停滞 / `0xC0020036` · `0x80073CF6` | 安装 | [#0xc0020036…](https://www.mcappx.com/help/#0xc00200360x80073cf6) |
| 无法启动相关服务 / 无法安装应用包相关项 / 解析应用包时出错 / 安装权限不足 | 安装（上游注明可能与「破解器」改动有关）| [#_12](https://www.mcappx.com/help/#_12) · [#_13](https://www.mcappx.com/help/#_13) · [#_14](https://www.mcappx.com/help/#_14) · [#_15](https://www.mcappx.com/help/#_15) |

## 打开与登录 {#_4}

- **无法启动**：`0x803F8001`、提示「无法打开这个应用 / Minecraft 有问题」、停留在 Mojang Logo、UWP 版启动无响应、GDK 版启动无响应 / 提示找不到 DLL / 提示缺少 GameInput 组件，均在「打开问题解答」中各有一节，入口为 [#_16](https://www.mcappx.com/help/#_16)。
- **0.15.0 闪退**：仅在游玩 0.15.0 时崩溃的情况另有修复页，见 [fix-mc015-crash](https://www.mcappx.com/help/fix-mc015-crash/)。
- **基岩正式版 / 测试版**：先在 Microsoft Store 登录**已购买 Minecraft for Windows 的微软账户**，再从开始菜单启动；首次进入游戏时可点击「登录（免费注册）」绑定 Xbox Live（若已关闭，也可在游戏主界面左下角「登录」）。
- **基岩预览版（Preview）**：中国大陆用户需先将系统的「国家或地区」改为**美国**，随后同样在 Store 登录已购账户，再启动 Minecraft Preview。
- **教育版**：仅可使用**微软工作或学校账户**登录，微软个人账户不可用；无账户时可在启动页点击「如果您没有账户，请尝试演示课程」。
- 游戏内常见登录错误代码另有专节：[#minecraft_2](https://www.mcappx.com/help/#minecraft_2)。

## 上游列出的未解决问题 {#_5}

MCAPPX 在帮助中心末尾单列「我们未能解决的问题」，目前共三条：`0x80070570` / `0x800700B` / `0x80073CF0` 导致的安装失败、GDK 构建打开后没有反应、游戏内登录报「溺尸」错误码——其原因多为系统本身需要重置。上游给出的建议依次为：先查阅 [用户协助中心](https://www.mcappx.com/feedback/)、查阅微软官方文档与社区，最后考虑使用 Media Creation Tool 重置或重装 Windows（务必先备份 C 盘个人文件与游戏数据）。

## 版权与引用 {#_6}

- 帮助中心正文、截图与附件的版权归 MCAPPX；其首页明确禁止抄袭，本站因此只提供索引与摘要，正文请以 [mcappx.com/help](https://www.mcappx.com/help/) 为准。
- 本站的数据取自其 [档案表](https://www.mcappx.com/table/)与 [JSON 数据源](https://www.mcappx.com/dev-docs/data-source/)，按其开发者文档要求标注来源。

## 安装依赖与工具（上游「下载附件」） {#_7}

MCAPPX 在 [下载附件](https://www.mcappx.com/download/) 页列出以下附属组件。本站统一链接到对应工具的具体下载页，架构与节点由访客在源站选择；这些组件不是 Minecraft 游戏本体，本站不转存安装包。

- **MCDP 辅助部署程序** —— 安装 / 卸载 / 修复 / 校验文件的图形化工具，仅适用于 UWP 构建：[MCAPPX 下载页](https://www.mcappx.com/download/mcdp/)。
- **Minecraft 框架** —— VCLibs、Store.Engagement 等运行库：[MCAPPX 下载页](https://www.mcappx.com/download/mc-framework/)。
- **Microsoft Store**（商店本体）：[MCAPPX 下载页](https://www.mcappx.com/download/ms-store/)。
- **应用安装程序 App Installer**（装 `.appx` / `.msixbundle` 用）：[MCAPPX 下载页](https://www.mcappx.com/download/app-installer/)。
- **Xbox Identity Provider**（Xbox 账户登录依赖）：[MCAPPX 下载页](https://www.mcappx.com/download/xbox-identity-provider/)。
- **Xbox Gaming Services**（Xbox 游戏服务依赖）：[MCAPPX 下载页](https://www.mcappx.com/download/xbox-gaming-services/)。
- **GDK 功能修补应用**（`Minecraft_LaunchHelper.exe`）—— 仅适用于从 MCAPPX 安装的包，用于磁贴、文件关联与 URL Protocol：[MCAPPX 下载页](https://www.mcappx.com/download/gdk-launcher/)。
- **MCAPPX 根证书**（`rootCA.crt`）—— 名称 `RemyYYZ`，RSA 2048 / SHA-256，指纹 `07e745a52fea61208e74d2cd3d4901c4342bd0da`，到期 2126-02-25；请先阅读源站说明：[MCAPPX 下载页](https://www.mcappx.com/download/root-ca/)。

!!! note "与版本卡的关系"

    版本卡中的 MCAPPX 入口指向该版本的具体下载页，由源站提供安装包、架构及节点选项；上述工具另列于对应工具下载页。MCDownload 中的 MCAPPX 渠道仅保留具体下载页，不再列日本、美国节点。
