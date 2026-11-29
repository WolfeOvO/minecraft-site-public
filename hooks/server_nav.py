"""构建期把服务端核心页面挂进 nav（按类别分组）。

核心列表来自 data/server.json（同步脚本生成），所以 nav 不能写死在 mkdocs.yml：
新增/下线的核心要自动跟随。此 hook 只替换「服务端核心」这一节，其余 nav 原样。

2026-10-28 把 hooks 整体挪到 scripts/postbuild.py 时，这个 hook 被漏掉了，
结果侧边栏只剩「总览」，用户以为 Forge / Fabric 等核心没收录。现在单独恢复它：
它只改 config.nav，必须在构建期跑（postbuild 改不了已编译的 HTML）。
切到 Zensical 时 hooks 会被静默忽略，届时要把 nav 预生成进 mkdocs.yml。
"""

import json
import os
from collections import OrderedDict
from pathlib import Path

DATA = Path(os.environ.get('MINECRAFT_DATA') or '/data/minecraft-sources/data') / 'server.json'

KIND_ORDER = ["原版", "插件服", "混合端", "模组服", "代理", "互通", "官方服务端",
              "插件加载器", "服务端", "运行环境"]

# 与 gamelib/server.py 的 HIDDEN_CORES 保持一致（hooks 由 mkdocs 独立加载，
# 不 import 站点包）：Vanilla 已并入 Java 版版本库，不在服务端核心单独成页。
HIDDEN_CORES = {"vanilla"}


def on_config(config):
    try:
        doc = json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return config
    cores = {k: v for k, v in (doc.get("cores") or {}).items() if k not in HIDDEN_CORES}
    if not cores:
        return config

    groups = OrderedDict()
    for key, core in cores.items():
        groups.setdefault(core.get("kind") or "其他", []).append((key, core))

    items = [{"总览": "server/index.md"}, {"Java 运行库": "runtime/java/index.md"}]
    for kind in KIND_ORDER + [k for k in groups if k not in KIND_ORDER]:
        if kind not in groups:
            continue
        items.append({kind: [{core.get("name") or key: f"server/{key}/index.md"}
                             for key, core in groups[kind]]})

    nav = getattr(config, "nav", None) or []
    for item in nav:
        if isinstance(item, dict) and "服务端核心" in item:
            item["服务端核心"] = items
    config.nav = nav
    return config
