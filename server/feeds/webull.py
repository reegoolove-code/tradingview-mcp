"""Webull feed (official Webull OpenAPI, package `webull-openapi-python-sdk`).

What it does, every WEBULL_POLL_SEC seconds (2 by default):
  * reads snapshots for the nearest-expiry option chain (SPXW for SPX, NDXP for NDX)
    inside +/- STRIKE_RANGE_PCT of spot, 20 contracts per request (Webull's limit),
  * takes open interest and implied volatility from the snapshot when Webull supplies them;
    when IV is missing it is solved from the option mid price (Black-76 on the forward),
  * prices the index from put-call parity (F = K + C - P near the money), because the
    Webull OpenAPI has no index quotes; SPY and other ETFs use their own snapshot,
  * builds 1-minute bars, uses SPY volume for the volume profile, and detects large prints
    from volume jumps between snapshots.

Needs on the server: WEBULL_APP_KEY and WEBULL_APP_SECRET from the Webull OpenAPI
developer portal (an approved application), WEBULL_REGION (us), and a Webull account with
US options market data. Keys stay in server/.env; they are never sent to the browser.
On first use Webull may ask for 2FA; the token is stored in WEBULL_TOKEN_DIR.

The Webull SDK pins versions that clash with ib_async (protobuf), so it lives in its own
virtual environment (WEBULL_PYTHON, default server/.venv-webull/bin/python). The web server
starts this module there as a worker process (`python -m server.feeds.webull`), and the worker
prints one JSON line of market state per poll, which the server folds into its own state.

If Webull does not supply open interest, the feed weights each strike by today's volume
instead and says so in the status line, because GEX without open interest is an estimate.
"""
import asyncio
import json
import logging
import math
import os
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from .. import gex
from ..config import Underlying
from ..state import Market, UState, Bar, ny_now, minute_index, years_to_expiry

log = logging.getLogger("nabd.webull")
BATCH = 20
MAX_CONTRACTS = 90
# rough index / ETF ratios, only used to choose the first strike window before parity takes over
PROXY_RATIO = {"SPX": ("SPY", 10.0), "NDX": ("QQQ", 41.0)}


# ---------- tolerant field access (Webull response fields are read by several names) ----------
def _f(d, *names):
    for n in names:
        v = d.get(n) if isinstance(d, dict) else None
        if isinstance(v, list):
            v = v[0] if v else None
        if isinstance(v, dict):
            v = v.get("price")
        if v not in (None, "", "-", "--"):
            try:
                x = float(v)
            except (TypeError, ValueError):
                continue
            if not math.isnan(x):
                return x
    return None


def _items(payload):
    """The list inside a Webull response, whatever it is wrapped in."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("data", "list", "items", "contracts", "result", "snapshots"):
            v = payload.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                inner = _items(v)
                if inner:
                    return inner
    return []


def _next_key(payload):
    if isinstance(payload, dict):
        for k in ("pagination_key", "next_pagination_key", "next_page_token"):
            if payload.get(k):
                return payload[k]
        if isinstance(payload.get("data"), dict):
            return _next_key(payload["data"])
    return None


def _mid(q):
    bid, ask = _f(q, "bid", "bid_price", "bidPrice", "bids"), _f(q, "ask", "ask_price", "askPrice", "asks")
    if bid and ask and ask >= bid > 0:
        return (bid + ask) / 2
    return _f(q, "price", "last_price", "lastPrice", "last", "close")


def _iv(q):
    v = _f(q, "implied_volatility", "impliedVolatility", "iv", "imp_vol")
    if v and v > 3:            # some responses give percent
        v /= 100
    return v if v and 0.005 < v < 5 else None


class WebullAPI:
    """Thin wrapper over the official SDK, so the feed can be tested with a fake."""

    def __init__(self, app_key, app_secret, region, endpoint=None, token_dir=None):
        from webull.core.client import ApiClient
        from webull.data.data_client import DataClient
        api = ApiClient(app_key, app_secret, region)
        if endpoint:
            api.add_endpoint(region, endpoint)
        if token_dir:
            api.set_token_dir(token_dir)
        self.dc = DataClient(api)

    @staticmethod
    def _json(res):
        if getattr(res, "status_code", 200) != 200:
            raise RuntimeError(f"Webull API returned HTTP {res.status_code}")
        return res.json()

    def contracts(self, underlying, root, expiry, lo, hi):
        out, key = [], None
        for _ in range(10):
            res = self.dc.instrument.list_option_contracts(
                underlying_symbols=underlying, root_symbol=root, start_date=expiry,
                strike_price_gte=str(lo), strike_price_lte=str(hi), pagination_key=key)
            j = self._json(res)
            out += _items(j)
            key = _next_key(j)
            if not key:
                break
        return out

    def option_snapshots(self, symbols):
        return _items(self._json(self.dc.option_market_data.get_option_snapshot(",".join(symbols), "US_OPTION")))

    def stock_snapshot(self, sym):
        for cat in ("US_ETF", "US_STOCK"):
            rows = _items(self._json(self.dc.market_data.get_snapshot(sym, cat)))
            if rows:
                return rows[0]
        return {}

    def economic_calendar(self, region, start, end):
        out, key = [], None
        for _ in range(20):
            j = self._json(self.dc.fundamentals.get_economic_calendars(region=region, start_date=start, end_date=end,
                                                                         pagination_key=key))
            out += _items(j)
            key = _next_key(j)
            if not key:
                break
        return out

    def news_search(self, keyword):
        return _items(self._json(self.dc.news.get_news_search(keyword)))

    def stock_bars(self, sym, count=390):
        for cat in ("US_ETF", "US_STOCK"):
            rows = _items(self._json(self.dc.market_data.get_batch_history_bar(sym, cat, "M1", str(count))))
            if rows and isinstance(rows[0], dict) and isinstance(rows[0].get("result"), list):
                rows = rows[0]["result"]
            if rows:
                return rows
        return []


def _contract_row(c):
    sym = c.get("symbol") or c.get("option_symbol")
    K = _f(c, "strike_price", "strikePrice", "strike")
    t = str(c.get("option_type") or c.get("type") or c.get("right") or "").upper()
    right = "C" if t.startswith("C") else "P" if t.startswith("P") else None
    return (sym, K, right) if sym and K and right else None


def _bar_time(b):
    v = b.get("time") or b.get("timestamp") or b.get("t")
    try:
        v = float(v)
        return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, ny_now().tzinfo)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(ny_now().tzinfo)
        except ValueError:
            return None


class Feed:
    def __init__(self, market: Market, api, unds, strike_range_pct, volume_proxy, large_trade_min):
        self.m, self.api, self.unds = market, api, unds
        self.pct, self.proxy_sym, self.min_notional = strike_range_pct, volume_proxy, large_trade_min
        self.und = {}           # sym -> {"u", "expiry", "opts": {symbol: [K, right, last_vol]}}
        self.proxy_vol = None
        self.oi_missing = False

    async def call(self, fn, *a):
        return await asyncio.to_thread(fn, *a)

    async def ref_price(self, u: Underlying):
        if u.sec_type != "IND":
            return _f(await self.call(self.api.stock_snapshot, u.sym), "price", "last_price", "close")
        etf, ratio = PROXY_RATIO.get(u.sym, (self.proxy_sym, 10.0))
        p = _f(await self.call(self.api.stock_snapshot, etf), "price", "last_price", "close")
        return p * ratio if p else None

    async def setup_underlying(self, u: Underlying):
        ref = await self.ref_price(u)
        if not ref:
            raise RuntimeError(f"Webull: no reference price for {u.sym}")
        rows, expiry = [], None
        now = ny_now()
        day = now.date()
        for i in range(8):                                 # nearest listed expiry still trading
            d = day + timedelta(days=i)
            if d.weekday() >= 5 or (i == 0 and minute_index(now) >= 390):
                continue
            wide = self.pct * 3                            # wide first, narrowed after parity
            rows = await self.call(self.api.contracts, u.sym, u.trading_class, d.isoformat(),
                                   round(ref * (1 - wide / 100)), round(ref * (1 + wide / 100)))
            if rows:
                expiry = d.strftime("%Y%m%d")
                break
        if not rows:
            raise RuntimeError(f"Webull: no {u.trading_class} option contracts for {u.sym}")
        opts = {r[0]: [r[1], r[2], None] for r in map(_contract_row, rows) if r}
        st = self.m.u.get(u.sym) or UState(u.sym, u.step, u.big, u.name)
        self.m.u[u.sym] = st
        st.expiry, st.chain = expiry, {}
        snaps = await self.snapshots(list(opts))
        spot = self.spot_from(u, opts, snaps) if u.sec_type == "IND" else ref
        spot = spot or ref
        lo, hi = spot * (1 - self.pct / 100), spot * (1 + self.pct / 100)
        strikes = sorted({v[0] for v in opts.values() if lo <= v[0] <= hi}, key=lambda k: abs(k - spot))
        keep = set(strikes[: MAX_CONTRACTS // 2])
        self.und[u.sym] = {"u": u, "expiry": expiry, "opts": {s: v for s, v in opts.items() if v[0] in keep}}
        await self.load_history(u, st, spot)
        log.info("%s: %d Webull option contracts on %s, spot %.2f", u.sym, len(self.und[u.sym]["opts"]), expiry, spot)

    async def load_history(self, u, st, spot):
        """Today's 1-minute bars: the ETF's own bars, or for an index the proxy ETF's bars
        scaled to the parity price (the shape is the same; levels are matched to the index)."""
        etf = u.sym if u.sec_type != "IND" else PROXY_RATIO.get(u.sym, (self.proxy_sym, 10.0))[0]
        try:
            bars = await self.call(self.api.stock_bars, etf, 390)
            snap = await self.call(self.api.stock_snapshot, etf)
        except Exception as e:
            log.warning("history for %s failed: %s", u.sym, e)
            return
        last = _f(snap, "price", "last_price", "close")
        k = spot / last if (u.sec_type == "IND" and last) else 1.0
        today, out = ny_now().date(), []
        for b in bars:
            ts = _bar_time(b)
            if not ts or ts.date() != today or not 0 <= minute_index(ts) < 390:
                continue
            o, h, l, c = (_f(b, n) for n in ("open", "high", "low", "close"))
            if None in (o, h, l, c):
                continue
            out.append(Bar(minute_index(ts), o * k, h * k, l * k, c * k, _f(b, "volume") or 0))
        if out:
            st.bars = sorted(out, key=lambda b: b.t)
        pc = _f(snap, "pre_close", "preClose", "prev_close")
        if pc:
            st.prev = pc * k

    async def snapshots(self, symbols):
        out = {}
        for i in range(0, len(symbols), BATCH):
            for q in await self.call(self.api.option_snapshots, symbols[i:i + BATCH]):
                s = q.get("symbol") if isinstance(q, dict) else None
                if s:
                    out[s] = q
        return out

    @staticmethod
    def spot_from(u, opts, snaps):
        by_k = {}
        for s, (K, right, _) in opts.items():
            q = snaps.get(s)
            if q:
                by_k.setdefault(K, {})[right] = _mid(q)
        return gex.parity_spot((K, d.get("C"), d.get("P")) for K, d in by_k.items())

    async def update(self):
        now = ny_now()
        dv = 0.0
        if self.proxy_sym:
            try:
                v = _f(await self.call(self.api.stock_snapshot, self.proxy_sym), "volume")
                if v is not None:
                    dv = max(0.0, v - self.proxy_vol) if self.proxy_vol is not None else 0.0
                    self.proxy_vol = v
            except Exception as e:
                log.debug("proxy volume: %s", e)
        with_oi = total = 0
        for sym, d in self.und.items():
            u, st = d["u"], self.m.u[sym]
            snaps = await self.snapshots(list(d["opts"]))
            if u.sec_type == "IND":
                S = self.spot_from(u, d["opts"], snaps)
            else:
                S = _f(await self.call(self.api.stock_snapshot, sym), "price", "last_price", "close")
            if not S:
                continue
            st.on_price(S, now, vol=dv)
            T = years_to_expiry(d["expiry"], now)
            for s, (K, right, last_vol) in list(d["opts"].items()):
                q = snaps.get(s)
                if not q:
                    continue
                total += 1
                row = st.chain.setdefault(K, {"K": K, "c": 0, "p": 0, "ivc": 0, "ivp": 0})
                side = "c" if right == "C" else "p"
                oi = _f(q, "open_interest", "openInterest", "oi")
                vol = _f(q, "volume")
                if oi:
                    with_oi += 1
                    row[side] = oi
                elif self.oi_missing and vol:
                    row[side] = vol                    # fallback weight, flagged in the status line
                mid = _mid(q)
                if vol is not None:
                    row["v" + side] = vol
                if mid:
                    row["m" + side] = mid
                iv = _iv(q) or gex.implied_vol(mid, S, K, T, right == "C")
                if iv:
                    row["iv" + side] = iv
                if vol is not None:
                    if last_vol is not None and vol > last_vol:
                        self._print(st, d["expiry"], K, right, q, vol - last_vol, S)
                    d["opts"][s][2] = vol
        if total:
            missing = with_oi == 0
            if missing != self.oi_missing:
                self.oi_missing = missing
                self.m.status = ("live (Webull) - open interest not supplied, strikes weighted by today's volume"
                                 if missing else "live (Webull)")
        self.m.record_history()

    def _print(self, st, expiry, K, right, q, size, S):
        px = _f(q, "price", "last_price", "last")
        if not px or px * size * 100 < self.min_notional:
            return
        bid, ask = _f(q, "bid", "bid_price", "bids"), _f(q, "ask", "ask_price", "asks")
        buy = True if ask and px >= ask else False if bid and px <= bid else bool(bid and ask and px >= (bid + ask) / 2)
        call = right == "C"
        days = (datetime.strptime(expiry, "%Y%m%d").date() - ny_now().date()).days
        st.trades.appendleft({"time": time.time() * 1000, "call": call, "K": K, "itm": (K < S) if call else (K > S),
                              "buy": buy, "size": size, "prem": px, "notional": px * size * 100,
                              "exp": "0DTE" if days <= 0 else f"{days}DTE", "bull": call == buy})

    async def loop(self, poll, on_tick=None):
        last_roll = ny_now().date()
        while True:
            t0 = time.monotonic()
            now = ny_now()
            if now.weekday() < 5 and -5 <= minute_index(now) < 395:
                await self.update()
            else:
                self.m.record_history()                 # closed: hold the last values
            if on_tick:
                on_tick()
            if now.date() != last_roll:
                last_roll = now.date()
                for d in list(self.und.values()):
                    self.m.u[d["u"].sym].bars = []
                    await self.setup_underlying(d["u"])
            await asyncio.sleep(max(0.2, poll - (time.monotonic() - t0)))


# ---------- worker process <-> web server ----------
def encode(market: Market) -> str:
    """One line of JSON with everything the web server needs."""
    return json.dumps({"connected": market.connected, "status": market.status, "u": {
        sym: {"step": st.step, "big": st.big, "name": st.name, "prev": st.prev, "expiry": st.expiry,
              "bars": [[b.t, b.o, b.h, b.l, b.c, b.v] for b in st.bars],
              "chain": list(st.chain.values()), "trades": list(st.trades)[:60]}
        for sym, st in market.u.items()}}, separators=(",", ":"))


def apply(market: Market, line: str):
    """Fold a worker line into the server's market state."""
    d = json.loads(line)
    market.connected, market.status = bool(d.get("connected")), str(d.get("status", ""))[:300]
    for sym, u in (d.get("u") or {}).items():
        st = market.u.get(sym) or UState(sym, float(u["step"]), float(u["big"]), str(u["name"]))
        st.prev, st.expiry = float(u.get("prev") or 0), str(u.get("expiry") or "")
        st.bars = [Bar(int(b[0]), *map(float, b[1:6])) for b in u.get("bars", [])]
        st.chain = {float(o["K"]): {k: float(o.get(k) or 0) for k in ("K", "c", "p", "ivc", "ivp", "vc", "vp", "mc", "mp")}
                    for o in u.get("chain", [])}
        st.trades = deque(u.get("trades", []), maxlen=200)
        st.updated = time.time()
        market.u[sym] = st
    market.record_history()


async def run_feed(market: Market, unds, app_key, app_secret, region="us", endpoint=None, token_dir=None, poll=2.0,
                   strike_range_pct=1.5, volume_proxy="SPY", large_trade_min=250000, api=None, on_tick=None, **_):
    """Runs the Webull feed in this process (the worker)."""
    while True:
        try:
            market.status = "connecting to Webull"
            on_tick and on_tick()
            client = api or await asyncio.to_thread(WebullAPI, app_key, app_secret, region, endpoint, token_dir)
            feed = Feed(market, client, unds, strike_range_pct, volume_proxy, large_trade_min)
            market.status = "loading option chains (Webull)"
            on_tick and on_tick()
            for u in unds:
                await feed.setup_underlying(u)
            market.connected, market.status = True, "live (Webull)"
            await feed.loop(poll, on_tick)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("Webull feed error")
            market.status = f"Webull error: {type(e).__name__}: {e}"[:200]
        market.connected = False
        on_tick and on_tick()
        await asyncio.sleep(10)


async def run(market: Market, unds, app_key, app_secret, python=None, **_):
    """Runs in the web server: starts the worker in the Webull environment and reads its state."""
    if not (app_key and app_secret):
        market.connected, market.status = False, "Webull not configured: set WEBULL_APP_KEY and WEBULL_APP_SECRET"
        return
    root = Path(__file__).resolve().parents[2]
    python = python or str(root / "server" / ".venv-webull" / "bin" / "python")
    if not Path(python).exists():
        market.connected, market.status = False, f"Webull environment missing: create it at {python} (see server/README.md)"
        return
    env = {k: v for k, v in os.environ.items()}
    env["UNDERLYINGS"] = ",".join(u.sym for u in unds)
    env["PYTHONPATH"] = str(root)
    while True:
        proc = await asyncio.create_subprocess_exec(python, "-m", "server.feeds.webull", cwd=str(root), env=env,
                                                    stdout=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024)
        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                try:
                    apply(market, line.decode())
                except (ValueError, KeyError, TypeError) as e:
                    log.warning("bad line from Webull worker: %s", e)
            await proc.wait()
            market.connected, market.status = False, f"Webull worker stopped (exit {proc.returncode}); restarting"
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), 5)
                except asyncio.TimeoutError:
                    proc.kill()
            raise
        await asyncio.sleep(10)


def release_due(calendar, now_ms=None, before_min=2, after_min=20) -> bool:
    """True when an event is about to come out, or came out recently without its actual number yet."""
    from ..news import norm_event
    now_ms = now_ms or time.time() * 1000
    for raw in calendar:
        e = norm_event(raw) if isinstance(raw, dict) else None
        if e and e["actual"] is None and e["forecast"] is not None and \
                -before_min * 60000 <= now_ms - e["at"] <= after_min * 60000:
            return True
    return False


async def run_news(api_factory, emit, regions=("US",), keywords=(), cal_every=300, news_every=30, hot_every=20):
    """News worker: economic calendar every 5 minutes (every 20 seconds around a release),
    headlines every 30 seconds."""
    api, last_cal, cal = None, 0.0, []
    while True:
        try:
            if api is None:
                api = await asyncio.to_thread(api_factory)
                emit({"status": "live (Webull news)"})
            every = hot_every if release_due(cal) else cal_every
            if time.monotonic() - last_cal >= every:
                day = ny_now().date()
                start, end = (day - timedelta(days=day.weekday())).isoformat(), (day + timedelta(days=13 - day.weekday())).isoformat()
                cal = []
                for r in regions:
                    for e in await asyncio.to_thread(api.economic_calendar, r, start, end):
                        if isinstance(e, dict):
                            e.setdefault("region", r)
                            cal.append(e)
                emit({"calendar": cal})
                last_cal = time.monotonic()
            heads = []
            for k in keywords:
                heads += await asyncio.to_thread(api.news_search, k)
            if heads:
                emit({"headlines": heads})
        except Exception as e:
            log.exception("Webull news error")
            emit({"status": f"Webull news error: {type(e).__name__}: {e}"[:200]})
            api = None
            await asyncio.sleep(30)
        await asyncio.sleep(min(news_every, hot_every) if release_due(cal) else news_every)


def _news_worker():
    from ..config import settings
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s webull-news %(levelname)s %(message)s")
    out = os.fdopen(os.dup(sys.stdout.fileno()), "w")
    sys.stdout = sys.stderr

    def emit(d):
        out.write(json.dumps(d, separators=(",", ":"), default=str) + "\n")
        out.flush()

    asyncio.run(run_news(lambda: WebullAPI(settings.webull_app_key, settings.webull_app_secret, settings.webull_region,
                                           settings.webull_endpoint or None, settings.webull_token_dir),
                         emit, regions=settings.news_regions, keywords=settings.news_keywords))


def _worker():
    from ..config import settings
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s webull-worker %(levelname)s %(message)s")
    market = Market()
    out = os.fdopen(os.dup(sys.stdout.fileno()), "w")   # the protocol channel
    sys.stdout = sys.stderr                             # anything else printed goes to the log, not the pipe

    def emit():
        out.write(encode(market) + "\n")
        out.flush()

    asyncio.run(run_feed(market, settings.underlyings, settings.webull_app_key, settings.webull_app_secret,
                         region=settings.webull_region, endpoint=settings.webull_endpoint or None,
                         token_dir=settings.webull_token_dir, poll=settings.webull_poll_sec,
                         strike_range_pct=settings.strike_range_pct, volume_proxy=settings.volume_proxy,
                         large_trade_min=settings.large_trade_min, on_tick=emit))


if __name__ == "__main__":
    _news_worker() if sys.argv[1:2] == ["news"] else _worker()
