"""Strategy interface.

A strategy turns an OHLCV frame into a column of discrete signals:

* ``1``  -> go long / buy
* ``-1`` -> go short / sell (or exit long on spot)
* ``0``  -> do nothing

The same `generate` method powers both live trading (only the last closed bar
is used) and backtesting (the whole column is used), which guarantees that
backtest results reflect exactly the logic that runs in production.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar, Optional

import pandas as pd

from signalbot.models import Action, Signal

BUY, SELL, HOLD = 1, -1, 0


class Strategy(ABC):
    name: ClassVar[str] = "base"
    #: Default parameters; overridden by `strategy.params` in the config.
    defaults: ClassVar[dict[str, Any]] = {}

    def __init__(self, **params: Any) -> None:
        unknown = set(params) - set(self.defaults)
        if unknown:
            raise ValueError(f"{self.name}: unknown parameter(s) {sorted(unknown)}")
        self.params: dict[str, Any] = {**self.defaults, **params}

    @property
    def warmup(self) -> int:
        """Number of bars needed before the first valid signal."""
        numeric = [v for v in self.params.values() if isinstance(v, int)]
        return (max(numeric) if numeric else 1) * 3

    @abstractmethod
    def generate(self, df: pd.DataFrame) -> pd.Series:
        """Return a Series aligned with `df` holding 1 / -1 / 0."""

    def latest_signal(self, df: pd.DataFrame, symbol: str) -> Optional[Signal]:
        """Signal for the most recent *closed* bar, or None."""
        if len(df) < 2:
            return None
        signals = self.generate(df)
        value = int(signals.iloc[-1])
        if value == HOLD:
            return None
        close = float(df["close"].iloc[-1])
        return Signal(
            symbol=symbol,
            action=Action.BUY if value == BUY else Action.SELL,
            price=close,
            source=f"strategy:{self.name}",
            reason=self.describe(),
        )

    def describe(self) -> str:
        args = ", ".join(f"{k}={v}" for k, v in self.params.items())
        return f"{self.name}({args})"
