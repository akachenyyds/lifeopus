"""DailyPlannerAgent — the primary agent for v0.0.

Wraps PlanningService to provide a clean agent interface.
"""

from typing import Any

from backend.app.agents.base_agent import BaseAgent
from backend.app.connectors.base_calendar_connector import BaseCalendarConnector
from backend.app.connectors.base_task_connector import BaseTaskConnector
from backend.app.llm.base_provider import BaseLLMProvider
from backend.app.services.planning_service import PlanningService


class DailyPlannerAgent(BaseAgent):
    """Generates a structured daily plan.

    This agent coordinates:
    1. Data fetching (via connectors)
    2. Deterministic preprocessing (scoring, risk assessment)
    3. Plan generation (via LLM provider or rule engine)
    4. Output validation (Pydantic schema)
    """

    agent_name = "DailyPlannerAgent"

    def __init__(
        self,
        task_connector: BaseTaskConnector,
        calendar_connector: BaseCalendarConnector,
        llm_provider: BaseLLMProvider,
    ):
        self.planning_service = PlanningService(
            task_connector=task_connector,
            calendar_connector=calendar_connector,
            llm_provider=llm_provider,
        )

    def run(self, input_data: dict) -> dict[str, Any]:
        """Generate a daily plan.

        Args:
            input_data: Must contain 'date' (YYYY-MM-DD).
                        Optional: 'user_preferences', 'planning_rules', 'yesterday_review'.

        Returns:
            DailyPlanOutput as a dictionary.
        """
        date = input_data.get("date")
        if not date:
            raise ValueError("input_data must contain 'date' in YYYY-MM-DD format")

        plan = self.planning_service.generate_daily_plan(
            date=date,
            user_preferences=input_data.get("user_preferences"),
            planning_rules=input_data.get("planning_rules"),
            yesterday_review=input_data.get("yesterday_review"),
        )

        return plan.model_dump()
