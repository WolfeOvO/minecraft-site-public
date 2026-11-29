---
tags:
  - "Minecraft"
  - "帮助"
---

MCDownload · 元数据、工具与外链 {#mcdownload}
==========================

[FCL 历史总览](../launchers/fcl/index.md) · [元数据 JSON](../../assets/mcdwei/metadata.json)

## 字段与来源口径 {#_1}

- Android / Windows 精确版本页的折叠区保留原版本、beta 渠道、架构、原 item 名、type、来源与请求地址。
- 源展示日期不是官方发布日期；1970-01-01 为未知占位。列表参考体积不是各架构、各文件的准确字节数。
- UpdateID 是 Xbox 标识，不是可点击下载地址。Windows 未声明架构的条目仍保留在元数据中，不造安装包。
- 游戏条目未提供逐文件体积或哈希；FCL 资产有各自字节大小与 content_type，但未提供哈希，不补造校验值。
- FCL 架构从文件名派生，不代表已检验 APK 内容。created_at / updated_at 和根时间戳保留各自源语义。
- 当前 FCL 接口快照含 30 个发布、150 个资产，并非官方完整历史；请在原 GitHub 发布页查询其余历史。
- 下载保留 API 返回的原始 URL，不按上游 notice 改写镜像。链接未执行文件下载或内容校验，不能视为已验证可下载。

## 工具与组件 {#_2}

7 类工具 · 12 个架构入口。

<a href="https://mcd.wei.qzz.io/misc">原工具栏目</a> · <a href="https://www.mcappx.com/download/">MCAPPX 来源页面</a>

以下是上游静态入口，不是版本 API；无版本、日期、体积或哈希，不把 dindex 当稳定文件 ID。

### Minecraft Framework {#minecraft-framework}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/1">Arm</a>
- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/11">x86/x64</a>
- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/9">Windows Phone Mobile arm</a>
- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/0">Windows Phone Mobile arm64</a>

### MCDP {#mcdp}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/4">Arm</a>
- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/3">x86</a>
- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/2">x64</a>

### Xbox Gaming Services {#xbox-gaming-services}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/6">x86/x64</a>

### Microsoft Store {#microsoft-store}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/7">x86/x64</a>

### Xbox Identity Provider {#xbox-identity-provider}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/8">x86/x64</a>

### GDK patch app {#gdk-patch-app}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/10">x86/x64</a>

### App Installer {#app-installer}

- <a href="https://ruanhor.dpdns.org/a/g/download-netdist-files/2yrhRLqd3yrif/5">x86/x64</a>

## Windows 无架构记录 {#windows}

71 个未声明架构的原始版本；仅保留记录，不提供下载按钮。

- <code>1.17.0.58</code>
- <code>1.16.200.53</code>
- <code>1.16.200.52</code>
- <code>1.16.30.57</code>
- <code>1.16.30.56</code>
- <code>1.16.100.58</code>
- <code>1.16.30.53</code>
- <code>1.16.30.52</code>
- <code>1.15.0.11</code>
- <code>1.15.0.56</code>
- <code>1.15.0.55</code>
- <code>1.14.1.2</code>
- <code>1.14.0.50</code>
- <code>1.14.0.6</code>
- <code>1.13.0.18</code>
- <code>1.13.0.16</code>
- <code>1.13.0.17</code>
- <code>1.10.0.3</code>
- <code>1.9.0.5</code>
- <code>1.9.0.3</code>
- <code>1.9.0.2</code>
- <code>1.8.0.14</code>
- <code>1.8.0.13</code>
- <code>1.8.0.11</code>
- <code>1.7.0.7</code>
- <code>1.7.0.5</code>
- <code>1.7.0.3</code>
- <code>1.5.0.10</code>
- <code>1.5.0.7</code>
- <code>1.5.0.1</code>
- <code>1.2.13.60</code>
- <code>1.2.20.2</code>
- <code>1.2.14.2</code>
- <code>1.2.13.12</code>
- <code>1.2.13.11</code>
- <code>1.2.13.8</code>
- <code>1.2.13.10</code>
- <code>1.2.13.6</code>
- <code>1.2.13.5</code>
- <code>1.2.10.1</code>
- <code>1.2.6</code>
- <code>1.2.6.2</code>
- <code>1.2.5.15</code>
- <code>1.2.0.31</code>
- <code>1.2.0.25</code>
- <code>1.2.0.22</code>
- <code>1.2.0.18</code>
- <code>1.2.0.15</code>
- <code>1.2.0.11</code>
- <code>1.2.0.9</code>
- <code>1.2.0.7</code>
- <code>1.1.3</code>
- <code>1.1.1</code>
- <code>1.0.9</code>
- <code>1.0.8</code>
- <code>1.0.7</code>
- <code>1.0.6</code>
- <code>1.0.5</code>
- <code>1.0.3</code>
- <code>1.0.2</code>
- <code>0.16.2</code>
- <code>0.15.1</code>
- <code>0.13.1</code>
- <code>0.13.0</code>
- <code>0.12.3</code>
- <code>0.12.2</code>
- <code>0.15.5</code>
- <code>1.2.0</code>
- <code>1.8.0.50</code>
- <code>1.8.0.51</code>
- <code>1.15.0.7</code>

## 官方网站与备用入口 {#_3}

- <a href="https://meloong.com/pcl">PCL</a>：第三方启动器官网；仅外链，不托管安装包。
- <a href="https://hmcl.huangyuhui.net/">HMCL</a>：第三方启动器官网；仅外链，不托管安装包。
- <a href="https://mc.163.com/">网易我的世界</a>：中国版运营商官网；仅外链，不托管安装包。
- <a href="https://mcd.wei.qzz.io/pcl">PCL 备用入口的原页面</a>：仅学习参考，非官方分发，禁止商用或再分发。源文案同时出现 2.13 与 2.99，不据此标注包版本；仅外链原页面，不镜像备用文件。

## 使用边界 {#_4}

- MCDownload 为社区站点，与 Mojang / Microsoft 无隶属关系。公开 API 可读取不等于数据库、游戏或备用包再分发授权。
- 上游网页 robots 禁止爬取；本页基于已存审计快照及公开 API 元数据，不扩抓网页、不转载正文。长期批量接入须确认上游许可与缓存政策。
- 未执行移动云盘列目录或换直链；这些操作涉及登录与游客配额，不在构建期间访问。
- 公开接口文档：<a href="https://developers.ruanhor.dpdns.org/zh/api/mcdownload.html">MCDownload API</a>
