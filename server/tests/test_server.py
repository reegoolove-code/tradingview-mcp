import os
import tempfile

os.environ.update(SECURITY_LOG=os.path.join(tempfile.mkdtemp(), "sec.log"), RATE_PER_MIN="100000", DATA_MODE="sim", SITE_PRIVATE="true", REGISTRATION_OPEN="false", HTTPS_ONLY="false",
                  SECRET_KEY="test-secret", FREE_DELAY_MIN="15",
                  DB_PATH=os.path.join(tempfile.mkdtemp(), "t.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import gex  # noqa: E402
from server.auth import hash_password, password_ok, verify_password  # noqa: E402
from server.app import app, db  # noqa: E402
from server.state import UState, market  # noqa: E402


def test_bs_gamma_peaks_at_the_money():
    T = 1 / 365
    atm = gex.bs_gamma(6900, 6900, T, 0.15)
    assert atm > gex.bs_gamma(6900, 6800, T, 0.15) > 0
    assert gex.bs_gamma(6900, 6900, 0, 0.15) == 0


def test_flip_and_walls():
    chain = [{"K": k, "c": 5000 if k >= 6900 else 500, "p": 5000 if k <= 6850 else 500, "ivc": .15, "ivp": .15}
             for k in range(6700, 7101, 5)]
    lv = gex.levels(chain, 6900, 1 / 365, 50)
    assert lv["call_wall"] >= 6900 and lv["put_wall"] <= 6850
    assert 6850 < lv["flip"] < 6900


def test_passwords():
    h = hash_password("Abcdef1!")
    assert verify_password("Abcdef1!", h) and not verify_password("wrong", h)
    assert password_ok("Abcdef1!") and not password_ok("abcdefgh") and not password_ok("Ab1!")


def test_delayed_never_leaks_realtime():
    st = UState("TST", 5, 50, "t")
    market.u["TST"] = st
    st.on_price(100)
    market.record_history()
    assert market.delayed("TST", 15) is None
    del market.u["TST"]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_private_site_redirects_visitors(client):
    r = client.get("/dashboard.html", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/account.html"
    assert client.get("/api/state?sym=SPX").status_code == 403
    assert client.get("/account.html").status_code == 200
    assert client.get("/assets/site.css").status_code == 200


def test_registration_closed(client):
    r = client.post("/api/register", json={"email": "a@b.co", "name": "A", "password": "Abcdef1!"})
    assert r.status_code == 403


def test_admin_login_and_live_data(client):
    db.create_user("owner@example.com", "Owner", "", hash_password("Owner-pass1"), "elite", True)
    assert client.post("/api/login", json={"email": "owner@example.com", "password": "nope"}).status_code == 401
    r = client.post("/api/login", json={"email": "owner@example.com", "password": "Owner-pass1"})
    assert r.status_code == 200 and r.json()["live"] is True
    assert client.get("/dashboard.html").status_code == 200
    s = client.get("/api/state?sym=SPX").json()
    assert s["delayed"] is False and s["bars"] and s["oi"] and s["tYears"] > 0
    lv = client.get("/api/levels?sym=SPX").json()
    assert {"call_wall", "put_wall", "flip", "net_gex"} <= lv.keys()
    with client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
        ws.send_json({"sym": "SPX"})
        assert ws.receive_json()["sym"] == "SPX"
    client.post("/api/logout")
    assert client.get("/api/me").json()["user"] is None


def test_path_traversal_blocked(client):
    db.create_user("adm2@example.com", "A2", "", hash_password("Owner-pass2"), "elite", True)
    client.post("/api/login", json={"email": "adm2@example.com", "password": "Owner-pass2"})
    assert client.get("/../server/config.py").status_code == 404
    assert client.get("/%2e%2e/server/config.py").status_code == 404


def test_security_headers_and_csp(client):
    r = client.get("/account.html")
    h = r.headers
    assert "server" not in h
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
    csp = h["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    import base64, hashlib, re
    body = re.search(r"<script>(.*?)</script>", r.text, re.S).group(1)
    assert base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() in csp


def test_csrf_and_content_type(client):
    assert client.post("/api/login", json={}, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/login", content="email=a", headers={"content-type": "text/plain"}).status_code == 415


def test_cross_site_websocket_rejected(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_scanner_gets_banned():
    with TestClient(app, client=("203.0.113.9", 5000)) as c:
        for path in ["/.env", "/wp-admin", "/.git/config", "/x?q=union%20select", "/etc/passwd"]:
            assert c.get(path).status_code == 404
        assert c.get("/account.html").status_code == 403      # now banned


def test_admin_security_view(client):
    client.post("/api/login", json={"email": "owner@example.com", "password": "Owner-pass1"})
    d = client.get("/api/admin/security").json()
    assert "warnings" in d and "events" in d
    client.post("/api/logout")
    assert client.get("/api/admin/security").status_code in (302, 403)


def test_implied_vol_round_trip_and_parity():
    F, T = 6900.0, 2 / (365 * 24)
    for K, call in ((6900, True), (6850, False), (6950, True)):
        px = gex.bs_price(F, K, T, 0.18, call)
        assert abs(gex.implied_vol(px, F, K, T, call) - 0.18) < 1e-4
    assert gex.implied_vol(0.0, F, 6900, T, True) is None
    quotes = [(K, gex.bs_price(F, K, T, .2, True), gex.bs_price(F, K, T, .2, False)) for K in range(6850, 6951, 5)]
    assert abs(gex.parity_spot(quotes) - F) < 1e-6


class FakeWebull:
    """Stands in for the Webull SDK: an SPXW chain priced at 6900 with open interest."""
    def __init__(self, with_oi=True):
        self.F, self.with_oi, self.T = 6900.0, with_oi, 5 / (365 * 24)

    def contracts(self, und, root, expiry, lo, hi):
        return {"data": [{"symbol": f"SPXW{K}{r}", "strike_price": str(K), "option_type": "CALL" if r == "C" else "PUT"}
                         for K in range(int(lo) // 5 * 5, int(hi), 5) for r in "CP"]}["data"]

    def option_snapshots(self, symbols):
        out = []
        for s in symbols:
            K, call = float(s[4:-1]), s.endswith("C")
            px = gex.bs_price(self.F, K, self.T, 0.16, call)
            q = {"symbol": s, "bid": str(round(px * 0.99, 4)), "ask": str(round(px * 1.01, 4)), "price": px, "volume": "10"}
            if self.with_oi:
                q["open_interest"] = str(1000 + (30000 if call and K == 6950 else 0) + (30000 if not call and K == 6850 else 0))
            out.append(q)
        return out

    def stock_snapshot(self, sym):
        return {"symbol": sym, "price": "690.0", "pre_close": "688.0", "volume": "1000"}

    def stock_bars(self, sym, count=390):
        return []


def _webull_feed(api):
    import asyncio
    from server.config import KNOWN
    from server.feeds import webull
    from server.state import Market
    mk = Market()
    feed = webull.Feed(mk, api, (KNOWN["SPX"],), 1.5, "SPY", 250000)
    async def go():
        await feed.setup_underlying(KNOWN["SPX"])
        await feed.update()
    asyncio.run(go())
    return mk, feed


def test_webull_feed_builds_chain_from_parity_and_iv(monkeypatch):
    from server import state
    from datetime import datetime
    monkeypatch.setattr(state, "ny_now", lambda: datetime(2026, 12, 14, 11, 0, tzinfo=state.NY))
    import server.feeds.webull as wb
    monkeypatch.setattr(wb, "ny_now", lambda: datetime(2026, 12, 14, 11, 0, tzinfo=state.NY))
    mk, feed = _webull_feed(FakeWebull())
    st = mk.u["SPX"]
    assert abs(st.last() - 6900) < 0.5                       # index priced by put-call parity
    assert len(feed.und["SPX"]["opts"]) <= wb.MAX_CONTRACTS
    row = st.chain[6950.0]
    assert row["c"] == 31000 and abs(row["ivc"] - 0.16) < 0.01      # OI from Webull, IV solved from the mid
    lv = gex.levels(list(st.chain.values()), st.last(), 5 / (365 * 24), 50)
    assert lv["call_wall"] == 6950 and lv["put_wall"] == 6850
    assert not feed.oi_missing


def test_webull_feed_flags_missing_open_interest(monkeypatch):
    from server import state
    from datetime import datetime
    import server.feeds.webull as wb
    monkeypatch.setattr(wb, "ny_now", lambda: datetime(2026, 12, 14, 11, 0, tzinfo=state.NY))
    mk, feed = _webull_feed(FakeWebull(with_oi=False))
    assert feed.oi_missing and "open interest not supplied" in mk.status


def test_admin_switches_data_source(client):
    assert client.get("/api/admin/source").status_code == 403
    client.post("/api/login", json={"email": "owner@example.com", "password": "Owner-pass1"})
    v = client.get("/api/admin/source").json()
    assert {o["id"] for o in v["options"]} == {"ibkr", "webull", "sim"}
    assert next(o for o in v["options"] if o["id"] == "webull")["configured"] is False
    assert client.post("/api/admin/source", json={"source": "webull"}).status_code == 409
    assert client.post("/api/admin/source", json={"source": "nope"}).status_code == 400
    assert client.post("/api/admin/source", json={"source": "sim"}).json()["current"] == "sim"
    assert db.get_setting("data_source") == "sim"
    assert client.get("/api/status").json()["source"] == "Demo (simulated)"


def test_webull_worker_lines_round_trip(monkeypatch):
    from datetime import datetime
    from server import state
    import server.feeds.webull as wb
    monkeypatch.setattr(wb, "ny_now", lambda: datetime(2026, 12, 14, 11, 0, tzinfo=state.NY))
    mk, _ = _webull_feed(FakeWebull())
    mk.connected, mk.status = True, "live (Webull)"
    other = state.Market()
    wb.apply(other, wb.encode(mk))
    a, b = mk.snapshot("SPX"), other.snapshot("SPX")
    assert other.connected and other.status == "live (Webull)"
    assert a["oi"] == b["oi"] and a["bars"] == b["bars"] and a["expiry"] == b["expiry"]


def test_webull_worker_process_reports_errors_through_the_pipe():
    """Starts the real worker with this Python (no Webull SDK installed here): the server
    side must receive the worker's error status over the pipe and stay up."""
    import asyncio
    import sys
    from server.config import KNOWN
    from server.feeds import webull as wb
    from server.state import Market
    mk = Market()

    async def go():
        t = asyncio.create_task(wb.run(mk, (KNOWN["SPX"],), "key", "secret", python=sys.executable))
        for _ in range(100):
            await asyncio.sleep(0.1)
            if "Webull error" in mk.status:
                break
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    assert "Webull error" in mk.status and not mk.connected


def test_news_store_normalises_calendar_and_headlines():
    from server.news import NewsStore, to_ms
    s = NewsStore()
    s.set_calendar([{"event_name": "CPI m/m", "release_date": "2026-12-15", "release_clock": "08:30", "actual": "0.4%",
                     "consensus": "0.3%", "previous": "0.2%", "importance": "High"},
                    {"name": "Crude Oil Inventories", "timestamp": 1797500000000, "forecast": "-1.8M", "star": 2},
                    {"title": "no time"}], "Webull")
    assert len(s.calendar) == 2
    cpi = next(e for e in s.calendar if e["name"] == "CPI m/m")
    assert cpi["actual"] == 0.4 and cpi["forecast"] == 0.3 and cpi["unit"] == "%" and cpi["imp"] == 3
    assert cpi["at"] == to_ms("2026-12-15 08:30")                  # plain times are New York time
    s.add_headlines([{"title": "Stocks rally", "url": "javascript:alert(1)", "publish_time": "2026-12-11T15:00:00Z", "sentiment": "positive"},
                     {"headline": "Fed holds", "url": "https://example.com/a", "id": "x1"}], "Webull")
    s.add_headlines([{"headline": "Fed holds", "id": "x1"}], "Interactive Brokers")    # duplicate ignored
    h = {x["title"]: x for x in s.headlines}
    assert len(s.headlines) == 2 and h["Stocks rally"]["url"] is None and h["Stocks rally"]["sentiment"] == "POSITIVE"
    assert s.sources == {"calendar": "Webull", "news": "Webull"}


def test_webull_news_worker_emits_calendar_and_headlines():
    import asyncio
    from server.feeds import webull as wb

    class FakeNewsAPI:
        def economic_calendar(self, region, start, end):
            return [{"event_name": "Nonfarm Payrolls", "release_time": "2026-12-18 08:30:00", "forecast": "180K"}]

        def news_search(self, keyword):
            return [{"title": f"{keyword} headline", "id": keyword}]

    out = []

    async def go():
        t = asyncio.create_task(wb.run_news(FakeNewsAPI, out.append, keywords=("Fed", "oil"), news_every=0.05))
        await asyncio.sleep(0.2)
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    asyncio.run(go())
    assert out[0] == {"status": "live (Webull news)"}
    assert any(d.get("calendar") and d["calendar"][0]["region"] == "US" for d in out)
    assert any(d.get("headlines") and len(d["headlines"]) == 2 for d in out)


def test_ib_headline_metadata_is_stripped():
    from server.feeds.ibkr import _clean_headline
    assert _clean_headline("{A:800015:L:en:K:0.97:C:0.97}Fed holds rates steady") == "Fed holds rates steady"
    assert _clean_headline("Plain headline") == "Plain headline"


def test_news_endpoint_is_private_until_launch(client):
    client.post("/api/logout")
    assert client.get("/api/news").status_code == 403
    client.post("/api/login", json={"email": "owner@example.com", "password": "Owner-pass1"})
    d = client.get("/api/news").json()
    assert set(d) >= {"calendar", "headlines", "sources", "status"}


def test_calendar_polls_fast_around_a_release():
    from server.feeds.webull import release_due
    from server.news import to_ms
    at = to_ms("2026-12-18 08:30")
    ev = [{"event_name": "Nonfarm Payrolls", "release_time": "2026-12-18 08:30:00", "forecast": "180K"}]
    assert release_due(ev, at + 5 * 60000)                       # 5 min after, no actual yet: poll fast
    assert not release_due(ev, at - 30 * 60000)                  # half an hour before: normal pace
    assert not release_due([dict(ev[0], actual="210K")], at + 5 * 60000)   # number is in: normal pace
