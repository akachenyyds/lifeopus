"""Tests for Telegram Bot service message handling."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.services import telegram_service


class _FakeUser:
    """Minimal fake Telegram user."""
    def __init__(self, user_id: int = 12345):
        self.id = user_id


class _FakeMessage:
    """Minimal fake Telegram message."""
    def __init__(self, text=None, voice=None, photo=None, document=None, sticker=None):
        self.text = text
        self.voice = voice
        self.photo = photo
        self.document = document
        self.sticker = sticker
        self.reply_text = AsyncMock()


class _FakeUpdate:
    """Minimal fake Telegram Update."""
    def __init__(self, text=None, voice=None, photo=None):
        self.effective_user = _FakeUser()
        self.message = _FakeMessage(text=text, voice=voice, photo=photo)


@pytest.mark.asyncio
async def test_start_command_returns_welcome():
    """The /start command should route through inbox_service with __SUBSCRIBE__."""
    update = _FakeUpdate(text="/start")
    context = MagicMock()

    with patch.object(telegram_service, "inbox_service") as mock_inbox:
        mock_inbox.handle_inbound.return_value = {
            "reply": "\u6b22\u8fce\u4f7f\u7528 LifeOps\u3002",
            "intent_type": "subscribe",
            "confidence": None,
        }
        await telegram_service._start_command(update, context)

        mock_inbox.handle_inbound.assert_called_once_with(
            source="telegram",
            sender_id="12345",
            message_type="text",
            raw_payload="/start",
            raw_text="__SUBSCRIBE__",
        )
        update.message.reply_text.assert_awaited_once()
        reply_text = update.message.reply_text.call_args[0][0]
        assert "\u6b22\u8fce" in reply_text or "LifeOps" in reply_text


@pytest.mark.asyncio
async def test_text_message_routes_through_inbox():
    """A regular text message should be routed through inbox_service."""
    update = _FakeUpdate(text="\u660e\u5929\u4e0b\u53483\u70b9\u5f00\u4f1a")
    context = MagicMock()

    with patch.object(telegram_service, "inbox_service") as mock_inbox:
        mock_inbox.handle_inbound.return_value = {
            "reply": "\u6536\u5230\uff0c\u660e\u5929\u5f00\u4f1a\u5148\u8bb0\u4e0a\u3002",
            "intent_type": "create_calendar_event",
            "confidence": 0.94,
        }
        await telegram_service._text_message(update, context)

        call_kwargs = mock_inbox.handle_inbound.call_args[1]
        assert call_kwargs["source"] == "telegram"
        assert call_kwargs["sender_id"] == "12345"
        assert call_kwargs["raw_text"] == "\u660e\u5929\u4e0b\u53483\u70b9\u5f00\u4f1a"
        update.message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_voice_message_fallback():
    """Voice messages should go through inbox with message_type=voice."""
    update = _FakeUpdate()
    update.message.voice = MagicMock()  # Simulate a voice message
    context = MagicMock()

    with patch.object(telegram_service, "inbox_service") as mock_inbox:
        mock_inbox.handle_inbound.return_value = {
            "reply": "\u6536\u5230\u8bed\u97f3\u4e86\uff0c\u5148\u53d1\u6587\u5b57\u4f1a\u66f4\u7a33\u3002",
            "intent_type": None,
            "confidence": None,
        }
        await telegram_service._non_text_message(update, context)

        call_kwargs = mock_inbox.handle_inbound.call_args[1]
        assert call_kwargs["message_type"] == "voice"
        assert call_kwargs["raw_text"] is None
        update.message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_text_message_handles_inbox_error():
    """If inbox_service raises an exception, bot should reply with an error message."""
    update = _FakeUpdate(text="\u67e5\u8be2\u4efb\u52a1")
    context = MagicMock()

    with patch.object(telegram_service, "inbox_service") as mock_inbox:
        mock_inbox.handle_inbound.side_effect = RuntimeError("DB connection lost")
        await telegram_service._text_message(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "\u51fa\u9519" in reply or "\u91cd\u8bd5" in reply


def test_start_telegram_bot_skips_empty_token():
    """start_telegram_bot should not start if token is empty."""
    original_thread = telegram_service._polling_thread
    telegram_service._polling_thread = None
    try:
        telegram_service.start_telegram_bot("")
        assert telegram_service._polling_thread is None
    finally:
        telegram_service._polling_thread = original_thread
