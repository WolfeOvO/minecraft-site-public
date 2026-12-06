#!/usr/bin/env python3
"""gamelib 下载计数服务（纯标准库，只监听 127.0.0.1）。

接口
  POST /api/dl/hit     {"k": "<key>", "u": "<url>", "p": "<page>"}  → {"k": "…", "n": 12}
  POST /api/dl/counts  {"keys": ["…", …]}                          → {"counts": {"…": 12}}
  GET  /api/dl/health                                              → {"ok": true, "keys": N, "hits": N}

键 = 下载地址的 sha1 前 16 位（构建期 gamelib/counter.py 用同一算法），
计数落同目录 counts.db（SQLite，WAL）；构建期只读同一份库把数字烧进按钮，
所以页面首屏不需要请求接口，点击时 +1 并回填服务端真实值。
"""

import json
import os
import re
import sqlite3
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("MINECRAFT_COUNTS_DB", os.path.join(HERE, "counts.db"))
HOST = os.environ.get("MINECRAFT_COUNTS_HOST", "127.0.0.1")
PORT = int(os.environ.get("MINECRAFT_COUNTS_PORT", "18898"))

KEY_RE = re.compile(r"^[0-9a-f]{6,40}$")
MAX_BODY = 512 * 1024
MAX_KEYS = 4000

SCHEMA = """
CREATE TABLE IF NOT EXISTS counts (
    k        TEXT PRIMARY KEY,
    n        INTEGER NOT NULL DEFAULT 0,
    url      TEXT NOT NULL DEFAULT '',
    page     TEXT NOT NULL DEFAULT '',
    first_at TEXT NOT NULL,
    last_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_counts_n ON counts(n DESC);
"""

_local = threading.local()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def conn():
    """每线程一个连接（sqlite3 连接不能跨线程共享）。"""
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=10)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA busy_timeout=10000")
        _local.conn = c
    return c


def drop_conn():
    """丢掉本线程缓存的连接。

    库文件被整份替换（部署、迁移、rsync 覆盖）后，老连接仍指向已删除的
    counts.db-wal / counts.db-shm，之后每次查询都报 "disk I/O error"，
    只有重开连接才能恢复 —— 2026-11-01 迁移到旧站点主机 后就是这样一直报错，
    页面上所有点击都没记上，直到重启服务。
    """
    c = getattr(_local, "conn", None)
    _local.conn = None
    if c is not None:
        try:
            c.close()
        except sqlite3.Error:
            pass


def retry_db(fn):
    """查询失败先重开连接再试一次；真的坏了才把错误抛给调用方。"""
    try:
        return fn()
    except sqlite3.Error:
        drop_conn()
        return fn()


def init_db():
    c = conn()
    c.executescript(SCHEMA)
    c.commit()


def hit(key, url="", page=""):
    ts = now()
    c = conn()
    c.execute(
        "INSERT INTO counts(k, n, url, page, first_at, last_at) VALUES(?, 1, ?, ?, ?, ?) "
        "ON CONFLICT(k) DO UPDATE SET n = n + 1, last_at = excluded.last_at, "
        "url = CASE WHEN excluded.url <> '' THEN excluded.url ELSE counts.url END, "
        "page = CASE WHEN excluded.page <> '' THEN excluded.page ELSE counts.page END",
        (key, url[:512], page[:256], ts, ts),
    )
    c.commit()
    row = c.execute("SELECT n FROM counts WHERE k = ?", (key,)).fetchone()
    return int(row[0]) if row else 0


def counts(keys):
    if not keys:
        return {}
    c = conn()
    out = {}
    chunk = 900                     # SQLite 变量上限 999，留点余量
    for i in range(0, len(keys), chunk):
        part = keys[i:i + chunk]
        marks = ",".join("?" * len(part))
        for k, n in c.execute(f"SELECT k, n FROM counts WHERE k IN ({marks})", part):
            out[k] = int(n)
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "minecraft-dlcount/1.0"
    protocol_version = "HTTP/1.1"

    # 不做访问日志刷屏（journal 里只留错误）
    def log_message(self, format, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > MAX_BODY:
            return None
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, OSError):
            return None

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        if self.path.split("?")[0] == "/api/dl/health":
            try:
                def probe():
                    c = conn()
                    keys = c.execute("SELECT COUNT(*) FROM counts").fetchone()[0]
                    total = c.execute("SELECT COALESCE(SUM(n), 0) FROM counts").fetchone()[0]
                    return int(keys), int(total)

                keys, total = retry_db(probe)
                return self._send(200, {"ok": True, "keys": keys, "hits": total})
            except sqlite3.Error as exc:
                return self._send(500, {"ok": False, "error": str(exc)})
        return self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path not in ("/api/dl/hit", "/api/dl/counts"):
            return self._send(404, {"ok": False, "error": "not found"})
        data = self._read_json()
        if not isinstance(data, dict):
            return self._send(400, {"ok": False, "error": "bad json"})

        try:
            if path == "/api/dl/hit":
                key = str(data.get("k") or "").strip().lower()
                if not KEY_RE.match(key):
                    return self._send(400, {"ok": False, "error": "bad key"})
                n = retry_db(lambda: hit(key, str(data.get("u") or ""),
                                         str(data.get("p") or "")))
                return self._send(200, {"ok": True, "k": key, "n": n})

            raw = data.get("keys")
            if not isinstance(raw, list):
                return self._send(400, {"ok": False, "error": "bad keys"})
            keys = sorted({str(k).strip().lower() for k in raw
                           if isinstance(k, str) and KEY_RE.match(str(k).strip().lower())})
            return self._send(200, {"ok": True,
                                    "counts": retry_db(lambda: counts(keys[:MAX_KEYS]))})
        except sqlite3.Error as exc:
            return self._send(500, {"ok": False, "error": str(exc)})


def main():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    init_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    httpd.daemon_threads = True
    print(f"minecraft-dlcount listening on http://{HOST}:{PORT} db={DB_PATH}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    sys.exit(main())
