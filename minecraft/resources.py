"""模组加载器页面：Forge / NeoForge / OptiFine / LiteLoader / Fabric / Quilt。

Forge / NeoForge / OptiFine / LiteLoader 是「按 MC 版本」组织（BMCLAPI 镜像数据）；
Fabric / Quilt 的加载器版本与 MC 版本解耦，按加载器 / 安装器平铺。
返回 {docs 相对路径: 页面文本}，由 build 统一落盘。
"""

import re
from collections import OrderedDict

from .config import DOCS
from .md import table
from .model import loads, version_tuple

FORGE_DL = "[下载 :material-download:]({url}){{ .md-button .button-all }}"


def download_cell(item):
    if 'catalog_control' in item:
        from .catalog.render import render_control
        return render_control(item['catalog_control'],inline=True)
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        raise ValueError('Resource download has no compiled catalog control')
    return FORGE_DL.format(url=item['url']) if item.get('url') else '—'


def _group_by_mc(items):
    out = OrderedDict()
    for item in items:
        out.setdefault(item.get("mcversion") or "其他", []).append(item)
    return out


def _mc_slug(mc):
    return re.sub(r"[^0-9A-Za-z._-]", "-", str(mc))


def _by_version(items):
    return sorted(items, key=lambda x: (version_tuple(x.get("version")), x.get("build") or 0),
                  reverse=True)


def _loader_table(items):
    rows = []
    for item in sorted(items, key=lambda x: version_tuple(x.get("version")), reverse=True):
        url = item.get("url") or ""
        rows.append([f'`{item.get("version")}`',
                     "稳定" if item.get("stable") else "测试",
                     download_cell(item)])
    return table(["加载器版本", "稳定性", "下载"], rows)


def build_resources():
    """返回 {路径: 文本}；没有 resources.json 时返回空。"""
    data = loads("resources.json")
    if not data:
        return {}

    forge = data.get("forge") or []
    neo = data.get("neoforge") or []
    optifine = data.get("optifine") or []
    lite = data.get("liteloader") or []
    fabric = data.get("fabric") or {}
    quilt = data.get("quilt") or {}

    forge_by_mc = _group_by_mc(forge)
    neo_by_mc = _group_by_mc(neo)
    fabric_loader = fabric.get("loader") or []
    fabric_installer = fabric.get("installer") or []
    quilt_loader = quilt.get("loader") or []
    quilt_installer = quilt.get("installer") or []

    pages = {}

    # ---- 总览
    pages["resources/index.md"] = f'''# 模组加载器

模组加载器、优化补丁与安装器。Forge / NeoForge / OptiFine / LiteLoader 走 BMCLAPI 镜像，
Fabric / Quilt 走各自官方 maven。

{table(["资源", "条目", "说明"], [
    [f"[Fabric](fabric/index.md)", len(fabric_loader), f"{len(fabric_installer)} 个安装器；加载器与 MC 版本解耦"],
    [f"[Quilt](quilt/index.md)", len(quilt_loader), f"{len(quilt_installer)} 个安装器；兼容 Fabric 模组"],
    [f"[Forge](forge/index.md)", len(forge), f"{len(forge_by_mc)} 个 MC 版本"],
    [f"[NeoForge](neoforge/index.md)", len(neo), f"{len(neo_by_mc)} 个 MC 版本"],
    [f"[OptiFine](optifine.md)", len(optifine), "各 MC 版本 HD_U / preview"],
    [f"[LiteLoader](liteloader.md)", len(lite), "1.5.2–1.12.2（已停止维护）"],
    [f"[Iris](iris.md)", len(data.get("iris") or []), "光影加载器，按 MC 版本发布"],
], ["---", "---:", "---"])}

!!! note "说明"

    - Java 运行时列表（`/java/list`）当前返回 403，未收录。
    - authlib-injector 镜像页：<https://bmclapi2.bangbang93.com/mirrors/authlib-injector>
'''

    # ---- Forge
    rows = []
    for mc, items in sorted(forge_by_mc.items(), key=lambda kv: version_tuple(kv[0]), reverse=True):
        rows.append([f"[{mc}]({_mc_slug(mc)}.md)", len(items), f'`{_by_version(items)[0]["version"]}`'])
    pages["resources/forge/index.md"] = (
        f"# Forge\n\n共 **{len(forge)}** 个构建，覆盖 **{len(forge_by_mc)}** 个 MC 版本。\n\n"
        + table(["MC 版本", "构建数", "最新 Forge"], rows, ["---", "---:", "---"]) + "\n")
    for mc, items in forge_by_mc.items():
        rows = [[f'`{it["version"]}`', it.get("build") or "—", download_cell(it)]
                for it in _by_version(items)]
        pages[f"resources/forge/{_mc_slug(mc)}.md"] = (
            f"# Forge · {mc}\n\n共 **{len(items)}** 个构建。\n\n"
            + table(["Forge 版本", "Build", "下载"], rows, ["---", "---:", "---"]) + "\n")

    # ---- NeoForge
    rows = []
    for mc, items in sorted(neo_by_mc.items(), key=lambda kv: version_tuple(kv[0]), reverse=True):
        rows.append([f"[{mc}]({_mc_slug(mc)}.md)", len(items), f'`{_by_version(items)[0]["version"]}`'])
    pages["resources/neoforge/index.md"] = (
        f"# NeoForge\n\n共 **{len(neo)}** 个版本，覆盖 **{len(neo_by_mc)}** 个 MC 版本。\n\n"
        + table(["MC 版本", "版本数", "最新 NeoForge"], rows, ["---", "---:", "---"]) + "\n")
    for mc, items in neo_by_mc.items():
        rows = [[f'`{it["version"]}`', download_cell(it)]
                for it in _by_version(items)]
        pages[f"resources/neoforge/{_mc_slug(mc)}.md"] = (
            f"# NeoForge · {mc}\n\n共 **{len(items)}** 个版本。\n\n"
            + table(["NeoForge 版本", "下载"], rows, ["---", "---"]) + "\n")

    # ---- OptiFine
    rows = [[it["mcversion"], it["type"], it["patch"], f'`{it["filename"]}`',
             download_cell(it)]
            for it in sorted(optifine,
                             key=lambda x: (version_tuple(x.get("mcversion")), x.get("patch") or ""),
                             reverse=True)]
    pages["resources/optifine.md"] = (
        f"# OptiFine\n\n共 **{len(optifine)}** 个文件。\n\n"
        + table(["MC 版本", "类型", "补丁", "文件", "下载"], rows, ["---", "---", "---", "---", "---"])
        + "\n")

    # ---- LiteLoader
    rows = [[it["mcversion"], f'`{it["version"]}`', f'`{it["file"]}`', download_cell(it)]
            for it in sorted(lite, key=lambda x: version_tuple(x.get("mcversion")), reverse=True)]
    pages["resources/liteloader.md"] = (
        f"# LiteLoader\n\n共 **{len(lite)}** 个构建。\n\n"
        + table(["MC 版本", "版本", "文件", "下载"], rows, ["---", "---", "---", "---"]) + "\n")

    # ---- Fabric / Quilt
    for key, payload, note in (
        ("fabric", fabric,
         "Fabric 加载器不绑定具体 MC 版本：同一加载器版本可用于其支持的所有 MC 版本，"
         "安装时由 Fabric Installer 生成对应版本的启动配置。"),
        ("quilt", quilt,
         "Quilt 兼容 Fabric 模组；加载器同样与 MC 版本解耦，需用 Quilt Installer 安装。"),
    ):
        loaders = payload.get("loader") or []
        installers = payload.get("installer") or []
        if not loaders and not installers:
            continue
        name = payload.get("name") or key.title()
        pages[f"resources/{key}/index.md"] = (
            f"# {name}\n\n{note}\n\n"
            f"## 加载器（{len(loaders)}）\n\n{_loader_table(loaders)}\n\n"
            f"## 安装器（{len(installers)}）\n\n{_loader_table(installers)}\n")
    # ---- Iris Shaders（官方 GitHub Releases）
    iris = data.get("iris") or []
    if iris:
        rows = [[it.get("mcversion") or "",
                 f'`{it.get("version")}`' + (f' · {it["variant"]}' if it.get("variant") else ""),
                 f'`{it.get("filename")}`',
                 download_cell(it)]
                for it in sorted(iris, key=lambda x: version_tuple(x.get("mcversion")), reverse=True)]
        pages["resources/iris.md"] = (
            f"# Iris Shaders\n\n共 **{len(iris)}** 个构建，覆盖 "
            f"**{len({x.get('mcversion') for x in iris})}** 个 MC 版本。\n\n"
            "Iris 是开源的现代光影加载器（Sodium 生态），官方构建按 MC 版本发布在 GitHub Releases；"
            "客户端安装，服务端无需此文件。\n\n"
            + table(["MC 版本", "Iris 版本", "文件", "下载"], rows, ["---", "---", "---", "---"]) + "\n")
    return pages
