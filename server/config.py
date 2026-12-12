"""Settings, read from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Underlying:
    sym: str            # display symbol, e.g. SPX
    sec_type: str       # IND or STK
    exchange: str       # CBOE, NASDAQ, SMART
    trading_class: str  # option trading class, e.g. SPXW for daily SPX options
    step: float         # strike spacing used for the chain
    big: float          # "round" strike spacing (walls, grid)
    name: str


KNOWN = {
    "SPX": Underlying("SPX", "IND", "CBOE", "SPXW", 5, 50, "S&P 500"),
    "NDX": Underlying("NDX", "IND", "NASDAQ", "NDXP", 25, 250, "Nasdaq 100"),
    "SPY": Underlying("SPY", "STK", "SMART", "SPY", 1, 5, "SPDR S&P 500 ETF"),
}


@dataclass(frozen=True)
class Settings:
    data_mode: str = field(default_factory=lambda: os.getenv("DATA_MODE", "sim").strip().lower())  # sim | ibkr | webull
    ib_host: str = field(default_factory=lambda: os.getenv("IB_HOST", "127.0.0.1"))
    ib_port: int = field(default_factory=lambda: int(os.getenv("IB_PORT", "4001")))  # 4001 live gateway, 4002 paper
    ib_client_id: int = field(default_factory=lambda: int(os.getenv("IB_CLIENT_ID", "17")))
    webull_app_key: str = field(default_factory=lambda: os.getenv("WEBULL_APP_KEY", ""))
    webull_app_secret: str = field(default_factory=lambda: os.getenv("WEBULL_APP_SECRET", ""))
    webull_region: str = field(default_factory=lambda: os.getenv("WEBULL_REGION", "us"))
    webull_endpoint: str = field(default_factory=lambda: os.getenv("WEBULL_ENDPOINT", ""))
    webull_token_dir: str = field(default_factory=lambda: os.getenv("WEBULL_TOKEN_DIR", str(Path(__file__).parent / ".webull")))
    news_regions: tuple = field(default_factory=lambda: tuple(
        s.strip().upper() for s in os.getenv("NEWS_REGIONS", "US").split(",") if s.strip()))
    news_keywords: tuple = field(default_factory=lambda: tuple(s.strip() for s in os.getenv(
        "NEWS_KEYWORDS", "stock market,Federal Reserve,S&P 500,inflation,Treasury yields,oil prices").split(",") if s.strip()))
    webull_python: str = field(default_factory=lambda: os.getenv("WEBULL_PYTHON", ""))
    webull_poll_sec: float = field(default_factory=lambda: max(1.0, float(os.getenv("WEBULL_POLL_SEC", "2"))))
    underlyings: tuple = field(default_factory=lambda: tuple(
        KNOWN[s.strip().upper()] for s in os.getenv("UNDERLYINGS", "SPX").split(",") if s.strip()))
    strike_range_pct: float = field(default_factory=lambda: float(os.getenv("STRIKE_RANGE_PCT", "1.5")))
    volume_proxy: str = field(default_factory=lambda: os.getenv("VOLUME_PROXY", "SPY"))
    macro: tuple = field(default_factory=lambda: tuple(
        s.strip() for s in os.getenv("MACRO", "VIX,SPY,WTI,GOLD,NDX,RUT").split(",") if s.strip()))
    large_trade_min: float = field(default_factory=lambda: float(os.getenv("LARGE_TRADE_MIN", "250000")))
    free_delay_min: int = field(default_factory=lambda: int(os.getenv("FREE_DELAY_MIN", "15")))
    site_private: bool = field(default_factory=lambda: _bool("SITE_PRIVATE", True))
    registration_open: bool = field(default_factory=lambda: _bool("REGISTRATION_OPEN", False))
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    https_only: bool = field(default_factory=lambda: _bool("HTTPS_ONLY", True))
    trust_proxy: bool = field(default_factory=lambda: _bool("TRUST_PROXY", False))
    rate_per_min: int = field(default_factory=lambda: int(os.getenv("RATE_PER_MIN", "600")))
    security_log: str = field(default_factory=lambda: os.getenv("SECURITY_LOG", str(Path(__file__).parent / "security.log")))
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", str(Path(__file__).parent / "nabd.db")))
    site_dir: str = field(default_factory=lambda: os.getenv("SITE_DIR", str(Path(__file__).parent.parent / "website")))


SOURCES = {"ibkr": "Interactive Brokers", "webull": "Webull", "sim": "Demo (simulated)"}

settings = Settings()
