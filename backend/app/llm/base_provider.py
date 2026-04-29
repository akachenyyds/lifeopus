"""Base LLM provider interface.

All LLM integrations must implement this interface to ensure provider-agnostic usage.
"""

from abc import ABC, abstractmethod
from typing import Any


class BaseLLMProvider(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    def generate_structured(self, prompt: str, schema_description: str) -> dict[str, Any]:
        """Generate a structured JSON response from the LLM.

        Args:
            prompt: The full prompt including context and instructions.
            schema_description: Description of the expected output JSON schema.

        Returns:
            A dictionary matching the expected schema.
        """
        ...

    @abstractmethod
    def generate_text(self, prompt: str) -> str:
        """Generate a free-form text response.

        Args:
            prompt: The prompt text.

        Returns:
            Generated text string.
        """
        ...
