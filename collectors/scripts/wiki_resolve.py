#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析每个版本对应的中文 Minecraft Wiki 词条，写 data/wiki_pages.json。

为什么需要：上游（MCDL / 小布 / MCAPKS）只给了部分版本的 wiki 链接，Java 版完全没有；
页面上不能拿「站内搜索」冒充版本页，所以这里直接问 Wiki API：
    action=query&redirects=1&prop=info&titles=基岩版26.52.3|基岩版26.52|…
返回里 `missing` 就是没有词条，`redirects` 会告诉我们真正的词条名
（例：基岩版1.14.30.2 → 基岩版1.14.30、Java版1.0 → Java版1.0.0）。

结果按 {设备: {版本: url}} 存盘，生成器只读这份缓存，构建时不再发请求。
用法：/usr/bin/python3 scripts/wiki_resolve.py [--limit N]
"""
import json
import re
import subprocess
import sys
import urllib.parse

DATA = "/data/minecraft-sources/data"
OUT = f"{DATA}/wiki_pages.json"
API = "https://zh.minecraft.wiki/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
BATCH = 50
DEVICES = ("android", "ios", "windows", "java")


def api(titles):
    """批量查询：返回 {请求标题: 最终标题或 None}。"""
    out = {}
    for i in range(0, len(titles), BATCH):
        chunk = titles[i:i + BATCH]
        query = urllib.parse.quote("|".join(chunk))
        url = (f"{API}?action=query&format=json&redirects=1&prop=info&titles={query}")
        raw = subprocess.run(["curl", "-sS", "-A", UA, "-H", "Accept: application/json", url],
                             capture_output=True, text=True, timeout=180).stdout
        try:
            payload = json.loads(raw)
        except ValueError:
            print("  ! bad json for batch, skip", file=sys.stderr)
            continue
        q = payload.get("query") or {}
        normalized = {n["from"]: n["to"] for n in q.get("normalized") or []}
        redirects = {r["from"]: r["to"] for r in q.get("redirects") or []}
        pages = {p["title"]: p for p in (q.get("pages") or {}).values()}
        # MediaWiki 会先把标题归一化（下划线→空格、首字母大写），响应里的 pages 用的是
        # 归一化后的标题。不跟着归一化走，`Java版b1.5_01` 这种根本不存在的词条会被
        # 当成命中（2026-10-31 查「为什么没有内容」时发现 21 个 Java 旧版本挂着 404 词条）。
        for title in chunk:
            final = normalized.get(title, title)
            final = redirects.get(final, final)
            page = pages.get(final)
            out[title] = None if page is None or "missing" in page else final
    return out


def candidates(dev, version):
    """候选词条名，按优先级：原样 → 逐段去掉构建号 → 旧版命名（携带版 / Beta / Alpha）。"""
    v = str(version).strip()
    if dev == "java":
        prefixes = ["Java版"]
    else:
        prefixes = ["基岩版", "携带版"]
    names = []
    for prefix in prefixes:
        names.append(prefix + v)
    parts = v.split(".")
    # 逐段裁剪：1.16.200.54 → 1.16.200 → 1.16.20 ...（最多裁两段）
    for cut in (1, 2):
        if len(parts) > cut + 1 and parts[-1].isdigit():
            trimmed = ".".join(parts[: -cut])
            for prefix in prefixes:
                names.append(prefix + trimmed)
    # 带括号的 MCAPPX 包名：1.21.72(02) → 1.21.72
    stripped = re.sub(r"\(\d+\)$", "", v)
    if stripped != v:
        for prefix in prefixes:
            names.append(prefix + stripped)
    # 旧版 Java 前缀：rd- → Pre-classic，c0. → Classic，inf- → Infdev
    if dev == "java":
        if v.startswith("rd-"):
            names += [f"Java版Pre-classic {v}", f"Java版Pre-classic {v[3:]}"]
        elif v.startswith("c0."):
            # 词条名是「Java版Classic 0.30」，版本号去掉开头的 c：c0.30_01c → 0.30 01c
            names += [f"Java版Classic {v}", f"Java版Classic {v[1:]}",
                      f"Java版Classic {v[1:].replace('_', ' ')}"]
        elif v.startswith("inf-"):
            names += [f"Java版Infdev {v[4:]}", f"Java版Infdev {v}"]
    # 旧版 Java：b1.7.3 → Java版Beta 1.7.3；a1.2.6 → Java版Alpha 1.2.6
    if dev == "java" and len(v) > 1:
        head, rest = v[0], v[1:]
        if head == "b" and rest[:1].isdigit():
            names += [f"Java版Beta {rest}", f"Java版Beta v{rest}"]
        if head == "a" and rest[:1].isdigit():
            names += [f"Java版Alpha {rest}", f"Java版Alpha v{rest}"]
    # 热修复构建号的词条名用空格而不是下划线：b1.5_01 → Java版Beta 1.5 01，
    # a1.2.4_01 → Java版Alpha v1.2.4 01，c0.0.13a_03 → Java版Classic 0.0.13a 03。
    # 只加下划线形态会让这些页面拿到一个 404 词条（用户 2026-10-31 问「为什么没有内容」）。
    if dev == "java" and "_" in v:
        spaced = v.replace("_", " ")
        names += [f"Java版{spaced}", f"Java版Pre-classic {spaced}"]
        head, rest = spaced[0], spaced[1:]
        if head == "b" and rest[:1].isdigit():
            names += [f"Java版Beta {rest}", f"Java版Beta v{rest}"]
        if head == "a" and rest[:1].isdigit():
            names += [f"Java版Alpha {rest}", f"Java版Alpha v{rest}"]
        if spaced.startswith("c0."):
            names += [f"Java版Classic {spaced[1:]}"]
    # 旧版基岩：0.x 的官方词条名是「携带版Alpha 0.16.0」
    if dev != "java" and v.startswith("0."):
        names += [f"携带版Alpha {v}", f"基岩版Alpha {v}"]
    return list(dict.fromkeys(names))


def seed_from_wiki_dev(cache):
    """先用「开发版本」页里逐条给出的词条名填一遍（最权威，且零请求）。

    zh 的基岩版开发版本页每行就是 `* [[携带版0.17.0.1|0.17.0.1]]`，
    页名比 candidates() 猜出来的准得多：老版本的词条前缀是「携带版」，
    现代版本是「基岩版」，猜错就会退化到「版本记录」页（用户 2026-10-27 投诉
    「wiki 页面跳不到这两个版本」就是这个词条没解析到）。
    """
    try:
        with open(f"{DATA}/wiki_dev.json", encoding="utf-8") as source:
            dev_doc = json.load(source)
    except (OSError, ValueError):
        return 0
    builds = dev_doc.get("builds") or {}
    if not builds:
        return 0
    filled = 0
    for dev in ("android", "windows", "ios"):
        bucket = cache.setdefault(dev, {})
        for name, info in builds.items():
            page = (info or {}).get("page")
            if not page:
                continue
            exact = ("https://zh.minecraft.wiki/w/"
                     + urllib.parse.quote(str(page).replace(" ", "_")))
            if urllib.parse.unquote(bucket.get(name) or "") == urllib.parse.unquote(exact):
                continue
            bucket[name] = exact
            filled += 1
    return filled


def seed_verified_source_articles(cache, docs, snapshot):
    """Only previously verified platform/code/ABI relationships seed exact URLs."""
    from mcarc_wiki_bindings import entries_for, reviewed_entries
    count = 0
    for entry in entries_for(docs, snapshot) + reviewed_entries(docs, snapshot):
        bucket = cache.setdefault(entry['platform'], {})
        if bucket.get(entry['rawVersion']) != entry['url']:
            bucket[entry['rawVersion']] = entry['url']
            count += 1
    return count


def main():
    limit = 0
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    try:
        cache = json.load(open(OUT))
    except (OSError, ValueError):
        cache = {}

    seeded = seed_from_wiki_dev(cache)
    if seeded:
        print(f"wiki_dev 预填 {seeded} 个词条")
    try:
        docs = {dev: json.load(open(f"{DATA}/{dev}.json", encoding="utf-8"))
                for dev in DEVICES}
        snapshot = json.load(open("/data/minecraft-sources/repairs/snapshots/wiki.json", encoding="utf-8"))
        seeded_source = seed_verified_source_articles(cache, docs, snapshot)
        if seeded_source:
            print(f"verified source relationships seeded {seeded_source} exact articles")
    except (OSError, ValueError) as error:
        print(f"! source relationship snapshot unavailable: {error}", file=sys.stderr)

    for dev in DEVICES:
        try:
            versions = json.load(open(f"{DATA}/{dev}.json"))["versions"]
        except OSError:
            continue
        bucket = cache.setdefault(dev, {})
        todo = []
        for v in versions:
            name = v["v"]
            meta = v.get("meta") or {}
            upstream = (meta.get("wiki") if isinstance(meta.get("wiki"), str) else "") or ""
            # 只有「上游给的就是中文 Wiki 词条」时才跳过；反馈站的公告链接
            # （feedback.minecraft.net/...）不算词条，否则这些版本永远解析不到词条。
            if upstream.startswith("http") and "zh.minecraft.wiki/w/" in upstream:
                continue                       # 上游已给精确页，不用查
            if bucket.get(name):
                continue                       # 已解析成功，跳过
            todo.append(name)
        if limit:
            todo = todo[:limit]
        if not todo:
            print(f"{dev}: 无需解析")
            continue

        # 每个版本最多 3 个候选，展平后批量查
        flat, owner = [], {}
        for name in todo:
            for cand in candidates(dev, name):
                flat.append(cand)
                owner.setdefault(cand, name)
        print(f"{dev}: {len(todo)} 个版本 / {len(flat)} 个候选标题")
        result = api(flat)
        hit = 0
        for name in todo:
            chosen = ""
            for cand in candidates(dev, name):
                final = result.get(cand)
                if final:
                    chosen = ("https://zh.minecraft.wiki/w/"
                              + urllib.parse.quote(final.replace(" ", "_")))
                    break
            bucket[name] = chosen
            hit += 1 if chosen else 0
        print(f"{dev}: 解析到 {hit} 个词条，未命中 {sum(1 for v in todo if not bucket.get(v))}")

    json.dump(cache, open(OUT, "w"), ensure_ascii=False)
    total = sum(1 for d in cache.values() for u in d.values() if u)
    print(f"写入 {OUT}：{total} 条有词条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
