"""Risk management: position sizing, stop/target placement and kill switches.

The risk manager is the single gate every entry must pass. It answers two
questions for each signal:

1. *Should we trade at all?*  (max open positions, daily loss limit, shorts)
2. *How big, and where are the exits?*  (fixed-fractional sizing from the
   stop distance, capped by a maximum position size)

Position size formula (fixed-fractional)::

    risk_amount = equity * risk_per_trade_pct / 100
    quantity    = risk_amount / |entry - stop_loss|

So a stop that is twice as far away gives half the size and the money at risk
stays constant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from signalbot.config import RiskConfig
from signalbot.models import Action, Side, Signal


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason: str = ""
    side: Optional[Side] = None
    quantity: float = 0.0
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None

    @classmethod
    def reject(cls, reason: str) -> RiskDecision:
        return cls(approved=False, reason=reason)


class RiskManager:
    def __init__(self, config: RiskConfig) -> None:
        self.config = config
        self._day: Optional[date] = None
        self._day_start_equity: float = 0.0

    # -- daily kill switch -------------------------------------------------
    def update_day(self, today: date, equity: float) -> None:
        """Reset the daily baseline when a new (UTC) trading day starts."""
        if self._day != today:
            self._day = today
            self._day_start_equity = equity

    def daily_loss_pct(self, equity: float) -> float:
        if not self._day_start_equity:
            return 0.0
        return max(0.0, (self._day_start_equity - equity) / self._day_start_equity * 100)

    def trading_halted(self, equity: float) -> bool:
        return self.daily_loss_pct(equity) >= self.config.daily_loss_limit_pct

    # -- entry evaluation --------------------------------------------------
    def evaluate(
        self,
        signal: Signal,
        price: float,
        equity: float,
        open_positions: int,
        atr: Optional[float] = None,
    ) -> RiskDecision:
        cfg = self.config
        if signal.action == Action.CLOSE:
            return RiskDecision.reject("close signals are not entries")
        if price <= 0 or equity <= 0:
            return RiskDecision.reject("invalid price or equity")
        side = Side.LONG if signal.action == Action.BUY else Side.SHORT
        if side == Side.SHORT and not cfg.allow_short:
            return RiskDecision.reject("short selling disabled")
        if open_positions >= cfg.max_open_positions:
            return RiskDecision.reject(f"max open positions ({cfg.max_open_positions}) reached")
        if self.trading_halted(equity):
            return RiskDecision.reject(
                f"daily loss limit hit ({self.daily_loss_pct(equity):.2f}% >= {cfg.daily_loss_limit_pct}%)"
            )

        stop = self._stop_loss(signal, side, price, atr)
        stop_distance = abs(price - stop)
        if stop_distance <= 0:
            return RiskDecision.reject("stop loss equals entry price")
        if (side == Side.LONG and stop >= price) or (side == Side.SHORT and stop <= price):
            return RiskDecision.reject("stop loss is on the wrong side of entry")

        take_profit = signal.take_profit or (
            price + stop_distance * cfg.take_profit_rr
            if side == Side.LONG
            else price - stop_distance * cfg.take_profit_rr
        )

        risk_amount = equity * cfg.risk_per_trade_pct / 100
        quantity = risk_amount / stop_distance
        max_quantity = equity * cfg.max_position_pct / 100 / price
        quantity = min(quantity, max_quantity)
        if quantity <= 0:
            return RiskDecision.reject("computed position size is zero")

        return RiskDecision(
            approved=True,
            side=side,
            quantity=quantity,
            stop_loss=stop,
            take_profit=take_profit,
            reason=f"risk {cfg.risk_per_trade_pct}% of equity, stop {stop_distance / price:.2%} away",
        )

    def _stop_loss(self, signal: Signal, side: Side, price: float, atr: Optional[float]) -> float:
        # Priority: explicit stop from the signal > ATR-based > fixed percent.
        if signal.stop_loss:
            return signal.stop_loss
        if atr and atr > 0:
            distance = atr * self.config.stop_loss_atr_mult
        else:
            distance = price * self.config.default_stop_loss_pct / 100
        return price - distance if side == Side.LONG else price + distance
