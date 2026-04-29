"""Goal API routes.

GET  /api/v1/goals              — List active goals
POST /api/v1/goals              — Create a goal
GET  /api/v1/goals/{id}         — Get goal details
PUT  /api/v1/goals/{id}/progress — Update progress
GET  /api/v1/goals/summary      — Get formatted summary
"""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.services.goal_service import get_goal_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/goals", tags=["Goals"])


class CreateGoalRequest(BaseModel):
    title: str
    type: str = "semester"
    category: str = "academic"
    priority: str = "medium"
    target_date: str | None = None
    description: str | None = None


class UpdateProgressRequest(BaseModel):
    progress: int


@router.get("")
async def list_goals(type: str | None = None):
    """List all active goals."""
    service = get_goal_service()
    return service.get_active_goals(type=type)


@router.post("")
async def create_goal(req: CreateGoalRequest):
    """Create a new goal."""
    service = get_goal_service()
    goal = service.create_goal(
        title=req.title,
        type=req.type,
        category=req.category,
        priority=req.priority,
        target_date=req.target_date,
        description=req.description,
    )
    return {"id": goal.id, "title": goal.title, "status": "created"}


@router.get("/summary")
async def get_goals_summary():
    """Get formatted goals summary for display."""
    service = get_goal_service()
    return {"summary": service.get_goals_summary()}


@router.get("/{goal_id}")
async def get_goal(goal_id: str):
    """Get goal details."""
    service = get_goal_service()
    goal = service.get_goal(goal_id)
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    return goal


@router.put("/{goal_id}/progress")
async def update_progress(goal_id: str, req: UpdateProgressRequest):
    """Update goal progress."""
    service = get_goal_service()
    goal = service.update_progress(goal_id, req.progress)
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    return goal
