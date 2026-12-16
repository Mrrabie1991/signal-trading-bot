"""Trading engine: the single place where signals become orders.

Signal sources (TradingView webhooks, built-in strategies, the backtester)
all call `TradingEngine.handle_signal`, which guarantees that every trade —
simulated or real — goes through the same risk checks and bookkeeping.

The engine is thread-safe (a re-entrant lock wraps every state change) so the
webhook server and the strategy loop can run side by side.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from signalbot.brokers.base import Broker
from signalbot.brokers.paper import PaperBroker
from signalbot.models import Action, Position, Side, Signal, Trade, utcnow
from signalbot.notifiers import Notifier, NullNotifier
from signalbot.risk import RiskManager

log = logging.getLogger(__name__)


class TradingEngine:
    def __init__(
        self,
        broker: Broker,
        risk: RiskManager,
        notifier: Optional[Notifier] = None,
        symbols: Optional[Iterable[str]] = None,
        state_file: Optional[str | Path] = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.broker = broker
        self.risk = risk
        self.notifier = notifier or NullNotifier()
        self.symbols = set(symbols) if symbols else None
        self.state_file = Path(state_file) if state_file else None
        self.clock = clock
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self._lock = threading.RLock()
        self._load_state()

    # ------------------------------------------------------------------ API
    def handle_signal(
        self, signal: Signal, atr: Optional[float] = None, now: Optional[datetime] = None
    ) -> dict[str, Any]:
        """Apply a signal and return a small JSON-friendly outcome report."""
        now = now or self.clock()
        with self._lock:
            if self.symbols is not None and signal.symbol not in self.symbols:
                return self._outcome("rejected", signal, f"symbol {signal.symbol} not allowed")

            current = self.positions.get(signal.symbol)
            closed: Optional[Trade] = None

            if signal.action == Action.CLOSE:
                if current is None:
                    return self._outcome("ignored", signal, "no open position")
                closed = self.close_position(signal.symbol, "signal", now=now)
                return self._outcome("closed", signal, f"pnl {closed.pnl:+.2f}")

            wanted = Side.LONG if signal.action == Action.BUY else Side.SHORT
            if current is not None:
                if current.side == wanted:
                    return self._outcome("ignored", signal, f"already {wanted.value}")
                closed = self.close_position(signal.symbol, "reverse signal", now=now)
                if wanted == Side.SHORT and not self.risk.config.allow_short:
                    return self._outcome("closed", signal, f"pnl {closed.pnl:+.2f}")

            if wanted == Side.SHORT and not self.risk.config.allow_short:
                return self._outcome("ignored", signal, "short selling disabled, nothing to close")

            return self._open(signal, wanted, atr, now, closed)

    def check_exits(
        self, symbol: str, low: float, high: float, now: Optional[datetime] = None
    ) -> Optional[Trade]:
        """Close the position if a stop loss or take profit level was touched."""
        with self._lock:
            position = self.positions.get(symbol)
            if position is None:
                return None
            hit = position.exit_trigger(low, high)
            if hit is None:
                return None
            reason, level = hit
            return self.close_position(symbol, reason, price=level, now=now)

    def close_position(
        self,
        symbol: str,
        reason: str,
        price: Optional[float] = None,
        now: Optional[datetime] = None,
    ) -> Trade:
        with self._lock:
            position = self.positions.pop(symbol)
            side = "sell" if position.side == Side.LONG else "buy"
            order = self.broker.market_order(symbol, side, position.quantity, reduce_only=True, price=price)
            direction = 1 if position.side == Side.LONG else -1
            gross = (order.price - position.entry_price) * order.quantity * direction
            fees = position.entry_fee + order.fee
            trade = Trade(
                symbol=symbol,
                side=position.side,
                quantity=order.quantity,
                entry_price=position.entry_price,
                exit_price=order.price,
                pnl=gross - fees,
                fees=fees,
                opened_at=position.opened_at,
                closed_at=now or self.clock(),
                exit_reason=reason,
            )
            self.trades.append(trade)
            emoji = "✅" if trade.pnl >= 0 else "🔻"
            self.notifier.send(
                f"{emoji} *Closed {position.side.value.upper()}* `{symbol}`\n"
                f"Exit: {order.price:,.4f} ({reason})\n"
                f"PnL: *{trade.pnl:+,.2f}* ({trade.return_pct:+.2f}%)"
            )
            log.info("Closed %s %s pnl=%.2f reason=%s", position.side.value, symbol, trade.pnl, reason)
            self._save_state()
            return trade

    def close_all(self, reason: str = "manual") -> list[Trade]:
        with self._lock:
            return [self.close_position(s, reason) for s in list(self.positions)]

    def status(self) -> dict[str, Any]:
        with self._lock:
            realized = sum(t.pnl for t in self.trades)
            wins = sum(1 for t in self.trades if t.pnl > 0)
            return {
                "broker": self.broker.name,
                "equity": round(self.broker.equity(), 2),
                "open_positions": [
                    {**asdict(p), "side": p.side.value, "opened_at": p.opened_at.isoformat()}
                    for p in self.positions.values()
                ],
                "closed_trades": len(self.trades),
                "realized_pnl": round(realized, 2),
                "win_rate": round(wins / len(self.trades) * 100, 1) if self.trades else None,
                "trading_halted": self.risk.trading_halted(self.broker.equity()),
            }

    # ------------------------------------------------------------- internals
    def _open(
        self,
        signal: Signal,
        side: Side,
        atr: Optional[float],
        now: datetime,
        closed: Optional[Trade],
    ) -> dict[str, Any]:
        price = self.broker.fetch_price(signal.symbol)
        equity = self.broker.equity()
        self.risk.update_day(now.date(), equity)
        decision = self.risk.evaluate(signal, price, equity, len(self.positions), atr)
        if not decision.approved:
            self.notifier.send(
                f"⛔ Signal `{signal.symbol}` {signal.action.value} rejected: {decision.reason}"
            )
            status = "closed" if closed else "rejected"
            return self._outcome(status, signal, decision.reason)

        quantity = self.broker.normalize_quantity(signal.symbol, decision.quantity)
        if quantity <= 0:
            return self._outcome("rejected", signal, "quantity rounds to zero")
        order = self.broker.market_order(signal.symbol, "buy" if side == Side.LONG else "sell", quantity)
        position = Position(
            symbol=signal.symbol,
            side=side,
            quantity=order.quantity,
            entry_price=order.price,
            stop_loss=decision.stop_loss,
            take_profit=decision.take_profit,
            opened_at=now,
            entry_fee=order.fee,
        )
        self.positions[signal.symbol] = position
        self.notifier.send(
            f"🚀 *Opened {side.value.upper()}* `{signal.symbol}`\n"
            f"Entry: {order.price:,.4f} · Qty: {order.quantity:.6f}\n"
            f"SL: {decision.stop_loss:,.4f} · TP: {decision.take_profit:,.4f}\n"
            f"Source: {signal.source}"
        )
        log.info(
            "Opened %s %s qty=%.6f @ %.4f SL=%.4f TP=%.4f (%s)",
            side.value,
            signal.symbol,
            order.quantity,
            order.price,
            decision.stop_loss,
            decision.take_profit,
            signal.source,
        )
        self._save_state()
        detail = f"{side.value} {order.quantity:.6f} @ {order.price:.4f}"
        return self._outcome("reversed" if closed else "opened", signal, detail)

    @staticmethod
    def _outcome(status: str, signal: Signal, detail: str) -> dict[str, Any]:
        if status in ("rejected", "ignored"):
            log.info("Signal %s %s %s: %s", signal.symbol, signal.action.value, status, detail)
        return {"status": status, "symbol": signal.symbol, "action": signal.action.value, "detail": detail}

    # --------------------------------------------------------- persistence
    def _save_state(self) -> None:
        if not self.state_file:
            return
        state: dict[str, Any] = {
            "positions": [
                {**asdict(p), "side": p.side.value, "opened_at": p.opened_at.isoformat()}
                for p in self.positions.values()
            ],
        }
        if isinstance(self.broker, PaperBroker):
            state["paper"] = self.broker.to_state()
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)  # atomic on POSIX: no half-written state

    def _load_state(self) -> None:
        if not self.state_file or not self.state_file.is_file():
            return
        state = json.loads(self.state_file.read_text(encoding="utf-8"))
        for raw in state.get("positions", []):
            raw["side"] = Side(raw["side"])
            raw["opened_at"] = datetime.fromisoformat(raw["opened_at"])
            self.positions[raw["symbol"]] = Position(**raw)
        if isinstance(self.broker, PaperBroker) and "paper" in state:
            self.broker.load_state(state["paper"])
        log.info("Restored %d open position(s) from %s", len(self.positions), self.state_file)
