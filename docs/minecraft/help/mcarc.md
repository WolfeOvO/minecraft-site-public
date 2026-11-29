---
tags:
  - "Minecraft"
  - "帮助"
---

使用帮助 · MCARC / zihao_il {#mcarc-zihao_il}
==========================

<span class="wtags">本站对应 · Android（基岩版）</span>

[← 使用帮助总览](index.md)

MCARC 文档站的《新手教程》说明 Android 安装包获取之后的各项操作：文件名的判读、架构的选择、存档路径的修改、联机方式、共存包的制作，以及覆盖安装失败后的处置。以下按其小节顺序整理要点，并标注出处。

!!! note "许可与引用"

    文档站为 MIT 许可（源文件在 [zihao-il/bbk-docs](https://github.com/zihao-il/bbk-docs)），因此本站可按原文摘编并标注来源；具体措辞、截图与工具下载地址以 [原文](https://docs.mcarc.top/%E6%96%B0%E6%89%8B%E6%95%99%E7%A8%8B/) 为准。

## 文档入口 {#_1}

| 页面 | 内容 | 链接 |
| --- | --- | --- |
| 新手教程 | 命名、游玩建议、联机、共存、覆盖安装、数据提取 | [docs.mcarc.top/新手教程](https://docs.mcarc.top/%E6%96%B0%E6%89%8B%E6%95%99%E7%A8%8B/) |
| API 文档 | 版本库 JSON 接口总览：域名、请求头、三个接口 | [docs.mcarc.top/API 文档](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/) |
| API · `/last_version` | 取最新版本数据 | [打开](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/last_version.html) |
| API · `/get_version` | 取某一大版本的全部版本数据（**本站 Android 同步即使用该接口**）| [打开](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/get_version.html) |
| API · `/search_version` | 搜索版本 | [打开](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/search_version.html) |
| RSS 订阅、WebSocket | 更新订阅与实时推送 | [RSS](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/RSS%E8%AE%A2%E9%98%85.html) · [WebSocket](https://docs.mcarc.top/API%E6%96%87%E6%A1%A3/WebSocket%E6%9C%8D%E5%8A%A1%E5%99%A8.html) |
| 文档站首页 | 入口与备用文档链接 | [docs.mcarc.top](https://docs.mcarc.top/) |

!!! tip "给开发者：该接口为本站的数据来源"

    接口主域名 `https://api.mcarc.top`，备用 `http://bbk.endyun.ltd:9000/api`，请求头为 `application/x-www-form-urlencoded`。本站 Android 版的 MCARC 条目来自 `POST /get_version`（参数 `v`=大版本、`b`=2），字段与口径见上述接口页。

## 两条前置结论 {#_2}

- **更新时沿用原下载来源**：同一来源的安装包可覆盖安装，跨来源或跨包型通常不可。
- 站内除名称含「原版」的安装包外，均为**去验证版本**；建议购买正版。

## 文件命名规则 {#_3}

命名格式：`Minecraft PE(B) x.xx.xx v7(8)a.apk`

| 片段 | 含义 |
| --- | --- |
| `Minecraft` | 游戏名 |
| `PE` | 正式版 |
| `PEB` | 测试版 |
| `x.xx.xx` | 版本号 |
| `v7a` | 32 位安装包（armeabi-v7a）|
| `v8a` | 64 位安装包（arm64-v8a），当前多数手机采用该架构 |
| `去音乐包` | 移除了内置音乐包（唱片音乐），可按需另行下载音乐包补回 |
| `原版` | 原版安装包，经谷歌验证；未购买正版的用户进入游戏时会提示证书错误 |

## 存档路径：1.18 起的「路径修改」 {#118}

1.18 起游戏数据默认位于 `Android/data/com.mojang.minecraftpe/`（应用私有目录），卸载游戏即一并删除；旧版本则直接在内部存储建立 `games` 文件夹。包名含「路径修改」的安装包会将数据位置改回 `/storage/emulated/0/games/com.mojang/`：卸载不会丢失数据，代价是每次进入游戏会弹出一次迁移提示。

- 如需彻底避免该提示：可尝试删除数据目录中的 `AndroidApi30ScopedStorage.migration.json`。
- 首次使用时需在系统设置中为游戏授予存储权限。

## 游玩建议（原文 8 条中的通用项） {#8}

- 无法确定架构时：选用 `v8a`（64 位）。
- 同一来源下载的安装包可直接覆盖升级，无需先行卸载。
- 进入游戏后将存储位置设置为「外部」（设置 → 存储）。
- 使用移动数据无法进入服务器时：在设置 → 通用中开启「使用数据」。
- 无法看到其他玩家的自定义皮肤时：在设置 → 通用中关闭「仅允许受信任的皮肤」。
- 测试版 / 预览版顶部的水印可通过去水印材质去除（分旧版与 1.21.100 及以上两套，新版需在视频设置中开启相应开关）。
- 已 Root 的设备建议使用 McHook 模块。

## 联机 {#_4}

1. **Xbox 互为好友**后可直接加入。
2. **局域网**：处于同一 WiFi 时，一台设备进入游戏创建房间，其他设备在「好友」列表中即可看到该房间；也可由一台设备开启热点，其他设备连接该热点后进入房间（原文另提到可先连接 WiFi 进入房间，再开启热点供其他设备使用）。房间未显示时，由房主确认设置中的「多人游戏」是否已开启。
3. 使用局域网联机前，需先完成上述「使用数据」设置。

## 共存制作与覆盖安装失败 {#_5}

- **共存**（同一台设备安装两个 Minecraft）：使用 MT 管理器修改包名并重新签名。上游在原文中提供了签名密钥与密码，将密钥文件放入 `MT2/keys` 后即可直接覆盖安装，也可改用版本库 APP 操作。
- **覆盖安装失败**（曾执行「保留数据卸载」后无法再次安装）：使用 adb 清除残留登记——
  ```bash
  adb uninstall com.mojang.minecraftpe
  ```
- Android 自助工具：McHook，或版本库 APP（需 Shizuku 激活）。
- Windows 版的对应做法：使用上游自助工具，或先安装较早 / 较高版本的安装包后再卸载一次（卸载时**不要**勾选「保留应用数据」）。

## 提取游戏数据 {#_6}

做法是使用**同包名、同签名**的安装包覆盖安装，以取得游戏目录中的数据；原文按下载来源分别给出操作方式，并附 OneDrive / 蓝奏云下载地址。

## 与本站的关系 {#_7}

- 本站 Android 版「MCARC / zihao_il」条目取自该版本库；2023 年以前的旧版本另有部分来自 [MCARC 旧版归档](mcarc-archive.md)。
- 本站仅做索引：下载链接指向上游，账号与版本文件本身的问题请联系上游。
