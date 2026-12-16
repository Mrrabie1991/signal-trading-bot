"""Paper broker: simulated fills with fees and slippage.

Used for three things:

* the **default** run mode (safe: no real money ever moves),
* the **backtester** (prices are pushed bar by bar with `set_price`),
* **unit tests**.

Accounting uses a netted, cash-settled ledger (like a futures account): the
balance only changes by realised PnL and fees, and equity = balance +
unrealised PnL. This handles longs and shorts with one simple model.
"""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd

from signalbot.brokers.base import Broker
from signalbot.data import ohlcv_to_frame
from signalbot.models import OrderResult

log = logging.getLogger(__name__)


@dataclass
class _Holding:
    quantity: float = 0.0  # signed: >0 long, <0 short
    avg_price: float = 0.0


class PaperBroker(Broker):
    name = "paper"

    def __init__(
        self,
        starting_balance: float = 10_000.0,
        fee_pct: float = 0.1,
        slippage_pct: float = 0.05,
        market_data: Optional[Any] = None,
    ) -> None:
        """`market_data` is an optional (public) ccxt client for live paper trading."""
        self.balance = starting_balance
        self.fee_pct = fee_pct
        self.slippage_pct = slippage_pct
        self.market_data = market_data
        self.holdings: dict[str, _Holding] = {}
        self._prices: dict[str, float] = {}
        self._ids = itertools.count(1)

    # -- market data ---------------------------------------------------------
    def set_price(self, symbol: str, price: float) -> None:
        self._prices[symbol] = float(price)

    def fetch_price(self, symbol: str) -> float:
        if self.market_data is not None:
            ticker = self.market_data.fetch_ticker(symbol)
            self.set_price(symbol, ticker["last"])
        if symbol not in self._prices:
            raise LookupError(f"No price available for {symbol}")
        return self._prices[symbol]

    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 300) -> pd.DataFrame:
        if self.market_data is None:
            raise RuntimeError("PaperBroker has no market data source configured")
        df = ohlcv_to_frame(self.market_data.fetch_ohlcv(symbol, timeframe, limit=limit))
        if not df.empty:
            self.set_price(symbol, float(df["close"].iloc[-1]))
        return df

    # -- account -------------------------------------------------------------
    def equity(self) -> float:
        unrealized = sum(
            (self._prices.get(sym, h.avg_price) - h.avg_price) * h.quantity
            for sym, h in self.holdings.items()
        )
        return self.balance + unrealized

    def position_quantity(self, symbol: str) -> float:
        return self.holdings.get(symbol, _Holding()).quantity

    # -- orders --------------------------------------------------------------
    def market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        reduce_only: bool = False,
        price: Optional[float] = None,
    ) -> OrderResult:
        """Fill instantly at last price (or `price`) adjusted for slippage.

        `price` lets the engine fill exits exactly at a stop/target level.
        """
        if side not in ("buy", "sell"):
            raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
        if quantity <= 0:
            raise ValueError("quantity must be positive")

        holding = self.holdings.setdefault(symbol, _Holding())
        signed = quantity if side == "buy" else -quantity
        if reduce_only:
            if holding.quantity == 0 or (holding.quantity > 0) == (signed > 0):
                raise ValueError(f"reduce_only order would increase position on {symbol}")
            signed = max(-abs(holding.quantity), min(abs(holding.quantity), signed))
            quantity = abs(signed)

        reference = price if price is not None else self.fetch_price(symbol)
        slip = self.slippage_pct / 100
        fill = reference * (1 + slip) if side == "buy" else reference * (1 - slip)
        fee = fill * quantity * self.fee_pct / 100
        self.balance -= fee

        current = holding.quantity
        if current == 0 or (current > 0) == (signed > 0):
            # Opening or adding: volume-weighted average entry.
            new_qty = current + signed
            holding.avg_price = (holding.avg_price * abs(current) + fill * abs(signed)) / abs(new_qty)
            holding.quantity = new_qty
        else:
            closing = min(abs(signed), abs(current))
            direction = 1 if current > 0 else -1
            self.balance += (fill - holding.avg_price) * closing * direction
            new_qty = current + signed
            if abs(new_qty) < 1e-12:
                holding.quantity, holding.avg_price = 0.0, 0.0
            elif (new_qty > 0) != (current > 0):
                holding.quantity, holding.avg_price = new_qty, fill  # flipped side
            else:
                holding.quantity = new_qty

        order_id = f"paper-{next(self._ids)}"
        log.debug("PAPER %s %s %.8f @ %.4f fee=%.4f", side, symbol, quantity, fill, fee)
        return OrderResult(order_id, symbol, side, quantity, fill, fee)

    # -- persistence ---------------------------------------------------------
    def to_state(self) -> dict[str, Any]:
        return {
            "balance": self.balance,
            "holdings": {s: [h.quantity, h.avg_price] for s, h in self.holdings.items() if h.quantity},
        }

    def load_state(self, state: dict[str, Any]) -> None:
        self.balance = float(state.get("balance", self.balance))
        self.holdings = {s: _Holding(q, p) for s, (q, p) in state.get("holdings", {}).items()}
