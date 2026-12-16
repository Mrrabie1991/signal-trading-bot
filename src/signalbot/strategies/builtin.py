"""Built-in indicator strategies.

Each strategy is small on purpose: a client can read it in a minute, and a
new one can be added by copying a class and registering it in
`signalbot.strategies.STRATEGIES`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from signalbot import indicators as ta
from signalbot.strategies.base import BUY, HOLD, SELL, Strategy


def _to_signals(buy: pd.Series, sell: pd.Series) -> pd.Series:
    out = np.where(buy.fillna(False), BUY, np.where(sell.fillna(False), SELL, HOLD))
    return pd.Series(out, index=buy.index, dtype=int)


class EmaCross(Strategy):
    """Classic trend following: fast EMA crossing the slow EMA."""

    name = "ema_cross"
    defaults = {"fast": 12, "slow": 26}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        fast = ta.ema(df["close"], self.params["fast"])
        slow = ta.ema(df["close"], self.params["slow"])
        return _to_signals(ta.crossover(fast, slow), ta.crossunder(fast, slow))


class RsiReversion(Strategy):
    """Mean reversion: buy when RSI leaves oversold, sell when it leaves overbought."""

    name = "rsi_reversion"
    defaults = {"length": 14, "oversold": 30, "overbought": 70}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        r = ta.rsi(df["close"], self.params["length"])
        lo = pd.Series(float(self.params["oversold"]), index=df.index)
        hi = pd.Series(float(self.params["overbought"]), index=df.index)
        return _to_signals(ta.crossover(r, lo), ta.crossunder(r, hi))


class SupertrendFollow(Strategy):
    """Trade every Supertrend direction flip."""

    name = "supertrend"
    defaults = {"length": 10, "multiplier": 3.0}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        st = ta.supertrend(df, self.params["length"], float(self.params["multiplier"]))
        d = st["direction"]
        prev = d.shift(1)
        return _to_signals((d == 1) & (prev == -1), (d == -1) & (prev == 1))


class MacdTrend(Strategy):
    """MACD line / signal line cross, filtered by a long-term EMA trend."""

    name = "macd_trend"
    defaults = {"fast": 12, "slow": 26, "signal": 9, "trend": 200}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        m = ta.macd(df["close"], self.params["fast"], self.params["slow"], self.params["signal"])
        trend = ta.ema(df["close"], self.params["trend"])
        up = df["close"] > trend
        buy = ta.crossover(m["macd"], m["signal"]) & up
        sell = ta.crossunder(m["macd"], m["signal"]) & ~up
        # Exit longs on any bearish cross, even above the trend filter.
        sell = sell | ta.crossunder(m["macd"], m["signal"])
        return _to_signals(buy, sell)
