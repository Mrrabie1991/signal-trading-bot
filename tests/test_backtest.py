import math

import pytest

from signalbot.backtest import Backtester
from signalbot.config import PaperConfig, RiskConfig
from signalbot.strategies import build_strategy


def run(ohlcv, name="ema_cross", **params):
    return Backtester(build_strategy(name, params), RiskConfig(), PaperConfig()).run(ohlcv)


def test_backtest_produces_metrics_and_trades(ohlcv, tmp_path):
    result = run(ohlcv)
    m = result.metrics
    assert m["trades"] == len(result.trades) > 0
    assert 0 <= m["win_rate_pct"] <= 100
    assert m["max_drawdown_pct"] <= 0
    assert len(result.equity_curve) == len(ohlcv)
    # Equity reconciles with the sum of trade PnL (everything is closed at the end).
    pnl = sum(t.pnl for t in result.trades)
    assert m["end_equity"] == pytest.approx(m["start_equity"] + pnl)
    assert "Total return" in result.summary()
    out = tmp_path / "chart.png"
    result.plot(str(out))
    assert out.stat().st_size > 10_000
    assert list(result.trades_frame().columns)[:3] == ["opened_at", "closed_at", "side"]


def test_backtest_is_deterministic(ohlcv):
    a, b = run(ohlcv), run(ohlcv)
    assert a.metrics == b.metrics


def test_no_trades_flat_equity(ohlcv):
    result = run(ohlcv, "rsi_reversion", oversold=1, overbought=99)
    assert result.metrics["trades"] == 0
    assert result.metrics["total_return_pct"] == 0
    assert not math.isnan(result.metrics["sharpe"])


def test_too_little_data(ohlcv):
    with pytest.raises(ValueError):
        run(ohlcv.iloc[:10])
