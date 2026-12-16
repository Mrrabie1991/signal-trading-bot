"""Broker interface.

A broker hides *where* orders go. The engine only ever calls these methods,
so switching between paper trading and a real exchange is a config change,
not a code change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import pandas as pd

from signalbot.models import OrderResult


class Broker(ABC):
    name: str = "broker"

    @abstractmethod
    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 300) -> pd.DataFrame:
        """Recent candles, oldest first, indexed by UTC timestamp."""

    @abstractmethod
    def fetch_price(self, symbol: str) -> float:
        """Latest traded price."""

    @abstractmethod
    def equity(self) -> float:
        """Account value in quote currency (cash + open position value/PnL)."""

    @abstractmethod
    def market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        reduce_only: bool = False,
        price: Optional[float] = None,
    ) -> OrderResult:
        """Send a market order. `side` is "buy" or "sell".

        `price` is a reference price used by simulated brokers to fill exits
        exactly at a stop/target level; live brokers ignore it.
        """

    def normalize_quantity(self, symbol: str, quantity: float) -> float:
        """Round a quantity to what the venue accepts (override per broker)."""
        return quantity
