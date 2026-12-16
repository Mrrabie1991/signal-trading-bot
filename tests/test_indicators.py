import numpy as np
import pandas as pd
import pytest

from signalbot import indicators as ta


def test_ema_matches_manual_formula():
    s = pd.Series([1.0, 2, 3, 4, 5, 6])
    out = ta.ema(s, 3)
    alpha = 2 / 4
    manual = [1.0]
    for x in s[1:]:
        manual.append(alpha * x + (1 - alpha) * manual[-1])
    assert np.isnan(out.iloc[1])  # warm-up
    assert out.iloc[-1] == pytest.approx(manual[-1])


def test_rsi_bounds_and_extremes(ohlcv):
    r = ta.rsi(ohlcv["close"]).dropna()
    assert r.between(0, 100).all()
    rising = pd.Series(np.arange(1, 50, dtype=float))
    assert ta.rsi(rising, 14).iloc[-1] == 100
    falling = rising[::-1].reset_index(drop=True)
    assert ta.rsi(falling, 14).iloc[-1] == pytest.approx(0)


def test_atr_is_positive(ohlcv):
    a = ta.atr(ohlcv).dropna()
    assert (a > 0).all()


def test_supertrend_follows_trend():
    up = np.linspace(100, 200, 100)
    down = np.linspace(200, 100, 100)
    close = np.concatenate([up, down])
    df = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close})
    st = ta.supertrend(df, 10, 3)
    assert st["direction"].iloc[90] == 1
    assert st["direction"].iloc[-1] == -1


def test_crossover_and_crossunder():
    a = pd.Series([1, 2, 3, 2, 1], dtype=float)
    b = pd.Series([2, 2, 2, 2, 2], dtype=float)
    assert ta.crossover(a, b).tolist() == [False, False, True, False, False]
    assert ta.crossunder(a, b).tolist() == [False, False, False, False, True]


def test_macd_columns(ohlcv):
    m = ta.macd(ohlcv["close"])
    assert list(m.columns) == ["macd", "signal", "hist"]
    assert (m["hist"] - (m["macd"] - m["signal"])).abs().max() < 1e-9
