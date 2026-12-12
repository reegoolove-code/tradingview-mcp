"""Live economic calendar and market headlines.

Sources (only ones the owner is entitled to through their own broker accounts):
  * Webull OpenAPI: economic calendar (actual / forecast / previous) and market news.
    Runs in the Webull worker environment like the market feed: `python -m server.feeds.webull news`.
  * Interactive Brokers: news headlines from the providers on the IBKR account
    (Briefing.com and Dow Jones newsletters are free), collected by the IB feed while it runs.

Bloomberg and ForexFactory are linked from the website, not copied: they offer no API for this
and their terms do not allow republishing their content.

Only headlines, source, time and a link are kept, never article text.
"""
import asyncio
import json
import logging
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger("nabd.news")
NY = ZoneInfo("America/New_York")


def _first(d: dict, *names):
    for n in names:
        v = d.get(n)
        if v not in (None, "", "-", "--"):
            return v
    return None


def _num(v):
    if v is None:
        return None
    try:
        return float(str(v).replace("%", "").replace(",", "").replace("K", "").replace("M", "").replace("B", "").strip())
    except ValueError:
        return None


def _unit(v):
    s = str(v or "")
    return next((u for u in ("%", "K", "M", "B") if s.strip().endswith(u)), "")


def to_ms(v, tz=NY) -> int | None:
    """Epoch seconds/ms, ISO text with zone, or plain 'YYYY-MM-DD HH:MM[:SS]' (taken as New York time)."""
    if v is None:
        return None
    try:
        x = float(v)
        return int(x if x > 1e11 else x * 1000)
    except (TypeError, ValueError):
        pass
    s = str(v).strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            d = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
        except ValueError:
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=tz)
        return int(d.timestamp() * 1000)
    return None


def _imp(v) -> int:
    s = str(v or "").strip().lower()
    if s in {"3", "high", "h"} or s.startswith("high"):
        return 3
    if s in {"2", "medium", "mid", "m", "moderate"} or s.startswith("med"):
        return 2
    try:
        return max(1, min(3, int(float(s))))
    except ValueError:
        return 1


def norm_event(e: dict) -> dict | None:
    name = _first(e, "event_name", "name", "title", "event", "indicator")
    at = to_ms(_first(e, "release_time", "publish_time", "timestamp", "datetime", "time")) or \
        to_ms(f"{_first(e, 'release_date', 'date') or ''} {_first(e, 'release_clock', 'clock') or ''}".strip())
    if not name or not at:
        return None
    raw_a, raw_f, raw_p = _first(e, "actual", "actual_value"), _first(e, "forecast", "consensus", "expected"), \
        _first(e, "previous", "prior", "previous_value")
    return {"name": str(name)[:140], "at": at, "actual": _num(raw_a), "forecast": _num(raw_f), "previous": _num(raw_p),
            "unit": str(_first(e, "unit") or _unit(raw_a) or _unit(raw_f) or _unit(raw_p))[:4],
            "imp": _imp(_first(e, "importance", "impact", "star", "stars", "level")),
            "region": str(_first(e, "region", "country", "country_code") or "US")[:3].upper()}


def norm_headline(h: dict, source_default: str) -> dict | None:
    title = _first(h, "title", "headline", "news_title")
    if not title:
        return None
    url = _first(h, "url", "link", "news_url", "source_url")
    if url and not str(url).startswith(("https://", "http://")):
        url = None
    sent = str(_first(h, "sentiment") or "").upper()
    return {"id": str(_first(h, "id", "news_id", "article_id") or title)[:80], "title": str(title)[:300],
            "source": str(_first(h, "source_name", "source", "publisher", "provider") or source_default)[:60],
            "url": url, "at": to_ms(_first(h, "publish_time", "news_time", "time", "date", "published_at")) or int(time.time() * 1000),
            "sentiment": sent if sent in {"POSITIVE", "NEGATIVE", "NEUTRAL"} else None}


class NewsStore:
    def __init__(self):
        self.calendar: list[dict] = []
        self.headlines: deque = deque(maxlen=150)
        self.sources: dict[str, str] = {}
        self.updated = 0.0
        self.status = "no live news source yet"

    def set_calendar(self, events, source):
        evs = [e for e in (norm_event(x) for x in events if isinstance(x, dict)) if e]
        if evs:
            self.calendar = sorted(evs, key=lambda e: e["at"])
            self.sources["calendar"] = source
            self.updated = time.time()

    def add_headlines(self, items, source):
        seen = {h["id"] for h in self.headlines}
        new = [h for h in (norm_headline(x, source) for x in items if isinstance(x, dict)) if h and h["id"] not in seen]
        if new:
            merged = sorted(list(self.headlines) + new, key=lambda h: h["at"], reverse=True)
            self.headlines = deque(merged[:150], maxlen=150)
            self.sources.setdefault("news", source)
            if source not in self.sources["news"]:
                self.sources["news"] += " + " + source
            self.updated = time.time()

    def to_json(self):
        return {"calendar": self.calendar, "headlines": list(self.headlines)[:80], "sources": self.sources,
                "updated": self.updated, "status": self.status}


news = NewsStore()


async def run_webull(store: NewsStore, python: str | None, app_key: str, app_secret: str):
    """Keeps the Webull news worker running (only when Webull keys and its environment exist)."""
    if not (app_key and app_secret):
        return
    root = Path(__file__).resolve().parents[1]
    python = python or str(root / "server" / ".venv-webull" / "bin" / "python")
    if not Path(python).exists():
        store.status = "Webull environment missing for news (see server/README.md)"
        return
    import os
    env = dict(os.environ, PYTHONPATH=str(root))
    while True:
        proc = await asyncio.create_subprocess_exec(python, "-m", "server.feeds.webull", "news", cwd=str(root), env=env,
                                                    stdout=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024)
        try:
            while line := await proc.stdout.readline():
                try:
                    d = json.loads(line)
                    if d.get("status"):
                        store.status = str(d["status"])[:200]
                    if d.get("calendar"):
                        store.set_calendar(d["calendar"], "Webull")
                    if d.get("headlines"):
                        store.add_headlines(d["headlines"], "Webull")
                except (ValueError, TypeError, AttributeError) as e:
                    log.warning("bad line from Webull news worker: %s", e)
            await proc.wait()
            store.status = f"Webull news worker stopped (exit {proc.returncode}); restarting"
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.terminate()
            raise
        await asyncio.sleep(30)
