"""Small Telegram Bot API client, plus the polling loop.

Run the bot in its own terminal:  python -m app.telegram
"""
import logging
import os
import time

import httpx2
from dotenv import load_dotenv

from app import approval

logger = logging.getLogger("crm_copilot.telegram")

# The bot token is part of every Telegram URL. These libraries log URLs at INFO
# level, so keep them quiet or the token ends up in the terminal.
for noisy in ("httpx2", "httpcore2", "httpx", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


class TelegramError(Exception):
    """A Telegram call failed. The message never contains the token."""


def is_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and chat_id())


def chat_id() -> str:
    return os.getenv("TELEGRAM_CHAT_ID", "").strip()


def call(method: str, payload: dict, timeout: float = 15.0):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise TelegramError("TELEGRAM_BOT_TOKEN is missing")
    try:
        response = httpx2.post(
            f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=timeout
        )
        data = response.json()
    except (httpx2.HTTPError, ValueError) as error:
        # "from None" drops the original error, which could include the URL.
        raise TelegramError(f"{method}: {type(error).__name__}") from None
    if not data.get("ok"):
        raise TelegramError(f"{method}: {data.get('description', 'unknown error')}")
    return data["result"]


def send_message(text: str, buttons: list | None = None) -> None:
    payload = {"chat_id": chat_id(), "text": text[:4000]}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    call("sendMessage", payload)


def run_bot() -> None:
    """Ask Telegram for new clicks and messages (long polling)."""
    database_path = os.getenv("DATABASE_PATH", "crm_copilot.db")
    offset = 0
    logger.info("Bot is running. Press Ctrl+C to stop.")
    while True:
        try:
            updates = call("getUpdates", {"offset": offset, "timeout": 30}, timeout=40.0)
        except TelegramError as error:
            logger.warning("%s. Retrying in 5 seconds.", error)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            if not chat_id():
                sender = update.get("message", {}).get("chat", {}).get("id")
                if sender:
                    print(f"Your chat id is {sender}. Add TELEGRAM_CHAT_ID={sender} to .env")
                continue
            try:
                approval.handle_update(database_path, update)
            except approval.telegram.TelegramError as error:  # never contains the token
                logger.error("Telegram call failed: %s", error)
            except Exception as error:  # one bad update must not stop the bot
                logger.error("Could not handle an update: %s", type(error).__name__)


if __name__ == "__main__":
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not os.getenv("TELEGRAM_BOT_TOKEN", "").strip():
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing. Add it to .env first.")
    try:
        run_bot()
    except KeyboardInterrupt:
        print("Bot stopped.")