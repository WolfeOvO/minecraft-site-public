"""生成入口：把冻结 JSON 渲染为 build/ 下的临时 Markdown。

用法（在项目根目录）：
    .venv/bin/python -m minecraft.build
"""

import shutil
import sys
from pathlib import Path

from .atomlib import build_atomlib, load as load_atomlib
from .config import DEVICES, DOCS, GAMES, PLATFORM_PATH
from .gamewiki import build_history
from .info import about_page, preread_page
from .model import load, load_catalog, loads, major_slug
from .mcdwei import build_mcdwei
from .pages import game_page, home_page, minecraft_downloads_page, platform_page
from .resources import build_resources
from .server import build_server

FAVICON_SRC = Path("/data/minecraft-sources/docs/public/favicon.svg")
STALE = ("java.md", "android.md", "ios.md", "windows.md", "stardew.md",   # 旧平铺路径
         "minecraft/java.md", "minecraft/android.md", "minecraft/ios.md",  # 平台页改目录索引后的残留
         "minecraft/windows.md", "stardew/android.md")


_WRITTEN: set = set()


def _write(rel, text):
    """内容没变就不落盘，保住 mtime —— 否则每轮重写 3400 个页面会让
    `mkdocs build --dirty` 认为全站都变了（实测 24 分钟 vs 6 秒）。"""
    from scripts.markdown_style import normalize_page
    text = normalize_page(text, rel)
    path = DOCS / rel
    _WRITTEN.add(path.resolve())
    data = text.encode("utf-8")
    if path.exists():
        try:
            if path.read_bytes() == data:
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def _prune_generated(platform=None):
    """删掉本轮没生成的旧页面（原先是 rmtree 整个 download/，那会让增量构建失效）。"""
    root = DOCS / "download"
    if platform is not None:
        if platform not in DEVICES:raise ValueError('Unknown download platform')
        root=root/platform
    if not root.exists():
        return 0
    removed = 0
    for path in root.rglob("*.md"):
        if path.resolve() not in _WRITTEN:
            path.unlink(missing_ok=True)
            removed += 1
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    return removed


def generate_platform(dev,catalog):
    import os
    from .catalog.store import CatalogStore,clear_read_cache
    from .catalog.route_aliases import alias_pages
    store=CatalogStore(os.environ['MINECRAFT_CATALOG'])
    if store.manifest['schema_version']==2:
        import sqlite3,tempfile
        from .catalog.page_stream import emit_indexes,emit_majors,emit_leaves,write_page
        from scripts.markdown_style import normalize_page
        DOCS.mkdir(parents=True,exist_ok=True)
        pages=0
        with tempfile.TemporaryDirectory(prefix='emitted-pages-',dir=DOCS.parent) as folder:
            db=sqlite3.connect(Path(folder)/'routes.sqlite')
            try:
                db.execute('PRAGMA cache_size=-1024');db.execute('PRAGMA temp_store=FILE')
                db.execute('CREATE TABLE emitted (route TEXT PRIMARY KEY) WITHOUT ROWID')
                for emitter in (emit_indexes,emit_majors,emit_leaves):
                    for receipt in emitter(dev,store,docs=DOCS):
                        route=receipt['route'];path=DOCS/route
                        text=path.read_text(encoding='utf-8')
                        normalized=normalize_page(text,route)
                        if normalized!=text:write_page(DOCS,route,normalized)
                        db.execute('INSERT INTO emitted VALUES (?)',(route,));pages+=1
                # The output inventory is on disk; neither page bodies nor an
                # unbounded Python path set outlive the current page.
                for parent,_,names in os.walk(DOCS/'download'/dev,topdown=False):
                    for name in names:
                        path=Path(parent)/name
                        if path.suffix!='.md':continue
                        route=path.relative_to(DOCS).as_posix()
                        if not db.execute('SELECT 1 FROM emitted WHERE route=?',(route,)).fetchone():
                            path.unlink()
                    if not any(Path(parent).iterdir()):Path(parent).rmdir()
            finally:db.close()
        count=store.summary(dev)['count']
        print(f'{dev}: {count} versions, {pages} streamed pages',flush=True)
        clear_read_cache()
        return count
    doc=store.platform(dev,detached=False)
    page,major_pages=platform_page(dev,doc,catalog)
    major_pages=alias_pages(dev,major_pages,loads('route-aliases.json'))
    _write(PLATFORM_PATH[dev],page)
    for rel,text in major_pages:_write(rel,text)
    count=len(doc.get('versions') or [])
    print(f"{dev}: {count} versions, {len(major_pages)} major pages",flush=True)
    _prune_generated(dev)
    clear_read_cache()
    return count


def main(platform=None,shared=False):
    from .config import ROOT
    if not DOCS.resolve().is_relative_to(ROOT/'build'):
        raise ValueError('Generated Markdown must stay in build/, not the authoring tree')
    DOCS.mkdir(parents=True, exist_ok=True)
    _WRITTEN.clear()
    for stale in STALE:
        (DOCS / stale).unlink(missing_ok=True)

    catalog = load_catalog()
    # Counts/display identities were frozen by compile_summary. Do not load
    # every platform merely to count it, then repeat the work for rendering.
    available=set(DEVICES)&set(catalog.get('devices') or {})
    if available!=set(DEVICES):
        raise ValueError('Compiled summary is missing platforms')

    if platform is not None:
        if platform not in DEVICES:raise ValueError('Unknown download platform')
        generate_platform(platform,catalog)
        return 0
    if not shared:
        for dev in DEVICES:generate_platform(dev,catalog)

    from .download_index import download_index_page
    _write("download/index.md", download_index_page(catalog))
    _write("index.md", home_page(catalog))
    for key in GAMES:_write(f"{key}/index.md", game_page(key,catalog))
    _write("minecraft/launchers/index.md", minecraft_downloads_page())
    from .mc_catalog import build_catalog_pages
    from .mc_repository import versions_home
    _write('minecraft/versions/index.md', versions_home(catalog))
    for rel,text in build_catalog_pages().items():_write(rel,text)

    _write("about.md", about_page(catalog))
    _write("preread.md", preread_page())

    # Offline snapshot only: public JSON strips WAF HTML to status/digest.
    for rel, text in build_mcdwei(loads("mcdwei.json")).items():
        _write(rel, text)

    for rel, text in build_resources().items():
        _write(rel, text)

    server_pages = build_server()
    # 核心下线时清掉旧目录（例如 Vanilla 已并入 Java 版版本库），否则 --clean 之后
    # 旧页面仍会被重新发布、还会留在 sitemap 里。
    live = {rel.split("/")[1] for rel in server_pages if rel.startswith("server/")}
    server_dir = DOCS / "server"
    if server_dir.exists():
        for child in server_dir.iterdir():
            if child.is_dir() and child.name not in live:
                shutil.rmtree(child, ignore_errors=True)
    for rel, text in server_pages.items():
        _write(rel, text)

    # AtomResource 的其它库（泰拉瑞亚 / 铁锈战争 / Java 运行库），数据 data/atomlib.json
    atom_pages = build_atomlib()
    for rel, text in atom_pages.items():
        _write(rel, text)

    # 非 MC 游戏的版本记录（官方 Wiki / 官方更新日志），data/game_history.json
    history_pages = build_history()
    for rel, text in history_pages.items():
        _write(rel, text)

    if FAVICON_SRC.exists():
        img = DOCS / "img"
        img.mkdir(exist_ok=True)
        (img / "favicon.svg").write_bytes(FAVICON_SRC.read_bytes())

    print("history pages: " + ", ".join(history_pages) + f" ({len(history_pages)})")
    print('generated shared documents',flush=True)
    server_doc = loads("server.json")
    print(f"server cores: {len(server_doc.get('cores') or {})}, "
          f"{sum(c.get('count') or 0 for c in (server_doc.get('cores') or {}).values())} versions")
    atom_doc = load_atomlib()
    libs = atom_doc.get("libraries") or {}
    print("atomlib: " + ", ".join(
        f"{k} {sum(len(g.get('files') or []) for g in (v.get('groups') or v.get('products') or []))}"
        for k, v in libs.items()) + f" -> {len(atom_pages)} pages")
    return 0


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    scope=parser.add_mutually_exclusive_group()
    scope.add_argument('--platform',choices=DEVICES)
    scope.add_argument('--shared',action='store_true')
    args=parser.parse_args()
    sys.exit(main(args.platform,args.shared))
