"""Live broker for 100+ exchanges through the ccxt unified API.

Safety features:

* `sandbox: true` (default) routes orders to the exchange testnet when the
  exchange supports it.
* Quantities are rounded with `amount_to_precision` and checked against the
  market's minimum amount / cost before sending.
* Closing orders on derivatives use `reduceOnly` so a close can never open a
  new position by accident.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import pandas as pd

from signalbot.brokers.base import Broker
from signalbot.config import ExchangeConfig
from signalbot.data import ohlcv_to_frame
from signalbot.models import OrderResult

log = logging.getLogger(__name__)


class OrderRejected(RuntimeError):
    """Raised when an order fails local validation before reaching the exchange."""


class CcxtBroker(Broker):
    name = "ccxt"

    def __init__(self, config: ExchangeConfig, quote_currency: str = "USDT", client: Any = None):
        self.config = config
        self.quote = quote_currency
        self.client = client or self._create_client(config)
        self.client.load_markets()

    @staticmethod
    def _create_client(config: ExchangeConfig) -> Any:
        import ccxt

        cls = getattr(ccxt, config.id)
        params: dict[str, Any] = {
            "apiKey": config.api_key,
            "secret": config.api_secret,
            "enableRateLimit": True,
            "options": {"defaultType": config.market_type},
        }
        if config.password:
            params["password"] = config.password
        client = cls(params)
        if config.sandbox:
            client.set_sandbox_mode(True)
            log.warning("Exchange %s running in SANDBOX/testnet mode", config.id)
        return client

    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 300) -> pd.DataFrame:
        return ohlcv_to_frame(self.client.fetch_ohlcv(symbol, timeframe, limit=limit))

    def fetch_price(self, symbol: str) -> float:
        return float(self.client.fetch_ticker(symbol)["last"])

    def equity(self) -> float:
        balance = self.client.fetch_balance()
        total = balance.get("total", {})
        value = float(total.get(self.quote, 0.0) or 0.0)
        if self.config.market_type == "spot":
            # Value every non-quote asset we can price against the quote currency.
            for asset, amount in total.items():
                if asset == self.quote or not amount:
                    continue
                symbol = f"{asset}/{self.quote}"
                if symbol in self.client.markets:
                    try:
                        value += float(amount) * self.fetch_price(symbol)
                    except Exception as exc:  # noqa: BLE001 - pricing is best effort
                        log.debug("Could not price %s: %s", symbol, exc)
        return value

    def normalize_quantity(self, symbol: str, quantity: float) -> float:
        return float(self.client.amount_to_precision(symbol, quantity))

    def _validate(self, symbol: str, quantity: float, price: Optional[float]) -> None:
        limits = self.client.market(symbol).get("limits", {})
        min_amount = (limits.get("amount") or {}).get("min")
        min_cost = (limits.get("cost") or {}).get("min")
        if min_amount and quantity < min_amount:
            raise OrderRejected(f"{symbol}: quantity {quantity} < exchange minimum {min_amount}")
        if min_cost and price and quantity * price < min_cost:
            raise OrderRejected(f"{symbol}: order value {quantity * price:.2f} < minimum {min_cost}")

    def market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        reduce_only: bool = False,
        price: Optional[float] = None,  # ignored: real market orders fill at market
    ) -> OrderResult:
        qty = self.normalize_quantity(symbol, quantity)
        price_hint = self.fetch_price(symbol)
        self._validate(symbol, qty, price_hint)
        params: dict[str, Any] = {}
        if reduce_only and self.config.market_type != "spot":
            params["reduceOnly"] = True
        log.info("LIVE %s %s %s (reduce_only=%s)", side.upper(), qty, symbol, reduce_only)
        order = self.client.create_order(symbol, "market", side, qty, None, params)
        fill_price = float(order.get("average") or order.get("price") or price_hint)
        fee_info = order.get("fee") or {}
        return OrderResult(
            order_id=str(order.get("id")),
            symbol=symbol,
            side=side,
            quantity=float(order.get("filled") or qty),
            price=fill_price,
            fee=float(fee_info.get("cost") or 0.0),
            status=str(order.get("status") or "unknown"),
            raw=order,
        )
