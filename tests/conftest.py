from datetime import datetime, timezone

import pytest

from signalbot.brokers import PaperBroker
from signalbot.config import RiskConfig
from signalbot.data import synthetic_ohlcv
from signalbot.engine import TradingEngine
from signalbot.notifiers import MemoryNotifier
from signalbot.risk import RiskManager

NOW = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
def ohlcv():
    return synthetic_ohlcv(bars=600, seed=1)


@pytest.fixture
def broker():
    b = PaperBroker(starting_balance=10_000, fee_pct=0.1, slippage_pct=0.0)
    b.set_price("BTC/USDT", 100.0)
    return b


@pytest.fixture
def notifier():
    return MemoryNotifier()


def make_engine(broker, notifier=None, **risk):
    return TradingEngine(
        broker,
        RiskManager(RiskConfig(**risk)),
        notifier=notifier,
        symbols=["BTC/USDT", "ETH/USDT"],
        clock=lambda: NOW,
    )


@pytest.fixture
def engine(broker, notifier):
    return make_engine(broker, notifier)
