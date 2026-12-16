"""Vectorised technical indicators implemented with pandas only.

Implementing the indicators locally (instead of pulling in TA-Lib) keeps the
install lightweight and makes every number fully reproducible in tests.
Formulas follow the TradingView / Wilder definitions so results line up with
what traders see on their charts.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, length: int) -> pd.Series:
    """Exponential moving average (TradingView `ta.ema`)."""
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length, min_periods=length).mean()


def rma(series: pd.Series, length: int) -> pd.Series:
    """Wilder's smoothing (TradingView `ta.rma`)."""
    return series.ewm(alpha=1 / length, adjust=False, min_periods=length).mean()


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    """Relative Strength Index, 0..100."""
    delta = close.diff()
    gain = rma(delta.clip(lower=0), length)
    loss = rma(-delta.clip(upper=0), length)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    # No losses at all -> RSI is 100 by definition.
    return out.where(loss != 0, 100.0).where(gain.notna())


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    ranges = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    )
    return ranges.max(axis=1)


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    """Average True Range (Wilder)."""
    return rma(true_range(df), length)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def supertrend(df: pd.DataFrame, length: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    """Supertrend indicator.

    Returns a frame with the `supertrend` line and `direction` column
    (1 = up-trend / bullish, -1 = down-trend / bearish).
    """
    hl2 = (df["high"] + df["low"]) / 2
    atr_values = atr(df, length)
    upper_basic = (hl2 + multiplier * atr_values).to_numpy()
    lower_basic = (hl2 - multiplier * atr_values).to_numpy()
    close = df["close"].to_numpy()

    n = len(df)
    upper = np.full(n, np.nan)
    lower = np.full(n, np.nan)
    direction = np.zeros(n, dtype=int)
    line = np.full(n, np.nan)

    for i in range(n):
        if np.isnan(upper_basic[i]):
            continue
        if i == 0 or np.isnan(upper[i - 1]):
            upper[i], lower[i], direction[i] = upper_basic[i], lower_basic[i], 1
        else:
            # Bands only tighten while price stays on the same side.
            upper[i] = (
                upper_basic[i]
                if upper_basic[i] < upper[i - 1] or close[i - 1] > upper[i - 1]
                else upper[i - 1]
            )
            lower[i] = (
                lower_basic[i]
                if lower_basic[i] > lower[i - 1] or close[i - 1] < lower[i - 1]
                else lower[i - 1]
            )
            if direction[i - 1] == -1 and close[i] > upper[i - 1]:
                direction[i] = 1
            elif direction[i - 1] == 1 and close[i] < lower[i - 1]:
                direction[i] = -1
            else:
                direction[i] = direction[i - 1]
        line[i] = lower[i] if direction[i] == 1 else upper[i]

    return pd.DataFrame({"supertrend": line, "direction": direction}, index=df.index)


def crossover(a: pd.Series, b: pd.Series) -> pd.Series:
    """True on the bar where `a` crosses above `b`."""
    return (a > b) & (a.shift(1) <= b.shift(1))


def crossunder(a: pd.Series, b: pd.Series) -> pd.Series:
    """True on the bar where `a` crosses below `b`."""
    return (a < b) & (a.shift(1) >= b.shift(1))
