"""Telegram Bot service — receives messages via long-polling and routes them through inbox_service.

Usage:
    from backend.app.services.telegram_service import start_telegram_bot, stop_telegram_bot

    # Start in background (non-blocking):
    start_telegram_bot(token)

    # Stop gracefully:
    await stop_telegram_bot()
"""

from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Optional

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from backend.app.services import inbox_service

logger = logging.getLogger(__name__)

_application: Optional[Application] = None
_polling_thread: Optional[threading.Thread] = None
_bot_loop: Optional[asyncio.AbstractEventLoop] = None


# ── Handler: /start ──────────────────────────────────────────

async def _start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /start command — welcome message."""
    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id=str(update.effective_user.id),
        message_type="text",
        raw_payload="/start",
        raw_text="__SUBSCRIBE__",
    )
    await update.message.reply_text(result["reply"])


# ── Handler: text messages ───────────────────────────────────

async def _text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle incoming text messages — route through inbox_service."""
    text = update.message.text
    user_id = str(update.effective_user.id)

    logger.info("Telegram message from %s: %s", user_id[:8], text[:50])

    try:
        result = inbox_service.handle_inbound(
            source="telegram",
            sender_id=user_id,
            message_type="text",
            raw_payload=text,
            raw_text=text,
        )
        await update.message.reply_text(result["reply"])
    except Exception as exc:
        logger.error("Telegram inbox processing failed: %s", exc, exc_info=True)
        await update.message.reply_text("系统处理出错，请稍后重试。")


# ── Handler: non-text messages ───────────────────────────────

async def _non_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle non-text messages (voice, photo, etc.) with a fallback reply."""
    msg = update.message
    user_id = str(update.effective_user.id)

    if msg.voice:
        msg_type = "voice"
    elif msg.photo:
        msg_type = "image"
    elif msg.document:
        msg_type = "file"
    elif msg.sticker:
        msg_type = "sticker"
    else:
        msg_type = "other"

    result = inbox_service.handle_inbound(
        source="telegram",
        sender_id=user_id,
        message_type=msg_type,
        raw_payload=f"[{msg_type}]",
        raw_text=None,
    )
    await update.message.reply_text(result["reply"])


# ── Lifecycle ────────────────────────────────────────────────

def _run_polling(token: str) -> None:
    """Build and run the Telegram Application in a new event loop (blocking)."""
    global _application, _bot_loop

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _bot_loop = loop

    _application = (
        Application.builder()
        .token(token)
        .build()
    )

    _application.add_handler(CommandHandler("start", _start_command))
    _application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _text_message))
    _application.add_handler(MessageHandler(~filters.TEXT & ~filters.COMMAND, _non_text_message))

    logger.info("Telegram Bot polling started")
    _application.run_polling(allowed_updates=Update.ALL_TYPES)


def start_telegram_bot(token: str) -> None:
    """Start the Telegram Bot in a background daemon thread.

    This is non-blocking — the bot runs in its own thread with its own event loop.
    """
    global _polling_thread

    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN is empty — Telegram Bot will not start")
        return

    if _polling_thread and _polling_thread.is_alive():
        logger.warning("Telegram Bot is already running")
        return

    _polling_thread = threading.Thread(
        target=_run_polling,
        args=(token,),
        daemon=True,
        name="telegram-bot",
    )
    _polling_thread.start()
    logger.info("Telegram Bot background thread started")


async def stop_telegram_bot() -> None:
    """Gracefully stop the Telegram Bot."""
    global _application, _polling_thread, _bot_loop

    if _application is not None and _bot_loop is not None:
        try:
            future = asyncio.run_coroutine_threadsafe(_shutdown_application(), _bot_loop)
            future.result(timeout=10)
            logger.info("Telegram Bot stopped gracefully")
        except Exception as exc:
            logger.warning("Error stopping Telegram Bot: %s", exc)
        _application = None
        _bot_loop = None

    _polling_thread = None


async def _shutdown_application() -> None:
    """Stop the Telegram application from its owning event loop."""
    if _application is None:
        return
    await _application.stop()
    await _application.shutdown()


async def _send_bot_message(chat_id: str, text: str) -> None:
    """Send a proactive Telegram message from the bot's owning loop."""
    if _application is None:
        raise RuntimeError("Telegram bot is not running")
    await _application.bot.send_message(chat_id=chat_id, text=text)


def send_proactive_message(chat_id: str, text: str, timeout_seconds: float = 10) -> bool:
    """Send a Telegram message outside the inbound update flow."""
    if _application is None or _bot_loop is None:
        logger.warning("Telegram proactive send skipped; bot is not running")
        return False

    try:
        future = asyncio.run_coroutine_threadsafe(_send_bot_message(chat_id, text), _bot_loop)
        future.result(timeout=timeout_seconds)
        return True
    except FutureTimeoutError:
        logger.warning("Telegram proactive send timed out for chat %s", chat_id)
        return False
    except Exception as exc:
        logger.warning("Telegram proactive send failed for chat %s: %s", chat_id, exc)
        return False
