"""Audit service — records all agent actions for debugging and accountability."""

import json
import uuid
from datetime import datetime

from sqlmodel import select

from backend.app.database import get_session
from backend.app.models.preference import AuditLog


class AuditService:
    """Records and queries audit logs for all agent actions."""

    def log_action(
        self,
        agent: str,
        action_type: str,
        input_summary: str | None = None,
        output_json: dict | None = None,
        proposed_actions: list[dict] | None = None,
        user_approved: bool | None = None,
        executed: bool = False,
        error: str | None = None,
    ) -> str:
        """Record an agent action.

        Returns the audit log ID.
        """
        log_id = f"audit_{uuid.uuid4().hex[:8]}"
        log = AuditLog(
            id=log_id,
            agent=agent,
            action_type=action_type,
            input_summary=input_summary,
            output_json=json.dumps(output_json, ensure_ascii=False) if output_json else None,
            proposed_actions_json=(
                json.dumps(proposed_actions, ensure_ascii=False) if proposed_actions else None
            ),
            user_approved=user_approved,
            executed=executed,
            error=error,
        )
        with get_session() as session:
            session.add(log)
            session.commit()
        return log_id

    def list_logs(self, limit: int = 20, agent: str | None = None) -> list[dict]:
        """List recent audit logs."""
        with get_session() as session:
            query = select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit)  # type: ignore
            if agent:
                query = query.where(AuditLog.agent == agent)
            logs = session.exec(query).all()
            return [
                {
                    "id": l.id,
                    "timestamp": l.timestamp,
                    "agent": l.agent,
                    "action_type": l.action_type,
                    "input_summary": l.input_summary,
                    "user_approved": l.user_approved,
                    "executed": l.executed,
                    "error": l.error,
                }
                for l in logs
            ]
