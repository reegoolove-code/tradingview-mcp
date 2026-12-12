"""Security layer: headers, CSRF and origin checks, rate limits, intrusion detection with
automatic temporary bans, and a security event log.

It is pure ASGI middleware so it covers HTTP and WebSocket traffic alike."""
import base64
import hashlib
import json
import logging
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import unquote

log = logging.getLogger("nabd.security")

# Requests that only scanners and attackers send. A hit counts as a strike.
ATTACK_PATTERNS = re.compile(
    r"(\.\./|\.\.\\|%2e%2e|/\.env|/\.git|wp-admin|wp-login|xmlrpc|phpmyadmin|/etc/passwd|/proc/self|"
    r"<script|javascript:|union\s+select|select\s.+\sfrom|sleep\(|benchmark\(|\bor\s+1=1|'\s*or\s*'|"
    r"\$\{jndi:|cmd=|/cgi-bin/|\.php\b|\.asp\b|/actuator|/server-status|^/admin\b|^/administrator)", re.I)
MAX_BODY = 16 * 1024


def inline_script_hashes(site_dir: str) -> list[str]:
    """CSP hashes of every inline <script> in the site, so no other inline script can run."""
    hashes = set()
    for f in Path(site_dir).glob("*.html"):
        for body in re.findall(r"<script>(.*?)</script>", f.read_text(encoding="utf-8"), flags=re.S):
            hashes.add("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    return sorted(hashes)


def build_csp(site_dir: str) -> str:
    return "; ".join([
        "default-src 'self'",
        "script-src 'self' " + " ".join(inline_script_hashes(site_dir)),
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


class Shield:
    def __init__(self, app, site_dir: str, https_only: bool, log_path: str,
                 rate_per_min: int = 600, strikes_to_ban: int = 5, ban_seconds: int = 3600,
                 trust_proxy: bool = False):
        self.app = app
        self.csp = build_csp(site_dir)
        self.https_only = https_only
        self.rate, self.strikes_to_ban, self.ban_seconds = rate_per_min, strikes_to_ban, ban_seconds
        self.trust_proxy = trust_proxy
        self.hits: dict[str, deque] = defaultdict(deque)
        self.strikes: dict[str, deque] = defaultdict(deque)
        self.banned: dict[str, float] = {}
        self.events: deque = deque(maxlen=500)
        self.log_path = log_path

    # ---------- bookkeeping ----------
    def ip(self, scope) -> str:
        if self.trust_proxy:
            for k, v in scope.get("headers", []):
                if k == b"x-forwarded-for":
                    return v.decode().split(",")[0].strip()
        c = scope.get("client")
        return c[0] if c else "?"

    def event(self, kind: str, ip: str, detail: str = ""):
        e = {"t": time.time(), "kind": kind, "ip": ip, "detail": detail[:200]}
        self.events.appendleft(e)
        log.warning("security %s ip=%s %s", kind, ip, detail[:200])
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(e) + "\n")
        except OSError:
            pass

    def strike(self, ip: str, why: str):
        q = self.strikes[ip]
        now = time.time()
        q.append(now)
        while q and now - q[0] > 600:
            q.popleft()
        self.event("strike", ip, why)
        if len(q) >= self.strikes_to_ban:
            self.banned[ip] = now + self.ban_seconds
            self.event("ban", ip, f"{len(q)} strikes in 10 min, banned {self.ban_seconds}s")

    def is_banned(self, ip: str) -> bool:
        until = self.banned.get(ip)
        if until and until > time.time():
            return True
        if until:
            del self.banned[ip]
        return False

    def over_rate(self, ip: str) -> bool:
        q = self.hits[ip]
        now = time.time()
        q.append(now)
        while q and now - q[0] > 60:
            q.popleft()
        return len(q) > self.rate

    # ---------- ASGI ----------
    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        ip = self.ip(scope)
        headers = {k.decode().lower(): v.decode(errors="replace") for k, v in scope.get("headers", [])}
        raw = scope.get("raw_path", b"").decode(errors="replace") or scope.get("path", "")
        target = unquote(unquote(raw + "?" + scope.get("query_string", b"").decode(errors="replace")))

        if self.is_banned(ip):
            return await self.deny(scope, send, 403, "banned")
        if self.over_rate(ip):
            self.strike(ip, "rate limit")
            return await self.deny(scope, send, 429, "rate_limited")
        if ATTACK_PATTERNS.search(target):
            self.strike(ip, "attack pattern: " + target)
            return await self.deny(scope, send, 404, "not_found")

        host = headers.get("host", "")
        origin = headers.get("origin")
        if scope["type"] == "websocket":
            # block cross-site WebSocket hijacking
            if not origin or origin.split("://", 1)[-1] != host:
                self.strike(ip, f"websocket origin {origin!r}")
                return await self.deny(scope, send, 403, "bad_origin")
            return await self.app(scope, receive, send)

        method = scope.get("method", "GET")
        if method not in ("GET", "HEAD", "POST", "OPTIONS"):
            return await self.deny(scope, send, 405, "method_not_allowed")
        if method == "POST":
            # CSRF: same-origin JSON only
            if origin and origin.split("://", 1)[-1] != host:
                self.strike(ip, f"cross-site POST from {origin}")
                return await self.deny(scope, send, 403, "bad_origin")
            if int(headers.get("content-length") or 0) > 0 and not headers.get("content-type", "").startswith("application/json"):
                return await self.deny(scope, send, 415, "json_required")
            if int(headers.get("content-length") or 0) > MAX_BODY:
                return await self.deny(scope, send, 413, "too_large")

        async def send_wrapper(msg):
            if msg["type"] == "http.response.start":
                h = [(k, v) for k, v in msg.get("headers", []) if k.lower() not in (b"server",)]
                h += [(b"content-security-policy", self.csp.encode()),
                      (b"x-frame-options", b"DENY"),
                      (b"x-content-type-options", b"nosniff"),
                      (b"referrer-policy", b"same-origin"),
                      (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
                      (b"cross-origin-opener-policy", b"same-origin"),
                      (b"cross-origin-resource-policy", b"same-origin")]
                if self.https_only:
                    h.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                if raw.startswith("/api/"):
                    h.append((b"cache-control", b"no-store"))
                msg = {**msg, "headers": h}
                if msg.get("status") in (401, 403) and raw.startswith("/api/login"):
                    self.strike(ip, "failed login")
            await send(msg)

        # cap the request body even when Content-Length lies
        seen = 0

        async def receive_wrapper():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > MAX_BODY:
                    self.strike(ip, "oversized body")
                    raise ValueError("request body too large")
            return msg

        return await self.app(scope, receive_wrapper, send_wrapper)

    async def deny(self, scope, send, status, code):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4403})
            return
        body = json.dumps({"error": code}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"x-content-type-options", b"nosniff")]})
        await send({"type": "http.response.body", "body": body})
