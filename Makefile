.PHONY: install test lint format backtest demo serve docker

install:
	pip install -e ".[dev]"

test:
	pytest --cov=signalbot --cov-report=term-missing

lint:
	ruff check . && ruff format --check .

format:
	ruff format . && ruff check . --fix

backtest:
	signalbot backtest --data examples/data/synthetic_btc_1h.csv --plot reports/backtest.png --trades reports/trades.csv

serve:
	signalbot serve --config config/config.yaml

docker:
	docker compose up --build -d
