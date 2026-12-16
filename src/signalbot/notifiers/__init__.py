"""Notification channels.

Notifications must never crash the bot: every error is logged and swallowed.
"""

from __future__ import annotations

import logging
from typing import Protocol

import httpx

from signalbot.config import TelegramConfig

log = logging.getLogger(__name__)


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class NullNotifier:
    """Drops every message (used in backtests and tests)."""

    def send(self, text: str) -> None:  # noqa: D401 - protocol method
        return None


class MemoryNotifier:
    """Keeps messages in a list; handy for tests and debugging."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def send(self, text: str) -> None:
        self.messages.append(text)


class TelegramNotifier:
    """Sends Markdown messages through the Telegram Bot API."""

    API = "https://api.telegram.org/bot{token}/sendMessage"

    def __init__(self, bot_token: str, chat_id: str, timeout: float = 10.0, prefix: str = "") -> None:
        if not bot_token or not chat_id:
            raise ValueError("Telegram notifier needs bot_token and chat_id")
        self._url = self.API.format(token=bot_token)
        self._chat_id = chat_id
        self._prefix = prefix
        self._client = httpx.Client(timeout=timeout)

    def send(self, text: str) -> None:
        payload = {
            "chat_id": self._chat_id,
            "text": f"{self._prefix}{text}",
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }
        try:
            response = self._client.post(self._url, json=payload)
            if response.status_code != 200:
                log.warning("Telegram returned %s: %s", response.status_code, response.text[:200])
        except httpx.HTTPError as exc:
            log.warning("Telegram notification failed: %s", exc)


def build_notifier(config: TelegramConfig, mode: str = "paper") -> Notifier:
    if config.enabled:
        prefix = "🧪 *PAPER* · " if mode == "paper" else "💰 *LIVE* · "
        return TelegramNotifier(config.bot_token, config.chat_id, prefix=prefix)
    return NullNotifier()
