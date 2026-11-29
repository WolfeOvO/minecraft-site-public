#!/usr/bin/env python3
"""猫盘（cloud.nyan.run，Cloudreve v4）· MineBBS 的 MCDL 账号分享源。

用户 2026-10-29 要求：「猫盘其实是 Cloudreve，分享用户主页里有猫盘所有 MC 版本分享，
仔细爬数据后加到版本库（MineBBS 源）」。

数据路径（全部匿名可读，2026-10-29 实测）：

  GET /api/v4/user/shares/dNxTv?page_size=50&order_direction=desc&next_page_token=…
      → 该账号全部分享（cursor 分页，当前 446 条）
  GET /api/v4/file?uri=cloudreve://<share>@share[/<path>]
      → 分享内文件/目录（含 name/size/type/path），目录可递归

写回 data/{android,ios,windows}.json：offer.source="mcdl"（与 MineBBS MCDL 同一个
来源站页签）、provider="猫盘" 或 "猫盘 · <变体>"、arch 按文件名 v7a/v8a/x64/x86/arm64、
size 用真实字节数。

子目录分享用深链 `https://cloud.nyan.run/s/<id>?path=<urlquote(路径)>`，匿名可直接
进到该版本目录（「安卓版」那条大分享 pa6Cl 里有 1500+ 文件、按 正式版/测试版 分目录，
不给深链读者根本找不到）。

规则：
- 只挂到**站内已存在**的版本条目；对不上的一律不建新版本（避免编造版本号），记入
  data/catpan_stats.json 的 unmatched 供人工核对。
- 版本号按「文件名优先、分享名兜底」，规范化去掉前导零（1.16.20.03 → 1.16.20.3）。
  Windows 的 Appx 内部号要还原成发布号：第三段 X → X//100 . X%100
  （1.21.3003.0 → 1.21.30.3）；4 段内部号本身（0.132.0.0）也作为候选。
- 已有同 URL 的猫盘 offer 且 arch 为空时**原地补全**（arch/size/变体），不重复造按钮。
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

BASE = Path("/data/minecraft-sources")
DATA = BASE / "data"
CACHE = BASE / "cache" / "catpan"
USER_ID = "dNxTv"
API = "https://cloud.nyan.run/api/v4"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

SHARES_TTL = 6 * 3600          # 分享列表 6 小时
TREE_TTL = 30 * 86400          # 单条分享的文件树（内容基本不变）30 天
MAX_DEPTH = 4                  # 目录递归深度上限

V = r"\d+\.\d+(?:\.\d+){0,3}"
APK_RE = re.compile(r"(" + V + r")")
APPX_A = re.compile(
    r"Microsoft\.Minecraft(?:\w+)?_(?P<iv>\d+(?:\.\d+){2,3})_(?P<arch>x64|x86|arm64|arm)"
    r"(?:__[^.]*)?\.(?i:appx|appxbundle|msix|msixvc)$", re.I)
APPX_B = re.compile(
    r"Minecraft-Preview-(?P<ver>" + V + r")-(?P<arch>x64|x86|arm64|arm)\.(?i:appx)$", re.I)

VARIANT_WORDS = ("原版（有验证）", "精简（去验证）", "共存（去验证）", "原版", "精简", "共存", "修改")
VARIANT_FILE = ("新共存版", "共存版", "共存", "精简版", "精简", "原版", "修改", "去验证", "无签名")

DEV_FILES = ("android", "ios", "windows")
ARCH_OF = {"v8a": "arm64-v8a", "v7a": "armeabi-v7a", "x86": "x86",
           "arm64": "arm", "arm": "arm", "x64": "x64"}

log_lock = threading.Lock()


def log(msg):
    with log_lock:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- HTTP

def api_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as exc:                                  # noqa: BLE001
            last = exc
            time.sleep(1.0 * (i + 1))
    return {"code": -1, "msg": str(last)}


def list_shares():
    """该账号的全部分享（cursor 分页）。"""
    out, token, page = [], "", 0
    while True:
        q = {"page_size": 50, "order_direction": "desc"}
        if token:
            q["next_page_token"] = token
        d = api_json(f"{API}/user/shares/{USER_ID}?" + urllib.parse.urlencode(q))
        if d.get("code") != 0:
            raise RuntimeError(f"分享列表失败: {d.get('msg')}")
        data = d.get("data") or {}
        items = data.get("shares") or []
        out.extend(items)
        page += 1
        token = (data.get("pagination") or {}).get("next_token") or ""
        if not items or not token:
            break
        time.sleep(0.25)
    return out


def list_dir(share_id, path=""):
    """列目录：必须跟完 cursor 分页。

    默认每页只回 100 项（`max_page_size` 才是 2000），大目录（安卓版→正式版这种）
    不翻页就只能看到前 100 个，后面几百个安装包会被当成「不存在」。
    """
    out, token = [], ""
    while True:
        uri = f"cloudreve://{share_id}@share"
        if path:
            uri += "/" + urllib.parse.quote(path, safe="/")
        q = "page_size=2000&uri=" + urllib.parse.quote(uri, safe="")
        if token:
            q += "&next_page_token=" + urllib.parse.quote(token, safe="")
        d = api_json(f"{API}/file?{q}")
        if d.get("code") != 0:
            return None if not out else out
        data = d.get("data") or {}
        out.extend(data.get("files") or [])
        token = (data.get("pagination") or {}).get("next_token") or ""
        if not token:
            break
        time.sleep(0.05)
    return out


def walk_share(share_id, path="", depth=0, acc=None):
    """递归展开一条分享，返回 [{name,size,type,path}]（path 是分享内绝对路径）。"""
    if acc is None:
        acc = []
    files = list_dir(share_id, path)
    time.sleep(0.1)
    if files is None:
        return acc
    for f in files:
        full = urllib.parse.unquote(f.get("path") or "").replace(
            f"cloudreve://{share_id}@share", "")
        acc.append({"name": f.get("name"), "size": f.get("size"),
                    "type": f.get("type"), "path": full})
        if f.get("type") == 1 and depth + 1 < MAX_DEPTH:
            walk_share(share_id, (path + "/" if path else "") + (f.get("name") or ""),
                       depth + 1, acc)
    return acc


# ---------------------------------------------------------------- 抓取（带缓存）

def load_cache(path, ttl):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if time.time() - d.get("ts", 0) < ttl:
            return d.get("value")
    except Exception:                                             # noqa: BLE001
        pass
    return None


def save_cache(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"ts": time.time(), "value": value},
                                     ensure_ascii=False), encoding="utf-8")


def crawl(refresh=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    shares = None if refresh else load_cache(CACHE / "shares.json", SHARES_TTL)
    if not shares:
        log("拉取分享列表…")
        shares = list_shares()
        save_cache(CACHE / "shares.json", shares)
        log(f"分享列表 {len(shares)} 条")
    else:
        log(f"分享列表命中缓存：{len(shares)} 条")

    trees, todo = {}, []
    for s in shares:
        c = CACHE / "tree" / f"{s['id']}.json"
        if not refresh:
            v = load_cache(c, TREE_TTL)
            if v is not None:
                trees[s["id"]] = v
                continue
        todo.append(s)
    if todo:
        log(f"展开 {len(todo)} 条分享的文件树…")

        def one(s):
            files = walk_share(s["id"])
            save_cache(CACHE / "tree" / f"{s['id']}.json", files)
            return s["id"], files

        with ThreadPoolExecutor(max_workers=4) as ex:
            for i, (sid, files) in enumerate(ex.map(one, todo), 1):
                trees[sid] = files
                if i % 40 == 0:
                    log(f"  文件树 {i}/{len(todo)}")
    return shares, trees


# ---------------------------------------------------------------- 解析

def canon(v):
    """1.16.20.03 → 1.16.20.3（逐段去前导零）。"""
    return ".".join(str(int(p)) if p.isdigit() else p
                    for p in str(v).split(".") if p != "")


def win_candidates(iv):
    """Appx 内部版本号 → 发布号候选。1.21.3003.0 → [1.21.30.3, 1.21.30, 1.21.3003.0]。"""
    p = iv.split(".")
    out = []
    if len(p) >= 3 and p[2].isdigit():
        k, patch = divmod(int(p[2]), 100)
        base = f"{p[0]}.{p[1]}.{k}"
        out.append(f"{base}.{patch}" if patch else base)
        out.append(base)
    out.append(iv)
    return out


VARIANT_DIR_RE = re.compile(
    r"^(原版|精简|共存|共存版|修改|去验证|无验证|无签名)(（[^）]*）|\([^)]*\))?$")


def variant_of(name, path):
    parts = [x for x in (path or "").split("/") if x]
    for p in reversed(parts):
        # 变体目录名原样保留（「精简（去音乐）」「原版（未破解）」「共存版（破解）」都要照抄）
        if p in VARIANT_WORDS or VARIANT_DIR_RE.match(p):
            return p
    for k in VARIANT_FILE:
        if k in name:
            return k
    return ""


def deep_url(share_url, path):
    """分享内文件 → 深链（目录里才加 ?path=，根目录直接用分享地址）。"""
    d = "/".join([x for x in (path or "").split("/") if x][:-1])
    if not d:
        return share_url
    return share_url + "?path=" + urllib.parse.quote("/" + d)


def share_prio(share_name):
    """0 = 专用分享（名字是版本号或安装包名）；1 = 汇总容器（如「安卓版」大目录）。

    同一版本两者都有时只用专用分享，避免同一批文件在页面上出现两遍。
    """
    n = (share_name or "").strip()
    if re.match(r"^\d+\.\d", n):
        return 0
    if re.search(r"\.(apk|apks|ipa|appx|zip|phar)$", n, re.I) or "Minecraft" in n:
        return 0
    return 1


MAX_DIR_ITEMS = 20   # 目录里直接摊着几十上百个安装包 = 猫盘账号总列表，只做核对，不当下载入口


def _dir_counts(files):
    """每个目录直接包含多少项（文件 + 子目录）。用来判断「深链能不能直达这个版本」。"""
    c = Counter()
    for f in files or []:
        p = f.get("path") or ""
        if "@share" in p:
            p = p.split("@share", 1)[1]
        segs = [x for x in p.split("/") if x]
        c["/".join(segs[:-1])] += 1
    return c


def parse(shares, trees):
    recs, skip = [], Counter()
    counts = {sid: _dir_counts(files) for sid, files in (trees or {}).items()}
    for s in shares:
        files = trees.get(s["id"]) or []
        for f in files:
            if f.get("type") != 0:
                continue
            n = f.get("name") or ""
            low = n.lower()
            path = f.get("path") or ""
            if "@share" in path:                       # 旧缓存里存的是完整 cloudreve:// URI
                path = path.split("@share", 1)[1]
            dev = ver = None
            arch, alts = "", []
            if low.endswith((".apk", ".apks")):
                if "minecraft-education" in low:
                    skip["教育版 Android（未收录平台）"] += 1
                    continue
                m = APK_RE.search(n)
                if not m:
                    skip["apk 无版本号"] += 1
                    continue
                dev, ver = "android", m.group(1)
                for k, a in (("v8a", "arm64-v8a"), ("v7a", "armeabi-v7a"), ("x86", "x86")):
                    if k in low:
                        arch = a
                        break
            elif low.endswith(".ipa"):
                m = APK_RE.search(n)
                if not m:
                    skip["ipa 无版本号"] += 1
                    continue
                dev, ver = "ios", m.group(1)
            elif low.endswith((".appx", ".appxbundle", ".msix", ".msixvc")):
                m = APPX_A.search(n)
                if m:
                    dev = "windows"
                    arch = ARCH_OF.get(m.group("arch").lower(), m.group("arch").lower())
                    cands = win_candidates(m.group("iv"))
                    ver, alts = cands[0], cands[1:]
                else:
                    m = APPX_B.search(n)
                    if not m:
                        skip["Appx 未识别命名"] += 1
                        continue
                    dev, ver = "windows", m.group("ver")
                    arch = ARCH_OF.get(m.group("arch").lower(), m.group("arch").lower())
            else:
                key = low.rsplit(".", 1)[-1] if "." in low else "无扩展名（说明文件）"
                skip[key] += 1
                continue
            if re.match(r"^\d+\.\d", s.get("name") or ""):
                alts.append(s["name"])
            parent = "/".join([x for x in path.split("/") if x][:-1])
            dir_n = counts.get(s["id"], {}).get(parent, 0)
            dir_name = parent.split("/")[-1] if parent else ""
            # 直达 = 分享根就是这一版 / 目录本身就是版本号 / 目录不大（只摊着这一版的包）
            direct = (not parent) or dir_n <= MAX_DIR_ITEMS or (
                bool(dir_name) and canon(dir_name) == canon(ver))
            recs.append({
                "device": dev, "ver": canon(ver),
                "alts": [canon(a) for a in alts],
                "arch": arch, "variant": variant_of(n, path),
                "file": n, "size": f.get("size") or 0,
                "url": deep_url(s["url"], path),
                "share": s["id"], "share_name": s.get("name"),
                "prio": share_prio(s.get("name")),
                "path": path, "created_at": s.get("created_at"),
                "dir_n": dir_n, "parent": parent, "direct": direct,
            })
    return recs, skip


# ---------------------------------------------------------------- 合并

def major_for(dev, v):
    """与 sync.py / gen 的 major 口径一致（26.* 归 26.x）。"""
    m = re.match(r"^(\d+)\.x$", v)
    if m:
        return v
    m = re.match(r"^(\d+)\.(\d+)", v)
    if not m:
        return "其他"
    a, b = int(m.group(1)), int(m.group(2))
    if a == 26:
        return "26.x"
    return f"{a}.{b}"


def make_offer(rec):
    """猫盘 offer：只给**能直达该版本**的条目，账号总列表不进页面。

    用户 2026-10-30 明确：「这个大猫盘列表是让你核对用的，不是让你直接拿来当总目录」。
    猫盘账号里 `安卓版 / 正式版` 那种摊着几十上百项的大目录，深链只能落到目录本身，
    读者点了也找不到这一版——这类只进核对清单（mega_dir），不出按钮。版本的猫盘下载
    入口以 MineBBS MCDL 下载页给的通道为准（scripts/sync.py 解析 redirect）。
    """
    if not rec.get("direct", True):
        return None
    provider = "猫盘"
    if rec["variant"]:
        provider += " · " + rec["variant"]
    note = "MCDL 猫盘分享 · " + (rec["share_name"] or "")
    return {
        "source": "mcdl", "provider": provider, "kind": "share",
        "url": rec["url"], "arch": rec["arch"],
        "size": rec["size"] or None,
        "checksum_type": "", "checksum": "", "scope": "file",
        "note": note, "password": "",
    }


def share_id_of(url):
    m = re.search(r"cloud\.nyan\.run/s/([A-Za-z0-9]+)", url or "")
    return m.group(1) if m else None


def _is_catpan(o):
    return (o.get("source") == "mcdl"
            and (o.get("provider") or "").startswith("猫盘"))


def merge(doc, recs, alias, live_shares):
    """把记录并进 doc['versions']；alias 是 (release → 唯一构建) 的兜底表。

    猫盘 offer 由本脚本**独占管理**：凡是指向本轮仍在线分享的猫盘 offer 一律先移除，
    再按本轮记录重建——结果只取决于上游数据，不取决于上一轮状态，改标签口径
    （例如把变体目录名「精简（去音乐）」原样保留）时不会留下旧标签的重复按钮，
    也不会出现「先补 arch 再补回通用」的抖动。指向已删除分享的历史猫盘 offer 保持不动。
    """
    idx = {canon(v["v"]): v for v in doc["versions"]}
    stats = Counter()
    unmatched = []
    mega = []          # 只进核对清单：猫盘账号总列表里的条目，不出下载按钮
    touched = set()
    per_ver = defaultdict(list)
    for r in recs:
        target = idx.get(r["ver"])
        if target is None:
            for a in r["alts"]:
                target = idx.get(a)
                if target is not None:
                    break
        if target is None:
            b = alias.get(r["ver"])          # 发布名 → 唯一构建（1.4.2 → 1.4.2.0）
            if b:
                target = idx.get(canon(b))
        if target is None:
            stats["未匹配"] += 1
            unmatched.append({"device": r["device"], "ver": r["ver"],
                              "file": r["file"], "share": r["share_name"]})
            continue
        per_ver[id(target)].append((target, r))

    for _, pairs in per_ver.items():
        target = pairs[0][0]
        # 专用分享（名字是版本号/安装包名）优先：同一版本只要有一个专用分享，
        # 就不再重复挂「安卓版」这种汇总目录里的副本。
        if any(r["prio"] == 0 for _, r in pairs):
            pairs = [(t, r) for t, r in pairs if r["prio"] == 0]
        # 期望列表：同一 URL 上「通用(arch 空)」与某个具体架构记录字节数完全相同的，
        # 是同一个文件的两条记录（MCDL 常同时传一份带 v8a 后缀和一份不带的），只留后者。
        archful = {(r["url"], r["size"]) for _, r in pairs if r["arch"] and r["size"]}
        want, seen = [], set()
        for _, r in sorted(pairs, key=lambda x: (x[1]["url"], x[1]["arch"])):
            if not r["arch"] and r["size"] and (r["url"], r["size"]) in archful:
                stats["重复文件"] += 1
                continue
            o = make_offer(r)
            if o is None:
                # 账号总列表里的大目录条目：只做核对，不出按钮（用户 2026-10-30 口径）
                stats["仅核对（账号总列表）"] += 1
                mega.append({"device": r["device"], "ver": r["ver"], "file": r["file"],
                             "share": r["share_name"], "dir": r["parent"],
                             "items": r["dir_n"]})
                continue
            key = (o["url"], o["arch"], o["provider"])
            if key in seen:
                stats["重复文件"] += 1
                continue
            seen.add(key)
            want.append(o)

        offers = target.setdefault("offers", [])
        keep = [o for o in offers
                if not (_is_catpan(o) and share_id_of(o.get("url")) in live_shares)]
        removed = len(offers) - len(keep)
        have = {(o.get("url"), o.get("arch") or "", o.get("provider") or "")
                for o in keep if _is_catpan(o)}
        new = [o for o in want if (o["url"], o["arch"], o["provider"]) not in have]
        final = keep + new
        if final == offers and "mcdl" in (target.get("sources") or []):
            stats["无变化"] += 1
            continue
        target["offers"] = final
        stats["移除旧"] += removed
        stats["新增"] += len(new)
        src = target.setdefault("sources", [])
        if "mcdl" not in src:
            src.append("mcdl")
        target["major"] = major_for(target.get("device"), target["v"])
        sizes = Counter(o["size"] for o in target["offers"]
                        if isinstance(o.get("size"), int) and o["size"] > 0)
        target["size"] = (max(sizes.items(), key=lambda kv: (kv[1], kv[0]))[0]
                          if sizes else target.get("size"))
        target["offer_count"] = len(target["offers"])
        target["providers"] = sorted({o["provider"] for o in target["offers"]
                                      if o.get("provider")})
        touched.add(target["v"])
    return stats, unmatched, touched, mega


def sweep_big_dirs(doc, big_dirs):
    """清掉历史遗留的「大目录」猫盘按钮。

    merge() 只处理本轮仍有记录的版本；某一版这轮没匹配到文件时，上一轮挂在
    `安卓版 / 正式版` 这类大目录上的旧按钮会留下来。这里按目录项数做一次全局清扫。
    用户 2026-10-30：账号总列表只做核对，不能当下载入口。
    """
    removed = 0
    for v in doc.get("versions") or []:
        offers = v.get("offers") or []
        keep = []
        for o in offers:
            u = o.get("url") or ""
            m = re.search(r"cloud\.nyan\.run/s/([A-Za-z0-9]+)", u)
            if not m or not _is_catpan(o):
                keep.append(o)
                continue
            p = re.search(r"\?path=([^&]*)", u)
            path = urllib.parse.unquote(p.group(1)).lstrip("/") if p else ""
            if (m.group(1), path) in big_dirs:
                removed += 1
                continue
            keep.append(o)
        if len(keep) != len(offers):
            v["offers"] = keep
            v["offer_count"] = len(keep)
            v["providers"] = sorted({o["provider"] for o in keep if o.get("provider")})
            sizes = Counter(o["size"] for o in keep
                            if isinstance(o.get("size"), int) and o["size"] > 0)
            if sizes:
                v["size"] = max(sizes.items(), key=lambda kv: (kv[1], kv[0]))[0]
    return removed


def main(argv):
    refresh = "--refresh" in argv
    dry = "--dry-run" in argv
    only = None
    for i, a in enumerate(argv):
        if a == "--only" and i + 1 < len(argv):
            only = argv[i + 1]

    shares, trees = crawl(refresh=refresh)
    recs, skip = parse(shares, trees)
    nfiles = sum(len(v or []) for v in trees.values())
    log(f"分享 {len(shares)} 条 / 展开条目 {nfiles} / 可归类文件 {len(recs)}"
        f"（{dict(Counter(r['device'] for r in recs))}）")
    log(f"跳过：{dict(skip)}")

    # 发布名 → 唯一构建（1.4.2 → 1.4.2.0，1.2.11 → 1.2.11.4）；
    # 同一发布有多个构建时不猜，交给人工。
    alias = {}
    try:
        wb = json.loads((DATA / "wiki_release_builds.json").read_text(encoding="utf-8"))
        rev = defaultdict(set)
        for build, rel in (wb.get("_all") or {}).items():
            rev[rel].add(build)
        alias = {rel: next(iter(b)) for rel, b in rev.items() if len(b) == 1}
    except Exception as exc:                                      # noqa: BLE001
        log(f"!! wiki_release_builds 不可用：{exc}")

    # 账号总列表（大目录）→ 只做核对：{(分享, 目录路径)}
    big_dirs = set()
    for sid, files in (trees or {}).items():
        for parent, n in _dir_counts(files).items():
            if n <= MAX_DIR_ITEMS:
                continue
            dirname = parent.split("/")[-1] if parent else ""
            if dirname and re.fullmatch(V, dirname):
                continue                      # 版本号目录不算
            big_dirs.add((sid, parent))

    total = Counter()
    unmatched_all, mega_all, touched_all = [], [], {}
    live_shares = {s["id"] for s in shares}
    for dev in DEV_FILES:
        if only and dev != only:
            continue
        path = DATA / f"{dev}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        st, un, touched, mega = merge(doc, [r for r in recs if r["device"] == dev], alias,
                                      live_shares)
        total.update(st)
        unmatched_all.extend(un)
        mega_all.extend(mega)
        swept = sweep_big_dirs(doc, big_dirs)
        if swept:
            total["清扫大目录按钮"] += swept
            st["清扫大目录按钮"] = swept
        touched_all[dev] = len(touched)
        log(f"{dev}: {dict(st)} / 触及版本 {len(touched)}")
        if st["新增"] or st["移除旧"] or st.get("清扫大目录按钮"):
            if dry:
                log(f"  (dry-run) 不写 {path.name}")
            else:
                path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                log(f"  已写 {path.name}")

    stats = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "user": USER_ID,
        "shares": len(shares),
        "entries": nfiles,
        "files_classified": len(recs),
        "by_device": dict(Counter(r["device"] for r in recs)),
        "skipped": dict(skip),
        "merge": dict(total),
        "touched_versions": touched_all,
        "unmatched": unmatched_all,
        # 猫盘账号总列表（安卓版→正式版 这类大目录）：只做覆盖核对，页面不引用
        "mega_dir_only": mega_all,
    }
    if not dry:
        (DATA / "catpan_stats.json").write_text(
            json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"完成：重建 {total['移除旧']} 条猫盘旧记录 → 写入 {total['新增']} 条 / "
        f"未匹配 {total['未匹配']} 个文件")
    for u in unmatched_all[:10]:
        log(f"  未匹配：{u['device']} {u['ver']} {u['file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
