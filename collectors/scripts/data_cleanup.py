#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据清理：把「既在 base.merged_builds 里、又作为独立版本存在」的重复条目拆干净。

场景（2026-10-26）：merge_release_aliases 早先把 26.44.3 并进了 26.44，
之后重新同步又把 26.44.3 作为独立版本写回来了 —— 于是同一批链接在两条卡片上各出现一次。
这里：
1. build 版本已经独立存在 → 从 base 的 merged_builds 里移除，并把 base 中同源同 URL 的
   offer 删掉（链接归它自己那条卡片）；
2. build 版本不存在 → merged_builds 保持原样（旧数据仍按聚合展示）；
3. 重算 size / offer_count / providers / sources，并按发布日重排。

用法：/usr/bin/python3 scripts/data_cleanup.py [--dry-run]
"""
import importlib.util
import json
import sys

SPEC = "/data/minecraft-sources/scripts/sync.py"
spec = importlib.util.spec_from_file_location("gsync", SPEC)
gsync = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = gsync
spec.loader.exec_module(gsync)

DEVICES = ("android", "ios", "windows", "stardew")


def recompute(v):
    sizes = [o["size"] for o in v.get("offers") or []
             if isinstance(o.get("size"), int) and o["size"] > 0]
    votes = {}
    for s in sizes:
        votes[s] = votes.get(s, 0) + 1
    v["size"] = max(votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if votes else v.get("size")
    v["offer_count"] = len(v.get("offers") or [])
    v["providers"] = sorted({o["provider"] for o in v.get("offers") or [] if o.get("provider")})
    v["sources"] = sorted({o["source"] for o in v.get("offers") or [] if o.get("source")})


def main():
    dry = "--dry-run" in sys.argv
    for dev in DEVICES:
        path = gsync.DATA / f"{dev}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        by = {v["v"]: v for v in doc["versions"]}
        split, dropped = [], 0
        for base_name, base in list(by.items()):
            merged = (base.get("meta") or {}).get("merged_builds") or []
            keep = []
            for build in merged:
                child = by.get(build)
                if not child:
                    keep.append(build)
                    continue
                child_urls = {(o.get("source"), o.get("url")) for o in child.get("offers") or []}
                before = len(base.get("offers") or [])
                base["offers"] = [o for o in (base.get("offers") or [])
                                  if (o.get("source"), o.get("url")) not in child_urls]
                dropped += before - len(base["offers"])
                split.append(f"{base_name}↔{build}")
            if keep != merged:
                base["meta"]["merged_builds"] = keep
                if not keep:
                    base["meta"].pop("merged_builds", None)
                recompute(base)
        if split:
            doc["versions"] = sorted(by.values(),
                                     key=lambda x: (x.get("released") or "", gsync.sort_key(x["v"])),
                                     reverse=True)
            if not dry:
                path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            print(f"{dev}: {len(split)} 组拆分（{', '.join(split[:6])}…），移除重复 offer {dropped}")
        else:
            print(f"{dev}: 无需处理")
    return 0


if __name__ == "__main__":
    sys.exit(main())
