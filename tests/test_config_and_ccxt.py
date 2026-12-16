import pytest

from signalbot.brokers.ccxt_broker import CcxtBroker, OrderRejected
from signalbot.config import ExchangeConfig, load_config


def test_env_placeholders(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_TOKEN", "abc")
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(
        "symbols: [ETH/USDT]\n"
        "telegram:\n  enabled: true\n  bot_token: ${TG_TOKEN}\n  chat_id: ${TG_CHAT:-42}\n"
    )
    cfg = load_config(cfg_file)
    assert cfg.mode == "paper"
    assert cfg.symbols == ["ETH/USDT"]
    assert cfg.telegram.bot_token == "abc"
    assert cfg.telegram.chat_id == "42"


def test_live_mode_requires_keys(tmp_path):
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text("mode: live\n")
    with pytest.raises(ValueError, match="Live mode requires"):
        load_config(cfg_file)


class FakeExchange:
    """Minimal stand-in for a ccxt client."""

    def __init__(self):
        self.markets = {"BTC/USDT": {}}
        self.orders = []

    def load_markets(self):
        return self.markets

    def market(self, symbol):
        return {"limits": {"amount": {"min": 0.001}, "cost": {"min": 5}}}

    def amount_to_precision(self, symbol, amount):
        return f"{amount:.3f}"

    def fetch_ticker(self, symbol):
        return {"last": 50_000.0}

    def fetch_balance(self):
        return {"total": {"USDT": 1_000.0, "BTC": 0.01}}

    def create_order(self, symbol, type_, side, amount, price, params):
        self.orders.append((symbol, type_, side, amount, params))
        return {"id": "1", "average": 50_010.0, "filled": amount, "status": "closed", "fee": {"cost": 0.5}}


def test_ccxt_broker_rounds_and_sends_market_order():
    fake = FakeExchange()
    broker = CcxtBroker(ExchangeConfig(market_type="future"), client=fake)
    result = broker.market_order("BTC/USDT", "sell", 0.012345, reduce_only=True)
    assert fake.orders[0] == ("BTC/USDT", "market", "sell", 0.012, {"reduceOnly": True})
    assert result.price == 50_010.0 and result.fee == 0.5


def test_ccxt_broker_rejects_below_minimum():
    broker = CcxtBroker(ExchangeConfig(), client=FakeExchange())
    with pytest.raises(OrderRejected):
        broker.market_order("BTC/USDT", "buy", 0.0001)


def test_ccxt_spot_equity_includes_assets():
    broker = CcxtBroker(ExchangeConfig(), client=FakeExchange())
    assert broker.equity() == pytest.approx(1_000 + 0.01 * 50_000)
