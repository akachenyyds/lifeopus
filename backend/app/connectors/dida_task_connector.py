"""Dida365 task connector.

Bridges the internal LifeOps task model with the official Dida Open API and
keeps a local SQLite mirror for planning, review, and query flows.
"""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.connectors.base_task_connector import BaseTaskConnector, ExternalActionResult
from backend.app.database import get_engine
from backend.app.integrations.dida_client import DidaClient
from backend.app.models.task import Task
from backend.app.schemas.task_schema import TaskCreate, TaskUpdate

logger = logging.getLogger(__name__)

_PRIORITY_TO_DIDA = {1: 0, 2: 1, 3: 3, 4: 5, 5: 5}
_PRIORITY_FROM_DIDA = {0: 2, 1: 3, 3: 4, 5: 5}
_PRIORITY_LABEL_TO_DIDA = {"low": 1, "medium": 3, "high": 5}
_OFFSET_SUFFIX_RE = re.compile(r"([+-]\d{2})(\d{2})$")
_FALLBACK_TZ_OFFSETS = {
    "ASIA/SHANGHAI": 8,
    "ASIA/CHONGQING": 8,
    "ASIA/HONG_KONG": 8,
    "ASIA/TAIPEI": 8,
    "ASIA/SINGAPORE": 8,
    "ASIA/TOKYO": 9,
    "ASIA/SEOUL": 9,
    "ASIA/KOLKATA": 5.5,
    "UTC": 0,
    "GMT": 0,
}


class DidaTaskConnector(BaseTaskConnector):
    """Task connector that syncs with Dida365 via the official REST API."""

    def __init__(self, client: DidaClient, default_project_id: str = ""):
        self.client = client
        self.default_project_id = default_project_id

    def sync_tasks(self) -> list[dict]:
        """Pull all Dida tasks and mirror them to local SQLite."""
        engine = get_engine()
        all_tasks: list[dict] = []

        try:
            projects = self.client.list_projects()
        except Exception as exc:
            logger.error("Failed to list Dida projects: %s", exc)
            return []

        project_names = {project.get("id", ""): project.get("name", "") for project in projects}

        for project in projects:
            project_id = project.get("id", "")
            try:
                data = self.client.get_project_data(project_id)
            except Exception as exc:
                logger.warning("Failed to fetch tasks for project %s: %s", project_id, exc)
                continue

            for dida_task in data.get("tasks", []):
                normalized = self._normalize_dida_task(
                    dida_task=dida_task,
                    project_name=project_names.get(project_id, ""),
                )
                all_tasks.append(normalized)
                self._upsert_local_task(engine, normalized, dida_task)

        logger.info("Dida sync complete: %s tasks from %s projects", len(all_tasks), len(projects))
        return all_tasks

    def create_task(self, task: TaskCreate) -> ExternalActionResult:
        """Create a task in Dida and mirror it locally."""
        try:
            dida_task = self.client.create_task(
                title=task.title,
                project_id=self._resolve_target_project_id(task.project),
                content=task.description or "",
                start_date=_format_datetime_for_dida(task.start_at),
                due_date=_format_due_date_for_dida(task.due_at),
                time_zone=task.time_zone or settings.timezone,
                repeat_flag=task.repeat_flag,
                is_all_day=_is_all_day_task(task.start_at, task.due_at),
                priority=_PRIORITY_TO_DIDA.get(task.importance, 0),
                tags=task.tags,
            )
            local_task = Task(
                id=f"dida_{dida_task.get('id', '')}",
                source="dida365",
                external_id=dida_task.get("id", ""),
                title=task.title,
                description=task.description,
                project=dida_task.get("projectId", self.default_project_id or task.project),
                tags=json.dumps(task.tags),
                status="todo",
                priority=task.importance,
                importance=task.importance,
                urgency=task.urgency,
                start_at=task.start_at,
                due_at=task.due_at,
                time_zone=task.time_zone or settings.timezone,
                repeat_flag=task.repeat_flag,
                estimated_minutes=task.estimated_minutes,
                energy_type=task.energy_type.value,
                movable=task.movable,
            )
            with Session(get_engine()) as session:
                session.merge(local_task)
                session.commit()
            return ExternalActionResult(success=True, external_id=local_task.external_id)
        except Exception as exc:
            logger.error("Failed to create Dida task: %s", exc, exc_info=True)
            return ExternalActionResult(success=False, error=str(exc))

    def create_task_from_intent(
        self,
        title: str,
        start_at: Optional[str] = None,
        due_at: Optional[str] = None,
        priority: Optional[str] = None,
        project: Optional[str] = None,
        estimated_minutes: Optional[int] = None,
        time_zone: Optional[str] = None,
        repeat_flag: Optional[str] = None,
        reminders: Optional[list[str]] = None,
        tags: Optional[list[str]] = None,
        movable: Optional[bool] = None,
    ) -> ExternalActionResult:
        """Create a task from a parsed natural-language intent."""
        try:
            dida_task = self.client.create_task(
                title=title,
                project_id=self._resolve_target_project_id(project),
                start_date=_format_datetime_for_dida(start_at),
                due_date=_format_due_date_for_dida(due_at),
                time_zone=time_zone or settings.timezone,
                repeat_flag=repeat_flag,
                reminders=reminders,
                is_all_day=_is_all_day_task(start_at, due_at),
                priority=_PRIORITY_LABEL_TO_DIDA.get(priority or "", 0),
                tags=tags,
            )
            importance_map = {"high": 5, "medium": 3, "low": 2}
            local_task = Task(
                id=f"dida_{dida_task.get('id', '')}",
                source="dida365",
                external_id=dida_task.get("id", ""),
                title=title,
                project=dida_task.get("projectId", project or self.default_project_id),
                status="todo",
                priority=importance_map.get(priority or "", 3),
                importance=importance_map.get(priority or "", 3),
                urgency=3,
                start_at=start_at,
                due_at=due_at,
                time_zone=time_zone or settings.timezone,
                repeat_flag=repeat_flag,
                tags=json.dumps(tags or []),
                estimated_minutes=estimated_minutes,
                movable=_infer_movable(start_at, movable),
            )
            with Session(get_engine()) as session:
                session.merge(local_task)
                session.commit()
            return ExternalActionResult(success=True, external_id=local_task.external_id)
        except Exception as exc:
            logger.error("Failed to create Dida task from intent: %s", exc, exc_info=True)
            return ExternalActionResult(success=False, error=str(exc))

    def update_task(self, task_id: str, updates: TaskUpdate) -> ExternalActionResult:
        """Update a mirrored task in Dida and SQLite."""
        engine = get_engine()
        with Session(engine) as session:
            local_task = session.get(Task, task_id)
            if not local_task or not local_task.external_id:
                return ExternalActionResult(success=False, error="Task not found or missing external_id")

            try:
                fields = {}
                if updates.title:
                    fields["title"] = updates.title
                if updates.description:
                    fields["content"] = updates.description
                if updates.start_at:
                    fields["startDate"] = _format_datetime_for_dida(updates.start_at)
                if updates.due_at:
                    fields["dueDate"] = _format_due_date_for_dida(updates.due_at)
                if updates.time_zone:
                    fields["timeZone"] = updates.time_zone
                if updates.repeat_flag is not None:
                    fields["repeatFlag"] = updates.repeat_flag
                if updates.start_at is not None or updates.due_at is not None:
                    fields["isAllDay"] = _is_all_day_task(
                        updates.start_at if updates.start_at is not None else local_task.start_at,
                        updates.due_at if updates.due_at is not None else local_task.due_at,
                    )

                self.client.update_task(
                    task_id=local_task.external_id,
                    project_id=self._resolve_project_id(local_task.project),
                    **fields,
                )

                for key, value in updates.model_dump(exclude_none=True).items():
                    setattr(local_task, key, value)
                local_task.updated_at = datetime.now().isoformat()
                session.add(local_task)
                session.commit()
                return ExternalActionResult(success=True, external_id=local_task.external_id)
            except Exception as exc:
                logger.error("Failed to update Dida task: %s", exc, exc_info=True)
                return ExternalActionResult(success=False, error=str(exc))

    def mark_done(self, task_id: str) -> ExternalActionResult:
        """Mark a mirrored task as done in Dida and locally."""
        engine = get_engine()
        with Session(engine) as session:
            local_task = session.get(Task, task_id)
            if not local_task or not local_task.external_id:
                return ExternalActionResult(success=False, error="Task not found or missing external_id")

            try:
                self.client.complete_task(
                    task_id=local_task.external_id,
                    project_id=self._resolve_project_id(local_task.project),
                )
                local_task.status = "done"
                local_task.updated_at = datetime.now().isoformat()
                session.add(local_task)
                session.commit()
                return ExternalActionResult(success=True, external_id=local_task.external_id)
            except Exception as exc:
                logger.error("Failed to complete Dida task: %s", exc, exc_info=True)
                return ExternalActionResult(success=False, error=str(exc))

    def mark_done_by_keyword(self, keyword: str) -> ExternalActionResult:
        """Find the best local mirrored task match and complete it."""
        normalized = keyword.strip()
        if not normalized:
            return ExternalActionResult(success=False, error="Keyword is empty")

        with Session(get_engine()) as session:
            from sqlalchemy import or_
            statement = select(Task).where(
                or_(Task.status == "todo", Task.status == "in_progress"),
                Task.title.contains(normalized),  # type: ignore[arg-type]
            )
            tasks = session.exec(statement).all()

            if not tasks:
                return ExternalActionResult(success=False, error=f'No active task contains "{keyword}"')
            if len(tasks) > 1:
                titles = ", ".join(task.title for task in tasks[:3])
                return ExternalActionResult(
                    success=False,
                    error=f"Found {len(tasks)} matching tasks: {titles}. Please be more specific.",
                )

            task = tasks[0]
            if task.external_id:
                try:
                    self.client.complete_task(
                        task_id=task.external_id,
                        project_id=self._resolve_project_id(task.project),
                    )
                except Exception as exc:
                    logger.warning("Dida complete failed, updating local only: %s", exc)

            task.status = "done"
            task.updated_at = datetime.now().isoformat()
            session.add(task)
            session.commit()
            return ExternalActionResult(success=True, external_id=task.external_id)

    def cancel_task(self, task_id: str) -> ExternalActionResult:
        """Cancel (delete) a mirrored task in Dida and mark locally as cancelled."""
        engine = get_engine()
        with Session(engine) as session:
            local_task = session.get(Task, task_id)
            if not local_task or not local_task.external_id:
                return ExternalActionResult(success=False, error="Task not found or missing external_id")

            try:
                self.client.delete_task(
                    task_id=local_task.external_id,
                    project_id=self._resolve_project_id(local_task.project),
                )
                local_task.status = "cancelled"
                local_task.updated_at = datetime.now().isoformat()
                session.add(local_task)
                session.commit()
                return ExternalActionResult(success=True, external_id=local_task.external_id)
            except Exception as exc:
                logger.error("Failed to cancel Dida task: %s", exc, exc_info=True)
                return ExternalActionResult(success=False, error=str(exc))

    def _normalize_dida_task(self, dida_task: dict, project_name: str) -> dict:
        """Convert a Dida task into the internal planning dict."""
        return {
            "id": f"dida_{dida_task['id']}",
            "source": "dida365",
            "external_id": dida_task["id"],
            "title": dida_task.get("title", ""),
            "description": dida_task.get("content", ""),
            "project": project_name,
            "project_id": dida_task.get("projectId"),
            "status": "done" if dida_task.get("status", 0) == 2 else "todo",
            "importance": _PRIORITY_FROM_DIDA.get(dida_task.get("priority", 0), 3),
            "urgency": 3,
            "start_at": _normalize_due_date_from_dida(dida_task.get("startDate")),
            "due_at": _normalize_due_date_from_dida(dida_task.get("dueDate")),
            "time_zone": dida_task.get("timeZone") or settings.timezone,
            "repeat_flag": dida_task.get("repeatFlag"),
            "movable": not bool(dida_task.get("startDate")),
            "tags": dida_task.get("tags", []),
        }

    def _upsert_local_task(self, engine, normalized: dict, raw: dict) -> None:
        """Insert or update the local SQLite mirror."""
        with Session(engine) as session:
            task = Task(
                id=normalized["id"],
                source="dida365",
                external_id=normalized["external_id"],
                title=normalized["title"],
                description=normalized.get("description"),
                project=normalized.get("project_id") or raw.get("projectId"),
                status=normalized["status"],
                importance=normalized["importance"],
                urgency=normalized.get("urgency", 3),
                start_at=normalized.get("start_at"),
                due_at=normalized.get("due_at"),
                time_zone=normalized.get("time_zone"),
                repeat_flag=normalized.get("repeat_flag"),
                tags=json.dumps(normalized.get("tags", [])),
                movable=normalized.get("movable", True),
            )
            session.merge(task)
            session.commit()

    # Project list cache: (fetch_time, project_list)
    _project_cache: tuple[float, list[dict]] | None = None
    _PROJECT_CACHE_TTL = 300  # 5 minutes

    def _get_projects_cached(self) -> list[dict]:
        """Get project list with TTL cache to avoid excessive API calls."""
        import time
        now = time.time()
        if self._project_cache and (now - self._project_cache[0]) < self._PROJECT_CACHE_TTL:
            return self._project_cache[1]
        projects = self.client.list_projects()
        self._project_cache = (now, projects)
        return projects

    def _resolve_project_id(self, project_value: str | None) -> str:
        """Resolve project id from either a stored id or an older stored project name."""
        if not project_value:
            return self.default_project_id

        try:
            projects = self._get_projects_cached()
        except Exception:
            return project_value

        for project in projects:
            if project.get("id") == project_value:
                return project_value

        for project in projects:
            if project.get("name") == project_value:
                return project.get("id", project_value)

        return project_value

    def _resolve_target_project_id(self, project_value: str | None) -> str | None:
        """Resolve outbound target project id, falling back to the configured default."""
        if not project_value:
            return self.default_project_id or None

        resolved = self._resolve_project_id(project_value)
        if resolved == project_value and project_value != self.default_project_id:
            return self.default_project_id or None
        return resolved or None


def _get_local_timezone() -> timezone:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(settings.timezone)
    except Exception:
        hours = _FALLBACK_TZ_OFFSETS.get(settings.timezone.upper(), 8)
        return timezone(timedelta(minutes=int(hours * 60)))


def _coerce_iso_datetime(value: str) -> datetime:
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    normalized = _OFFSET_SUFFIX_RE.sub(r"\1:\2", normalized)
    return datetime.fromisoformat(normalized)


def _format_datetime_for_dida(value: Optional[str]) -> Optional[str]:
    if not value:
        return None

    try:
        parsed = _coerce_iso_datetime(value)
    except ValueError:
        return value

    local_tz = _get_local_timezone()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=local_tz)
    else:
        parsed = parsed.astimezone(local_tz)
    return parsed.isoformat(timespec="seconds")


def _format_due_date_for_dida(due_at: Optional[str]) -> Optional[str]:
    return _format_datetime_for_dida(due_at)


def _normalize_due_date_from_dida(due_at: Optional[str]) -> Optional[str]:
    if not due_at:
        return None

    try:
        parsed = _coerce_iso_datetime(due_at)
    except ValueError:
        return due_at

    if parsed.tzinfo is None:
        return parsed.isoformat(timespec="seconds")

    local_dt = parsed.astimezone(_get_local_timezone()).replace(tzinfo=None)
    return local_dt.isoformat(timespec="seconds")


def _is_all_day_task(start_at: Optional[str], due_at: Optional[str]) -> Optional[bool]:
    candidate = start_at or due_at
    if not candidate:
        return None
    return "T" not in candidate


def _infer_movable(start_at: Optional[str], movable: Optional[bool]) -> bool:
    if movable is not None:
        return movable
    return start_at is None
