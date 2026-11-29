#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判定「带构建号的版本」属于哪次正式发布（以 Minecraft Wiki 的 infobox 为准）。

问题背景
--------
基岩版 Android / Windows 的安装包版本号是**带构建号的四段号**（Android 1.20.30.02、
Windows 1.19.3101.0），而 Wiki 的正式版清单只有发布名（1.20.30）。旧版 wiki_channel()
只比对「完整版本号」和「前两段」（1.20），四段构建号永远命中不了正式版清单，于是保持
上游标注（甘泉 / MCPELIFE 把这类 Android 安装包标成「测试版」）——结果 Android 1.20 页
67 个版本里 0 个正式版，全站 335（Android）/ 317（Windows）个真正式版显示成测试版。

判据（只用硬信号，不猜）
------------------------
1. **infobox `|internal=`**（主判据）：每个正式版词条的 `|internal=` 明确写出该次发布在
   各平台的安装包版本号，例如
   `'''ChromeOS/Android, iOS/iPadOS, Fire'''：1.21.130.3` / `'''Windows, Xbox'''：1.21.13004.0`。
   解析出来建成「构建号 → 发布名」映射。
2. **词条重定向**（补漏）：`基岩版1.20.30.02 → 基岩版1.20.30` 这类重定向同样说明该号是
   正式发布的安装包。两条都命中不了的保持原标注（例如 1.2.5.13 / 1.19.25.0），不猜。
3. 有自己的词条（如 `基岩版1.17.10.21`、`基岩版1.20.30.20`）→ 独立测试构建，绝不判正式版。

注意：**Windows 归档站沿用 Android 风格的构建号**（站内 1.19.20.2 = 上游 raw 1.19.20.02，
而 Wiki 的 Windows 内部号是 1.19.2002.0），所以映射表是**全平台合并**的，`_all` 键给
wiki_channel 用；分平台表只作参考。

输出：data/wiki_release_builds.json
缓存：cache/wiki_builds/（results.json 重定向判定、pages.json 词条 wikitext，均 30 天）
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
CACHE = Path("/data/minecraft-sources/cache/wiki_builds")
RESULT = CACHE / "results.json"
PAGES = CACHE / "pages.json"
OUT = DATA / "wiki_release_builds.json"

API = "https://zh.minecraft.wiki/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126 Safari/537.36")
TTL = 30 * 86400
DEVS = ("android", "windows", "ios")
PREFIXES = ("基岩版", "携带版")


def norm_ver(v):
    """1.16.100.04 → 1.16.100.4（与 sync.norm_ver 同规则）。"""
    v = str(v).strip()
    parts = v.split(".")
    if len(parts) >= 2 and parts[0] == "1" and parts[1].isdigit() and int(parts[1]) >= 22:
        parts = parts[1:]
    return ".".join(str(int(p)) if p.isdigit() and len(p) > 1 else p for p in parts)


def curl_json(params):
    args = ["curl", "-s", "-A", UA, "--max-time", "90", "-G", API]
    for k, v in params.items():
        args += ["--data-urlencode", f"{k}={v}"]
    for attempt in range(3):
        out = subprocess.run(args, capture_output=True, text=True).stdout
        try:
            return json.loads(out)
        except Exception:
            time.sleep(2 + attempt * 4)
    return {}


def query_titles(titles):
    """返回 (pages:dict{title: content}, redirects:dict{from: to})。"""
    d = curl_json({
        "action": "query", "prop": "revisions", "rvslots": "main",
        "rvprop": "content", "titles": "|".join(titles), "redirects": "1",
        "format": "json", "formatversion": "2",
    })
    q = d.get("query") or {}
    pages = {}
    for p in q.get("pages") or []:
        if "missing" in p:
            continue
        try:
            pages[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
        except Exception:
            continue
    red = {r["from"]: r["to"] for r in q.get("redirects") or []}
    return pages, red


def load(path):
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save(path, obj):
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def infobox_internal(content):
    """取 infobox 的 |internal= 参数值（可能跨行，直到下一个 |参数=）。"""
    m = re.search(r"\|internal=([^\n]*(?:\n(?!\s*\|)[^\n]*)*)", content)
    if not m:
        return ""
    return m.group(1)


def internal_builds(content):
    """解析 internal 参数：返回 [(label, build), ...]。"""
    raw = infobox_internal(content)
    if not raw:
        return []
    out = []
    # 分隔符有 <br> / <br/> / </br> 三种写法（1.5.3 那代页面用的是 </br>），都要认
    for chunk in re.split(r"<br\s*/?>|</br\s*>|\n", raw):
        chunk = chunk.strip().strip("'").strip()
        if not chunk:
            continue
        chunk = re.sub(r"\{\{[^}]*\}\}", " ", chunk)
        m = re.match(r"^(.*?)'''\s*[：:]\s*(.+)$", chunk)
        if m:
            label, val = m.group(1).strip(" ：:'"), m.group(2)
        elif re.match(r"^['\"]*[^：:]+['\"]*\s*[：:]", chunk):
            label, val = re.split(r"[：:]", chunk, 1)
            label = label.strip(" ：:'")
        else:
            label, val = "", chunk
        val = re.sub(r"<[^>]+>", "", val).strip()
        val = val.split()[0] if val.split() else ""
        val = val.strip("，,；;（）()")
        if re.fullmatch(r"\d+(?:\.\d+)+", val):
            out.append((label, val))
    return out


def record_dates():
    """「基岩版版本记录」的每平台发布日：{发布名: {android, ios, windows}}（7 天缓存）。"""
    p = CACHE / "record.json"
    now = time.time()
    cached = load(p)
    if cached.get("ts", 0) > now - 7 * 86400 and cached.get("dates"):
        return cached["dates"], cached.get("names", 0)
    d = curl_json({"action": "parse", "prop": "wikitext", "page": "基岩版版本记录",
                   "format": "json", "redirects": "1"})
    wt = (((d.get("parse") or {}).get("wikitext") or {}).get("*")) or ""
    rec = {}
    for table in re.findall(r"\{\|.*?\n\|\}", wt, re.S):
        lines = table.splitlines()
        sub, rows, cur = [], [], None
        for ln in lines:
            if ln.startswith("!") and "Android" in ln:
                sub = [re.sub(r'^!\s*(scope="col"[^|]*\|)?', "", ln)]
                continue
            if sub and ln.startswith("!"):
                sub.append(re.sub(r'^!\s*(scope="col"[^|]*\|)?', "", ln))
                continue
            if ln.startswith("|-"):
                if cur is not None:
                    rows.append(cur)
                cur = []
            elif ln.startswith("|") and cur is not None:
                cur.extend([c.strip() for c in ln[1:].split("||")])
        if cur:
            rows.append(cur)
        if not sub:
            continue
        cols = [re.sub(r"<[^>]+>", " ", c).strip() for c in sub]

        def idx(needle):
            for i, c in enumerate(cols):
                if needle.lower() in c.lower():
                    return i
            return None

        ia, ii, iw = idx("Android"), idx("iOS"), idx("Windows")
        for row in rows:
            cells = []
            for c in row:
                m = re.search(r'colspan="?(\d+)"?', c)
                span = int(m.group(1)) if m else 1
                c2 = re.sub(r'^colspan="?\d+"?\s*\|', "", c)
                c2 = re.sub(r'rowspan="?\d+"?\s*\|', "", c2)
                cells.extend([c2] * span)
            m = re.search(r"\[\[(?:基岩版|携带版)([\d.]+)", cells[0] if cells else "")
            if not m:
                continue
            rest = cells[1:]
            got = rec.setdefault(norm_ver(m.group(1)), {})
            for key, i in (("android", ia), ("ios", ii), ("windows", iw)):
                if i is None or i >= len(rest):
                    continue
                dm = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", rest[i])
                if dm and not got.get(key):
                    got[key] = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
    save(p, {"ts": now, "dates": rec, "names": len(rec)})
    return rec, len(rec)


def audit(per_dev, allmap):
    """与「基岩版版本记录」交叉核对：漏判（日期与发布日一致却仍非正式版）与覆盖缺口。"""
    try:
        rec, total = record_dates()
    except Exception as exc:                      # 网络问题不影响主流程
        print(f"交叉核对跳过：{exc}")
        return {}
    print(f"—— 与「基岩版版本记录」交叉核对（{total} 个发布名）——")
    out = {"record_releases": total}
    same_date = {}
    for dev in DEVS:
        doc = load(DATA / f"{dev}.json")
        vs = doc.get("versions") or []
        names = {v["v"] for v in vs}

        def pref(ver):
            parts = ver.split(".")
            for n in range(len(parts) - 1, 1, -1):
                p2 = ".".join(parts[:n])
                if p2 in rec:
                    return p2
            return ""

        susp = []
        for v in vs:
            p2 = pref(norm_ver(v["v"]))
            if p2 and rec[p2].get(dev) and rec[p2][dev] == v.get("released"):
                susp.append([v["v"], p2, v.get("channel"), v.get("released")])
        same_date[dev] = susp
        non_rel = [s for s in susp if s[2] != "release"]
        miss = sorted(r for r in rec if rec[r].get(dev) and r not in names
                      and not any(n.startswith(r + ".") for n in names))
        out[dev] = {"suspicious_same_date": non_rel[:20], "suspicious_count": len(non_rel),
                    "same_date_all": len(susp),
                    "missing_release": miss[:20], "missing_count": len(miss)}
        print(f"  {dev}: 日期与发布日一致却仍非正式版 {len(non_rel)}"
              f"（{non_rel[:5]}）；记录已发布但站内缺席 {len(miss)}（{miss[:6]}）")
    # 日期旁证：纯数字版本号、日期与该发布名的平台发布日完全一致、且不是已知开发版本
    # → 判定为该次发布的安装包（与 infobox 同为硬信号，单独记在 _meta 里可追溯）。
    known_dev = set()
    try:
        wc = json.loads((DATA / "wiki_channels.json").read_text(encoding="utf-8"))["bedrock"]
        known_dev = {norm_ver(k) for k in (wc.get("test") or {})}
    except Exception:
        pass
    known_dev |= {norm_ver(k) for k in (load(DATA / "wiki_dev.json").get("builds") or {})}
    extra = {dev: {} for dev in DEVS}
    for dev in DEVS:
        for ver, relname, channel, released in same_date.get(dev, []):
            if not re.fullmatch(r"\d+(?:\.\d+)+", ver) or norm_ver(ver) in known_dev:
                continue
            extra[dev][norm_ver(ver)] = relname
            out[dev].setdefault("date_corroborated", []).append([ver, relname, released])
        out[dev]["date_corroborated"] = out[dev].get("date_corroborated", [])
        print(f"  {dev}: 版本记录日期旁证补判 {len(extra[dev])} 条 {list(extra[dev])}")
    return out, extra


def main():
    refresh = "--refresh" in sys.argv
    rel = {norm_ver(x) for x in
           json.loads((DATA / "wiki_channels.json").read_text(encoding="utf-8"))
           ["bedrock"]["release"]}
    dev_builds = {norm_ver(k) for k in
                  (load(DATA / "wiki_dev.json").get("builds") or {})}
    now = time.time()

    # ---------- 1) infobox internal：正式版词条 → 各平台构建号 ----------
    pcache = load(PAGES)
    want = [r for r in sorted(rel)
            if (pcache.get(r) or {}).get("ts", 0) < now - TTL or refresh]
    print(f"词条 wikitext 待取：{len(want)}/{len(rel)}")
    titles = []
    for r in want:
        titles.append("基岩版" + r)
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        pages, red = query_titles(batch)
        for r in want[i:i + 50]:
            got = {}
            for pref in PREFIXES:
                t = pref + r
                if t in pages:
                    got = {"title": t, "wt": pages[t]}
                    break
            pcache[r] = {"ts": now, **got}
        save(PAGES, pcache)
        time.sleep(0.4)
    # 词条名可能晚于 release 清单出现（0.x 走「携带版」），补一次
    missing = [r for r in sorted(rel) if not (pcache.get(r) or {}).get("wt")]
    if missing:
        print(f"再试「携带版」词条：{len(missing)}")
        for i in range(0, len(missing), 50):
            batch = missing[i:i + 50]
            pages, _ = query_titles(["携带版" + r for r in batch])
            for r in batch:
                t = "携带版" + r
                if t in pages:
                    pcache.setdefault(r, {})["ts"] = now
                    pcache[r].update({"title": t, "wt": pages[t]})
            save(PAGES, pcache)
            time.sleep(0.4)

    per_dev = {dev: {} for dev in DEVS}
    allmap = {}
    parsed = 0
    for r, rec in pcache.items():
        wt = (rec or {}).get("wt")
        if not wt:
            continue
        builds = internal_builds(wt)
        if not builds:
            continue
        parsed += 1
        for label, build in builds:
            b = norm_ver(build)
            if b == r:
                continue
            allmap.setdefault(b, r)
            lab = label.lower()
            if "android" in lab or "ios" in lab or not lab:
                per_dev["android"].setdefault(b, r)
            if "ios" in lab or not lab:
                per_dev["ios"].setdefault(b, r)
            if "windows" in lab or not lab:
                per_dev["windows"].setdefault(b, r)
    print(f"infobox 解析成功 {parsed} 个正式版词条，映射 {len(allmap)} 个构建号")

    # ---------- 2) 重定向补漏：只查还没命中的候选 ----------
    cache = load(RESULT)
    cands = []
    for dev in DEVS:
        try:
            doc = json.loads((DATA / f"{dev}.json").read_text(encoding="utf-8"))
        except OSError:
            continue
        for v in doc.get("versions") or []:
            ver = norm_ver(v["v"])
            if v.get("channel") == "release" or ver in dev_builds or ver in allmap:
                continue
            parts = ver.split(".")
            if not any(".".join(parts[:n]) in rel for n in range(len(parts) - 1, 1, -1)):
                continue
            key = f"{dev}|{ver}"
            hit = cache.get(key)
            if hit and not refresh and now - hit.get("ts", 0) < TTL:
                continue
            cands.append((dev, ver))
    todo = {}
    for dev, ver in cands:
        todo.setdefault(dev, []).append(ver)
    checked = 0
    for dev, vers in todo.items():
        for i in range(0, len(vers), 25):
            batch = vers[i:i + 25]
            pages, red = query_titles([p + v for v in batch for p in PREFIXES])
            for ver in batch:
                own = [p + ver for p in PREFIXES if p + ver in pages]
                hit = {"ts": now}
                target = red.get("基岩版" + ver) or red.get("携带版" + ver)
                if target:
                    m = re.fullmatch(r"(?:基岩版|携带版)([\d.]+)", target)
                    name = norm_ver(m.group(1)) if m else ""
                    if name in rel:
                        hit.update(kind="release", release=name)
                    else:
                        hit.update(kind="redirect_other", target=target)
                elif own:
                    hit.update(kind="dev")
                else:
                    hit.update(kind="missing")
                cache[f"{dev}|{ver}"] = hit
                checked += 1
            save(RESULT, cache)
            time.sleep(0.4)
    print(f"重定向补查 {checked} 条（缓存共 {len(cache)} 条）")

    kinds = {}
    for key, hit in cache.items():
        if now - hit.get("ts", 0) >= TTL and not refresh:
            continue
        dev, ver = key.split("|", 1)
        kinds[hit.get("kind", "?")] = kinds.get(hit.get("kind", "?"), 0) + 1
        if hit.get("kind") == "release":
            allmap.setdefault(ver, hit["release"])
            per_dev[dev].setdefault(ver, hit["release"])

    report, extra = audit(per_dev, allmap)
    # 「基岩版版本记录」的每平台发布日单独落盘：页面用它给「Wiki 有记录但全站无包」
    # 的正式版做占位条目（iOS 26.60 这种上游还没归档的）。
    try:
        rec, rec_total = record_dates()
        (DATA / "wiki_record_dates.json").write_text(json.dumps(
            {"dates": rec, "count": rec_total,
             "generated": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False),
            encoding="utf-8")
    except Exception as exc:
        print(f"版本记录日期落盘跳过：{exc}")
    for dev, m in extra.items():
        for build, relname in m.items():
            per_dev[dev].setdefault(build, relname)
            allmap.setdefault(build, relname)
    out = {dev: per_dev[dev] for dev in DEVS}
    # 保留历史「日期旁证」映射：它们不会每轮重新出现在 suspicious 列表里（已经改判成
    # 正式版了），但一旦丢掉，下一轮 sync 就会把那些版本重新标回测试版。
    prev = load(OUT)
    for build, relname in (prev.get("_all") or {}).items():
        if relname in rel:
            allmap.setdefault(build, relname)
    out["_all"] = allmap
    out["_meta"] = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "source": "zh.minecraft.wiki 正式版词条 infobox |internal= + 词条重定向 + 版本记录日期旁证",
        "page_hits": parsed,
        "redirect_kinds": kinds,
        "audit": report,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    for dev in DEVS:
        print(f"{dev}: {len(per_dev[dev])} 个构建号归属正式发布")
    print(f"合计全平台 {len(allmap)} 个构建号；重定向判定分布 {kinds}")


if __name__ == "__main__":
    main()
