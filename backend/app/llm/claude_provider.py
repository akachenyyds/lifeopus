"""Claude (Anthropic) LLM provider.

Uses the Anthropic API to generate structured daily plans and review analysis.
"""

import json
import logging
from typing import Any

from backend.app.config import settings
from backend.app.llm.base_provider import BaseLLMProvider

logger = logging.getLogger(__name__)


class ClaudeProvider(BaseLLMProvider):
    """LLM provider using Anthropic's Claude API."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or settings.anthropic_api_key
        self.model = model or settings.anthropic_model
        self._client = None

    def _get_client(self):
        """Lazy-init the Anthropic client."""
        if self._client is None:
            try:
                import anthropic
                self._client = anthropic.Anthropic(api_key=self.api_key)
            except ImportError:
                raise RuntimeError(
                    "anthropic package not installed. Run: pip install anthropic"
                )
            except Exception as e:
                raise RuntimeError(f"Failed to initialize Anthropic client: {e}")
        return self._client

    def generate_structured(self, prompt: str, schema_description: str) -> dict[str, Any]:
        """Generate a structured JSON response from Claude.

        Uses a system prompt to enforce JSON output, then parses the response.
        Falls back to empty dict if parsing fails.
        """
        client = self._get_client()

        system_prompt = (
            "你是 LifeOps Agent 的规划引擎。你必须只输出合法的 JSON，不要输出任何其他内容。"
            "不要用 markdown 代码块包裹，直接输出 JSON 对象。"
            f"输出必须符合以下 schema: {schema_description}"
        )

        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )

            # Extract text content
            text = response.content[0].text.strip()

            # Try to parse JSON — handle potential markdown code blocks
            if text.startswith("```"):
                # Strip markdown code fences
                lines = text.split("\n")
                json_lines = []
                in_block = False
                for line in lines:
                    if line.startswith("```"):
                        in_block = not in_block
                        continue
                    if in_block or not line.startswith("```"):
                        json_lines.append(line)
                text = "\n".join(json_lines).strip()

            result = json.loads(text)
            logger.info(f"Claude structured output parsed successfully ({len(text)} chars)")
            return result

        except json.JSONDecodeError as e:
            logger.warning(f"Claude returned invalid JSON: {e}. Raw: {text[:200]}")
            return {}
        except Exception as e:
            logger.error(f"Claude API call failed: {e}")
            return {}

    def generate_text(self, prompt: str) -> str:
        """Generate a free-form text response from Claude."""
        client = self._get_client()

        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text.strip()
        except Exception as e:
            logger.error(f"Claude text generation failed: {e}")
            return f"[LLM Error: {e}]"
