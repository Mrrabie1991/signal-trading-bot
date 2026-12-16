"""Command line interface.

signalbot backtest --config config/config.yaml --data examples/data/sample_btc_1h.csv
signalbot run      --config config/config.yaml          # strategy loop
signalbot serve    --config config/config.yaml          # TradingView webhook server
signalbot strategies                                    # list built-in strategies
"""

from __future__ import annotations

import argparse
import logging
import signal as os_signal
import sys
import threading
from pathlib import Path
from typing import Any, Optional

from signalbot import __version__
from signalbot.brokers import Broker, CcxtBroker, PaperBroker
from signalbot.config import BotConfig, load_config
from signalbot.data import fetch_history, load_csv, make_public_exchange, save_csv, synthetic_ohlcv
from signalbot.engine import TradingEngine
from signalbot.notifiers import build_notifier
from signalbot.risk import RiskManager
from signalbot.strategies import STRATEGIES, build_strategy

log = logging.getLogger("signalbot")


def setup_logging(verbose: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    for noisy in ("httpx", "urllib3", "ccxt", "matplotlib"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def parse_params(pairs: list[str]) -> dict[str, Any]:
    """['fast=9', 'multiplier=2.5'] -> {'fast': 9, 'multiplier': 2.5}."""
    params: dict[str, Any] = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep:
            raise SystemExit(f"Invalid --param {pair!r}, expected key=value")
        value: Any = raw
        for cast in (int, float):
            try:
                value = cast(raw)
                break
            except ValueError:
                continue
        params[key.strip()] = value
    return params


def build_broker(cfg: BotConfig) -> Broker:
    if cfg.mode == "live":
        log.warning("LIVE MODE: real orders will be sent to %s", cfg.exchange.id)
        return CcxtBroker(cfg.exchange, cfg.quote_currency)
    market = make_public_exchange(cfg.exchange.id, cfg.exchange.market_type)
    return PaperBroker(
        cfg.paper.starting_balance, cfg.paper.fee_pct, cfg.paper.slippage_pct, market_data=market
    )


def build_engine(cfg: BotConfig) -> TradingEngine:
    return TradingEngine(
        broker=build_broker(cfg),
        risk=RiskManager(cfg.risk),
        notifier=build_notifier(cfg.telegram, cfg.mode),
        symbols=cfg.symbols,
        state_file=cfg.state_file,
    )


# --------------------------------------------------------------- commands
def cmd_backtest(args: argparse.Namespace) -> int:
    from signalbot.backtest import Backtester

    if not args.verbose:
        logging.getLogger("signalbot.engine").setLevel(logging.WARNING)
    cfg = load_config(args.config)
    symbol = args.symbol or cfg.symbols[0]
    timeframe = args.timeframe or cfg.timeframe
    name = args.strategy or cfg.strategy.name
    params = dict(cfg.strategy.params) if name == cfg.strategy.name else {}
    params.update(parse_params(args.param))

    if args.data:
        df = load_csv(args.data)
    elif args.fetch:
        exchange = make_public_exchange(cfg.exchange.id, cfg.exchange.market_type)
        df = fetch_history(exchange, symbol, timeframe, since=args.since)
        if args.save_data:
            save_csv(df, args.save_data)
    else:
        log.info("No --data/--fetch given: using SYNTHETIC demo data")
        df = synthetic_ohlcv(timeframe=timeframe)

    result = Backtester(build_strategy(name, params), cfg.risk, cfg.paper).run(df, symbol, timeframe)
    print(result.summary())
    if args.plot:
        Path(args.plot).parent.mkdir(parents=True, exist_ok=True)
        result.plot(args.plot)
        print(f"\nChart saved to {args.plot}")
    if args.trades:
        Path(args.trades).parent.mkdir(parents=True, exist_ok=True)
        result.trades_frame().to_csv(args.trades, index=False)
        print(f"Trades saved to {args.trades}")
    return 0


def _install_shutdown(stop: threading.Event) -> None:
    def handler(signum: int, _frame: Optional[object]) -> None:
        log.info("Received signal %s, shutting down...", signum)
        stop.set()

    os_signal.signal(os_signal.SIGINT, handler)
    os_signal.signal(os_signal.SIGTERM, handler)


def cmd_run(args: argparse.Namespace) -> int:
    from signalbot.runner import StrategyRunner

    cfg = load_config(args.config)
    engine = build_engine(cfg)
    strategy = build_strategy(cfg.strategy.name, cfg.strategy.params)
    runner = StrategyRunner(engine, strategy, cfg.symbols, cfg.timeframe, cfg.poll_interval_seconds)
    engine.notifier.send(f"🤖 Bot started · {strategy.describe()} · {', '.join(cfg.symbols)}")
    stop = threading.Event()
    _install_shutdown(stop)
    thread = threading.Thread(target=runner.run_forever, daemon=True)
    thread.start()
    stop.wait()
    runner.stop()
    thread.join(timeout=10)
    engine.notifier.send("🛑 Bot stopped")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from signalbot.webhook import create_app

    cfg = load_config(args.config)
    engine = build_engine(cfg)
    app = create_app(engine, cfg.webhook.passphrase, cfg.quote_currency)
    if args.with_strategy:
        from signalbot.runner import StrategyRunner

        strategy = build_strategy(cfg.strategy.name, cfg.strategy.params)
        runner = StrategyRunner(engine, strategy, cfg.symbols, cfg.timeframe, cfg.poll_interval_seconds)
        threading.Thread(target=runner.run_forever, daemon=True).start()
    engine.notifier.send(f"🌐 Webhook server listening on port {cfg.webhook.port}")
    uvicorn.run(app, host=cfg.webhook.host, port=cfg.webhook.port, log_level="info")
    return 0


def cmd_strategies(_: argparse.Namespace) -> int:
    for name, cls in sorted(STRATEGIES.items()):
        doc = (cls.__doc__ or "").strip().splitlines()[0]
        print(f"{name:<15} {doc}\n{'':<15} defaults: {cls.defaults}")
    return 0


def cmd_gen_data(args: argparse.Namespace) -> int:
    df = synthetic_ohlcv(bars=args.bars, timeframe=args.timeframe, seed=args.seed)
    save_csv(df, args.out)
    print(f"Wrote {len(df)} synthetic bars to {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="signalbot", description="Signal-based crypto trading bot")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    bt = sub.add_parser("backtest", help="backtest a strategy on historical data")
    bt.add_argument("-c", "--config", default=None)
    bt.add_argument("--data", help="OHLCV CSV file")
    bt.add_argument("--fetch", action="store_true", help="download candles from the exchange")
    bt.add_argument("--since", help="start date for --fetch, e.g. 2024-01-01")
    bt.add_argument("--save-data", help="save fetched candles to this CSV")
    bt.add_argument("--symbol")
    bt.add_argument("--timeframe")
    bt.add_argument("--strategy", choices=sorted(STRATEGIES))
    bt.add_argument("-p", "--param", action="append", default=[], help="strategy param key=value")
    bt.add_argument("--plot", help="save chart PNG to this path")
    bt.add_argument("--trades", help="save trade list CSV to this path")
    bt.set_defaults(func=cmd_backtest)

    run = sub.add_parser("run", help="run the indicator strategy loop")
    run.add_argument("-c", "--config", required=True)
    run.set_defaults(func=cmd_run)

    srv = sub.add_parser("serve", help="start the TradingView webhook server")
    srv.add_argument("-c", "--config", required=True)
    srv.add_argument("--with-strategy", action="store_true", help="also run the strategy loop")
    srv.set_defaults(func=cmd_serve)

    st = sub.add_parser("strategies", help="list built-in strategies")
    st.set_defaults(func=cmd_strategies)

    gd = sub.add_parser("gen-data", help="write synthetic OHLCV for offline demos")
    gd.add_argument("--out", default="examples/data/synthetic_1h.csv")
    gd.add_argument("--bars", type=int, default=2000)
    gd.add_argument("--timeframe", default="1h")
    gd.add_argument("--seed", type=int, default=7)
    gd.set_defaults(func=cmd_gen_data)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.verbose)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError) as exc:
        log.error("%s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
