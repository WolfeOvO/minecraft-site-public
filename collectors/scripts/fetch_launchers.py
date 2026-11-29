#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取 MCiSEE 的启动器清单（开源项目：https://github.com/teaSummer/MCiSEE）。

产出 data/launchers.json：{generated, source, data: {AndroidLauncher: [...], ...}}
缓存 7 天，抓不到就沿用旧文件（生成器只读这个文件）。
"""
import json
import subprocess
import sys
import time
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
OUT = DATA / "launchers.json"
URL = "https://raw.githubusercontent.com/teaSummer/MCiSEE/main/data/launcher.json"
TTL = 7 * 86400
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def fresh():
    return OUT.exists() and time.time() - OUT.stat().st_mtime < TTL


def main():
    if fresh() and "--force" not in sys.argv:
        print("launchers: 缓存仍新鲜，跳过")
        return 0
    raw = subprocess.run(["curl", "-sS", "-A", UA, "-H", "Accept: application/json", URL],
                         capture_output=True, text=True, timeout=120).stdout
    try:
        payload = json.loads(raw)
    except ValueError:
        print("launchers: 上游返回非 JSON，保留旧文件", file=sys.stderr)
        return 1
    doc = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "https://github.com/teaSummer/MCiSEE",
        "data": payload,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    counts = {k: len(v) for k, v in payload.items() if isinstance(v, list)}
    print(f"launchers: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
