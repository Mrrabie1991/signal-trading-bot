"""Market data helpers: exchange download (ccxt), CSV I/O and synthetic data."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]

_TIMEFRAME_SECONDS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}


def timeframe_seconds(timeframe: str) -> int:
    """'15m' -> 900, '4h' -> 14400, '1d' -> 86400."""
    unit = timeframe[-1]
    if unit not in _TIMEFRAME_SECONDS or not timeframe[:-1].isdigit():
        raise ValueError(f"Unsupported timeframe: {timeframe!r}")
    return int(timeframe[:-1]) * _TIMEFRAME_SECONDS[unit]


def ohlcv_to_frame(rows: list[list[Any]]) -> pd.DataFrame:
    """Convert ccxt `[[ts_ms, o, h, l, c, v], ...]` rows to a DatetimeIndex frame."""
    df = pd.DataFrame(rows, columns=["timestamp", *OHLCV_COLUMNS])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("timestamp").astype(float)
    return df[~df.index.duplicated(keep="last")].sort_index()


def load_csv(path: str | Path) -> pd.DataFrame:
    """Load OHLCV from CSV. Accepts `timestamp` as ISO string or epoch ms."""
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    ts_col = next((c for c in ("timestamp", "time", "date", "datetime") if c in df.columns), None)
    if ts_col is None:
        raise ValueError("CSV needs a timestamp/time/date column")
    ts = df[ts_col]
    if pd.api.types.is_numeric_dtype(ts):
        unit = "ms" if ts.iloc[0] > 1e11 else "s"
        index = pd.to_datetime(ts, unit=unit, utc=True)
    else:
        index = pd.to_datetime(ts, utc=True)
    missing = [c for c in OHLCV_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"CSV missing columns: {missing}")
    out = df[OHLCV_COLUMNS].astype(float)
    out.index = pd.DatetimeIndex(index, name="timestamp")
    return out.sort_index()


def save_csv(df: pd.DataFrame, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index_label="timestamp")


def make_public_exchange(exchange_id: str, market_type: str = "spot") -> Any:
    """Create an unauthenticated ccxt client (market data only)."""
    import ccxt  # local import keeps `import signalbot` fast

    cls = getattr(ccxt, exchange_id)
    return cls({"enableRateLimit": True, "options": {"defaultType": market_type}})


def fetch_history(
    exchange: Any,
    symbol: str,
    timeframe: str,
    since: Optional[str] = None,
    limit: int = 1000,
    max_bars: int = 20_000,
) -> pd.DataFrame:
    """Download historical candles, paginating until now or `max_bars`."""
    step_ms = timeframe_seconds(timeframe) * 1000
    since_ms = (
        int(pd.Timestamp(since, tz="UTC").timestamp() * 1000)
        if since
        else exchange.milliseconds() - step_ms * limit
    )
    rows: list[list[Any]] = []
    while len(rows) < max_bars:
        batch = exchange.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=limit)
        if not batch:
            break
        rows.extend(batch)
        since_ms = batch[-1][0] + step_ms
        log.info("Fetched %d candles for %s (total %d)", len(batch), symbol, len(rows))
        if len(batch) < limit:
            break
        time.sleep(exchange.rateLimit / 1000)
    return ohlcv_to_frame(rows)


def synthetic_ohlcv(
    bars: int = 2000,
    start_price: float = 30_000.0,
    timeframe: str = "1h",
    seed: int = 7,
    start: str = "2024-01-01",
) -> pd.DataFrame:
    """Generate realistic-looking OHLCV with alternating trend regimes.

    Used for offline demos and deterministic tests. It is *not* real market
    data and must never be presented as such.
    """
    rng = np.random.default_rng(seed)
    regime_len = max(bars // 12, 1)
    drifts = rng.choice([-0.0012, -0.0004, 0.0003, 0.0011], size=bars // regime_len + 1)
    drift = np.repeat(drifts, regime_len)[:bars]
    vol = 0.006 + 0.004 * np.abs(np.sin(np.arange(bars) / 150))
    returns = drift + vol * rng.standard_normal(bars)
    close = start_price * np.exp(np.cumsum(returns))
    open_ = np.concatenate([[start_price], close[:-1]])
    spread = np.abs(rng.standard_normal(bars)) * vol * close * 0.6
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    volume = rng.lognormal(mean=4, sigma=0.5, size=bars)
    step = pd.Timedelta(seconds=timeframe_seconds(timeframe))
    index = pd.date_range(start, periods=bars, freq=step, tz="UTC")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=pd.DatetimeIndex(index, name="timestamp"),
    )
