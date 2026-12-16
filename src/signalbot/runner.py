"""Polling loop that feeds built-in indicator strategies with live candles."""

from __future__ import annotations

import logging
import threading
from typing import Optional

import pandas as pd

from signalbot import indicators as ta
from signalbot.engine import TradingEngine
from signalbot.models import Signal, utcnow
from signalbot.strategies.base import Strategy

log = logging.getLogger(__name__)


class StrategyRunner:
    """Fetch candles -> check stops -> evaluate strategy on each *closed* bar."""

    def __init__(
        self,
        engine: TradingEngine,
        strategy: Strategy,
        symbols: list[str],
        timeframe: str,
        poll_interval: int = 60,
        atr_length: int = 14,
    ) -> None:
        self.engine = engine
        self.strategy = strategy
        self.symbols = symbols
        self.timeframe = timeframe
        self.poll_interval = poll_interval
        self.atr_length = atr_length
        self._last_bar: dict[str, pd.Timestamp] = {}
        self._stop = threading.Event()

    def run_once(self) -> list[dict]:
        outcomes: list[dict] = []
        broker = self.engine.broker
        limit = max(self.strategy.warmup + 50, 300)
        for symbol in self.symbols:
            try:
                df = broker.fetch_ohlcv(symbol, self.timeframe, limit=limit)
                price = broker.fetch_price(symbol)
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not stop the loop
                log.warning("Market data error for %s: %s", symbol, exc)
                continue

            # Protective exits use the live price on every poll.
            self.engine.check_exits(symbol, price, price)

            closed = df.iloc[:-1]  # the last candle is still forming
            if closed.empty:
                continue
            bar_time = closed.index[-1]
            if self._last_bar.get(symbol) == bar_time:
                continue  # already evaluated this bar
            self._last_bar[symbol] = bar_time

            signal: Optional[Signal] = self.strategy.latest_signal(closed, symbol)
            if signal is None:
                continue
            atr_value = ta.atr(closed, self.atr_length).iloc[-1]
            outcome = self.engine.handle_signal(
                signal, atr=None if pd.isna(atr_value) else float(atr_value), now=utcnow()
            )
            log.info("Strategy signal %s -> %s", signal.action.value, outcome)
            outcomes.append(outcome)
        return outcomes

    def run_forever(self) -> None:
        log.info(
            "Strategy loop started: %s on %s every %ss",
            self.strategy.describe(),
            ", ".join(self.symbols),
            self.poll_interval,
        )
        while not self._stop.is_set():
            self.run_once()
            self._stop.wait(self.poll_interval)
        log.info("Strategy loop stopped")

    def stop(self) -> None:
        self._stop.set()
