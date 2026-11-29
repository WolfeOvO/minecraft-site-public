#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只重判渠道（release / preview / beta），不动版本合并与排序。

用在「Wiki 归属表修好后，立刻修正现有 data/*.json」这一步：不必等 50 分钟全量 sync。
等价于 sync 里 apply_wiki_channels() 的那一段，但不跑 merge_release_aliases。
"""
import importlib.util
import json
import sys
from collections import Counter

DATA = "/data/minecraft-sources/data"
spec = importlib.util.spec_from_file_location("gsync", "/data/minecraft-sources/scripts/sync.py")
g = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = g
spec.loader.exec_module(g)
g.WIKI_CHANNELS.update(g.load_wiki_channels())
g.WIKI_REL_BUILDS.update(g.load_wiki_release_builds())
print(f"wiki release builds: {len(g.WIKI_REL_BUILDS)}")

for dev in ("android", "ios", "windows"):
    path = f"{DATA}/{dev}.json"
    doc = json.loads(open(path, encoding="utf-8").read())
    flips = []
    for v in doc["versions"]:
        w = g.wiki_channel(v["v"])
        if not w or w == v.get("channel"):
            continue
        v.setdefault("meta", {})["upstream_channel"] = v.get("channel")
        flips.append((v["v"], v["channel"], w))
        v["channel"] = w
    open(path, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False))
    print(f"{dev}: {len(flips)} 条改判 {Counter((a, b) for _, a, b in flips)}")
    print("   渠道分布:",
          dict(Counter(v["channel"] for v in doc["versions"])))
