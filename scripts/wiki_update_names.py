"""从中文 Minecraft Wiki 提取「大版本 → 更新名」，写 data/update_names.json。

页面（wikitext，API 用 curl + 浏览器 UA 才能过 Anubis，requests 会被挡）：

- 基岩版：`基岩版版本记录` —— 每个 1.X.0 的版本表里有一行
  `| '''[[基岩版1.19.0|1.19.0]]'''<br>（[[荒野更新]]）`，名字直接在括号里；
  1.17 / 1.18 额外带「（第一部分）/（第二部分）」。
- Java 版：`Java版版本记录` —— 按 `=== 1.21 ===` 分节，节内表格是
  「新 → 旧」，每个投放批次独占一个 `rowspan` 名字行；**最后一个** rowspan
  名字才是该大版本的正式名（1.21 → 棘巧试炼，而不是后期投放的「群骑纷争」）。

只写有名字的大版本：Wiki 没起名的（Bedrock 1.15、1.12 等；Java 1.1–1.3）
一律不写，页面就不显示名字，绝不编。
"""

import json
import re
import subprocess
import sys
from pathlib import Path

DATA = Path("/data/minecraft-sources/data")
OUT = DATA / "update_names.json"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
API = "https://zh.minecraft.wiki/api.php"

BEDROCK_ROW = re.compile(
    r"'''\[\[(?:基岩版|携带版)(\d+\.\d+)\.0\|[^\]]*\]\]'''<br\s*/?>\s*"
    r"（\[\[([^\]|#]+)\]\](（第[一二三四]部分）|第[一二三四]阶段)?")
JAVA_SECTION = re.compile(r"\n===\s*(\d+\.\d+)\s*===\n")
JAVA_NAME = re.compile(r"\|\s*(?:rowspan=\d+\s*\|\s*)?\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]")


def wikitext(page):
    out = subprocess.run(
        ["curl", "-sS", "--compressed", "-A", UA, "--get", API,
         "--data-urlencode", f"page={page}",
         "--data-urlencode", "action=parse",
         "--data-urlencode", "prop=wikitext",
         "--data-urlencode", "format=json"],
        capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"curl 失败：{out.stderr[:200]}")
    doc = json.loads(out.stdout)
    if "parse" not in doc:
        raise RuntimeError(f"{page} 没有 parse 结果：{str(doc)[:200]}")
    return doc["parse"]["wikitext"]["*"]


def clean(name):
    name = name.strip()
    if not name or "指南" in name or name.endswith("版本"):
        return ""
    if name.startswith(("Java版", "基岩版", "携带版", "Minecraft", "File", "Category")):
        return ""
    return name


def bedrock():
    wt = wikitext("基岩版版本记录")
    found = {}
    for m in BEDROCK_ROW.finditer(wt):
        major, name, part = m.group(1), clean(m.group(2)), m.group(3) or ""
        if not name:
            continue
        # 「第X阶段」写成括号形式，和「（第一部分）」保持一致
        if part.startswith("第"):
            part = f"（{part}）"
        found.setdefault(major, name + part)
    return found


def java():
    wt = wikitext("Java版版本记录")
    parts = JAVA_SECTION.split(wt)
    found = {}
    for i in range(1, len(parts), 2):
        major, body = parts[i], parts[i + 1]
        candidates = []
        for m in JAVA_NAME.finditer(body):
            name = clean(m.group(1))
            if name and not re.match(r"^\d", name):
                candidates.append(name)
        # 新 → 旧排列：最后一个 rowspan 名字 = 该大版本首个正式版所在的投放名
        if candidates:
            found[major] = candidates[-1]
    return found


def main():
    doc = {"source": "zh.minecraft.wiki（基岩版版本记录 / Java版版本记录）",
           "bedrock": bedrock(), "java": java()}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"bedrock {len(doc['bedrock'])} 个更新名，java {len(doc['java'])} 个 → {OUT}")
    print("  bedrock:", ", ".join(f"{k}={v}" for k, v in list(doc["bedrock"].items())[:6]), "…")
    print("  java:", ", ".join(f"{k}={v}" for k, v in list(doc["java"].items())[:6]), "…")
    return 0


if __name__ == "__main__":
    sys.exit(main())
