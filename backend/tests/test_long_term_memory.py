"""Tests for the persistent long-term memory document."""

from backend.app.services.conversation_service import ConversationService


class _NoopProvider:
    def generate_text(self, prompt: str) -> str:  # noqa: ARG002
        return ""


def test_long_term_memory_is_always_loaded_into_markdown_context():
    service = ConversationService(provider=_NoopProvider())

    entries = service._load_recent_markdown_entries()
    names = [path.name for path, _ in entries]

    assert "long_term_memory.md" in names
    markdown_context = service._build_markdown_context()
    assert "long_term_memory.md" in markdown_context
