from conftest import make_engine
from signalbot.brokers import PaperBroker
from signalbot.cli import main, parse_params
from signalbot.data import load_csv, synthetic_ohlcv
from signalbot.runner import StrategyRunner
from signalbot.strategies import build_strategy


class FakeMarket:
    """Serves a growing slice of synthetic candles, like a live exchange."""

    def __init__(self, df):
        self.df = df
        self.cursor = 100

    def fetch_ohlcv(self, symbol, timeframe, limit=300):
        window = self.df.iloc[max(0, self.cursor - limit) : self.cursor]
        return [
            [int(ts.timestamp() * 1000), r.open, r.high, r.low, r.close, r.volume]
            for ts, r in zip(window.index, window.itertuples(index=False), strict=True)
        ]

    def fetch_ticker(self, symbol):
        return {"last": float(self.df["close"].iloc[self.cursor - 1])}


def test_runner_trades_on_closed_bars_only():
    df = synthetic_ohlcv(bars=800, seed=3)
    market = FakeMarket(df)
    broker = PaperBroker(10_000, market_data=market)
    engine = make_engine(broker)
    runner = StrategyRunner(
        engine, build_strategy("ema_cross", {"fast": 5, "slow": 20}), ["BTC/USDT"], "1h", poll_interval=5
    )
    outcomes = []
    for _ in range(600):
        outcomes += runner.run_once()
        # Polling twice on the same bar must not re-trigger the signal.
        assert runner.run_once() == []
        market.cursor += 1
    statuses = {o["status"] for o in outcomes}
    assert "opened" in statuses
    assert len(engine.trades) > 0


def test_runner_survives_market_errors():
    class Broken:
        def fetch_ohlcv(self, *a, **k):
            raise ConnectionError("exchange down")

        def fetch_ticker(self, *a, **k):
            raise ConnectionError("exchange down")

    engine = make_engine(PaperBroker(1_000, market_data=Broken()))
    runner = StrategyRunner(engine, build_strategy("ema_cross"), ["BTC/USDT"], "1h")
    assert runner.run_once() == []


def test_parse_params():
    assert parse_params(["fast=9", "multiplier=2.5", "name=x"]) == {"fast": 9, "multiplier": 2.5, "name": "x"}


def test_cli_gen_data_and_backtest(tmp_path, capsys):
    data = tmp_path / "d.csv"
    assert main(["gen-data", "--out", str(data), "--bars", "800"]) == 0
    assert len(load_csv(data)) == 800
    chart, trades = tmp_path / "c.png", tmp_path / "t.csv"
    code = main(
        [
            "backtest",
            "--data",
            str(data),
            "--strategy",
            "supertrend",
            "-p",
            "multiplier=2.5",
            "--plot",
            str(chart),
            "--trades",
            str(trades),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "supertrend(length=10, multiplier=2.5)" in out
    assert chart.exists() and trades.exists()


def test_cli_strategies_and_errors(capsys):
    assert main(["strategies"]) == 0
    assert "ema_cross" in capsys.readouterr().out
    assert main(["backtest", "--data", "missing.csv"]) == 2
