# Signal Trading Bot

[![CI](https://github.com/Mrrabie1991/signal-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/Mrrabie1991/signal-trading-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Tests](https://img.shields.io/badge/tests-63%20passed-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-87%25-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Exchanges](https://img.shields.io/badge/exchanges-100%2B%20via%20ccxt-orange)

**A production-style crypto trading bot that turns chart signals into risk-managed orders.**

Signals can come from **TradingView alerts** (webhook) or from **built-in indicator
strategies** (Supertrend, EMA cross, RSI, MACD). Every signal passes through the same
risk manager, then is executed on **100+ exchanges via [ccxt](https://github.com/ccxt/ccxt)**
or in a safe **paper-trading** mode. You get **Telegram alerts** for every trade and a
**backtester that runs the exact same engine** as live trading.

> 🇮🇷 راهنمای فارسی: [README.fa.md](README.fa.md)

![Backtest chart](docs/images/backtest_supertrend.png)

<sub>Backtest of the Supertrend strategy on the bundled **synthetic** dataset (see
[Backtest results](#backtest-results)).</sub>

---

## Features

| Area | What you get |
|---|---|
| **Signal sources** | TradingView webhook (`/webhook`), built-in indicator strategies, or both at once |
| **Strategies** | Supertrend, EMA cross, RSI mean reversion, MACD + EMA-200 trend filter. Add your own in ~20 lines |
| **Risk management** | Fixed-fractional sizing (risk 1% per trade), ATR-based stop loss, R:R take profit, max position size, max open positions, **daily loss kill switch** |
| **Execution** | Paper trading by default · live trading on Binance, Bybit, OKX, KuCoin… via ccxt · testnet/sandbox support · precision & min-notional checks · `reduceOnly` closes on futures |
| **Backtesting** | Event-driven, uses the production engine, fees + slippage, pessimistic stop handling, metrics (return, max DD, Sharpe, win rate, profit factor) + PNG chart + trades CSV |
| **Notifications** | Telegram messages on start, entries, exits and rejected signals |
| **Reliability** | Thread-safe engine, state persisted to disk (open positions survive restarts), graceful shutdown, notifier errors never crash the bot |
| **Security** | Passphrase check with constant-time compare, symbol allow-list, strict payload validation, secrets only from `.env`, non-root Docker user |
| **Quality** | 63 tests (87% coverage), look-ahead-bias test for every strategy, ruff lint, GitHub Actions CI on Python 3.10–3.13 |

## Architecture

```mermaid
flowchart LR
    TV[TradingView alert] -->|HTTP POST JSON| WH[Webhook server<br/>FastAPI]
    EX[(Exchange candles)] --> SR[Strategy runner<br/>indicators]
    WH --> EN{{Trading engine}}
    SR --> EN
    EN --> RM[Risk manager<br/>size · SL · TP · kill switch]
    RM --> EN
    EN --> BR[Broker]
    BR --> PB[Paper broker<br/>fees · slippage]
    BR --> CB[ccxt broker<br/>100+ exchanges]
    EN --> TG[Telegram notifier]
    EN --> ST[(state.json)]
    BT[Backtester] -->|historical bars| EN
```

The key design decision: **every signal source calls the same `TradingEngine.handle_signal`**.
The backtester does not have its own simplified trading logic — it pushes historical
bars through the real engine with a `PaperBroker`. What you backtest is what you run.

## Quick start

```bash
git clone https://github.com/Mrrabie1991/signal-trading-bot.git
cd signal-trading-bot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 1. Run the tests
pytest

# 2. Backtest offline on the bundled synthetic data
signalbot backtest --data examples/data/synthetic_btc_1h.csv \
    --strategy supertrend --plot reports/backtest.png --trades reports/trades.csv

# 3. Backtest on real exchange history (needs internet)
signalbot backtest --fetch --symbol ETH/USDT --timeframe 4h --since 2024-01-01 \
    --strategy ema_cross -p fast=9 -p slow=21 --plot reports/eth.png
```

### Run the bot (paper mode)

```bash
cp config/config.example.yaml config/config.yaml
cp .env.example .env            # set WEBHOOK_PASSPHRASE, Telegram token, API keys

signalbot run   --config config/config.yaml                 # indicator strategy loop
signalbot serve --config config/config.yaml                 # TradingView webhook server
signalbot serve --config config/config.yaml --with-strategy # both
```

### Docker

```bash
cp config/config.example.yaml config/config.yaml && cp .env.example .env
docker compose up -d --build
docker compose logs -f
```

## CLI

| Command | Description |
|---|---|
| `signalbot backtest` | Backtest on CSV (`--data`), exchange history (`--fetch`) or synthetic data |
| `signalbot run` | Poll the exchange and trade the configured indicator strategy |
| `signalbot serve` | Start the webhook server (`--with-strategy` to also run the strategy loop) |
| `signalbot strategies` | List strategies and their default parameters |
| `signalbot gen-data` | Generate synthetic OHLCV for offline demos |

## TradingView integration

1. Add [`examples/tradingview/supertrend_alerts.pine`](examples/tradingview/supertrend_alerts.pine) to a chart (or use your own strategy/indicator).
2. Create an alert, tick **Webhook URL** and enter `https://<your-server>/webhook`.
3. Use this message (see [`alert_message.json`](examples/tradingview/alert_message.json)):

```json
{
  "passphrase": "change-me-to-a-long-random-string",
  "symbol": "{{ticker}}",
  "action": "{{strategy.order.action}}",
  "price": {{close}}
}
```

| Field | Required | Notes |
|---|---|---|
| `passphrase` | yes | Must equal `WEBHOOK_PASSPHRASE` |
| `symbol` | yes | `BTCUSDT`, `BINANCE:BTCUSDT`, `BTCUSDT.P` and `BTC/USDT` are all understood |
| `action` | yes | `buy`/`long`, `sell`/`short`, `close`/`exit` |
| `stop_loss`, `take_profit` | no | Override the ATR/percent defaults |
| `price`, `comment` | no | Informational |

Test locally without TradingView: `./examples/send_test_signal.sh buy BTCUSDT`.

Other endpoints: `GET /health` (for uptime monitors) and `GET /status` (equity, open
positions, PnL; needs the `X-Passphrase` header).

## Risk management

For each entry the risk manager computes:

```
stop_loss   = entry − ATR × stop_loss_atr_mult      (or the stop sent in the alert)
risk_amount = equity × risk_per_trade_pct / 100
quantity    = risk_amount / |entry − stop_loss|      (capped by max_position_pct)
take_profit = entry + |entry − stop_loss| × take_profit_rr
```

So with `risk_per_trade_pct: 1`, a stopped-out trade loses ≈1% of the account no matter
how volatile the market is. The bot also refuses new entries when
`max_open_positions` is reached or the account is down `daily_loss_limit_pct` for the
day. Signals in the same direction as an open position are ignored (no accidental
pyramiding); opposite signals close or reverse the position.

## Telegram notifications

1. Talk to [@BotFather](https://t.me/BotFather) → `/newbot` → copy the token.
2. Send any message to your bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat.id`.
3. Put both in `.env` and set `telegram.enabled: true`.

```
🧪 PAPER · 🚀 Opened LONG BTC/USDT
Entry: 64,250.10 · Qty: 0.038900
SL: 62,980.40 · TP: 66,789.50
Source: webhook
```

## Backtest results

The repo ships with **synthetic** data (generated by `signalbot gen-data`, 3,000 hourly
bars, alternating trend regimes) so that everything runs offline and the numbers are
reproducible. These figures demonstrate the tooling, **not** a promise of profit — run
`signalbot backtest --fetch` on real history before drawing any conclusions.

| Strategy | Return | Max DD | Sharpe | Trades | Win rate | Profit factor |
|---|---:|---:|---:|---:|---:|---:|
| `supertrend` | +2.55% | −9.39% | 0.77 | 33 | 39.4% | 1.17 |
| `rsi_reversion` | +1.10% | −7.22% | 0.37 | 36 | 36.1% | 1.06 |
| `macd_trend` | −2.65% | −6.64% | −0.90 | 55 | 30.9% | 0.84 |
| `ema_cross` | −3.37% | −12.64% | −0.93 | 47 | 29.8% | 0.83 |

Buy & hold on the same data: +2.48% with a drawdown of more than 50%. Settings: 1% risk
per trade, 0.1% fee, 0.05% slippage, long only.

**Execution model:** signals are evaluated on bar close and filled at that close plus
slippage; stops/targets are checked on later bars with high/low, and if both are touched
in one bar the stop is assumed to fill first. Every strategy has a test proving it has
no look-ahead bias.

## Adding a strategy

```python
# src/signalbot/strategies/builtin.py
class BollingerBreakout(Strategy):
    """Buy a close above the upper band, sell below the middle band."""

    name = "bb_breakout"
    defaults = {"length": 20, "mult": 2.0}

    def generate(self, df):
        mid = ta.sma(df["close"], self.params["length"])
        std = df["close"].rolling(self.params["length"]).std()
        upper = mid + self.params["mult"] * std
        return _to_signals(ta.crossover(df["close"], upper), ta.crossunder(df["close"], mid))
```

Register it in `STRATEGIES` (`strategies/__init__.py`) and it is available in the
config, the CLI and the backtester.

## Project structure

```
signal-trading-bot/
├── src/signalbot/
│   ├── engine.py          # signal -> risk -> order -> bookkeeping (thread-safe)
│   ├── risk.py            # position sizing, SL/TP, kill switch
│   ├── indicators.py      # EMA, RSI, ATR, MACD, Supertrend (pandas, TradingView formulas)
│   ├── strategies/        # strategy interface + built-in strategies
│   ├── brokers/           # paper broker and ccxt live broker
│   ├── webhook.py         # FastAPI TradingView receiver
│   ├── runner.py          # live polling loop for indicator strategies
│   ├── backtest.py        # event-driven backtester + metrics + charts
│   ├── notifiers/         # Telegram
│   ├── config.py          # typed YAML config with ${ENV} secrets
│   ├── data.py            # ccxt history download, CSV, synthetic data
│   └── cli.py             # `signalbot` command
├── tests/                 # 63 pytest tests
├── config/config.example.yaml
├── examples/              # Pine Script, alert JSON, test script, sample data
├── docs/                  # backtest charts, portfolio listing text
├── Dockerfile · docker-compose.yml · Makefile
└── .github/workflows/ci.yml
```

## Going live safely

1. Backtest on real history and run in **paper** mode for at least a few weeks.
2. Create exchange API keys with **trading only — never withdrawals** — and IP-restrict them.
3. Try `mode: live` with `exchange.sandbox: true` (testnet) first.
4. Start with small size (`risk_per_trade_pct: 0.25`).
5. Put the webhook behind HTTPS (Caddy/Nginx or a tunnel) and use a long random passphrase.

## Roadmap

- Exchange-native stop/take-profit orders on derivatives
- Trailing stops and partial take profits
- Parameter optimisation / walk-forward analysis
- Web dashboard for live PnL

## Disclaimer

This software is for educational purposes. Trading crypto assets is risky and you can
lose all of your capital. Past (or simulated) performance does not guarantee future
results. Use at your own risk.

## License

[MIT](LICENSE)
