#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate VitePress markdown pages + sidebar from data/*.json."""
import json
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
DOCS = BASE / "docs"

DEVICES = {
    "java": "Java 版",
    "android": "基岩版 · Android",
    "ios": "基岩版 · iOS",
    "windows": "基岩版 · Windows",
}
CH_LABEL = {
    "release": ("正式版", "release"),
    "beta": ("测试版", "beta"),
    "preview": ("预览版", "preview"),
    "snapshot": ("快照", "snapshot"),
    "old": ("远古版本", "old"),
    "directory": ("目录", "dir"),
}
SRC_NAME = {
    "mojang": "Mojang",
    "mcdl": "MCDL",
    "mcapks": "MCAPKS",
    "mcappx": "MCAPPX",
    "spectro": "星月",
}


def esc(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def slug(s):
    s = str(s)
    if s in ("远古版本",):
        return "legacy"
    s = s.replace(".", "-").replace(" ", "-")
    s = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]", "", s)
    return s or "other"


def anchor(v):
    a = re.sub(r"[^0-9A-Za-z]+", "-", str(v)).strip("-")
    return "v" + (a or "x")


def fmt_size(n):
    if not isinstance(n, (int, float)) or n <= 0:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def version_url(dev, v):
    return f"/{dev}/{slug(v['major'])}/#{anchor(v['v'])}"


def offer_btn(o, dev):
    provider = o.get("provider") or "下载"
    arch = o.get("arch") or ""
    note = o.get("note") or ""
    size = fmt_size(o.get("size"))
    kind = o.get("kind") or "share"
    url = o.get("url") or ""
    if not url:
        return ""
    label = provider
    extra = []
    if arch and arch not in provider:
        extra.append(arch)
    if size:
        extra.append(size)
    cls = "dl-btn"
    if kind == "direct":
        cls += " is-direct"
    elif kind in ("updateid", "page", "link"):
        cls += " is-page"
    if o.get("password"):
        extra.append("提取码 " + o["password"])
    tip = " · ".join(x for x in (note, " / ".join(extra)) if x)
    sub = f"<span class=\"dl-sub\">{esc(' · '.join(extra))}</span>" if extra else ""
    return (f'<a class="{cls}" href="{esc(url)}" target="_blank" rel="noopener nofollow" '
            f'title="{esc(tip)}">{esc(label)}{sub}</a>')


def version_card(v, dev):
    ch, chcls = CH_LABEL.get(v.get("channel"), ("版本", "other"))
    meta = []
    if v.get("released"):
        meta.append(v["released"])
    size = fmt_size(v.get("size"))
    if size:
        meta.append(size)
    if v.get("offer_count"):
        meta.append(f"{v['offer_count']} 个下载")
    srcs = " · ".join(SRC_NAME.get(s, s) for s in v.get("sources", []))
    if srcs:
        meta.append(srcs)
    btns = "".join(offer_btn(o, dev) for o in v.get("offers", []))
    note = ""
    if v.get("notes"):
        n = str(v["notes"]).strip().replace("\n", " ")
        if len(n) > 160:
            n = n[:160] + "…"
        note = f'<p class="ver-note">{esc(n)}</p>'
    if not btns:
        btns = '<span class="dl-empty">此条目暂无可用下载，见来源页</span>'
    return f'''<section class="ver" id="{anchor(v['v'])}">
  <div class="ver-head">
    <span class="ver-no">{esc(v['v'])}</span>
    <span class="badge b-{chcls}">{ch}</span>
    <span class="ver-meta">{esc(' · '.join(meta))}</span>
  </div>
  {note}
  <div class="dl-row">{btns}</div>
</section>'''


def dir_card(d):
    btns = "".join(offer_btn(o, "") for o in d.get("offers", []))
    meta = [x for x in (d.get("release"), d.get("size")) if x]
    bits = []
    if d.get("support"):
        bits.append(d["support"])
    if d.get("arch"):
        bits.append("架构：" + d["arch"])
    if d.get("type"):
        bits.append(d["type"])
    if d.get("note") and d["note"] not in ("无", "-"):
        bits.append(d["note"])
    if d.get("build"):
        bits.append("构建：" + d["build"])
    note = "；".join(bits)
    if len(note) > 220:
        note = note[:220] + "…"
    return f'''<section class="ver dir" id="{anchor(d['v'])}">
  <div class="ver-head">
    <span class="ver-no">{esc(d['v'])}</span>
    <span class="badge b-dir">目录归档</span>
    <span class="ver-meta">{esc(' · '.join(meta))}</span>
  </div>
  <p class="ver-note">{esc(note)}</p>
  <div class="dl-row">{btns or '<span class="dl-empty">此源此平台暂无链接</span>'}</div>
</section>'''


def load(dev):
    p = DATA / f"{dev}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def group_majors(majors):
    """Group major pages by leading segment for the sidebar."""
    groups = {}
    order = []
    for m in majors:
        key = m["major"]
        if key == "远古版本":
            g = "远古版本"
        else:
            seg = key.split(".")[0]
            g = f"{seg}.x"
        if g not in groups:
            groups[g] = []
            order.append(g)
        groups[g].append(m)
    return [(g, groups[g]) for g in order]


def write_public_data(dev, doc):
    """Slim client-side dataset + SSR payload for the latest-version card."""
    def sort_key(v):
        return (v.get("released") or "", [int(n) for n in re.findall(r"\d+", v["v"])[:4]])

    versions = sorted(doc.get("versions") or [], key=sort_key, reverse=True)
    slim = [public_version(v) for v in versions]
    pub = DOCS / "public" / "data"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / f"{dev}.json").write_text(json.dumps(slim, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    rel = [public_version(v) for v in versions if v.get("channel") == "release"][:6]
    test = [public_version(v) for v in versions if v.get("channel") != "release"][:6]
    latest_dir = DOCS / ".vitepress" / "theme" / "latest"
    latest_dir.mkdir(parents=True, exist_ok=True)
    (latest_dir / f"{dev}.json").write_text(
        json.dumps({"release": rel, "test": test}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def public_links(v):
    m = v.get("meta") or {}
    out = {}
    for k in ("wiki", "official", "news", "page"):
        if m.get(k):
            out[k] = m[k]
    for val in m.values():
        if isinstance(val, dict):
            for k in ("wiki", "official", "news", "page"):
                if val.get(k) and k not in out:
                    out[k] = val[k]
    return out


def public_version(v):
    offers = []
    for o in v.get("offers") or []:
        item = {k: o.get(k) for k in ("source", "provider", "kind", "url", "arch", "size", "note", "password") if o.get(k)}
        if item.get("url"):
            offers.append(item)
    return {
        "v": v["v"],
        "channel": v.get("channel") or "",
        "released": v.get("released") or "",
        "size": v.get("size") or None,
        "notes": (v.get("notes") or "")[:280],
        "links": public_links(v),
        "offers": offers,
    }


def write_device(dev, doc):
    d = DOCS / dev
    d.mkdir(parents=True, exist_ok=True)
    versions = doc.get("versions") or []
    dirs = doc.get("directories") or []
    majors = {}
    for v in versions:
        majors.setdefault(v["major"], []).append(v)

    # major pages
    for major, arr in majors.items():
        arr = sorted(arr, key=lambda x: (x.get("released") or "", [int(n) for n in re.findall(r"\d+", x["v"])[:4]]), reverse=True)
        cards = "\n".join(version_card(v, dev) for v in arr)
        title = f"{DEVICES[dev]} · {major}"
        content = f'''---
title: {title}
---

# {DEVICES[dev]} · {major}

<p class="page-lead">共 <b>{len(arr)}</b> 个版本，按发布时间倒序。点击版本号可复制锚点。</p>

{cards}
'''
        (d / f"{slug(major)}.md").write_text(content, encoding="utf-8")

    # device overview
    rel = [v for v in versions if v["channel"] == "release"][:10]
    other = [v for v in versions if v["channel"] != "release"][:6]
    major_cards = []
    for m in sorted(majors, key=lambda x: [int(n) for n in re.findall(r"\d+", x)[:3]], reverse=True):
        cnt = len(majors[m])
        latest = sorted(majors[m], key=lambda x: (x.get("released") or ""), reverse=True)[0]
        latest_rel = next((x["v"] for x in majors[m] if x["channel"] == "release"), latest["v"])
        major_cards.append(
            f'<a class="major-card" href="/{dev}/{slug(m)}"><span class="mc-t">{esc(m)}</span>'
            f'<span class="mc-c">{cnt} 个版本</span><span class="mc-l">最新 {esc(latest_rel)}</span></a>')
    latest_rows = "".join(version_card(v, dev) for v in rel)
    other_rows = "".join(version_card(v, dev) for v in other)
    note = ""
    if dirs:
        note = f'<p class="page-lead">另有 <b>{len(dirs)}</b> 条来自星月的<strong>目录归档</strong>（整目录分享，非精确小版本文件），见页面底部。</p>'
    content = f'''---
title: {DEVICES[dev]} 版本库
---

# {DEVICES[dev]} 版本库

<p class="page-lead">共 <b>{len(versions)}</b> 个可下载版本，{len(majors)} 个大版本。数据来自 Mojang / MCDL / MCAPKS / MCAPPX / 星月，同步时间见 <a href="/sources">来源页</a>。</p>

{note}

## 最新版本

<McLibrary device="{dev}" />

## 按大版本浏览

<div class="major-grid">{''.join(major_cards)}</div>
'''
    if dirs:
        dcards = "\n".join(dir_card(x) for x in sorted(dirs, key=lambda y: [int(n) for n in re.findall(r"\d+", y["v"])[:3]], reverse=True))
        content += f'''
<h2 id="dirs">目录归档（星月）</h2>

<p class="page-lead">该来源按「大版本目录」分享，链接是整目录（OneDrive / 网盘），不是单个精确版本文件；请以目录内实际内容为准。</p>

{dcards}
'''
    (d / "index.md").write_text(content, encoding="utf-8")
    return majors, dirs


def write_home(catalog):
    devs = catalog.get("devices") or {}
    cards = []
    for key, name in DEVICES.items():
        d = devs.get(key) or {}
        cards.append(f'''<a class="dev-card" href="/{key}/">
  <span class="dev-kicker">{esc(d.get('latest_release') or '—')}</span>
  <span class="dev-name">{name}</span>
  <span class="dev-count">{d.get('count', 0)} 个版本</span>
</a>''')
    rows = []
    for key, name in DEVICES.items():
        d = devs.get(key) or {}
        if d.get("latest_release"):
            rows.append(f'<li><a href="/{key}/"><b>{name}</b></a> 最新正式版 <code>{esc(d["latest_release"])}</code>'
                        f'<span>共 {d.get("count", 0)} 个版本</span></li>')
    (DOCS / "index.md").write_text(f'''---
layout: page
title: MC 版本库
---

<Home />
''', encoding="utf-8")
    return cards


def write_sources(catalog):
    rows = []
    for s in catalog.get("sources") or []:
        st = '<span class="ok">正常</span>' if s.get("ok") else f'<span class="bad">失败</span>'
        last = (s.get("last_sync") or "")[:16].replace("T", " ")
        rows.append(f'<tr><td><a href="{esc(s["homepage"])}" target="_blank" rel="noopener">{esc(s["name"])}</a></td>'
                    f'<td>{s.get("count", 0)}</td><td>{st}</td><td>{esc(last)}</td>'
                    f'<td>{esc(s.get("error") or "—")}</td></tr>')
    ext = []
    for s in catalog.get("external") or []:
        ext.append(f'<li><a href="{esc(s["homepage"])}" target="_blank" rel="noopener">{esc(s["name"])}</a>'
                   f'<span>{esc(s.get("note", ""))}</span></li>')
    gen = (catalog.get("generated") or "")[:16].replace("T", " ")
    content = f'''---
title: 来源与致谢
---

# 来源与致谢

<p class="page-lead">本站只做版本索引：下载文件全部由上游站点提供，本站不存储游戏文件。最后同步：<code>{esc(gen)} UTC</code>。</p>

## 编程接入的来源

<table class="src-table">
<thead><tr><th>来源</th><th>版本数</th><th>状态</th><th>最后同步(UTC)</th><th>错误</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table>

## 外链来源

<p class="page-lead">以下站点没有稳定公开 API，或明确限制第三方引用，因此只提供回源链接，不抓取、不代理。</p>

<ul class="ext-list">{''.join(ext)}</ul>

## 说明

- **Mojang Piston**：Java 版官方清单，客户端/服务端 JAR 的 SHA-1 与大小来自官方 JSON。
- **MineBBS MCDL**：基岩版全平台存档。下载链接是 MCDL 的 redirect 端点，直接点击会被要求回站，故本站用 <code>/go/mcdl</code> 补 <code>Referer</code> 后 302。
- **MCAPKS**：苦力怕论坛的 Android 版本库，网盘渠道与提取码保留原样。
- **MCAPPX**：Windows UWP/GDK 包。GDK 的 <code>msixvc</code> 是原始包，需配合安装器；UWP 只有 UpdateID，需通过 Microsoft Store 安装，本站不伪造直链。
- **星月**：提供的是「版本目录」分享（OneDrive/网盘），不是精确单文件；已在页面单独标注「目录归档」。
- 版本号已归一：<code>1.26.70.21 → 26.70.21</code>；Windows 包版本 <code>1.21.12020.0 → 1.21.120.20</code>。原始值保留在数据源字段中。
'''
    (DOCS / "sources.md").write_text(content, encoding="utf-8")


def write_about(catalog):
    (DOCS / "about.md").write_text(f'''---
title: 关于
---

# 关于本站

这是一个 Minecraft 多版本下载索引站：把公开可访问的版本库 API 汇总成「按平台 / 大版本 / 版本」的目录，方便查找旧版本与多来源下载。

- 本站**不是** Mojang、Microsoft、MineBBS、MCAPKS、MCAPPX 或星月的官方站点，与上述主体无隶属关系。
- 本站不托管、不转存任何游戏文件；所有下载均跳转到上游站点或其公开接口。
- 版本信息、文件大小、校验值来自上游；如有出入，以官方/上游为准。
- 部分链接是网盘分享，可能存在失效、限速或需要登录；本站不做可用性担保。
- 若你是权利人或上游站长，希望调整收录方式，请通过站点所属域名的公开联系方式告知。

## 数据更新

同步脚本会定期拉取上游清单；失败时保留上次成功快照，并在「来源与致谢」页显示失败状态，不用旧数据冒充新数据。
''', encoding="utf-8")


def write_config(catalog, sidebars):
    cfg = f'''import {{ defineConfig }} from 'vitepress'
import catalog from './catalog.json'
import sidebars from './sidebars.json'

export default defineConfig({{
  lang: 'zh-CN',
  title: 'MC 版本库',
  description: 'Minecraft Java 与基岩版全版本下载索引：按平台、大版本与版本号汇集多个公开下载源。',
  cleanUrls: true,
  sitemap: {{ hostname: 'https://mclib.wolfeovo.top' }},
  lastUpdated: false,
  head: [
    ['link', {{ rel: 'icon', href: '/favicon.svg' }}],
    ['meta', {{ name: 'theme-color', content: '#3c8527' }}],
  ],
  markdown: {{ html: true }},
  themeConfig: {{
    logo: '/favicon.svg',
    siteTitle: 'MC 版本库',
    nav: [
      {{ text: '首页', link: '/' }},
      {{ text: 'Java 版', link: '/java/' }},
      {{ text: 'Android', link: '/android/' }},
      {{ text: 'iOS', link: '/ios/' }},
      {{ text: 'Windows', link: '/windows/' }},
      {{ text: '来源', link: '/sources' }},
      {{ text: '关于', link: '/about' }},
    ],
    sidebar: sidebars,
    search: {{ provider: 'local' }},
    outline: {{ level: [2, 3], label: '本页导航' }},
    docFooter: {{ prev: '上一页', next: '下一页' }},
    darkModeSwitchLabel: '主题',
    lightModeSwitchTitle: '浅色',
    darkModeSwitchTitle: '深色',
    sidebarMenuLabel: '目录',
    returnToTopLabel: '回到顶部',
    lastUpdatedText: '更新于',
    footer: {{
      message: '仅索引公开下载源，不托管游戏文件。Minecraft 为 Mojang/Microsoft 商标。',
      copyright: 'MC 版本库 · mclib.wolfeovo.top'
    }},
    mcCatalog: catalog,
  }},
}})
'''
    (DOCS / ".vitepress").mkdir(parents=True, exist_ok=True)
    (DOCS / ".vitepress" / "config.mts").write_text(cfg, encoding="utf-8")
    (DOCS / ".vitepress" / "sidebars.json").write_text(json.dumps(sidebars, ensure_ascii=False, indent=1), encoding="utf-8")
    (DOCS / ".vitepress" / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    catalog = json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))
    sidebars = {}
    for dev in DEVICES:
        doc = load(dev)
        if not doc:
            continue
        majors, dirs = write_device(dev, doc)
        write_public_data(dev, doc)
        groups = group_majors([{"major": m} for m in majors])
        items = [{"text": "概览", "link": f"/{dev}/"}]
        for g, arr in groups:
            if len(arr) == 1:
                m = arr[0]["major"]
                cnt = len(majors[m])
                items.append({"text": f"{m}", "link": f"/{dev}/{slug(m)}", "collapsed": False})
            else:
                sub = [{"text": f"{a['major']}", "link": f"/{dev}/{slug(a['major'])}"}
                       for a in sorted(arr, key=lambda x: [int(n) for n in re.findall(r"\d+", x["major"])[:3]], reverse=True)]
                items.append({"text": g, "collapsed": True, "items": sub})
        if dirs:
            items.append({"text": "目录归档", "link": f"/{dev}/#dirs"})
        sidebars[f"/{dev}/"] = [{"text": DEVICES[dev], "items": items}]
    write_home(catalog)
    write_sources(catalog)
    write_about(catalog)
    write_config(catalog, sidebars)

    # favicon + theme
    pub = DOCS / "public"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "favicon.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="12" fill="#2b2b2b"/>
<path d="M12 20l20-10 20 10v24L32 54 12 44z" fill="#5b8731"/>
<path d="M32 10l20 10-20 10L12 20z" fill="#7fb238"/>
<path d="M32 30v24L12 44V20z" fill="#3c5a22"/>
<path d="M32 30l20-10v24L32 54z" fill="#4d7029"/>
</svg>''', encoding="utf-8")
    print("generated docs")


if __name__ == "__main__":
    main()
