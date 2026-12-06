#!/usr/bin/env python3
"""公开树隐私扫描：把个人隐私与服务器信息拦在推送之前。

两层规则：

1. 通用规则（内置）：公网 IP、主机内部绝对路径、主机代号、磁盘余量与容量自述、
   凭据模式、个人邮箱。通用规则只描述“形态”，不写任何真实域名、用户名或目录名，
   因此本文件可以安全地提交进公开仓库。
2. 禁用清单（可选，外部文件）：逐行列出不能公开的真实域名、IP、主机名、账号名，
   用 ``--deny-file`` 传入。清单本身属于敏感数据，**不要**提交进仓库。

用法::

    python tools/public_privacy_scan.py --root .
    python tools/public_privacy_scan.py --root . --deny-file ~/.config/public-repo-denylist.txt
    python tools/public_privacy_scan.py --root . --json reports/privacy-scan.json
    python tools/public_privacy_scan.py --root . --changed-only   # 只扫已暂存与未跟踪文件

退出码：0 干净，1 有命中，2 参数或 IO 错误。
确属占位示例的行可加 ``privacy-scan: ignore`` 豁免；不要用它掩盖真实泄漏。
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".bmp", ".tif", ".tiff",
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ".ogg", ".mp3", ".mp4", ".webm", ".wav",
    ".gz", ".br", ".zip", ".7z", ".xz", ".bz2", ".tar",
    ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin", ".pdf",
}
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
             "build", "dist", ".mypy_cache", ".pytest_cache", "site-packages"}
MAX_BYTES = 8 * 1024 * 1024

# 文档/示例保留地址与常见 CDN，不算泄漏。
DOC_IPV4 = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
    "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
)]
DOC_IPV6 = [ipaddress.ip_network(n) for n in (
    "::1/128", "fe80::/10", "fc00::/7", "2001:db8::/32",
    "2400:cb00::/32", "2405:8100::/32", "2606:4700::/32",
)]

# 占位符允许出现的路径前缀（与 deploy/server-hosted/SITE-IDENTITY.md 一致）。
PLACEHOLDER_PATH = re.compile(r"^/(?:srv/mc|home/build|home/user|opt/app|tmp/)(?:/|$)")

EMAIL_ALLOW = re.compile(
    r"@(?:example\.(?:com|net|org|test)|users\.noreply\.github\.com|noreply\.github\.com)$",
    re.IGNORECASE,
)

IPV4_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
IPV6_RE = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}(?![\w:])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# 主机内部绝对路径：只拦常见的宿主机目录根，占位符前缀除外。
PATH_RE = re.compile(
    r"(?<![\w.-])/(?:data|opt)/[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+"
    r"|(?<![\w.-])/(?:home|root)/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._/-]+)*")
PATH_HINT = re.compile(r"/(?:data|home|root|opt)/")

HOST_CODENAME_RE = re.compile(r"(?<![A-Za-z0-9])MC\d{2}(?![A-Za-z0-9])")
# 只暴露“本机 8xxx/9xxx 内部端口”这一形态，不写死具体端口号。
LOOPBACK_PORT_RE = re.compile(r"\b127\.0\.0\.1:(?:8\d{3}|9\d{3})\b")
# 常见应用自身的监听端口（Node/Flask/FastAPI/Gradio 等），属公开的应用配置而非主机身份。
ALLOWED_LOOPBACK_PORTS = {3000, 4000, 5000, 7860, 8000, 8080}

CAPACITY_RULES = [
    (re.compile(r"(?<!不)(?<!性)(?:可用|剩余|空闲|free space|available)[^\n。！？；]{0,30}?\d+(?:[.,]\d+)?\s*"
                r"(?:bytes?|MB|MiB|GB|GiB|TB|TiB)", re.IGNORECASE),
     "磁盘可用/剩余容量"),
    (re.compile(r"\d+(?:[.,]\d+)?\s*(?:GB|GiB|TB|TiB)\s*(?:可用|剩余|空闲|free|available)",
                re.IGNORECASE), "磁盘可用/剩余容量"),
    (re.compile(r"(?:/data|根分区|磁盘|分区|disk|filesystem)[^\n]{0,20}?"
                r"\d+(?:[.,]\d+)?\s*(?:G|GB|GiB|T|TB|TiB)\b", re.IGNORECASE),
     "分区容量自述"),
    (re.compile(r"(?:空间不够|空间不足|磁盘不足|disk full|out of space)", re.IGNORECASE),  # privacy-scan: ignore
     "磁盘空间不足自述"),  # privacy-scan: ignore
]

CREDENTIAL_RULES = [
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{50,}\b"), "GitHub fine-grained PAT"),
    (re.compile(r"\bsk-[A-Za-z0-9]{32,}\b"), "API key (sk-)"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"), "私钥"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{24,}"), "Bearer token"),
    (re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)"
                r"\b\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']"), "内联口令/密钥"),
]

CDN_CONFIG_HINT = re.compile(r"set_real_ip_from|real_ip_header|geo \$realip|trusted_prox|"
                             r"allowlists?_", re.IGNORECASE)
# 浏览器 UA 里的 Chrome/126.0.0.0 之类不是 IP。
BROWSER_VERSION = re.compile(r"(?:Chrome|Chromium|Firefox|Safari|Version|Edg|OPR|CriOS)/$", re.IGNORECASE)
# nginx geo/set_real_ip 块里的第三方 CDN 网段行，不是本机地址。
CIDR_LINE = re.compile(r"^\s*(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}\s+\d+\s*;")
def _has_path_hint(line: str) -> bool:
    return ("/data/" in line or "/home/" in line or "/root/" in line or "/opt/" in line)


_CAPACITY_HINT = re.compile(r"可用|剩余|空闲|空间|分区|磁盘|free|available|disk|filesystem",
                            re.IGNORECASE)
_CRED_HINT = re.compile(r"gh[pousr]_|github_pat_|sk-|AKIA|PRIVATE KEY|Bearer|password|passwd|"
                        r"secret|api[_-]?key|token", re.IGNORECASE)

INLINE_IGNORE = "privacy-scan: ignore"

# 第三方版本数据（生成物/上游原文）不做公网 IP、邮箱、容量这些高成本正则；
# 仍保留禁用清单、凭据与内部路径检查——真实主机信息若混入这里，会被这几条规则抓到。
BULK_PREFIXES = ("catalog/", "embedded/", "docs/assets/", "inputs/", "data/")


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    severity: str
    excerpt: str
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "path": self.path, "line": self.line, "rule": self.rule,
            "severity": self.severity, "excerpt": self.excerpt, "note": self.note,
        }


@dataclass
class Scanner:
    root: Path
    deny_literals: list[str] = field(default_factory=list)
    deny_patterns: list[re.Pattern[str]] = field(default_factory=list)
    deny_literal_re: re.Pattern[str] | None = None
    deny_literals_lower: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    strict_ip: bool = False
    check_ipv6: bool = False

    # ---------- 输入 ----------

    def load_deny_file(self, path: Path) -> None:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("re:"):
                try:
                    self.deny_patterns.append(re.compile(line[3:].strip(), re.IGNORECASE))
                except re.error as exc:
                    self.warnings.append(f"禁用清单正则无效，已跳过：{line!r} ({exc})")
                continue
            self.deny_literals.append(line)
        if self.deny_literals:
            self.deny_literals_lower = [item.lower() for item in set(self.deny_literals)]
            ordered = sorted(set(self.deny_literals), key=len, reverse=True)
            self.deny_literal_re = re.compile(
                "|".join(re.escape(item) for item in ordered), re.IGNORECASE)

    def iter_files(self, changed_only: bool) -> list[Path]:
        if changed_only:
            return self._changed_files()
        out: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for name in sorted(filenames):
                out.append(Path(dirpath) / name)
        return out

    def _changed_files(self) -> list[Path]:
        try:
            staged = subprocess.run(
                ["git", "-C", str(self.root), "diff", "--name-only", "--cached", "HEAD"],
                check=True, capture_output=True, text=True,
            ).stdout
            untracked = subprocess.run(
                ["git", "-C", str(self.root), "ls-files", "--others", "--exclude-standard"],
                check=True, capture_output=True, text=True,
            ).stdout
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            self.warnings.append(f"git 不可用，改为全量扫描：{exc}")
            return self.iter_files(False)
        paths = {line.strip() for line in (staged + "\n" + untracked).splitlines() if line.strip()}
        return [self.root / p for p in sorted(paths) if (self.root / p).is_file()]

    # ---------- 扫描 ----------

    def scan(self, files: list[Path]) -> list[Finding]:
        findings: list[Finding] = []
        for path in files:
            findings.extend(self.scan_file(path))
        return findings

    def scan_file(self, path: Path) -> list[Finding]:
        if path.suffix.lower() in BINARY_SUFFIXES:
            return []
        try:
            if path.stat().st_size > MAX_BYTES:
                self.warnings.append(f"跳过超限文件：{path}")
                return []
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            return []
        rel = path.relative_to(self.root).as_posix()
        if rel == ".git":
            return []
        findings: list[Finding] = []
        for lineno, line in enumerate(text.splitlines(), 1):
            if INLINE_IGNORE in line:
                continue
            findings.extend(self._scan_line(rel, lineno, line))
        return findings

    def _scan_line(self, rel: str, lineno: int, line: str) -> list[Finding]:
        out: list[Finding] = []

        def add(rule: str, severity: str, note: str, value: str) -> None:
            out.append(Finding(rel, lineno, rule, severity,
                               _excerpt(line, value), note))

        bulk = rel.startswith(BULK_PREFIXES)

        # 超大单行基本是第三方版本数据：只做低成本字面量检查，避免正则回溯拖慢全库。
        if len(line) > 50000 or (bulk and len(line) > 4000):
            if self.deny_literals_lower and any(item in line.lower()
                                               for item in self.deny_literals_lower):
                for match in self.deny_literal_re.finditer(line):
                    add("denylist.literal", "critical", "命中禁用清单字面量", match.group(0))
            for pattern in self.deny_patterns:
                match = pattern.search(line)
                if match:
                    add("denylist.pattern", "critical", "命中禁用清单规则", match.group(0))
            return out

        if (not bulk and "." in line and not CDN_CONFIG_HINT.search(line)
                and not CIDR_LINE.match(line)):
            for match in IPV4_RE.finditer(line):
                value = match.group(0)
                try:
                    ip = ipaddress.IPv4Address(value)
                except ValueError:
                    continue
                if any(ip in net for net in DOC_IPV4):
                    continue
                if not self.strict_ip and _looks_like_version(value, line, match.start()):
                    continue
                if BROWSER_VERSION.search(line[max(0, match.start() - 12):match.start()]):
                    continue
                add("infra.public_ipv4", "critical", "公网 IPv4 字面量", value)

        if not bulk and self.check_ipv6 and ":" in line:
            for match in IPV6_RE.finditer(line):
                value = match.group(0)
                try:
                    ip = ipaddress.IPv6Address(value)
                except ValueError:
                    continue
                if any(ip in net for net in DOC_IPV6):
                    continue
                add("infra.public_ipv6", "high", "公网 IPv6 字面量", value)

        if _has_path_hint(line):
            for match in PATH_RE.finditer(line):
                value = match.group(0).rstrip("`),.;\"'")
                if PLACEHOLDER_PATH.match(value):
                    continue
                add("infra.internal_path", "high", "主机内部目录/部署布局", value)

        if "MC" in line:
            for match in HOST_CODENAME_RE.finditer(line):
                add("infra.host_codename", "high", "生产主机代号", match.group(0))

        if "127.0.0.1:" in line:
            for match in LOOPBACK_PORT_RE.finditer(line):
                port = int(match.group(0).rsplit(":", 1)[1])
                if port in ALLOWED_LOOPBACK_PORTS:
                    continue
                add("infra.internal_port", "high", "本机内部服务端口", match.group(0))

        if not bulk and _CAPACITY_HINT.search(line):
            for pattern, note in CAPACITY_RULES:
                match = pattern.search(line)
                if match:
                    add("infra.capacity", "high", note, match.group(0))

        if _CRED_HINT.search(line):
            for pattern, note in CREDENTIAL_RULES:
                match = pattern.search(line)
                if match:
                    value = match.group(0)
                    if re.search(r"REPLACE|PLACEHOLDER|YOUR_|example", value, re.IGNORECASE):
                        continue
                    add("credential", "critical", note, value)

        if not bulk and "@" in line:
            for match in EMAIL_RE.finditer(line):
                value = match.group(0)
                if EMAIL_ALLOW.search(value):
                    continue
                # systemd 单元/模板名不是邮箱。
                if re.search(r"\.(?:service|timer|target|slice|mount|path|socket)$",
                             value, re.IGNORECASE):
                    continue
                add("pii.email", "medium", "个人邮箱", value)

        if self.deny_literal_re is not None:
            for match in self.deny_literal_re.finditer(line):
                add("denylist.literal", "critical", "命中禁用清单字面量", match.group(0))

        for pattern in self.deny_patterns:
            match = pattern.search(line)
            if match:
                add("denylist.pattern", "critical", "命中禁用清单规则", match.group(0))

        return out


def _looks_like_version(value: str, line: str, start: int) -> bool:
    """区分 1.21.0.23 / 26.60.0.8 / (4.5.1.25) 这类版本号与公网 IP。"""
    parts = [int(part) for part in value.split(".")]
    if all(part <= 30 for part in parts):
        return True
    first = parts[0]
    if first <= 2:            # 0.x / 1.x / 2.x：Minecraft 家族版本号
        return True
    if 26 <= first <= 30:     # 新版号段
        return True
    before = line[max(0, start - 24):start]
    if re.search(r"(?:版本|version|ver\.?|v)\s*[:：]?\s*$", before, re.IGNORECASE):
        return True
    # 版本号常写成 “4.5 Alice (4.5.0.45)” 这类形态。  # privacy-scan: ignore
    return bool(re.search(r"[\w.-]*\d+\.\d+[\w.-]*\($", before))


def _excerpt(line: str, value: str) -> str:
    """保留定位上下文，但把命中值本身遮掉。"""
    text = line.strip()
    if len(text) > 220:
        pos = text.find(value)
        start = max(0, pos - 60)
        end = min(len(text), pos + len(value) + 60)
        text = ("…" if start else "") + text[start:end] + ("…" if end < len(line) else "")
    if value:
        masked = value[:2] + "***" + value[-2:] if len(value) > 6 else "***"
        text = text.replace(value, masked)
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="公开树隐私扫描")
    parser.add_argument("--root", default=".", help="仓库根目录")
    parser.add_argument("--deny-file", action="append", default=[],
                        help="禁用清单文件（可多次传入；不要提交进仓库）")
    parser.add_argument("--json", dest="json_out", help="把结果写成 JSON")
    parser.add_argument("--changed-only", action="store_true", help="只扫已暂存与未跟踪文件")
    parser.add_argument("--stdin-files", action="store_true",
                        help="从标准输入读取相对路径列表（每行一个），供 pre-push 钩子使用")
    parser.add_argument("--fail-on", default="critical,high",
                        help="达到这些严重级即失败，默认 critical,high")
    parser.add_argument("--strict-ip", action="store_true",
                        help="不豁免版本号形态，全部按 IP 检查")
    parser.add_argument("--include-ipv6", action="store_true", help="同时检查公网 IPv6")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"根目录不存在：{root}", file=sys.stderr)
        return 2

    scanner = Scanner(root)
    scanner.strict_ip = args.strict_ip
    scanner.check_ipv6 = args.include_ipv6
    for deny in args.deny_file:
        path = Path(deny).expanduser()
        if not path.is_file():
            print(f"禁用清单不存在：{path}", file=sys.stderr)
            return 2
        scanner.load_deny_file(path)

    if args.stdin_files:
        names = [line.strip() for line in sys.stdin if line.strip()]
        files = [root / name for name in names if (root / name).is_file()]
    else:
        files = scanner.iter_files(args.changed_only)
    findings = scanner.scan(files)
    fail_levels = {item.strip() for item in args.fail_on.split(",") if item.strip()}
    failures = [item for item in findings if item.severity in fail_levels]

    by_rule: dict[str, int] = {}
    for finding in findings:
        by_rule[finding.rule] = by_rule.get(finding.rule, 0) + 1

    if findings:
        print(f"扫描 {len(files)} 个文件，命中 {len(findings)} 处：")
        for finding in findings:
            print(f"  [{finding.severity}] {finding.path}:{finding.line} "
                  f"{finding.rule}（{finding.note}）→ {finding.excerpt}")
        print("\n按规则汇总：")
        for rule, count in sorted(by_rule.items(), key=lambda kv: -kv[1]):
            print(f"  {rule}: {count}")
    else:
        print(f"扫描 {len(files)} 个文件，未发现隐私或服务器信息命中。")

    for warning in scanner.warnings:
        print(f"警告：{warning}", file=sys.stderr)

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "root": str(root),
            "files_scanned": len(files),
            "findings": [item.as_dict() for item in findings],
            "summary": by_rule,
            "deny_literals": len(scanner.deny_literals),
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"JSON 结果：{out}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
