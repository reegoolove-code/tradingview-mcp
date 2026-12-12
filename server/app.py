"""Nabd SPX web server: serves the website, accounts, and live market data.

Run:  uvicorn server.app:app --host 0.0.0.0 --port 8000
"""
import asyncio
import logging
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from starlette.middleware.sessions import SessionMiddleware

from . import gex
from .auth import EMAIL_RE, hash_password, password_ok, verify_password
from .config import SOURCES, settings
from .db import DB
from .security import Shield
from .news import news, run_webull as run_webull_news
from .state import market

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("nabd")
db = DB(settings.db_path)
SITE = Path(settings.site_dir).resolve()
PUBLIC_WHEN_PRIVATE = {"/account.html", "/api/status", "/api/login", "/api/logout", "/api/me", "/api/register", "/healthz"}
LIVE_PLANS = {"pro", "elite"}


def source_configured(src: str) -> bool:
    if src == "webull":
        return bool(settings.webull_app_key and settings.webull_app_secret)
    return src in SOURCES


async def _run_feed(src: str):
    kw = dict(unds=settings.underlyings, macro_syms=settings.macro, strike_range_pct=settings.strike_range_pct,
              volume_proxy=settings.volume_proxy, large_trade_min=settings.large_trade_min)
    if src == "ibkr":
        from .feeds import ibkr
        await ibkr.run(market, host=settings.ib_host, port=settings.ib_port, client_id=settings.ib_client_id, **kw)
    elif src == "webull":
        from .feeds import webull
        await webull.run(market, app_key=settings.webull_app_key, app_secret=settings.webull_app_secret,
                         region=settings.webull_region, endpoint=settings.webull_endpoint or None,
                         token_dir=settings.webull_token_dir, poll=settings.webull_poll_sec,
                         python=settings.webull_python or None, **kw)
    else:
        from .feeds import sim
        await sim.run(market, **kw)


class Source:
    """The one running market-data feed. The admin can switch it while the site runs;
    the choice is saved so a restart keeps it (DATA_MODE is only the first default)."""

    def __init__(self):
        self.task: asyncio.Task | None = None
        self.current = ""

    def initial(self) -> str:
        src = db.get_setting("data_source") or settings.data_mode
        return src if src in SOURCES else "sim"

    async def start(self, src: str):
        await self.stop()
        market.u.clear()
        market.macro.clear()
        market.connected, market.status = False, f"starting {SOURCES[src]}"
        self.current = src
        self.task = asyncio.create_task(_run_feed(src))

    async def stop(self):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
        self.task = None


source = Source()


@asynccontextmanager
async def lifespan(_app):
    await source.start(source.initial())
    news_task = asyncio.create_task(run_webull_news(news, settings.webull_python or None, settings.webull_app_key,
                                                    settings.webull_app_secret))
    log.info("data source %s, private=%s, registration=%s", source.current, settings.site_private,
             settings.registration_open)
    yield
    news_task.cancel()
    await source.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
secret = settings.secret_key or secrets.token_hex(32)
if not settings.secret_key:
    log.warning("SECRET_KEY not set: sessions reset on every restart")


def current_user(request_or_ws):
    uid = request_or_ws.session.get("uid")
    return db.by_id(uid) if uid else None


def can_see_live(user) -> bool:
    return bool(user and (user["is_admin"] or user["plan"] in LIVE_PLANS))


@app.middleware("http")
async def privacy_gate(request: Request, call_next):
    """While SITE_PRIVATE is on, only admin accounts can open the site."""
    path = request.url.path
    if settings.site_private and path not in PUBLIC_WHEN_PRIVATE and not path.startswith("/assets/"):
        user = current_user(request)
        if not (user and user["is_admin"]):
            if path.startswith("/api/"):
                return JSONResponse({"error": "private"}, status_code=403)
            return RedirectResponse("/account.html", status_code=302)
    resp = await call_next(request)
    if settings.site_private:
        resp.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    return resp


# added after the gate so it wraps it (sessions must be decoded before the gate runs)
app.add_middleware(SessionMiddleware, secret_key=secret, same_site="lax", https_only=settings.https_only,
                   max_age=14 * 24 * 3600, session_cookie="nabd")
# outermost layer: attack detection, bans, CSRF/origin checks and security headers
app.add_middleware(Shield, site_dir=settings.site_dir, https_only=settings.https_only, log_path=settings.security_log,
                   rate_per_min=settings.rate_per_min, trust_proxy=settings.trust_proxy)


def config_warnings() -> list[str]:
    w = []
    if not settings.secret_key or len(settings.secret_key) < 32:
        w.append("SECRET_KEY missing or shorter than 32 characters")
    if not settings.https_only:
        w.append("HTTPS_ONLY is off: session cookies can travel unencrypted")
    if settings.registration_open and settings.site_private:
        w.append("registration is open while the site is private")
    return w


for _w in config_warnings():
    log.warning("CONFIG: %s", _w)

# ---------- accounts ----------
_fails: dict[str, list[float]] = defaultdict(list)


def _limited(key: str) -> bool:
    now = time.time()
    _fails[key] = [t for t in _fails[key] if now - t < 900]
    return len(_fails[key]) >= 8


def _user_json(u):
    return {"email": u["email"], "name": u["name"], "plan": u["plan"], "admin": bool(u["is_admin"]),
            "live": can_see_live(u)}


@app.post("/api/register")
async def register(request: Request):
    if not settings.registration_open:
        return JSONResponse({"error": "registration_closed"}, status_code=403)
    ip = request.client.host if request.client else "?"
    if _limited("reg:" + ip):
        return JSONResponse({"error": "too_many_attempts"}, status_code=429)
    _fails["reg:" + ip].append(time.time())
    d = await request.json()
    email, name, pw = str(d.get("email", "")).strip()[:254], str(d.get("name", "")).strip()[:80], str(d.get("password", ""))[:256]
    phone = str(d.get("phone", ""))[:24]
    if not EMAIL_RE.match(email) or len(name) < 2:
        return JSONResponse({"error": "invalid"}, status_code=400)
    if not password_ok(pw):
        return JSONResponse({"error": "weak_password"}, status_code=400)
    if db.by_email(email):
        return JSONResponse({"error": "exists"}, status_code=409)
    uid = db.create_user(email, name, phone, hash_password(pw))
    request.session["uid"] = uid
    return _user_json(db.by_id(uid))


@app.post("/api/login")
async def login(request: Request):
    ip = request.client.host if request.client else "?"
    if _limited(ip):
        return JSONResponse({"error": "too_many_attempts"}, status_code=429)
    d = await request.json()
    email = str(d.get("email", "")).lower().strip()[:254]
    if _limited("acct:" + email):
        return JSONResponse({"error": "too_many_attempts"}, status_code=429)
    u = db.by_email(email)
    if not u or not verify_password(str(d.get("password", ""))[:256], u["pw_hash"]):
        _fails[ip].append(time.time())
        _fails["acct:" + email].append(time.time())
        return JSONResponse({"error": "bad_credentials"}, status_code=401)
    request.session.clear()
    request.session["uid"] = u["id"]
    return _user_json(u)


@app.post("/api/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
async def me(request: Request):
    u = current_user(request)
    return {"user": _user_json(u) if u else None, "private": settings.site_private,
            "registration": settings.registration_open}


# ---------- market data ----------
def _payload(sym: str, user):
    if can_see_live(user) or settings.free_delay_min <= 0:
        return market.snapshot(sym)
    return market.delayed(sym, settings.free_delay_min) or {"waiting": True, "delayMin": settings.free_delay_min}


@app.get("/api/status")
async def status(request: Request):
    user = current_user(request)
    access = not settings.site_private or bool(user and user["is_admin"])
    if not access:
        return {"access": False}
    admin = bool(user and user["is_admin"])
    return {"access": True, "connected": market.connected, "status": market.status if admin else
            ("live" if market.connected else "offline"), "mode": source.current, "source": SOURCES.get(source.current),
            "symbols": list(market.u), "updated": {s: u.updated for s, u in market.u.items()}}


@app.get("/api/state")
async def state(request: Request, sym: str = "SPX"):
    sym = sym.upper()
    if sym not in market.u:
        return JSONResponse({"error": "unknown_symbol", "symbols": list(market.u)}, status_code=404)
    return _payload(sym, current_user(request))


@app.get("/api/news")
async def news_view(request: Request):
    return news.to_json()


@app.get("/api/levels")
async def levels(request: Request, sym: str = "SPX"):
    snap = _payload(sym.upper(), current_user(request))
    if not snap or snap.get("waiting") or not snap.get("bars"):
        return JSONResponse({"error": "no_data"}, status_code=503)
    S = snap["bars"][-1]["c"]
    return gex.levels(snap["oi"], S, snap["tYears"], snap["C"]["big"])


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    user = current_user(websocket)
    if settings.site_private and not (user and user["is_admin"]):
        await websocket.close(code=4403)
        return
    await websocket.accept()
    sym = "SPX"

    async def reader():
        nonlocal sym
        while True:
            msg = await websocket.receive_json()
            if str(msg.get("sym", "")).upper() in market.u:
                sym = msg["sym"].upper()

    rt = asyncio.create_task(reader())
    try:
        while True:
            snap = _payload(sym, user)
            if snap:
                await websocket.send_json(snap)
            await asyncio.sleep(1)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        rt.cancel()


def _shield():
    a = app.middleware_stack
    while a is not None and not isinstance(a, Shield):
        a = getattr(a, "app", None)
    return a


@app.get("/api/admin/security")
async def security_view(request: Request):
    u = current_user(request)
    if not (u and u["is_admin"]):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    sh = _shield()
    now = time.time()
    return {"warnings": config_warnings(), "events": list(sh.events)[:100] if sh else [],
            "banned": {ip: int(t - now) for ip, t in (sh.banned.items() if sh else []) if t > now}}


@app.get("/api/admin/source")
async def source_view(request: Request):
    u = current_user(request)
    if not (u and u["is_admin"]):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return {"current": source.current, "connected": market.connected, "status": market.status,
            "options": [{"id": k, "label": v, "configured": source_configured(k)} for k, v in SOURCES.items()]}


@app.post("/api/admin/source")
async def source_switch(request: Request):
    u = current_user(request)
    if not (u and u["is_admin"]):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    d = await request.json()
    src = str(d.get("source", "")).lower()
    if src not in SOURCES:
        return JSONResponse({"error": "unknown_source"}, status_code=400)
    if not source_configured(src):
        return JSONResponse({"error": "not_configured"}, status_code=409)
    db.set_setting("data_source", src)
    await source.start(src)
    log.info("data source switched to %s by %s", src, u["email"])
    return {"ok": True, "current": src}


@app.get("/healthz")
async def healthz():
    return {"ok": True, "feed": "live" if market.connected else "offline"}


# ---------- website ----------
@app.get("/")
async def root():
    return FileResponse(SITE / "index.html")


@app.get("/{path:path}")
async def files(path: str):
    target = (SITE / path).resolve()
    if SITE not in target.parents or not target.is_file() or target.suffix not in {".html", ".css", ".js", ".png", ".svg", ".ico", ".webp"}:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return FileResponse(target)
