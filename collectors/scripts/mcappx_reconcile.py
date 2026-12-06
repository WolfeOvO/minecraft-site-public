#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCAPPX v2 API 对账：把 data.mcappx.com/v2/bedrock.json 里我们缺的版本/链接补进 windows.json。

背景（2026-10-26）：sync_mcappx 已用这个 API，但库里有 11 个老 Beta（1.7.0.2 / 1.10.0.4 /
1.11.0.1……）整条缺失，另有部分架构变体的 UpdateID 没进库。这个脚本按官方文档
（https://www.mcappx.com/dev-docs/data-source/）逐版本对账，幂等，可每轮同步后跑。

规则：
- 缺失版本 → 新建条目（channel 按 Type：Release/Beta/Preview）；
- 已存在 → 只补缺失的 offer（GDK msixvc 直链 / UWP UpdateID），不重复添加；
- 体积、offer_count、providers、major 重算；最后按发布日重排；
- 同时更新 catalog.json 里 windows 的 count / majors。

用法：/usr/bin/python3 scripts/mcappx_reconcile.py [--dry-run]
"""
import importlib.util
import json
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

from pathlib import Path
SPEC = str(Path(__file__).resolve().with_name("sync.py"))
spec = importlib.util.spec_from_file_location("gsync", SPEC)
gsync = importlib.util.module_from_spec(spec)
sys.modules["gsync"] = gsync
spec.loader.exec_module(gsync)

API = "https://data.mcappx.com/v2/bedrock.json"
STATUS = {3: "已归档（可下载）", 2: "已收录", 1: "未发布/待证实", 0: "已丢失"}
CH_MAP = {"Release": "release", "Beta": "beta", "Preview": "preview"}


def fetch():
    req = Request(API, headers={"User-Agent": "Mozilla/5.0 Chrome/126"})
    with urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def ensure_offers(version, ent, stats):
    build = ent.get("BuildType") or ""
    page = version["meta"].get("page") or ""
    have_urls = {o["url"] for o in version["offers"]}
    have_ids = " ".join(o.get("note") or "" for o in version["offers"])
    # sync.py 对每个变体只写一条 UpdateID offer（note 里最多列两个 ID），
    # 剩下的 ID 不是「缺失」——按架构判断变体是否已覆盖，
    # 否则每轮对账都会给同一变体再堆几十个按钮（实测会多出 810 条）。
    have_uid_arch = {o.get("arch") or "" for o in version["offers"]
                     if (o.get("provider") or "").startswith("Microsoft Store")}
    for var in ent.get("Variations") or []:
        arch = var.get("Arch") or ""
        md5 = var.get("MD5") or ""
        status = STATUS.get(var.get("ArchivalStatus"), str(var.get("ArchivalStatus")))
        osbuild = var.get("OSbuild") or ""
        for md in var.get("MetaData") or []:
            md = str(md)
            if md.startswith("http"):
                if md in have_urls:
                    continue
                gsync.add_offer(version, gsync.offer(
                    "mcappx", "Xbox CDN · MSIXVC" if build == "GDK" else "Xbox CDN",
                    md, kind="direct", arch=arch, checksum_type="md5", checksum=md5,
                    scope="package",
                    note=f"{build} 原始包 · {status}" + (f" · OS {osbuild}" if osbuild else "")))
                have_urls.add(md)
                stats["offers"] += 1
            else:
                if md in have_ids or arch in have_uid_arch:
                    continue
                gsync.add_offer(version, gsync.offer(
                    "mcappx", "Microsoft Store · UpdateID", page, kind="updateid",
                    arch=arch, scope="package",
                    note=f"{build} UpdateID {md}" + (f" · OS {osbuild}" if osbuild else "")))
                have_ids += " " + md
                have_uid_arch.add(arch)
                stats["offers"] += 1


def main():
    """共用严格离线 repair，防止旧回填路径截断 IDs / 改写 artifact。"""
    from collect_source_windows import repair_cached_file
    print(json.dumps(repair_cached_file(gsync, dry="--dry-run" in sys.argv), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
