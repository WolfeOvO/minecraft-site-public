#!/usr/bin/env python3
"""线上 Zensical 构建（/gamelib/ 根）的静态 nav 生成器。

Zensical 不支持 MkDocs 的 `hooks:`，所以 `hooks/download_nav.py`（平台页 → 分组 → 大版本）
与 `hooks/server_nav.py`（服务端核心按类别）在 Zensical 构建里被**静默忽略**，/new 的侧边栏
因此只剩「Java 版 / 基岩版 · Android / …」这一层，大版本子项全部消失（用户 2026-10-31 报
「这些折叠页面没了」）。

做法：用 MkDocs 自己的配置加载器读 `mkdocs.yml`（拿到完整 nav），按顺序跑两个 hook，
再把结果写进 `mkdocs.zpreview.gen.yml`（= mkdocs.zpreview.yml 但 nav 段是预生成的静态树）。
两者同一份数据/同一套分组函数，不存在两份 nav 打架。

用法：python3 scripts/gen_nav.py   # 输出 mkdocs.zpreview.gen.yml
"""
from __future__ import annotations

import sys
import os
import codecs
import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "hooks"))


class _StaticLoader(yaml.SafeLoader):
    """Parse production YAML without importing renderer-only Python tags."""


def _python_name_as_text(loader, suffix, node):
    return f"python/name:{suffix}"


_StaticLoader.add_multi_constructor(
    "tag:yaml.org,2002:python/name:", _python_name_as_text
)


def _load_static_config(template, docs):
    """Load only the fields needed to generate nav.

    ``mkdocs.config.load_config`` validates the complete production config and
    imports the emoji extension.  That is both unnecessary here and extremely
    expensive with the full generated docs tree: the nav hooks only need the
    YAML nav plus the docs root.  Keeping this step data-only also makes the
    Zensical prebuild independent of a renderer's plugin/config machinery.
    """
    config = yaml.load(Path(template).read_text(encoding="utf-8"), Loader=_StaticLoader) or {}
    # The hook modules only inspect and mutate nav.  Do not make the static
    # prebuild attempt to import MkDocs' renderer/plugin configuration.
    config.pop("hooks", None)
    config["docs_dir"] = str(Path(docs).resolve())
    return config


class _NavConfig(dict):
    """Small adapter for hooks written against MkDocs' config object."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name, value):
        self[name] = value


import download_nav  # noqa: E402
import server_nav  # noqa: E402


def _iter_version_records(path):
    """Stream the versions array, retaining only fields needed for grouping."""
    decoder = json.JSONDecoder()
    utf8 = codecs.getincrementaldecoder("utf-8")()
    key = re.compile(rb'"versions"\s*:\s*\[')
    buffer = ""
    with Path(path).open("rb") as stream:
        prefix = bytearray()
        match = None
        while match is None:
            chunk = stream.read(64 * 1024)
            if not chunk:
                raise ValueError(f"Catalog versions array is missing: {path}")
            prefix.extend(chunk)
            match = key.search(prefix)
        buffer = utf8.decode(bytes(prefix[match.end():]), final=False)

        while True:
            while True:
                stripped = buffer.lstrip()
                if stripped:
                    buffer = stripped
                    break
                chunk = stream.read(64 * 1024)
                if not chunk:
                    raise ValueError(f"Catalog versions array is truncated: {path}")
                buffer += utf8.decode(chunk, final=False)
            if buffer.startswith("]"):
                return
            try:
                item, end = decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    raise ValueError(f"Catalog version record is truncated: {path}")
                buffer += utf8.decode(chunk, final=False)
                continue
            if not isinstance(item, dict):
                raise ValueError(f"Catalog version record is not an object: {path}")
            yield {"v": item.get("v"), "meta": item.get("meta") or {}}
            buffer = buffer[end:]
            while True:
                stripped = buffer.lstrip()
                if stripped:
                    buffer = stripped
                    break
                chunk = stream.read(64 * 1024)
                if not chunk:
                    raise ValueError(f"Catalog versions array is truncated: {path}")
                buffer += utf8.decode(chunk, final=False)
            if buffer.startswith(","):
                buffer = buffer[1:]
            elif not buffer.startswith("]"):
                raise ValueError(f"Catalog versions array has invalid separators: {path}")


def _catalog_versions(dev):
    """Read and hash only the version records needed to construct download nav."""
    catalog = Path(os.environ.get('MINECRAFT_CATALOG') or "")
    expected = None
    if catalog.is_dir() and (catalog / "manifest.json").is_file():
        manifest = json.loads((catalog / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get('schema_version') == 2:
            # Sharded snapshots have no per-platform file; stream the declared
            # version records through the bounded store instead.
            from minecraft.catalog.store import CatalogStore
            store = CatalogStore(catalog)
            return [{"v": row.get("v"), "meta": row.get("meta") or {}}
                    for row in store.iter_versions(dev)]
        entry = manifest.get("platforms", {}).get(dev)
        if not entry or entry.get("file") != f"{dev}.json":
            raise ValueError(f"Catalog platform is absent: {dev}")
        path = catalog / entry["file"]
        expected = (entry.get("bytes"), entry.get("sha256"))
    else:
        data = Path(os.environ.get('MINECRAFT_DATA') or ROOT / 'data')
        path = data / f"{dev}.json"
    if not path.is_file():
        return []
    if expected is not None:
        stat = path.stat()
        if stat.st_size != expected[0]:
            raise ValueError(f"Catalog file differs from sealed manifest: {dev}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected[1]:
            raise ValueError(f"Catalog file differs from sealed manifest: {dev}")
    return list(_iter_version_records(path))


def _ordered_major_names(dev, versions):
    """Avoid loading the full catalog transform graph during nav generation."""
    if dev == 'java':
        from minecraft.java_versions import display_major
        names = [display_major(version) for version in versions]
    else:
        from minecraft.model import major_for
        names = [major_for(dev, version.get('v')) for version in versions]
    seen = set()
    return [name for name in names if name and not (name in seen or seen.add(name))]


def _static_download_nav(config):
    """Inject download leaves using the sealed catalog without model.load()."""
    from minecraft.model import grouped_majors, group_slug, major_slug

    docs = Path(config['docs_dir'])
    platform_paths = dict(download_nav.PLATFORMS)
    for platform_path, dev in platform_paths.items():
        versions = _catalog_versions(dev)
        majors = _ordered_major_names(dev, versions)
        tree = []
        for group, group_list in grouped_majors(dev, majors).items():
            leaves = [
                {major: f"download/{dev}/{major_slug(major)}/index.md"}
                for major in group_list
                if (docs / f"download/{dev}/{major_slug(major)}/index.md").is_file()
            ]
            if not leaves:
                continue
            if len(leaves) == 1:
                tree.extend(leaves)
                continue
            index = f"download/{dev}/groups/{group_slug(group)}/index.md"
            if not (docs / index).is_file():
                tree.extend(leaves)
            else:
                tree.append({group: [index] + leaves})

        def extend(items):
            for item in items:
                if not isinstance(item, dict):
                    continue
                for title, value in item.items():
                    if isinstance(value, list):
                        if value and value[0] == platform_path:
                            value.extend(tree)
                        else:
                            extend(value)

        extend(config.get('nav', []))
    return config


def validate_nav_targets(nav, docs):
    """Reject missing local source targets before either renderer runs."""
    from urllib.parse import unquote, urlsplit
    docs = Path(docs).resolve()
    missing = []
    def visit(node):
        if isinstance(node, dict):
            for value in node.values():
                visit(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                visit(value)
        elif isinstance(node, str):
            url = urlsplit(node)
            if url.scheme or url.netloc or node.startswith(('/', '#')):
                return
            target = (docs / unquote(url.path)).resolve()
            if not target.is_relative_to(docs) or not target.is_file():
                missing.append(node)
    visit(nav)
    if missing:
        raise ValueError('Missing navigation documents: ' + ', '.join(sorted(set(missing))))


def build_nav():
    cfg = _NavConfig(_load_static_config(
        ROOT / "mkdocs.yml",
        os.environ.get('MINECRAFT_DOCS') or ROOT / 'build/docs',
    ))
    cfg = server_nav.on_config(cfg)
    cfg = _static_download_nav(cfg)
    validate_nav_targets(cfg.get("nav", []), cfg["docs_dir"])
    return cfg.get("nav", [])


def count(items):
    n = 0
    for item in items or []:
        if isinstance(item, dict):
            for value in item.values():
                if isinstance(value, list):
                    n += count(value)
                else:
                    n += 1
        else:
            n += 1
    return n


def splice(template: Path, nav, out: Path):
    text = template.read_text(encoding="utf-8")
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.rstrip() == "nav:")
    # nav 段到下一个顶格键（not_in_nav:）为止
    end = None
    for i in range(start + 1, len(lines)):
        if lines[i] and not lines[i].startswith((" ", "\t", "#")):
            end = i
            break
    if end is None:
        raise SystemExit("mkdocs.zpreview.yml 里 nav 段之后找不到顶格键")
    body = yaml.safe_dump(nav, allow_unicode=True, sort_keys=False, default_flow_style=False)
    body = "\n".join(("  " + ln) if ln.strip() else "" for ln in body.splitlines())
    header = ["# 由 scripts/gen_nav.py 生成，别手改；改 nav 请改 mkdocs.yml + hooks/",
              "# 本文件是线上 Zensical 构建的 nav（/gamelib/ 根，Zensical 不支持 hooks）"]
    new = lines[:start] + header + ["nav:"] + body.splitlines() + [""] + lines[end:]
    out.write_text("\n".join(new) + "\n", encoding="utf-8")


def main():
    nav = build_nav()
    out = ROOT / "mkdocs.zpreview.gen.yml"
    splice(ROOT / "mkdocs.zpreview.yml", nav, out)
    print(f"nav 条目：{count(nav)} → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
