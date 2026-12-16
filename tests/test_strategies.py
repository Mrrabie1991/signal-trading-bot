import numpy as np
import pytest

from signalbot.models import Action
from signalbot.strategies import STRATEGIES, build_strategy


@pytest.mark.parametrize("name", sorted(STRATEGIES))
def test_strategy_outputs_valid_signals(name, ohlcv):
    sig = build_strategy(name).generate(ohlcv)
    assert len(sig) == len(ohlcv)
    assert set(sig.unique()) <= {-1, 0, 1}


@pytest.mark.parametrize("name", sorted(STRATEGIES))
def test_no_lookahead(name, ohlcv):
    """Signals on a truncated history must equal the prefix of the full run."""
    strat = build_strategy(name)
    full = strat.generate(ohlcv)
    cut = 400
    partial = strat.generate(ohlcv.iloc[:cut])
    assert partial.tolist() == full.iloc[:cut].tolist()


def test_unknown_strategy_and_param():
    with pytest.raises(ValueError, match="Unknown strategy"):
        build_strategy("magic")
    with pytest.raises(ValueError, match="unknown parameter"):
        build_strategy("ema_cross", {"speed": 3})


def test_latest_signal_uses_last_bar(ohlcv):
    strat = build_strategy("ema_cross", {"fast": 5, "slow": 20})
    sig = strat.generate(ohlcv).to_numpy()
    position = int(np.flatnonzero(sig)[0])
    result = strat.latest_signal(ohlcv.iloc[: position + 1], "BTC/USDT")
    assert result is not None
    assert result.action == (Action.BUY if sig[position] == 1 else Action.SELL)
    assert result.price == ohlcv["close"].iloc[position]
    # A bar without a signal yields None.
    quiet = int(np.flatnonzero(sig == 0)[-1])
    assert strat.latest_signal(ohlcv.iloc[: quiet + 1], "BTC/USDT") is None
