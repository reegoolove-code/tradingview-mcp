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
