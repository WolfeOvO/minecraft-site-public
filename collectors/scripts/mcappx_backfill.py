#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按新版解析器回填 data/windows.json 的 MCAPPX 版本页渠道与包信息卡字段。

为什么单独一个脚本：`sync.py --only mcappx` 会把整个 windows store 重建一遍，
顺带重跑 `merge_release_aliases`，把 `data_cleanup.py` 特意拆出来的独立构建卡
再合回基础版本（实测 963 → 940 张卡）。这里只做**增量回填**：
- 保留现有版本条目与合并状态，只重建 mcappx 的版本页渠道 offer（123云盘 / 日美节点）；
- 补 offer 的 size / MD5 / SHA256、版本 meta 的 mcappx_pkg（安装包ID/类型、最低系统版本）
  与 mcappx_ids（全部 UpdateID）；
- 重算 size / offer_count / providers / sources，排序写回。

用法：
    /usr/bin/python3 scripts/mcappx_backfill.py            # 用缓存（陈旧会沿用旧值）
    /usr/bin/python3 scripts/mcappx_backfill.py --refresh  # 先删版本页缓存，全量重抓（~4 分钟）
    /usr/bin/python3 scripts/mcappx_backfill.py --dry-run
"""
import importlib.util
import json
import sys
from datetime import datetime, timezone

from pathlib import Path
SPEC = str(Path(__file__).resolve().with_name("sync.py"))
spec = importlib.util.spec_from_file_location("gsync", SPEC)
gsync = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = gsync
spec.loader.exec_module(gsync)


def recompute(v):
    sizes = [o["size"] for o in v.get("offers") or []
             if isinstance(o.get("size"), int) and o["size"] > 0]
    votes = {}
    for s in sizes:
        votes[s] = votes.get(s, 0) + 1
    v["size"] = max(votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if votes else v.get("size")
    v["offer_count"] = len(v.get("offers") or [])
    v["providers"] = sorted({o.get("provider") for o in v.get("offers") or [] if o.get("provider")})
    v["sources"] = sorted({o.get("source") for o in v.get("offers") or [] if o.get("source")})


def main():
    """共用严格离线 repair，防止旧回填路径截断 IDs / 改写 artifact。"""
    from collect_source_windows import repair_cached_file
    print(json.dumps(repair_cached_file(gsync, dry="--dry-run" in sys.argv), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
