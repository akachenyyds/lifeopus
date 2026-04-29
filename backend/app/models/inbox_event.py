"""Database model for inbound messages from Telegram, API, or CLI."""

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class InboxEvent(SQLModel, table=True):
    """An inbound message and its processing state."""

    __tablename__ = "inbox_events"

    id: str = Field(primary_key=True)
    source: str = Field(default="telegram")  # telegram | web | api | cli
    sender_id: str = Field(default="")  # Telegram user ID or other identifier
    message_type: str = Field(default="text")  # text | voice | image | event
    raw_payload: str = Field(default="")  # Original message JSON or text
    raw_text: Optional[str] = Field(default=None)  # Extracted text content
    media_id: Optional[str] = Field(default=None)  # Voice/image media_id
    recognized_text: Optional[str] = Field(default=None)  # ASR result (phase 2)
    intent_type: Optional[str] = Field(default=None)  # Parsed intent
    intent_json: Optional[str] = Field(default=None)  # Full intent JSON
    confidence: Optional[float] = Field(default=None)  # Parse confidence
    status: str = Field(default="received")  # received | parsed | executed | failed
    reply_text: Optional[str] = Field(default=None)  # Reply sent to user
    error_message: Optional[str] = Field(default=None)  # Error details if failed
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
