import pytest

from signalbot.brokers import PaperBroker


def test_long_round_trip_with_fees_and_slippage():
    b = PaperBroker(10_000, fee_pct=0.1, slippage_pct=0.1)
    b.set_price("X", 100)
    buy = b.market_order("X", "buy", 10)
    assert buy.price == pytest.approx(100.1)
    assert buy.fee == pytest.approx(100.1 * 10 * 0.001)
    b.set_price("X", 110)
    sell = b.market_order("X", "sell", 10, reduce_only=True)
    assert sell.price == pytest.approx(109.89)
    expected = 10_000 + (109.89 - 100.1) * 10 - buy.fee - sell.fee
    assert b.balance == pytest.approx(expected)
    assert b.position_quantity("X") == 0
    assert b.equity() == pytest.approx(expected)


def test_short_profit_when_price_falls():
    b = PaperBroker(1_000, fee_pct=0, slippage_pct=0)
    b.set_price("X", 50)
    b.market_order("X", "sell", 2)
    b.set_price("X", 40)
    assert b.equity() == pytest.approx(1_020)
    b.market_order("X", "buy", 2, reduce_only=True)
    assert b.balance == pytest.approx(1_020)


def test_exit_at_explicit_price():
    b = PaperBroker(1_000, fee_pct=0, slippage_pct=0)
    b.set_price("X", 100)
    b.market_order("X", "buy", 1)
    fill = b.market_order("X", "sell", 1, reduce_only=True, price=95)
    assert fill.price == 95
    assert b.balance == pytest.approx(995)


def test_reduce_only_cannot_open_or_grow():
    b = PaperBroker(1_000)
    b.set_price("X", 100)
    with pytest.raises(ValueError):
        b.market_order("X", "sell", 1, reduce_only=True)
    b.market_order("X", "buy", 1)
    with pytest.raises(ValueError):
        b.market_order("X", "buy", 1, reduce_only=True)
    # Oversized reduce-only orders are clipped to the position size.
    order = b.market_order("X", "sell", 5, reduce_only=True)
    assert order.quantity == pytest.approx(1)


def test_state_round_trip():
    b = PaperBroker(1_000, fee_pct=0, slippage_pct=0)
    b.set_price("X", 10)
    b.market_order("X", "buy", 3)
    clone = PaperBroker(0)
    clone.load_state(b.to_state())
    assert clone.balance == b.balance
    assert clone.position_quantity("X") == 3


def test_invalid_orders():
    b = PaperBroker(1_000)
    b.set_price("X", 1)
    with pytest.raises(ValueError):
        b.market_order("X", "hold", 1)
    with pytest.raises(ValueError):
        b.market_order("X", "buy", 0)
    with pytest.raises(LookupError):
        b.market_order("Y", "buy", 1)
