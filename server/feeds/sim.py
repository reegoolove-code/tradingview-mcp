"""Simulated feed for development and demos (no broker needed)."""
import asyncio
import math
import random
import time
from datetime import timedelta

from .. import gex
from ..config import Underlying
from ..state import Market, UState, ny_now, minute_index

P0 = {"SPX": 6874.35, "NDX": 24810.4, "SPY": 686.1}
VOL = {"SPX": 0.75, "NDX": 3.1, "SPY": 0.075}
MACRO0 = {"VIX": (15.8, 16.4), "SPY": (686.1, 683.9), "NDX": (24810.4, 24706.9), "RUT": (2512.7, 2517.2), "DXY": (98.62, 98.73),
          "GOLD": (4385.2, 4370.1), "WTI": (61.84, 62.3), "US10Y": (4.08, 4.06)}


def _chain(u: Underlying, center: float, rng: random.Random, vix: float):
    c0 = round(center / u.big) * u.big
    out = {}
    k = c0 - u.big * 8
    while k <= c0 + u.big * 8:
        rb = 3 if k % u.big == 0 else 1.6 if k % (u.big / 2) == 0 else 1
        c = rb * (400 + rng.random() * 500) * (1 + 2.6 * math.exp(-(((k - (c0 + u.big * 1.5)) / (u.big * 1.6)) ** 2)))
        p = rb * (400 + rng.random() * 500) * (1 + 2.9 * math.exp(-(((k - (c0 - u.big * 1.5)) / (u.big * 1.8)) ** 2)))
        base = vix / 100
        iv = min(base * 2.6, max(base * 0.6, base * (1 + 3.2 * (center - k) / center)))
        T = 3 / 365
        mc, mp = gex.bs_price(center, k, T, iv, True), gex.bs_price(center, k, T, iv, False)
        near = math.exp(-(((k - center) / (u.big * 1.2)) ** 2))
        out[k] = {"K": k, "c": round(c), "p": round(p), "ivc": iv, "ivp": iv,
                  "vc": round(c * (0.2 + 1.2 * near) * rng.random()), "vp": round(p * (0.2 + 1.2 * near) * rng.random()),
                  "mc": round(mc, 2), "mp": round(mp, 2)}
        k += u.step
    return out


async def run(market: Market, unds: tuple, macro_syms: tuple, **_):
    rng = random.Random(ny_now().strftime("%Y%m%d"))
    for s, (v, pv) in MACRO0.items():
        if s in macro_syms or s == "VIX":
            market.macro[s] = {"s": s, "v": v, "pv": pv}
    now = ny_now()
    for u in unds:
        st = UState(u.sym, u.step, u.big, u.name)
        p = P0[u.sym]
        st.prev = p - rng.gauss(0, 1) * VOL[u.sym] * 6
        st.expiry = now.strftime("%Y%m%d")
        n = max(30, min(390, minute_index(now) + 1))
        start = now.replace(hour=9, minute=30, second=0, microsecond=0)
        for i in range(n):
            for _ in range(4):
                p += rng.gauss(0, VOL[u.sym]) + (P0[u.sym] * 1.005 - p) * 0.0012
                st.on_price(p, start + timedelta(minutes=i, seconds=_ * 10), vol=rng.uniform(200, 450))
        st.chain = _chain(u, P0[u.sym], rng, market.macro["VIX"]["v"])
        market.u[u.sym] = st
    market.connected, market.status = True, "simulated"
    while True:
        await asyncio.sleep(1)
        now = ny_now()
        is_open = now.weekday() < 5 and 0 <= minute_index(now) < 390
        if not is_open:
            market.record_history()
            continue                          # market closed: everything holds at the last close
        for st in market.u.values():
            vol = VOL[st.sym]
            p = st.last() + random.gauss(0, vol * 0.5)
            if is_open:
                st.on_price(p, now, vol=random.uniform(50, 150))
            else:
                continue                      # market closed: hold the last close, no trades
            if random.random() < 0.35:
                st.trades.appendleft(_trade(st, p))
        for m in market.macro.values():
            m["v"] *= 1 + random.gauss(0, 0.00012)
        market.record_history()


def _trade(st: UState, S: float) -> dict:
    call = random.random() < 0.52
    K = round(S / st.step) * st.step + round(random.gauss(0, st.big * 1.2) / st.step) * st.step
    buy = random.random() < 0.55
    size = round((50 + random.random() ** 3 * 2400) / 10) * 10
    prem = max(0.05, max(0, S - K if call else K - S) + S * 0.15 * math.sqrt(1 / 365) * 0.4)
    return {"time": time.time() * 1000, "call": call, "K": K, "itm": (K < S) if call else (K > S), "buy": buy,
            "size": size, "prem": round(prem, 2), "notional": prem * size * 100, "exp": "0DTE",
            "bull": (call and buy) or (not call and not buy)}
