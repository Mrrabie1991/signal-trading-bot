"""Typed configuration loaded from YAML with environment-variable overrides.

Secrets (API keys, Telegram token, webhook passphrase) should never be written
in the YAML file. Put them in a `.env` file or the process environment and
reference them with `${VAR_NAME}` placeholders, e.g.::

    exchange:
      api_key: ${EXCHANGE_API_KEY}
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

_ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


class ExchangeConfig(BaseModel):
    id: str = "binance"
    market_type: Literal["spot", "future"] = "spot"
    api_key: str = ""
    api_secret: str = ""
    password: str = ""  # some exchanges (OKX, KuCoin) need a passphrase
    sandbox: bool = True


class StrategyConfig(BaseModel):
    name: str = "ema_cross"
    params: dict[str, Any] = Field(default_factory=dict)


class RiskConfig(BaseModel):
    risk_per_trade_pct: float = Field(1.0, gt=0, le=10)
    max_position_pct: float = Field(25.0, gt=0, le=100)
    max_open_positions: int = Field(3, ge=1)
    daily_loss_limit_pct: float = Field(5.0, gt=0, le=100)
    stop_loss_atr_mult: float = Field(2.0, gt=0)
    take_profit_rr: float = Field(2.0, gt=0)
    default_stop_loss_pct: float = Field(2.0, gt=0, lt=100)
    allow_short: bool = False


class PaperConfig(BaseModel):
    starting_balance: float = Field(10_000.0, gt=0)
    fee_pct: float = Field(0.1, ge=0)
    slippage_pct: float = Field(0.05, ge=0)


class WebhookConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    passphrase: str = ""

    @field_validator("passphrase")
    @classmethod
    def _warn_empty(cls, value: str) -> str:
        return value.strip()


class TelegramConfig(BaseModel):
    enabled: bool = False
    bot_token: str = ""
    chat_id: str = ""


class BotConfig(BaseModel):
    mode: Literal["paper", "live"] = "paper"
    symbols: list[str] = Field(default_factory=lambda: ["BTC/USDT"])
    timeframe: str = "1h"
    quote_currency: str = "USDT"
    poll_interval_seconds: int = Field(60, ge=5)
    state_file: Optional[str] = "data/state.json"
    exchange: ExchangeConfig = Field(default_factory=ExchangeConfig)
    strategy: StrategyConfig = Field(default_factory=StrategyConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    paper: PaperConfig = Field(default_factory=PaperConfig)
    webhook: WebhookConfig = Field(default_factory=WebhookConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)

    @model_validator(mode="after")
    def _live_requires_keys(self) -> BotConfig:
        if self.mode == "live" and not (self.exchange.api_key and self.exchange.api_secret):
            raise ValueError("Live mode requires exchange.api_key and exchange.api_secret")
        return self


def _expand_env(value: Any) -> Any:
    """Recursively replace ${VAR} / ${VAR:-default} placeholders."""
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.getenv(m.group(1), m.group(2) or ""), value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    env_path = Path(path)
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def load_config(path: str | Path | None = None) -> BotConfig:
    """Load config from YAML (optional) and expand environment placeholders."""
    load_dotenv()
    data: dict[str, Any] = {}
    if path:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        data = _expand_env(raw)
    return BotConfig.model_validate(data)
