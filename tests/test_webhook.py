import pytest
from fastapi.testclient import TestClient

from conftest import make_engine
from signalbot.webhook import create_app, normalize_symbol


@pytest.fixture
def client(broker):
    engine = make_engine(broker)
    return TestClient(create_app(engine, passphrase="s3cret")), engine


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("BTCUSDT", "BTC/USDT"),
        ("BINANCE:ETHUSDT", "ETH/USDT"),
        ("BTCUSDT.P", "BTC/USDT"),
        ("sol/usdt", "SOL/USDT"),
        ("BTC-USDC", "BTC/USDC"),
    ],
)
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected


def test_health(client):
    c, _ = client
    assert c.get("/health").json() == {"status": "ok"}


def test_rejects_bad_passphrase(client):
    c, engine = client
    r = c.post("/webhook", json={"passphrase": "nope", "symbol": "BTCUSDT", "action": "buy"})
    assert r.status_code == 401
    assert not engine.positions


def test_tradingview_alert_opens_position(client):
    c, engine = client
    r = c.post(
        "/webhook",
        json={"passphrase": "s3cret", "symbol": "BINANCE:BTCUSDT", "action": "buy", "price": 100},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "opened"
    assert "BTC/USDT" in engine.positions


def test_invalid_action_is_422(client):
    c, _ = client
    r = c.post("/webhook", json={"passphrase": "s3cret", "symbol": "BTCUSDT", "action": "moon"})
    assert r.status_code == 422


def test_status_requires_passphrase(client):
    c, _ = client
    assert c.get("/status").status_code == 401
    r = c.get("/status", headers={"X-Passphrase": "s3cret"})
    assert r.status_code == 200
    assert "equity" in r.json()
