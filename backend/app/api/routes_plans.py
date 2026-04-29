"""API routes for plan generation."""

import json
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.agents.daily_planner_agent import DailyPlannerAgent
from backend.app.config import settings
from backend.app.connectors.db_calendar_connector import DbCalendarConnector
from backend.app.connectors.db_task_connector import DbTaskConnector
from backend.app.connectors.mock_calendar_connector import MockCalendarConnector
from backend.app.connectors.mock_task_connector import MockTaskConnector
from backend.app.database import get_session
from backend.app.llm.provider_factory import get_llm_provider
from backend.app.services.audit_service import AuditService
from backend.app.models.daily_plan import DailyPlan
from backend.app.services.daily_state_service import DailyStateService
from backend.app.services.markdown_export import export_daily_plan_markdown
from backend.app.services.review_service import ReviewService
from backend.app.services.settings_service import SettingsService


class GeneratePlanRequest(BaseModel):
    date: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    use_mock: bool = Field(
        default=False,
        description="Use mock data instead of DB. Set to True for testing.",
    )


router = APIRouter()


@router.post("/plans/generate")
async def generate_plan(request: GeneratePlanRequest):
    """Generate a daily plan.

    Default: reads tasks and events from the SQLite database (use seed_data.py first).
    Set use_mock=true ONLY for demo/testing with hardcoded fixtures.
    """
    # Select connectors
    if request.use_mock:
        task_connector = MockTaskConnector()
        calendar_connector = MockCalendarConnector()
    else:
        task_connector = DbTaskConnector()
        calendar_connector = DbCalendarConnector()

    llm_provider = get_llm_provider()

    # Load preferences and rules from DB
    settings_service = SettingsService()
    user_preferences = settings_service.get_preferences_for_planning()
    planning_rules = settings_service.get_active_rules()
    state_overrides = DailyStateService().get_planning_overrides(request.date, user_preferences)
    if state_overrides:
        user_preferences.update(state_overrides)
        state_note = state_overrides.get("daily_state_note")
        if state_note:
            planning_rules = list(planning_rules) + [f"Today's state signal: {state_note}"]

    # Load yesterday's review for context
    review_service = ReviewService()
    yesterday_review = review_service.get_yesterday_review(request.date)

    agent = DailyPlannerAgent(
        task_connector=task_connector,
        calendar_connector=calendar_connector,
        llm_provider=llm_provider,
    )

    plan_output = agent.run({
        "date": request.date,
        "user_preferences": user_preferences,
        "planning_rules": planning_rules,
        "yesterday_review": yesterday_review,
    })

    # Save to database
    plan_id = f"plan_{uuid.uuid4().hex[:8]}"
    plan = DailyPlan(
        id=plan_id,
        date=request.date,
        pressure_level=plan_output.get("pressure_level"),
        strategy=plan_output.get("strategy"),
        summary=plan_output.get("summary"),
        main_risk=plan_output.get("main_risk"),
        plan_json=json.dumps(plan_output, ensure_ascii=False),
        approved=False,
    )

    with get_session() as session:
        session.add(plan)
        session.commit()

    # Export markdown
    export_daily_plan_markdown(plan_output)

    # Audit log
    audit = AuditService()
    audit.log_action(
        agent="DailyPlannerAgent",
        action_type="generate_plan",
        input_summary=f"date={request.date}, source={'mock' if request.use_mock else 'db'}",
        output_json={"plan_id": plan_id, "pressure": plan_output.get("pressure_level")},
        proposed_actions=plan_output.get("proposed_actions", []),
    )

    return {
        "plan_id": plan_id,
        "plan": plan_output,
        "source": "mock" if request.use_mock else "database",
        "llm_provider": settings.llm_provider,
        "review_context": "included" if yesterday_review else "none",
    }


@router.get("/plans/{plan_id}")
async def get_plan(plan_id: str):
    """Get a saved plan by ID."""
    with get_session() as session:
        plan = session.get(DailyPlan, plan_id)
        if not plan:
            raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found")
        plan_data = json.loads(plan.plan_json) if plan.plan_json else {}
        return {
            "plan_id": plan.id,
            "date": plan.date,
            "approved": plan.approved,
            "plan": plan_data,
        }


@router.get("/plans")
async def list_plans(limit: int = Query(default=10, le=50)):
    """List recent plans."""
    from sqlmodel import select
    with get_session() as session:
        query = (
            select(DailyPlan)
            .order_by(DailyPlan.created_at.desc())  # type: ignore
            .limit(limit)
        )
        plans = session.exec(query).all()
        return [
            {
                "plan_id": p.id,
                "date": p.date,
                "pressure_level": p.pressure_level,
                "approved": p.approved,
                "created_at": p.created_at,
            }
            for p in plans
        ]


@router.post("/plans/{plan_id}/approve")
async def approve_plan(plan_id: str):
    """Approve a plan (marks proposed actions as approved, does NOT execute in v0.1)."""
    with get_session() as session:
        plan = session.get(DailyPlan, plan_id)
        if not plan:
            raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found")
        plan.approved = True
        plan.updated_at = datetime.now().isoformat()
        session.add(plan)
        session.commit()
        return {
            "plan_id": plan.id,
            "approved": True,
            "message": "Plan approved. External actions remain in dry_run mode for v0.1.",
        }
