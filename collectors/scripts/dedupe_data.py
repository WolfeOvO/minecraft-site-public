#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性数据整理：对已生成的 data/*.json 重新做「发布别名合并」并重算统计。

用途：sync 的 merge 规则修好后，不必再跑 45 分钟全量同步，直接在现有数据上
把平台版本（1.21.114 / 26.52）与构建号（1.21.114.1 / 26.52.3）重新合并。
"""
import importlib.util
import json
import sys
from datetime import datetime, timezone

SPEC = "/data/minecraft-sources/scripts/sync.py"
spec = importlib.util.spec_from_file_location("gsync", SPEC)
gsync = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = gsync
spec.loader.exec_module(gsync)
gsync.WIKI_CHANNELS.update(gsync.load_wiki_channels())
gsync.WIKI_REL_BUILDS.update(gsync.load_wiki_release_builds())

for dev in ("android", "windows", "ios"):
    path = gsync.DATA / f"{dev}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    before = len(doc["versions"])
    versions = {v["v"]: v for v in doc["versions"]}
    for v in versions.values():
        v.setdefault("meta", {})
        w = gsync.wiki_channel(v["v"])
        if w and w != v.get("channel"):
            v["meta"].setdefault("upstream_channel", v.get("channel"))
            v["channel"] = w
    gsync.merge_release_aliases(versions)
    for v in versions.values():
        v["major"] = gsync.major_for(dev, v["v"])
        sizes = [o["size"] for o in v.get("offers") or []
                 if isinstance(o.get("size"), int) and o["size"] > 0]
        votes = {}
        for s in sizes:
            votes[s] = votes.get(s, 0) + 1
        v["size"] = max(votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if votes else None
        v["offer_count"] = len(v.get("offers") or [])
        v["providers"] = sorted({o["provider"] for o in v.get("offers") or []})
    arr = sorted(versions.values(),
                 key=lambda x: (x.get("released") or "", gsync.sort_key(x["v"])), reverse=True)
    doc["versions"] = arr
    doc["generated"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(f"{dev}: {before} -> {len(arr)} versions")
