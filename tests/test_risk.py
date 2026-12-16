from datetime import date

import pytest

from signalbot.config import RiskConfig
from signalbot.models import Action, Side, Signal
from signalbot.risk import RiskManager


def sig(action=Action.BUY, **kw):
    return Signal(symbol="BTC/USDT", action=action, **kw)


def test_fixed_fractional_sizing_with_atr():
    rm = RiskManager(
        RiskConfig(risk_per_trade_pct=1, stop_loss_atr_mult=2, take_profit_rr=2, max_position_pct=100)
    )
    d = rm.evaluate(sig(), price=100, equity=10_000, open_positions=0, atr=2.5)
    assert d.approved
    assert d.stop_loss == pytest.approx(95)  # 100 - 2 * 2.5
    assert d.take_profit == pytest.approx(110)  # 2R
    assert d.quantity == pytest.approx(100 / 5)  # $100 risk / $5 stop distance
    # Money lost at the stop equals exactly the configured risk.
    assert d.quantity * (100 - d.stop_loss) == pytest.approx(100)


def test_position_cap_limits_size():
    rm = RiskManager(RiskConfig(risk_per_trade_pct=5, max_position_pct=10))
    d = rm.evaluate(sig(), price=100, equity=10_000, open_positions=0, atr=0.1)
    assert d.quantity == pytest.approx(10)  # 10% of 10k / 100


def test_signal_stop_and_target_take_priority():
    rm = RiskManager(RiskConfig(max_position_pct=100))
    d = rm.evaluate(sig(stop_loss=90, take_profit=130), 100, 10_000, 0, atr=1)
    assert (d.stop_loss, d.take_profit) == (90, 130)


def test_percent_stop_without_atr():
    rm = RiskManager(RiskConfig(default_stop_loss_pct=2))
    d = rm.evaluate(sig(), 100, 10_000, 0)
    assert d.stop_loss == pytest.approx(98)


def test_rejections():
    rm = RiskManager(RiskConfig(max_open_positions=1))
    assert not rm.evaluate(sig(Action.SELL), 100, 10_000, 0).approved  # shorts disabled
    assert not rm.evaluate(sig(), 100, 10_000, 1).approved  # max positions
    assert not rm.evaluate(sig(stop_loss=105), 100, 10_000, 0).approved  # wrong-side stop
    assert not rm.evaluate(sig(Action.CLOSE), 100, 10_000, 0).approved


def test_short_levels_mirror_long():
    rm = RiskManager(RiskConfig(allow_short=True, max_position_pct=100))
    d = rm.evaluate(sig(Action.SELL), 100, 10_000, 0, atr=2.5)
    assert d.side == Side.SHORT
    assert d.stop_loss == pytest.approx(105)
    assert d.take_profit == pytest.approx(90)


def test_daily_loss_kill_switch_resets_next_day():
    rm = RiskManager(RiskConfig(daily_loss_limit_pct=5))
    rm.update_day(date(2025, 1, 1), 10_000)
    assert not rm.trading_halted(9_600)
    assert rm.trading_halted(9_500)
    assert not rm.evaluate(sig(), 100, 9_400, 0).approved
    rm.update_day(date(2025, 1, 2), 9_400)
    assert rm.evaluate(sig(), 100, 9_400, 0).approved
