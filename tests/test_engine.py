import pytest

from conftest import NOW, make_engine
from signalbot.brokers import PaperBroker
from signalbot.config import RiskConfig
from signalbot.engine import TradingEngine
from signalbot.models import Action, Side, Signal
from signalbot.risk import RiskManager


def s(action, symbol="BTC/USDT", **kw):
    return Signal(symbol=symbol, action=action, **kw)


def test_buy_opens_long_with_stops(engine, notifier):
    out = engine.handle_signal(s(Action.BUY), atr=2.0)
    assert out["status"] == "opened"
    pos = engine.positions["BTC/USDT"]
    assert pos.side == Side.LONG
    assert pos.stop_loss == pytest.approx(96)
    assert pos.take_profit == pytest.approx(108)
    assert "Opened LONG" in notifier.messages[-1]


def test_duplicate_buy_is_ignored(engine):
    engine.handle_signal(s(Action.BUY))
    assert engine.handle_signal(s(Action.BUY))["status"] == "ignored"
    assert len(engine.positions) == 1


def test_sell_closes_long_when_shorts_disabled(engine, broker):
    engine.handle_signal(s(Action.BUY))
    broker.set_price("BTC/USDT", 110)
    out = engine.handle_signal(s(Action.SELL))
    assert out["status"] == "closed"
    assert not engine.positions
    assert engine.trades[0].pnl > 0
    assert engine.handle_signal(s(Action.SELL))["status"] == "ignored"


def test_reverse_into_short_when_allowed(broker):
    eng = make_engine(broker, allow_short=True)
    eng.handle_signal(s(Action.BUY))
    out = eng.handle_signal(s(Action.SELL))
    assert out["status"] == "reversed"
    assert eng.positions["BTC/USDT"].side == Side.SHORT
    assert len(eng.trades) == 1


def test_stop_loss_and_take_profit(engine):
    engine.handle_signal(s(Action.BUY), atr=2.0)  # SL 96 / TP 108
    assert engine.check_exits("BTC/USDT", low=97, high=105) is None
    trade = engine.check_exits("BTC/USDT", low=95, high=101)
    assert trade.exit_reason == "stop_loss"
    assert trade.exit_price == pytest.approx(96)
    engine.handle_signal(s(Action.BUY), atr=2.0)
    trade = engine.check_exits("BTC/USDT", low=99, high=109)
    assert trade.exit_reason == "take_profit"


def test_loss_at_stop_equals_risk_plus_fees(broker):
    eng = make_engine(broker, risk_per_trade_pct=1, max_position_pct=100)
    eng.handle_signal(s(Action.BUY), atr=2.0)
    trade = eng.check_exits("BTC/USDT", low=90, high=100)
    assert trade.pnl == pytest.approx(-100 - trade.fees)


def test_symbol_allowlist(engine):
    assert engine.handle_signal(s(Action.BUY, symbol="DOGE/USDT"))["status"] == "rejected"


def test_close_signal(engine):
    assert engine.handle_signal(s(Action.CLOSE))["status"] == "ignored"
    engine.handle_signal(s(Action.BUY))
    assert engine.handle_signal(s(Action.CLOSE))["status"] == "closed"


def test_status_report(engine):
    engine.handle_signal(s(Action.BUY))
    st = engine.status()
    assert st["broker"] == "paper"
    assert len(st["open_positions"]) == 1
    assert st["open_positions"][0]["side"] == "long"


def test_state_is_persisted_and_restored(tmp_path):
    state = tmp_path / "state.json"
    b1 = PaperBroker(10_000, fee_pct=0, slippage_pct=0)
    b1.set_price("BTC/USDT", 100)
    e1 = TradingEngine(b1, RiskManager(RiskConfig()), state_file=state, clock=lambda: NOW)
    e1.handle_signal(s(Action.BUY), atr=2.0)

    b2 = PaperBroker(10_000)
    b2.set_price("BTC/USDT", 100)
    e2 = TradingEngine(b2, RiskManager(RiskConfig()), state_file=state)
    restored = e2.positions["BTC/USDT"]
    assert restored.stop_loss == pytest.approx(96)
    assert b2.position_quantity("BTC/USDT") == pytest.approx(restored.quantity)
