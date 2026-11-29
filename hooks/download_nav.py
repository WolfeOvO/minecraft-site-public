"""构建期把「大版本」页面按年代分组挂到平台页下面（侧边栏三级：平台 → 分组 → 大版本）。

背景：`mkdocs.yml` 的 `not_in_nav: /download/**` 只是让 MkDocs 不再对这批页面报
「存在但不在 nav 里」，同时也意味着侧边栏里看不到它们——用户只能从平台页点进去。
2026-10-28 用户要求像参考站（nc233.endyun.ltd 的「MC 版本库」）那样分层：

    基岩版 · Android
      26.X                     → 只有一个大版本时不套一层，直接是叶子
      1.2X.X                   → 分组页（列出该组的 1.21 / 1.20 …）
        1.21
        1.20
      ...

分组规则与「平台页 / 分组页」同源：`minecraft.model.major_group()` / `grouped_majors()` /
`group_slug()`；大版本清单以 `data/catalog.json` 的 `devices.<dev>.majors` 为准（新 → 旧），
路径用 `major_slug()` 换算，和 `gamelib/pages.py` 生成的文件名一致，所以新增平台或
新增大版本都不用改 `mkdocs.yml`。

配合 `theme.features` 里的 `navigation.indexes`：nav 里裸路径（无标题）的条目是该栏目的
索引页，栏目名即它的标题。切 Zensical 时 hooks 会被静默忽略，届时要把 nav 预生成进
`mkdocs.yml`。
"""

import json
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('MINECRAFT_DATA') or '/data/minecraft-sources/data') / 'catalog.json'

# 平台页路径 → catalog 里的 dev 键
PLATFORMS = {
    "minecraft/java/index.md": "java",
    "minecraft/android/index.md": "android",
    "minecraft/ios/index.md": "ios",
    "minecraft/windows/index.md": "windows",
    "minecraft/edu-uwp/index.md": "edu_uwp",
    "minecraft/edu-win32/index.md": "edu_win32",
    "stardew/android/index.md": "stardew",
}

# 分组函数必须与页面生成一致（同一个包）
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    from minecraft.model import (grouped_majors, group_slug, load, major_slug,
                               ordered_majors)
except Exception:  # 生成器不可用时退化成「平铺」，不至于把侧边栏弄空
    def major_slug(major):
        s = str(major).replace(".", "-").replace(" ", "-")
        return "".join(c for c in s if c.isalnum() or c in "_-")

    def load(dev):
        return None

    def ordered_majors(dev, versions):
        return sorted({str(v.get("v") or "") for v in versions})

    def grouped_majors(dev, majors):
        return {"全部": list(majors)}

    def group_slug(group):
        return "all"


def _exists(rel):
    return (Path(os.environ.get('MINECRAFT_DOCS') or ROOT/'build/docs') / rel).exists()


def _tree(dev, majors):
    """一个大版本清单 → nav 子项（分组 → 大版本）。"""
    items = []
    for group, group_list in grouped_majors(dev, majors).items():
        # 26.x / 1.x 显示成 26.X / 1.X，与分组标签一致（slug 不变）
        leaves = [{m[:-1] + "X" if m.endswith(".x") else m: f"download/{dev}/{major_slug(m)}/index.md"}
                  for m in group_list
                  if _exists(f"download/{dev}/{major_slug(m)}/index.md")]
        if not leaves:
            continue
        if len(leaves) == 1:
            items.extend(leaves)                      # 单大版本分组不套一层
            continue
        index = f"download/{dev}/groups/{group_slug(group)}/index.md"
        if not _exists(index):
            items.extend(leaves)
            continue
        items.append({group: [index] + leaves})       # 首项裸路径 = 分组索引页
    return items


def _walk(items, fill):
    """递归找「首项是无标题平台页路径」的分组，把大版本子树追加进去。"""
    for item in items:
        if not isinstance(item, dict):
            continue
        for _title, value in item.items():
            if isinstance(value, list):
                if value and isinstance(value[0], str) and value[0] in PLATFORMS:
                    value.extend(fill(PLATFORMS[value[0]]))
                else:
                    _walk(value, fill)


def on_config(config):
    try:
        doc = json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return config
    devices = doc.get("devices") or {}
    cache = {}

    def fill(dev):
        # 大版本清单走 model.load()，和 pages.py 生成页面时同一份数据：
        # 它会注入「Wiki 有词条、但没有安装包」的占位版本（Windows 的 0.17 就是
        # 这样多出来的一个大版本），直接读 data/<dev>.json 会漏掉这些页面。
        # catalog 的 majors 是同步快照，只作兜底。
        if dev not in cache:
            majors = []
            try:
                doc_dev = load(dev) or {}
                majors = ordered_majors(dev, doc_dev.get("versions") or [])
            except Exception:
                majors = []
            if not majors:
                majors = [m.get("major") for m in (devices.get(dev) or {}).get("majors") or []]
            cache[dev] = _tree(dev, [m for m in majors if m])
        return cache[dev]

    nav = getattr(config, "nav", None) or []
    _walk(nav, fill)
    config.nav = nav
    return config
