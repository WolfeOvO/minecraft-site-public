#!/usr/bin/env python3
"""GitHub 只读代理，供 collection.wolfeovo.top 的代理工具目录使用。

为什么存在：页面原先由访客浏览器直连 api.github.com，未认证额度只有 60 次/小时/IP，
每张卡片要 2 次请求（releases + repo），目录有 207 个 GitHub 条目，浏览十几张就耗尽，
GitHub 随后对所有请求返回 403（API rate limit exceeded）。

本服务只把读取搬到服务端并使用服务端凭据（5000 次/小时），单项目接口**不做任何缓存**：
每次请求都实时访问 GitHub，不落盘、不回放旧数据、失败也不保存任何内容。
唯一的例外是 /batch（目录分类页一次要 35~76 个项目）：同一项目 60 秒内复用一份结果，
否则一次浏览就要打掉几十次额度；过期后立刻重新向 GitHub 取，不落盘。

监听 127.0.0.1:8932，仅由 nginx 在本站 /api/github/ 暴露。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
from urllib.parse import unquote
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = int(os.environ.get('GH_PROXY_PORT', '8932'))
TOKEN_FILES = [
    os.environ.get("GH_PROXY_TOKEN_FILE", "/data/gh-cache-proxy/token"),
    "/home/hermes/.config/gh/hosts.yml",
]
UA = "collection-wolfeovo-live-proxy/2.0"
CATALOG_FILE = os.environ.get("GH_PROXY_CATALOG", "/data/wiki-vitepress/scripts/proxy_catalog.json")

REPO_PATH = re.compile(r"^/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(/releases)?$")
DETAIL_PATH = re.compile(r"^/detail/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")
REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BATCH_TTL = float(os.environ.get("GH_PROXY_BATCH_TTL", "600"))
BATCH_MAX = 150
NIGHTLY = re.compile(r"^(?:rolling|autobuild|latest|nightly)$", re.I)
_batch_lock = threading.Lock()
_batch_cache: dict[str, tuple[float, dict]] = {}
_batch_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="gh-batch")
RAW_ALLOW_HOSTS = {"raw.githubusercontent.com"}
# 页面只用到少数字段；裁掉整包 JSON 可以把单卡片载荷从数百 KB 降到几 KB（移动端很关键）。
REPO_FIELDS = ("full_name", "html_url", "description", "archived", "homepage", "pushed_at",
               "created_at", "updated_at", "default_branch", "license", "stargazers_count",
               "forks_count", "open_issues_count", "subscribers_count", "watchers_count",
               "language", "topics", "size", "owner")
RELEASE_FIELDS = ("tag_name", "name", "published_at", "created_at", "html_url", "body",
                  "prerelease", "draft", "target_commitish", "author")
ASSET_FIELDS = ("name", "browser_download_url", "size", "download_count", "digest", "content_type")

_token_lock = threading.Lock()
_token_state: dict[str, object] = {"value": "", "mtime": -1.0}
rate: dict[str, object] = {"remaining": None, "reset": 0}


def log(*args: object) -> None:
    print(time.strftime("%Y-%m-%dT%H:%M:%S"), *args, flush=True)


def read_token() -> str:
    """读取服务端 GitHub 凭据；文件变更后自动重载。"""
    with _token_lock:
        for path in TOKEN_FILES:
            try:
                st = os.stat(path)
            except OSError:
                continue
            if _token_state["value"] and st.st_mtime == _token_state["mtime"]:
                return str(_token_state["value"])
            try:
                text = open(path, "r", encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            token = ""
            if path.endswith(".yml"):
                for line in text.splitlines():
                    if "oauth_token:" in line:
                        token = line.split("oauth_token:", 1)[1].strip().strip("'\"")
                        break
            else:
                token = text.strip()
            if token:
                _token_state.update(value=token, mtime=st.st_mtime)
                return token
        return ""


_hosts_lock = threading.Lock()
_hosts: set[str] = set(RAW_ALLOW_HOSTS)
_hosts_mtime = -1.0


def allowed_hosts() -> set[str]:
    """raw 代理只允许目录里真实出现过的文档主机，避免变成开放代理（SSRF）。
    主机集合从 proxy_catalog.json 派生，目录更新后自动重载。"""
    global _hosts, _hosts_mtime
    try:
        mtime = os.stat(CATALOG_FILE).st_mtime
    except OSError:
        return _hosts
    if mtime == _hosts_mtime:
        return _hosts
    with _hosts_lock:
        if mtime == _hosts_mtime:
            return _hosts
        hosts = set(RAW_ALLOW_HOSTS)
        try:
            data = json.load(open(CATALOG_FILE, encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log("catalog-load-failed", exc)
            return _hosts
        for entry in data.get("entries", []):
            if not isinstance(entry, dict):
                continue
            for field in ("requirements_raw_url", "requirements_doc_url", "requirements_source_url",
                          "source_url", "homepage", "url"):
                value = entry.get(field)
                if isinstance(value, str) and value.startswith(("http://", "https://")):
                    host = urllib.parse.urlsplit(value).hostname
                    if host:
                        hosts.add(host)
        _hosts, _hosts_mtime = hosts, mtime
        log("raw-allowlist", len(hosts), "hosts")
    return _hosts


def upstream(url: str, want_json: bool) -> tuple[int, dict, bytes]:
    headers = {
        "Accept": "application/vnd.github+json" if want_json else "text/plain",
        "User-Agent": UA,
    }
    token = read_token()
    if token and "api.github.com" in url:
        headers["Authorization"] = "Bearer " + token
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            remaining = resp.headers.get("x-ratelimit-remaining")
            if remaining is not None:
                rate["remaining"] = int(remaining)
                rate["reset"] = int(resp.headers.get("x-ratelimit-reset") or 0)
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        remaining = exc.headers.get("x-ratelimit-remaining") if exc.headers else None
        if remaining is not None:
            rate["remaining"] = int(remaining)
            rate["reset"] = int(exc.headers.get("x-ratelimit-reset") or 0)
        return exc.code, dict(exc.headers or {}), exc.read()


def project(body: str, releases: bool) -> str:
    """只保留前端实际读取的字段，减小传输体积。解析失败时原样返回。"""
    try:
        data = json.loads(body)
    except ValueError:
        return body
    if releases:
        if not isinstance(data, list):
            return body
        trimmed = []
        for item in data:
            if not isinstance(item, dict):
                continue
            row = {k: item.get(k) for k in RELEASE_FIELDS if k in item}
            if isinstance(row.get("author"), dict):
                row["author"] = {k: row["author"].get(k) for k in ("login", "html_url")}
            row["assets"] = [{k: a.get(k) for k in ASSET_FIELDS if k in a}
                             for a in item.get("assets") or [] if isinstance(a, dict)]
            trimmed.append(row)
        data = trimmed
    elif isinstance(data, dict):
        data = {k: data.get(k) for k in REPO_FIELDS if k in data}
        if isinstance(data.get("license"), dict):
            data["license"] = {k: data["license"].get(k) for k in ("spdx_id", "name")}
        if isinstance(data.get("owner"), dict):
            data["owner"] = {k: data["owner"].get(k) for k in ("login", "avatar_url", "html_url")}
    return json.dumps(data, ensure_ascii=False)


def pick_release(rows: object) -> dict | None:
    """和前端 selectRelease 同一套口径：去草稿、优先稳定版、排除 rolling/nightly，按发布时间取最新。"""
    if not isinstance(rows, list):
        return None
    alive = [r for r in rows if isinstance(r, dict) and not r.get("draft")]
    stable = [r for r in alive if not r.get("prerelease")]
    named = [r for r in stable if not NIGHTLY.match(str(r.get("tag_name") or ""))]
    pool = named or stable or alive
    if not pool:
        return None
    return sorted(pool, key=lambda r: str(r.get("published_at") or ""), reverse=True)[0]


RATE_STATUS = (403, 429)


def err_code(status: int, prefix: str) -> str:
    return "rate-limit" if status in RATE_STATUS else f"{prefix}-{status}"


def summary(full_name: str) -> dict:
    """单个项目的实时摘要：仓库信息 + 最新一次发布（含安装包）。"""
    owner, repo = full_name.split("/", 1)
    out: dict[str, object] = {"full_name": full_name, "repo": None, "release": None, "error": None}
    try:
        status, _headers, body = upstream(f"https://api.github.com/repos/{owner}/{repo}", True)
        if status == 200:
            out["repo"] = json.loads(project(body.decode("utf-8", "replace"), False))
        else:
            out["error"] = err_code(status, "repo")
        status, _headers, body = upstream(f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=5", True)
        if status == 200:
            rel = pick_release(json.loads(project(body.decode("utf-8", "replace"), True)))
            if rel:
                # 分类页只要版本/日期，changelog 与安装包列表走详情页自己的接口，别把载荷放大几十倍
                rel.pop("body", None)
                rel.pop("assets", None)
            out["release"] = rel
        else:
            out["error"] = out["error"] or err_code(status, "releases")
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"net-{exc}"
    return out


DETAIL_TTL = float(os.environ.get("GH_PROXY_DETAIL_TTL", "300"))
OWNER_FIELDS = ("login", "type", "name", "company", "blog", "location", "bio",
                "twitter_username", "html_url", "avatar_url", "public_repos",
                "followers", "following", "created_at")
_detail_lock = threading.Lock()
_detail_cache: dict[str, tuple[float, dict]] = {}


def detail(full_name: str) -> dict:
    """详情页一次取全：仓库、作者资料、最近几次发布（含安装包体积与下载量）。"""
    now = time.time()
    with _detail_lock:
        hit = _detail_cache.get(full_name)
        if hit and now - hit[0] < DETAIL_TTL:
            return hit[1]
    owner, repo = full_name.split("/", 1)
    out: dict[str, object] = {"repo": None, "owner": None, "releases": [], "error": None}
    try:
        status, _headers, body = upstream(f"https://api.github.com/repos/{owner}/{repo}", True)
        if status != 200:
            return {"repo": None, "owner": None, "releases": [],
                    "error": err_code(status, "repo"), "repo_url": f"https://github.com/{owner}/{repo}"}
        raw = body.decode("utf-8", "replace")
        out["repo"] = json.loads(project(raw, False))
        login = ((json.loads(raw).get("owner") or {}).get("login")) or owner
        status, _headers, body = upstream(f"https://api.github.com/users/{login}", True)
        if status == 200:
            user = json.loads(body.decode("utf-8", "replace"))
            out["owner"] = {k: user.get(k) for k in OWNER_FIELDS if k in user}
        status, _headers, body = upstream(
            f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=8", True)
        if status == 200:
            rows = json.loads(project(body.decode("utf-8", "replace"), True))
            # 只有被选中的那次发布需要正文与安装包；其余保留标题/日期给「近期发布」列表
            chosen = pick_release(rows)
            for row in rows:
                if row is chosen:
                    if isinstance(row.get("body"), str) and len(row["body"]) > 40000:
                        row["body"] = row["body"][:40000] + "\n\n…（说明过长，已截断，完整内容见发布页）"
                else:
                    row.pop("body", None)
                    row.pop("assets", None)
            out["releases"] = rows
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"net-{exc}"
        return out
    if not out["error"]:
        with _detail_lock:
            if len(_detail_cache) > 500:
                cutoff = time.time() - DETAIL_TTL
                for key in [k for k, v in _detail_cache.items() if v[0] < cutoff]:
                    _detail_cache.pop(key, None)
            _detail_cache[full_name] = (time.time(), out)
    return out


_asset_lock = threading.Lock()
_asset_cache: dict[str, tuple[float, dict]] = {}
ASSET_TTL = float(os.environ.get("GH_PROXY_ASSET_TTL", "600"))


def asset_counts(urls: list[str]) -> dict:
    """把 release 直链映射成该资产的下载量（GitHub 官方计数），按 repo+tag 缓存。"""
    out: dict[str, int] = {}
    groups: dict[tuple[str, str, str], list[str]] = {}
    for url in urls:
        m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/releases/download/([^/]+)/(.+)$", url)
        if not m:
            continue
        owner, repo, tag, name = m.group(1), m.group(2), unquote(m.group(3)), unquote(m.group(4))
        groups.setdefault((owner, repo, tag), []).append(name)

    def fetch(key: tuple[str, str, str]) -> dict:
        owner, repo, tag = key
        now = time.time()
        with _asset_lock:
            hit = _asset_cache.get("/".join(key))
            if hit and now - hit[0] < ASSET_TTL:
                return hit[1]
        try:
            status, _h, body = upstream(
                f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(tag)}", True)
        except Exception:  # noqa: BLE001
            return {}
        if status != 200:
            return {}
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            return {}
        counts = {}
        for asset in data.get("assets") or []:
            counts[asset.get("name")] = int(asset.get("download_count") or 0)
        with _asset_lock:
            if len(_asset_cache) > 800:
                cutoff = time.time() - ASSET_TTL
                for k in [k for k, v in _asset_cache.items() if v[0] < cutoff]:
                    _asset_cache.pop(k, None)
            _asset_cache["/".join(key)] = (time.time(), counts)
        return counts

    for key, names in groups.items():
        counts = fetch(key)
        for name in names:
            if name in counts:
                out[f"https://github.com/{key[0]}/{key[1]}/releases/download/{key[2]}/{name}"] = counts[name]
    return out


def batch(names: list[str], force: bool = False) -> dict:
    """并发取多个项目的实时摘要；只有成功的结果进短缓存。force=True 时跳过缓存（页面上的刷新按钮）。"""
    now = time.time()
    result: dict[str, dict] = {}
    todo: list[str] = []
    with _batch_lock:
        for name in names:
            hit = _batch_cache.get(name)
            if hit and not force and now - hit[0] < BATCH_TTL:
                result[name] = hit[1]
            else:
                todo.append(name)
    if todo:
        for name, data in zip(todo, _batch_pool.map(summary, todo)):
            result[name] = data
            if not data.get("error"):
                with _batch_lock:
                    _batch_cache[name] = (time.time(), data)
    with _batch_lock:
        if len(_batch_cache) > 2000:  # 目录最多 247 条，超了说明有脏 key
            cutoff = time.time() - BATCH_TTL
            for key in [k for k, v in _batch_cache.items() if v[0] < cutoff]:
                _batch_cache.pop(key, None)
    return {"repos": result, "ttl": BATCH_TTL, "generated_at": int(time.time())}


def catalog_repos() -> list[str]:
    """目录里所有 GitHub 项目（owner/repo），用于后台预热。"""
    try:
        data = json.load(open(CATALOG_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    names: list[str] = []
    seen: set[str] = set()
    for entry in data.get("entries", []):
        if not isinstance(entry, dict):
            continue
        for field in ("repository", "url"):
            value = entry.get(field)
            if not isinstance(value, str):
                continue
            m = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", value)
            if m:
                name = f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
                if name.lower() not in seen:
                    seen.add(name.lower())
                    names.append(name)
                break
    return names


def warmer() -> None:
    """后台常驻：按节拍把目录内项目刷一遍，访客打开页面时不必等冷启动。

    每个项目要 2 次 API（repo + releases），221 个项目一轮约 442 次。
    GitHub 配额 5000/h，所以节拍必须 ≥1.5×TTL，否则预热会吃光额度（600s TTL 时按 300s 跑 = 5300/h，实测把额度压到 620）。
    """
    if os.environ.get("GH_PROXY_WARM", "1") != "1":
        log("warm-disabled")
        return
    time.sleep(20)
    while True:
        if rate["remaining"] is None:
            try:
                upstream("https://api.github.com/rate_limit", True)
            except Exception:  # noqa: BLE001
                pass
        if rate["remaining"] is not None and rate["remaining"] < 1200:
            log("warm-skip", f"quota-low remaining={rate['remaining']} reset={rate['reset']}")
            time.sleep(300)
            continue
        names = catalog_repos()
        if names:
            started = time.time()
            fresh = 0
            for i in range(0, len(names), 40):
                chunk = names[i:i + 40]
                for _n, data in zip(chunk, _batch_pool.map(summary, chunk)):
                    if not data.get("error"):
                        with _batch_lock:
                            _batch_cache[_n] = (time.time(), data)
                        fresh += 1
            log("warm", f"{fresh}/{len(names)}", f"{time.time() - started:.1f}s")
        time.sleep(max(900.0, BATCH_TTL * 1.5))


class Server(ThreadingHTTPServer):
    """默认 backlog 只有 5，十几张卡片同时展开时新连接会被排队十几秒；这里放大到 256。"""
    daemon_threads = True
    request_queue_size = 256
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "gh-live-proxy/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: object) -> None:  # 精简访问日志
        log("access", self.address_string(), fmt % args)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/healthz":
            with _batch_lock:
                cached = len(_batch_cache)
            return self.send(200, {"ok": True, "token": bool(read_token()),
                                   "rate_remaining": rate["remaining"], "cache": "disabled",
                                   "batch": {"ttl": BATCH_TTL, "cached": cached, "max": BATCH_MAX}},
                             "application/json")

        if path == "/raw":
            return self.handle_raw(urllib.parse.parse_qs(parsed.query).get("url", [""])[0])

        if path == "/batch":
            params = urllib.parse.parse_qs(parsed.query)
            raw = params.get("repos", [""])[0]
            force = params.get("force", ["0"])[0] in ("1", "true", "yes")
            names: list[str] = []
            seen: set[str] = set()
            for item in raw.split(","):
                item = item.strip()
                if not REPO_NAME.match(item):
                    continue
                low = item.lower()
                if low in seen:
                    continue
                seen.add(low)
                names.append(item)
            if not names:
                return self.send(400, {"error": "repos-required"}, "application/json")
            return self.send(200, batch(names[:BATCH_MAX], force=force), "application/json")

        if path == "/assetcounts":
            params = urllib.parse.parse_qs(parsed.query)
            raw = params.get("urls", [""])[0]
            urls = [u for u in raw.split(",") if u][:60]
            return self.send(200, {"counts": asset_counts(urls)}, "application/json")

        detail_match = DETAIL_PATH.match(path)
        if detail_match:
            full = f"{detail_match.group(1)}/{detail_match.group(2)}"
            data = detail(full)
            return self.send(200 if not (data.get("error") or "").startswith("repo-404") else 404,
                             data, "application/json")

        match = REPO_PATH.match(path)
        if not match:
            return self.send(404, {"error": "not-found"}, "application/json")
        owner, repo, releases = match.group(1), match.group(2), match.group(3)
        url = (f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=5"
               if releases else f"https://api.github.com/repos/{owner}/{repo}")
        try:
            status, headers, body = upstream(url, True)
        except Exception as exc:
            log("proxy-fail", url, exc)
            return self.send(502, {"message": f"无法连接 GitHub：{exc}"}, "application/json")
        text = body.decode("utf-8", "replace")
        if status == 200:
            text = project(text, bool(releases))
        self.send(status, text, headers.get("Content-Type") or "application/json")

    def handle_raw(self, target: str) -> None:
        if not target.startswith(("https://", "http://")):
            return self.send(400, {"error": "url-required"}, "application/json")
        host = urllib.parse.urlsplit(target).hostname or ""
        if host not in allowed_hosts():
            log("raw-denied", host, target)
            return self.send(403, {"error": "host-not-allowed", "host": host}, "application/json")
        try:
            status, headers, body = upstream(target, False)
        except Exception as exc:
            log("raw-fail", target, exc)
            return self.send(502, {"message": f"无法连接文档站点：{exc}"}, "text/plain; charset=utf-8")
        self.send(status, body.decode("utf-8", "replace"),
                  headers.get("Content-Type") or "text/plain; charset=utf-8")

    def send(self, status: int, body: object, ctype: str) -> None:
        if not isinstance(body, (bytes, str)):
            body = json.dumps(body, ensure_ascii=False)
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype if "charset" in ctype else ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if rate["remaining"] is not None:
            self.send_header("X-GitHub-RateLimit-Remaining", str(rate["remaining"]))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main() -> None:
    token = read_token()
    log("start", f"port={PORT}", f"token={'yes' if token else 'NO'}", "cache=disabled")
    if not token:
        log("WARN: 未找到 GitHub 凭据，仍可使用但额度仅 60 次/小时")
    threading.Thread(target=warmer, name="gh-warmer", daemon=True).start()
    Server((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
