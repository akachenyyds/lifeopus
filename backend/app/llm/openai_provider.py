"""OpenAI LLM provider.

Uses the OpenAI API (GPT-4o etc.) to generate structured outputs.
"""

import json
import logging
from typing import Any

from backend.app.config import settings
from backend.app.llm.base_provider import BaseLLMProvider

logger = logging.getLogger(__name__)


class OpenAIProvider(BaseLLMProvider):
    """LLM provider using OpenAI's API."""

    def __init__(self, api_key: str | None = None, model: str | None = None, base_url: str | None = None):
        self.api_key = api_key or settings.openai_api_key
        self.model = model or settings.openai_model
        self.base_url = base_url
        self._client = None

    def _get_client(self):
        """Lazy-init the OpenAI client."""
        if self._client is None:
            try:
                import openai
                kwargs = {"api_key": self.api_key}
                if self.base_url:
                    kwargs["base_url"] = self.base_url
                self._client = openai.OpenAI(**kwargs)
            except ImportError:
                raise RuntimeError(
                    "openai package not installed. Run: pip install openai"
                )
            except Exception as e:
                raise RuntimeError(f"Failed to initialize OpenAI client: {e}")
        return self._client

    def generate_structured(self, prompt: str, schema_description: str) -> dict[str, Any]:
        """Generate a structured JSON response from OpenAI.

        Uses response_format=json_object when available, otherwise parses manually.
        """
        client = self._get_client()

        system_prompt = (
            "You are the structured output engine for LifeOps Agent, a personal planning system. "
            "RULES: "
            "1. Output ONLY valid JSON. No explanations, no markdown code fences, no trailing commas. "
            "2. Follow the exact JSON schema specified in the user message. Every required field must be present with the exact key name. "
            "3. All times use HH:MM (24h). All dates use YYYY-MM-DD. All datetimes use YYYY-MM-DDTHH:MM:SS. "
            "4. Chinese text fields (summary, reply, reason, etc.) must be in natural Chinese. "
            "5. Do NOT fabricate data. Only reference tasks, events, and dates provided in the input. "
            "6. If a field should be absent, set it to null rather than omitting it. "
            "7. Numeric fields must be numbers, not strings. Boolean fields must be true/false, not strings."
        )

        try:
            kwargs = {
                "model": self.model,
                "max_tokens": 4096,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            }

            # Use JSON mode if model supports it
            json_mode_models = (
                "gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-4-1",
                "deepseek-chat", "deepseek-reasoner",
            )
            if self.model in json_mode_models:
                kwargs["response_format"] = {"type": "json_object"}

            response = client.chat.completions.create(**kwargs)
            text = response.choices[0].message.content.strip()

            # Parse JSON
            if text.startswith("```"):
                lines = text.split("\n")
                json_lines = [l for l in lines if not l.startswith("```")]
                text = "\n".join(json_lines).strip()

            result = json.loads(text)
            logger.info(f"OpenAI structured output parsed successfully ({len(text)} chars)")
            return result

        except json.JSONDecodeError as e:
            logger.warning(f"OpenAI returned invalid JSON: {e}. Raw: {text[:200]}")
            return {}
        except Exception as e:
            logger.error(f"OpenAI API call failed: {e}")
            return {}

    def generate_text(self, prompt: str) -> str:
        """Generate a free-form text response from OpenAI."""
        client = self._get_client()

        try:
            response = client.chat.completions.create(
                model=self.model,
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"OpenAI text generation failed: {e}")
            return f"[LLM Error: {e}]"
