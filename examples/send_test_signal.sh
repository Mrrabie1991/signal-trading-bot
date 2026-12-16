#!/usr/bin/env bash
# Send a fake TradingView alert to a locally running bot.
# Usage: ./examples/send_test_signal.sh buy BTCUSDT
set -euo pipefail
ACTION="${1:-buy}"
SYMBOL="${2:-BTCUSDT}"
URL="${BOT_URL:-http://localhost:8000}"
curl -sS -X POST "$URL/webhook" \
  -H "Content-Type: application/json" \
  -d "{\"passphrase\":\"${WEBHOOK_PASSPHRASE:-change-me-to-a-long-random-string}\",\"symbol\":\"$SYMBOL\",\"action\":\"$ACTION\"}"
echo
