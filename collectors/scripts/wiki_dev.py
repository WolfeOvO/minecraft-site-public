#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析中文 Wiki「基岩版版本记录/开发版本」wikitext → 测试版本清单 + 归属父版本。

结构（实测）：
    == 26.x ==                ← 大版本
    === 26.70 ===             ← 父版本（正式版）
    ; [[基岩版26.70/测试版本|查看全部]]   ← 该父版本的测试版本汇总页
    * [[基岩版26.70.21|26.70.21]]        ← 测试版本本体
    * [[基岩版26.60.24|26.60.24]]（[[基岩版26.60.27|26.60.27]]）  ← 同轮两个构建

旧版本（1.0.0 时代）前缀是「携带版」：`* [[携带版0.17.0.1|0.17.0.1]]`。

输出 data/wiki_dev.json：
    {"builds": {ver: {"parent": "1.0.0", "page": "携带版0.17.0.1"}},
     "parents": {parent: {"test_page": "基岩版26.70/测试版本"}}}
"""
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
OUT = DATA / "wiki_dev.json"
API = "https://zh.minecraft.wiki/api.php"
PAGE = "基岩版版本记录/开发版本"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def fetch_wikitext(page=PAGE):
    import urllib.parse
    url = f"{API}?action=parse&prop=wikitext&format=json&formatversion=2&page={urllib.parse.quote(page)}"
    raw = subprocess.run(["curl", "-sS", "-m", "90", "-A", UA, url],
                         capture_output=True, text=True, timeout=180).stdout
    payload = json.loads(raw)
    wt = (payload.get("parse") or {}).get("wikitext")
    if not wt:
        raise SystemExit(f"取不到 wikitext: {raw[:200]}")
    return wt


def fetch_rendered(page):
    """渲染后的 HTML：中文 Wiki 的「<父版本>/测试版本」子页正文是模板生成的，
    wikitext 只有 250 字节的导航框，真正的构建列表只在渲染结果里（实测
    基岩版1.13.0/测试版本 渲染出 1.13.0.1 … 1.13.0.18 共 12 个构建）。"""
    import re
    import urllib.parse
    url = f"{API}?action=parse&prop=text&format=json&formatversion=2&page={urllib.parse.quote(page)}"
    raw = subprocess.run(["curl", "-sS", "-m", "90", "-A", UA, url],
                         capture_output=True, text=True, timeout=180).stdout
    try:
        html = (json.loads(raw).get("parse") or {}).get("text") or ""
    except ValueError:
        return ""
    return html


LINK = re.compile(r"\[\[([^\]|]+)\|([^\]]+)\]\]")


def parse(wt):
    """解析「基岩版版本记录/开发版本」主页面。

    两种分节写法都要吃：
      `=== 1.21.130 ===` + `; [[基岩版1.21.130/测试版本|查看全部]]` + `* [[基岩版1.21.130.28|1.21.130.28]]`
      `== 1.13 ==`       + `; [[基岩版1.13.0/测试版本|查看全部]]` + `* [[基岩版1.13.0.18|1.13.0.18]]`
    老版本（1.13 及更早）是两段标题，父版本号只能从 `;` 汇总页名里取
    （基岩版1.13.0/测试版本 → 1.13.0），否则会把父版本记成空字符串而整段丢掉。
    """
    builds, parents = {}, {}
    parent = ""
    for line in wt.splitlines():
        s = line.strip()
        m3 = re.match(r"^===\s*([0-9][0-9.]*)\s*===$", s)
        if m3:
            parent = m3.group(1)
            continue
        m2 = re.match(r"^==\s*([0-9][0-9.]*)\s*==$", s)
        if m2:
            parent = ""            # 两段标题本身不是父版本，等 `;` 行给出
            parent_section = m2.group(1)
            continue
        if s.startswith("==") and not s.startswith("==="):
            parent = ""
            continue
        if not (s.startswith(";") or s.startswith("*")):
            continue
        for page, shown in LINK.findall(s):
            page = page.strip()
            if page.endswith("/测试版本"):
                head = re.sub(r"^(基岩版|携带版)", "", page.split("/")[0])
                parents.setdefault(head, {})["test_page"] = page
                if re.fullmatch(r"\d+(?:\.\d+)+", head):
                    parent = head
                continue
            ver = shown.strip()
            if not re.fullmatch(r"\d+(?:\.\d+)+", ver):
                continue
            par = parent or ".".join(ver.split(".")[:-1])
            builds.setdefault(ver, {"parent": par, "page": page})
    return builds, parents


def parse_subpage(html, parent):
    """从「<父版本>/测试版本」的渲染 HTML 里挑出该父版本的全部构建。

    每个构建在渲染结果里是一个小节，标题 id 就是版本号
    （`<h3 id="1.13.0.18">`），TOC 也会重复一次同样的 id；正文里若某个构建
    有自己的词条，还会出现 `href="/w/携带版1.13.0.18">1.13.0.18</a>`。
    所以：先抓 id（完整清单），再用正文链接补词条名（比「父版本/测试版本」更精确）。
    """
    out = {}
    for ver in re.findall(r'id="(\d+(?:\.\d+)+)"', html):
        if ver == parent or ver.startswith(parent + "."):
            out.setdefault(ver, "")
    for page, ver in re.findall(r'href="/w/([^"#?]+)"[^>]*>([0-9][0-9.]*)</a>', html):
        if ver in out:
            out[ver] = urllib.parse.unquote(page).replace("_", " ")
    return out


def enrich_from_subpages(builds, parents, sleep=0.25):
    """把每个父版本的「测试版本」子页全量拉一遍，补齐主页面没列全的构建。

    主页面不是每个父版本都写了 `; [[…/测试版本|查看全部]]`（老版本整段没有），
    所以这里对每个父版本都试「基岩版」和「携带版」两种前缀，哪个能渲染出构建就用哪个。
    """
    import time
    added = 0
    for parent, info in sorted(parents.items()):
        cands = []
        if (info or {}).get("test_page"):
            cands.append(info["test_page"])
        for prefix in ("基岩版", "携带版"):
            cands.append(f"{prefix}{parent}/测试版本")
        found = {}
        used = ""
        for page in dict.fromkeys(cands):
            html = fetch_rendered(page)
            if not html:
                continue
            got = parse_subpage(html, parent)
            if got:
                found, used = got, page
                break
            time.sleep(sleep)
        for ver, own_page in found.items():
            if ver in builds:
                continue
            builds[ver] = {"parent": parent, "page": own_page or used,
                           "from": "subpage"}
            added += 1
        print(f"  {parent}: {used or '(无子页)'} -> {len(found)} 个构建")
        time.sleep(sleep)
    return added


def main():
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        wt = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        wt = fetch_wikitext()
    builds, parents = parse(wt)
    main_count = len(builds)
    if "--full" in sys.argv:
        print(f"主页面 {main_count} 个构建，开始补全 {len(parents)} 个「测试版本」子页 …")
        added = enrich_from_subpages(builds, parents)
        print(f"子页新增 {added} 个构建")
    OUT.write_text(json.dumps({"builds": builds, "parents": parents},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"测试版本 {len(builds)} 个（主页面 {main_count}）/ 父版本汇总页 {len(parents)} 个 -> {OUT}")
    for v in ("0.17.0.1", "0.17.0.2", "1.0.0.1", "1.13.0.18", "1.16.100.4"):
        print(" ", v, builds.get(v))


if __name__ == "__main__":
    main()
