"""HTTP server that receives TradingView (or any) alert webhooks.

TradingView setup: create an alert, enable *Webhook URL* pointing to
`https://<your-host>/webhook`, and paste a JSON message such as::

    {
      "passphrase": "change-me",
      "symbol": "{{ticker}}",
      "action": "{{strategy.order.action}}",
      "price": {{close}}
    }

Security:
* Every request must carry the shared passphrase (constant-time compare).
* Only symbols listed in the config are tradable.
* The payload is strictly validated by pydantic before reaching the engine.
"""

from __future__ import annotations

import hmac
import logging
from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from signalbot.engine import TradingEngine
from signalbot.models import Action, Signal

log = logging.getLogger(__name__)

KNOWN_QUOTES = ("USDT", "USDC", "BUSD", "FDUSD", "USD", "EUR", "BTC", "ETH")


class AlertPayload(BaseModel):
    passphrase: str = ""
    symbol: str = Field(min_length=3, max_length=40)
    action: str
    price: Optional[float] = Field(default=None, gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    comment: str = Field(default="", max_length=200)

    @field_validator("action")
    @classmethod
    def _valid_action(cls, value: str) -> str:
        Action.parse(value)  # raises ValueError -> 422 response
        return value


def normalize_symbol(raw: str, default_quote: str = "USDT") -> str:
    """'BINANCE:BTCUSDT.P' -> 'BTC/USDT'; 'eth/usdt' -> 'ETH/USDT'."""
    symbol = raw.split(":")[-1].upper().replace("-", "/").replace("_", "/")
    symbol = symbol.removesuffix(".P").removesuffix("PERP")
    if "/" in symbol:
        return symbol
    for quote in (default_quote.upper(), *KNOWN_QUOTES):
        if symbol.endswith(quote) and len(symbol) > len(quote):
            return f"{symbol[: -len(quote)]}/{quote}"
    return symbol


def _check(secret: str, provided: Optional[str]) -> None:
    if not secret:
        return  # explicitly disabled (not recommended; logged at startup)
    if not provided or not hmac.compare_digest(secret.encode(), provided.encode()):
        raise HTTPException(status_code=401, detail="invalid passphrase")


def create_app(engine: TradingEngine, passphrase: str, quote_currency: str = "USDT") -> FastAPI:
    if not passphrase:
        log.warning("Webhook passphrase is EMPTY - anyone who finds the URL can trade!")

    app = FastAPI(title="Signal Trading Bot", version="1.0.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/status")
    def status(x_passphrase: Optional[str] = Header(default=None)) -> dict:
        _check(passphrase, x_passphrase)
        return engine.status()

    @app.post("/webhook")
    def webhook(payload: AlertPayload) -> dict:
        _check(passphrase, payload.passphrase)
        signal = Signal(
            symbol=normalize_symbol(payload.symbol, quote_currency),
            action=Action.parse(payload.action),
            price=payload.price,
            stop_loss=payload.stop_loss,
            take_profit=payload.take_profit,
            source="webhook",
            reason=payload.comment,
        )
        log.info("Webhook signal: %s %s", signal.action.value, signal.symbol)
        try:
            return engine.handle_signal(signal)
        except Exception as exc:  # noqa: BLE001 - report, never leak a stack trace
            log.exception("Failed to execute webhook signal")
            raise HTTPException(status_code=502, detail=f"execution failed: {type(exc).__name__}") from exc

    return app
