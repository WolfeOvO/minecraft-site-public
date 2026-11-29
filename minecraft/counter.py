"""下载计数：键算法 + 构建期只读取数。

计数由 services/dlcount/server.py（127.0.0.1:8898）维护，页面上的按钮
把 key 写在 `data-k` 上，前端点击时 +1。构建期直接只读 SQLite，把当前
数字烧进 HTML —— 首屏不需要请求接口，也不会闪 0。
"""

import hashlib
import os
import sqlite3

DB_PATH = os.environ.get(
    "MINECRAFT_COUNTS_DB",
    "/data/minecraft-site/services/dlcount/counts.db",
)

_cache = None


def key_for(url: str) -> str:
    """与前端/服务端一致：下载地址的 sha1 前 16 位。"""
    return hashlib.sha1((url or "").strip().encode("utf-8")).hexdigest()[:16]


def _load():
    global _cache
    if _cache is not None:
        return _cache
    _cache = {}
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
        try:
            for k, n in con.execute("SELECT k, n FROM counts"):
                _cache[k] = int(n)
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        _cache = {}          # 服务没起 / 库还没建：全部按 0 渲染
    return _cache


def count_for(url: str) -> int:
    return _load().get(key_for(url), 0)


def fmt(n: int) -> str:
    """每 3 位半角逗号，不缩略（用户要求：不使用万/千万等单位）。"""
    return f"{int(n):,}"

