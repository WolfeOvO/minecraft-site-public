#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓 Minecraft Wiki 的各版本「游戏发布时间」，产出 data/wiki_dates.json。

三路来源，按准确度排序：
1. 版本自己的词条（`基岩版26.60` / `Java版1.21`）infobox 的 `|date=` —— 最准，批量 50 条/请求。
2. 测试版（1.21.130.3 这类没有独立词条的构建）：父版本子页
   `基岩版1.21.130/测试版本`，按 `<h2 id="版本">` 切段取段内第一个日期。
3. 正式版的补漏：`基岩版版本记录` 的大版本表格，按表头定位
   Android / iOS / Windows 列（colspan 需要展开），取该平台自己的发布日。

产出结构：{"dev": {"版本": "YYYY-MM-DD"}, "meta": {...}}
用法：/usr/bin/python3 scripts/wiki_dates.py [--refresh]
"""
import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

DATA = "/data/minecraft-sources/data"
CACHE = "/data/minecraft-sources/cache/wiki_dates"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
API = "https://zh.minecraft.wiki/api.php"
TTL = 30 * 86400
DEVS = ("android", "ios", "windows", "java")
RECORD_PAGE = {"android": "基岩版版本记录", "ios": "基岩版版本记录", "windows": "基岩版版本记录"}
COLUMN_OF = {"android": "Android", "ios": "iOS", "windows": "Windows"}

# 也认「2020年3月16~26日」这种区间写法（未发布构建的 infobox 就是区间），取起始日
DATE_RE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})(?:[~～\-–]\d{1,2})?日")


def iso(match):
    y, m, d = match.groups()
    return f"{y}-{int(m):02d}-{int(d):02d}"


def dates_in(text, limit=None):
    out = []
    for m in DATE_RE.finditer(text or ""):
        v = iso(m)
        if v not in out:
            out.append(v)
    return out[:limit] if limit else out


def cached(name, fetch):
    """简单的 gzip 文本缓存（30 天）。"""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name + ".gz")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < TTL:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return f.read()
    text = fetch()
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(text)
    return text


def curl_api(**params):
    args = ["curl", "-sS", "-A", UA, API]
    for k, v in params.items():
        args += ["--data-urlencode", f"{k}={v}"]
    return subprocess.run(args, capture_output=True, text=True, timeout=180).stdout


def wikitext_of(title):
    """单页 wikitext（走缓存）。"""
    def fetch():
        raw = curl_api(action="parse", format="json", prop="wikitext", page=title)
        try:
            return ((json.loads(raw).get("parse") or {}).get("wikitext") or {}).get("*", "")
        except ValueError:
            return ""
    safe = re.sub(r"[^\w.\-]+", "_", title)
    return cached("wt_" + safe, fetch)


def html_of(title):
    def fetch():
        raw = curl_api(action="parse", format="json", prop="text", page=title)
        try:
            return ((json.loads(raw).get("parse") or {}).get("text") or {}).get("*", "")
        except ValueError:
            return ""
    safe = re.sub(r"[^\w.\-]+", "_", title)
    return cached("html_" + safe, fetch)


def exact_candidates(dev, version):
    """「整版本号」的候选词条名（不裁构建号），给旧命名词条兜底用。

    现代基岩版是「基岩版26.60」，0.x 时代是「携带版0.10.5」/「携带版Alpha 0.16.0」，
    老 Java 是「Java版Beta 1.5_01」/「Java版Alpha v1.2.6」。
    裁掉构建号的候选（基岩版1.2.5）会把基础版的日期安到构建号上，这里一律不要。
    """
    v = str(version).strip()
    names = []
    if dev == "java":
        names.append(f"Java版{v}")
        if re.match(r"^b\d", v):
            names += [f"Java版Beta {v[1:]}", f"Java版Beta v{v[1:]}"]
        if re.match(r"^a\d", v):
            names += [f"Java版Alpha {v[1:]}", f"Java版Alpha v{v[1:]}"]
        if v.startswith("rd-"):
            names += [f"Java版Pre-classic {v}", f"Java版Pre-classic {v[3:]}"]
        if v.startswith("inf-"):
            names += [f"Java版Infdev {v[4:]}", f"Java版Infdev {v}"]
        if v.startswith("c0."):
            # wiki 的 Classic 词条名不带前导 c，且 c0.30_01c 会 redirect 到 Java版Classic 0.30
            names += [f"Java版Classic {v}", f"Java版Classic {v[1:]}"]
    else:
        names += [f"基岩版{v}", f"携带版{v}"]
        if v.startswith("0."):
            names += [f"携带版Alpha {v}", f"基岩版Alpha {v}"]
    keep = []
    for n in dict.fromkeys(names):
        tail = n.split(" ", 1)[1] if " " in n else n
        if v in tail or (len(v) > 1 and v[1:] in tail):
            keep.append(n)
    return keep


def title_of(url):
    tail = (url or "").rsplit("/w/", 1)[-1]
    return urllib.parse.unquote(tail.split("#")[0]).replace("_", " ")


def batch_titles(titles):
    """批量取 wikitext：{title: content}，50 条一请求；跟随重定向（记在 alias 里）。"""
    contents, alias = {}, {}
    titles = list(dict.fromkeys(t for t in titles if t))
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        raw = curl_api(action="query", format="json", prop="revisions", rvprop="content",
                       rvslots="main", redirects="1", titles="|".join(chunk))
        try:
            payload = json.loads(raw)
        except ValueError:
            print(f"  !! 批量请求解析失败：{chunk[:3]}…")
            continue
        query = payload.get("query") or {}
        for n in query.get("normalized") or []:
            alias[n["from"]] = n["to"]
        for r in query.get("redirects") or []:
            alias[r["from"]] = r["to"]
        for page in (query.get("pages") or {}).values():
            if "missing" in page:
                continue
            content = ((((page.get("revisions") or [{}])[0].get("slots") or {})
                        .get("main") or {}).get("*", ""))
            if content:
                contents[page["title"]] = content
        time.sleep(0.3)
    return contents, alias


def infobox_dates(content):
    """词条 infobox 的 |date=：只在前 4000 字符里找，避免命中 <ref> 里的 cite date。"""
    m = re.search(r"\|\s*date\s*=\s*([^\n]*)", (content or "")[:4000])
    if not m:
        return []
    return dates_in(m.group(1))


def section_dates(html):
    """测试版子页：按 h2/h3 的版本号 id 切段，取段内第一个日期。"""
    out = {}
    marks = [(m.start(), m.group(1)) for m in
             re.finditer(r'<h[23] id="(\d+(?:\.\d+)+)"', html)]
    for i, (pos, vid) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(html)
        chunk = html[pos:end]
        found = dates_in(re.sub(r"<[^>]+>", " ", chunk), limit=1)
        if found:
            out[vid] = found[0]
    return out


def split_cells(line):
    return [c.strip() for c in line.split("||")]


def parse_record_table(wikitext, want):
    """解析版本记录 wikitext 表格：返回 {版本: 日期}，按平台列取值。"""
    result = {}
    for table in re.findall(r"\{\|.*?\n\|\}", wikitext, re.S):
        lines = table.splitlines()
        header, rows, cur = [], [], None
        for line in lines:
            if line.startswith("!"):
                header.append(re.sub(r"^!\s*(scope=\"col\"[^|]*\|)?", "", line).strip())
            elif line.startswith("|-"):
                if cur:
                    rows.append(cur)
                cur = []
            elif line.startswith("|") and cur is not None:
                cur.extend(split_cells(line[1:]))
        if cur:
            rows.append(cur)
        if not header or not rows:
            continue
        # 表头列定位（colspan 展开后按位置对齐）
        cols, idx = [], 0
        for h in header:
            span = 1
            m = re.search(r'colspan="?(\d+)"?', h)
            if m:
                span = int(m.group(1))
            text = re.sub(r"<[^>]+>", " ", h)
            for _ in range(span):
                cols.append(text)
                idx += 1
        target = None
        for dev, needle in want.items():
            for i, col in enumerate(cols):
                if needle.lower() in col.lower():
                    target = i
                    break
            if target is not None:
                break
        if target is None:
            continue
        for row in rows:
            cells, expanded = [], []
            for c in row:
                span = 1
                m = re.search(r'colspan="?(\d+)"?', c)
                if m:
                    span = int(m.group(1))
                c = re.sub(r'^colspan="?\d+"?\s*\|', "", c)
                c = re.sub(r"rowspan=\"?\d+\"?\s*\|", "", c)
                expanded.append(c)
                cells.extend([c] * span)
            name = re.sub(r"[\[\]']", "", expanded[0] if expanded else "")
            name = name.split("|")[-1].split("<br")[0].strip()
            if not re.fullmatch(r"\d+(?:\.\d+)+", name):
                continue
            if target < len(cells):
                got = dates_in(cells[target], limit=1)
                if got and name not in result:
                    result[name] = got[0]
    return result


def main():
    refresh = "--refresh" in sys.argv
    if refresh:
        for f in os.listdir(CACHE) if os.path.isdir(CACHE) else []:
            os.unlink(os.path.join(CACHE, f))

    pages = json.load(open(f"{DATA}/wiki_pages.json"))
    versions = {}
    for dev in DEVS:
        try:
            versions[dev] = [v["v"] for v in json.load(open(f"{DATA}/{dev}.json"))["versions"]]
        except OSError:
            versions[dev] = []
        print(f"{dev}: {len(versions[dev])} 个版本")

    # 「Wiki 有词条、上游没有任何安装包」的占位版本（gamelib/model.py 在渲染时才注入
    # data，所以这里必须按同样规则补进版本清单，否则「暂无安装包」的卡片永远没有
    # 游戏发布时间——用户 2026-10-28 拿 26.60.27 问过）。
    try:
        dev_builds = json.load(open(f"{DATA}/wiki_dev.json")).get("builds") or {}
    except (OSError, ValueError):
        dev_builds = {}
    placeholder_pages = {}
    if dev_builds:
        for dev in ("android", "windows"):
            try:
                raw = json.load(open(f"{DATA}/{dev}.json"))["versions"]
            except OSError:
                continue
            known = {v["v"] for v in raw}
            folded = {b for v in raw for b in ((v.get("meta") or {}).get("merged_builds") or [])}
            extra = [b for b in dev_builds if b not in known and b not in folded]
            if extra:
                versions[dev].extend(extra)
                print(f"{dev}: 追加 Wiki 占位版本 {len(extra)} 个")
            for b in extra:
                page = (dev_builds.get(b) or {}).get("page")
                if page:
                    placeholder_pages[(dev, b)] = str(page).replace("_", " ")

    result = {dev: {} for dev in DEVS}

    # 1) 词条 infobox
    #    词条来源取两个：wiki_pages.json（wiki_resolve 猜出来的）与版本自带的 meta.wiki。
    #    上游（MCDL / MCARC / 星月）经常直接给 zh.minecraft.wiki 的词条链接，但 wiki_resolve
    #    会因为「上游已给精确页」跳过它，于是这些版本永远进不了 wiki_pages、也就没有发布日
    #    （用户 2026-10-28 报 0.10.5 没有游戏发布时间：meta.wiki 明明指向「携带版0.10.5」）。
    #    带 # 的是章节链接（如 基岩版版本记录#1.16），不能当版本词条用，跳过。
    wanted, title_map, docs = [], {}, {}
    for dev in DEVS:
        for v in versions[dev]:
            url = (pages.get(dev) or {}).get(v) or ""
            if not url:
                if dev not in docs:
                    try:
                        docs[dev] = {vv["v"]: vv for vv in json.load(open(f"{DATA}/{dev}.json"))["versions"]}
                    except OSError:
                        docs[dev] = {}
                meta_wiki = ((docs[dev].get(v) or {}).get("meta") or {}).get("wiki") or ""
                if isinstance(meta_wiki, str) and "zh.minecraft.wiki/w/" in meta_wiki and "#" not in meta_wiki:
                    url = meta_wiki
            if not url or "#" in url:
                continue
            t = title_of(url)
            title_map[(dev, v)] = t
            wanted.append(t)
    for key, title in placeholder_pages.items():
        if key not in title_map:
            title_map[key] = title
            wanted.append(title)
    contents, alias = batch_titles(wanted)
    for (dev, v), title in title_map.items():
        content = contents.get(title) or contents.get(alias.get(title, ""))
        got = infobox_dates(content) if content else []
        if got:
            result[dev][v] = got[0]
    for dev in DEVS:
        print(f"  词条命中 {dev}: {len(result[dev])}/{len(versions[dev])}")

    # 2) 测试版子页（基岩版三平台）
    missing = {dev: [v for v in versions[dev] if v not in result[dev]]
               for dev in ("android", "ios", "windows")}
    parents = {}
    for dev, vs in missing.items():
        for v in vs:
            if "." not in v:
                continue
            parents.setdefault(v.rsplit(".", 1)[0], []).append(v)
    for parent in sorted(parents):
        title = f"基岩版{parent}/测试版本"
        got = section_dates(html_of(title))
        if not got:
            continue
        for dev in ("android", "ios", "windows"):
            for v in parents[parent]:
                if v not in result[dev] and got.get(v):
                    result[dev][v] = got[v]
    for dev in missing:
        print(f"  子页补 {dev}: {len(result[dev])}/{len(versions[dev])}")

    # 3) 正式版补漏：版本记录表格（按平台列）
    record = wikitext_of(RECORD_PAGE["android"])
    for dev in ("android", "ios", "windows"):
        table = parse_record_table(record, {dev: COLUMN_OF[dev]})
        filled = 0
        for v in versions[dev]:
            if v not in result[dev] and table.get(v):
                result[dev][v] = table[v]
                filled += 1
        print(f"  记录表 {dev}: 表内 {len(table)} 条，补 {filled} 个 → {len(result[dev])}/{len(versions[dev])}")

    # 4) 精确候选词条兜底：老版本的词条名是「携带版0.10.5」「Java版Beta 1.5_01」这类，
    #    wiki_pages / meta.wiki 都可能没有，按候选名直接问一次。只接受「整版本号」命中的
    #    候选（不接受裁掉构建号的 基岩版1.2.5 这种），避免把基础版的日期安到构建号上。
    missing4 = {dev: [v for v in versions[dev] if v not in result[dev]] for dev in DEVS}
    todo4 = []
    for dev, vs in missing4.items():
        for v in vs:
            titles = [t for t in exact_candidates(dev, v) if t]
            if titles:
                todo4.append((dev, v, titles))
    if todo4:
        flat4 = [t for _, _, ts in todo4 for t in ts]
        contents4, alias4 = batch_titles(flat4)
        filled4 = 0
        for dev, v, titles in todo4:
            for t in titles:
                content = contents4.get(t) or contents4.get(alias4.get(t, ""))
                if not content:
                    continue
                got = infobox_dates(content)
                if got:
                    result[dev][v] = got[0]
                    filled4 += 1
                    break
        print(f"  候选词条兜底：补 {filled4} 个（{len(todo4)} 个待补版本）")

    out = dict(result)
    out["meta"] = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "coverage": {dev: f"{len(result[dev])}/{len(versions[dev])}" for dev in DEVS},
        "sources": ["版本词条 infobox", "测试版本子页", "基岩版版本记录表格"],
    }
    json.dump(out, open(f"{DATA}/wiki_dates.json", "w"), ensure_ascii=False)
    total = sum(len(result[dev]) for dev in DEVS)
    print(f"写入 {DATA}/wiki_dates.json：{total} 条 · "
          + "、".join(f"{d} {out['meta']['coverage'][d]}" for d in DEVS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
