#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCAPPX 教育版（UWP / Win32）页面解析。

MCAPPX 的教育版**没有 JSON 接口**（`data.mcappx.com/v2/` 只有 bedrock.json，实测
education.json 全 404），数据只存在于网页：

    /education-uwp/                 → 大版本入口（26.30 / 1.21 / …）
    /education-uwp/26.30/           → 该大版本下的版本列表（Release / Preview / Beta）
    /education-uwp/26.30/26.32/     → 版本页：架构页签 → 节点页签 → 包信息卡 + 下载按钮

结构是 MkDocs + pymdownx.tabbed 的三层 tabbed-set：
    第 1 层「文件下载」的标签是架构（x64 / x86 / arm，偶尔 x86-WithoutRenderDragon）
    第 2 层是节点（中国节点 / 日本节点 / 美国节点）
    第 3 层是包信息卡里的「常规 / 校验信息」

所以用 regex 抓字段一定会串行错位（老 parse_mcappx_page 的架构归属就是这么错的），
这里用标准库 html.parser 建一棵轻量 DOM，按祖先链定位架构与节点。

requests / urllib 会被 mcappx 的 Cloudflare 挡成 403 `Just a moment`，只能走系统 curl。
"""

import re
import subprocess
from html.parser import HTMLParser
from urllib.parse import urljoin

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
ARCHS = ("x64", "x86", "arm64", "arm")


def curl(url, timeout=40):
    try:
        r = subprocess.run(["curl", "-sL", "-A", UA, "--max-time", str(timeout), url],
                           capture_output=True, text=True, timeout=timeout + 10)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent

    def cls(self):
        return (self.attrs.get("class") or "").split()

    def find_all(self, tag=None, cls=None):
        out = []
        for c in self.children:
            if isinstance(c, Node):
                if (tag is None or c.tag == tag) and (cls is None or cls in c.cls()):
                    out.append(c)
                out.extend(c.find_all(tag, cls))
        return out

    def text(self):
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, dict(attrs), self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, dict(attrs), self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html):
    t = Tree()
    t.feed(html)
    return t.root


def walk(node):
    """文档顺序遍历元素节点。"""
    for c in node.children:
        if isinstance(c, Node):
            yield c
            yield from walk(c)


def article(root):
    for n in walk(root):
        if n.tag == "article":
            return n
    return root


# ---------------------------------------------------------------- 大版本
def major_links(html, base_url):
    """教育版首页 → 大版本 URL 列表（26.30/ 1.21/ 1.0.2x/ …），按页面顺序。"""
    art = article(parse(html))
    out = []
    for n in walk(art):
        if n.tag != "a":
            continue
        href = n.attrs.get("href") or ""
        if re.fullmatch(r"\d[^/]*/", href):
            out.append(urljoin(base_url, href))
    return list(dict.fromkeys(out))


def major_versions(html, base_url):
    """大版本页 → [(version, channel, abs_url)]，channel ∈ Release/Preview/Beta。"""
    art = article(parse(html))
    out, ch = [], ""
    for n in walk(art):
        if n.tag in ("h2", "h3", "h4"):
            m = re.match(r"^(Release|Preview|Beta)\b", n.text().strip())
            if m:
                ch = m.group(1)
        elif n.tag == "a":
            href = n.attrs.get("href") or ""
            if re.fullmatch(r"\./[^/]+/", href):
                out.append((href[2:-1], ch, urljoin(base_url, href)))
    seen, uniq = set(), []
    for ver, c, url in out:
        if ver in seen:
            continue
        seen.add(ver)
        uniq.append((ver, c, url))
    return uniq


# ---------------------------------------------------------------- 版本页
def _arch_of(card):
    """沿祖先链找到「架构」那一层 tabbed-set：返回 (arch, 完整标签)。"""
    n = card
    while n is not None:
        if n.tag == "div" and "tabbed-block" in n.cls():
            cont = n.parent
            if cont is not None and "tabbed-content" in cont.cls() and cont.parent is not None:
                labels_nodes = [c for c in cont.parent.children
                                if isinstance(c, Node) and "tabbed-labels" in c.cls()]
                if labels_nodes:
                    labels = [c.text().strip() for c in labels_nodes[0].children
                              if isinstance(c, Node)]
                    blocks = [c for c in cont.children
                              if isinstance(c, Node) and "tabbed-block" in c.cls()]
                    if n in blocks:
                        idx = blocks.index(n)
                        if idx < len(labels):
                            lab = labels[idx]
                            base = lab.lower().split("-")[0].split()[0]
                            if base in ARCHS:
                                return base, lab
        n = n.parent
    return "", ""


def _kv(text, *keys):
    for key in keys:
        m = re.search(re.escape(key) + r"\s*[:：]\s*([^\n]+)", text)
        if m:
            return m.group(1).strip()
    return ""


def version_page(html):
    """版本页 → {"title", "wiki", "cards": [...]}。

    card = {node, pkg_id, pkg_type, date, min_os, md5, sha256, size, url, arch, arch_label}
    下载按钮**不在**包信息卡里面（卡后面紧跟一个 <p><a class="md-button">），
    所以按文档顺序拿「卡之后的第一个 http 链接」，遇到下一张卡就停。
    """
    root = parse(html)
    art = article(root)
    h1 = art.find_all("h1")
    title = h1[0].text().replace("¶", "").strip() if h1 else ""
    wiki = ""
    for n in walk(art):
        if n.tag == "a":
            href = n.attrs.get("href") or ""
            if "zh.minecraft.wiki/w/" in href:
                wiki = href
                break
    nodes = list(walk(art))
    cards = []
    for i, n in enumerate(nodes):
        if not (n.tag == "div" and "packageinfo" in n.cls()):
            continue
        text = n.text()
        pkg = _kv(text, "安装包ID/类型")
        pkg_id, _, pkg_type = pkg.partition("/")
        date = re.search(r"发布日期\s*[:：]\s*(\d{4}-\d{2}-\d{2})", text)
        md5 = re.search(r"MD5:\s*\n*([0-9a-fA-F]{32})", text)
        sha = re.search(r"SHA256:\s*\n*([0-9a-fA-F]{64})", text)
        url, size = "", ""
        for m in nodes[i + 1:]:
            if m.tag == "div" and "packageinfo" in m.cls():
                break
            if m.tag == "a":
                href = m.attrs.get("href") or ""
                if href.startswith("http") and ("123pan" in href or "dl.mcappx.com" in href):
                    url = href
                    ms = re.search(r"[（(]([^）)]+)[）)]", m.text())
                    size = ms.group(1) if ms else ""
                    break
        if not url:
            continue
        arch, arch_label = _arch_of(n)
        cards.append({
            "node": _kv(text, "下载节点"),
            "pkg_id": pkg_id.strip(),
            "pkg_type": pkg_type.strip(),
            "date": date.group(1) if date else "",
            "min_os": _kv(text, "最低系统版本号", "最低系统版本"),
            "md5": md5.group(1) if md5 else "",
            "sha256": sha.group(1) if sha else "",
            "size": size,
            "url": url,
            "arch": arch,
            "arch_label": arch_label,
        })
    return {"title": title, "wiki": wiki, "cards": cards}
