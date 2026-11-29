"""为每个大版本（如 1.5）找出对应的中文 Minecraft Wiki 页面，写 data/wiki_update_links.json。

四类链接，全部**先用 API 验证页面存在**才写盘（不存在就不写，页面也不显示）：

- `update`  更新词条：`水域更新`、`荒野更新`……（更新名去掉「（第一部分）/（第二阶段）」分册后缀）
- `guide`   玩法指南：`基岩版指南/水域更新`、`Java版指南/水域更新`
- `release` 该大版本段的基础发布版本：`基岩版1.5.0`、`Java版1.13`、`携带版0.14.0`、`教育版1.18.45`
- `record`  版本记录（整代 / 快照 / 远古 / 教育版没有单独词条时的兜底）

前缀随年代变：0.x 是「携带版」（更早还有 `携带版Alpha`），1.x 起「基岩版」；Java 是「Java版」。
候选按优先级排队，一次 `action=query&redirects=1` 批量探测，命中的记录**重定向后的正式标题**。

几处必须推断的场合都有硬证据：

- Windows 包的 Appx 内部版本号（`0.132.0.0`）要还原成发布号（`0.13.2`）才找得到词条
  （`携带版0.13.2` 词条的日期就是 2016-02-04，与包标注日期一致）；
- `1.15.0.x` 是 基岩版1.16.0 的开发版本（`wiki_dev.json` 的 parent），1.15 从未作为正式版发布；
- `0.17.0.x` 被 Wiki 重编号进 1.0.0；
- 教育版 `0.14` / `0.16` 的早期内测构建收录在「教育版内测版本」。
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

# 大版本口径以站点生成器为准（data/*.json 的 major 字段可能滞后：Java 的「特殊版本」
# 在数据里写的是「其他」，页面按 model.major_of() 现算）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from minecraft.model import major_for  # noqa: E402

DATA = Path("/data/minecraft-sources/data")
NAMES = DATA / "update_names.json"
DEVBUILDS = DATA / "wiki_dev.json"
OUT = DATA / "wiki_update_links.json"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
API = "https://zh.minecraft.wiki/api.php"
WIKI = "https://zh.minecraft.wiki/w/"

DEVS = ["android", "ios", "windows", "java", "edu_uwp", "edu_win32"]
BEDROCK = {"android", "ios", "windows"}
EDU = {"edu_uwp", "edu_win32"}

PART_SUFFIX = re.compile(r"[（(](?:第[一二三四]部分|第[一二三四]阶段)[）)]$")
INTERNAL = re.compile(r"^0\.(\d{3,4})$")          # Windows Appx 内部号：0.132 / 0.140 / 0.1600


def table_of(dev):
    return "java" if dev == "java" else "edu" if dev in EDU else "bedrock"


def majors_of(dev):
    """{大版本: [该大版本下的版本号, ...]}（按数据文件顺序）。"""
    path = DATA / f"{dev}.json"
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for v in doc.get("versions") or []:
        name = v.get("v") or ""
        if name:
            out.setdefault(major_for(dev, name), []).append(name)
    return out


def sort_versions(values):
    def key(v):
        return tuple(int(x) for x in re.findall(r"\d+", v)) or (0,)
    return sorted(set(values), key=key, reverse=True)


def internal_to_release(major):
    """Windows Appx 内部号 → 发布号：0.132 → 0.13.2；0.1600 → 0.16.0；0.1601 → 0.16.1。"""
    m = INTERNAL.match(str(major))
    if not m:
        return ""
    digits = m.group(1)
    if len(digits) == 3:
        return f"0.{digits[:2]}.{digits[2]}"
    return f"0.{digits[:2]}.{int(digits[2:])}"


def release_candidates(dev, major, versions):
    if dev == "java":
        return [f"Java版{major}", f"Java版{major}.0"]
    if dev in EDU:
        out = []
        for v in sort_versions(versions):
            out.append(f"教育版{v}")
            if v.endswith(".0") and v.count(".") >= 3:      # 1.18.31.0 这类内部号也试三段号
                out.append(f"教育版{v[:-2]}")
        out += [f"教育版{major}.0", f"教育版{major}"]
        return out
    # 基岩版：0.x 时代词条名是「携带版0.14.0」，更早的还带 Alpha
    cands = [f"基岩版{major}.0", f"携带版{major}.0", f"携带版Alpha {major}.0"]
    if str(major).startswith("0."):
        cands += [f"携带版{major}", f"携带版Alpha {major}", f"基岩版{major}"]
    return cands


def guide_candidates(dev, name, major=None):
    """玩法指南候选。

    0.1–0.13 没有「××更新」主题名，Wiki 的指南按版本段命名（`携带版指南/0.1版本`）；
    0.14 起才按更新名（`携带版指南/主世界更新`）。两种都试，最后一个候选也照样过 API 验证。
    """
    base = PART_SUFFIX.sub("", name or "").strip()
    prefixes = (["Java版指南/"] if dev == "java" else ["教育版指南/"] if dev in EDU
                else ["携带版指南/", "基岩版指南/"] if str(major).startswith("0.")
                else ["基岩版指南/", "携带版指南/"])
    candidates = [prefix + base for prefix in prefixes] if base else []
    # Unnamed updates after Pocket 0.x also have numeric guides (Bedrock
    # 1.6–1.13, Java 1.1–1.3). Candidates still require live API validation.
    if major is not None and re.fullmatch(r"\d+\.\d+", str(major)):
        candidates.extend(prefix + str(major) + "版本" for prefix in prefixes)
    return list(dict.fromkeys(candidates))


def update_candidates(dev, name):
    if not name:
        return []
    base = PART_SUFFIX.sub("", name).strip()
    return [base] if base == name else [base, name]


def devbuild_parents():
    """大版本 → 该大版本全部开发版本的共同父发布版本（wiki_dev.json 的 parent）。"""
    if not DEVBUILDS.exists():
        return {}
    doc = json.loads(DEVBUILDS.read_text(encoding="utf-8"))
    groups = {}
    for build, info in (doc.get("builds") or {}).items():
        parent = (info or {}).get("parent")
        if not parent or "." not in build:
            continue
        # 大版本口径与页面一致：取前两段（1.15.0.56 → 1.15、26.70.22 → 26.70）
        major = ".".join(build.split(".")[:2])
        groups.setdefault(major, set()).add(parent)
    return {k: v.pop() for k, v in groups.items() if len(v) == 1}


def query(titles):
    """批量探测页面是否存在。返回 {请求标题: (是否存在, 正式标题)}。"""
    resp = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        out = subprocess.run(
            ["curl", "-sS", "--compressed", "-A", UA, "--get", API,
             "--data-urlencode", "action=query",
             "--data-urlencode", "format=json",
             "--data-urlencode", "redirects=1",
             "--data-urlencode", f"titles={'|'.join(chunk)}"],
            capture_output=True, text=True, timeout=120)
        if out.returncode != 0:
            raise RuntimeError(f"curl 失败：{out.stderr[:200]}")
        doc = json.loads(out.stdout)
        q = doc.get("query") or {}
        redirects, normalized = {}, {}
        for r in q.get("redirects") or []:
            redirects[r["from"]] = r["to"]
        for n in q.get("normalized") or []:
            normalized[n["from"]] = n["to"]
        present = {}
        for page in (q.get("pages") or {}).values():
            if "missing" in page or page.get("invalid") is not None:
                continue
            present[page["title"]] = True
        for title in chunk:
            cur = normalized.get(title, title)
            for _ in range(5):                     # 跟随重定向链
                if cur in redirects:
                    cur = redirects[cur]
                else:
                    break
            resp[title] = (bool(present.get(cur)), cur)
    return resp


def matches_major(title, major):
    """词条标题必须是「前缀 + 该大版本号」，否则是重定向残渣（基岩版1.15.0 → 基岩版1.16.0）。"""
    m = re.match(r"^(?:基岩版|携带版Alpha\s|携带版|Java版|教育版)(.+)$", title)
    if not m:
        return False
    rest = m.group(1).strip()
    return rest == str(major) or rest.startswith(f"{major}.")


# 整代 / 无单一发布版本的桶 → 版本记录页（anchor 为空表示整页）
RECORD = {
    ("bedrock", "26.x"): ("基岩版版本记录", "26.x", "该代全部正式版与发布日期"),
    ("java", "26.x"): ("Java版版本记录", "26.x", "该代全部正式版与发布日期"),
    ("java", "远古版本"): ("Java版版本记录", "Classic",
                       "Classic / Indev / Infdev / Alpha / Beta 各版本的发布时间"),
    ("java", "快照"): ("Java版版本记录/开发版本", "", "历次快照与预发布版本的完整清单"),
    # 页面上这批版本的大版本名是「特殊版本」（model.major_of 现算），不是数据里的「其他」
    ("java", "特殊版本"): ("Java版版本记录/开发版本", "其他", "愚人节版本等非常规版本的清单"),
    ("edu", "记录"): ("教育版版本记录", "", "教育版各版本的发布时间与平台"),
}

# 只能写死的特例（都有实测依据）
NOTES = {
    ("bedrock", "0.17"): ("携带版1.0.0", "Wiki 已把 0.17.0 重编号为 1.0.0，没有独立的 0.17 词条"),
}
# 0.17 的指南：0.17.0.x 是 1.0.0（末影更新）的开发版本，指南按更新名收在「携带版指南/末影更新」
GUIDE_OVERRIDES = {("bedrock", "0.17"): "携带版指南/末影更新"}
EDU_BETA = ("0.14", "0.16")     # 早期教育版内测构建统一收录在「教育版内测版本」


def pick(cands, answered, major=None):
    """major 非空时只认「前缀 + 该大版本号」的词条（版本页）；更新词条/指南不适用该规则。"""
    for cand in cands:
        ok, title = answered.get(cand, (False, cand))
        if ok and (major is None or matches_major(title, major)):
            return {"page": title, "url": WIKI + title.replace(" ", "_")}
    return None


def record_wikitext(page):
    out = subprocess.run(
        ['curl', '-fsS', '--compressed', '--max-time', '60', '-A', UA, '--get', API,
         '--data-urlencode', 'action=parse', '--data-urlencode', 'prop=wikitext',
         '--data-urlencode', 'format=json', '--data-urlencode', 'page=' + page],
        capture_output=True, text=True, timeout=90)
    out.check_returncode()
    doc = json.loads(out.stdout)
    if 'parse' not in doc:
        raise RuntimeError(f'{page}: missing parse response')
    return doc['parse']['wikitext']['*']


def parse_theme_records(text, dev):
    """Collect every named drop from version-record tables, in source order.

    Java rowspan groups use the oldest explicit release, not the first hotfix.
    Bedrock/Education name their first release directly in the same table row.
    Missing names are not inherited into unnamed future updates.
    """
    text = re.sub(r'<!--[\s\S]*?-->', '', text)
    prefix = 'Java版' if dev == 'java' else '教育版' if dev in EDU else '(?:基岩版|携带版(?:Alpha\\s)?)'
    release_re = re.compile(r'^' + prefix + r'(\d+(?:\.\d+)+)$')
    out = {}
    for table in re.findall(r'\{\|[^\n]*\n[\s\S]*?\n\|\}', text):
        current = None
        for row in re.split(r'(?m)^\|-.*$', table)[1:]:
            links = re.findall(r'\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]', row)
            releases = [link for link in links if release_re.fullmatch(link)]
            if not releases:
                continue
            candidates = links[:links.index(releases[0])] if dev == 'java' else links
            names = [link for link in candidates if not re.match(
                r'^(?:Java版|基岩版|携带版|教育版|Minecraft|File|Category|\d)', link)
                and '/' not in link and ':' not in link and link not in ['指南', '版本', '开发版本']]
            if names:
                name = names[0]
                major = major_for(dev, release_re.fullmatch(releases[0]).group(1))
                groups = out.setdefault(major, [])
                current = next((g for g in groups if g['name'] == name), None)
                if current is None:
                    current = {'name': name, 'update': update_candidates(dev, name),
                               'guide': [], 'release': []}
                    groups.append(current)
                guides = [link for link in links if '指南/' in link]
                current['guide'] = list(dict.fromkeys(current['guide'] + (guides or guide_candidates(dev, name))))
            elif dev != 'java':
                current = None
            if current is not None:
                current['release'] = list(dict.fromkeys(current['release'] + releases))
        # Never carry a rowspan group into the next version table.
    for groups in out.values():
        for group in groups:
            group['release'].sort(key=lambda v: tuple(map(int, re.findall(r'\d+', v))))
    return out


def main():
    names = json.loads(NAMES.read_text(encoding="utf-8")) if NAMES.exists() else {}
    table_names = {"bedrock": names.get("bedrock") or {}, "java": names.get("java") or {}}
    theme_records = {}
    for kind, dev, title in [('bedrock', 'android', '基岩版版本记录'),
                             ('java', 'java', 'Java版版本记录'),
                             ('edu', 'edu_uwp', '教育版版本记录')]:
        theme_records[kind] = parse_theme_records(record_wikitext(title), dev)
    parents = devbuild_parents()
    devbuilds = {}
    if DEVBUILDS.exists():
        devbuilds = (json.loads(DEVBUILDS.read_text(encoding="utf-8")) or {}).get("builds") or {}

    def majors_all(dev):
        """数据文件里的大版本 + Wiki 有词条但站内只有占位页的大版本（如 Windows 0.17）。"""
        majors = majors_of(dev)
        if dev not in ("android", "windows"):     # wiki_only 占位页只注入这两个平台
            return majors
        for build in devbuilds:
            major = ".".join(build.split(".")[:2])
            if major.startswith("26."):
                major = "26.x"
            if major not in majors:
                majors[major] = [build]
        return majors

    # 1) 收集全部候选标题，一次性批量探测（几个请求跑完全站）
    plan, titles = {}, []

    def add_title(t):
        if t and t not in titles:
            titles.append(t)

    for dev in DEVS:
        for major, versions in majors_all(dev).items():
            key = table_of(dev)
            name = "" if dev in EDU else (table_names.get(key) or {}).get(major) or ""
            spec = {
                "name": name,
                "update": update_candidates(dev, name),
                "guide": guide_candidates(dev, name, major),
                "release": release_candidates(dev, major, versions),
            }
            mapped = internal_to_release(major)
            if mapped:                                  # Windows 内部号 → 发布号
                spec["mapped"] = mapped
                spec["release"] = [f"携带版{mapped}", f"基岩版{mapped}"] + spec["release"]
                # 指南按发布号所属的版本段找：0.132 → 0.13（携带版指南/0.13版本）、0.1600 → 0.16（Boss更新）
                mapped_major = ".".join(mapped.split(".")[:2])
                spec["guide"] = guide_candidates(
                    dev, (table_names.get(key) or {}).get(mapped_major) or "", mapped_major)
            override = GUIDE_OVERRIDES.get((key, str(major)))
            if override:
                spec["guide"] = [override]
            parent = parents.get(str(major))
            if parent and dev in BEDROCK:               # 开发版本 → 父发布版本
                spec["parent"] = parent
                spec["release"].append(f"基岩版{parent}")
            # 重编号 / 从未发布的版本段：基础发布版本属于**另一个**大版本段时
            # （0.17 → 携带版1.0.0、1.15 → 基岩版1.16.0），这些构建在 Wiki 上是
            # 「<基础发布版本>/测试版本」子页，顶部要一起挂上（2026-10-29 用户指出）。
            spec["dev"] = []
            mj = str(major)
            if dev in BEDROCK and not spec.get("mapped") and not mj.endswith(".x"):
                pages = list(spec["release"])
                note0 = NOTES.get((table_of(dev), mj))
                if note0:
                    pages.append(note0[0])
                for cand in pages:
                    m = re.match(r"^(?:基岩版|携带版)(\d+\.\d+)", cand)
                    if not m or "/" in cand:
                        continue
                    if mj == m.group(1):
                        continue        # 同一段：基础发布版本就是本页的正式版，不加子页
                    probe = cand + "/测试版本"
                    if probe not in spec["dev"]:
                        spec["dev"].append(probe)
            themes = (theme_records.get(key) or {}).get(major) or []
            spec['themes'] = themes if len(themes) > 1 or str(major).endswith('.x') else []
            plan[(dev, major)] = spec
            for theme in spec['themes']:
                for kind in ('update', 'guide', 'release'):
                    for cand in theme[kind]:
                        add_title(cand)
            for kind in ("update", "guide", "release", "dev"):
                for cand in spec[kind]:
                    add_title(cand)

    for page, _anchor, _desc in RECORD.values():
        add_title(page)
    add_title("教育版内测版本")

    answered = query(titles)
    record_ok = {page: answered.get(page, (False, page))[0] for page in
                 {p for p, _a, _d in RECORD.values()}}

    doc = {"source": "zh.minecraft.wiki（API action=query，逐条验证页面存在）",
           "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "generated_bjt": (datetime.now(timezone.utc) + timedelta(hours=8))
                            .strftime("%Y-%m-%d %H:%M"),
           "wiki": WIKI, "devices": {}}

    stats = {}
    for (dev, major), spec in plan.items():
        key = table_of(dev)
        entry = {}
        for kind in ("update", "guide"):
            hit = pick(spec[kind], answered)
            if hit:
                entry[kind] = hit

        release = pick(spec["release"], answered, spec.get("mapped") or major)
        if release and spec.get("mapped"):
            release["label"] = "对应发布版本"
            # A major key is not an internal package number. Never append .0.0.
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from minecraft.wiki_binding import internal_release_description
            release["desc"] = internal_release_description(dev, major, spec['mapped'])
        if not release and spec.get("parent"):
            ok, title = answered.get(f"基岩版{spec['parent']}", (False, ""))
            if ok:
                release = {"page": title, "url": WIKI + title.replace(" ", "_"),
                           "label": "所属发布版本",
                           "desc": f"{major}.x 是 {title} 的开发版本，{major} 从未作为正式版发布"}
        note = NOTES.get((key, str(major)))
        if note and not release:
            page, text = note
            release = {"page": page, "url": WIKI + page.replace(" ", "_"), "note": text}
        if not release and dev in EDU and str(major) in EDU_BETA:
            ok, title = answered.get("教育版内测版本", (False, "教育版内测版本"))
            if ok:
                release = {"page": title, "url": WIKI + title.replace(" ", "_"),
                           "label": "内测版本记录",
                           "desc": "教育版早期内测构建统一收录在该页"}
        if release:
            entry["release"] = release
        for probe in spec.get("dev") or []:
            ok, title = answered.get(probe, (False, ""))
            if ok:
                entry["dev"] = {"page": title, "url": WIKI + title.replace(" ", "_"),
                                "label": "测试版本记录"}
                break

        # 整代 / 快照 / 远古 / 教育版兜底：给版本记录页
        for watch, (page, anchor, desc) in RECORD.items():
            if watch[0] != key or entry.get("release"):
                continue
            if watch[1] == "记录" or watch[1] == str(major) \
                    or str(major).startswith(watch[1]):
                if record_ok.get(page):
                    url = WIKI + page.replace(" ", "_") + (f"#{anchor}" if anchor else "")
                    entry["record"] = {"page": page, "url": url, "desc": desc}
                break

        resolved_themes = []
        for theme in spec.get('themes') or []:
            update = pick(theme['update'], answered)
            if not update:
                continue
            group = {'name': theme['name'], 'update': update}
            guide = pick(theme['guide'], answered)
            if guide:
                group['guide'] = guide
            for cand in theme['release']:
                hit = pick([cand], answered)
                if hit and hit['page'] in theme['release']:
                    group['release'] = hit
                    break
            resolved_themes.append(group)
        if resolved_themes:
            entry['themes'] = resolved_themes
        if entry.get("update") or entry.get("release") or entry.get("record") or entry.get("dev") or entry.get('themes'):
            if spec["name"]:
                entry["name"] = spec["name"]
            doc["devices"].setdefault(dev, {})[major] = entry
            stats[dev] = stats.get(dev, 0) + 1

    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"已写 {OUT}：", ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))
    for probe in ("1.5", "1.15", "26.x", "0.132", "0.1600", "其他"):
        got = next(((doc["devices"].get(d) or {}).get(probe) for d in DEVS
                    if (doc["devices"].get(d) or {}).get(probe)), None)
        print(f"  {probe} =", json.dumps(got, ensure_ascii=False))
    left = []
    for dev in DEVS:
        for major in majors_all(dev):
            if major not in (doc["devices"].get(dev) or {}):
                left.append(f"{dev}/{major}")
    print("仍无链接：", ", ".join(left) or "无")
    return 0


if __name__ == "__main__":
    sys.exit(main())
