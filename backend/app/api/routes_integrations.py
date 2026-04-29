"""Integration management routes.

GET  /api/v1/integrations/dida/status     — Check Dida connection
POST /api/v1/integrations/dida/sync       — Trigger full sync
POST /api/v1/integrations/dida/disconnect — Clear token
GET  /api/v1/integrations/dida/projects   — List all Dida projects
"""

import logging

from fastapi import APIRouter

from backend.app.config import settings
from backend.app.integrations.dida_client import DidaClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/integrations", tags=["Integrations"])


def _get_dida_client() -> DidaClient | None:
    """Get a DidaClient if token is configured."""
    token = settings.dida_access_token
    if not token:
        return None
    return DidaClient(access_token=token)


@router.get("/dida/status")
async def dida_status():
    """Check Dida365 connection status."""
    client = _get_dida_client()
    if not client:
        return {
            "connected": False,
            "error": "DIDA_ACCESS_TOKEN not configured. Run scripts/dida_oauth.py first.",
        }

    try:
        result = client.check_connection()
        return result
    finally:
        client.close()


@router.get("/dida/projects")
async def dida_projects():
    """List all Dida365 projects (清单)."""
    client = _get_dida_client()
    if not client:
        return {"error": "DIDA_ACCESS_TOKEN not configured"}

    try:
        projects = client.list_projects()
        return {
            "count": len(projects),
            "projects": [
                {
                    "id": p.get("id"),
                    "name": p.get("name"),
                    "is_owner": p.get("isOwner", True),
                }
                for p in projects
            ],
        }
    finally:
        client.close()


@router.post("/dida/sync")
async def dida_sync():
    """Trigger a full sync from Dida365 to local DB."""
    client = _get_dida_client()
    if not client:
        return {"error": "DIDA_ACCESS_TOKEN not configured"}

    try:
        from backend.app.connectors.dida_task_connector import DidaTaskConnector

        connector = DidaTaskConnector(
            client=client,
            default_project_id=settings.dida_default_project_id,
        )
        tasks = connector.sync_tasks()
        return {
            "success": True,
            "synced_tasks": len(tasks),
        }
    finally:
        client.close()


@router.post("/dida/disconnect")
async def dida_disconnect():
    """Clear Dida connection (token must be removed from .env manually)."""
    return {
        "message": "To disconnect, remove DIDA_ACCESS_TOKEN from your .env file and restart.",
    }
