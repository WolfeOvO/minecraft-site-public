#!/usr/bin/env python3
"""Turnstile gate for the configured hosts (openresty auth_request backend).

Endpoints (127.0.0.1:18799, reached via nginx proxy of /__ts/*):
  GET  /checkpoint?return=URI  challenge page + single-use nonce
  POST /verify                 {token, return, nonce, sig} -> siteverify -> cookie
  GET  /check                  auth_request: 204 if cookie valid else 401
  GET  /healthz                200 ok

Cookie v3: <name>=v3.<exp>.<sid>.<netkey>.<ua8>.<hid8>.<hmac>
  - name: ts_gate (public) | ts_gate_admin (sensitive hosts); one shared TTL
  - netkey: 4-<hex(ip & v4_mask)> | 6-<hex(ip & v6_mask)> | x (unbound)
  - ua8:  sha256(User-Agent)[:8]                  | e3b0c442 (unbound)
  - hid8: sha256(normalized UA)[:8]             | x (unbound)
  - hmac covers payload + epoch, so bumping `epoch` revokes every cookie at once.
  - Any IP move inside the same family re-challenges; v4<->v6 denied unless
    `allow_family_switch`. Legacy v1/v2 cookies are rejected -> one re-verify.

Challenge hardening (layered, the parts a serious site actually runs):
  1. single-use nonce bound to IP + UA + header fingerprint  (replay / mint farms)
  2. Turnstile siteverify checks hostname, action, cdata nonce and token age
  3. browser signal packet (webdriver, UA echo, language echo, timezone, screen,
     canvas hash, hardwareConcurrency, dwell time) validated server-side
  4. per-IP / per-prefix velocity caps on nonce issue and successful mints
"""
import ipaddress, json, hmac, hashlib, time, os, sys, re, threading, urllib.request, urllib.parse, urllib.error, base64
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from html import escape

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.environ.get("GATE_CONFIG", os.path.join(BASE, "gate-config.json"))))
PROVIDER = "turnstile"
SECRET = CFG["turnstile_secret"]
SITEKEY = CFG["turnstile_sitekey"]
HMAC_KEY = bytes.fromhex(CFG["hmac_key"])
COOKIE = CFG.get("cookie_name", "ts_gate")
COOKIE_ADMIN = CFG.get("cookie_name_sensitive", "ts_gate_admin")
COOKIE_DOMAIN = CFG.get("cookie_domain", ".example.com")
TTL = int(CFG.get("cookie_ttl", 12 * 3600))
SENSITIVE_HOSTS = set(CFG.get("sensitive_hosts", ["admin.example.com"]))
STRICT_HOSTS = set(CFG.get("strict_hosts", []))
BIND_NET = CFG.get("cookie_bind", "ua+net") == "ua+net"
ALLOW_FAMILY_SWITCH = bool(CFG.get("allow_family_switch", False))
V4_MASK = int(CFG.get("v4_mask", 32))
V6_MASK = int(CFG.get("v6_mask", 64))
# Controller address that runs the edge probes; set MASTER_PROBE_IP in gate config
# (or here) to your own controller IP before running the gate.
MASTER_PROBE_IP = CFG.get("master_probe_ip", "127.0.0.1")
# 可信边缘出口地址（/check 探针用）；在私有 gate 配置里用 edge_allow 覆盖，仓库不预置真实网段。
EDGE_ALLOW = tuple(CFG.get("edge_allow", ("127.0.0.1",)))
EPOCH = str(CFG.get("epoch", 1))
VERIFY_HOSTNAME = CFG.get("verify_hostname", "log")      # off | log | enforce
ENFORCE_ACTION = CFG.get("verify_action", "log")         # off | log | enforce
ENFORCE_CDATA = CFG.get("verify_cdata", "log")           # off | log | enforce
SEND_REMOTEIP = bool(CFG.get("send_remoteip", True))
TURNSTILE_ACTION = CFG.get("turnstile_action", "gate")
MAX_TOKEN_AGE = int(CFG.get("max_token_age", 600))
RL_LIMIT = int(CFG.get("verify_rate_limit", 10))
RL_WINDOW = int(CFG.get("verify_rate_window", 300))
NONCE_TTL = int(CFG.get("nonce_ttl", 600))
NONCE_PER_IP = int(CFG.get("nonce_per_ip_hourly", 40))
MINT_PER_IP = int(CFG.get("mint_per_ip_hourly", 5))
MINT_PER_NET = int(CFG.get("mint_per_net_hourly", 8))
REQUIRE_SIGNALS = bool(CFG.get("require_js_signals", True))
BLOCK_WEBDRIVER = bool(CFG.get("block_webdriver", True))
BLOCK_HEADLESS_UA = bool(CFG.get("block_headless_ua", True))
MIN_DWELL_MS = int(CFG.get("min_dwell_ms", 350))
PORT = int(CFG.get("port", 18799))
SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
DOWNLOAD_ACTION = "download"


# ---------------------------------------------------------------- client identity
def client_ip(headers):
    """Real client IP as appended by the CDN edge.

    Chain: client -> AxisNow edge -> openresty -> here. The edge appends the
    client IP to X-Forwarded-For. openresty may also append its own $remote_addr
    (X-Conn-IP) depending on the location's proxy_set_header set, so drop a
    trailing entry equal to X-Conn-IP, then take the new last entry.
    Never trust xff[0]: clients may prepend forged values ("9.9.9.9, <real>").
    """
    xff = [p.strip() for p in (headers.get("X-Forwarded-For") or "").split(",") if p.strip()]
    conn = (headers.get("X-Conn-IP") or "").strip()
    if headers.get("X-Origin-Host", "").split(":")[0] == "mc.example.net":
        try:
            return str(ipaddress.ip_address(conn)), "conn"
        except ValueError:
            return "", "none"
    if xff and conn and xff[-1] == conn:
        xff.pop()
    for cand in reversed(xff):
        try:
            return str(ipaddress.ip_address(cand)), "xff"
        except ValueError:
            continue
    try:
        return str(ipaddress.ip_address(conn)), "conn"
    except ValueError:
        return "", "none"


def net_key(ip, host=""):
    """Network identity bound into the cookie: hex of the masked prefix.

    Width follows v4_mask/v6_mask, so the key never contains "." (cookie fields
    are dot-separated) and /32 <> /24 can't be confused. "x" = IP unknown.
    """
    if not ip:
        return "x"
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return "x"
    if a.version == 4:
        net = ipaddress.ip_network(f"{ip}/{V4_MASK}", strict=False)
        keep = (V4_MASK + 7) // 8
        return "4-" + net.network_address.packed[:keep].hex()
    mask = 128 if host in STRICT_HOSTS else V6_MASK
    net = ipaddress.ip_network(f"{ip}/{mask}", strict=False)
    keep = (mask + 7) // 8
    return "6-" + net.network_address.packed[:keep].hex()


def ua_hash(ua):
    return hashlib.sha256((ua or "").encode("utf-8", "replace")).hexdigest()[:8]


def hid_from(ua, al=None):
    """Header identity from raw UA only — Accept-Language is deliberately IGNORED.

    Binding Accept-Language broke real clients: 1Panel's SPA (and other JS apps)
    send a different Accept-Language on XHR than on the document request, so a
    freshly verified cookie was rejected as `hid_mismatch` on every API call and
    the panel could neither log in nor load data. AL is also trivially forgeable
    by anyone replaying a stolen cookie, so it added no real security.
    The signature keeps `al` for callers/mint_gate compatibility.
    """
    norm = (ua or "").strip().lower()
    return hashlib.sha256(norm.encode("utf-8", "replace")).hexdigest()[:8]


def header_id(headers):
    """Stable browser identity: User-Agent only.

    Client hints (Sec-CH-UA*) are excluded because a CDN that strips them per
    request would make every check flap; Accept-Language is excluded because
    SPAs vary it between the document and their API calls.
    """
    return hid_from(headers.get("User-Agent"))


# Wildcard markers: a field left empty at mint time means "not bound".
# Only someone holding the HMAC key can mint such a cookie, so this stays an
# operator/QA escape hatch — visitor cookies always carry a real net + ua8.
UA_ANY = ua_hash("")
HID_ANY = "x"
NET_ANY = "x"


def edge_allowed(conn: str) -> bool:
    """edge_allow 条目以 "." 结尾表示前缀匹配，否则精确匹配。"""
    return any(conn == item or (item.endswith(".") and conn.startswith(item))
               for item in EDGE_ALLOW)


def cookie_name_for(host):
    if host in STRICT_HOSTS:
        return "__Host-ts_mc"
    return COOKIE_ADMIN if host in SENSITIVE_HOSTS else COOKIE


def ttl_for(host):
    # Host policy changes binding and cookie scope, never clearance lifetime.
    return TTL


def cookie_domain_attr(host):
    """Set-Cookie Domain attribute, or "" for a host-only ticket.

    A Domain cookie that does not cover the origin gets dropped by the browser,
    which turns a successful verification into an endless challenge loop.
    mc.example.net is a backup origin on another apex, so it must get a
    host-only cookie while every *.example.com host keeps the shared zone.
    """
    if host in STRICT_HOSTS:
        return ""
    zone = (COOKIE_DOMAIN or "").lstrip(".")
    if zone and (host == zone or host.endswith("." + zone)):
        return "; Domain=" + COOKIE_DOMAIN
    return ""


# ---------------------------------------------------------------- cookie v3
def _sign(payload, epoch=None):
    return hmac.new(HMAC_KEY, f"{payload}|{epoch or EPOCH}".encode(),
                    hashlib.sha256).hexdigest()


def make_cookie(host="", ip="", ua="", ttl=None, epoch=None, hid=""):
    exp = str(int(time.time()) + (ttl_for(host) if ttl is None else int(ttl)))
    sid = os.urandom(4).hex()
    strict = host in STRICT_HOSTS
    version = "v4" if strict else "v3"
    payload = f"{version}.{exp}.{sid}.{net_key(ip, host)}.{ua_hash(ua)}.{hid or HID_ANY}"
    signed = "host:" + host + ":" + payload if strict else payload
    return payload + "." + _sign(signed, epoch)


def check_cookie(val, ip="", ua="", hid="", host=""):
    """Return (ok, reason). Never raises."""
    if not val:
        return False, "no_cookie"
    parts = val.split(".")
    if len(parts) == 2:
        return False, "legacy_format"          # v1 bearer token
    if len(parts) == 6:
        return False, "legacy_v2"              # pre-fingerprint cookie
    strict = host in STRICT_HOSTS
    if len(parts) != 7 or parts[0] != ("v4" if strict else "v3"):
        return False, "bad_format"
    exp, sid, netk, uah, hid8, sig = parts[1], parts[2], parts[3], parts[4], parts[5], parts[6]
    if not exp.isdigit() or len(sid) > 32:
        return False, "bad_format"
    payload = ".".join(parts[:6])
    signed = "host:" + host + ":" + payload if strict else payload
    if not hmac.compare_digest(sig, _sign(signed)):
        return False, "bad_signature"
    if int(exp) < time.time():
        return False, "expired"
    if strict and (not ip or not ua or not hid or netk == NET_ANY or uah == UA_ANY or hid8 == HID_ANY):
        return False, "unbound_ticket"
    if uah != ua_hash(ua) and uah != UA_ANY:
        return False, "ua_mismatch"
    want_hid = hid or header_id({})
    if hid8 != HID_ANY and hid8 != want_hid:
        return False, "hid_mismatch"
    if not BIND_NET and not strict:
        return True, "ok_ua"
    cur = net_key(ip, host)
    if strict and cur == NET_ANY:
        return False, "missing_client_ip"
    if netk == NET_ANY or cur == NET_ANY:
        return True, "ok_nonet"
    if netk == cur:
        return True, "ok"
    if netk[:1] != cur[:1]:
        if ALLOW_FAMILY_SWITCH and not strict:
            return True, "family_switch"
        return False, "family_mismatch"
    return False, "net_mismatch"


# ---------------------------------------------------------------- single-use nonce
_nonces = {}
_nonce_lock = threading.Lock()


def issue_nonce(ip, ua, hid, host="", purpose="entry", target=""):
    sid = os.urandom(6).hex()
    now = time.time()
    with _nonce_lock:
        if len(_nonces) > 40000:                       # bound memory, prune expired
            for k in [k for k, v in _nonces.items() if v["exp"] < now][:20000]:
                _nonces.pop(k, None)
        ttl = min(NONCE_TTL, 180) if host in STRICT_HOSTS else NONCE_TTL
        _nonces[sid] = {"exp": now + ttl, "ip": ip, "ua8": ua_hash(ua), "hid": hid, "host": host,
                        "purpose": purpose, "target": target}
    return sid


def _nonce_identity(rec, ip, ua, hid, host=""):
    if rec["exp"] < time.time():
        return False, "nonce_expired"
    if rec["ip"] != ip:
        return False, "nonce_ip_mismatch"
    if rec["ua8"] != ua_hash(ua):
        return False, "nonce_ua_mismatch"
    if rec["hid"] != hid:
        return False, "nonce_hid_mismatch"
    if rec.get("host") and rec["host"] != host:
        return False, "nonce_host_mismatch"
    return True, "ok"


def consume_nonce(sid, ip, ua, hid, host="", purpose="entry", target=""):
    """One-shot, bound to identity, host, purpose and download target."""
    if not sid or not isinstance(sid, str) or len(sid) > 32:
        return False, "nonce_missing"
    with _nonce_lock:
        rec = _nonces.pop(sid, None)
    if not rec:
        return False, "nonce_unknown"
    if rec.get("purpose", "entry") != purpose:
        return False, "nonce_purpose_mismatch"
    if purpose == "download" and rec.get("target") != target:
        return False, "nonce_target_mismatch"
    ok, why = _nonce_identity(rec, ip, ua, hid, host)
    if not ok:
        return ok, why
    return True, "ok"


# ---------------------------------------------------------------- per-download permission
_download_grants = {}
_download_lock = threading.Lock()
DOWNLOAD_HOSTS = set(CFG.get("download_hosts", ["mc.example.com", "mc.example.net", "sv.example.com", "game.example.com", "nav.example.com", "kq.example.com"]))


def safe_download_target(target, host):
    """Validate a navigation target; never fetch arbitrary files server-side."""
    if not isinstance(target, str) or not target or len(target) > 8192:
        return None
    if "\\" in target or any(ord(c) < 32 or ord(c) == 127 for c in target):
        return None
    decoded = urllib.parse.unquote(target)
    if "\\" in decoded or any(ord(c) < 32 or ord(c) == 127 for c in decoded):
        return None
    if target.startswith("/"):
        return target if not target.startswith("//") and safe_return(target) == target else None
    try:
        url = urlsplit(target)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.port not in (None, 80, 443):
            return None
        if any(c in url.netloc for c in [';', '"', "'", '<', '>']):
            return None
        name = url.hostname.lower().rstrip(".")
        if name == "localhost" or name.endswith((".localhost", ".local", ".internal")) or "." not in name:
            return None
        try:
            if not ipaddress.ip_address(name).is_global:
                return None
        except ValueError:
            pass
        return target
    except ValueError:
        return None


def issue_download_grant(target, host, ip, ua, hid):
    token = os.urandom(24).hex()
    now = time.time()
    with _download_lock:
        for key in [key for key, row in _download_grants.items() if row["exp"] < now]:
            _download_grants.pop(key, None)
        if len(_download_grants) >= 10000:
            raise ValueError("download_capacity")
        _download_grants[token] = {"exp": now + 90, "ip": ip, "ua8": ua_hash(ua), "hid": hid, "host": host, "target": target}
    return token


def consume_download_grant(token, target, host, ip, ua, hid):
    with _download_lock:
        rec = _download_grants.pop(token, None)
    if not rec:
        return False, "download_grant_unknown"
    ok, why = _nonce_identity(rec, ip, ua, hid, host)
    if not ok:
        return ok, why
    return (True, "ok") if rec["target"] == target else (False, "download_target_mismatch")


def download_transfer(target, host, ip, ua, hid):
    data = json.dumps({"exp": int(time.time()) + 600, "target": target, "host": host,
                       "net": net_key(ip), "ua": ua_hash(ua), "hid": hid}, separators=(",", ":"))
    payload = base64.urlsafe_b64encode(data.encode()).decode().rstrip("=")
    return payload + "." + _sign("download:" + payload)


def check_download_transfer(value, target, host, ip, ua, hid):
    try:
        payload, sig = value.split(".", 1)
        if not hmac.compare_digest(sig, _sign("download:" + payload)):
            return False
        row = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return row["exp"] >= time.time() and row["target"] == target and row["host"] == host and row["net"] == net_key(ip) and row["ua"] == ua_hash(ua) and row["hid"] == hid
    except (ValueError, KeyError, TypeError):
        return False


# ---------------------------------------------------------------- browser signals
def check_signals(sig, headers):
    """Validate the packet the checkpoint page computes in the browser."""
    if not REQUIRE_SIGNALS:
        return True, "signals_off"
    if not isinstance(sig, dict):
        return False, "signals_missing"
    ua_hdr = headers.get("User-Agent") or ""
    try:
        hc = int(sig.get("hc") or 0)
        dwell = int(sig.get("dwell") or 0)
        sw = int(sig.get("sw") or 0)
        sh = int(sig.get("sh") or 0)
    except (TypeError, ValueError):
        return False, "signals_bad_type"
    if BLOCK_WEBDRIVER and sig.get("wd") is True:
        return False, "webdriver"
    if BLOCK_HEADLESS_UA and ("HeadlessChrome" in ua_hdr or "headless" in ua_hdr.lower()):
        return False, "headless_ua"
    js_ua = str(sig.get("ua") or "")
    if not js_ua or js_ua != ua_hdr:
        return False, "ua_js_mismatch"
    langs = str(sig.get("lang") or "")
    if not langs:
        return False, "lang_js_missing"
    al = (headers.get("Accept-Language") or "").split(",")[0].split(";")[0].strip().lower()
    js_lang = langs.split(",")[0].split(";")[0].strip().lower()
    if al and js_lang and al.split("-")[0] != js_lang.split("-")[0]:
        return False, "lang_mismatch"
    if not str(sig.get("tz") or ""):
        return False, "tz_missing"
    if sw < 240 or sh < 240:
        return False, "screen_bad"
    if not str(sig.get("cv") or ""):
        return False, "canvas_missing"
    if hc < 1:
        return False, "hc_missing"
    if dwell < MIN_DWELL_MS:
        return False, "too_fast"
    return True, f"dwell={dwell}"


# ---------------------------------------------------------------- helpers
def safe_return(uri, host=None):
    """Only allow internal paths like /foo?x=1.

    Reject anything that a browser could re-interpret as another origin:
    no scheme, no leading //, no backslash (browsers normalize "\\" to "/",
    so "/\\evil.example" becomes "//evil.example"), no control characters.
    """
    if not uri or not uri.startswith("/") or uri.startswith("//"):
        return "/"
    if "\\" in uri:
        return "/"
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in uri):
        return "/"
    return uri


with open(os.path.join(BASE, "checkpoint.html"), encoding="utf-8") as template_file:
    CHALLENGE_HTML = template_file.read()


def _ttl_text(host):
    ttl = ttl_for(host)
    if ttl % 86400 == 0:
        return f"{ttl // 86400} 天"
    if ttl < 3600:
        return f"{max(1, ttl // 60)} 分钟"
    return f"{max(1, ttl // 3600)} 小时"


def render_checkpoint(host, ret, nonce=""):
    values = {
        "@@SITE@@": escape(host),
        "@@SITEKEY@@": escape(SITEKEY),
        "@@NONCE@@": escape(nonce),
        "@@ACTION@@": escape(TURNSTILE_ACTION),
        "@@RETURN_JSON@@": json.dumps(ret).replace("<", "\\u003c"),
        "@@TTL_TEXT@@": escape(_ttl_text(host)),
    }
    # One substitution pass: user data must never become another template token.
    return re.sub(r"@@(?:SITE|SITEKEY|NONCE|ACTION|RETURN_JSON|TTL_TEXT)@@",
                  lambda match: values[match[0]], CHALLENGE_HTML)


def logev(event, **kv):
    pairs = [f"{k}={v}" for k, v in kv.items() if v is not None]
    sys.stderr.write(f"{event} " + " ".join(pairs) + "\n")


_rl = defaultdict(deque)
_rl_lock = threading.Lock()


def rate_ok(key, limit=RL_LIMIT, window=RL_WINDOW):
    """Sliding-window limiter; key is a tuple so buckets stay independent."""
    if limit <= 0:
        return True
    now = time.time()
    with _rl_lock:
        dq = _rl[key]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return False
        dq.append(now)
        if len(_rl) > 20000:
            for k in [k for k, v in list(_rl.items()) if not v][:5000]:
                _rl.pop(k, None)
        return True


def token_age_ok(challenge_ts, host=""):
    if not isinstance(challenge_ts, str) or not challenge_ts:
        return False, "no_ts"
    try:
        ts = datetime.fromisoformat(challenge_ts.replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - ts).total_seconds()
    except (ValueError, TypeError):
        return False, "bad_ts"
    if host in STRICT_HOSTS and age < -30:
        return False, "future_ts"
    max_age = min(MAX_TOKEN_AGE, 120) if host in STRICT_HOSTS else MAX_TOKEN_AGE
    if age > max_age:
        return False, f"stale_token({int(age)}s)"
    return True, f"{int(age)}s"


def validate_turnstile_result(result, host, action, nonce):
    """Require successful verification and all explicitly bound metadata.

    Staging with official test keys may use log mode because their hostname and
    metadata are dummy values. Production remains enforce on every field.
    """
    if not isinstance(result, dict) or result.get("success") is not True:
        return False, "siteverify_rejected"
    age_ok, why = token_age_ok(result.get("challenge_ts"), host)
    if not age_ok:
        return False, "token_age:" + why
    reported = result.get("hostname")
    host_ok = isinstance(reported, str) and bool(reported) and (reported == host or host.endswith("." + reported))
    if host in STRICT_HOSTS:
        host_ok = reported == host
    if not host_ok and VERIFY_HOSTNAME == "enforce":
        return False, "hostname_mismatch"
    if result.get("action") != action and ENFORCE_ACTION == "enforce":
        return False, "action_mismatch"
    if result.get("cdata") != nonce and ENFORCE_CDATA == "enforce":
        return False, "cdata_mismatch"
    return True, "ok"


def _siteverify(token, ip, host=""):
    """Validate a single-use response with the real Cloudflare Siteverify API."""
    def call(extra):
        form = {"secret": SECRET, "response": token}
        form.update(extra)
        req = urllib.request.Request(
            SITEVERIFY, data=urllib.parse.urlencode(form).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    res = call({"remoteip": ip} if (SEND_REMOTEIP and ip) else {})
    if SEND_REMOTEIP and ip and not res.get("success") and host not in STRICT_HOSTS:
        codes = res.get("error-codes") or []
        if any("invalid-input-response" in c for c in codes):
            alt = call({})
            if alt.get("success"):
                logev("verify", warn="remoteip_rejected", ip=ip, codes=",".join(codes))
                return alt, True
    return res, False


class H(BaseHTTPRequestHandler):
    server_version = "gate"
    sys_version = ""
    def log_message(self, fmt, *a):
        return          # only structured logev() lines; avoid duplicate noise
    def _send(self, code, body=b"", ctype="text/plain", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _fail(self, code, reason):
        body = json.dumps({"ok": False, "error": reason}, ensure_ascii=False).encode()
        extra = {"X-Ts-Reason": reason}
        if code == 429:
            extra["Retry-After"] = str(RL_WINDOW)
        return self._send(code, body, "application/json; charset=utf-8", extra)

    def _download_post(self, path):
        host = (self.headers.get("X-Origin-Host", "") or "").split(":")[0]
        if host not in DOWNLOAD_HOSTS:
            return self._fail(404, "download_host_unknown")
        origin = self.headers.get("Origin", "")
        if origin not in ("https://" + host, "http://" + host):
            return self._fail(403, "origin_mismatch")
        ip, src = client_ip(self.headers)
        ua = self.headers.get("User-Agent", "")
        hid = header_id(self.headers)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > 16384:
                return self._fail(400, "invalid_request_size")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                return self._fail(400, "invalid_json")
            target = safe_download_target(data.get("target"), host)
            if not target:
                return self._fail(400, "invalid_download_target")
            if path == "/download/prepare":
                limit = min(NONCE_PER_IP, 40) if host in STRICT_HOSTS else NONCE_PER_IP
                key = ("download_prepare", host, ip or src) if host in STRICT_HOSTS else ("download_prepare", ip or src)
                if not rate_ok(key, limit, 3600):
                    return self._fail(429, "too_many_challenges")
                nonce = issue_nonce(ip, ua, hid, host=host, purpose="download", target=target)
                return self._send(200, json.dumps({"ok": True, "nonce": nonce, "provider": PROVIDER, "sitekey": SITEKEY, "action": DOWNLOAD_ACTION, "cdata": nonce}).encode(), "application/json")
            if path == "/download/verify":
                limit = min(RL_LIMIT, 5) if host in STRICT_HOSTS else RL_LIMIT
                key = ("download_verify", host, ip or src) if host in STRICT_HOSTS else ("download_verify", ip or src)
                if not rate_ok(key, limit, RL_WINDOW):
                    return self._fail(429, "too_many_attempts")
                token = data.get("token")
                if not isinstance(token, str) or not token or len(token) > 4096:
                    return self._fail(400, "missing_token")
                ok, why = consume_nonce(data.get("nonce"), ip, ua, hid, host=host,
                                         purpose="download", target=target)
                if not ok:
                    return self._fail(403, why)
                ok, why = check_signals(data.get("sig"), self.headers)
                if not ok:
                    return self._fail(403, why)
                res, _ = _siteverify(token, ip, host=host)
                ok, why = validate_turnstile_result(res, host, DOWNLOAD_ACTION, str(data.get("nonce", "")))
                if not ok:
                    return self._fail(403, why)
                if not rate_ok(("download_success", ip or src), 60, 3600):
                    return self._fail(429, "too_many_downloads")
                grant = issue_download_grant(target, host, ip, ua, hid)
                logev("download", host=host, verdict="verified", target=hashlib.sha256(target.encode()).hexdigest()[:12])
                return self._send(200, json.dumps({"ok": True, "grant": grant}).encode(), "application/json")
            if path == "/download/commit":
                grant = data.get("grant")
                if not isinstance(grant, str) or len(grant) != 48:
                    return self._fail(403, "download_grant_missing")
                ok, why = consume_download_grant(grant, target, host, ip, ua, hid)
                if not ok:
                    return self._fail(403, why)
                extra = {}
                if target.startswith("/"):
                    cookie_path = urllib.parse.quote(urlsplit(target).path, safe="/%._~-")
                    cookie_name = "ts_dl_" + hashlib.sha256(target.encode()).hexdigest()[:10]
                    extra["Set-Cookie"] = cookie_name + "=" + download_transfer(target, host, ip, ua, hid) + "; Path=" + cookie_path + "; Max-Age=600; HttpOnly; Secure; SameSite=Strict"
                return self._send(200, b'{"ok":true}', "application/json", extra)
            return self._fail(404, "not_found")
        except (ValueError, TypeError):
            return self._fail(400, "invalid_json")
        except Exception as error:
            logev("download", verdict="error", err=type(error).__name__)
            return self._fail(502, "turnstile_unavailable")

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path in ("/download/modal.js", "/download/modal.css"):
            filename = "download-modal." + u.path.rsplit(".", 1)[1]
            with open(os.path.join(BASE, "assets", filename), "rb") as source:
                return self._send(200, source.read(), "text/javascript" if filename.endswith(".js") else "text/css")
        if u.path == "/download/check":
            host = (self.headers.get("X-Origin-Host", "") or "").split(":")[0]
            target = self.headers.get("X-Original-URI", "")
            ip, _ = client_ip(self.headers)
            ua = self.headers.get("User-Agent", "")
            name = "ts_dl_" + hashlib.sha256(target.encode()).hexdigest()[:10]
            values = dict(part.strip().split("=", 1) for part in self.headers.get("Cookie", "").split(";") if "=" in part)
            valid = check_download_transfer(values.get(name, ""), target, host, ip, ua, header_id(self.headers))
            return self._send(204 if valid else 401)
        if u.path == "/check":
            # failover/GMT 探测器指纹放行(观测自站点主控 IP 经边缘探测根路径)
            xff = self.headers.get("X-Forwarded-For", "").strip()
            ua = self.headers.get("User-Agent", "")
            orig = self.headers.get("X-Original-URI", "")
            conn = self.headers.get("X-Conn-IP", "").strip()
            from_edge = edge_allowed(conn)
            from_self = conn == MASTER_PROBE_IP
            if ua == "curl/8.5.0" and orig == "/":
                if xff == MASTER_PROBE_IP and from_edge:
                    return self._send(204)
                if from_self and xff in ("", MASTER_PROBE_IP):
                    return self._send(204)
            host = (self.headers.get("X-Origin-Host", "") or "").strip().split(":")[0]
            name = cookie_name_for(host)
            ip, src = client_ip(self.headers)
            hid = header_id(self.headers)
            val = ""
            for part in self.headers.get("Cookie", "").split(";"):
                part = part.strip()
                if part.startswith(name + "="):
                    val = part.split("=", 1)[1]
                    break
            ok, reason = check_cookie(val, ip, ua, hid, host=host)
            if ok:
                if reason != "ok":
                    logev("check", host=host, ip=ip, src=src, net=net_key(ip),
                          ua=ua_hash(ua), hid=hid, cookie=name,
                          verdict="allow", reason=reason)
                return self._send(204)
            if rate_ok(("logdeny", ip or src), 5, 60):   # cap log floods from scanners
                logev("check", host=host, ip=ip, src=src, net=net_key(ip),
                      ua=ua_hash(ua), hid=hid, cookie=name,
                      verdict="deny", reason=reason, len=len(val))
            return self._send(401, b"", extra={"X-Ts-Reason": reason})
        if u.path in ("/challenge", "/checkpoint"):
            ret = "/"
            if "return=" in u.query:
                ret = safe_return(u.query.split("return=", 1)[1])
            else:
                ret = safe_return((urllib.parse.parse_qs(u.query).get("return") or ["/"])[0])
            host = (self.headers.get("X-Origin-Host", "example.com") or "").split(":")[0]
            ip, src = client_ip(self.headers)
            ua = self.headers.get("User-Agent", "")
            limit = min(NONCE_PER_IP, 40) if host in STRICT_HOSTS else NONCE_PER_IP
            key = ("nonce", host, ip or src) if host in STRICT_HOSTS else ("nonce", ip or src)
            if not rate_ok(key, limit, 3600):
                logev("checkpoint", host=host, ip=ip, src=src, verdict="throttle")
                return self._fail(429, "too_many_challenges")
            nonce = issue_nonce(ip, ua, header_id(self.headers), host=host)
            html = render_checkpoint(host, ret, nonce)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if u.path == "/healthz":
            return self._send(200, b"ok")
        return self._send(404, b"not found")

    def do_POST(self):
        u = urlsplit(self.path)
        if u.path in ("/download/prepare", "/download/verify", "/download/commit"):
            return self._download_post(u.path)
        if u.path != "/verify":
            return self._send(404, b"not found")
        ip, src = client_ip(self.headers)
        host = (self.headers.get("X-Origin-Host", "") or "").strip().split(":")[0]
        ua = self.headers.get("User-Agent", "")
        hid = header_id(self.headers)
        limit = min(RL_LIMIT, 5) if host in STRICT_HOSTS else RL_LIMIT
        key = ("verify", host, ip or src) if host in STRICT_HOSTS else ("verify", ip or src)
        if not rate_ok(key, limit, RL_WINDOW):
            logev("verify", host=host, ip=ip, src=src, verdict="throttle")
            return self._fail(429, "too_many_attempts")
        try:
            n = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(n) or b"{}")
            token = str(data.get("token", ""))[:4096]
            ret = safe_return(data.get("return") or "/")
            if not token:
                return self._fail(400, "missing_token")

            # 1) single-use nonce, bound to this IP / UA / header fingerprint
            ok, why = consume_nonce(str(data.get("nonce", "")), ip, ua, hid,
                                    host=host)
            if not ok:
                logev("verify", host=host, ip=ip, src=src, ua=ua_hash(ua), hid=hid,
                      verdict="fail_nonce", reason=why)
                return self._fail(403, why)

            # 2) browser signal packet
            ok, why = check_signals(data.get("sig"), self.headers)
            if not ok:
                logev("verify", host=host, ip=ip, src=src, ua=ua_hash(ua), hid=hid,
                      verdict="fail_signals", reason=why)
                return self._fail(403, why)

            # 3) real, single-use Cloudflare verification.
            res, remoteip_rejected = _siteverify(token, ip, host=host)
            reported_host = res.get("hostname")
            codes = ",".join(res.get("error-codes", [])) or "-"
            if not res.get("success"):
                logev("verify", host=host, ip=ip, src=src, ua=ua_hash(ua), hid=hid,
                      verdict="fail", codes=codes, hostname=reported_host)
                return self._fail(403, "siteverify:" + codes)

            # 4/5) freshness and exact provider metadata, shared with downloads.
            ok, why = validate_turnstile_result(res, host, TURNSTILE_ACTION, str(data.get("nonce", "")))
            if not ok:
                logev("verify", host=host, ip=ip, src=src, verdict="fail_metadata", reason=why)
                return self._fail(403, why)
            _, age_txt = token_age_ok(res.get("challenge_ts"))
            host_ok = bool(reported_host) and (reported_host == host or host.endswith("." + reported_host))
            action = res.get("action")
            action_ok = action == TURNSTILE_ACTION
            cdata_ok = res.get("cdata") == str(data.get("nonce", ""))

            # 6) mint velocity per IP and per network prefix
            net = net_key(ip)
            if not rate_ok(("mintip", ip or src), MINT_PER_IP, 3600) or \
               not rate_ok(("mintnet", net), MINT_PER_NET, 3600):
                logev("verify", host=host, ip=ip, src=src, net=net, verdict="throttle_mint")
                return self._fail(429, "too_many_mints")

            name = cookie_name_for(host)
            ttl = ttl_for(host)
            dc = cookie_domain_attr(host)
            same_site = "Strict" if host in STRICT_HOSTS else "Lax"
            extra = {"Set-Cookie": f"{name}={make_cookie(host, ip, ua, ttl=ttl, hid=hid)}{dc}; "
                                   f"Path=/; Max-Age={ttl}; HttpOnly; Secure; SameSite={same_site}"}
            logev("verify", host=host, ip=ip, src=src, ua=ua_hash(ua), hid=hid, net=net,
                  verdict="ok", provider=PROVIDER, cookie=name, ttl=ttl, age=age_txt, hostname=reported_host,
                  host_ok=int(host_ok), action=action, action_ok=int(action_ok),
                  cdata_ok=int(cdata_ok), remoteip_rejected=int(remoteip_rejected), codes=codes)
            return self._send(303, b"", "text/plain", {**extra, "Location": ret})
        except Exception as e:
            logev("verify", host=host, ip=ip, src=src, verdict="error", err=str(e)[:200])
            return self._send(500, b"internal error")


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"captcha-gate provider={PROVIDER} listening on 127.0.0.1:{PORT} epoch={EPOCH} "
          f"bind={CFG.get('cookie_bind', 'ua+net')} v4={V4_MASK} v6={V6_MASK} "
          f"signals={int(REQUIRE_SIGNALS)} webdriver={int(BLOCK_WEBDRIVER)} "
          f"hostname={VERIFY_HOSTNAME} action={ENFORCE_ACTION} cdata={ENFORCE_CDATA}", flush=True)
    srv.serve_forever()
