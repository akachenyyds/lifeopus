"""Base agent interface."""

from abc import ABC, abstractmethod
from typing import Any


class BaseAgent(ABC):
    """Abstract base class for all LifeOps agents."""

    agent_name: str = "BaseAgent"

    @abstractmethod
    def run(self, input_data: dict) -> dict[str, Any]:
        """Execute the agent's main function.

        Args:
            input_data: Agent-specific input dictionary.

        Returns:
            Structured output dictionary.
        """
        ...
