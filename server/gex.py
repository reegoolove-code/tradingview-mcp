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
