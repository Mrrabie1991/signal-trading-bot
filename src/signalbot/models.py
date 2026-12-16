"""Core domain models shared by every layer of the bot.

The models are intentionally small, immutable where possible, and free of any
exchange-specific details so that strategies, risk management, brokers and the
backtester can all speak the same language.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Action(str, Enum):
    """What a signal asks the bot to do."""

    BUY = "buy"  # open / add to a long position
    SELL = "sell"  # open a short (futures) or close a long (spot)
    CLOSE = "close"  # flatten any open position on the symbol

    @classmethod
    def parse(cls, value: str) -> Action:
        normalized = value.strip().lower()
        aliases = {
            "long": cls.BUY,
            "buy": cls.BUY,
            "short": cls.SELL,
            "sell": cls.SELL,
            "exit": cls.CLOSE,
            "close": cls.CLOSE,
            "flat": cls.CLOSE,
        }
        if normalized not in aliases:
            raise ValueError(f"Unknown signal action: {value!r}")
        return aliases[normalized]


class Side(str, Enum):
    LONG = "long"
    SHORT = "short"


@dataclass(frozen=True)
class Signal:
    """A trading intention produced by an indicator, strategy or webhook."""

    symbol: str
    action: Action
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    source: str = "unknown"
    reason: str = ""
    timestamp: datetime = field(default_factory=utcnow)


@dataclass
class Position:
    symbol: str
    side: Side
    quantity: float
    entry_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    opened_at: datetime = field(default_factory=utcnow)
    entry_fee: float = 0.0

    def unrealized_pnl(self, price: float) -> float:
        direction = 1 if self.side == Side.LONG else -1
        return (price - self.entry_price) * self.quantity * direction

    def exit_trigger(self, low: float, high: float) -> Optional[tuple[str, float]]:
        """Return ("stop_loss" | "take_profit", price) if a bar touched a level.

        When both levels are touched inside one bar we conservatively assume
        the stop loss was hit first (worst case for the trader).
        """
        if self.side == Side.LONG:
            if self.stop_loss is not None and low <= self.stop_loss:
                return "stop_loss", self.stop_loss
            if self.take_profit is not None and high >= self.take_profit:
                return "take_profit", self.take_profit
        else:
            if self.stop_loss is not None and high >= self.stop_loss:
                return "stop_loss", self.stop_loss
            if self.take_profit is not None and low <= self.take_profit:
                return "take_profit", self.take_profit
        return None


@dataclass(frozen=True)
class Trade:
    """A closed round-trip trade."""

    symbol: str
    side: Side
    quantity: float
    entry_price: float
    exit_price: float
    pnl: float
    fees: float
    opened_at: datetime
    closed_at: datetime
    exit_reason: str

    @property
    def return_pct(self) -> float:
        notional = self.entry_price * self.quantity
        return (self.pnl / notional) * 100 if notional else 0.0


@dataclass(frozen=True)
class OrderResult:
    """Normalized result of an order sent to a broker."""

    order_id: str
    symbol: str
    side: str  # "buy" | "sell"
    quantity: float
    price: float
    fee: float = 0.0
    status: str = "filled"
    raw: Optional[dict] = None
