"""LLM Provider factory.

Selects the appropriate LLM provider based on configuration.
Falls back to MockProvider if the configured provider fails to initialize.
"""

import logging

from backend.app.config import settings
from backend.app.llm.base_provider import BaseLLMProvider
from backend.app.llm.mock_provider import MockLLMProvider

logger = logging.getLogger(__name__)


def get_llm_provider() -> BaseLLMProvider:
    """Create and return the configured LLM provider.

    Provider selection based on settings.llm_provider:
      - "mock" → MockLLMProvider (default, no API calls)
      - "claude" → ClaudeProvider (requires ANTHROPIC_API_KEY)
      - "openai" → OpenAIProvider (requires OPENAI_API_KEY)
      - "grok" → OpenAI-compatible xAI API (requires XAI_API_KEY and XAI_MODEL)

    Falls back to MockLLMProvider if initialization fails.
    """
    provider_name = settings.llm_provider.lower()

    if provider_name == "mock":
        logger.info("Using MockLLMProvider")
        return MockLLMProvider()

    if provider_name == "claude":
        if not settings.anthropic_api_key:
            logger.warning("ANTHROPIC_API_KEY not set, falling back to MockLLMProvider")
            return MockLLMProvider()
        try:
            from backend.app.llm.claude_provider import ClaudeProvider
            logger.info(f"Using ClaudeProvider (model: {settings.anthropic_model})")
            return ClaudeProvider()
        except Exception as e:
            logger.error(f"Failed to initialize ClaudeProvider: {e}. Falling back to mock.")
            return MockLLMProvider()

    if provider_name == "openai":
        if not settings.openai_api_key:
            logger.warning("OPENAI_API_KEY not set, falling back to MockLLMProvider")
            return MockLLMProvider()
        try:
            from backend.app.llm.openai_provider import OpenAIProvider
            logger.info(f"Using OpenAIProvider (model: {settings.openai_model})")
            return OpenAIProvider()
        except Exception as e:
            logger.error(f"Failed to initialize OpenAIProvider: {e}. Falling back to mock.")
            return MockLLMProvider()

    if provider_name == "grok":
        if not settings.xai_api_key.strip() or not settings.xai_model.strip():
            logger.warning("XAI_API_KEY or XAI_MODEL not set, falling back to MockLLMProvider")
            return MockLLMProvider()
        try:
            from backend.app.llm.openai_provider import OpenAIProvider
            return OpenAIProvider(
                api_key=settings.xai_api_key,
                model=settings.xai_model,
                base_url="https://api.x.ai/v1",
            )
        except Exception:
            logger.error("Failed to initialize Grok provider. Falling back to mock.")
            return MockLLMProvider()

    if provider_name == "deepseek":
        if not settings.deepseek_api_key:
            logger.warning("DEEPSEEK_API_KEY not set, falling back to MockLLMProvider")
            return MockLLMProvider()
        try:
            from backend.app.llm.openai_provider import OpenAIProvider
            logger.info(f"Using DeepSeek via OpenAI-compatible API (model: {settings.deepseek_model})")
            return OpenAIProvider(
                api_key=settings.deepseek_api_key,
                model=settings.deepseek_model,
                base_url="https://api.deepseek.com",
            )
        except Exception as e:
            logger.error(f"Failed to initialize DeepSeek provider: {e}. Falling back to mock.")
            return MockLLMProvider()

    logger.warning(f"Unknown LLM provider '{provider_name}', falling back to MockLLMProvider")
    return MockLLMProvider()
