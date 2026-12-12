"""In-memory market state shared by the feed and the web app.

The JSON shape matches what website/assets/market.js expects, so the browser keeps
doing the gamma maths on real inputs (open interest and implied vol per strike)."""
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def ny_now() -> datetime:
    return datetime.now(NY)


def minute_index(ts: datetime) -> int:
    """Minutes since 09:30 New York."""
    t = ts.astimezone(NY)
    return (t.hour * 60 + t.minute) - (9 * 60 + 30)


def years_to_expiry(expiry: str, now: datetime | None = None) -> float:
    """Years until 16:00 New York on expiry (YYYYMMDD); floored at 5 minutes."""
    now = now or ny_now()
    exp = datetime.strptime(expiry, "%Y%m%d").replace(tzinfo=NY)
    exp = datetime.combine(exp.date(), dtime(16, 0), NY)
    secs = max(300.0, (exp - now).total_seconds())
    return secs / (365 * 24 * 3600)


@dataclass
class Bar:
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float = 0.0


@dataclass
class UState:
    sym: str
    step: float
    big: float
    name: str
    prev: float = 0.0
    bars: list = field(default_factory=list)
    chain: dict = field(default_factory=dict)      # K -> {"K","c","p","ivc","ivp"}
    trades: deque = field(default_factory=lambda: deque(maxlen=200))
    expiry: str = ""
    updated: float = 0.0
    history: deque = field(default_factory=lambda: deque(maxlen=400))  # (ts, json) every 5 s

    def last(self) -> float:
        return self.bars[-1].c if self.bars else self.prev

    def on_price(self, price: float, ts: datetime | None = None, vol: float = 0.0):
        """Fold a price (and volume delta) into the 1-minute bar series."""
        if not price or price <= 0:
            return
        ts = ts or ny_now()
        t = minute_index(ts)
        if t < 0 or t >= 390:          # keep regular session bars only
            self.updated = time.time()
            return
        if self.bars and self.bars[-1].t == t:
            b = self.bars[-1]
            b.c = price
            b.h = max(b.h, price)
            b.l = min(b.l, price)
            b.v += vol
        else:
            o = self.bars[-1].c if self.bars else price
            self.bars.append(Bar(t, o, max(o, price), min(o, price), price, vol))
        self.updated = time.time()

    def to_json(self, macro, vix, vix_prev) -> dict:
        chain = sorted(self.chain.values(), key=lambda o: o["K"])
        return {
            "sym": self.sym, "C": {"step": self.step, "big": self.big, "name": self.name, "vol": 0},
            "prev": self.prev, "bars": [b.__dict__ for b in self.bars],
            "oi": [{"K": o["K"], "c": o.get("c") or 0, "p": o.get("p") or 0,
                    "ivc": o.get("ivc") or 0, "ivp": o.get("ivp") or 0,
                    "vc": o.get("vc") or 0, "vp": o.get("vp") or 0,
                    "mc": o.get("mc") or 0, "mp": o.get("mp") or 0} for o in chain],
            "expiry": self.expiry, "tYears": years_to_expiry(self.expiry) if self.expiry else 1 / 365,
            "vix": vix, "vixPrev": vix_prev, "macro": macro, "trades": list(self.trades)[:60],
            "asof": self.updated, "delayed": False,
        }


class Market:
    def __init__(self):
        self.u: dict[str, UState] = {}
        self.macro: dict[str, dict] = {}   # sym -> {"s","v","pv"}
        self.connected = False
        self.status = "starting"

    def snapshot(self, sym: str) -> dict | None:
        st = self.u.get(sym)
        if not st:
            return None
        vix = self.macro.get("VIX", {})
        macro = [m for m in self.macro.values() if m.get("v")]
        return st.to_json(macro, vix.get("v") or 0, vix.get("pv") or 0)

    def record_history(self):
        now = time.time()
        for sym, st in self.u.items():
            if not st.history or now - st.history[-1][0] >= 5:
                snap = self.snapshot(sym)
                if snap:
                    st.history.append((now, snap))

    def delayed(self, sym: str, minutes: int) -> dict | None:
        st = self.u.get(sym)
        if not st or not st.history:
            return None
        cutoff = time.time() - minutes * 60
        best = None
        for ts, snap in st.history:
            if ts <= cutoff:
                best = snap
            else:
                break
        if best is None:          # not enough history yet: never leak real-time data
            return None
        return {**best, "delayed": True, "delayMin": minutes}


market = Market()
