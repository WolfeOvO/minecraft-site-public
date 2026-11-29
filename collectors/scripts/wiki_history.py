#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给没有独立词条的版本补「版本记录」链接（Wiki 的版本历史页 + 大版本锚点）。

背景：中文 Wiki 只给一部分版本单独立词条；其余版本的正确去处是
「基岩版版本记录 / Java版版本记录」这类历史页（开发版本另有 /开发版本 子页），
页内按 26.70 / 1.16 这种小节分节，可以直接跳到 #锚点。

产出 data/wiki_history.json：{设备: {版本: url}}，生成器只读这份缓存。
用法：/usr/bin/python3 scripts/wiki_history.py
"""
import json
import re
import subprocess
import sys
import urllib.parse

DATA = "/data/minecraft-sources/data"
OUT = f"{DATA}/wiki_history.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
API = "https://zh.minecraft.wiki/api.php"

PAGES = {
    "bedrock": "基岩版版本记录",
    "bedrock_dev": "基岩版版本记录/开发版本",
    "java": "Java版版本记录",
    "java_dev": "Java版版本记录/开发版本",
}
DEV_PAGE = {"android": "bedrock", "ios": "bedrock", "windows": "bedrock", "java": "java"}
DEV_CHANNELS = {"beta", "preview", "snapshot"}


def sections(page):
    url = (f"{API}?action=parse&format=json&prop=sections&page="
           + urllib.parse.quote(page.replace(" ", "_")))
    raw = subprocess.run(["curl", "-sS", "-A", UA, url],
                         capture_output=True, text=True, timeout=120).stdout
    try:
        payload = json.loads(raw)
    except ValueError:
        return []
    return [s.get("anchor") for s in (payload.get("parse") or {}).get("sections") or []
            if s.get("anchor")]


def pick_anchor(anchors, version):
    """挑最长匹配的锚点：26.70.21 → 26.70（没有更细的就退到 26.x / 1.16）。

    快照号（Java 的 26w14a）按点分段对不上，退一步只比首段数字，再退到该代的大锚点。
    """
    text = str(version)
    parts = text.split(".")
    best = ""
    for anchor in anchors:
        seg = anchor.split(".")
        if len(seg) > len(parts):
            continue
        if all(parts[i] == seg[i] for i in range(len(seg)) if seg[i] != "x"):
            if len(anchor) > len(best):
                best = anchor
    if best:
        return best
    head = re.match(r"(\d+)", text)
    if head:
        for anchor in sorted(anchors, key=len, reverse=True):
            if anchor.split(".")[0] == head.group(1):
                return anchor
    return ""


def main():
    anchor_map = {key: sections(page) for key, page in PAGES.items()}
    for key, anchors in anchor_map.items():
        print(f"{key}: {len(anchors)} 个锚点")

    try:
        articles = json.load(open(f"{DATA}/wiki_pages.json"))
    except (OSError, ValueError):
        articles = {}

    out = {}
    for dev in ("android", "ios", "windows", "java"):
        try:
            versions = json.load(open(f"{DATA}/{dev}.json"))["versions"]
        except OSError:
            continue
        base = DEV_PAGE.get(dev)
        if not base:
            continue
        bucket = {}
        for v in versions:
            name = v["v"]
            channel = v.get("channel") or ""
            if (articles.get(dev) or {}).get(name):
                continue                      # 已有独立词条，不覆盖
            key = f"{base}_dev" if channel in DEV_CHANNELS else base
            anchors = anchor_map.get(key) or anchor_map.get(base) or []
            anchor = pick_anchor(anchors, name) or pick_anchor(anchor_map.get(base) or [], name)
            page = PAGES.get(key) if anchor in (anchor_map.get(key) or []) else PAGES[base]
            page_url = f"https://zh.minecraft.wiki/w/{urllib.parse.quote(page.replace(' ', '_'))}"
            bucket[name] = page_url + (f"#{urllib.parse.quote(anchor)}" if anchor else "")
        out[dev] = bucket
        print(f"{dev}: {len(bucket)} 个版本连到版本记录")

    json.dump(out, open(OUT, "w"), ensure_ascii=False)
    total = sum(len(v) for v in out.values())
    print(f"写入 {OUT}：{total} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
