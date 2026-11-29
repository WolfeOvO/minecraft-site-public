#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性补齐：把星月整分支目录覆盖、但所有其它来源都没有条目的 iOS 正式版补进 data/ios.json。

为什么需要：MCDL 的 iOS 清单只到 26.3、NullAtom 的 IPA 归档只到 1.26.52，而 Wiki 的版本
记录显示 1.16.200 / 1.21.130 / 26.20 / 26.44 … 都发布过 —— 这些版本在站内整条缺席
（2026-10-29 交叉核对 39 个）。星月的 iOS 分支目录里确实装着它们，先就地补上，不必等
50 分钟全量 sync（sync.py 里已有同样的逻辑，下一轮会自动保持）。

用法：/usr/bin/python3 scripts/backfill_spectro_ios.py [--dry-run]
"""
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone

spec = importlib.util.spec_from_file_location("gsync", "/data/minecraft-sources/scripts/sync.py")
g = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = g
spec.loader.exec_module(g)

g.WIKI_CHANNELS.update(g.load_wiki_channels())
g.WIKI_REL_BUILDS.update(g.load_wiki_release_builds())

dry = "--dry-run" in sys.argv
name, dirs = g.sync_spectro()
dates = (g.load_wiki_dates() or {}).get("ios") or {}

path = g.DATA / "ios.json"
doc = json.loads(path.read_text(encoding="utf-8"))
store = {v["v"]: v for v in doc["versions"]}
before = set(store)
added = g.add_spectro_release_versions("ios", store, dirs.get("ios", []), dates)
print(f"iOS：补建 {added} 个正式版条目（{len(before)} → {len(store)}）")
new = [store[k] for k in store if k not in before]
for v in sorted(new, key=lambda x: [int(n) for n in re.findall(r"\d+", x["v"])]):
    print(f"  + {v['v']:<12} {v.get('released') or '—':<12} {len(v['offers'])} 条目录链接")

if dry:
    sys.exit(0)

for v in store.values():
    v.pop("_seen", None)
    v["major"] = g.major_for("ios", v["v"])
    sizes = [o["size"] for o in v.get("offers") or [] if isinstance(o.get("size"), int) and o["size"] > 0]
    votes = {}
    for s in sizes:
        votes[s] = votes.get(s, 0) + 1
    v["size"] = max(votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if votes else None
    v["offer_count"] = len(v.get("offers") or [])
    v["providers"] = sorted({o["provider"] for o in v.get("offers") or []})
doc["versions"] = sorted(store.values(),
                         key=lambda x: (x.get("released") or "", g.sort_key(x["v"])), reverse=True)
doc["generated"] = datetime.now(timezone.utc).isoformat()
path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
print(f"写回 {path}：{len(doc['versions'])} 个版本")
