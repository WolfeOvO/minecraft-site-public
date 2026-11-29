#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""覆盖守护：按「版本名集合」而不是「卡片数」核对数据有没有真的缺东西。

为什么需要：页面上的「N 个版本」是卡片数，同一个发布被并成一条（26.60 + 26.60.4 →
一张 26.60.4）时卡片数会掉，但版本名一个没少。反过来，卡片数没变也可能偷偷少名字。
所以这里只比对名字集合：卡片名 + meta.aliases + meta.merged_builds。

用法：
    python3 scripts/coverage_guard.py            # 与基线比对，少名字则 exit 1
    python3 scripts/coverage_guard.py --update   # 用当前数据重建基线
    python3 scripts/coverage_guard.py --json     # 机器可读输出

基线：data/coverage_baseline.json
"""
import json
import sys
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
BASELINE = DATA / "coverage_baseline.json"
DEVICES = ("java", "android", "ios", "windows", "edu_uwp", "edu_win32", "stardew")


def names_of(doc):
    out = set()
    for v in doc.get("versions") or []:
        out.add(v["v"])
        meta = v.get("meta") or {}
        out |= {a for a in (meta.get("aliases") or []) if a}
        out |= {b for b in (meta.get("merged_builds") or []) if b}
    return out


def snapshot():
    snap = {}
    for dev in DEVICES:
        p = DATA / f"{dev}.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        snap[dev] = {
            "cards": len(doc.get("versions") or []),
            "offers": sum(len(v.get("offers") or []) for v in doc.get("versions") or []),
            "names": sorted(names_of(doc)),
        }
    return snap


def main():
    update = "--update" in sys.argv
    update_if_ok = "--update-if-ok" in sys.argv
    as_json = "--json" in sys.argv
    cur = snapshot()

    if update or not BASELINE.exists():
        BASELINE.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        if as_json:
            print(json.dumps({"baseline": "written", "devices": {d: {"cards": s["cards"], "names": len(s["names"]), "offers": s["offers"]} for d, s in cur.items()}}, ensure_ascii=False))
        else:
            print(f"baseline 已写入 {BASELINE}")
            for d, s in cur.items():
                print(f"  {d:10s} cards={s['cards']:5d} names={len(s['names']):5d} offers={s['offers']:6d}")
        return 0

    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    missing_total = 0
    report = {}
    for dev, s in cur.items():
        b = base.get(dev) or {}
        bn, cn = set(b.get("names") or []), set(s["names"])
        missing, added = sorted(bn - cn), sorted(cn - bn)
        missing_total += len(missing)
        report[dev] = {
            "cards": [b.get("cards"), s["cards"]],
            "offers": [b.get("offers"), s["offers"]],
            "names": [len(bn), len(cn)],
            "missing": missing,
            "added": added,
        }
    if as_json:
        print(json.dumps({"missing_total": missing_total, "devices": report}, ensure_ascii=False))
        return 1 if missing_total else 0

    for dev, r in report.items():
        flag = "MISSING" if r["missing"] else "ok"
        print(f"{dev:10s} {flag:7s} cards {r['cards'][0]}->{r['cards'][1]}  "
              f"names {r['names'][0]}->{r['names'][1]}  offers {r['offers'][0]}->{r['offers'][1]}")
        if r["missing"]:
            print(f"   缺名字 {len(r['missing'])}: {', '.join(r['missing'][:20])}"
                  + (" …" if len(r["missing"]) > 20 else ""))
        if r["added"]:
            print(f"   新增 {len(r['added'])}: {', '.join(r['added'][:8])}"
                  + (" …" if len(r["added"]) > 8 else ""))
    print("结论：" + ("有版本名丢失" if missing_total else "没有任何版本名丢失（卡片数变化只来自合并）"))
    if not missing_total and update_if_ok:
        BASELINE.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        print(f"基线已前移到本轮（{BASELINE}）")
    return 1 if missing_total else 0


if __name__ == "__main__":
    sys.exit(main())
