"""Chat routes — web-based conversational interface.

POST /api/v1/chat           — Send a message, get AI response
GET  /api/v1/chat/history   — Get recent chat history
GET  /api/v1/inbox/events   — Debug: list recent inbox events
"""

import logging

from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.services import inbox_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


class ChatMessage(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
    intent_type: str | None = None
    confidence: float | None = None
    status: str = "ok"


@router.post("", response_model=ChatResponse)
async def send_chat_message(msg: ChatMessage):
    """Process a chat message through the full LifeOps pipeline.

    Same pipeline as Telegram, but source=web.
    """
    if not msg.message.strip():
        return ChatResponse(reply="请输入内容。", status="empty")

    try:
        result = inbox_service.handle_inbound(
            source="web",
            sender_id="web_user",
            message_type="text",
            raw_payload=msg.message,
            raw_text=msg.message,
        )

        return ChatResponse(
            reply=result["reply"],
            intent_type=result["intent_type"],
            confidence=result["confidence"],
        )

    except Exception as e:
        logger.error(f"Chat error: {e}", exc_info=True)
        return ChatResponse(reply="系统处理出错，请稍后重试。", status="error")


@router.get("/history")
async def get_chat_history(limit: int = 50):
    """Get recent chat history from inbox events."""
    events = inbox_service.get_recent_events(limit=limit)
    # Only return web and telegram messages
    return [
        {
            "id": e["id"],
            "source": e["source"],
            "message": e["raw_text"],
            "reply": e["reply_text"],
            "intent": e["intent_type"],
            "confidence": e["confidence"],
            "time": e["created_at"],
        }
        for e in reversed(events)
        if e["source"] in ("web", "telegram")
    ]


@router.get("/api/v1/inbox/events")
async def list_inbox_events(limit: int = 50):
    """List recent inbox events for debugging."""
    return inbox_service.get_recent_events(limit=limit)
