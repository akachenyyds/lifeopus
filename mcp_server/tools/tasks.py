"""MCP tools for LifeOps task management."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlmodel import Session, select

from backend.app.database import get_engine
from backend.app.models.task import Task

logger = logging.getLogger(__name__)


def register(mcp: FastMCP) -> None:
    """Register all task tools with the MCP server."""

    @mcp.tool()
    def tasks_list(
        status: Optional[str] = None,
        due_before: Optional[str] = None,
        due_after: Optional[str] = None,
        limit: int = 20,
    ) -> str:
        """列出任务。可按状态和截止日期过滤。

        Args:
            status: 状态过滤 (todo/in_progress/done/cancelled/deferred)
            due_before: 截止日期上限 (YYYY-MM-DD)
            due_after: 截止日期下限 (YYYY-MM-DD)
            limit: 返回数量上限，默认 20，最大 50
        """
        limit = min(limit, 50)
        with Session(get_engine()) as session:
            stmt = select(Task)
            if status:
                stmt = stmt.where(Task.status == status)
            if due_before:
                stmt = stmt.where(Task.due_at <= due_before + "T23:59:59")
            if due_after:
                stmt = stmt.where(Task.due_at >= due_after + "T00:00:00")
            stmt = stmt.order_by(Task.due_at).limit(limit)
            tasks = session.exec(stmt).all()

        if not tasks:
            return "没有找到匹配的任务。"

        lines = []
        for t in tasks:
            parts = [f"• {t.title}"]
            if t.status:
                parts.append(f"[{t.status}]")
            if t.due_at:
                parts.append(f"截止: {t.due_at[:10]}")
            if t.estimated_minutes:
                parts.append(f"预估: {t.estimated_minutes}min")
            if t.importance:
                parts.append(f"重要度: {t.importance}")
            lines.append(" ".join(parts))
        return f"找到 {len(tasks)} 个任务:\n" + "\n".join(lines)

    @mcp.tool()
    def tasks_create(
        title: str,
        due_at: Optional[str] = None,
        start_at: Optional[str] = None,
        estimated_minutes: Optional[int] = None,
        importance: Optional[int] = None,
        urgency: Optional[int] = None,
        energy_type: Optional[str] = None,
        project: Optional[str] = None,
        tags: Optional[str] = None,
        sync_dida: bool = True,
    ) -> str:
        """创建新任务，可选同步到滴答清单。

        Args:
            title: 任务标题
            due_at: 截止时间 (ISO 8601 datetime)
            start_at: 开始时间 (ISO 8601 datetime)
            estimated_minutes: 预估耗时（分钟）
            importance: 重要度 (1-5)
            urgency: 紧急度 (1-5)
            energy_type: 精力类型 (deep_work/normal/light/mindless)
            project: 所属项目名
            tags: 逗号分隔的标签
            sync_dida: 是否同步到滴答清单，默认 True
        """
        from backend.app.services.task_service import TaskService
        from backend.app.schemas.task_schema import TaskCreate

        tag_list = [t.strip() for t in tags.split(",")] if tags else None
        task_data = TaskCreate(
            title=title,
            due_at=due_at,
            start_at=start_at,
            estimated_minutes=estimated_minutes,
            importance=importance,
            urgency=urgency,
            energy_type=energy_type,
            project=project,
            tags=tag_list,
        )
        task = TaskService().create_task(task_data)

        result = f"已在 LifeOps 创建任务「{task.title}」(ID: {task.id})"

        if sync_dida:
            dida_result = _try_sync_dida(task)
            result += f"\n{dida_result}"

        return result

    @mcp.tool()
    def tasks_complete(
        keyword: str,
        actual_minutes: Optional[int] = None,
        sync_dida: bool = True,
    ) -> str:
        """标记任务完成。用关键词模糊匹配任务标题。

        Args:
            keyword: 任务标题关键词
            actual_minutes: 实际耗时（分钟）
            sync_dida: 是否同步到滴答清单
        """
        with Session(get_engine()) as session:
            stmt = select(Task).where(
                Task.status.in_(["todo", "in_progress"]),
                Task.title.contains(keyword),
            )
            tasks = session.exec(stmt).all()

        if not tasks:
            return f"找不到包含「{keyword}」的未完成任务。"
        if len(tasks) > 1:
            titles = ", ".join(f"「{t.title}」" for t in tasks)
            return f"匹配到多个任务: {titles}。请用更精确的关键词。"

        task = tasks[0]
        from backend.app.services.task_service import TaskService
        from backend.app.schemas.task_schema import TaskUpdate

        update = TaskUpdate(status="done")
        if actual_minutes:
            update.actual_minutes = actual_minutes
        TaskService().update_task(task.id, update)

        result = f"已标记「{task.title}」为完成"
        if actual_minutes:
            result += f"（实际耗时 {actual_minutes} 分钟）"

        if sync_dida:
            dida_result = _try_complete_dida(keyword)
            result += f"\n{dida_result}"

        return result

    @mcp.tool()
    def tasks_cancel(keyword: str, sync_dida: bool = True) -> str:
        """取消任务。用关键词模糊匹配任务标题。

        Args:
            keyword: 任务标题关键词
            sync_dida: 是否同步到滴答清单
        """
        with Session(get_engine()) as session:
            stmt = select(Task).where(
                Task.status.in_(["todo", "in_progress"]),
                Task.title.contains(keyword),
            )
            tasks = session.exec(stmt).all()

        if not tasks:
            return f"找不到包含「{keyword}」的未完成任务。"
        if len(tasks) > 1:
            titles = ", ".join(f"「{t.title}」" for t in tasks)
            return f"匹配到多个任务: {titles}。请用更精确的关键词。"

        task = tasks[0]
        from backend.app.services.task_service import TaskService
        from backend.app.schemas.task_schema import TaskUpdate

        TaskService().update_task(task.id, TaskUpdate(status="cancelled"))
        result = f"已取消「{task.title}」"

        if sync_dida:
            dida_result = _try_complete_dida(keyword)
            result += f"\n滴答清单: {dida_result}"

        return result

    @mcp.tool()
    def tasks_defer(keyword: str, new_due_date: str) -> str:
        """推迟任务到指定日期。

        Args:
            keyword: 任务标题关键词
            new_due_date: 新的截止日期 (YYYY-MM-DD)
        """
        with Session(get_engine()) as session:
            stmt = select(Task).where(
                Task.status.in_(["todo", "in_progress"]),
                Task.title.contains(keyword),
            )
            tasks = session.exec(stmt).all()

        if not tasks:
            return f"找不到包含「{keyword}」的未完成任务。"
        if len(tasks) > 1:
            titles = ", ".join(f"「{t.title}」" for t in tasks)
            return f"匹配到多个任务: {titles}。请用更精确的关键词。"

        task = tasks[0]
        from backend.app.services.task_service import TaskService
        from backend.app.schemas.task_schema import TaskUpdate

        new_due = f"{new_due_date}T23:59:59"
        TaskService().update_task(task.id, TaskUpdate(
            due_at=new_due,
            defer_count=(task.defer_count or 0) + 1,
        ))
        return f"已将「{task.title}」推迟到 {new_due_date}（第 {(task.defer_count or 0) + 1} 次推迟）"

    @mcp.tool()
    def tasks_update(
        keyword: str,
        title: Optional[str] = None,
        due_at: Optional[str] = None,
        start_at: Optional[str] = None,
        estimated_minutes: Optional[int] = None,
        importance: Optional[int] = None,
        urgency: Optional[int] = None,
        status: Optional[str] = None,
    ) -> str:
        """更新已有任务的字段。用关键词模糊匹配。

        Args:
            keyword: 任务标题关键词
            title: 新标题
            due_at: 新截止时间
            start_at: 新开始时间
            estimated_minutes: 新预估耗时
            importance: 新重要度
            urgency: 新紧急度
            status: 新状态
        """
        with Session(get_engine()) as session:
            stmt = select(Task).where(Task.title.contains(keyword))
            tasks = session.exec(stmt).all()

        if not tasks:
            return f"找不到包含「{keyword}」的任务。"
        if len(tasks) > 1:
            titles = ", ".join(f"「{t.title}」" for t in tasks)
            return f"匹配到多个任务: {titles}。请用更精确的关键词。"

        task = tasks[0]
        from backend.app.services.task_service import TaskService
        from backend.app.schemas.task_schema import TaskUpdate

        update_data = {}
        if title is not None:
            update_data["title"] = title
        if due_at is not None:
            update_data["due_at"] = due_at
        if start_at is not None:
            update_data["start_at"] = start_at
        if estimated_minutes is not None:
            update_data["estimated_minutes"] = estimated_minutes
        if importance is not None:
            update_data["importance"] = importance
        if urgency is not None:
            update_data["urgency"] = urgency
        if status is not None:
            update_data["status"] = status

        if not update_data:
            return "没有指定要更新的字段。"

        TaskService().update_task(task.id, TaskUpdate(**update_data))
        return f"已更新「{task.title}」: {', '.join(f'{k}={v}' for k, v in update_data.items())}"


def _try_sync_dida(task) -> str:
    """Try to sync a task to Dida365, return status message."""
    try:
        from backend.app.connectors.dida_connector import DidaConnector
        from backend.app.config import settings

        if not settings.dida_client_id:
            return "滴答同步: 未配置"
        connector = DidaConnector()
        try:
            result = connector.create_task_from_intent(
                title=task.title,
                start_at=task.start_at,
                due_at=task.due_at,
                estimated_minutes=task.estimated_minutes,
            )
            if result.success:
                return "滴答同步: ✅ 成功"
            return f"滴答同步: ❌ {result.error}"
        finally:
            connector.client.close()
    except Exception as e:
        return f"滴答同步: ❌ {e}"


def _try_complete_dida(keyword: str) -> str:
    """Try to mark a task done in Dida365."""
    try:
        from backend.app.connectors.dida_connector import DidaConnector
        from backend.app.config import settings

        if not settings.dida_client_id:
            return "滴答同步: 未配置"
        connector = DidaConnector()
        try:
            result = connector.mark_done_by_keyword(keyword)
            if result.success:
                return "滴答同步: ✅ 已标记完成"
            return f"滴答同步: ❌ {result.error}"
        finally:
            connector.client.close()
    except Exception as e:
        return f"滴答同步: ❌ {e}"
