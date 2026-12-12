"""Probe a running Nabd server from outside, the way an attacker would.

  python -m server.security_check https://your-domain.example

Exit code 0 = all checks passed, 1 = something needs attention (cron can email you).
It sends only 2 attack-like requests, below the 5-strike ban threshold."""
import http.client
import json
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse


def req(url, method="GET", body=None, headers=None):
    r = urllib.request.Request(url, data=body, method=method, headers=headers or {})

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(r, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def ws_status(base, origin):
    u = urlparse(base)
    conn = (http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=10, context=ssl.create_default_context())
            if u.scheme == "https" else http.client.HTTPConnection(u.hostname, u.port or 80, timeout=10))
    conn.request("GET", "/ws", headers={"Upgrade": "websocket", "Connection": "Upgrade", "Origin": origin,
                                        "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==", "Sec-WebSocket-Version": "13"})
    return conn.getresponse().status


def main(base):
    base = base.rstrip("/")
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    s, h, _ = req(base + "/account.html")
    h = {k.lower(): v for k, v in h.items()}
    check("account page reachable", s == 200, s)
    for k in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy"):
        check(f"header {k}", k in h)
    check("server header hidden", "server" not in h or "uvicorn" not in h.get("server", "").lower(), h.get("server"))
    csp = h.get("content-security-policy", "")
    check("CSP blocks inline scripts it doesn't know", "script-src" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0])
    if base.startswith("https://"):
        check("HSTS on", "strict-transport-security" in h)
        s2, h2, _ = req("http://" + base[8:] + "/account.html")
        check("plain http redirects to https", s2 in (301, 302, 307, 308) and h2.get("Location", "").startswith("https://"), s2)
    else:
        check("served over HTTPS", False, "use an https:// URL in production")

    s, h, _ = req(base + "/dashboard.html")
    me = json.loads(req(base + "/api/me")[2] or b"{}")
    if me.get("private"):
        check("private mode hides the site from visitors", s == 302, s)
        check("private mode hides market data", req(base + "/api/state?sym=SPX")[0] == 403)
    check("path traversal blocked", req(base + "/..%2f..%2fserver/config.py")[0] in (403, 404))
    check("cross-site POST rejected", req(base + "/api/login", "POST", b"{}", {"Origin": "https://evil.example",
                                                                             "Content-Type": "application/json"})[0] == 403)
    check("non-JSON POST rejected", req(base + "/api/login", "POST", b"a=b", {"Content-Type": "text/plain"})[0] == 415)
    check("cross-site WebSocket rejected", ws_status(base, "https://evil.example") != 101)
    check("API docs not exposed", req(base + "/docs")[0] in (302, 403, 404))
    check("sign-up closed while private", (not me.get("private")) or not me.get("registration"))

    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {'' if ok else detail}")
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"))
