"""Event-driven backtester that reuses the production engine.

Instead of re-implementing trading rules in a vectorised shortcut, the
backtester pushes historical bars through the *same* `TradingEngine`,
`RiskManager` and `PaperBroker` used in paper/live trading. What you test is
what you run.

Execution model (documented so results can be trusted):

* Signals are computed on bar close and filled at that close (+ slippage).
* Stops / targets are checked on the following bars using high/low; if both
  are touched in one bar the stop is assumed to fill first (pessimistic).
* Fees are charged on entry and exit.
* Any position still open at the end is closed at the last close.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import pandas as pd

from signalbot import indicators as ta
from signalbot.brokers.paper import PaperBroker
from signalbot.config import PaperConfig, RiskConfig
from signalbot.data import timeframe_seconds
from signalbot.engine import TradingEngine
from signalbot.models import Action, Signal, Trade
from signalbot.risk import RiskManager
from signalbot.strategies.base import BUY, HOLD, Strategy


@dataclass
class BacktestResult:
    symbol: str
    strategy: str
    equity_curve: pd.Series
    trades: list[Trade]
    prices: pd.Series
    timeframe: str
    metrics: dict[str, float] = field(default_factory=dict)

    def trades_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "opened_at": t.opened_at,
                    "closed_at": t.closed_at,
                    "side": t.side.value,
                    "quantity": round(t.quantity, 8),
                    "entry": round(t.entry_price, 4),
                    "exit": round(t.exit_price, 4),
                    "pnl": round(t.pnl, 2),
                    "return_pct": round(t.return_pct, 2),
                    "fees": round(t.fees, 2),
                    "exit_reason": t.exit_reason,
                }
                for t in self.trades
            ]
        )

    def summary(self) -> str:
        m = self.metrics
        lines = [
            f"Backtest  {self.strategy} on {self.symbol} [{self.timeframe}]",
            f"Period    {self.equity_curve.index[0]:%Y-%m-%d} -> {self.equity_curve.index[-1]:%Y-%m-%d}"
            f" ({len(self.equity_curve)} bars)",
            "-" * 52,
            f"Start equity      {m['start_equity']:>14,.2f}",
            f"End equity        {m['end_equity']:>14,.2f}",
            f"Total return      {m['total_return_pct']:>13.2f}%",
            f"Buy & hold        {m['buy_hold_return_pct']:>13.2f}%",
            f"Max drawdown      {m['max_drawdown_pct']:>13.2f}%",
            f"Sharpe (ann.)     {m['sharpe']:>14.2f}",
            f"Trades            {int(m['trades']):>14d}",
            f"Win rate          {m['win_rate_pct']:>13.2f}%",
            f"Profit factor     {m['profit_factor']:>14.2f}",
            f"Avg trade         {m['avg_trade_pct']:>13.2f}%",
            f"Fees paid         {m['fees']:>14,.2f}",
        ]
        return "\n".join(lines)

    def plot(self, path: str) -> None:
        """Save a two-panel chart: price with trades, and equity vs buy & hold."""
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=(12, 7), sharex=True, gridspec_kw={"height_ratios": [3, 2]}
        )
        ax1.plot(self.prices.index, self.prices.values, color="#4b5563", lw=1, label="Close")
        for t in self.trades:
            color = "#16a34a" if t.pnl >= 0 else "#dc2626"
            ax1.plot([t.opened_at, t.closed_at], [t.entry_price, t.exit_price], color=color, lw=2)
            ax1.scatter([t.opened_at], [t.entry_price], marker="^", color="#2563eb", s=30, zorder=3)
            ax1.scatter([t.closed_at], [t.exit_price], marker="v", color=color, s=30, zorder=3)
        ax1.set_title(f"{self.symbol} · {self.strategy} · {self.timeframe}")
        ax1.set_ylabel("Price")
        ax1.grid(alpha=0.2)

        start = self.metrics["start_equity"]
        buy_hold = self.prices / self.prices.iloc[0] * start
        ax2.plot(self.equity_curve.index, self.equity_curve.values, color="#2563eb", lw=1.5, label="Strategy")
        ax2.plot(buy_hold.index, buy_hold.values, color="#9ca3af", lw=1, ls="--", label="Buy & hold")
        ax2.set_ylabel("Equity")
        ax2.legend(loc="upper left")
        ax2.grid(alpha=0.2)
        m = self.metrics
        ax2.set_title(
            f"Return {m['total_return_pct']:.1f}% · Max DD {m['max_drawdown_pct']:.1f}% · "
            f"Sharpe {m['sharpe']:.2f} · Win rate {m['win_rate_pct']:.0f}% · {int(m['trades'])} trades",
            fontsize=10,
        )
        fig.tight_layout()
        fig.savefig(path, dpi=120)
        plt.close(fig)


def compute_metrics(
    equity: pd.Series, trades: list[Trade], prices: pd.Series, timeframe: str
) -> dict[str, float]:
    start, end = float(equity.iloc[0]), float(equity.iloc[-1])
    returns = equity.pct_change().dropna()
    periods_per_year = 365 * 24 * 3600 / timeframe_seconds(timeframe)
    std = returns.std()
    sharpe = float(returns.mean() / std * math.sqrt(periods_per_year)) if std and std > 0 else 0.0
    drawdown = equity / equity.cummax() - 1
    wins = [t.pnl for t in trades if t.pnl > 0]
    losses = [t.pnl for t in trades if t.pnl <= 0]
    gross_loss = abs(sum(losses))
    return {
        "start_equity": start,
        "end_equity": end,
        "total_return_pct": (end / start - 1) * 100,
        "buy_hold_return_pct": (float(prices.iloc[-1]) / float(prices.iloc[0]) - 1) * 100,
        "max_drawdown_pct": float(drawdown.min()) * 100,
        "sharpe": sharpe,
        "trades": float(len(trades)),
        "win_rate_pct": len(wins) / len(trades) * 100 if trades else 0.0,
        "profit_factor": (sum(wins) / gross_loss) if gross_loss else (float("inf") if wins else 0.0),
        "avg_trade_pct": sum(t.return_pct for t in trades) / len(trades) if trades else 0.0,
        "fees": sum(t.fees for t in trades),
    }


class Backtester:
    def __init__(
        self,
        strategy: Strategy,
        risk: Optional[RiskConfig] = None,
        paper: Optional[PaperConfig] = None,
        atr_length: int = 14,
    ) -> None:
        self.strategy = strategy
        self.risk_config = risk or RiskConfig()
        self.paper_config = paper or PaperConfig()
        self.atr_length = atr_length

    def run(self, df: pd.DataFrame, symbol: str = "BTC/USDT", timeframe: str = "1h") -> BacktestResult:
        if len(df) < self.strategy.warmup:
            raise ValueError(f"Need at least {self.strategy.warmup} bars, got {len(df)}")
        broker = PaperBroker(
            starting_balance=self.paper_config.starting_balance,
            fee_pct=self.paper_config.fee_pct,
            slippage_pct=self.paper_config.slippage_pct,
        )
        engine = TradingEngine(broker, RiskManager(self.risk_config), symbols=[symbol])

        # Indicators are causal (no look-ahead), so computing them once over
        # the whole frame is equivalent to recomputing them bar by bar.
        signals = self.strategy.generate(df)
        atr_values = ta.atr(df, self.atr_length)

        equity: list[float] = []
        for ts, row, sig, atr_value in zip(
            df.index, df.itertuples(index=False), signals.to_numpy(), atr_values.to_numpy(), strict=True
        ):
            now: datetime = ts.to_pydatetime()
            # 1) Protective exits for positions opened on earlier bars.
            engine.check_exits(symbol, row.low, row.high, now=now)
            # 2) New signal evaluated on the bar close.
            broker.set_price(symbol, row.close)
            if sig != HOLD:
                signal = Signal(
                    symbol=symbol,
                    action=Action.BUY if sig == BUY else Action.SELL,
                    price=row.close,
                    source=f"backtest:{self.strategy.name}",
                    timestamp=now,
                )
                engine.handle_signal(signal, atr=None if math.isnan(atr_value) else float(atr_value), now=now)
            equity.append(broker.equity())

        if engine.positions:
            engine.close_all("end of data")
            equity[-1] = broker.equity()

        curve = pd.Series(equity, index=df.index, name="equity")
        result = BacktestResult(
            symbol=symbol,
            strategy=self.strategy.describe(),
            equity_curve=curve,
            trades=engine.trades,
            prices=df["close"],
            timeframe=timeframe,
        )
        result.metrics = compute_metrics(curve, engine.trades, df["close"], timeframe)
        return result
