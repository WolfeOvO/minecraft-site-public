"""构建期给自定义 CSS / JS 加内容哈希，绕开 Cloudflare 的长期缓存。

背景：CF 对未哈希的 .css 给 7 天 TTL、.js 给 4 小时，且本账号 token 无 purge 权限。
手写 index.v23.css 那种做法会越来越乱，改成在 on_post_build 里算 sha256 前 8 位，
另存为 <name>.<hash>.<ext> 并改写所有 HTML 引用（原文件保留，旧页面不会 404）。
"""

import hashlib
import re
from pathlib import Path

ASSET_DIRS = ("stylesheets", "javascripts")
HASHED = re.compile(r"\.[0-9a-f]{8}\.")


def on_post_build(config, **kwargs):
    site = Path(config["site_dir"])
    renames = {}
    for sub in ASSET_DIRS:
        folder = site / sub
        if not folder.is_dir():
            continue
        for asset in folder.iterdir():
            if not asset.is_file() or asset.suffix.lower() not in (".css", ".js"):
                continue
            if HASHED.search(asset.name):         # 已经哈希过，别叠加
                continue
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()[:8]
            target = asset.with_name(f"{asset.stem}.{digest}{asset.suffix}")
            if not target.exists():
                target.write_bytes(asset.read_bytes())
            renames[f"/{sub}/{asset.name}"] = f"/{sub}/{target.name}"
            renames[asset.name] = target.name

    if not renames:
        return

    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        updated = text
        for old, new in renames.items():
            updated = updated.replace(old, new)
        if updated != text:
            page.write_text(updated, encoding="utf-8")

    print(f"[hash-assets] {len(renames) // 2} files -> "
          + ", ".join(sorted({v.rsplit('/', 1)[-1] for v in renames.values()})))
