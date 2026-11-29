#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minecraft version library — multi-source sync.

Sources: Mojang Piston, MineBBS MCDL, MCAPKS, MCAPPX, Spectrollay.
Writes data/<device>.json + data/catalog.json. Raw responses cached under cache/.
"""
import argparse
import gzip
import json
import os
import re
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse, quote, unquote

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_repair_java import collect, save_snapshot
import mcappx_edu  # noqa: E402  MCAPPX 教育版页面解析（标准库 html.parser）
from source_mcapks_web import load_page as load_mcapks_page, WEB_USER_AGENT as MCAPKS_WEB_UA

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "cache"
DATA = BASE / "data"
LOG = BASE / "logs" / "sync.log"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})

CACHE.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
LOG.parent.mkdir(parents=True, exist_ok=True)

ALL_SOURCES = ["mojang", "bmclapi", "fastmirror", "mcdl", "mcdwei", "mcapks", "mcappx", "mcappx_edu", "spectro", "mcarc",
               "xiaobu", "ganquan", "mcpelife", "nullatom", "mcarc_static", "stardew",
               "iaarchive", "gdklinks", "ipaarchive"]

DEVICES = {
    "java": "Minecraft Java 版",
    "android": "Minecraft 基岩版 · Android",
    "ios": "Minecraft 基岩版 · iOS",
    "windows": "Minecraft 基岩版 · Windows",
    "edu_uwp": "Minecraft 教育版 · UWP",
    "edu_win32": "Minecraft 教育版 · Win32",
    "stardew": "星露谷物语 · Android",
}

PAN_PROVIDERS = {
    "pan.quark.cn": "夸克网盘",
    "pan.baidu.com": "百度网盘",
    "www.123pan.com": "123云盘",
    "123pan.com": "123云盘",
    "123684.com": "123云盘",
    "drive.uc.cn": "UC 网盘",
    "pan.xunlei.com": "迅雷网盘",
    "pan.huang1111.cn": "Huang1111 Drive",
    "cloud.nyan.run": "猫盘",
    "nyan.run": "猫盘",
    "cloud.189.cn": "天翼云盘",
    "caiyun.139.com": "移动云盘",
    "www.aliyundrive.com": "阿里云盘",
    "pan.aliyundrive.com": "阿里云盘",
    "mypikpak.com": "PikPak",
    "1drv.ms": "OneDrive",
    "onedrive.live.com": "OneDrive",
}
DIRECT_EXTS = (".apk", ".apks", ".zip", ".jar", ".exe", ".msixvc", ".appx",
               ".appxbundle", ".msix", ".ipa", ".tar.gz", ".7z", ".rar")


def log(msg):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def http_json(url, cache_key=None, max_age=0, method="GET", data=None,
              headers=None, timeout=45, retries=3):
    """GET/POST JSON with optional disk cache. cache_key is relative to cache/."""
    if cache_key:
        p = CACHE / cache_key
        if p.exists() and max_age > 0 and (time.time() - p.stat().st_mtime) < max_age:
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    last = None
    for attempt in range(retries):
        try:
            r = S.request(method, url, data=data, headers=headers, timeout=timeout)
            r.raise_for_status()
            try:
                j = r.json()
            except ValueError:
                # 上游偶尔在字符串里塞裸控制字符（mcdwei 的 mcpc list 就是这样），
                # 严格解析会整源失败，退回宽松模式。
                j = json.loads(r.text, strict=False)
            if cache_key:
                p = CACHE / cache_key
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
                tmp.replace(p)
            return j
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def curl_html(url, timeout=40, compressed=False):
    """Fetch HTML via system curl: mcappx.com rejects Python TLS fingerprints with a CF challenge."""
    import subprocess
    try:
        cmd = ["curl", "-sL", "-A", UA, "--max-time", str(timeout)]
        if compressed:
            cmd.append("--compressed")
        cmd.append(url)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 10)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def strip_jsonc(s):
    out = []
    i, n = 0, len(s)
    instr = False
    while i < n:
        c = s[i]
        if instr:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
                continue
            if c == '"':
                instr = False
            i += 1
            continue
        if c == '"':
            instr = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "*":
            i += 2
            while i + 1 < n and not (s[i] == "*" and s[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def norm_ver(v):
    """版本号归一：1.26.52.3 → 26.52.3；1.21.51.02 → 1.21.51.2（去数字段前导零）。

    前导零必须去掉，否则同一构建会因来源写法不同（1.16.100.04 / 1.16.100.4、
    26.42.01 / 26.42.1）各成一条，mcdwei 的链接只挂在其中一条上。
    """
    v = str(v).strip()
    parts = v.split(".")
    if len(parts) >= 2 and parts[0] == "1" and parts[1].isdigit() and int(parts[1]) >= 22:
        parts = parts[1:]
    return ".".join(str(int(p)) if p.isdigit() and len(p) > 1 else p for p in parts)


def game_ver(v):
    """1.21.12020.0 -> 1.21.120.20 (MCDL Windows package id)."""
    m = re.match(r"^1\.(\d+)\.(\d{3,})\.\d+$", str(v).strip())
    if m:
        return f"1.{m.group(1)}.{int(m.group(2)) // 100}.{int(m.group(2)) % 100}"
    return norm_ver(v)


def major_of(v):
    v = str(v)
    if re.match(r"^(?:[abc]\d|rd-|inf-|pre-?classic)", v, re.I):
        return "远古版本"
    ms = re.match(r"^(\d{2})w\d{2}[a-z]$", v, re.I)
    if ms:
        return f"快照 · 20{ms.group(1)}"
    m = re.match(r"^(\d+)\.(\d+)", v)
    if not m:
        return "其他"
    # 基岩版 26.x 起改成两段编号（26.0 / 26.10 / 26.70…），整代合成一个「26.x」大版本
    if m.group(1) == "26":
        return "26.x"
    return f"{m.group(1)}.{m.group(2)}"


def major_for(dev, v):
    """星露谷只有 1.x 一代（老版本 1.00–1.33 编号混乱），整代并成一页。"""
    return "1.x" if dev == "stardew" else major_of(v)


def sort_key(v):
    parts = re.findall(r"\d+", str(v))
    return [int(x) for x in parts[:5]] + [0] * (5 - len(parts[:5]))


def classify_url(url):
    host = (urlparse(url).hostname or "").lower()
    path = (urlparse(url).path or "").lower()
    provider = PAN_PROVIDERS.get(host)
    if not provider:
        if host.endswith("123pan.cn") or host.endswith("123pan.com") or \
           host.endswith("123912.com") or host.endswith("123684.com") or host.endswith("123pan.cc"):
            provider = "123云盘"
        elif host.endswith("sharepoint.cn"):
            provider = "OneDrive 世纪互联"
        elif host.endswith("sharepoint.com") or host.endswith("1drv.ms"):
            provider = "OneDrive"
        elif host == "www.guangyapan.com":
            provider = "光鸭网盘"
        elif host.endswith("xboxlive.cn") or host.endswith("xboxlive.com"):
            provider = "Xbox CDN"
        elif "openlist" in host or "endyun" in host:
            provider = "直链"
        elif host:
            provider = host
        else:
            provider = "下载"
    kind = "direct" if path.endswith(DIRECT_EXTS) else "share"
    return provider, kind


def fix_url(url):
    """上游 URL 的小毛病统一修：hhttps:// / htp:// / 前后空格 / //host 省略协议。
    返回 '' 表示这不是一个可点击链接（例如 MCDownload 的 Xbox UpdateID 只是裸 GUID）。"""
    u = str(url or "").strip()
    if not u:
        return ""
    u = re.sub(r"^(?:h+ttps?|htp)://", lambda m: "https://" if "s" in m.group(0).lower() else "http://", u, flags=re.I)
    if u.startswith("//"):
        u = "https:" + u
    if not re.match(r"^https?://", u, re.I):
        return ""
    return u


def offer(source, provider, url, **kw):
    url = fix_url(url)
    if not url:
        return None
    o = {
        "source": source,
        "provider": provider,
        "kind": kw.pop("kind", "share"),
        "url": url,
        "arch": kw.pop("arch", ""),
        "size": kw.pop("size", None),
        "checksum_type": kw.pop("checksum_type", ""),
        "checksum": kw.pop("checksum", ""),
        "scope": kw.pop("scope", "file"),
        "note": kw.pop("note", ""),
        "password": kw.pop("password", ""),
    }
    o.update(kw)
    return o


def add_offer(ver, o):
    if not o:
        return
    key = (o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
    seen = ver.setdefault("_seen", set())
    if key in seen:
        return
    seen.add(key)
    ver["offers"].append(o)


def merge_version(store, device, version, channel, released, source, notes="", meta=None):
    # 小布等来源会把缺日期写成「未知」，这种值不能当日期存（页面上会变成
    # 「未知（来源：小布）」），统一归一成空，交给页面按「未标注」处理。
    released = (released or "").strip()
    if released in ("未知", "未知日期", "-", "—", "N/A", "n/a"):
        released = ""
    key = version
    if key not in store:
        store[key] = {
            "v": version,
            "device": device,
            "channel": channel,
            "channels": [channel],
            "released": released or "",
            "notes": notes or "",
            # fsrc = 字段级来源：记录「更新时间 / 版本说明」到底由哪个源写入，
            # 页面据此在文件信息里标注来源（用户 2026-10-27 要求标清楚抓取来源）。
            "fsrc": {"released": source} if released else {},
            "meta": meta or {},
            "sources": [],
            "offers": [],
            "_seen": set(),
        }
    v = store[key]
    prio = {"release": 6, "beta": 5, "preview": 4, "snapshot": 3, "old": 2, "directory": 1}
    if prio.get(channel, 0) > prio.get(v["channel"], 0):
        v["channel"] = channel
    if channel not in v["channels"]:
        v["channels"].append(channel)
    if released and (not v["released"] or released > v["released"]):
        v["released"] = released
        v.setdefault("fsrc", {})["released"] = source
    if not v["notes"] and notes:
        v["notes"] = notes
        v.setdefault("fsrc", {})["notes"] = source
    if source not in v["sources"]:
        v["sources"].append(source)
    if meta:
        v["meta"].setdefault(source, dict(meta))
    return v


# ---------------------------------------------------------------- Mojang
def sync_mojang():
    log("mojang: manifest")
    snapshot = collect(CACHE, max_requests=1000)
    save_snapshot(snapshot, CACHE / "mojang-snapshot")
    versions = snapshot["manifest"]["versions"]
    log(f"mojang: {len(versions)} versions, fetching per-version JSON (cached)")

    def fetch(item):
        # collect 已对原始响应 bytes 验 manifest SHA1；不走重序列化的 TTL cache。
        return item, json.loads(snapshot["details"][item["id"]])

    store = {}
    ch_map = {"release": "release", "snapshot": "snapshot",
              "old_beta": "old", "old_alpha": "old"}
    ch_name = {"release": "正式版", "snapshot": "快照", "old_beta": "旧版 Beta", "old_alpha": "旧版 Alpha"}
    done = 0
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(fetch, it) for it in versions]
        for fut in as_completed(futs):
            item, detail = fut.result()
            done += 1
            if done % 200 == 0:
                log(f"mojang: {done}/{len(versions)}")
            ch = ch_map.get(item["type"], "release")
            v = merge_version(store, "java", item["id"], ch,
                              (item.get("releaseTime") or "")[:10], "mojang",
                              notes="",
                              meta={**item, "manifest": item["url"]})
            if "_error" in detail:
                v["meta"]["mojang_error"] = detail["_error"][:200]
                continue
            dl = detail.get("downloads") or {}
            for art in ("client", "server", "windows_server"):
                d = dl.get(art)
                if not d or not d.get("url"):
                    continue
                label = {"client": "客户端 JAR", "server": "服务端 JAR",
                         "windows_server": "旧版 Windows 服务端 EXE"}[art]
                add_offer(v, offer("mojang", "Mojang 官方 · " + label, d["url"], kind="direct",
                                   size=d.get("size"), checksum_type="sha1",
                                   checksum=d.get("sha1", ""), scope="file",
                                   note="官方 " + ch_name.get(item["type"], item["type"]),
                                   artifact=art))
                if art == "windows_server":
                    continue  # BMCLAPI 已知契约只有 client/server，不推造 EXE 镜像。
                mirror = f"https://bmclapi2.bangbang93.com/version/{quote(item['id'])}/{art}"
                add_offer(v, offer("bmclapi", "BMCLAPI 镜像 · " + label, mirror, kind="direct",
                                   size=d.get("size"), checksum_type="sha1",
                                   checksum=d.get("sha1", ""), scope="file",
                                   note="BMCLAPI 镜像（国内加速）", artifact=art))
    log(f"mojang: {len(store)} versions")
    return "java", store


# ---------------------------------------------------------- FastMirror 无极镜像
FASTMIRROR_API = "https://download.fastmirror.net/api/v3"


def fm_vanilla_list():
    j = http_json(FASTMIRROR_API + "/Vanilla", cache_key="fastmirror/vanilla.json",
                  max_age=24 * 3600)
    return set(((j.get("data") or {}).get("mc_versions") or []))


FM_PACE = 0.9          # 全局节流：≈66 req/min，低于上游 200 req/2.5min 的配额
_fm_next = [0.0]
_fm_lock = threading.Lock()


def fm_pace():
    with _fm_lock:
        now = time.time()
        if _fm_next[0] > now:
            time.sleep(_fm_next[0] - now)
            now = _fm_next[0]
        _fm_next[0] = now + FM_PACE


def fm_detail(ver, attempts=5):
    """单版本构建详情（sha1 + 直链），带 30 天缓存与配额退避。

    上游超限时返回 HTTP 403 + `err::permission::request_limit`（不是 429），
    必须显式识别并等窗口重置，否则会把整批版本当成「没有构建」。
    """
    key = "fastmirror/" + re.sub(r"[^0-9A-Za-z._-]", "_", str(ver)) + ".json"
    p = CACHE / key
    if p.exists() and (time.time() - p.stat().st_mtime) < 30 * 86400:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    url = f"{FASTMIRROR_API}/Vanilla/{quote(str(ver))}/release"
    for attempt in range(attempts):
        fm_pace()
        try:
            r = S.get(url, timeout=30)
        except Exception:  # noqa: BLE001
            time.sleep(3 + 2 * attempt)
            continue
        body = r.text or ""
        if r.status_code in (403, 429) or "request_limit" in body:
            log(f"fastmirror: quota hit ({r.status_code}), cooling down 60s")
            time.sleep(60)
            continue
        if r.status_code >= 400:
            time.sleep(2 + attempt)
            continue
        try:
            j = r.json()
        except Exception:  # noqa: BLE001
            time.sleep(2)
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        return j
    return None


FM_CDN_PACE = 0.4        # CDN HEAD 全局节流：≈150 req/min（burst 会 403）
_fm_cdn_next = [0.0]
_fm_cdn_lock = threading.Lock()
FM_VERIFIED = CACHE / "fastmirror" / "verified.json"


def fm_cdn_pace():
    with _fm_cdn_lock:
        now = time.time()
        if _fm_cdn_next[0] > now:
            time.sleep(_fm_cdn_next[0] - now)
            now = _fm_cdn_next[0]
        _fm_cdn_next[0] = now + FM_CDN_PACE


def load_fm_verified():
    if FM_VERIFIED.exists():
        try:
            return json.loads(FM_VERIFIED.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_fm_verified(d):
    FM_VERIFIED.parent.mkdir(parents=True, exist_ok=True)
    tmp = FM_VERIFIED.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(FM_VERIFIED)


def fm_head(ver, kinds=("release", "snapshot"), attempts=2):
    """只有两条路径均明确 404 才 missing；其它失败均保留未验证语义。"""
    observations = []
    states = []
    for kind in kinds:
        result = _fm_head_kind(ver, kind, attempts)
        observations.extend(result.get("observations", []))
        if result["state"] == "verified":
            return result
        states.append(result["state"])
    state = ("missing" if states and all(x == "missing" for x in states)
             else "limited" if "limited" in states else "unverified")
    return {"state": state, "observations": observations}


def _fm_head_kind(ver, kind, attempts=2):
    import subprocess
    url = f"https://download.fastmirror.net/download/Vanilla/{quote(str(ver))}/{kind}"
    observations = []
    limited = False
    for a in range(attempts + 3):
        fm_cdn_pace()
        try:
            run = subprocess.run(["curl", "-sI", "-A", UA, "-m", "25", url],
                                 capture_output=True, text=True, timeout=40)
            # 忽略代理 CONNECT 头，仅按最后一个真实响应头解析。
            blocks = re.split(r"\r?\n\r?\n", run.stdout)
            blocks = [b for b in blocks if b.startswith("HTTP/")]
            lines = blocks[-1].splitlines() if blocks else []
            status = int(lines[0].split()[1]) if lines else 0
            if lines and "connection established" in lines[0].lower():
                status = 0
            if run.returncode:
                status = 0
            observations.append({"url": url, "status": status,
                                 "curl_exit": run.returncode})
        except Exception as e:
            observations.append({"url": url, "error": str(e)[:200]})
            time.sleep(1 + a)
            continue
        if status == 404:
            return {"state": "missing", "observations": observations}
        if status in (403, 429):
            limited = True
            time.sleep(25)
            continue
        if status == 200:
            headers = {line.split(":", 1)[0].lower(): line.split(":", 1)[1].strip()
                       for line in lines[1:] if ":" in line}
            try:
                size = int(headers.get("content-length", "0"))
            except ValueError:
                size = 0
            if size > 0:
                match = re.search(r"filename=([^;]+)", headers.get("content-disposition", ""))
                name = match.group(1).strip().strip('"') if match else ""
                return {"state": "verified", "hit": (url, size, name),
                        "observations": observations}
        time.sleep(1 + a)
    return {"state": "limited" if limited else "unverified",
            "observations": observations}


def attach_fastmirror(java_store, workers=2):
    """无极镜像（FastMirror）Vanilla 服务端 JAR 国内镜像。

    收录判定（fail-closed）：对每个版本 HEAD 确定性地址
    `https://download.fastmirror.net/download/Vanilla/<v>/release`，要求
    HTTP 200 且 `content-length` 与 Mojang manifest 里 `server.size` 完全相等
    （字节数一致）；不一致或取不到就整条丢弃。

    为什么不用详情 API 的 sha1：`download.fastmirror.net/api/v3` 有硬配额
    （200 req / 窗口，超限回 403 `err::permission::request_limit`），全量 604 个
    版本跑不完；HEAD 走 CDN 不占配额，10 并发 604 条约 3 分钟。sha1 一致性另行
    抽样验证（26.3 / 26.2 / 1.21.11 实测与官方逐字节相同），因此这里只承诺
    「大小与官方一致」，不写 checksum。
    """
    avail = fm_vanilla_list()
    if not avail:
        raise RuntimeError("empty vanilla list")
    targets = []
    for v in java_store.values():
        srv = next((o for o in v["offers"]
                    if o["source"] == "mojang" and o.get("artifact") == "server"), None)
        if srv is not None and v["v"] in avail:
            targets.append((v, srv))
    log(f"fastmirror: {len(targets)} candidate versions (upstream list {len(avail)})")
    done = 0
    mismatch = []
    missed = []
    unverified = []
    limited = []

    verified = load_fm_verified()
    now = time.time()

    def one(pair):
        v, srv = pair
        c = verified.get(v["v"])
        if c and c.get("size") and (now - c.get("ts", 0)) < 7 * 86400:
            return v, srv, {"state": "verified",
                            "hit": (c["url"], c["size"], c.get("name", ""))}
        kinds = ("release", "snapshot") if v.get("channel") == "release" else ("snapshot", "release")
        hit = fm_head(v["v"], kinds)
        hit = hit or {"state": "unverified", "observations": []}
        if hit["state"] == "verified":
            url, size, name = hit["hit"]
            verified[v["v"]] = {"url": url, "size": size, "name": name, "ts": now}
        return v, srv, hit

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for v, srv, hit in ex.map(one, targets):
            done += 1
            if done % 50 == 0:
                log(f"fastmirror: {done}/{len(targets)}")
                save_fm_verified(verified)   # 断点续跑：中途被打断也不丢已验结果
            if hit["state"] != "verified":
                bucket = (missed if hit["state"] == "missing" else
                          limited if hit["state"] == "limited" else unverified)
                bucket.append(v["v"])
                continue
            url, size, _name = hit["hit"]
            want = srv.get("size") or 0
            if not size or not want or size != want:
                mismatch.append(f"{v['v']}({size}!={want})")
                continue
            add_offer(v, offer("fastmirror", "FastMirror 无极镜像 · 服务端 JAR",
                               url, kind="direct", size=size,
                               scope="file", note="无极镜像（国内加速，与官方字节大小一致）",
                               artifact="server"))
    save_fm_verified(verified)
    if mismatch:
        log(f"fastmirror: size mismatch {len(mismatch)} {mismatch[:6]}")
    if missed:
        log(f"fastmirror: missing {len(missed)}（release/snapshot 都明确 404）")
    if limited:
        log(f"fastmirror: limited {len(limited)}，限流/拒绝，未验证而非缺构建")
    if unverified:
        log(f"fastmirror: unverified {len(unverified)}，网络/响应未确认，不判 404")
    n = sum(1 for v in java_store.values()
            if any(o["source"] == "fastmirror" for o in v["offers"]))
    log(f"fastmirror: {n} versions mirrored")
    return n


# ---------------------------------------------------------------- MCDL
MCDL_CACHE = CACHE / "mcdl_redirects.json"


def load_mcdl_cache():
    if MCDL_CACHE.exists():
        try:
            return json.loads(MCDL_CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_mcdl_cache(d):
    tmp = MCDL_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(MCDL_CACHE)


def resolve_mcdl(link, cache, lock, ttl=12 * 3600):
    """Resolve the redirect endpoint to the real pan URL (GET, no follow).

    Facts verified live:
      * Without `Referer: https://mc.minebbs.com/` the endpoint 302s to the homepage.
      * HEAD is useless here: it often answers 200 with no Location while GET 302s.
      * Bursts get soft-throttled: it bounces to the homepage for a few seconds.

    So we pace every request, and on a homepage bounce we retry with backoff before
    recording the link as dead. Dead marks expire after 12h (a link that looks dead
    during a throttle burst is usually fine moments later).
    """
    with lock:
        val = cache.get(link)
        if isinstance(val, str):
            if val.startswith("dead:"):
                try:
                    if time.time() - float(val[5:]) < ttl:
                        return ""
                except ValueError:
                    pass
            elif val:
                return val
    url = "https:" + link if link.startswith("//") else link
    final = ""
    for attempt in range(3):
        time.sleep(0.9)                      # never burst: soft throttle 302s to home
        try:
            r = S.get(url, headers={"Referer": "https://mc.minebbs.com/"},
                      allow_redirects=False, timeout=25)
            loc = r.headers.get("Location", "")
            if loc and "mc.minebbs.com" not in loc:
                final = loc
                break
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            time.sleep(6 * (attempt + 1))    # homepage bounce: let the throttle expire
        except Exception:
            time.sleep(2 * (attempt + 1))
    with lock:
        cache[link] = final if final else "dead:" + str(int(time.time()))
    return final



def mcdl_post(item):
    """MineBBS 原帖地址：用资源 id 拼（实测 200）。newsLinks 常指向 minecraft.wiki，不能当原帖。"""
    rid = item.get("id")
    if rid:
        return f"https://mc.minebbs.com/#/resources/{rid}"
    return (item.get("newsLinks") or "").strip()


def catpan_ok(url, cache, lock, ttl=7 * 86400):
    """猫盘（cloud.nyan.run）：分享页走 v4 share API 校验，文件直链用 HEAD。"""
    key = "verify:" + url
    with lock:
        val = cache.get(key)
        if isinstance(val, str) and ":" in val:
            state, _, ts = val.partition(":")
            try:
                if time.time() - float(ts) < ttl:
                    return state == "ok"
            except ValueError:
                pass
    ok = False
    try:
        m = re.search(r"cloud\.nyan\.run/s/([A-Za-z0-9]+)", url)
        if m:
            r = S.get(f"https://cloud.nyan.run/api/v4/share/info/{m.group(1)}", timeout=20)
            ok = r.status_code == 200 and r.json().get("code") == 0
        else:
            r = S.head(url, allow_redirects=False, timeout=20)
            ok = r.status_code in (200, 206, 302, 416)
    except Exception:  # noqa: BLE001
        ok = True                      # 网络抖动不要误杀
    with lock:
        cache[key] = ("ok:" if ok else "dead:") + str(int(time.time()))
    return ok


MCDL_PLATFORMS = (1, 2, 3)   # 1=Android 2=iOS 3=Windows


def sync_mcdl():
    log("mcdl: page 1")
    # tokens in downloadlinks are short-lived: always fetch fresh pages
    first = http_json("https://api.mc.minebbs.com/api/v1/versions/?page=1&pageSize=10",
                      cache_key="mcdl/page1.json", max_age=0)
    total_pages = int(first.get("totalPages") or 1)
    pages = {1: first}
    # 默认列表混排三个平台；按 platform 过滤分页再取一遍，保证每个设备都抓全
    # （实测 platform=1 → 34 页、2 → 9 页、3 → 16 页，合计 581 条，与不分类一致）
    per_plat = {}

    def fetch_page(n, plat=None):
        url = "https://api.mc.minebbs.com/api/v1/versions/?page=%d&pageSize=10" % n
        if plat:
            url += f"&platform={plat}"
        for attempt in range(5):
            try:
                r = S.get(url, timeout=45)
                ct = r.headers.get("content-type", "")
                if "json" in ct:
                    return r.json()
            except Exception:
                pass
            time.sleep(8 * (attempt + 1))   # upstream throttles bursts
        raise RuntimeError(f"mcdl page {n}: not JSON after retries")
    cache = {k: v for k, v in load_mcdl_cache().items() if k.startswith("verify:")}
    lock = __import__("threading").Lock()

    def resolve_page(j):
        links = []
        for it in j.get("data") or []:
            for l in it.get("downloadlinks") or []:
                if l and l not in links:
                    links.append(l)
        # Sequential on purpose: 3 parallel workers trip the upstream soft throttle,
        # which looks exactly like a dead share (302 to homepage).
        for l in links:
            resolve_mcdl(l, cache, lock)
        return len(links)

    done = resolve_page(first)
    for n in range(2, total_pages + 1):
        time.sleep(0.4)
        j = fetch_page(n)
        pages[n] = j
        done += resolve_page(j)
        save_mcdl_cache(cache)       # checkpoint every page: a killed run must not lose resolutions
        if n % 10 == 0:
            log(f"mcdl: page {n}/{total_pages}, resolved {done} links")
    save_mcdl_cache(cache)

    items = []
    for n in range(1, total_pages + 1):
        items.extend((pages.get(n) or {}).get("data") or [])

    # 按平台再拉一遍，补上混排分页可能漏掉的条目（去重按 id）
    seen_ids = {str(it.get("id")) for it in items}
    for plat in MCDL_PLATFORMS:
        try:
            j0 = fetch_page(1, plat)
            tp = int(j0.get("totalPages") or 1)
        except Exception as e:  # noqa: BLE001
            log(f"mcdl: platform {plat} list fail {str(e)[:80]}")
            continue
        plat_items = list(j0.get("data") or [])
        for n in range(2, tp + 1):
            time.sleep(0.3)
            try:
                jj = fetch_page(n, plat)
            except Exception as e:  # noqa: BLE001
                log(f"mcdl: platform {plat} page {n} fail {str(e)[:60]}")
                continue
            plat_items.extend(jj.get("data") or [])
        new = [it for it in plat_items if str(it.get("id")) not in seen_ids]
        for it in plat_items:
            seen_ids.add(str(it.get("id")))
        if new:
            log(f"mcdl: platform {plat} adds {len(new)} items")
            items.extend(new)
    log(f"mcdl: {len(items)} items")

    store = {"android": {}, "ios": {}, "windows": {}}
    plat_map = {1: "android", 2: "ios", 3: "windows"}
    for it in items:
        plat = it.get("platform")
        device = plat_map.get(plat)
        if not device:
            continue
        raw = str(it.get("version") or "").strip()
        if not raw:
            continue
        ver = norm_ver(game_ver(raw)) if device == "windows" else norm_ver(raw)
        ch = "release" if int(it.get("environment") or 0) == 1 else "beta"
        released = datetime.fromtimestamp(it["time"], timezone.utc).strftime("%Y-%m-%d") if it.get("time") else ""
        v = merge_version(store[device], device, ver, ch, released, "mcdl",
                          notes=it.get("abstract") or "",
                          meta={"raw": raw, "platform": plat,
                                "downloads": it.get("total_download_count"),
                                "size": it.get("size"),
                                "wiki": it.get("wikiLinks"), "official": it.get("officialLinks"),
                                "news": it.get("newsLinks"), "id": it.get("id")})
        for i, l in enumerate(it.get("downloadlinks") or [], 1):
            final = cache.get(l, "")
            if isinstance(final, str) and final.startswith("dead:"):
                final = ""
            if not final:
                post = mcdl_post(it)
                if post:
                    add_offer(v, offer("mcdl", "MineBBS 原帖", post, kind="page",
                                       note=f"MCDL 通道 {i} 未解析出网盘地址，转原帖"))
                continue
            provider, kind = classify_url(final)
            # 猫盘（cloud.nyan.run）分享经常整批失效：点开前先验一次，挂了就转原帖
            if provider == "猫盘" and not catpan_ok(final, cache, lock):
                post = mcdl_post(it)
                if post:
                    add_offer(v, offer("mcdl", "MineBBS 原帖", post, kind="page",
                                       note=f"MCDL 通道 {i} 猫盘链接已失效（v3 接口），转原帖"))
                continue
            # MCDL 的 redirect token 短时效，直接存解析后的网盘地址，点击时才不会退回首页
            add_offer(v, offer("mcdl", provider, final, kind=kind,
                               size=it.get("size"), scope="file",
                               note=f"MCDL 通道 {i}"))
        bds = it.get("bdsLinks")
        if bds:
            add_offer(v, offer("mcdl", "MCDL 服务端", bds if bds.startswith("http") else "https:" + bds,
                               kind="link", note="服务端下载"))
    log(f"mcdl: {sum(len(v) for v in store.values())} versions")
    save_mcdl_cache(cache)          # 把猫盘校验结果一并落盘（上一处 save 只存了 redirect 解析）
    return "mcdl", store


# ---------------------------------------------------------------- MCDWEI (mcd.wei.qzz.io)
MCDWEI_API = "https://a.p.z.ruanhor.dpdns.org"
# /mcbe/list 的 majors 数组缺 0.1–0.11、1.15（含大量 beta 构建），这里补全候选
MCDWEI_MAJOR_CANDIDATES = ([f"0.{i}" for i in range(1, 17)] +
                           [f"1.{i}" for i in range(0, 22)] +
                           ["26.x"] + [f"26.{i}" for i in range(0, 71, 10)])
MCDWEI_CACHE = CACHE / "mcdwei_links.json"
MCDWEI_TTL = 3 * 86400
MCDWEI_TYPES = {
    "onedrive": ("OneDrive", "share"),
    "uc": ("UC 网盘", "share"),
    "pan123": ("123云盘", "share"),
    "pan123-od365": ("123云盘（原 OneDrive_365）", "share"),
    "pan123-exe": ("123盘（exe）", "share"),
    "pan123-appx": ("123盘（appx）", "share"),
    "quark": ("夸克网盘", "share"),
    "quark-od365": ("夸克网盘（原 OneDrive_365）", "share"),
    "mobile-cloud": ("移动云盘", "share"),
    "xbox": ("Xbox Live 直链", "direct"),
    "mcappx-page": ("MCAPPX 下载页", "page"),
    "mcappx-jp": ("MCAPPX 日本节点", "direct"),
    "mcappx-us": ("MCAPPX 美国节点", "direct"),
}
MCDWEI_HEADERS = {"Origin": "https://mcd.wei.qzz.io", "Referer": "https://mcd.wei.qzz.io/"}
# 实测：这两个节点对服务器探测返回 403（疑似限地区），浏览器可正常下载
MCDWEI_NOTE = {"MCAPPX 日本节点": " · 服务器探测 403", "MCAPPX 美国节点": " · 服务器探测 403"}


def parse_size(s):
    """"745.52MB" -> bytes; None when unknown."""
    m = re.match(r"^\s*([\d.]+)\s*(TB|GB|MB|KB|B)\s*$", str(s or ""), re.I)
    if not m:
        return None
    mult = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4}[m.group(2).upper()]
    # 上游偶尔给 "502.81." / "606.74MB/" 这类脏值，float() 会直接抛错把整轮 mcarc 打断
    digits = m.group(1).strip(".")
    try:
        return int(float(digits) * mult)
    except ValueError:
        return None


def load_mcdwei_cache():
    if MCDWEI_CACHE.exists():
        try:
            return json.loads(MCDWEI_CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def sync_mcdwei():
    """Complete documented API snapshot; raw metadata kept separate from artifacts."""
    import mcdwei
    cache_path = CACHE / "mcdwei-v2" / "snapshot.json"
    snapshot = mcdwei.collect_snapshot(cache_path)
    status_path = cache_path.with_suffix(cache_path.suffix + ".status.json")
    if status_path.exists():
        status = json.loads(status_path.read_text())
        if not status.get("ok", True):
            raise RuntimeError("mcdwei: keeping complete prior snapshot: " + status.get("error", "refresh failed"))
    raw_stores = mcdwei.source_store(snapshot)
    stores = {}
    for dev, rows in raw_stores.items():
        bucket = {}
        for raw, rec in rows.items():
            rec["v"] = norm_ver(raw)
            bucket[raw] = rec
        stores[dev] = bucket
    mcdwei.atomic_json(DATA / "mcdwei.json", mcdwei.public_snapshot(snapshot))
    log("mcdwei: complete raw catalog %d / %d; %d details" % (
        len(snapshot["catalogs"]["mcbe"]["data"]["versions"]),
        len(snapshot["catalogs"]["mcpc"]["data"]["versions"]), len(snapshot["details"])))
    return "mcdwei", stores


# ---------------------------------------------------------------- MCAPKS
# Confirmed full-version directories: keep raw evidence, never emit per-file offers.
MCAPKS_DIRECTORY_URLS = frozenset((
    'https://drive.uc.cn/s/a0911316432c4?public=1',
    'https://drive.uc.cn/s/ff05eab2ed784?public=1',
    'https://pan.baidu.com/s/1UHsMNkuiJZXOeYyaz6oZJw?pwd=KLPZ',
    'https://pan.quark.cn/s/26d1e54c93a4',
    'https://pan.quark.cn/s/d0b96832029e',
    'https://pan.xunlei.com/s/VO79Ia2GS7q5mdCfpjtM0bNTA1?pwd=deq7',
    'https://pan.xunlei.com/s/VO79LM2Bzm3yvCBXkZ-4CI7DA1?pwd=tqvw',
))
MCAPKS_INFO_CACHE = CACHE / 'mcapks' / 'info4'


def sync_mcapks(limit=0):
    log('mcapks: list')
    j = http_json('https://mcapks.net/api/get-vslist.php',
                  cache_key='mcapks/list.json', max_age=1800)
    if not j.get('success'):
        raise RuntimeError('mcapks list failed: ' + str(j.get('message'))[:200])
    items = (j.get('data') or {}).get('versions') or []
    if limit:
        items = items[:limit]

    def fetch(item):
        ver = item['version'] if isinstance(item, dict) else item
        out = {}
        for typ in ('v8a', 'v7a'):
            key = f"mcapks/{re.sub(r'[^0-9A-Za-z._-]', '_', str(ver))}_{typ}.json"
            try:
                out[typ] = http_json(
                    f'https://mcapks.net/api/get-download.php?version={quote(str(ver))}&type={typ}',
                    cache_key=key, max_age=86400, retries=2)
            except Exception as e:
                out[typ] = {'success': False, 'error': str(e)}
        return item, out

    store = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        for fut in as_completed([ex.submit(fetch, it) for it in items]):
            item, res = fut.result()
            raw = item['version'] if isinstance(item, dict) else item
            if any(not jj or not jj.get('success') or (jj.get('data') or {}).get('version') != str(raw)
                   or (jj.get('data') or {}).get('type') not in ('v7a', 'v8a') for jj in res.values()):
                raise RuntimeError(f'mcapks incomplete API refresh for {raw}; retain previous source')
            ver = norm_ver(raw)
            ch = 'beta' if isinstance(item, dict) and item.get('beta') else 'release'
            v = merge_version(store, 'android', ver, ch,
                              (item.get('date') or '')[:10] if isinstance(item, dict) else '',
                              'mcapks', meta={'raw': raw, 'size': item.get('size') if isinstance(item, dict) else ''})
            # Preserve list size and even rejected/fallback responses, not as file metadata.
            meta = v['meta'].setdefault('mcapks', {})
            meta.setdefault('records', []).append({'version': raw, 'list': item, 'api': res})
            for typ, jj in res.items():
                if not jj or not jj.get('success'):
                    continue
                d = jj.get('data') or {}
                if d.get('version') != raw or d.get('type') not in ('v7a', 'v8a'):
                    continue
                arch = 'arm64-v8a' if d['type'] == 'v8a' else 'armeabi-v7a'
                for dl in d.get('downloads') or []:
                    url = dl.get('url') or ''
                    if not url or url in MCAPKS_DIRECTORY_URLS:
                        continue
                    add_offer(v, offer('mcapks', dl.get('name') or '网盘', url,
                                       kind=classify_url(url)[1], arch=arch, scope='file', size=None,
                                       password=dl.get('password', ''), note='MCAPKS ' + arch))
    enrich_mcapks_web(store)
    log(f'mcapks: {len(store)} versions')
    return 'mcapks', store


def mcapks_web_offers(ver, info_key, lock):
    """Return complete schema4 evidence; failed refreshes are never empty success."""
    def fetch(url):
        response = S.get(url, timeout=40, headers={'User-Agent': MCAPKS_WEB_UA})
        response.raise_for_status()
        return response.content
    return load_mcapks_page(ver, info_key, MCAPKS_INFO_CACHE, lock, fetch, max_age=86400)


def enrich_mcapks_web(store):
    lock = __import__('threading').Lock()
    try:
        listing = http_json('https://mcapks.net/api/vs-list.php', cache_key='mcapks/vslist.json', max_age=1800)
        items = listing.get('message') or []
    except Exception as e:
        raise RuntimeError(f'mcapks: vs-list failed: {e}') from e
    if not isinstance(items, list) or not items:
        raise RuntimeError('mcapks: empty or invalid web listing; retain previous source')
    listed = {norm_ver(str(it.get('version'))) for it in items if isinstance(it, dict) and it.get('info_key')}
    if not set(store).issubset(listed):
        raise RuntimeError('mcapks: web listing misses requested source versions; retain previous source')
    # Respect API limit and normalized version identity; do not request unrelated pages.
    todo = [(str(it.get('version')), it.get('info_key')) for it in items
            if norm_ver(str(it.get('version'))) in store and it.get('info_key')]
    failures = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(mcapks_web_offers, v, k, lock): v for v, k in todo}
        for fut in as_completed(futs):
            raw = futs[fut]
            try:
                envelope = fut.result()
            except Exception as error:
                failures.append(f'{raw}: {error}')
                continue
            if not envelope.get('source_status', {}).get('ok'):
                failures.append(f"{raw}: {envelope.get('source_status')}")
            offers = envelope['items']
            v = store.get(norm_ver(raw))
            if v:
                v['meta'].setdefault('mcapks', {}).setdefault('web_records', []).append(
                    {'version': raw, 'items': offers, 'web': offers, 'web_raw': envelope,
                     'supplemental_links': envelope['supplemental_links'],
                     'source_status': envelope['source_status']})
                for it in offers:
                    if it.get('scope') != 'file' or it['url'] in MCAPKS_DIRECTORY_URLS:
                        continue
                    add_offer(v, offer('mcapks', it['provider'], it['url'],
                                       kind=classify_url(it['url'])[1], scope='file', size=None,
                                       arch=it.get('arch') or '', note='MCAPKS 网页渠道',
                                       password=it.get('password') or ''))
    if failures:
        raise RuntimeError('mcapks incomplete web refresh; retain previous source: ' + '; '.join(failures)[:500])


# ---------------------------------------------------------------- MCAPPX
MCAPPX_SITEMAP = "https://www.mcappx.com/sitemap.xml"


def mcappx_page_map():
    """版本号 → 官方版本页 URL（以站点 sitemap 为准）。

    页面路径里的目录**不是**站内大版本号：26.52 在 `/bedrock/26.50/26.52/`，
    26.60 在 `/bedrock/26.60/26.60/`，而站内把整个 26.* 归一成「26.x」，用
    `major_of()` 拼出来的 `/bedrock/26.x/<ver>/` 一律 404 —— 版本页渠道
    （123云盘 + 日/美节点）因此被抓成空，卡片里的「文件详情」也是死链。
    返回 (版本页字典, 目录集合)，sitemap 取不到时返回 ({}, set())。
    """
    p = CACHE / "mcappx" / "sitemap.xml"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or time.time() - p.stat().st_mtime > 86400:
        try:
            xml = curl_html(MCAPPX_SITEMAP, timeout=60)
        except Exception:
            xml = ""
        if xml and "</urlset>" in xml:
            p.write_text(xml, encoding="utf-8")
    try:
        xml = p.read_text(encoding="utf-8")
    except Exception:
        return {}, set()
    pages, dirs = {}, set()
    for u in re.findall(r"<loc>([^<]+)</loc>", xml):
        # sitemap 里有带空格的目录（`/bedrock/RTX Beta/1.15.0.8/`），交给 curl 会直接失败
        u = u.replace(" ", "%20")
        m = re.match(r"https://www\.mcappx\.com/bedrock/([^/]+)/([^/]+)/$", u)
        if m:
            dirs.add(unquote(m.group(1)))
            pages[unquote(m.group(2))] = u
        else:
            m2 = re.match(r"https://www\.mcappx\.com/bedrock/([^/]+)/$", u)
            if m2:
                dirs.add(unquote(m2.group(1)))
    return pages, dirs


def mcappx_fallback_page(ver, page_dirs):
    """没有独立版本页的版本 → 退到大版本目录页（`/bedrock/26.50/` 会列出 26.52）。

    不能退到 `major_of()` 拼的 `/bedrock/26.x/`——那个目录不存在（26.52.3 这类
    「平台版本 + 构建号」的条目就是这样拿到 14 条死链的）。这里按数字取
    「不大于该版本的最大目录」。
    """
    def nums(text):
        out = []
        for part in str(text).split("."):
            if not part.isdigit():
                return ()
            out.append(int(part))
        return tuple(out)

    v = nums(ver)
    if v:
        best, best_key = "", ()
        for d in page_dirs:
            dn = nums(d)
            if not dn:
                continue
            if dn <= v and (not best_key or dn > best_key):
                best, best_key = d, dn
        if best:
            return f"https://www.mcappx.com/bedrock/{best}/"
    return "https://www.mcappx.com/bedrock/"


def sync_mcappx():
    """保留原版本/逐 artifact 元数据；生产缓存 collector。"""
    from collect_source_windows import source_stores
    return "mcappx", source_stores(sys.modules[__name__], "mcappx")


# ---------------------------------------------------------------- Spectrollay
PLATFORM_DEV = {"android": "android", "ios": "ios", "windows": "windows", "linux": "linux"}
SPECTRO_EDITIONS = ["bedrock", "java", "education", "trial", "server",
                    "story_mode", "earth", "dungeons", "legends"]
SPECTRO_BASE = "https://raw.githubusercontent.com/Spectrollay/data/main/minecraft_repository"


def spectro_versions(text):
    """星月 release 字段是逗号分隔的版本列表，可能带 (+2) 修补号或写「暂未发布」。"""
    out = []
    for part in str(text or "").split(","):
        part = re.sub(r"\(.*?\)$", "", part.strip()).strip()
        if re.match(r"^\d+(\.\d+)*$", part):
            out.append(part)
    return out


def sync_spectro():
    log("spectro: jsonc")
    p = CACHE / "spectro/bedrock_versions.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or time.time() - p.stat().st_mtime > 1800:
        r = S.get(f"{SPECTRO_BASE}/bedrock_versions.json", timeout=60)
        r.raise_for_status()
        from collect_archives import atomic_json
        atomic_json(p, json.loads(strip_jsonc(r.text)))
    raw = strip_jsonc(p.read_text(encoding="utf-8"))
    data = json.loads(raw)
    dirs = {"android": [], "ios": [], "windows": []}
    blank = {}
    for grp in data:
        for mv in grp.get("major_versions") or []:
            for cv in mv.get("child_versions") or []:
                cid = str(cv.get("id") or cv.get("version_name") or "").strip()
                if not cid:
                    continue
                family = re.match(r"^(\d+)", cid)
                family = family.group(1) if family else ""
                for plat, pdata in (cv.get("platforms") or {}).items():
                    dev = PLATFORM_DEV.get(plat)
                    if not dev or not isinstance(pdata, dict):
                        continue
                    dirs.setdefault(dev, [])
                    offers = []
                    for ck, chd in (pdata.get("channels") or {}).items():
                        if not isinstance(chd, dict):
                            continue
                        pname = chd.get("name") or ck
                        for variant, url in chd.items():
                            if variant == "name":
                                continue
                            if not isinstance(url, str) or not url.strip() or not url.startswith("http"):
                                # 星月会先占位（如 Windows 全部分支），只记数量不生成链接
                                blank[dev] = blank.get(dev, 0) + 1
                                continue
                            provider, kind = classify_url(url)
                            offers.append(offer("spectro", pname, url,
                                                kind="directory" if "sharepoint" in url or "1drv" in url else kind,
                                                scope="directory", note=variant))
                    dirs[dev].append({
                        "v": cid,
                        "version_name": cv.get("version_name") or cid,
                        "major": major_of(cid),
                        "family": family,
                        "branch": cid,
                        "releases": spectro_versions(pdata.get("release")),
                        "release": pdata.get("release") or "",
                        "build": pdata.get("build") or "",
                        "support": pdata.get("support") or "",
                        "arch": pdata.get("arch") or "",
                        "type": pdata.get("type") or "",
                        "size": pdata.get("size") or "",
                        "note": pdata.get("note") or "",
                        "offers": offers,
                    })
    log("spectro: " + ", ".join(f"{k}={len(v)}({len([x for x in v if x['offers']])} 有链接)"
                                for k, v in dirs.items()))
    from source_repair_archives import apply
    docs = {dev: {"versions": [], "directories": branches} for dev, branches in dirs.items()}
    repaired, _ = apply(docs, {"spectro": {"complete": True, "groups": data}})
    dirs = {dev: doc["directories"] for dev, doc in repaired.items()}
    write_spectro_platforms(dirs, blank)
    return "spectro", dirs



def write_spectro_platforms(dirs, blank):
    """记录星月每个平台/版本库的可用性，供 /sources/ 页面展示（Windows 目前是占位空链）。"""
    editions = {}
    for ed in SPECTRO_EDITIONS:
        try:
            r = S.head(f"{SPECTRO_BASE}/{ed}_versions.json", timeout=20, allow_redirects=True)
            editions[ed] = r.status_code == 200
        except Exception as e:  # noqa: BLE001
            editions[ed] = None
            log(f"spectro: probe {ed} fail {str(e)[:80]}")
    payload = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": f"{SPECTRO_BASE}/bedrock_versions.json",
        "platforms": {
            dev: {
                "branches": len(arr),
                "branches_with_links": len([x for x in arr if x.get("offers")]),
                "links": sum(len(x.get("offers") or []) for x in arr),
                "blank_links": blank.get(dev, 0),
            }
            for dev, arr in dirs.items()
        },
        "editions": editions,
    }
    (DATA / "spectro_platforms.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")



# ---------------------------------------------------------------- 星露谷 Stardew Valley
STARDEW_VERSIONS = "https://data.stardewvalley.spectrollay.com/repository/database/versions.json"
STARDEW_HOME = "https://stardewvalley.spectrollay.com/repository/"


def _sv_date(s):
    parts = re.split(r"[.\-/]", str(s or "").strip())
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return ""
    return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"


def sync_stardew():
    """星露谷版本库（Spectrollay）：versions.json 的 originalPackage / repackedPackage 各带网盘链接。"""
    log("stardew: versions.json")
    p = CACHE / "stardew/versions.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or time.time() - p.stat().st_mtime > 3600:
        r = S.get(STARDEW_VERSIONS, timeout=60)
        r.raise_for_status()
        p.write_text(r.text, encoding="utf-8")
    data = json.loads(strip_jsonc(p.read_text(encoding="utf-8")))
    store = {}
    count = 0
    for idx, it in enumerate(data):
        ver = str(it.get("version") or "").strip()
        if not ver:
            continue
        released = _sv_date(it.get("date"))
        desc = re.sub(r"<[^>]+>", " ", it.get("description") or "")
        desc = re.sub(r"\s+", " ", __import__("html").unescape(desc)).strip()
        for key, label in (("originalPackage", "原版"), ("repackedPackage", "重打包")):
            pkg = it.get(key) or {}
            files = pkg.get("files") or []
            links = [x for x in (pkg.get("links") or []) if (x.get("url") or "").startswith("http")]
            if not files or not links:
                continue
            size = 0
            for f in files:
                try:
                    size += int(f.get("size") or 0)
                except (TypeError, ValueError):
                    pass
            archs = []
            for f in files:
                for a in f.get("architectures") or []:
                    if a not in archs:
                        archs.append(a)
            note = f"{label}包 {len(files)} 个文件（{'/'.join(archs) or '通用'}）"
            v = merge_version(store, "stardew", ver, "release", released, "stardew",
                              notes=desc[:160],
                              meta={"versionCode": it.get("versionCode"),
                                    "targetSdk": it.get("targetSdk"),
                                    "minSdk": it.get("minSdk"),
                                    "idx": idx, "size": size or None, "package": key})
            for x in links:
                provider, kind = classify_url(x["url"])
                code = str(x.get("code") or "").strip()
                add_offer(v, offer("stardew", f"{provider} · {label}", x["url"], kind=kind,
                                   size=size or None, scope="file",
                                   note=note + (f"，提取码 {code}" if code else "")))
                count += 1
    log(f"stardew: {len(store)} versions, {count} offers")
    return "stardew", store


# ---------------------------------------------------------------- 小布 xbu
XBU_CACHE = "xiaobu/data.json"
XBU_SITE = "https://mcdl.xbu.hk"
# 浏览器跨域请求只发 origin，防盗链白名单一旦放行本站，CDN 收到的 Referer 就是这个
XBU_REF = "https://gamelib.wolfeovo.top/"


def xiaobu_direct_ok(url):
    """带本站 Referer 试取 64 字节：直链防盗链放行本站 → True。

    123 云盘直链的「防盗链」是 Referer 白名单，不是 auth_key 签名：
    小布只放行 https://mcdl.xbu.hk/，其它来源 403 {"code":1032}。
    站长把小站加进白名单（或关掉防盗链）后，这里会自动转成直链模式，
    不需要改代码——每轮同步探一次即可。
    """
    import subprocess
    try:
        r = subprocess.run(["curl", "-sS", "-m", "20", "-A", UA,
                            "-H", f"Referer: {XBU_REF}", "-r", "0-63",
                            "-o", "/dev/null", "-w", "%{http_code}", str(url)],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() in ("200", "206")
    except Exception as e:  # noqa: BLE001
        log(f"xiaobu: probe fail {str(e)[:80]}")
        return False


def sync_xiaobu():
    """小布のMC版本库 /api/data: stable+beta Bedrock versions.

    2026-10-26 起上游 123 云盘直链开了 Referer 防盗链：只有 Referer 为
    https://mcdl.xbu.hk/ 才回 206，其它来源（含本站页面/裸请求）一律
    403 {"code":1032,"message":"非法访问"}；下载还要先在其站过 Cloudflare
    Turnstile。浏览器无法伪造跨域 Referer，所以白名单没放行本站之前，
    这里只写「源站页面」入口（kind=site），由源站自己发链接；
    一旦白名单放行（xiaobu_direct_ok 探测通过）就恢复存 CDN 直链。
    """
    log("xiaobu: api/data")
    j = http_json(f"{XBU_SITE}/api/data", cache_key=XBU_CACHE, max_age=1800)
    buckets = j.get("versions") or {}

    probe = ""
    for bucket in ("stable", "beta"):
        for it in buckets.get(bucket) or []:
            for key, single in (("v8aFiles", "v8a"), ("v7aFiles", "v7a"), ("winFiles", "win")):
                for f in it.get(key) or []:
                    if (f or {}).get("url"):
                        probe = f["url"]
                        break
                if not probe and it.get(single):
                    probe = it[single]
                if probe:
                    break
            if probe:
                break
        if probe:
            break
    direct = bool(probe) and xiaobu_direct_ok(probe)
    log(f"xiaobu: direct={'yes' if direct else 'no (Referer 防盗链未放行本站)'}")

    stores = {"android": {}, "ios": {}, "windows": {}}
    count = 0
    for bucket, ch in (("stable", "release"), ("beta", "beta")):
        bucket_page = f"{XBU_SITE}/#/{bucket}"
        for it in buckets.get(bucket) or []:
            if not isinstance(it, dict):
                continue
            raw = str(it.get("version") or "").strip()
            if not raw:
                continue
            # 小布自带「复制链接」格式 `#/<stable|beta>?v=<版本号>`（app.js 的 handleRoute
            # 会解析出 `v` 并调用 jumpToVersion）。**实测（2026-11-24，BE 与 BDS 两条路由）：
            # 线上 `state.keyword` 仍为空，列表既不过滤也不高亮**——这个参数目前只是「带上
            # 上游原始版本号」的身份标记，不保证定位。仍按上游格式保留（真机复制链接同款），
            # 但不要对外声称打开即定位到该版本；参数要用上游原始版本号（1.26.60.4），
            # 本站归一后的 26.60.4 匹配不到。
            page = f"{bucket_page}?v={quote(raw, safe='')}"
            ver = norm_ver(raw)
            released = str(it.get("date") or "")[:10]
            wiki = it.get("wiki") or ""
            avail = it.get("avail") or {}

            def emit(device, arch, labels, direct_pairs, ver=ver, ch=ch, released=released,
                     raw=raw, wiki=wiki, page=page):
                """一个 (设备, 架构) 组合 → 每个包体变体一条入口。

                小布的下载入口是「版本级」的人机验证通道（gate 令牌由服务端按 meta 签发），
                没有按包体区分的独立 URL；所以变体只能体现在 provider 的通道名与架构维度上，
                真实链接统一指向该版本在小布的源站页，由访客在源站选包。
                """
                nonlocal count
                v = merge_version(stores[device], device, ver, ch, released, "xiaobu",
                                  meta={"raw": raw, "wiki": wiki})
                if direct and direct_pairs:
                    for label, url in direct_pairs:
                        prov = "小布 · 123云盘直链" + (f" · {label}" if label else "")
                        add_offer(v, offer("xiaobu", prov, url, kind="direct", arch=arch,
                                           scope="file", note="小布 CDN 直链"))
                        count += 1
                    return
                for label in labels:
                    # provider 用 `来源 · 通道` 两段：split_provider 会拆成
                    # (网盘=小布, 变体=通道)，架构层再叠加 arch。
                    prov = "小布 · " + (label or "源站下载")
                    add_offer(v, offer("xiaobu", prov, page, kind="site", arch=arch,
                                       scope="file", note="去小布源站下载"))
                    count += 1

            # —— Android：ARMv7 / ARMv8 各自按包体变体出条目 ——
            for key, arch, flag in (("v7aFiles", "armeabi-v7a", "v7a"),
                                    ("v8aFiles", "arm64-v8a", "v8a")):
                files = [f for f in (it.get(key) or []) if isinstance(f, dict)]
                if not (avail.get(flag) or files or it.get(flag)):
                    continue
                labels = [str((f or {}).get("label") or "").strip() for f in files]
                labels = [x for x in labels if x] or [""]
                pairs = [((f.get("label") or "").strip(), f["url"]) for f in files if f.get("url")]
                emit("android", arch, labels, pairs)

            # —— iOS：小布只在 avail.ios 为真的版本提供 ipa 入口 ——
            if avail.get("ios"):
                emit("ios", "", ["源站下载"], [])

            # —— Windows：小布按 winFiles 的包体变体区分（如 Microsoft MinecraftUWP …） ——
            wfiles = [f for f in (it.get("winFiles") or []) if isinstance(f, dict)]
            if avail.get("win") or wfiles or it.get("win"):
                labels = [str((f or {}).get("label") or "").strip() for f in wfiles]
                labels = [x for x in labels if x] or [""]
                pairs = [((f.get("label") or "").strip(), f["url"]) for f in wfiles if f.get("url")]
                emit("windows", "", labels, pairs)

    log(f"xiaobu: {sum(len(v) for v in stores.values())} versions, {count} offers")
    return "xiaobu", stores


# ---------------------------------------------------------------- 互联网档案馆 MCPE 归档
IA_PE_ITEM = "minecraft-bedrock-edition"


def _ia_variant(suffix):
    """archive.org 文件名后缀 -> 变体名。

    实测后缀：`-1/-2/-3`（同版本多次抓取）、`-demo`、`-demo-1035`、`j`（日版）、
    `-2-x86`。逐段翻译后拼起来，别让 tab 里出现原始文件名片段。
    """
    raw = (suffix or "").strip("-_")
    if not raw:
        return "原包"
    parts = []
    for t in [x for x in re.split(r"[-_]", raw) if x]:
        tl = t.lower()
        if tl == "demo":
            parts.append("演示版")
        elif tl == "gingerbread":
            parts.append("Gingerbread")
        elif tl == "x86":
            parts.append("x86")
        elif tl == "amzapp":
            parts.append("亚马逊版")
        elif tl == "j":
            parts.append("j 版")
        elif tl == "alt":
            parts.append("备用")
        elif tl.startswith("test"):
            parts.append("测试 " + tl[4:] if tl[4:].isdigit() else "测试版")
        elif tl.startswith("build") and tl[5:].isdigit():
            parts.append(f"构建 {tl[5:]}")
        elif tl.isdigit():
            parts.append(f"构建 {tl}")
        else:
            parts.append(t)
    return " · ".join(parts)


def sync_iaarchive():
    """archive.org 的 Minecraft PE 归档：0.1.0–0.10.x 原包。

    只走元数据 API（files[].name/size/sha1/md5），链接是
    https://archive.org/download/<item>/<file> 永久直链，不用逐条验活。
    """
    log("iaarchive: metadata")
    j = http_json(f"https://archive.org/metadata/{IA_PE_ITEM}",
                  cache_key="iaarchive/meta.json", max_age=7 * 86400)
    store = {}
    count = 0
    for f in j.get("files") or []:
        name = str((f or {}).get("name") or "")
        if not name.lower().endswith(".apk"):
            continue
        m = re.search(r"Minecraft PE\s*([0-9]+(?:\.[0-9]+)*)([^/]*)\.apk$", name)
        if not m:
            continue
        ver = norm_ver(m.group(1))
        suffix = m.group(2)
        label = _ia_variant(suffix)
        arch = "x86" if "x86" in suffix.lower() else ""
        size = int(f["size"]) if str(f.get("size") or "").isdigit() else None
        v = merge_version(store, "android", ver, "release", "", "iaarchive",
                          meta={"raw": ver, "file": name})
        add_offer(v, offer("iaarchive", f"archive.org · {label}",
                           f"https://archive.org/download/{IA_PE_ITEM}/{quote(name)}",
                           kind="direct", arch=arch, scope="file", size=size,
                           checksum_type="sha1", checksum=str(f.get("sha1") or ""),
                           note="archive.org 原包"))
        count += 1
    log(f"iaarchive: {len(store)} versions, {count} files")
    from source_repair_archives import apply
    repaired, _ = apply({"android": {"versions": list(store.values())}},
                        {"iaarchive": {"complete": True, "metadata": j}})
    return "iaarchive", {v["v"]: v for v in repaired["android"]["versions"]}



# ---------------------------------------------------------------- MCBED Archiver GDK 直链
GDK_LINKS_URL = ("https://raw.githubusercontent.com/MinecraftBedrockArchiver/"
                 "GdkLinks/master/urls.min.json")


def sync_gdklinks():
    """保留原版本/逐 artifact 元数据；生产缓存 collector。"""
    from collect_source_windows import source_stores
    return "gdklinks", source_stores(sys.modules[__name__], "gdklinks")


# ---------------------------------------------------------------- iOS IPA 归档（GitHub Releases）
IOS_IPA_REPO = "YoVariable/minecraft_ios"


def sync_ipaarchive():
    """GitHub iOS IPA 发布资产清单（不据发布文案认定包体来源）。

    仓库只有 Releases（tag = v版本号），资产名形如 Minecraft.1.21.22.ipa，
    链接是 github.com/<repo>/releases/download/<tag>/<file> 永久地址。
    """
    log("ipaarchive: releases")
    from collect_archives import refresh_ipa
    # 整套缓存只在 Link 终页确认后原子提交；任何页失败返回完整旧快照或抛错。
    snapshot = refresh_ipa(S, CACHE, max_pages=int(os.environ.get("MINECRAFT_IPA_MAX_PAGES", "100")))
    rels = snapshot["releases"]
    store = {}
    count = 0
    for r in rels:
        tag = str((r or {}).get("tag_name") or "")
        for a in (r or {}).get("assets") or []:
            name = str((a or {}).get("name") or "")
            if not name.lower().endswith(".ipa"):
                continue
            m = re.search(r"([0-9]+(?:\.[0-9]+)+)", name) or re.search(r"([0-9]+(?:\.[0-9]+)+)", tag)
            if not m:
                continue
            raw = m.group(1)
            ver = norm_ver(raw)
            v = merge_version(store, "ios", ver, "release",
                              str((r or {}).get("published_at") or "")[:10], "ipaarchive",
                              meta={"raw": raw, "tag": tag})
            add_offer(v, offer("ipaarchive", "GitHub Releases · IPA",
                               a.get("browser_download_url"), kind="direct",
                               scope="file", size=a.get("size"),
                               note="GitHub 发布资产（包体来源未经核验）"))
            count += 1
    log(f"ipaarchive: {len(store)} versions, {count} ipa")
    from source_repair_archives import apply
    repaired, _ = apply({"ios": {"versions": list(store.values())}}, {"ipaarchive": snapshot})
    return "ipaarchive", {v["v"]: v for v in repaired["ios"]["versions"]}



# ---------------------------------------------------------------- MCARC / bbk
MCARC_MAJORS = ["26.x", "1.21.x", "1.20.x", "1.19.x", "1.18.x", "1.17.x", "1.16.x",
                "1.15.x", "1.14.x", "1.13.x", "1.12.x", "1.11.x", "1.10.x", "1.9.x",
                "1.8.x", "1.7.x", "1.6.x", "1.5.x", "1.4.x", "1.3.x", "1.2.x", "1.1.x",
                "1.0.x", "0.16.x", "0.15.x", "0.14.x"]
ARCH_MAP = {"ARMv7": "armeabi-v7a", "ARMv8": "arm64-v8a", "x86": "x86", "x64": "x64", "ARM64": "arm"}


def sync_mcarc():
    """MCARC 动态版本库 (bbk.endyun.ltd) 公开接口：last_version/get_version。"""
    log("mcarc: get_version majors")
    store = {}
    count = 0
    for major in MCARC_MAJORS:
        try:
            j = http_json("http://bbk.endyun.ltd:9000/api/get_version",
                          cache_key=f"mcarc/{major}.json", max_age=1800,
                          method="POST", data={"v": major, "b": "2"})
        except Exception as e:  # noqa: BLE001
            log(f"mcarc: {major} fail {str(e)[:80]}")
            continue
        msgs = j.get("message") or []
        if not isinstance(msgs, list):
            continue
        for m in msgs:
            if not isinstance(m, dict):
                continue
            raw = str(m.get("version_all") or m.get("version") or "").strip()
            if not raw:
                continue
            ver = norm_ver(raw)
            ch = "beta" if int(m.get("is_beta") or 0) else "release"
            released = str(m.get("update_time") or "")[:10]
            v = merge_version(store, "android", ver, ch, released, "mcarc",
                              meta={"raw": raw, "version": m.get("version")})
            # file_size 形如 "606.74MB/612.90MB"（ARMv7/ARMv8）
            fsz = [parse_size(x) for x in str(m.get("file_size") or "").split("/")]
            asz = {"armeabi-v7a": fsz[0] if len(fsz) > 0 else None,
                   "arm64-v8a": fsz[1] if len(fsz) > 1 else None}
            for prov, archs in (m.get("link") or {}).items():
                if isinstance(archs, dict):
                    for arch, url in archs.items():
                        if not url:
                            continue
                        kind = classify_url(url)[1]
                        add_offer(v, offer("mcarc", f"MCARC · {prov}", url, kind=kind,
                                           arch=ARCH_MAP.get(arch, ""), scope="file",
                                           size=asz.get(ARCH_MAP.get(arch, "")),
                                           note=f"MCARC 动态库 · {arch}",
                                           source_identity={'raw_version': raw, 'display_version': m.get('version') or raw,
                                                            'architecture': arch, 'source': 'mcarc'}))
                        count += 1
                elif isinstance(archs, str) and archs.startswith("http"):
                    add_offer(v, offer("mcarc", f"MCARC · {prov}", archs,
                                       kind=classify_url(archs)[1], scope="file",
                                       source_identity={'raw_version': raw, 'display_version': m.get('version') or raw,
                                                        'architecture': '', 'source': 'mcarc'}))
                    count += 1
    log(f"mcarc: {len(store)} versions, {count} offers")
    return "mcarc", store


# ---------------------------------------------------------------- MCAPPX pages
MCAPPX_PAGE_CACHE = CACHE / "mcappx" / "pages"


MCAPPX_NODES = (
    ("123云盘", "MCAPPX · 123云盘"),
    ("日本", "MCAPPX 加速节点 · 日本"),
    ("美国", "MCAPPX 加速节点 · 美国"),
)


def mcappx_provider(node):
    """节点名 → 站内 provider（页面写「中国大陆·123云盘」「亚太·日本东部」「美国中南部」）。"""
    for key, prov in MCAPPX_NODES:
        if key in (node or ""):
            return prov
    return "MCAPPX 加速节点"


def parse_mcappx_page(html):
    """版本页 → 每个下载节点的完整包信息。

    版本页与教育版是同一套模板（架构 tab → 节点 tab → 包信息卡），直接复用
    `mcappx_edu.version_page()`：它沿祖先链对齐 tab，能同时拿到节点名、包ID/类型、
    发布日期、最低系统版本、MD5、SHA256 与体积。旧实现用「href + 最近的 arch 标签」
    只会取到 URL，体积 / SHA256 / 最低系统版本全丢。
    """
    info = mcappx_edu.version_page(html)
    out, seen = [], set()
    for c in info.get("cards") or []:
        url = (c.get("url") or "").strip()
        if not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        out.append({
            "provider": mcappx_provider(c.get("node")),
            "node": c.get("node") or "",
            "url": url,
            "arch": c.get("arch") or "",
            "size": parse_size(c.get("size")),
            "size_text": c.get("size") or "",
            "md5": (c.get("md5") or "").strip(),
            "sha256": (c.get("sha256") or "").strip(),
            "pkg_id": c.get("pkg_id") or "",
            "pkg_type": c.get("pkg_type") or "",
            "date": c.get("date") or "",
            "min_os": c.get("min_os") or "",
        })
    return out


def mcappx_page_offers(verkey, page, lock):
    """版本页渠道（123云盘 + dl.mcappx.com 日/美节点）。

    空结果不能当有效缓存长期沿用（2026-10-29 实测）：一次抓取失败/CF 挑战会让
    parse_mcappx_page 返回 []，旧代码按 30 天缓存，26.60 等 97 个版本因此永远
    缺这三个渠道。现在空结果只缓存 3 天，抓不到 HTML 完全不落盘。
    """
    safe = re.sub(r"[^0-9A-Za-z._-]", "_", verkey)
    p = MCAPPX_PAGE_CACHE / f"{safe}.json"
    if p.exists():
        try:
            cached = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            cached = None
        if cached is not None:
            ttl = 30 * 86400 if cached else 3 * 86400
            if time.time() - p.stat().st_mtime < ttl:
                return cached
    try:
        html = curl_html(page)
        if not html:
            return []
        items = parse_mcappx_page(html)
    except Exception:
        return []
    with lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return items


# ---------------------------------------------------------------- MCAPPX 教育版
# 教育版没有 JSON 接口（data.mcappx.com/v2/ 只有 bedrock.json），只能爬网页；
# 解析器在 scripts/mcappx_edu.py（标准库 html.parser 建轻量 DOM，按祖先链定位
# 架构页签与节点页签），这里只负责缓存、限速与写进 store。
EDU_PLATS = {"edu_uwp": "education-uwp", "edu_win32": "education-win32"}
EDU_CHANNEL = {"Release": "release", "Preview": "preview", "Beta": "beta"}
EDU_CACHE = CACHE / "mcappx" / "edu"
EDU_TTL = 14 * 86400          # 版本页是历史归档，几乎不变；14 天足够


def _edu_cached(dev, ver, url):
    safe = re.sub(r"[^0-9A-Za-z._()-]", "_", str(ver))
    p = EDU_CACHE / dev / f"{safe}.json"
    if p.exists() and time.time() - p.stat().st_mtime < EDU_TTL:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    html = curl_html(url)
    if not html:
        return None
    info = mcappx_edu.version_page(html)
    if info.get("cards"):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return info


def sync_mcappx_edu():
    """保留原版本/逐 artifact 元数据；生产缓存 collector。"""
    from collect_source_windows import source_stores
    return "mcappx_edu", source_stores(sys.modules[__name__], "mcappx_edu")


def rebuild_seen(v):
    """重算 add_offer 的去重集合（清掉旧 offer 后必须重算，否则同 key 会被吞）。"""
    v["_seen"] = {(o.get("source"), o.get("provider"), o.get("arch"), o.get("kind"),
                   o.get("url"), o.get("note")) for o in v.get("offers") or []}


def _mcappx_fetch_group(key, entries, lock):
    """一个版本要爬的页面：自己的版本页 + 被合并的构建号的版本页。"""
    out = []
    for build, url in entries:
        out.append((build, mcappx_page_offers(build or key, url, lock)))
    return out


def enrich_mcappx_pages(store):
    """补版本页渠道（123云盘 / 日美节点），并把包信息卡字段写进版本 meta。

    两件事要注意：
    1. 页面渠道是**可重建**的：每次重抓先删掉本站以前写入的那批（旧解析器只存了
       URL，体积 / SHA256 / 最低系统版本全缺），再用完整字段重新写入，因此幂等；
    2. `merge_release_aliases` 把构建号并进基础版后（1.7 / 1.10 / 1.11、26.60 等），
       构建号自己的版本页也有包（例如 1.10.0 / 1.10.1 各有 3 架构 × 3 节点），
       所以这里连 `meta.merged_builds` 的页面一起爬，按「构建 X · 节点」挂到基础版卡片上。
    """
    lock = __import__("threading").Lock()
    pages, _dirs = mcappx_page_map()
    valid = set(pages.values())
    plan = {}
    for key, v in store.items():
        meta = v.get("meta") or {}
        page = meta.get("page")
        entries = []
        # 只爬真正的版本页：合并后的基础版本（1.10 / 1.11 / 1.7）没有独立页面，
        # 退回的目录页里没有包信息卡，爬它只会拿到空结果
        if page and page in valid and meta.get("page_crawl") is not False:
            entries.append(("", page))
        for b in sorted(meta.get("merged_builds") or []):
            bp = pages.get(str(b))
            if bp and bp in valid:
                entries.append((str(b), bp))
        if entries:
            plan[key] = entries
    if not plan:
        return
    log(f"mcappx: crawling {sum(len(e) for e in plan.values())} version pages "
        f"({len(plan)} versions)")
    done = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(_mcappx_fetch_group, k, entries, lock): k
                for k, entries in plan.items()}
        for fut in as_completed(futs):
            key = futs[fut]
            try:
                groups = fut.result()
            except Exception:
                groups = []
            v = store.get(key)
            if v:
                # 只清本站从版本页写入的那批；MCDownload 的「MCAPPX 下载页 / 日本节点」是 source=mcdwei，不能动
                v["offers"] = [o for o in v.get("offers") or []
                               if not (o.get("source") == "mcappx"
                                       and (o.get("provider") or "").startswith("MCAPPX"))]
                rebuild_seen(v)
                own = []
                for build, items in groups:
                    for it in items:
                        note = it.get("node") or "MCAPPX 版本页渠道"
                        if build:
                            note = f"构建 {build} · {note}"
                        add_offer(v, offer("mcappx", it["provider"], it["url"], kind="direct",
                                           arch=it.get("arch") or "", scope="package",
                                           size=it.get("size"),
                                           checksum_type="md5" if it.get("md5") else "",
                                           checksum=it.get("md5") or "",
                                           sha256=it.get("sha256") or "",
                                           note=note))
                    if not build:
                        own = items
                if own:
                    head = own[0]
                    pkg = " / ".join(x for x in (head.get("pkg_id"), head.get("pkg_type")) if x)
                    meta = v.setdefault("meta", {})
                    meta["mcappx_pkg"] = {
                        "package": pkg,
                        "min_os": head.get("min_os") or "",
                        "size_text": head.get("size_text") or "",
                        "md5": head.get("md5") or "",
                        "sha256": head.get("sha256") or "",
                        "nodes": [it.get("node") for it in own if it.get("node")],
                    }
            done += 1
            if done % 100 == 0:
                log(f"mcappx: pages {done}/{len(plan)}")


# ---------------------------------------------------------------- 甘泉 mcsc
def sync_ganquan():
    """Public v1 metadata, validated as a complete snapshot before merge."""
    import ganquan_source
    snapshot = ganquan_source.collect(CACHE / "ganquan")
    docs, report = ganquan_source.apply({}, snapshot)
    stores = {dev: {v["v"]: v for v in doc["versions"]} for dev, doc in docs.items()}
    log(f"ganquan: {snapshot['total']} upstream records; "
        f"{sum(len(x) for x in stores.values())} platform versions, "
        f"{sum(len(v['offers']) for doc in docs.values() for v in doc['versions'])} offers")
    return "ganquan", stores


# ---------------------------------------------------------------- MCPELIFE
MCPELIFE_VERSION_RE = re.compile(r"https://mcpelife\.com/minecraft(?:-pe)?-\d+-\d+(?:-\d+)?/")


def parse_mcpelife_version(url):
    m = re.search(r"/minecraft(?:-pe)?-(\d+(?:-\d+)*)/?$", url)
    if not m:
        return ""
    return norm_ver(m.group(1).replace("-", "."))


MCPELIFE_HOST = "https://mcpelife.com"
MCPELIFE_LIST_RE = re.compile(
    r"https://mcpelife\.com/(?:download/)?minecraft(?:-pe)?-\d+(?:-\d+)+/")
MCPELIFE_INDEX_TTL = 3600
MCPELIFE_PAGE_TTL = 30 * 86400


def _ml_slug(path):
    return re.sub(r"[^0-9a-zA-Z]+", "_", path).strip("_")[:150]


def ml_page(cdir, path, ttl):
    """MCPELIFE 页面缓存（gzip 存盘：单页 ~200KB，几千页不压缩会吃掉近 1GB）。"""
    p = cdir / (_ml_slug(path) + ".html.gz")
    if p.exists() and time.time() - p.stat().st_mtime < ttl:
        try:
            return gzip.decompress(p.read_bytes()).decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            pass
    html = curl_html(MCPELIFE_HOST + "/" + path.lstrip("/"), compressed=True)
    if html:
        p.write_bytes(gzip.compress(html.encode("utf-8")))
    return html


def sync_mcpelife():
    """MCPELIFE：/download/ 索引分 37 页（实测 691 个版本页），版本页再分 download/N/ 子页，每页 1 个 dl 直链。"""
    log("mcpelife: index")
    cdir = CACHE / "mcpelife"
    cdir.mkdir(parents=True, exist_ok=True)
    first = ml_page(cdir, "download/", MCPELIFE_INDEX_TTL)
    urls = set(MCPELIFE_LIST_RE.findall(first))
    total_pages = max([int(n) for n in re.findall(r"/download/page/(\d+)/", first)] or [1])
    for n in range(2, total_pages + 1):
        urls |= set(MCPELIFE_LIST_RE.findall(ml_page(cdir, f"download/page/{n}/", MCPELIFE_INDEX_TTL)))
    log(f"mcpelife: {total_pages} index pages, {len(urls)} version pages")

    # 索引页会漏：站点 Yoast sitemap 里有 3 个版本页没进 /download/ 索引
    # （minecraft-pe-1-17-0-56 / 1-18-10-21 / 1-21-50-30），必须按 sitemap 补齐
    try:
        sm_urls = set()
        idx_xml = curl_html("https://mcpelife.com/sitemap_index.xml") or ""
        for smu in re.findall(r"<loc>([^<]+)</loc>", idx_xml):
            if "sitemap" not in smu or smu.rstrip("/").endswith("sitemap_index.xml"):
                continue
            xml = curl_html(smu) or ""
            sm_urls |= set(MCPELIFE_LIST_RE.findall(xml))
        fresh = {u for u in sm_urls if u not in urls}
        if fresh:
            log(f"mcpelife: sitemap adds {len(fresh)} pages: {sorted(fresh)[:5]}")
        urls |= sm_urls
    except Exception as e:  # noqa: BLE001
        log(f"mcpelife: sitemap FAIL {str(e)[:100]}")
    log(f"mcpelife: {len(urls)} pages after sitemap")

    store = {}
    count = 0
    lock = __import__("threading").Lock()
    stats = {"subpages": 0, "empty": 0, "noapk": 0}

    def crawl(vurl):
        nonlocal count
        ver = parse_mcpelife_version(vurl)
        if not ver:
            return
        base = vurl[len(MCPELIFE_HOST):].lstrip("/")
        hub = ml_page(cdir, base, MCPELIFE_PAGE_TTL)
        subs = sorted({int(x) for x in re.findall(re.escape(vurl) + r"download/(\d+)/", hub)})
        found = []
        if subs:
            for n in subs[:20]:
                ph = ml_page(cdir, f"{base}download/{n}/", MCPELIFE_PAGE_TTL)
                with lock:
                    stats["subpages"] += 1
                found.extend(re.findall(r'https?://[^"\']+\.apk[^"\']*', ph))
        else:
            found = re.findall(r'https?://[^"\']+\.apk[^"\']*', hub)   # 老版本可能直接挂在正文
        found = sorted(set(found))
        if not found:
            with lock:
                stats["empty"] += 1
            return
        # 页面的发布日期（WordPress article:published_time）就是这个来源站标注的日期，
        # 2026-10-28 前没解析，导致只靠 MCPELIFE 的版本「版本库更新时间」永远是「—」。
        pm = re.search(r'article:published_time"\s+content="(\d{4}-\d{2}-\d{2})', hub or "")
        released = pm.group(1) if pm else ""
        with lock:
            v = merge_version(store, "android", ver, "release", released, "mcpelife",
                              meta={"page": vurl})
            # 页面每个下载卡带 abis + 体积（原始 999MB / 去音乐 670MB / x86 1023MB…），
            # 按架构取第一张卡的体积，别用全页最大值（会串到 x86/克隆版上）
            arch_size, first_size = {}, None
            for blk in (hub or "").split("newmc-file-card")[1:]:
                am = re.search(r"abis&quot;:\[&quot;([A-Za-z0-9_\-]+)&quot;\]", blk)
                zm = re.search(r">([0-9]+(?:\.[0-9]+)?) (MB|GB)<", blk)
                if not zm:
                    continue
                sz = parse_size(f"{zm.group(1)} {zm.group(2)}")
                if first_size is None:
                    first_size = sz
                if am:
                    arch_size.setdefault(am.group(1), sz)
            for u in found:
                low = u.lower()
                arch = ("arm64-v8a" if "arm64" in low or "v8a" in low else
                        "armeabi-v7a" if "v7a" in low or "armeabi" in low else
                        "x86" if "x86" in low else "")
                add_offer(v, offer("mcpelife", "MCPELIFE · APK 直链", u, kind="direct",
                                   arch=arch, scope="file",
                                   size=arch_size.get(arch) or first_size,
                                   note="MCPELIFE"))
                count += 1

    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(crawl, sorted(urls)))
    log(f"mcpelife: {len(store)} versions, {count} offers "
        f"({stats['subpages']} subpages, {stats['empty']} no-apk pages)")
    return "mcpelife", store


# ---------------------------------------------------------------- NullAtom
NULLATOM_API = "https://res.nullatom.com/api/fetch"
# 2026-10-29：repo.res.nullatom.com 的「直链」会掐连接（用户反馈 closed 连接），
# 本站不再给该主机的文件直链，统一导向**原出处的文件页** https://res.nullatom.com<path>
# （Nuxt 页面，页内有原子资源自己的下载按钮）。不要把资源库主机写回 repo.
NULLATOM_SITE = "https://res.nullatom.com"


def nullatom_page(path):
    """原子资源库的文件 / 目录页（原出处）。带空格的文件名要百分号编码。"""
    return NULLATOM_SITE + quote(str(path or ""), safe="/")


def nullatom_list(path):
    return http_json(NULLATOM_API, cache_key="nullatom/" + path.strip("/").replace("/", "_") + ".json",
                     max_age=1800, method="POST", data=json.dumps({"path": path}),
                     headers={"Content-Type": "application/json"})


def sync_nullatom():
    """NullAtom 原子资源：/api/fetch 目录树 + 原站文件页（iOS IPA / UWP / Android）。"""
    log("nullatom: tree")
    stores = {"android": {}, "ios": {}, "windows": {}}
    count = 0
    directories = {}
    specs = [
        ("/Minecraft/Android", "android", "", "release"),
        ("/Minecraft/Android/x64_v8a", "android", "", "release"),
        ("/Minecraft/iOS", "ios", "", "release"),
        ("/Minecraft/UWP", "windows", "", "release"),
        ("/Minecraft/UWP/Beta", "windows", "", "beta"),
    ]
    for path, dev, arch, ch in specs:
        try:
            j = nullatom_list(path)
        except Exception as e:  # noqa: BLE001
            log(f"nullatom: {path} fail {str(e)[:80]}")
            raise RuntimeError(f"nullatom: incomplete directory {path}") from e
        directories[path] = j
        if j.get("code") != 200:
            log(f"nullatom: {path} code {j.get('code')}")
            raise RuntimeError(f"nullatom: incomplete directory {path}")
        for it in j.get("list") or []:
            name = str(it.get("name") or "")
            low = name.lower()
            # .eappx = 商店加密包（UWP 1.12–1.17 的四个体积包就是这种），同属合法安装包
            if not low.endswith((".apk", ".ipa", ".appx", ".eappx", ".msix", ".msixvc")):
                continue
            try:
                size = int(it.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            if 0 < size < 1_000_000:      # placeholder stubs seen upstream
                continue
            fpath = str(it.get("path") or "")
            raw = re.sub(r"\.(apk|ipa|appx|eappx|msix|msixvc)$", "", name, flags=re.I)
            # NullAtom 的 Windows Beta 包名带 Beta_ 前缀（Beta_1.19.35.0.Appx），
            # 以前因为「版本号必须以数字开头」被整批跳过（16 个）
            ch_local = ch
            mb = re.match(r"^beta[_\-\s]+", raw, flags=re.I)
            if mb:
                raw = raw[mb.end():]
                ch_local = "beta"
            # /Android/x64_v8a 里的包名带 _64（26.20.4_64.apk = 26.20.4 的 64 位包），
            # 目录/位宽不证明 ABI；保留 ambiguous 依据，版本键只剥位宽后缀。
            variant = ""
            mvar = re.search(r"_(nomusic)$", raw, flags=re.I)
            if mvar:                      # 1.20.0.01_64_nomusic.apk = 1.20.0.01 的无音乐版
                variant = "无音乐版"
                raw = raw[:mvar.start()]
            raw = re.sub(r"_(?:64|32)$", "", raw)   # 先剥变体名再剥位宽后缀
            ver = norm_ver(game_ver(raw)) if dev == "windows" else norm_ver(raw)
            if not re.match(r"^\d", ver):
                continue
            # created_at 是文件进入该归档的时间，属于「上游来源站标注的日期」；
            # 以前一律不传，iOS/UWP 里有 210+ 个版本因此没有「版本库更新时间」。
            created = str(it.get("created_at") or "")[:10]
            v = merge_version(stores[dev], dev, ver, ch_local, created, "nullatom",
                              meta={"raw": raw, "page": "https://res.nullatom.com/Minecraft"})
            add_offer(v, offer("nullatom", "NullAtom · 原站页面"
                               + (f" · {variant}" if variant else ""),
                               nullatom_page(fpath),
                               kind="site", arch=arch, size=size or None, scope="file",
                               note="去原子资源库下载"))
            count += 1
    # UWP 侧载证书：/Minecraft/UWP/Others 里是各版本配套的 .cer / .pfx / .pvk。
    # 只对外挂公开证书（.cer）—— .pfx / .pvk 含私钥，不提供下载，避免传播密钥。
    try:
        others = nullatom_list("/Minecraft/UWP/Others")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("nullatom: incomplete certificate directory") from e
    if others.get("code") != 200:
        raise RuntimeError("nullatom: invalid certificate directory")
    directories["/Minecraft/UWP/Others"] = others
    cert_count = 0
    for it in others.get("list") or []:
        name = str(it.get("name") or "")
        if not name.lower().endswith(".cer"):
            continue
        raw_ver = re.sub(r"\.cer$", "", name, flags=re.I)
        cands = [raw_ver, norm_ver(raw_ver), norm_ver(game_ver(raw_ver))]
        target = next((stores["windows"].get(c) for c in cands if stores["windows"].get(c)), None)
        if target is None:
            continue
        add_offer(target, offer("nullatom", "NullAtom · 侧载证书",
                                nullatom_page(it.get("path")),
                                kind="site", scope="file",
                                size=int(it.get("size") or 0) or None,
                                note="去原子资源库下载证书（.cer，公开证书）"))
        cert_count += 1
    if cert_count:
        log(f"nullatom: 挂载 {cert_count} 个 UWP 安装证书")

    log(f"nullatom: {sum(len(v) for v in stores.values())} versions, {count} offers")
    from source_repair_archives import apply
    docs = {dev: {"versions": list(store.values()), "directories": []} for dev, store in stores.items()}
    repaired, _ = apply(docs, {"nullatom": {"complete": True, "directories": directories}})
    return "nullatom", {dev: {v["v"]: v for v in doc["versions"]} for dev, doc in repaired.items()}



# ---------------------------------------------------------------- BMCLAPI resources
BMCL = "https://bmclapi2.bangbang93.com"


def sync_bmcl_resources():
    """抓取 BMCLAPI 全部资源列表：Forge / NeoForge / OptiFine / LiteLoader。"""
    log("bmclapi: resources")
    out = {"generated": datetime.now(timezone.utc).isoformat(), "forge": [], "neoforge": [],
           "optifine": [], "liteloader": [], "java": {"ok": False, "note": "/java/list 返回 403"},
           "authlib": {"homepage": BMCL + "/mirrors/authlib-injector"}}
    # Forge: paginate 100/page
    offset = 0
    while offset < 20000:
        j = http_json(f"{BMCL}/forge/list/{offset}/100",
                      cache_key=f"bmcl/forge_{offset}.json", max_age=1800)
        if not isinstance(j, list) or not j:
            break
        for it in j:
            out["forge"].append({
                "mcversion": it.get("mcversion") or "",
                "version": it.get("version") or "",
                "build": it.get("build"),
                "url": f"{BMCL}/forge/download/{it.get('build')}",
            })
        offset += len(j)
        if len(j) < 100:
            break
    # NeoForge: iterate MC versions that have forge builds (NeoForge starts at 1.20.2)
    mc_versions = sorted({x["mcversion"] for x in out["forge"]})
    for mc in mc_versions:
        try:
            j = http_json(f"{BMCL}/neoforge/list/{quote(mc)}",
                          cache_key=f"bmcl/neoforge_{mc}.json", max_age=1800)
        except Exception:
            continue
        if not isinstance(j, list):
            continue
        for it in j:
            path = it.get("installerPath") or ""
            raw = it.get("rawVersion") or ""
            ver = it.get("version") or ""
            mc = it.get("mcversion") or mc
            if not path:
                if raw.startswith(mc + "-"):
                    path = f"/maven/net/neoforged/forge/{raw}/forge-{raw}-installer.jar"
                elif ver:
                    path = f"/maven/net/neoforged/neoforge/{ver}/neoforge-{ver}-installer.jar"
            out["neoforge"].append({
                "mcversion": mc,
                "version": ver,
                "raw": raw,
                "url": (BMCL + path) if path else "",
            })
    # OptiFine
    try:
        of = http_json(f"{BMCL}/optifine/versionList", cache_key="bmcl/optifine.json", max_age=1800)
        for it in of or []:
            mc, typ, patch = it.get("mcversion") or "", it.get("type") or "", it.get("patch") or ""
            out["optifine"].append({
                "mcversion": mc, "type": typ, "patch": patch,
                "filename": it.get("filename") or "",
                "forge": it.get("forge") or "",
                "url": f"{BMCL}/optifine/{quote(mc)}/{quote(typ)}/{quote(patch)}",
            })
    except Exception as e:  # noqa: BLE001
        log(f"bmclapi: optifine fail {str(e)[:80]}")
    # LiteLoader
    try:
        ll = http_json(f"{BMCL}/liteloader/list", cache_key="bmcl/liteloader.json", max_age=1800)
        for it in ll or []:
            b = it.get("build") or {}
            out["liteloader"].append({
                "mcversion": it.get("mcversion") or "",
                "version": b.get("version") or "",
                "file": b.get("file") or "",
                "url": f"{BMCL}/liteloader/download?version={quote(str(b.get('version') or ''))}"
                       f"&mcversion={quote(str(it.get('mcversion') or ''))}",
            })
    except Exception as e:  # noqa: BLE001
        log(f"bmclapi: liteloader fail {str(e)[:80]}")

    # Fabric / Quilt：官方 meta 给加载器与安装器，jar 走各自 maven（BMCLAPI 不镜像这两个）
    for key, meta, maven_base, name, home in (
        ("fabric", "https://meta.fabricmc.net/v2", "https://maven.fabricmc.net", "Fabric", "https://fabricmc.net/"),
        ("quilt", "https://meta.quiltmc.org/v3", "https://maven.quiltmc.org/repository/release", "Quilt", "https://quiltmc.org/"),
    ):
        def _mvn_url(mvn):
            try:
                g, a, v = str(mvn).split(":")
            except ValueError:
                return ""
            return f"{maven_base}/{g.replace('.', '/')}/{a}/{v}/{a}-{v}.jar"
        try:
            loaders = http_json(f"{meta}/versions/loader",
                                cache_key=f"modloaders/{key}_loader.json", max_age=6 * 3600) or []
            insts = http_json(f"{meta}/versions/installer",
                              cache_key=f"modloaders/{key}_installer.json", max_age=6 * 3600) or []
            out[key] = {
                "name": name, "homepage": home, "api": f"{meta}/versions/loader",
                "loader": [{"version": x.get("version") or "", "stable": bool(x.get("stable")),
                            "build": x.get("build"),
                            "url": _mvn_url(x.get("maven"))} for x in loaders if x.get("version")],
                "installer": [{"version": x.get("version") or "", "stable": bool(x.get("stable")),
                               "url": x.get("url") or _mvn_url(x.get("maven"))} for x in insts if x.get("version")],
            }
            log(f"{key}: loader={len(out[key]['loader'])} installer={len(out[key]['installer'])}")
        except Exception as e:  # noqa: BLE001
            log(f"{key}: FAIL {str(e)[:100]}")
            out[key] = {"name": name, "homepage": home, "loader": [], "installer": [], "error": str(e)[:200]}

    # Iris Shaders：官方 GitHub Releases（文件名 iris-<版本>+mc<MC>.jar）
    # nav 的「模组和光影加载器」里唯一还没收的官方站（2026-10-28 用户要求按导航补齐）。
    iris = []
    gh_headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    tok = ""
    try:
        m = re.search(r"oauth_token:\s*(\S+)", (Path.home() / ".config/gh/hosts.yml").read_text(encoding="utf-8"))
        tok = m.group(1) if m else ""
    except Exception:                                  # noqa: BLE001
        tok = ""
    if tok:
        gh_headers["Authorization"] = f"Bearer {tok}"
    for page in range(1, 6):
        try:
            rel = http_json(f"https://api.github.com/repos/IrisShaders/Iris/releases"
                            f"?per_page=100&page={page}",
                            cache_key=f"modloaders/iris_{page}.json", max_age=24 * 3600,
                            headers=gh_headers) or []
        except Exception as e:                         # noqa: BLE001
            log(f"iris p{page}: FAIL {str(e)[:80]}")
            break
        if not isinstance(rel, list) or not rel:
            break
        for item in rel:
            for asset in item.get("assets") or []:
                name = str(asset.get("name") or "")
                # Iris 的文件名有三代格式（1.16/1.18 时代与现在不同），都要认：
                #   iris-1.7.3+mc1.21.jar / iris-mc1.16.5-1.2.7.jar /
                #   iris-mc1.18.2-1.2.4-build.38.jar / iris-and-sodium-mc1.16.5-1.1.2+build.4.jar
                mm = re.fullmatch(r"iris-([\d.]+)\+mc([\w.\-]+)\.jar", name, re.I)
                variant = ""
                if mm:
                    mcver, ver = mm.group(2), mm.group(1)
                else:
                    mm = re.fullmatch(r"iris-and-sodium-mc([\w.\-]+?)-([\d.]+)"
                                      r"(?:\+build\.(\d+))?\.jar", name, re.I)
                    if mm:
                        mcver, ver = mm.group(1), mm.group(2)
                        variant = f"iris+sodium" + (f" · build {mm.group(3)}" if mm.group(3) else "")
                    else:
                        mm = re.fullmatch(r"iris-mc([\w.\-]+?)-([\d.]+)"
                                          r"(-build\.\d+|-pre|-rc\d+(?:-\w+)?)?\.jar", name, re.I)
                        if not mm:
                            continue
                        mcver, ver = mm.group(1), mm.group(2)
                        variant = (mm.group(3) or "").lstrip("-")
                iris.append({"mcversion": mcver, "version": ver, "variant": variant,
                             "tag": str(item.get("tag_name") or ""),
                             "filename": name, "size": asset.get("size"),
                             "url": asset.get("browser_download_url") or ""})
        if len(rel) < 100:
            break
    out["iris"] = iris
    log(f"iris: {len(iris)} 个构建")

    p = DATA / "resources.json"
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    log("bmclapi: forge=%d neoforge=%d optifine=%d liteloader=%d fabric=%d quilt=%d iris=%d -> %s" %
        (len(out["forge"]), len(out["neoforge"]), len(out["optifine"]), len(out["liteloader"]),
         len((out.get("fabric") or {}).get("loader") or []), len((out.get("quilt") or {}).get("loader") or []),
         len(iris), p))
    return out


# ---------------------------------------------------------------- MCARC static archive
MCARC_STATIC = "https://mcarc.github.io"


def mcarc_static_branches():
    h = curl_html(MCARC_STATIC + "/") or ""
    return sorted(set(re.findall(r'href="((?:\./|/)?(?:Android|Windows|iOS)[^"]*/)"', h)))


def parse_mcarc_branch(html):
    parts = re.split(r"<h2[^>]*>(.*?)</h2>", html, flags=re.S)
    out = []
    for title, body in zip(parts[1::2], parts[2::2]):
        ver = re.sub(r"<[^>]+>", "", __import__("html").unescape(title)).strip().rstrip("¶").strip()
        if not ver or not re.match(r"^\d", ver):
            continue
        items = []
        for u in re.findall(r'href="(https?://[^"]+)"', body):
            low = u.lower()
            if "sharepoint.com" in low and "0hqk5-my" in low:
                prov = "OneDrive（minecraftarchive）"
            elif "sharepoint.cn" in low:
                prov = "OneDrive 世纪互联"
            elif "1drv.ms" in low:
                prov = "OneDrive"
            elif "123pan" in low:
                prov = "123云盘"
            elif "pan.quark" in low:
                prov = "夸克网盘"
            elif "pan.baidu" in low:
                prov = "百度网盘"
            elif "guangya" in low:
                prov = "光鸭网盘"
            elif "xunlei" in low:
                prov = "迅雷网盘"
            else:
                continue
            items.append((prov, u))
        if items:
            out.append((ver, items))
    return out


def sync_mcarc_static():
    # Complete HTML snapshot only; adapter owns DOM/arch/variant/raw evidence.
    from source_repair_static import collect, apply
    snapshot = collect(BASE, fetch=curl_html)
    documents, report = apply({}, snapshot)
    stores = {dev: {v["v"]: v for v in doc["versions"]}
              for dev, doc in documents.items()}
    for dev in ("android", "ios", "windows"):
        stores.setdefault(dev, {})
    log(f"mcarc_static: {report['retained_urls']} URLs; "
        f"{report['pending_identity_records']} source-only identities pending")
    return "mcarc_static", stores


# ---------------------------------------------------------------- merge & save
def load_existing(device):
    p = DATA / f"{device}.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


WIKI_CHANNELS = {}
# 「构建号 → 正式发布名」映射（scripts/wiki_release_builds.py 生成）
WIKI_REL_BUILDS = {}


def load_wiki_release_builds():
    """基岩版平台构建号归属表：{构建号: 发布名}。

    Android / Windows 的安装包是带构建号的四段号（1.20.30.02 / 1.19.3101.0），而
    Wiki 的正式版清单只有发布名（1.20.30）。只比对完整版本号与「前两段」永远命不中，
    四段号就会一直保留上游的「测试版」标注（实测 335 个 Android 正式版被标成测试版，
    1.20 页 67 个版本里 0 个正式版）。这张表由正式版词条的 infobox `|internal=` 与
    词条重定向生成，是硬信号；表里没有的号保持原标注，不猜。
    """
    p = DATA / "wiki_release_builds.json"
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    flat = doc.get("_all") or {}
    return {norm_ver(k): v for k, v in flat.items()}


def load_wiki_dev():
    """中文 Wiki「开发版本」页的测试版清单（每轮同步前由 scripts/wiki_dev.py 刷新）。

    这份清单有两个用处，缺一不可：
    1) 归类：老版本（0.17.0.x 这种）上游常标成 release，只有 wiki 的
       「父版本/测试版本」页能证明它是测试版；
    2) **不许并进正式版**：merge_release_aliases 会把「末段是构建号」的条目并进
       基础版本（0.16.1.0→0.16.1），而 0.17.0.1/0.17.0.2 是 1.0.0 的独立测试版本
       （wiki 有独立词条），并进去就等于把两个版本删掉了（用户 2026-10-27 投诉）。
       把这类名字放进 test 集合，merge_release_aliases 就会跳过它们。
    """
    p = DATA / "wiki_dev.json"
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return doc.get("builds") or {}


def load_wiki_channels():
    p = DATA / "wiki_channels.json"
    if not p.exists():
        return {}
    try:
        w = json.loads(p.read_text(encoding="utf-8")).get("bedrock") or {}
    except Exception:
        return {}
    # 键也要过 norm_ver，否则 1.16.1.03 这类带前导零的 wiki 版本永远匹配不上
    test = {norm_ver(k): val for k, val in (w.get("test") or {}).items()}
    releases = {norm_ver(x) for x in (w.get("release") or [])}
    # 英文 Wiki 的 dev 页只解析现代命名（Bedrock Edition Preview/Beta），
    # 0.x 时代的「携带版」测试版全没进去；用中文 Wiki 开发版本页补齐。
    for ver in load_wiki_dev():
        test.setdefault(norm_ver(ver), "beta")
    return {"test": test, "release": releases}


def wiki_channel(ver):
    """Minecraft Wiki 归类（Bedrock）：preview/beta/release，未知返回 ''。"""
    if not WIKI_CHANNELS:
        return ""
    test = WIKI_CHANNELS.get("test") or {}
    if ver in test:
        return test[ver]
    rel = WIKI_CHANNELS.get("release") or set()
    parts = str(ver).split(".")
    base = ".".join(parts[:2]) if len(parts) >= 2 else ver
    if ver in rel or base in rel:
        return "release"
    # 平台安装包的四段构建号（1.20.30.2 / 1.21.130.3）：靠正式版词条 infobox 的
    # |internal= 与词条重定向建立的映射判定，命不中就不下结论（保持上游标注）。
    if ver in WIKI_REL_BUILDS:
        return "release"
    return ""


def apply_wiki_channels(doc):
    """Use the wiki record as the authority for release vs test, keeping upstream label."""
    if not WIKI_CHANNELS:
        return 0
    fixed = 0
    for v in doc.get("versions") or []:
        w = wiki_channel(v["v"])
        if not w:
            continue
        v.setdefault("meta", {})["wiki"] = w
        ours = v.get("channel")
        if (ours == "release") != (w == "release"):
            v["meta"]["upstream_channel"] = ours
            v["channel"] = w
            fixed += 1
    return fixed


def merge_previous(dev, doc, failed):
    """Keep last-good data for sources that failed this run."""
    if not failed:
        return doc
    old = load_existing(dev)
    if not old:
        return doc
    cur = {v["v"]: v for v in doc["versions"]}
    for ov in old.get("versions") or []:
        if not any(s in failed for s in ov.get("sources", [])):
            continue
        # 只搬本轮没跑/失败的来源，别把本轮重跑来源的旧链接一起带回来
        keep_offers = [o for o in (ov.get("offers") or []) if o.get("source") in failed]
        t = cur.get(ov["v"])
        if t is None:
            if not keep_offers:
                continue
            cp = dict(ov)
            cp["offers"] = keep_offers
            cp["offer_count"] = len(keep_offers)
            cp["providers"] = sorted({o["provider"] for o in keep_offers})
            cp["sources"] = sorted({o.get("source") for o in keep_offers if o.get("source")})
            cur[ov["v"]] = cp
            continue
        seen = {(o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
                for o in t["offers"]}
        for o in ov.get("offers") or []:
            k = (o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
            if o["source"] in failed and k not in seen:
                seen.add(k)
                t["offers"].append(o)
        t["sources"] = sorted(set(t["sources"]) | {o.get("source") for o in keep_offers if o.get("source")})
        t["offer_count"] = len(t["offers"])
        t["providers"] = sorted({o["provider"] for o in t["offers"]})
        if not t.get("notes") and ov.get("notes"):
            t["notes"] = ov["notes"]
    doc["versions"] = sorted(cur.values(), key=lambda x: (x.get("released") or "", sort_key(x["v"])), reverse=True)
    if "spectro" in failed and old.get("directories"):
        doc["directories"] = old["directories"]
    return doc


def _spectro_target(versions, d):
    """星月目录挂载目标：先按 release 列表里的精确版，再按分支号前缀（26 / 1.21.130）。

    不再退回「同大版本最新版」——那会把整个大版本几十个分支目录堆到一个版本上。
    """
    def vkey(x):
        return [int(n) for n in re.findall(r"\d+", x)[:5]]

    by_v = {v["v"]: v for v in versions}
    rel = [r for r in (d.get("releases") or []) if r in by_v]
    if rel:
        return by_v[max(rel, key=vkey)], "release"
    branch = str(d.get("branch") or d.get("v") or "").strip()
    if branch:
        cands = [x for x in versions if x["v"] == branch or x["v"].startswith(branch + ".")]
        if cands:
            return max(cands, key=lambda x: vkey(x["v"])), "branch"
    return None, None


def spectro_release_list(text):
    """星月 release 字段 → 版本号列表（去掉 (+1)/(+2) 这类备注，按出现顺序去重）。"""
    out = []
    for part in re.split(r"[,，]", str(text or "")):
        p = re.sub(r"[（(][^）)]*[）)]", "", part).strip()
        if re.fullmatch(r"\d+(?:\.\d+)+", p):
            out.append(norm_ver(p))
    return list(dict.fromkeys(out))


def load_wiki_dates():
    """{dev: {版本: 游戏发布时间}}：wiki_dates.json + 版本记录日期（覆盖所有发布名）。"""
    out = {dev: {} for dev in ("android", "ios", "windows")}
    p = DATA / "wiki_dates.json"
    if p.exists():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            doc = {}
        for dev in out:
            out[dev].update(doc.get(dev) or {})
    rp = DATA / "wiki_record_dates.json"
    if rp.exists():
        try:
            rec = (json.loads(rp.read_text(encoding="utf-8")) or {}).get("dates") or {}
        except Exception:
            rec = {}
        for ver, item in rec.items():
            if not isinstance(item, dict):
                continue
            for dev in out:
                if item.get(dev):
                    out[dev].setdefault(ver, item[dev])
    return out


def add_spectro_release_versions(dev, store, dirs, dates):
    """星月整分支目录覆盖到、但所有其它来源都没有条目的**正式版**：补建条目。

    iOS 最明显：Wiki 的版本记录里 1.16.200 / 1.21.130 / 26.20 / 26.44 … 都发布过，但
    MCDL 的 iOS 清单只到 26.3、NullAtom 的 IPA 归档只到 1.26.52，于是这些版本在站内
    **整条缺席**（2026-10-29 交叉核对发现 39 个）。星月的分支目录里确实装着它们，所以按
    目录覆盖范围补建条目并挂上「整分支目录」链接。

    只补 wiki 认定的正式版（WIKI_CHANNELS.release），测试构建不在此列——那些由
    wiki_dev.json 的占位条目负责。
    """
    rel = WIKI_CHANNELS.get("release") or set()
    added = 0
    for d in dirs or []:
        offers = [o for o in (d.get("offers") or []) if o.get("url")]
        if not offers:
            continue
        covered = [v for v in spectro_release_list(d.get("release")) if v in rel]
        if not covered:
            continue
        if len(covered) > 1:
            note = f"整分支目录 {covered[0]}–{covered[-1]}（非单文件）"
        else:
            note = f"整分支目录 {covered[0]}（非单文件）"
        for ver in covered:
            if ver in store:
                continue
            v = merge_version(store, dev, ver, "release",
                              (dates or {}).get(ver, ""), "spectro")
            seen = {(x.get("url") or "") for x in v["offers"]}
            for o in offers:
                if o["url"] in seen:
                    continue
                oo = dict(o)
                variant = (o.get("note") or "").strip()
                if variant:
                    oo["provider"] = f'{o.get("provider") or "星月"} · {variant}'
                oo["note"] = note
                oo["kind"] = "directory"
                oo["scope"] = "directory"
                v["offers"].append(oo)
                seen.add(o["url"])
            added += 1
    return added


def attach_spectro_dirs(doc, dirs):
    """星月分支目录挂到该分支最新精确版，标注为整分支目录。"""
    versions = doc.get("versions") or []
    for d in dirs or []:
        if not d.get("offers"):
            continue
        target, _how = _spectro_target(versions, d)
        if not target:
            continue
        rel = d.get("releases") or []
        branch = str(d.get("branch") or "").strip()
        if len(rel) > 1:
            note = f"整分支目录 {rel[0]}–{rel[-1]}（非单文件）"
        elif rel:
            note = f"整分支目录 {rel[0]}（非单文件）"
        elif branch:
            note = f"整分支目录 {branch} 系列（非单文件）"
        else:
            note = "整分支目录（非单文件）"
        for o in d.get("offers") or []:
            if not o.get("url"):
                continue
            if any(x.get("url") == o["url"] for x in target["offers"]):
                continue
            oo = dict(o)
            variant = (o.get("note") or "").strip()
            if variant:
                oo["provider"] = f'{o.get("provider") or "星月"} · {variant}'
            oo["note"] = note
            oo["kind"] = "directory"
            oo["scope"] = "directory"
            target["offers"].append(oo)
            if "spectro" not in target["sources"]:
                target["sources"].append("spectro")




def _days_between(a, b):
    try:
        d1 = datetime.strptime(str(a)[:10], "%Y-%m-%d")
        d2 = datetime.strptime(str(b)[:10], "%Y-%m-%d")
    except Exception:
        return None
    return abs((d1 - d2).days)


_BUILD_URL_RE = re.compile("1-([0-9]{1,2})-([0-9]{1,3})-([0-9]{1,3})(?![0-9])")


def build_from_offers(v):
    """从网盘分享路径里解析真实构建号。

    mcdwei 的 OneDrive 路径写成 `/s/1-26-60-4v8`（1.26.60.4 + 架构后缀 v7/v8），
    而它的版本名只有平台版本（`26.60`）；MCARC 直接用 `version_all` 给 1.26.60.4。
    不归一就会让同一个发布落成两条卡片（26.60 与 26.60.4，来源被拆成 2+1）。
    """
    out = set()
    for o in v.get("offers") or []:
        m = _BUILD_URL_RE.search(o.get("url") or "")
        if m:
            out.add("1." + ".".join(m.groups()))
    return out


def canon_build(build):
    """`1.26.60.4` → `26.60.4`（2026 起站点把 1.26 写成 26），并归一前导零。"""
    parts = [str(int(p)) for p in str(build).split(".") if p.isdigit()]
    if len(parts) > 2 and parts[0] == "1" and parts[1] == "26":
        parts = parts[1:]
    return ".".join(parts)


def _absorb_build(target, child, versions):
    """把 child 条目的来源/链接并进 target，并从 versions 里移除 child。"""
    m = versions.get(child)
    if not m or m is target:
        return False
    if (m.get("released") or "") > (target.get("released") or ""):
        target["released"] = m["released"]
        if (m.get("fsrc") or {}).get("released"):
            target.setdefault("fsrc", {})["released"] = m["fsrc"]["released"]
    for s in m.get("sources") or []:
        if s not in target["sources"]:
            target["sources"].append(s)
    for k, val in (m.get("meta") or {}).items():
        target.setdefault("meta", {}).setdefault(k, val)
    seen = {(o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
            for o in target.get("offers") or []}
    for o in m.get("offers") or []:
        key = (o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
        if key in seen:
            continue
        seen.add(key)
        target.setdefault("offers", []).append(o)
    versions.pop(child, None)
    return True


def merge_release_aliases(versions):
    """同一次发布的两种写法合成一条。

    MCDownload / MCAPPX 用平台版本（1.21.114 / 26.52），MCAPKS / 星月 / MCARC 用
    构建号（1.21.114.1 / 26.52.3），于是同一发布各站一条 —— 页面出现两张卡片，
    其中一张没有 mcdwei。这里把构建号条目并进平台版本条目（Minecraft Wiki 也用
    这个命名），链接/来源/meta 取并集，构建号记在 meta.merged_builds。

    没带构建号、但网盘路径里能读出构建号的（mcdwei / mcpelife 的 `/s/1-26-60-4v8`），
    统一改成构建号那条（`26.60` → `26.60.4`）。这一步修的就是「26.60 显示 2 个来源、
    26.60.4 显示 1 个来源」——两条本来是同一个发布。
    """
    if not versions:
        return versions

    # 1) 平台版本名 + 网盘路径里的真实构建号 → 归到构建号条目（构建号更精确，且
    #    MCDL/MCAPKS/MCARC 都用它；直接并进平台版本名会让 26.44.3 这类条目消失）。
    for name in list(versions.keys()):
        v = versions.get(name)
        if not v or (v.get("meta") or {}).get("source_repair_windows") or v.get("channel") != "release":
            continue
        builds = {b for b in (canon_build(x) for x in build_from_offers(v))
                  if b.startswith(name + ".")}
        if len(builds) != 1:
            continue
        build = builds.pop()
        other = versions.get(build)
        if other is not None:
            if other.get("channel") != "release":
                continue
            if _absorb_build(other, name, versions):
                other.setdefault("meta", {})["aliases"] = sorted(
                    set(other["meta"].get("aliases") or []) | {name})
        else:
            v["v"] = build
            v.setdefault("meta", {})["renamed_from"] = name
            versions[build] = v
            versions.pop(name, None)

    by = dict(versions)
    # wiki 的 release 名就是「平台版本」（1.21.132 / 26.52），带构建号的写法是它的子串：
    # 1.21.132.1 / 26.52.3。按最长的 wiki 名做前缀归组，不能用固定段数（26.x 是 2 段基础号）。
    wiki_test = WIKI_CHANNELS.get("test") or {}
    groups = {}
    for name, v in versions.items():
        if (v.get("meta") or {}).get("source_repair_windows") or v.get("channel") != "release" or name in wiki_test:
            continue
        parts = str(name).split(".")
        if len(parts) < 3:
            continue
        base = ".".join(parts[:-1])          # 末段是构建号：0.16.1.0→0.16.1、26.52.3→26.52
        if base not in versions:
            continue
        tail = parts[-1]
        close = (_days_between(versions[base].get("released"), v.get("released")) or 99) <= 5
        if close or (tail.isdigit() and int(tail) <= 10):
            groups.setdefault(base, []).append(name)
    for base, names in groups.items():
        target = by.get(base)
        if not target or target.get("channel") != "release":
            continue
        # 只在「同一次发布」时合并：两边都得有可解析日期且相差 ≤5 天。
        # 预览构建（1.16.200.53 这类）常被上游标成 release，日期却早几十天，必须挡住。
        base_date = target.get("released")

        def _same_release(name):
            # MineBBS(MCDL) 自己把构建号当独立版本发布时，不要并进基础版本：
            # 用户要求「图上的 26.44.3 也要能查到」，并进去就只剩一条聚合卡片。
            if any(o.get("source") == "mcdl" for o in (by[name].get("offers") or [])):
                return False
            d = _days_between(base_date, by[name].get("released"))
            if d is not None and d <= 5:
                return True
            # 上游日期缺失（很多来源给「未知」）时，用构建号特征兜底：
            # 正式版构建号 ≤20（1.21.114.1 / 26.52.3 / 1.16.100.4），
            # 预览版是 .20~.70（1.16.200.53 / 1.21.130.28），不能并。
            tail = str(name).split(".")[-1]
            return tail.isdigit() and int(tail) <= 10

        names = [n for n in names if n == base or _same_release(n)]
        if len(names) <= 1:
            continue
        builds = []
        for n in names:
            if n == base:          # 目标条目本身不参与合并，别把它 pop 掉
                continue
            m = by.get(n)
            if not m:
                continue
            builds.append(n)
            if (m.get("released") or "") > (target.get("released") or ""):
                target["released"] = m["released"]
                if (m.get("fsrc") or {}).get("released"):
                    target.setdefault("fsrc", {})["released"] = m["fsrc"]["released"]
            for s in m["sources"]:
                if s not in target["sources"]:
                    target["sources"].append(s)
            for k, val in m["meta"].items():
                target["meta"].setdefault(k, val)
            seen = {(o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
                    for o in target["offers"]}
            for o in m["offers"]:
                key = (o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
                if key in seen:
                    continue
                seen.add(key)
                target["offers"].append(o)
            versions.pop(n, None)
        if builds:
            target["meta"]["merged_builds"] = sorted(set(builds))
    return versions



def build_device(dev, store, dirs_extra, stats):
    versions = {}
    for _, v in store.items():
        ver = v["v"]
        if ver not in versions:
            versions[ver] = {
                "v": v["v"], "device": dev, "channel": v["channel"],
                "channels": list(v["channels"]), "released": v["released"],
                "notes": v["notes"], "meta": dict(v["meta"]),
                "fsrc": dict(v.get("fsrc") or {}),
                "sources": list(v["sources"]), "offers": [],
            }
        t = versions[ver]
        t["channels"] = sorted(set(t["channels"]) | set(v["channels"]))
        prio = {"release": 6, "beta": 5, "preview": 4, "snapshot": 3, "old": 2, "directory": 1}
        if prio.get(v["channel"], 0) > prio.get(t["channel"], 0):
            t["channel"] = v["channel"]
        if v["released"] > t["released"]:
            t["released"] = v["released"]
            if (v.get("fsrc") or {}).get("released"):
                t.setdefault("fsrc", {})["released"] = v["fsrc"]["released"]
        if not t["notes"] and v["notes"]:
            t["notes"] = v["notes"]
            if (v.get("fsrc") or {}).get("notes"):
                t.setdefault("fsrc", {})["notes"] = v["fsrc"]["notes"]
        for s in v["sources"]:
            if s not in t["sources"]:
                t["sources"].append(s)
        for k, val in v["meta"].items():
            if k == "source_repair_windows":
                t["meta"].setdefault(k, {}).update(val)
            else:
                t["meta"].setdefault(k, val)
        seen = {(x["source"], x["provider"], x["arch"], x["kind"], x["url"], x["note"]) for x in t["offers"]}
        for o in v["offers"]:
            key = (o["source"], o["provider"], o["arch"], o["kind"], o["url"], o["note"])
            if key not in seen:
                seen.add(key)
                t["offers"].append(o)

    # 教育版不做「发布别名合并」：26.32 与 26.32.1 是上游并列的两次发布，
    # 末段 ≤10 的规则会把 26.32.1 吞进 26.32，丢掉一个真实构建。
    if dev != "java" and dev not in ("edu_uwp", "edu_win32"):
        # 合并前先按 wiki 校正渠道：预览/测试构建被上游标成 release 时，
        # 会被 merge_release_aliases 误当成「同一次发布的构建号」吞掉（实测 1.21 161→50）。
        for _v in versions.values():
            _w = wiki_channel(_v["v"])
            if _w and _w != _v.get("channel"):
                _v.setdefault("meta", {})["upstream_channel"] = _v.get("channel")
                _v["channel"] = _w
        merge_release_aliases(versions)
    versions = {k: v for k, v in versions.items() if v["offers"]
                or (v.get("meta") or {}).get("mcappx_lost")
                or (v.get("meta") or {}).get("mcappx_unconfirmed")}
    for v in versions.values():
        v.pop("_seen", None)
        v["major"] = major_for(dev, v["v"])
        # 版本体积取众数：重打包站（MCPELIFE 999MB）不该盖过官方包（722MB）；
        # 众数相同则取最大值。
        _sz = {}
        for o in v["offers"]:
            s = o.get("size")
            if isinstance(s, int) and s > 0:
                _sz[s] = _sz.get(s, 0) + 1
        v["size"] = (max(_sz.items(), key=lambda kv: (kv[1], kv[0]))[0] if _sz else None)
        v["offer_count"] = len(v["offers"])
        v["providers"] = sorted({o["provider"] for o in v["offers"]})
        # newest source timestamp for source stats
        for o in v["offers"]:
            stats.setdefault("source_versions", {}).setdefault(o["source"], set()).add(dev + ":" + v["v"])

    arr = sorted(versions.values(), key=lambda x: (x["released"], sort_key(x["v"])), reverse=True)
    dirs = dirs_extra.get(dev, [])
    return {
        "device": dev,
        "name": DEVICES[dev],
        "generated": datetime.now(timezone.utc).isoformat(),
        "versions": arr,
        "directories": dirs,
    }


def retain_fastmirror(java_store, previous):
    """Retain known mirror metadata; never probe package URLs during refresh."""
    retained = 0
    by_version = {version['v']: version for version in java_store.values()}
    for version in previous.get("versions", []):
        target = by_version.get(version["v"])
        if target is None:
            continue
        for old in version.get("offers", []):
            if old.get("source") == "fastmirror":
                add_offer(target, dict(old))
                retained += 1
    return retained


def finish_source_sync(base, *, defer_repair=False):
    if not defer_repair:
        from source_refresh import refresh
        refresh(base, base / "repairs/plan.json")


def require_selected_source(stats, selected):
    status = stats["source_status"].get(selected)
    if selected != "all" and status is not None and not status.get("ok"):
        raise RuntimeError("Source collection failed: " + selected + ": " + status.get("error", "unknown"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="all")
    ap.add_argument("--limit", type=int, default=0, help="limit MCAPKS versions (test)")
    ap.add_argument("--defer-repair", action="store_true",
                    help="Batch runner performs the mandatory complete repair after all sources")
    args = ap.parse_args()
    only = args.only
    if only == "ganquan":
        import ganquan_source
        report = ganquan_source.refresh(BASE)
        log("ganquan: complete public-v1 sync " + json.dumps(report, ensure_ascii=False))
        return
    t0 = time.time()

    catalog_path = DATA / "catalog.json"
    prev_sources = {}
    if catalog_path.exists():
        try:
            prev_sources = {s["key"]: s for s in
                            json.loads(catalog_path.read_text(encoding="utf-8")).get("sources", [])}
        except Exception:
            prev_sources = {}
    WIKI_CHANNELS.update(load_wiki_channels())
    WIKI_REL_BUILDS.update(load_wiki_release_builds())

    stores = {"java": {}, "android": {}, "ios": {}, "windows": {},
              "edu_uwp": {}, "edu_win32": {}, "stardew": {}}
    dirs_extra = {"java": [], "android": [], "ios": [], "windows": [],
                  "edu_uwp": [], "edu_win32": [], "stardew": []}
    stats = {"source_status": {}}

    ran = set()

    def run(name, fn, dev_map=None):
        ran.add(name)
        try:
            res = fn()
            if name == "spectro":
                for d, arr in res[1].items():
                    dirs_extra[d].extend(arr)
                stats["source_status"][name] = {"ok": True, "items": sum(len(v) for v in res[1].values())}
            elif name in ("mcdl", "mcdwei"):
                src, per_dev = res
                for dev in per_dev:
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            elif name == "xiaobu":
                src, per_dev = res
                # iOS 也要写回：小布有 avail.ios 的版本会发 ipa 源站入口，
                # 只 merge android/windows 会让这部分条目永远进不了 ios.json。
                for dev in ("android", "ios", "windows"):
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            elif name == "ganquan":
                src, per_dev = res
                for dev in ("android", "windows", "ios"):
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            elif name == "mcarc_static":
                src, per_dev = res
                for dev in ("android", "ios", "windows"):
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            elif name == "mcappx_edu":
                src, per_dev = res
                for dev in ("edu_uwp", "edu_win32"):
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            elif name == "nullatom":
                src, per_dev = res
                for dev in ("android", "ios", "windows"):
                    stores[dev].update({f"{name}:{k}": v for k, v in per_dev.get(dev, {}).items()})
                stats["source_status"][name] = {"ok": True,
                                                "items": sum(len(v) for v in per_dev.values())}
            else:
                src, store = res
                dev = dev_map or src
                stores[dev].update({f"{name}:{k}": v for k, v in store.items()})
                stats["source_status"][name] = {"ok": True, "items": len(store)}
            log(f"{name}: OK")
        except Exception as e:  # noqa: BLE001
            log(f"{name}: FAIL {e}")
            traceback.print_exc()
            stats["source_status"][name] = {"ok": False, "error": str(e)[:300]}

    if only in ("all", "mojang"):
        run("mojang", sync_mojang, "java")
        # Mirror package availability probing is retired. Preserve existing
        # literal offers without issuing HEAD requests against game packages.
        if stores["java"]:
            retained = retain_fastmirror(stores["java"], load_existing("java") or {})
            log(f"fastmirror: retained {retained} known offers; package probes disabled")
    if only in ("all", "mcdl"):
        run("mcdl", sync_mcdl)
    if only in ("all", "mcdwei"):
        run("mcdwei", sync_mcdwei)
    if only in ("all", "mcapks"):
        run("mcapks", lambda: sync_mcapks(args.limit), "android")
    if only in ("all", "mcappx"):
        run("mcappx", sync_mcappx, "windows")
    if only in ("all", "mcappx_edu"):
        run("mcappx_edu", sync_mcappx_edu)
    if only in ("all", "spectro"):
        run("spectro", sync_spectro)
    if only in ("all", "mcarc"):
        run("mcarc", sync_mcarc, "android")
    if only in ("all", "xiaobu"):
        run("xiaobu", sync_xiaobu)
    if only in ("all", "iaarchive"):
        run("iaarchive", sync_iaarchive, "android")
    if only in ("all", "gdklinks"):
        run("gdklinks", sync_gdklinks, "windows")
    if only in ("all", "ipaarchive"):
        run("ipaarchive", sync_ipaarchive, "ios")
    if only in ("all", "ganquan"):
        run("ganquan", sync_ganquan)
    if only in ("all", "mcpelife"):
        run("mcpelife", sync_mcpelife, "android")
    if only in ("all", "nullatom"):
        run("nullatom", sync_nullatom)
    if only in ("all", "stardew"):
        run("stardew", sync_stardew, "stardew")
    if only in ("all", "mcarc_static"):
        run("mcarc_static", sync_mcarc_static)
    if only in ("all", "bmclresources"):
        try:
            sync_bmcl_resources()
        except Exception as e:  # noqa: BLE001
            log(f"bmclapi: resources FAIL {str(e)[:200]}")

    catalog_devices = {}
    wiki_dates = load_wiki_dates()
    for dev in DEVICES:
        extra = add_spectro_release_versions(dev, stores[dev],
                                             dirs_extra.get(dev, []),
                                             wiki_dates.get(dev) or {})
        if extra:
            log(f"{dev}: 星月目录补建 {extra} 个正式版条目（其它来源缺席）")
        doc = build_device(dev, stores[dev], dirs_extra, stats)
        keep = {s for s in ALL_SOURCES
                if s not in ran or not stats["source_status"].get(s, {}).get("ok")}
        doc = merge_previous(dev, doc, keep)
        attach_spectro_dirs(doc, dirs_extra.get(dev, []))
        REAL = ("direct", "share", "link", "directory", "updateid", "page", "site")
        # page/site 也要留：只有「版本页 / 原帖 / 源站入口」链接的版本同样是爬到的链接，
        # 直接丢掉等于整条消失（小布 2026-10-26 起只给源站入口）
        doc["versions"] = [v for v in doc["versions"]
                           if any(o.get("kind") in REAL for o in v["offers"])
                           # 上游标「已丢失 / 未发布待证实」的版本没有 offer，也要留条目走占位卡
                           or (v.get("meta") or {}).get("mcappx_lost")
                           or (v.get("meta") or {}).get("mcappx_unconfirmed")]
        fixed = apply_wiki_channels(doc) if dev in ("android", "ios", "windows") else 0
        if fixed:
            log(f"{dev}: wiki reclassified {fixed} versions")
        # Preserve previous data if this run produced nothing for that device
        if not doc["versions"] and not doc["directories"]:
            old = load_existing(dev)
            if old:
                log(f"{dev}: no new data, keeping previous snapshot")
                doc = old
        p = DATA / f"{dev}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        majors = {}
        for v in doc["versions"]:
            m = majors.setdefault(v["major"], {"major": v["major"], "count": 0,
                                               "latest": v["v"], "latest_release": "",
                                               "sources": set()})
            m["count"] += 1
            for s in v["sources"]:
                m["sources"].add(s)
            if v["channel"] == "release" and not m["latest_release"]:
                m["latest_release"] = v["v"]
        latest = next((v["v"] for v in doc["versions"] if v["channel"] == "release"), "")
        rel_pool = [v for v in doc["versions"] if v["channel"] == "release"]
        confirmed = [v for v in rel_pool if (v.get("meta") or {}).get("wiki") == "release"]
        if confirmed:
            rel_pool = confirmed
        real = [v for v in rel_pool
                if any(o.get("kind") in ("direct", "share", "link") for o in v.get("offers", []))]
        if real:
            rel_pool = real
        if rel_pool:
            latest = max(rel_pool, key=lambda v: ([int(n) for n in re.findall(r"\d+", v["v"])[:4]],
                                                  v.get("released") or ""))["v"]
        latest_any = doc["versions"][0]["v"] if doc["versions"] else ""
        catalog_devices[dev] = {
            "name": DEVICES[dev],
            "count": len(doc["versions"]),
            "directory_count": len(doc["directories"]),
            "latest_release": latest,
            "latest_any": latest_any,
            "majors": sorted(
                [{**m, "sources": sorted(m["sources"])} for m in majors.values()],
                key=lambda x: sort_key(x["major"]), reverse=True),
        }
        log(f"{dev}: {len(doc['versions'])} versions, {len(doc['directories'])} directories, "
            f"{len(majors)} majors -> {p}")

    # source stats
    src_counts = {}
    for dev in DEVICES:
        doc = json.loads((DATA / f"{dev}.json").read_text(encoding="utf-8"))
        for v in doc["versions"]:
            for o in v["offers"]:
                src_counts.setdefault(o["source"], set()).add(dev + ":" + v["v"])
        for d in doc["directories"]:
            for o in d["offers"]:
                src_counts.setdefault(o["source"], set()).add(dev + ":dir:" + d["v"])

    SOURCES = [
        ("mojang", "Mojang Piston", "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"),
        ("mcdl", "MineBBS · MCDL", "https://mc.minebbs.com"),
        ("mcdwei", "MCDownload（mcd.wei.qzz.io）", "https://mcd.wei.qzz.io"),
        ("mcapks", "MCAPKS（苦力怕论坛）", "https://mcapks.net"),
        ("mcappx", "MCAPPX", "https://www.mcappx.com"),
        ("mcappx_edu", "MCAPPX · 教育版", "https://www.mcappx.com/education-uwp/"),
        ("spectro", "星月 Minecraft 版本库", "https://www.spectrollay.com/minecraft_repository"),
        ("mcarc", "MCARC / zihao_il 动态版本库", "https://bbk.endyun.ltd/main"),
        ("xiaobu", "小布のMC版本库", "https://mcdl.xbu.hk"),
        ("ganquan", "甘泉版本库", "https://mc.mcsc.top/resources/bedrock"),
        ("mcpelife", "MCPELIFE", "https://mcpelife.com"),
        ("nullatom", "NullAtom 原子资源", "https://res.nullatom.com/Minecraft"),
        ("bmclapi", "BMCLAPI 镜像", "https://bmclapi2.bangbang93.com"),
        ("fastmirror", "FastMirror 无极镜像", "https://www.fastmirror.net"),
        ("mcarc_static", "MCARC 旧版归档", "https://mcarc.github.io"),
        ("iaarchive", "互联网档案馆 · MCPE 归档", "https://archive.org/details/minecraft-bedrock-edition"),
        ("gdklinks", "MCBED Archiver GDK 链接库", "https://github.com/MinecraftBedrockArchiver/GdkLinks"),
        ("ipaarchive", "iOS IPA 归档（GitHub Releases）", "https://github.com/YoVariable/minecraft_ios/releases"),
        ("stardew", "星露谷版本库", STARDEW_HOME),
    ]
    sources = []
    for key, name, home in SOURCES:
        st = stats["source_status"].get(key)
        if key == "bmclapi":
            st = stats["source_status"].get("mojang")
        prev = prev_sources.get(key, {})
        if st is None:  # source not part of this partial run: carry last known status
            ok = prev.get("ok", False)
            err = prev.get("error", "")
            last = prev.get("last_sync") or datetime.now(timezone.utc).isoformat()
        else:
            ok = st.get("ok", False)
            err = st.get("error", "")
            last = datetime.now(timezone.utc).isoformat()
        sources.append({
            "key": key, "name": name, "homepage": home,
            "ok": ok, "error": err,
            "count": len(src_counts.get(key, set())),
            "last_sync": last,
        })
    external = [
        {"key": "mcsc", "name": "甘泉版本库", "homepage": "https://mc.mcsc.top",
         "note": "基岩版公开 v1 API，逐页核对版本记录与各平台下载入口。"},
        {"key": "mcversions", "name": "MCVersions", "homepage": "https://mcversions.net",
         "note": "Java 版本清单外链。"},
        {"key": "omniarchive", "name": "Omniarchive",
         "homepage": "https://omniarchive.net",
         "note": "Java 历史版本归档外链。"},
    ]
    catalog = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(time.time() - t0, 1),
        "devices": catalog_devices,
        "sources": sources,
        "external": external,
    }
    (DATA / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    log(f"catalog: {json.dumps({k: v['count'] for k, v in catalog_devices.items()})}")
    require_selected_source(stats, only)
    finish_source_sync(BASE, defer_repair=args.defer_repair)
    log(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
