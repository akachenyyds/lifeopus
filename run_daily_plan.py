"""CLI entry point for generating a daily plan."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.app.agents.daily_planner_agent import DailyPlannerAgent
from backend.app.connectors.mock_calendar_connector import MockCalendarConnector
from backend.app.connectors.mock_task_connector import MockTaskConnector
from backend.app.llm.mock_provider import MockLLMProvider
from backend.app.services.markdown_export import export_daily_plan_markdown
from backend.app.utils.console import ensure_utf8_stdout


def build_cli_agent_and_input(date: str, source: str = "mock"):
    """Build the CLI agent plus its input payload for the selected data source."""
    if source == "db":
        from backend.app.connectors.db_calendar_connector import DbCalendarConnector
        from backend.app.connectors.db_task_connector import DbTaskConnector
        from backend.app.database import init_db
        from backend.app.llm.provider_factory import get_llm_provider
        from backend.app.services.daily_state_service import DailyStateService
        from backend.app.services.review_service import ReviewService
        from backend.app.services.settings_service import SettingsService

        init_db()
        settings_service = SettingsService()
        settings_service.seed_defaults()

        user_preferences = settings_service.get_preferences_for_planning()
        user_preferences["planning_capacity_ratio"] = float(
            settings_service.get_preference("planning_capacity_ratio", "0.75")
        )
        planning_rules = settings_service.get_active_rules()
        state_overrides = DailyStateService().get_planning_overrides(date, user_preferences)
        if state_overrides:
            user_preferences.update(state_overrides)
            state_note = state_overrides.get("daily_state_note")
            if state_note:
                planning_rules = list(planning_rules) + [f"Today's state signal: {state_note}"]
        yesterday_review = ReviewService().get_yesterday_review(date)

        agent = DailyPlannerAgent(
            task_connector=DbTaskConnector(),
            calendar_connector=DbCalendarConnector(),
            llm_provider=get_llm_provider(),
        )
    else:
        agent = DailyPlannerAgent(
            task_connector=MockTaskConnector(),
            calendar_connector=MockCalendarConnector(),
            llm_provider=MockLLMProvider(),
        )
        user_preferences = {
            "wake_time": "08:00",
            "sleep_time": "02:00",
            "planning_capacity_ratio": 0.75,
        }
        planning_rules = [
            "Limit deep work to at most 3 blocks per day.",
            "Leave a 15-minute buffer between deep work blocks.",
            "Prioritize tasks with deadlines first.",
        ]
        yesterday_review = None

    input_data = {
        "date": date,
        "user_preferences": user_preferences,
        "planning_rules": planning_rules,
        "yesterday_review": yesterday_review,
    }
    return agent, input_data


def generate_plan_for_cli(date: str, source: str = "mock") -> dict:
    """Generate a plan for CLI usage without printing."""
    agent, input_data = build_cli_agent_and_input(date=date, source=source)
    return agent.run(input_data)


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(description="LifeOps Agent - Generate a daily plan")
    parser.add_argument(
        "--date",
        type=str,
        default=datetime.now().strftime("%Y-%m-%d"),
        help="Target date in YYYY-MM-DD format (default: today)",
    )
    parser.add_argument(
        "--source",
        choices=["mock", "db"],
        default="mock",
        help="Data source for planning: mock fixtures or SQLite database",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Output only JSON, no Markdown",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Do not save the Markdown export",
    )
    return parser


def print_plan(plan: dict) -> None:
    """Render a human-readable summary to stdout."""
    pressure = plan.get("pressure_level", "unknown")
    print(f"Pressure: {pressure.upper()}")
    print(f"Strategy: {plan.get('strategy', '')}\n")

    print("Top 3 Tasks:")
    for index, task in enumerate(plan.get("top_3", []), 1):
        print(f"  {index}. {task['title']}")
        print(f"     Reason: {task.get('reason', '')}")
        print(f"     Est: {task.get('estimated_minutes', '?')} min")
        print()

    print("Time Blocks:")
    for block in plan.get("time_blocks", []):
        block_type = block.get("block_type", "task")
        print(f"  {block['start']}-{block['end']}  {block['title']} ({block_type})")
    print()

    if plan.get("deferred_tasks"):
        print("Deferred:")
        for deferred in plan["deferred_tasks"]:
            print(f"  - {deferred['title']}: {deferred.get('reason', '')}")
        print()

    if plan.get("risks"):
        print("Risks:")
        for risk in plan["risks"]:
            print(f"  - {risk['risk_type']}: {risk['description']}")
        print()

    if plan.get("review_questions"):
        print("Tonight's Review Questions:")
        for question in plan["review_questions"]:
            print(f"  - {question}")
        print()


def main() -> None:
    """CLI entry point."""
    ensure_utf8_stdout()
    parser = build_arg_parser()
    args = parser.parse_args()

    print(f"\n{'=' * 60}")
    print("  LifeOps Agent - Daily Plan Generator")
    print(f"  Date: {args.date}")
    print(f"  Source: {args.source}")
    print(f"{'=' * 60}\n")

    print("Generating plan...\n")
    plan = generate_plan_for_cli(date=args.date, source=args.source)

    if args.json_only:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return

    print_plan(plan)

    if not args.no_export:
        export_daily_plan_markdown(plan)
        print(f"Markdown exported to: data/markdown_logs/{args.date}_daily_plan.md")

    print(f"\n{'=' * 60}")
    print("Full JSON output:")
    print(f"{'=' * 60}")
    print(json.dumps(plan, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
