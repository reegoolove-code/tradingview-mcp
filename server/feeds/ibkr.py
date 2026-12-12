"""Interactive Brokers feed (via IB Gateway or TWS, using ib_async).

What it streams, about once a second:
  * the underlying price (SPX index by default) folded into 1-minute bars,
  * volume from a proxy (SPY by default; the SPX index itself has no volume),
  * for the nearest expiry (0DTE on trading days): open interest and implied
    volatility for every call and put inside +/- STRIKE_RANGE_PCT of spot,
  * large option prints, detected from volume jumps on each contract,
  * macro quotes (VIX, NDX, RUT ...).

Market-data subscriptions needed on the IBKR account: US options (OPRA) and the
index data for each underlying (Cboe for SPX and VIX). Without them IB returns
delayed or no data and the status endpoint will say so.
"""
import asyncio
import logging
import math
import time
from datetime import datetime

from ib_async import IB, ContFuture, Future, Index, Option, Stock

from ..config import Underlying
from ..news import news
from ..state import Market, UState, Bar, ny_now, minute_index

log = logging.getLogger("nabd.ibkr")
MAX_OPTION_LINES = 90           # IB's default limit is 100 simultaneous market-data lines
MACRO_CONTRACTS = {
    "VIX": lambda: Index("VIX", "CBOE"),
    "NDX": lambda: Index("NDX", "NASDAQ"),
    "RUT": lambda: Index("RUT", "RUSSELL"),
    "SPX": lambda: Index("SPX", "CBOE"),
    "SPY": lambda: Stock("SPY", "SMART", "USD"),
    "WTI": lambda: ContFuture("CL", "NYMEX"),
    "GOLD": lambda: ContFuture("GC", "COMEX"),
}


def _num(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def _price(t):
    for v in (t.last, t.marketPrice(), t.close):
        v = _num(v)
        if v and v > 0:
            return v
    return None


PROVIDERS = {"BRFG": "Briefing.com", "BRFUPDN": "Briefing.com", "DJNL": "Dow Jones", "DJ-N": "Dow Jones",
             "DJ-RT": "Dow Jones", "BZ": "Benzinga", "FLY": "The Fly"}


def _clean_headline(h: str) -> str:
    """IB headlines can start with a metadata block like {A:800015:L:en:K:0.97:C:0.97}."""
    h = h or ""
    if h.startswith("{") and "}" in h:
        h = h.split("}", 1)[1]
    return h.strip()


def _underlying_contract(u: Underlying):
    return Index(u.sym, u.exchange) if u.sec_type == "IND" else Stock(u.sym, "SMART", "USD")


class Feed:
    def __init__(self, market: Market, unds, macro_syms, strike_range_pct, volume_proxy, large_trade_min):
        self.m, self.unds, self.macro_syms = market, unds, macro_syms
        self.pct, self.proxy_sym, self.min_notional = strike_range_pct, volume_proxy, large_trade_min
        self.ib = IB()
        self.und = {}       # sym -> dict(contract, ticker, opts={conId: (K, right, ticker, lastVol)})
        self.proxy = None
        self.proxy_vol = None
        self.macro = {}
        self.news_codes = ""

    async def setup(self):
        ib = self.ib
        ib.reqMarketDataType(1)                        # 1 = real-time
        if self.proxy_sym:
            pc = Stock(self.proxy_sym, "SMART", "USD")
            await ib.qualifyContractsAsync(pc)
            self.proxy = ib.reqMktData(pc, "", False, False)
        for s in set(self.macro_syms) | {"VIX"}:
            if s in MACRO_CONTRACTS:
                c = MACRO_CONTRACTS[s]()
                try:
                    if not await ib.qualifyContractsAsync(c):
                        continue
                    if isinstance(c, ContFuture):     # quotes need the actual front-month contract
                        c = Future(conId=c.conId, exchange=c.exchange)
                        await ib.qualifyContractsAsync(c)
                    self.macro[s] = ib.reqMktData(c, "", False, False)
                except Exception as e:
                    log.warning("macro %s unavailable: %s", s, e)
        for u in self.unds:
            await self.setup_underlying(u)
        try:                                           # news providers on this IBKR account
            provs = await ib.reqNewsProvidersAsync()
            self.news_codes = "+".join(p.code for p in provs or [])
            log.info("IB news providers: %s", self.news_codes or "none")
        except Exception as e:
            log.warning("IB news providers unavailable: %s", e)

    async def poll_news(self):
        """Latest headlines about the volume proxy (SPY) from the account's news providers."""
        if not (self.news_codes and self.proxy is not None):
            return
        try:
            items = await self.ib.reqHistoricalNewsAsync(self.proxy.contract.conId, self.news_codes, "", "", 30)
        except Exception as e:
            log.debug("IB news: %s", e)
            return
        news.add_headlines([{"id": f"ib-{n.providerCode}-{n.articleId}", "title": _clean_headline(n.headline),
                             "source": PROVIDERS.get(n.providerCode, n.providerCode),
                             "time": n.time.timestamp() if hasattr(n.time, "timestamp") else str(n.time)}
                            for n in items or []], "Interactive Brokers")

    async def setup_underlying(self, u: Underlying):
        ib = self.ib
        c = _underlying_contract(u)
        await ib.qualifyContractsAsync(c)
        tk = ib.reqMktData(c, "", False, False)
        st = self.m.u.get(u.sym) or UState(u.sym, u.step, u.big, u.name)
        self.m.u[u.sym] = st
        # today's 1-minute history so the chart, VWAP and profile start complete
        try:
            bars = await ib.reqHistoricalDataAsync(c, "", "1 D", "1 min", "TRADES", True)
            vols = {}
            if self.proxy is not None:
                pb = await ib.reqHistoricalDataAsync(self.proxy.contract, "", "1 D", "1 min", "TRADES", True)
                vols = {minute_index(b.date): b.volume for b in pb}
            today = ny_now().date()
            st.bars = [Bar(minute_index(b.date), b.open, b.high, b.low, b.close, vols.get(minute_index(b.date), 0))
                       for b in bars if b.date.date() == today and 0 <= minute_index(b.date) < 390]
            daily = await ib.reqHistoricalDataAsync(c, "", "5 D", "1 day", "TRADES", True)
            prior = [d for d in daily if d.date < today]
            if prior:
                st.prev = prior[-1].close
        except Exception as e:                       # history is optional; live ticks still flow
            log.warning("history for %s failed: %s", u.sym, e)
        await asyncio.sleep(2)
        spot = _price(tk) or st.last()
        if not spot:
            raise RuntimeError(f"no price for {u.sym}: check market-data subscriptions")
        # option chain for the nearest expiry
        chains = await ib.reqSecDefOptParamsAsync(c.symbol, "", c.secType, c.conId)
        chain = next((ch for ch in chains if ch.tradingClass == u.trading_class and ch.exchange == "SMART"), None) \
            or next((ch for ch in chains if ch.tradingClass == u.trading_class), None)
        if not chain:
            raise RuntimeError(f"no {u.trading_class} option chain for {u.sym}")
        today = ny_now().strftime("%Y%m%d")
        expiry = min(e for e in chain.expirations if e >= today)
        lo, hi = spot * (1 - self.pct / 100), spot * (1 + self.pct / 100)
        strikes = sorted((k for k in chain.strikes if lo <= k <= hi), key=lambda k: abs(k - spot))
        strikes = sorted(strikes[: MAX_OPTION_LINES // 2])
        opts = [Option(u.sym, expiry, k, r, "SMART", tradingClass=u.trading_class) for k in strikes for r in "CP"]
        ok = []
        for i in range(0, len(opts), 50):
            ok += [o for o in await ib.qualifyContractsAsync(*opts[i:i + 50]) if o and o.conId]
        old = self.und.get(u.sym)
        if old:
            for _, _, t, _ in old["opts"].values():
                ib.cancelMktData(t.contract)
        st.expiry, st.chain = expiry, {}
        self.und[u.sym] = {"u": u, "contract": c, "ticker": tk, "expiry": expiry, "opts": {
            o.conId: (o.strike, o.right, ib.reqMktData(o, "100,101,106", False, False), None) for o in ok}}
        log.info("%s: %d option contracts on %s, spot %.2f", u.sym, len(ok), expiry, spot)

    def update(self):
        now = ny_now()
        dv = 0.0
        if self.proxy is not None:
            v = _num(self.proxy.volume)
            if v is not None:
                dv = max(0.0, v - self.proxy_vol) if self.proxy_vol is not None else 0.0
                self.proxy_vol = v
        for s, t in self.macro.items():
            p = _price(t)
            if p:
                self.m.macro[s] = {"s": s, "v": p, "pv": _num(t.close) or p}
        for sym, d in self.und.items():
            st: UState = self.m.u[sym]
            S = _price(d["ticker"])
            if not S:
                continue
            if not st.prev and _num(d["ticker"].close):
                st.prev = d["ticker"].close
            st.on_price(S, now, vol=dv)
            for cid, (K, right, t, last_vol) in list(d["opts"].items()):
                row = st.chain.setdefault(K, {"K": K, "c": 0, "p": 0, "ivc": 0, "ivp": 0})
                oi = _num(t.callOpenInterest) if right == "C" else _num(t.putOpenInterest)
                oi = oi or _num(getattr(t, "openInterest", None))
                g = t.modelGreeks
                iv = _num(g.impliedVol) if g else None
                iv = iv or _num(getattr(t, "impliedVolatility", None))
                if oi is not None:
                    row["c" if right == "C" else "p"] = oi
                if iv:
                    row["ivc" if right == "C" else "ivp"] = iv
                vol = _num(t.volume)
                side = "c" if right == "C" else "p"
                if vol is not None:
                    row["v" + side] = vol
                bid, ask = _num(t.bid), _num(t.ask)
                mid = (bid + ask) / 2 if bid and ask and ask >= bid > 0 else _price(t)
                if mid:
                    row["m" + side] = mid
                if vol is not None:
                    if last_vol is not None and vol > last_vol:
                        self._print(st, d["expiry"], K, right, t, vol - last_vol, S)
                    d["opts"][cid] = (K, right, t, vol)
        self.m.record_history()

    def _print(self, st, expiry, K, right, t, size, S):
        px = _num(t.last)
        if not px:
            return
        notional = px * size * 100
        if notional < self.min_notional:
            return
        bid, ask = _num(t.bid), _num(t.ask)
        if ask and px >= ask:
            buy = True
        elif bid and px <= bid:
            buy = False
        else:
            buy = bool(bid and ask and px >= (bid + ask) / 2)
        call = right == "C"
        days = (datetime.strptime(expiry, "%Y%m%d").date() - ny_now().date()).days
        st.trades.appendleft({"time": time.time() * 1000, "call": call, "K": K, "itm": (K < S) if call else (K > S),
                              "buy": buy, "size": size, "prem": px, "notional": notional,
                              "exp": "0DTE" if days <= 0 else f"{days}DTE", "bull": call == buy})

    async def loop(self):
        last_roll = ny_now().date()
        last_news = 0.0
        while self.ib.isConnected():
            await asyncio.sleep(1)
            if time.monotonic() - last_news >= 30:
                last_news = time.monotonic()
                await self.poll_news()
            try:
                self.update()
            except Exception:
                log.exception("update failed")
            today = ny_now().date()
            if today != last_roll:                 # new day: move to the new nearest expiry
                last_roll = today
                for d in list(self.und.values()):
                    self.m.u[d["u"].sym].bars = []
                    await self.setup_underlying(d["u"])


async def run(market: Market, unds, macro_syms, host, port, client_id, strike_range_pct=1.5,
              volume_proxy="SPY", large_trade_min=250000, **_):
    while True:
        feed = Feed(market, unds, macro_syms, strike_range_pct, volume_proxy, large_trade_min)
        try:
            market.status = f"connecting to IB at {host}:{port}"
            await feed.ib.connectAsync(host, port, clientId=client_id, timeout=20)
            market.status = "loading option chains"
            await feed.setup()
            market.connected, market.status = True, "live (Interactive Brokers)"
            await feed.loop()
        except asyncio.CancelledError:          # source switched off: free the IB client id
            market.connected = False
            feed.ib.disconnect()
            raise
        except Exception as e:
            log.exception("IB feed error")
            market.status = f"IB error: {e}"
        market.connected = False
        try:
            feed.ib.disconnect()
        except Exception as e:
            log.debug("disconnect: %s", e)
        await asyncio.sleep(10)
