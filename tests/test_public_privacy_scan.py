"""public_privacy_scan 的规则回归。

测试里的敏感样例全部在运行时拼接，避免测试文件自己成为泄漏源。
"""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import public_privacy_scan as scan  # noqa: E402


def _scan_text(text: str, deny: str | None = None, **kwargs) -> list[scan.Finding]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "sample.txt").write_text(text + "\n", encoding="utf-8")
        scanner = scan.Scanner(root)
        scanner.strict_ip = kwargs.get("strict_ip", False)
        if deny:
            deny_path = root / "deny.txt"
            deny_path.write_text(deny, encoding="utf-8")
            scanner.load_deny_file(deny_path)
        return scanner.scan([root / "sample.txt"])


def _rules(findings: list[scan.Finding]) -> set[str]:
    return {item.rule for item in findings}


class PublicAddressTests(unittest.TestCase):
    def test_public_ip_in_url_is_flagged(self):
        ip = ".".join(("38", "76", "197", "147"))
        findings = _scan_text(f"见 http://{ip}/snapshot/live.tar.gz")
        self.assertIn("infra.public_ipv4", _rules(findings))

    def test_version_numbers_are_not_ips(self):
        # 运行时拼接，避免测试文件自身出现四段数字字面量。
        versions = ("1.21.0.23", "1.20.60.24", "26.60.0.8", ".".join(("4", "5", "0", "45")))
        for version in versions:
            with self.subTest(version=version):
                findings = _scan_text(f"版本 {version} 已发布")
                self.assertNotIn("infra.public_ipv4", _rules(findings))

    def test_browser_ua_is_not_an_ip(self):
        finding = _scan_text("User-Agent: Chrome/126.0.0.0 Safari/537.36")
        self.assertNotIn("infra.public_ipv4", _rules(finding))

    def test_documentation_ranges_are_allowed(self):
        findings = _scan_text("示例 http://203.0.113.9/ 与 198.51.100.4")
        self.assertNotIn("infra.public_ipv4", _rules(findings))

    def test_cdn_real_ip_block_is_allowed(self):
        findings = _scan_text("set_real_ip_from 173.245.48.0/20;")
        self.assertNotIn("infra.public_ipv4", _rules(findings))


class HostInfoTests(unittest.TestCase):
    def test_internal_path_is_flagged(self):
        findings = _scan_text("DATA = Path('/" + "data/minecraft-sources/data')")
        self.assertIn("infra.internal_path", _rules(findings))

    def test_placeholder_path_is_allowed(self):
        findings = _scan_text("DATA = Path('/srv/mc/sources/data')")
        self.assertNotIn("infra.internal_path", _rules(findings))

    def test_loopback_service_port_is_flagged(self):
        findings = _scan_text("proxy_pass http://127.0.0.1:" + "8897;")
        self.assertIn("infra.internal_port", _rules(findings))

    def test_host_codename_is_flagged(self):
        findings = _scan_text("部署在 " + "MC" + "38 上")
        self.assertIn("infra.host_codename", _rules(findings))


class DisclosureTests(unittest.TestCase):
    def test_disk_free_space_is_flagged(self):
        findings = _scan_text("目前" + "可" + "用 " + "3.34 GB，还差一些空间")
        self.assertIn("infra.capacity", _rules(findings))

    def test_single_file_limit_is_not_disk_state(self):
        findings = _scan_text("单文件上限 50MB，不可用时回退公网 API")
        self.assertNotIn("infra.capacity", _rules(findings))

    def test_credential_is_flagged(self):
        token = "gh" + "p_" + "A" * 36
        findings = _scan_text(f"token={token}")
        self.assertIn("credential", _rules(findings))

    def test_placeholder_secret_is_allowed(self):
        findings = _scan_text('"hmac_key": "REPLACE_WITH_PRIVATE_HEX_KEY"')
        self.assertNotIn("credential", _rules(findings))

    def test_personal_email_is_flagged(self):
        findings = _scan_text("联系 " + "ops" + "@" + "corp-mail.net")
        self.assertIn("pii.email", _rules(findings))

    def test_example_email_is_allowed(self):
        findings = _scan_text("联系 ops@example.com")
        self.assertNotIn("pii.email", _rules(findings))


class DenyListTests(unittest.TestCase):
    def test_literal_hit(self):
        findings = _scan_text("站点 https://site.example.org/", deny="site.example.org\n")
        self.assertIn("denylist.literal", _rules(findings))

    def test_regex_hit(self):
        findings = _scan_text("主机 prod-07 上线", deny="re:prod-\\d+\n")
        self.assertIn("denylist.pattern", _rules(findings))


class CliTests(unittest.TestCase):
    def test_clean_tree_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.txt").write_text("示例 https://mc.example.com/\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = scan.main(["--root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("未发现", buf.getvalue())

    def test_finding_returns_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ip = ".".join(("38", "76", "197", "147"))
            (root / "bad.txt").write_text(f"http://{ip}/\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = scan.main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("infra.public_ipv4", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
