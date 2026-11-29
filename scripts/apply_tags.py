#!/usr/bin/env python3
"""给 docs 下每个 Markdown 页面补 tags 前置元数据（Zensical 新版标签/筛选用）。

规则按路径生成，幂等：已有 tags 的页面不动；没有 front matter 的页面新建。
主站（MkDocs）不启用 tags 插件，这些字段只会被解析掉，不影响旧版渲染。

用法：python3 scripts/apply_tags.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = pathlib.Path(os.environ.get('MINECRAFT_DOCS') or ROOT/'build/docs')

# 目录段 → 标签
PLATFORM = {
    "java": "Java版",
    "windows": "基岩版",
    "android": "基岩版",
    "ios": "基岩版",
    "stardew": "星露谷",
    "edu_uwp": "教育版",
    "edu_win32": "教育版",
}
PLATFORM_OS = {"windows": "Windows", "android": "Android", "ios": "iOS"}
LOADER = {"forge": "Forge", "fabric": "Fabric", "neoforge": "NeoForge", "quilt": "Quilt"}


def version_tag(seg: str) -> str | None:
    if seg in ("legacy",):
        return "远古版本"
    if seg.startswith("snapshots-"):
        return "快照"
    m = re.fullmatch(r"(\d+)-([0-9x]+)", seg)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    return None


def tags_for(rel: pathlib.PurePosixPath) -> list[str]:
    parts = rel.parts
    top = parts[0]

    if top == "download":
        tags = ["下载"]
        if len(parts) > 1:
            plat = parts[1]
            if plat in PLATFORM:
                tags.append(PLATFORM[plat])
                if plat in PLATFORM_OS:
                    tags.append(PLATFORM_OS[plat])
            if len(parts) > 2:
                v = version_tag(parts[2])
                if v:
                    tags.append(v)
        return tags

    if top == "minecraft":
        tags = ["Minecraft"]
        if len(parts) > 1:
            sub = parts[1]
            if sub in ("java", "windows", "android", "ios", "edu-uwp", "edu-win32"):
                tags.append("Java版" if sub == "java" else "基岩版" if sub in ("windows", "android", "ios") else "教育版")
                if sub in PLATFORM_OS:
                    tags.append(PLATFORM_OS[sub])
            elif sub == "help":
                tags.append("帮助")
        return tags

    if top == "resources":
        tags = ["资源"]
        if len(parts) > 1:
            tags.append("模组加载器")
            if parts[1] in LOADER:
                tags.append(LOADER[parts[1]])
        return tags

    if top == "runtime":
        return ["运行时", "Java"]
    if top == "server":
        return ["服务端"]
    if top == "stardew":
        return ["星露谷"]
    if top == "terraria":
        return ["泰拉瑞亚"]
    if top == "rustedwarfare":
        return ["铁锈战争"]
    if top in ("about", "preread", "help"):
        return ["文档"]
    return ["版本库"]


FM = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)


def yaml_tags(tags: list[str]) -> str:
    return "tags:\n" + "".join(f"  - {json.dumps(t, ensure_ascii=False)}\n" for t in tags)


def main() -> int:
    dry = "--dry-run" in sys.argv
    changed = skipped = 0
    for path in sorted(DOCS.rglob("*.md")):
        rel = pathlib.PurePosixPath(path.relative_to(DOCS).as_posix())
        if rel.name in ("tags.md", "index.md") and len(rel.parts) == 1:
            pass
        text = path.read_text(encoding="utf-8", errors="replace")
        tags = tags_for(rel)
        new = None
        m = FM.match(text)
        if m:
            block = m.group(1)
            lines = block.splitlines()
            keep, drop = [], False
            for ln in lines:
                if re.match(r"^tags:", ln):
                    drop = True
                    continue
                if drop and (ln.startswith(("  ", "\t")) or not ln.strip()):
                    continue
                drop = False
                keep.append(ln)
            block2 = "\n".join(keep).rstrip("\n")
            new = "---\n" + (block2 + "\n" if block2 else "") + yaml_tags(tags) + "---\n" + text[m.end():]
        else:
            new = "---\n" + yaml_tags(tags) + "---\n\n" + text
        if not dry:
            path.write_text(new, encoding="utf-8")
        changed += 1
    print(f"tagged {changed} pages, skipped {skipped} (already tagged)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
