"""Strategy registry."""

from __future__ import annotations

from typing import Any

from signalbot.strategies.base import BUY, HOLD, SELL, Strategy
from signalbot.strategies.builtin import EmaCross, MacdTrend, RsiReversion, SupertrendFollow

STRATEGIES: dict[str, type[Strategy]] = {
    cls.name: cls for cls in (EmaCross, RsiReversion, SupertrendFollow, MacdTrend)
}


def build_strategy(name: str, params: dict[str, Any] | None = None) -> Strategy:
    try:
        cls = STRATEGIES[name]
    except KeyError as exc:
        available = ", ".join(sorted(STRATEGIES))
        raise ValueError(f"Unknown strategy {name!r}. Available: {available}") from exc
    return cls(**(params or {}))


__all__ = ["BUY", "HOLD", "SELL", "STRATEGIES", "Strategy", "build_strategy"]
