"""Dealer gamma exposure maths (mirrors website/assets/market.js)."""
import math


def bs_gamma(S: float, K: float, T: float, iv: float) -> float:
    if S <= 0 or K <= 0 or T <= 0 or iv <= 0:
        return 0.0
    st = iv * math.sqrt(T)
    d1 = (math.log(S / K) + 0.5 * iv * iv * T) / st
    return math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (S * st)


def by_strike(chain, S, T):
    """chain: iterable of dicts {K, c, p, ivc, ivp}. Returns [{K, c, p, net}] in $ per 1% move.
    Convention: dealers long calls (+) and short puts (-)."""
    out = []
    for o in chain:
        gc = bs_gamma(S, o["K"], T, o.get("ivc") or 0) * (o.get("c") or 0) * 100 * S * S * 0.01
        gp = bs_gamma(S, o["K"], T, o.get("ivp") or 0) * (o.get("p") or 0) * 100 * S * S * 0.01
        out.append({"K": o["K"], "c": gc, "p": -gp, "net": gc - gp})
    return out


def total(chain, S, T):
    return sum(r["net"] for r in by_strike(chain, S, T))


def flip(chain, S, T, span, n=120):
    """Price nearest to S where total GEX changes sign, or None."""
    pts = [(S - span + 2 * span * i / n,) for i in range(n + 1)]
    vals = [(x[0], total(chain, x[0], T)) for x in pts]
    best = None
    for (x0, y0), (x1, y1) in zip(vals, vals[1:]):
        if (y0 > 0) != (y1 > 0) and y1 != y0:
            f = x0 + (x1 - x0) * (-y0 / (y1 - y0))
            if best is None or abs(f - S) < abs(best - S):
                best = f
    return best


def levels(chain, S, T, big):
    bs = by_strike(chain, S, T)
    if not bs:
        return {}
    cw = max(bs, key=lambda r: r["c"])
    pw = min(bs, key=lambda r: r["p"])
    return {"spot": S, "call_wall": cw["K"], "put_wall": pw["K"], "net_gex": sum(r["net"] for r in bs),
            "flip": flip(chain, S, T, big * 4)}


def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(F: float, K: float, T: float, iv: float, call: bool) -> float:
    """Undiscounted Black-76 price on the forward (rates are negligible for same-day options)."""
    if T <= 0 or iv <= 0:
        return max(0.0, F - K) if call else max(0.0, K - F)
    st = iv * math.sqrt(T)
    d1 = (math.log(F / K) + 0.5 * st * st) / st
    d2 = d1 - st
    return F * _ncdf(d1) - K * _ncdf(d2) if call else K * _ncdf(-d2) - F * _ncdf(-d1)


def implied_vol(price: float, F: float, K: float, T: float, call: bool, lo=0.01, hi=5.0) -> float | None:
    """Implied volatility by bisection; None when the price is below intrinsic or above the 500% bound."""
    if not price or price <= 0 or F <= 0 or K <= 0 or T <= 0:
        return None
    intrinsic = max(0.0, F - K) if call else max(0.0, K - F)
    if price <= intrinsic + 1e-9 or price >= bs_price(F, K, T, hi, call):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if bs_price(F, K, T, mid, call) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-6:
            break
    return (lo + hi) / 2


def parity_spot(quotes) -> float | None:
    """Underlying price implied by put-call parity, F = K + C - P, from the strikes nearest the money.
    quotes: iterable of (K, call_mid, put_mid). Uses the median of the 3 pairs with the smallest |C - P|."""
    pairs = sorted(((abs(c - p), K + c - p) for K, c, p in quotes if c and p and c > 0 and p > 0))[:3]
    if not pairs:
        return None
    vals = sorted(v for _, v in pairs)
    return vals[len(vals) // 2]
