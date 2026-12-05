"""Java 版启动器下载：两层 tab（设备 → 启动器），下面是该启动器的版本与下载。

数据来自 MCiSEE（https://github.com/teaSummer/MCiSEE）的 launcher.json，
渲染全部使用 Material 原生 tab / 列表 / 按钮。
"""
from .config import DATA as CLOUD_DATA

import json
from pathlib import Path
from urllib.parse import urlparse

from .md import dlc, tabs

CACHE = (CLOUD_DATA / 'launchers.json')
# 上游只有 MCiSEE 那份清单，且 fetch_launchers.py 每 7 天整份覆盖；社区新启动器
# 写在 launchers_extra.json 里另外合并，刷新上游不会把它们清掉。
EXTRA = (CLOUD_DATA / 'launchers_extra.json')

DEVICE_TABS = [
    ("Windows", "WindowsLauncher"),
    ("macOS", "macOSLauncher"),
    ("Linux", "LinuxLauncher"),
    ("Android", "AndroidLauncher"),   # 含 HarmonyOS
    ("iOS", "iOSLauncher"),           # 含 iPad
]


def _load():
    try:
        doc = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, ""
    return doc.get("data") or {}, (doc.get("generated") or "")[:10]


def _load_extra():
    try:
        doc = json.loads(EXTRA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc.get("data") or {}


def _load_policy():
    """Keep rejected upstream entries out even after the source list refreshes."""
    path = EXTRA.with_name("launchers_policy.json")
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _merge(data, extra, policy=None):
    """Merge without duplicates, apply review exclusions, then rank sources."""
    def key(item):
        return ((item.get("abbr") or "").strip()
                or (item.get("title") or "").strip()).lower()

    merged = {k: list(v) for k, v in data.items() if isinstance(v, list)}
    for dev_key, items in extra.items():
        bucket = merged.setdefault(dev_key, [])
        seen = {key(x) for x in bucket if isinstance(x, dict)}
        for item in items:
            if not isinstance(item, dict):
                continue
            if key(item) in seen:
                continue
            bucket.append(item)
            seen.add(key(item))
    policy = _load_policy() if policy is None else policy
    excluded_names = {str(x).strip().lower() for x in policy.get("excluded_abbr", [])}
    excluded_repos = {str(x).rstrip("/").lower() for x in policy.get("excluded_repos", [])}
    for device, bucket in merged.items():
        merged[device] = [item for item in bucket if isinstance(item, dict)
                          and key(item) not in excluded_names
                          and str(item.get("github") or item.get("url") or "").rstrip("/").lower() not in excluded_repos]
        merged[device].sort(key=lambda item: 0 if urlparse(item.get("github") or "").hostname == "github.com" else 1)
    return merged


def _project_label(url):
    """项目链接的显示名：GitHub 用 owner/repo，其它用域名。"""
    try:
        parsed = urlparse(url if "//" in url else "https://" + url)
    except ValueError:
        return url
    host = (parsed.hostname or "").lower().replace("www.", "")
    path = (parsed.path or "").strip("/")
    if host in ("github.com", "gitee.com", "gitlab.com"):
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
            return f"{parts[0]}/{repo}"
    return host or url


def _launcher_block(item):
    """单个启动器 tab 的内容：名字 / 版本 / 项目 / 下载按钮。"""
    abbr = (item.get("abbr") or "").strip()
    name = (item.get("title") or "").strip()
    version = (item.get("version") or "").strip() or "—"
    if version.startswith("ersion-"):        # 上游 ColorMC 的版本号被打头
        version = "v" + version[len("ersion-"):]
    download = (item.get("download") or "").strip()
    project = (item.get("github") or item.get("url") or "").strip()

    head = f"**{abbr}** · {name}" if abbr else f"**{name}**"
    lines = [head, "", f"- **版本**：`{version}`"]
    if project:
        lines.append(f"- **项目**：[{_project_label(project)}]({project})")
    if item.get("description"):
        lines += ["", str(item["description"])]
    if item.get("source_url"):
        lines += ["", f"- **源码**：[对应发行源码]({item['source_url']})"]
    if item.get("release_url"):
        lines.append(f"- **发布**：[公开发行页]({item['release_url']})")
    if 'catalog_cloud_downloads' in item:
        from .catalog.render import render_link
        for cloud in item['catalog_cloud_downloads']:
            lines.append('- **备用下载**：'+render_link(cloud['catalog_control'],'作者公开渠道'))
    elif __import__('os').environ.get('MINECRAFT_CATALOG') and item.get('cloud_urls'):
        raise ValueError('Launcher backups have no compiled controls')
    else:
        for cloud in item.get("cloud_urls") or []:
            if isinstance(cloud, str):
                lines.append(f"- **备用下载**：[作者公开渠道]({cloud})")
    if download:
        # 计数：与版本卡的普通下载按钮同一套 .dlc。下拉菜单由 dl-options.js 生成，
        # 它会把这段 span 搬进「GitHub 源站」项，并与镜像项共用同一个计数键。
        if 'catalog_control' in item:
            from .catalog.render import render_control
            lines += ['',render_control(item['catalog_control'])]
        elif __import__('os').environ.get('MINECRAFT_CATALOG'):
            raise ValueError('Launcher download has no compiled catalog control')
        else:
            lines += ["", f"[下载 :material-download:{dlc(download)}]({download})"
                      "{ .md-button .mc-button }"]
    else:
        lines.append("- **下载**：上游暂未提供")
    if abbr.upper() == "FCL":
        lines += ["", "[FCL 历史版本与全部架构](../launchers/fcl/index.md)"]
    elif abbr.upper() == "AXOLOTL":
        lines += ["", "[Axolotl 历史版本与全部架构](../launchers/axolotl/index.md)"]
    return "\n".join(lines)


def launcher_section(dev):
    """只在 Java 平台页插入；没有数据时返回空串。"""
    if dev != "java":
        return ""
    if __import__('os').environ.get('MINECRAFT_CATALOG'):
        from .model import loads
        data=loads('launchers-effective.json')['data']
    else:
        data, generated = _load()
        data = _merge(data, _load_extra())
    if not data:
        return ""

    device_pairs = []
    total = 0
    for label, key in DEVICE_TABS:
        items = [x for x in (data.get(key) or []) if isinstance(x, dict)]
        total += len(items)
        if not items:
            device_pairs.append((label, "_暂无收录_"))
            continue
        launcher_pairs = []
        for item in items:
            tab_name = ((item.get("abbr") or "").strip()
                        or (item.get("title") or "").strip() or "启动器")
            launcher_pairs.append((tab_name, _launcher_block(item)))
        device_pairs.append((label, tabs(launcher_pairs)))

    counts = "、".join(f"{label} {len([x for x in (data.get(key) or []) if isinstance(x, dict)])}"
                      for label, key in DEVICE_TABS)
    note = (f"共 {total} 条平台记录（{counts}；同一项目跨平台分别列出）。"
            "先选设备、再选启动器，下面给出版本与公开下载地址。"
            "GitHub 源码项目优先，其他公开源码与网盘分发次之；"
            "不收录闭源、仅预告或界面演示、无完整运行包以及必须加群或私信获取的项目。"
            "清单以 MCiSEE 与本站核验增补合并，新增项目保留源码与发行页。")
    return ("## Java 版启动器\n\n"
            f"{note}\n\n"
            + tabs(device_pairs)
            + "\n")
