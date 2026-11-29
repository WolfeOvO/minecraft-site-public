#!/usr/bin/env python3
"""把站点更新推到 Telegram 频道 @Game_Lib。

前置：Bot API 走本机 local server（127.0.0.1:8081，--local 模式，单文件上限 2GB）；
      不可用时自动回退到 api.telegram.org（单文件 50MB）。
      bot 必须是频道管理员，否则 send* 返回 403，脚本只告警、不改状态。

推送的每条版本都会附上 Minecraft Wiki 的更新日志摘要（首段 + 章节条目数 + 主要条目），
摘要由 scripts/wiki_changelog.py 抓中文 Wiki 词条生成，缓存在 data/wiki_changelog.json。

用法（在 /data/minecraft-site 下，用 .venv/bin/python）：
    tg_publish.py render [changelog|latest] [--no-wiki]  只打印，不发
    tg_publish.py post changelog              发「站点更新日志」摘要
    tg_publish.py post latest                 发「最新正式版 / 测试版」概览（含 Wiki 更新日志）
    tg_publish.py post wiki <dev> <版本>       单发某个版本的 Wiki 更新日志
    tg_publish.py notify [--no-wiki]          对比状态，只发本轮新增版本（deploy.sh sync 调用）
    tg_publish.py send-doc <文件> <说明>       上传单个安装包（本地模式可用 file://）
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from minecraft.config import CHANNEL_LABEL, DEVICES, PLATFORM_PATH  # noqa: E402
from minecraft.model import newest, version_tuple  # noqa: E402
import wiki_changelog  # noqa: E402

DATA = Path("/data/minecraft-sources/data")
TOKEN_FILE = Path("/data/minecraft-sources/.tg-game-lib-token")
STATE_FILE = DATA / "tg_state.json"
OUTBOX = Path("/data/minecraft-sources/tg-outbox")
LOCAL_API = "http://127.0.0.1:8081"
PUBLIC_API = "https://api.telegram.org"
SITE = "https://game.wolfeovo.top"
MC_SITE = "https://mc.wolfeovo.top"
SV_SITE = "https://svdl.wolfeovo.top"
CHAT = "@Game_Lib"
MAX_LOCAL_MB = 2000
MAX_PUBLIC_MB = 50
TG_LIMIT = 3800          # Telegram 单条 4096，留出 HTML 与续接标记的余量
WIKI_DEVS = ("java", "android", "ios", "windows")
WIKI_MAX_PER_PUSH = 12   # 一轮新增里最多给多少条版本附更新日志（避免刷屏）
RECENT_DAYS = 3          # 只推「发布日期」在这个窗口内的新增；更老的差异视为重命名/回填，静默并入基线

DEV_ORDER = ["java", "android", "ios", "windows", "edu_uwp", "edu_win32", "stardew"]
GAME_OF = {"java": "minecraft", "android": "minecraft", "ios": "minecraft",
           "windows": "minecraft", "edu_uwp": "minecraft", "edu_win32": "minecraft",
           "stardew": "stardew"}


# ---------------------------------------------------------------- Telegram
def token() -> str:
    return TOKEN_FILE.read_text(encoding="utf-8").strip()


def api_root() -> str:
    """优先本机 local Bot API（可发 2GB），不可用则回退公网。"""
    try:
        r = requests.get(f"{LOCAL_API}/bot{token()}/getMe", timeout=5)
        if r.ok and r.json().get("ok"):
            return LOCAL_API
    except requests.RequestException:
        pass
    return PUBLIC_API


def call(method: str, **params):
    url = f"{api_root()}/bot{token()}/{method}"
    r = requests.post(url, data=params, timeout=180)
    try:
        data = r.json()
    except ValueError:
        data = {"ok": False, "description": r.text[:200]}
    if not data.get("ok"):
        desc = data.get("description", "")
        raise RuntimeError(f"{method} 失败 {r.status_code}: {desc}")
    return data["result"]


def split_message(text: str, limit: int = TG_LIMIT) -> list[str]:
    """按行切分，单条不超过 limit（Telegram 上限 4096）。"""
    if len(text) <= limit:
        return [text]
    parts, cur, size = [], [], 0
    for line in text.split("\n"):
        if size + len(line) + 1 > limit and cur:
            parts.append("\n".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        parts.append("\n".join(cur))
    return parts


def send(text: str, dry: bool = False, preview: bool = False):
    parts = split_message(text)
    if dry:
        for i, part in enumerate(parts):
            print("---- 预览 ----" if i == 0 else "---- 续 ----")
            print(re.sub(r"<[^>]+>", "", part))
        print("------------")
        return None
    result = None
    for i, part in enumerate(parts):
        prefix = "" if i == 0 else "（续）\n"
        result = call("sendMessage", chat_id=CHAT, text=prefix + part, parse_mode="HTML",
                      disable_web_page_preview="false" if preview else "true")
        if i < len(parts) - 1:
            time.sleep(1.5)
    return result


_WIKI_FAILS = 0


def wiki_block(dev: str, version: str, intro_limit: int = 190, name_limit: int = 5) -> str | None:
    """Minecraft Wiki 更新日志摘要；没有词条或抓取失败返回 None（推送照常进行）。"""
    global _WIKI_FAILS
    if dev not in WIKI_DEVS or _WIKI_FAILS >= 2:
        return None
    try:
        return wiki_changelog.digest_html(dev, version, intro_limit=intro_limit, name_limit=name_limit)
    except Exception as exc:  # noqa: BLE001 网络/解析失败不能挡住版本推送
        _WIKI_FAILS += 1
        print(f"  ! wiki 更新日志抓取失败 {dev} {version}: {exc}", file=sys.stderr)
        return None


def send_doc(path: Path, caption: str, dry: bool = False):
    root = api_root()
    limit = MAX_LOCAL_MB if root == LOCAL_API else MAX_PUBLIC_MB
    size_mb = path.stat().st_size / 1024 / 1024
    if size_mb > limit:
        raise RuntimeError(f"{path.name} 有 {size_mb:.0f}MB，超过当前接口上限 {limit}MB")
    if dry:
        print(f"[dry] 上传 {path} ({size_mb:.0f}MB) 说明：{caption[:80]}")
        return None
    if root == LOCAL_API:
        # --local 模式允许直接读服务器本地文件，不必把 1GB 包再读进内存
        file_ref = "file://" + str(path)
    else:
        file_ref = path
    with path.open("rb") as fh:
        data = {"chat_id": CHAT, "caption": caption[:1000], "parse_mode": "HTML"}
        files = {"document": (path.name, fh)} if file_obj_required(root) else None
        if files:
            r = requests.post(f"{root}/bot{token()}/sendDocument", data=data, files=files, timeout=1800)
            out = r.json()
        else:
            data["document"] = file_ref
            r = requests.post(f"{root}/bot{token()}/sendDocument", data=data, timeout=1800)
            out = r.json()
    if not out.get("ok"):
        raise RuntimeError(f"sendDocument 失败: {out.get('description')}")
    return out["result"]


def file_obj_required(root: str) -> bool:
    """公网端口只接受 multipart 上传；local 端口用 file:// 路径。"""
    return root == PUBLIC_API


# ---------------------------------------------------------------- 数据
def load_dev(dev: str):
    doc = json.loads((DATA / f"{dev}.json").read_text(encoding="utf-8"))
    return [v for v in (doc.get("versions") or [])
            if not (v.get("meta") or {}).get("wiki_only")]


def fmt_size(num):
    if not num:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit != "GB" else f"{num / 1024 ** 3:.2f} GB"
        num /= 1024
    return ""


def major_link(dev: str, version: str) -> str:
    slug = re.sub(r"[^0-9a-zA-Z]+", "-", version).strip("-").lower()
    major = re.sub(r"[^0-9a-zA-Z.]+", "", version).split(".")[:2]
    key = ".".join(major).replace(".", "-")
    path = PLATFORM_PATH[dev]
    base = path.rsplit("/", 1)[0]
    return f"{SV_SITE if dev == 'stardew' else MC_SITE}/download/{dev}/{key}/"


def platform_link(dev: str) -> str:
    path = PLATFORM_PATH[dev].removeprefix('stardew/' if dev == 'stardew' else 'minecraft/')
    path = path.removesuffix('index.md') if path.endswith('index.md') else path.removesuffix('.md') + '/'
    return f"{SV_SITE if dev == 'stardew' else MC_SITE}/{path}"


def newest_test(versions):
    """最新测试版按发布日期取（版本号排序会被 26w14a 这类周快照名字带偏：26w14a 的
    version_tuple 是 (26,14)，比 26.4-snapshot-5 的 (26,4,5) 还大，实际后者更新）。"""
    pool = [v for v in versions
            if v.get("channel") not in ("release", "old")
            and not (v.get("meta") or {}).get("wiki_only")
            and re.match(r"^[0-9]", v.get("v") or "")]
    if not pool:
        return None
    dated = [v for v in pool if re.match(r"^\d{4}-\d{2}-\d{2}$", v.get("released") or "")]
    if dated:
        return max(dated, key=lambda v: v["released"])
    return max(pool, key=lambda v: version_tuple(v["v"]))


def latest_rows() -> list[tuple[str, dict | None, dict | None, str]]:
    """(设备, 正式版, 测试版, 平台链接)"""
    rows = []
    for dev in DEV_ORDER:
        vs = load_dev(dev)
        if not vs:
            continue
        rel = newest(vs, release=True, by_idx=(dev == "stardew"))
        test = None if dev == "stardew" else newest_test(vs)
        # 测试版比正式版还旧就不展示（iOS 只有 1.12.0.2 一个 beta，远早于 26.52）
        if test and rel:
            t_date, r_date = test.get("released") or "", rel.get("released") or ""
            if t_date and r_date and "未知" not in (t_date, r_date):
                older = t_date <= r_date
            else:
                older = version_tuple(test["v"]) <= version_tuple(rel["v"])
            if older:
                test = None
        rows.append((dev, rel, test, platform_link(dev)))
    return rows


def fmt_ver(v: dict | None) -> str:
    if not v:
        return "—"
    ch = CHANNEL_LABEL.get(v.get("channel"), "正式版")
    bits = [ch]
    if v.get("released") not in (None, "", "未知"):
        bits.append(str(v["released"]))
    return f"{v['v']}（{' · '.join(bits)}）"


# ---------------------------------------------------------------- 文案
def text_changelog() -> str:
    return f"""🗂 <b>游戏版本库 · 更新日志</b>

站点自建立以来的手动改动已整理成页，按日期记录：

• 三代技术栈：VitePress → MkDocs v1 → 10-26 的 v2 重构（生成器拆包、样式收敛为单文件）
• 数据源扩到 18 路（MCDL / MCAPKS / MCAPPX / 星月 / 甘泉 / MCPELIFE / 小布 / 互联网档案馆 / GDK / iOS IPA …）
• 下载层级改为「来源站 → 架构 → 网盘 → 变体」，文件大小主值 + 其它来源参考值
• 链接有效性检测改到访问者浏览器端，六态胶囊，只存本地
• 逐条修复：tab 间距与指示条、深色分隔线、按钮/胶囊对齐、Wiki 占位版本、整分支目录挂载

📄 全文：{SITE}/changelog/"""


def text_latest(wiki: bool = True) -> str:
    rows = latest_rows()
    lines = ["🎮 <b>游戏版本库 · 最新版本</b>", ""]
    current_game = None
    for dev, rel, test, link in rows:
        game = GAME_OF[dev]
        if game != current_game:
            current_game = game
            lines.append(f"<b>{'Minecraft' if game == 'minecraft' else '星露谷物语'}</b>")
        if dev == "stardew":
            lines.append(f"• Android：<code>{fmt_ver(rel)}</code>")
        else:
            label = DEVICES[dev].replace("基岩版 · ", "基岩版 ")
            test_text = test["v"] if test else "—"
            lines.append(f"• {label}：正式 <code>{fmt_ver(rel)}</code> ／ 测试 <code>{test_text}</code>")
        if wiki and rel:
            block = wiki_block(dev, rel["v"], intro_limit=150, name_limit=0)
            if block:
                lines.extend("  " + line for line in block.split("\n"))
        lines.append(f"  {link}")
    lines += ["", f"🗃 全站入口：{SITE}/"]
    return "\n".join(lines)


def text_new(dev: str, new_versions: list[dict], wiki: bool = True) -> str:
    name = DEVICES[dev]
    shown = new_versions[:25]
    lines = [f"🆕 <b>{name}</b> 新增 {len(new_versions)} 个版本", ""]
    budget = WIKI_MAX_PER_PUSH if wiki else 0
    with_wiki = 0
    for v in shown:
        ch = CHANNEL_LABEL.get(v.get("channel"), v.get("channel") or "版本")
        size = fmt_size(v.get("size") or (v.get("meta") or {}).get("size"))
        bits = [ch]
        if v.get("released") not in (None, "", "未知"):
            bits.append(str(v["released"]))
        if size:
            bits.append(size)
        lines.append(f"• <code>{html.escape(v['v'])}</code> · {' · '.join(bits)}")
        if budget > 0:
            block = wiki_block(dev, v["v"])
            if block:
                lines.extend("  " + line for line in block.split("\n"))
                budget -= 1
                with_wiki += 1
    if len(new_versions) > len(shown):
        lines.append(f"… 另有 {len(new_versions) - len(shown)} 个")
    if wiki and dev in WIKI_DEVS and with_wiki and len(shown) > with_wiki:
        lines.append(f"<i>（更新日志只附最近 {with_wiki} 个版本，其余见平台页）</i>")
    lines += ["", f"👉 {platform_link(dev)}"]
    return "\n".join(lines)


# ---------------------------------------------------------------- 状态
def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def save_state(state: dict):
    state["updated"] = datetime.now().isoformat(timespec="seconds")
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def current_sets() -> dict[str, list[str]]:
    out = {}
    for dev in DEV_ORDER:
        vs = load_dev(dev)
        out[dev] = [v["v"] for v in vs]
    return out


def window_start(state: dict) -> str:
    """推送窗口起点（YYYY-MM-DD）。

    默认最近 RECENT_DAYS 天；如果距离上次成功推送更久（sync 被跳过、cron 停摆），
    窗口自动扩大到「上次推送前 1 天」，避免补推时把中间的真实新版本漏掉。
    """
    start = date.today() - timedelta(days=RECENT_DAYS)
    stamp = state.get("updated")
    if stamp:
        try:
            last = datetime.fromisoformat(stamp).date()
            start = min(start, last - timedelta(days=1))
        except (TypeError, ValueError):
            pass
    return start.isoformat()


def is_recent(v: dict, start: str, known: list[str]) -> bool:
    """发布日期在窗口内才算新增。

    data/*.json 与 tg_state.json 的差异并不都是「新版本」：2026-10-29 的发布别名归一
    （26.60 / 26.60.4 并卡）会让十几年前的老版本以基础版本名的形式重新出现，直接推送
    就是「新增 63 个版本」全是 2016 年的包。日期缺失的条目按「版本号大于已知最新」判断。
    """
    rel = (v.get("released") or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", rel):
        return rel >= start
    try:
        top = max((version_tuple(x) for x in known), default=())
        return version_tuple(v["v"]) > top
    except Exception:  # noqa: BLE001 版本号无法排序时宁可当作旧条目（不刷屏）
        return False


def cmd_notify(dry: bool, wiki: bool = True):
    state = load_state()
    cur = current_sets()
    if not state.get("devices"):
        # 首次运行只建基线，避免把全站 3000+ 版本一次性倒进频道
        save_state({"devices": cur, "initialized": True})
        print("首次运行：已写入基线，不推送历史版本")
        return 0
    start = window_start(state)
    posted = absorbed = 0
    for dev in DEV_ORDER:
        old = set(state["devices"].get(dev) or [])
        fresh = [v for v in load_dev(dev) if v["v"] not in old]
        if not fresh:
            continue
        recent = [v for v in fresh if is_recent(v, start, sorted(old))]
        stale = len(fresh) - len(recent)
        if recent:
            text = text_new(dev, recent, wiki=wiki)
            if dry:
                print(text, "\n")
            else:
                send(text)
                print(f"{dev}: 推送 {len(recent)} 个新版本")
            posted += 1
        if stale:
            print(f"{dev}: {stale} 个更老的差异（重命名/回填）不推送，并入基线")
            absorbed += stale
        if not dry:
            state["devices"][dev] = cur[dev]
            save_state(state)
    if not posted:
        print("没有新增版本")
    if absorbed and not dry:
        print(f"基线已更新：吸收 {absorbed} 条历史差异，窗口起点 {start}")
    return 0


def text_wiki(dev: str, version: str) -> str:
    if dev not in DEVICES:
        raise RuntimeError(f"未知设备 {dev}")
    block = wiki_block(dev, version, intro_limit=400, name_limit=8)
    if not block:
        raise RuntimeError(f"{dev} {version} 没有可用的 Wiki 更新日志（无词条或抓取失败）")
    name = DEVICES[dev].replace("基岩版 · ", "基岩版 ")
    return f"📋 <b>{name} · <code>{html.escape(version)}</code></b>\n{block}"


def main(argv: list[str]) -> int:
    dry = "--dry" in argv
    wiki = "--no-wiki" not in argv
    argv = [a for a in argv if a not in ("--dry", "--no-wiki")]
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "render":
        which = argv[1] if len(argv) > 1 else "all"
        if which in ("all", "changelog"):
            print(text_changelog(), "\n")
        if which in ("all", "latest"):
            print(text_latest(wiki=wiki))
        return 0
    if cmd == "post":
        which = argv[1] if len(argv) > 1 else "latest"
        if which == "wiki":
            if len(argv) < 4:
                print(__doc__)
                return 2
            text = text_wiki(argv[2], argv[3])
        elif which == "changelog":
            text = text_changelog()
        else:
            text = text_latest(wiki=wiki)
        send(text, dry=dry)
        print("已发送" if not dry else "（dry）")
        return 0
    if cmd == "notify":
        return cmd_notify(dry, wiki=wiki)
    if cmd == "send-doc":
        path = Path(argv[1])
        caption = argv[2] if len(argv) > 2 else path.name
        send_doc(path, caption, dry=dry)
        print("已上传" if not dry else "（dry）")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        sys.exit(1)
