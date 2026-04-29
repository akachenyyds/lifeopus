"""Unified inbound message processing for chat and Telegram."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date, datetime, time, timedelta

from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.database import get_engine
from backend.app.models.inbox_event import InboxEvent
from backend.app.models.task import Task
from backend.app.schemas.calendar_schema import CalendarEventCreate, EventType as CalendarEventType
from backend.app.schemas.intent_schema import IntentType, ParsedIntent
from backend.app.schemas.task_schema import EnergyType, TaskCreate, TaskUpdate
from backend.app.services.calendar_service import CalendarService
from backend.app.services.conversation_service import ConversationService
from backend.app.services.daily_state_service import DailyStateService
from backend.app.services.intent_parser_service import IntentParserService
from backend.app.services.response_orchestrator import ResponseMode, get_orchestrator
from backend.app.services.task_service import TaskService
from backend.app.services.telegram_followup_service import capture_followup_response

logger = logging.getLogger(__name__)

_parser: IntentParserService | None = None
_conversation_service: ConversationService | None = None

_PLAN_LINE_PATTERNS = [
    re.compile(r"^\s*\d+\.\s*(?P<start>\d{1,2}:\d{2})\s*[-~至到]\s*(?P<end>\d{1,2}:\d{2})\s+(?P<title>.+?)\s*$"),
    re.compile(r"^\s*\*\*(?P<start>\d{1,2}:\d{2})\s*[-~至到]\s*(?P<end>\d{1,2}:\d{2})\*\*\s*\|?\s*(?P<title>.+?)\s*$"),
    re.compile(r"^\s*\|\s*(?P<start>\d{1,2}:\d{2})\s*[-~至到]\s*(?P<end>\d{1,2}:\d{2})\s*\|\s*(?P<title>.+?)\s*\|?.*$"),
]
_RENAME_PATTERNS = [
    re.compile(r"把(?P<old>.+?)(?:那个部分|这部分|这一段)?改成(?P<new>.+?)(?:吧|啦|呀|，|,|然后|并|并且|同步|$)"),
    re.compile(r"把(?P<old>.+?)(?:那个部分|这部分|这一段)?改为(?P<new>.+?)(?:吧|啦|呀|，|,|然后|并|并且|同步|$)"),
    re.compile(r"把(?P<old>.+?)(?:那个部分|这部分|这一段)?换成(?P<new>.+?)(?:吧|啦|呀|，|,|然后|并|并且|同步|$)"),
]
_SYNC_KEYWORDS = (
    "同步到滴答",
    "同步到滴答清单",
    "导入到滴答",
    "加到滴答",
    "推到滴答",
    "写入系统",
    "导入系统",
    "创建这几个任务",
    "创建这些任务",
    "把这几个日程",
    "把这几个任务",
)


def _get_parser() -> IntentParserService:
    global _parser
    if _parser is None:
        _parser = IntentParserService()
    return _parser


def _get_conversation_service() -> ConversationService:
    global _conversation_service
    if _conversation_service is None:
        _conversation_service = ConversationService()
    return _conversation_service


def handle_inbound(
    source: str,
    sender_id: str,
    message_type: str,
    raw_payload: str,
    raw_text: str | None,
    media_id: str | None = None,
) -> dict:
    followup_note: str | None = None
    event = InboxEvent(
        id=f"inbox_{uuid.uuid4().hex[:12]}",
        source=source,
        sender_id=sender_id,
        message_type=message_type,
        raw_payload=raw_payload,
        raw_text=raw_text,
        media_id=media_id,
        status="received",
    )
    _save_event(event)

    if raw_text is None:
        reply = _handle_non_text_message(message_type)
        event.reply_text = reply
        event.status = "parsed"
        _save_event(event)
        return {"reply": reply, "intent_type": None, "confidence": None}

    if raw_text == "__SUBSCRIBE__":
        reply = "欢迎使用 LifeOps。\n你可以直接发一句话给我，比如记任务、问安排、让我概括进展。"
        event.reply_text = reply
        event.intent_type = "subscribe"
        event.status = "parsed"
        _save_event(event)
        return {"reply": reply, "intent_type": "subscribe", "confidence": None}

    if source == "telegram" and raw_text != "__SUBSCRIBE__":
        followup_note = capture_followup_response(sender_id, raw_text)

    intent = _get_parser().parse(raw_text)
    event.intent_type = intent.intent.value
    event.intent_json = intent.model_dump_json()
    event.confidence = intent.confidence
    event.status = "parsed"

    reply = _route_intent(intent, event)
    if followup_note:
        reply = f"{followup_note}\n\n{reply}"
    event.reply_text = reply
    _save_event(event)
    return {"reply": reply, "intent_type": intent.intent.value, "confidence": intent.confidence}


def _handle_non_text_message(message_type: str) -> str:
    if message_type == "voice":
        return "收到语音了，不过语音转文字还没完全接好，先发文字会更稳。"
    if message_type == "image":
        return "图片我收到了，目前先更擅长处理文字消息。"
    return "收到啦。"


def _route_intent(intent: ParsedIntent, event: InboxEvent) -> str:
    raw_text = event.raw_text or ""

    # --- Handle batch (multi-intent) messages ---
    if intent.intent == IntentType.BATCH and intent.sub_intents:
        replies = []
        for idx, sub in enumerate(intent.sub_intents, 1):
            sub_reply = _route_single_intent(sub, event)
            replies.append(f"{idx}. {sub_reply}")
        event.status = "executed"
        summary = intent.reply or f"收到，{len(intent.sub_intents)} 个操作已处理。"
        return summary + "\n" + "\n".join(replies)

    return _route_single_intent(intent, event)


def _route_single_intent(intent: ParsedIntent, event: InboxEvent) -> str:
    raw_text = event.raw_text or ""
    special_reply = _maybe_execute_special_request(intent, event)
    if special_reply is not None:
        return special_reply

    if intent.intent in (IntentType.GENERAL_CHAT, IntentType.UNKNOWN):
        event.status = "executed"
        return _generate_personalized_reply(raw_text)

    if intent.confidence < settings.intent_confidence_threshold:
        event.status = "needs_confirmation"
        if intent.intent in {IntentType.QUERY_SCHEDULE, IntentType.QUERY_TODAY_TASKS, IntentType.QUERY_WEEK_TASKS}:
            event.status = "executed"
            return _generate_personalized_reply(raw_text)
        return "我大概知道你想做什么，但这句还不够确定。你可以换个更明确的说法，我再直接执行。"

    # ── Orchestrator: decide response mode ──
    orchestrator = get_orchestrator()
    mode = orchestrator.decide_mode(intent, raw_text)
    logger.debug("Orchestrator decided mode=%s for intent=%s", mode, intent.intent.value)

    if mode == ResponseMode.ADVISE:
        event.status = "executed"
        reply = _generate_personalized_reply(raw_text)
        return orchestrator.format_advice_wrapper(reply, intent)

    if mode == ResponseMode.ANALYZE:
        event.status = "executed"
        return _generate_personalized_reply(raw_text)

    if mode == ResponseMode.CONFIRM:
        event.status = "executed"
        reply = _generate_personalized_reply(raw_text)
        return orchestrator.format_confirm_wrapper(reply)

    if mode == ResponseMode.CHAT:
        event.status = "executed"
        return _generate_personalized_reply(raw_text)

    # ── mode == EXECUTE: proceed with direct execution ──
    if intent.intent == IntentType.CREATE_TASK and intent.task:
        return _execute_create_task(intent, event.source, event)
    if intent.intent == IntentType.COMPLETE_TASK and intent.complete:
        return _execute_complete_task(intent.complete.task_keyword, event)
    if intent.intent == IntentType.CANCEL_TASK and intent.complete:
        return _execute_cancel_task(intent.complete.task_keyword, event)
    if intent.intent == IntentType.CREATE_CALENDAR_EVENT and intent.event:
        return _create_calendar_event_and_sync(intent, event)
    if intent.intent == IntentType.LOG_MOOD:
        _record_daily_state(intent, event)
        event.status = "executed"
        return "执行结果：已记录你今天的状态，我会在后续安排里考虑精力变化。"
    if intent.intent in (IntentType.QUERY_TODAY_TASKS, IntentType.QUERY_WEEK_TASKS):
        event.status = "executed"
        return _build_query_reply(intent)
    if intent.intent == IntentType.QUERY_SCHEDULE:
        event.status = "executed"
        if _looks_like_schedule_planning_request(raw_text):
            return _generate_personalized_reply(raw_text)
        return _build_schedule_reply(intent)
    if intent.intent == IntentType.QUERY_GOALS:
        from backend.app.services.goal_service import get_goal_service

        event.status = "executed"
        return f"本学期目标进度：\n{get_goal_service().get_goals_summary()}"
    if intent.intent == IntentType.CREATE_GOAL:
        from backend.app.services.goal_service import get_goal_service

        title = intent.task.title if intent.task else (event.raw_text or "新的目标")
        goal = get_goal_service().create_goal(title=title, type="semester")
        event.status = "executed"
        return f"执行结果：已创建目标“{goal.title}”。"
    if intent.intent == IntentType.ADJUST_SCHEDULE:
        event.status = "executed"
        return "我已经记住这次日程变更的上下文。如果你要我把新的安排直接写进系统或滴答，可以继续明确说“帮我创建并同步”。"

    event.status = "executed"
    return _generate_personalized_reply(raw_text)


def _maybe_execute_special_request(intent: ParsedIntent, event: InboxEvent) -> str | None:
    raw_text = event.raw_text or ""
    if _looks_like_plan_sync_request(raw_text):
        return _sync_recent_plan_request(raw_text, event)
    if intent.intent == IntentType.UPDATE_TASK or _looks_like_direct_update_request(raw_text):
        return _update_existing_task(raw_text, event)
    return None


def _execute_create_task(intent: ParsedIntent, source: str, event: InboxEvent) -> str:
    task_payload = intent.task
    if task_payload is None:
        event.status = "failed"
        return "我没拿到可执行的任务内容。"

    connector = _get_dida_connector()
    if connector is not None:
        try:
            result = connector.create_task_from_intent(
                title=task_payload.title,
                start_at=task_payload.start_at,
                due_at=task_payload.due_at,
                priority=task_payload.priority,
                project=task_payload.project,
                estimated_minutes=task_payload.estimated_minutes,
                time_zone=task_payload.time_zone,
                repeat_flag=task_payload.repeat_flag,
                tags=task_payload.tags,
                movable=task_payload.start_at is None,
            )
            if result.success:
                event.status = "executed"
                return f"执行结果：已创建任务“{task_payload.title}”，并已同步到滴答清单。"

            local_task = _create_local_task_from_intent(intent, source=source)
            event.status = "executed"
            event.error_message = result.error
            return f"执行结果：已在 LifeOps 创建任务“{local_task.title}”，但这次同步滴答失败：{result.error}"
        finally:
            connector.client.close()

    local_task = _create_local_task_from_intent(intent, source=source)
    event.status = "executed"
    return f"执行结果：已在 LifeOps 创建任务“{local_task.title}”，当前未配置滴答同步。"


def _execute_complete_task(task_keyword: str, event: InboxEvent) -> str:
    connector = _get_dida_connector()
    if connector is not None:
        try:
            result = connector.mark_done_by_keyword(task_keyword)
            if result.success:
                event.status = "executed"
                return f"执行结果：已按关键词“{task_keyword}”标记完成，并同步到滴答。"
            event.status = "failed"
            event.error_message = result.error
            return f"没能完成任务：{result.error}"
        finally:
            connector.client.close()

    local_task = _mark_local_task_done_by_keyword(task_keyword)
    if local_task is None:
        event.status = "failed"
        event.error_message = f"没有找到包含“{task_keyword}”的未完成任务"
        return event.error_message
    event.status = "executed"
    return f"执行结果：已在 LifeOps 标记完成“{local_task.title}”。"



def _execute_cancel_task(task_keyword: str, event: InboxEvent) -> str:
    """Cancel a task by keyword, syncing to Dida365 if linked."""
    normalized = task_keyword.strip().lower()
    if not normalized:
        event.status = "failed"
        return "我没拿到要取消的任务名称。"

    with Session(get_engine()) as session:
        from sqlalchemy import or_
        statement = select(Task).where(
            or_(Task.status == "todo", Task.status == "in_progress"),
            Task.title.contains(normalized),
        )
        candidates = list(session.exec(statement).all())

    if not candidates:
        event.status = "failed"
        return f"没有找到包含\u201c{task_keyword}\u201d的未完成任务。"

    if len(candidates) > 1:
        titles = "\u3001".join(c.title for c in candidates[:3])
        event.status = "needs_confirmation"
        return f"找到 {len(candidates)} 个匹配任务\uff1a{titles}。请说得更具体一点。"

    target = candidates[0]
    dida_synced = False

    if target.external_id:
        connector = _get_dida_connector()
        if connector is not None:
            try:
                result = connector.cancel_task(target.id)
                if result.success:
                    dida_synced = True
                    event.status = "executed"
                    return f"执行结果\uff1a已取消任务\u201c{target.title}\u201d\uff0c并已同步删除滴答清单中的对应任务。"
            finally:
                connector.client.close()

    with Session(get_engine()) as session:
        task = session.get(Task, target.id)
        if task:
            task.status = "cancelled"
            task.updated_at = datetime.now().isoformat()
            session.add(task)
            session.commit()

    event.status = "executed"
    if target.external_id and not dida_synced:
        return f"执行结果\uff1a已在 LifeOps 取消\u201c{target.title}\u201d\uff0c但滴答同步失败。"
    return f"执行结果\uff1a已取消任务\u201c{target.title}\u201d。"


def _generate_personalized_reply(raw_text: str) -> str:
    return _get_conversation_service().reply(raw_text)


def _sync_recent_plan_request(raw_text: str, event: InboxEvent) -> str:
    base_date = _resolve_target_date_from_text(raw_text) or datetime.now().date()
    recent_reply = _find_recent_plan_reply(event)
    if not recent_reply:
        event.status = "failed"
        return "我没找到上一轮可同步的安排内容。你可以先让我给出安排，再说“帮我同步到滴答”。"

    entries = _extract_plan_entries(recent_reply, base_date)
    if not entries:
        event.status = "failed"
        return "我找到了上一轮回复，但里面没解析出可落地的时间块。你可以让我重新整理成明确的时间段。"

    rename = _extract_rename_directive(raw_text)
    rename_applied = False
    if rename is not None:
        rename_applied = _apply_rename_to_entries(entries, rename[0], rename[1])

    summary = _create_task_batch_from_entries(entries, event.source)
    event.status = "executed" if (summary["created"] or summary["skipped"]) else "failed"

    lines = ["执行结果："]
    lines.append(f"- LifeOps：已写入 {len(summary['created'])} 个任务")
    if settings.dida_access_token:
        lines.append(f"- 滴答清单：成功同步 {len(summary['synced'])} 个")
        if summary["failed_sync"]:
            lines.append(f"- 滴答失败但已保底写入 LifeOps：{len(summary['failed_sync'])} 个")
    else:
        lines.append("- 滴答清单：当前未配置，所以这次只写入 LifeOps")
    if summary["skipped"]:
        lines.append(f"- 已跳过重复任务：{len(summary['skipped'])} 个")
    if rename is not None:
        if rename_applied:
            lines.append(f"- 已按你的要求把“{rename[0]}”改成“{rename[1]}”")
        else:
            lines.append(f"- 没在上一轮安排里匹配到“{rename[0]}”，所以保留了原安排")
    lines.append("明细：")
    for index, entry in enumerate(entries, start=1):
        lines.append(f"{index}. {entry['window_label']} {entry['title']}")
    return "\n".join(lines)


def _update_existing_task(raw_text: str, event: InboxEvent) -> str:
    rename = _extract_rename_directive(raw_text)
    if rename is None:
        event.status = "failed"
        return "我知道你想改任务，但这句还缺少“把什么改成什么”。"

    old_keyword, new_title = rename
    candidates = [
        task
        for task in TaskService().list_all(active_only=True)
        if old_keyword.lower() in task.title.lower()
    ]
    if not candidates:
        event.status = "failed"
        return f"我没在当前未完成任务里找到“{old_keyword}”。"

    candidates.sort(key=lambda task: (_sort_due_key(task.due_at), -(task.importance + task.urgency)))
    target = candidates[0]
    updates = TaskUpdate(title=new_title)

    if target.external_id:
        connector = _get_dida_connector()
        if connector is not None:
            try:
                result = connector.update_task(target.id, updates)
                if result.success:
                    event.status = "executed"
                    return f"执行结果：已把任务“{old_keyword}”改成“{new_title}”，并同步到滴答。"

                TaskService().update(target.id, updates)
                event.status = "executed"
                event.error_message = result.error
                return f"执行结果：已先在 LifeOps 把“{target.title}”改成“{new_title}”，但这次滴答同步失败：{result.error}"
            finally:
                connector.client.close()

    local_task = TaskService().update(target.id, updates)
    if local_task is None:
        event.status = "failed"
        return "任务更新失败，请稍后再试。"
    event.status = "executed"
    return f"执行结果：已在 LifeOps 把任务“{old_keyword}”改成“{new_title}”。"


def _create_calendar_event_and_sync(intent: ParsedIntent, event: InboxEvent) -> str:
    if intent.event is None or intent.event.start_at is None:
        event.status = "needs_confirmation"
        return "这个日程我还缺少开始时间，你再告诉我更具体一点，我就能直接记进去。"

    start_at = intent.event.start_at
    end_at = intent.event.end_at or _default_event_end(start_at)
    title = intent.event.title.strip()
    event_type = _infer_event_type(title)

    calendar_event = CalendarService().create(
        CalendarEventCreate(
            source=event.source,
            title=title,
            start_at=start_at,
            end_at=end_at,
            location=intent.event.location,
            event_type=event_type,
            movable=False,
        )
    )
    reminder_note = _sync_event_reminder(
        title,
        start_at,
        end_at,
        event.source,
        event_type,
        repeat_flag=intent.event.repeat_flag,
        time_zone=intent.event.time_zone or settings.timezone,
    )
    event.status = "executed"
    return f"执行结果：已创建日程“{calendar_event.title}”。\n{reminder_note}"


def _sync_event_reminder(
    title: str,
    start_at: str,
    end_at: str,
    source: str,
    event_type: CalendarEventType,
    *,
    repeat_flag: str | None = None,
    time_zone: str | None = None,
) -> str:
    estimated_minutes = _duration_minutes(start_at, end_at)
    connector = _get_dida_connector()
    if connector is not None:
        try:
            result = connector.create_task_from_intent(
                title=title,
                start_at=start_at,
                due_at=end_at,
                priority="medium",
                estimated_minutes=estimated_minutes,
                time_zone=time_zone or settings.timezone,
                repeat_flag=repeat_flag,
                reminders=["TRIGGER:PT0S"],
                tags=["event", event_type.value],
                movable=False,
            )
            if result.success:
                return "提醒时间块已同步到滴答清单。"
            _create_local_event_reminder(title, start_at, end_at, estimated_minutes, source, event_type, repeat_flag)
            return f"提醒任务已保底写入 LifeOps，但同步滴答失败：{result.error}"
        finally:
            connector.client.close()

    _create_local_event_reminder(title, start_at, end_at, estimated_minutes, source, event_type, repeat_flag)
    return "提醒任务已写入 LifeOps，当前未配置滴答同步。"


def _get_dida_connector():
    token = settings.dida_access_token
    if not token:
        return None

    from backend.app.connectors.dida_task_connector import DidaTaskConnector
    from backend.app.integrations.dida_client import DidaClient

    client = DidaClient(access_token=token)
    return DidaTaskConnector(client=client, default_project_id=settings.dida_default_project_id)


def _create_local_task_from_intent(intent: ParsedIntent, source: str):
    if intent.task is None:
        raise ValueError("Task payload is required for create_task intents")

    importance_map = {"high": 5, "medium": 3, "low": 2}
    return TaskService().create(
        TaskCreate(
            title=intent.task.title,
            description=None,
            project=intent.task.project,
            tags=intent.task.tags or [],
            importance=importance_map.get(intent.task.priority or "", 3),
            urgency=3,
            start_at=intent.task.start_at,
            due_at=intent.task.due_at,
            time_zone=intent.task.time_zone,
            repeat_flag=intent.task.repeat_flag,
            estimated_minutes=intent.task.estimated_minutes,
            energy_type=EnergyType.NORMAL,
            difficulty=3,
            movable=intent.task.start_at is None,
            source=source,
        )
    )


def _create_local_task_from_spec(
    title: str,
    start_at: str,
    due_at: str,
    estimated_minutes: int,
    source: str,
):
    return TaskService().create(
        TaskCreate(
            title=title,
            description=None,
            project="chat_plan",
            tags=["chat_plan"],
            importance=3,
            urgency=3,
            start_at=start_at,
            due_at=due_at,
            time_zone=settings.timezone,
            estimated_minutes=estimated_minutes,
            energy_type=EnergyType.NORMAL,
            difficulty=2,
            movable=False,
            source=source,
        )
    )


def _create_local_event_reminder(
    title: str,
    start_at: str,
    due_at: str,
    estimated_minutes: int | None,
    source: str,
    event_type: CalendarEventType,
    repeat_flag: str | None = None,
):
    return TaskService().create(
        TaskCreate(
            title=title,
            description=None,
            project="calendar",
            tags=["event", event_type.value],
            importance=3,
            urgency=3,
            start_at=start_at,
            due_at=due_at,
            time_zone=settings.timezone,
            repeat_flag=repeat_flag,
            estimated_minutes=estimated_minutes or 60,
            energy_type=EnergyType.NORMAL,
            difficulty=1,
            movable=False,
            source=source,
        )
    )


def _create_task_batch_from_entries(entries: list[dict], source: str) -> dict:
    created: list[dict] = []
    synced: list[dict] = []
    skipped: list[dict] = []
    failed_sync: list[dict] = []
    connector = _get_dida_connector()
    try:
        for entry in entries:
            if _task_already_exists(entry["title"], entry["start_at"], entry["due_at"]):
                skipped.append(entry)
                continue
            if connector is not None:
                result = connector.create_task_from_intent(
                    title=entry["title"],
                    start_at=entry["start_at"],
                    due_at=entry["due_at"],
                    priority="medium",
                    estimated_minutes=entry["estimated_minutes"],
                    time_zone=settings.timezone,
                    reminders=["TRIGGER:PT0S"],
                    movable=False,
                )
                if result.success:
                    created.append(entry)
                    synced.append(entry)
                    continue
                _create_local_task_from_spec(
                    entry["title"],
                    entry["start_at"],
                    entry["due_at"],
                    entry["estimated_minutes"],
                    source,
                )
                created.append(entry)
                failed_sync.append(entry)
                continue
            _create_local_task_from_spec(
                entry["title"],
                entry["start_at"],
                entry["due_at"],
                entry["estimated_minutes"],
                source,
            )
            created.append(entry)
    finally:
        if connector is not None:
            connector.client.close()
    return {"created": created, "synced": synced, "skipped": skipped, "failed_sync": failed_sync}


def _task_already_exists(title: str, start_at: str, due_at: str) -> bool:
    with Session(get_engine()) as session:
        statement = select(Task).where(
            Task.title == title,
            Task.start_at == start_at,
            Task.due_at == due_at,
        )
        return session.exec(statement).first() is not None


def _mark_local_task_done_by_keyword(keyword: str):
    normalized = keyword.strip().lower()
    if not normalized:
        return None
    task_service = TaskService()
    candidates = [task for task in task_service.list_all(active_only=True) if normalized in task.title.lower()]
    if not candidates:
        return None
    candidates.sort(key=lambda task: (_sort_due_key(task.due_at), -(task.importance + task.urgency)))
    return task_service.mark_done(candidates[0].id)


def _record_daily_state(intent: ParsedIntent, event: InboxEvent) -> None:
    mood = intent.mood
    DailyStateService().record_signal(
        source=event.source,
        raw_text=event.raw_text or "",
        mood_label=mood.mood_label if mood else None,
        energy_level=mood.energy_level if mood else None,
        stress_level=mood.stress_level if mood else None,
    )


def _build_query_reply(intent: ParsedIntent) -> str:
    query = intent.query
    scope = query.scope if query else "today"
    today = datetime.now().date()
    week_end = today + timedelta(days=6)
    priority_filter = (query.filter_priority or "").lower() if query else ""
    min_importance = {"high": 4, "medium": 3, "low": 1}.get(priority_filter, 0)
    tasks = TaskService().list_all(active_only=True)

    selected = []
    for task in tasks:
        if min_importance and task.importance < min_importance:
            continue
        due_date = _extract_due_date(task.due_at)
        if scope == "week":
            if due_date is None or not (today <= due_date <= week_end):
                continue
        elif due_date is not None and due_date > today:
            continue
        selected.append(task)

    if not selected:
        return "今天还没有匹配到待办任务。" if scope != "week" else "这周还没有匹配到待办任务。"

    selected.sort(key=lambda task: (_sort_due_key(task.due_at), -(task.importance + task.urgency), task.title))
    heading = "今天待处理" if scope != "week" else "这周待处理"
    lines = [f"{heading} {len(selected)} 项："]
    for index, task in enumerate(selected[:5], start=1):
        suffix = f"（{_format_due_label(task.due_at)}）" if task.due_at else ""
        lines.append(f"{index}. {task.title}{suffix}")
    if len(selected) > 5:
        lines.append(f"还有 {len(selected) - 5} 项未展开。")
    return "\n".join(lines)


def _build_schedule_reply(intent: ParsedIntent) -> str:
    query = intent.query
    scope = (query.scope if query else "today").lower()
    target = _resolve_target_date(query.target_date if query else None)
    period = (query.time_period if query else None) or ""
    if scope == "week":
        return _format_week_schedule(target)
    return _format_day_schedule(target, period)


def _format_day_schedule(target: date, period: str) -> str:
    from backend.app.data.timetable import WEEKDAY_NAMES, get_classes_for_weekday

    label = f"{target.isoformat()} {WEEKDAY_NAMES[target.weekday()]}"
    classes = [item for item in get_classes_for_weekday(target.weekday()) if _class_in_period(item["start"], period)]
    events = [item for item in CalendarService().list_for_date(target.isoformat()) if _event_in_period(item.start_at, item.end_at, period)]
    if not classes and not events:
        return f"{label} 的{_period_label(period)}暂时没有固定安排。" if period else f"{label} 暂时没有固定安排。"

    lines = [f"{label} 的安排："]
    for course in classes:
        location = f" @ {course['location']}" if course.get("location") else ""
        lines.append(f"- 课程 {course['start']}-{course['end']} {course['name']}{location}")
    for item in sorted(events, key=lambda current: current.start_at):
        location = f" @ {item.location}" if item.location else ""
        lines.append(f"- 事件 {item.start_at[11:16]}-{item.end_at[11:16]} {item.title}{location}")
    return "\n".join(lines)


def _format_week_schedule(target: date) -> str:
    lines = [f"从 {target.isoformat()} 开始这 7 天的固定安排："]
    for offset in range(7):
        lines.extend(_format_day_schedule(target + timedelta(days=offset), "").splitlines()[:3])
    return "\n".join(lines)


def _find_recent_plan_reply(event: InboxEvent) -> str | None:
    with Session(get_engine()) as session:
        statement = (
            select(InboxEvent)
            .where(InboxEvent.source == event.source)
            .where(InboxEvent.sender_id == event.sender_id)
            .order_by(InboxEvent.created_at.desc())  # type: ignore[arg-type]
            .limit(12)
        )
        candidates = list(session.exec(statement).all())
    for candidate in candidates:
        if candidate.id == event.id or not candidate.reply_text:
            continue
        if len(_extract_plan_entries(candidate.reply_text, datetime.now().date())) >= 2:
            return candidate.reply_text
    return None


def _extract_plan_entries(reply_text: str, base_date: date) -> list[dict]:
    entries: list[dict] = []
    for line in reply_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = None
        for pattern in _PLAN_LINE_PATTERNS:
            match = pattern.match(stripped)
            if match:
                break
        if match is None:
            continue
        title = _clean_plan_title(match.group("title"))
        if not title:
            continue
        start_label = _normalize_clock(match.group("start"))
        end_label = _normalize_clock(match.group("end"))
        start_dt = datetime.combine(base_date, _parse_clock(start_label))
        end_dt = datetime.combine(base_date, _parse_clock(end_label))
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)
        entries.append(
            {
                "title": title,
                "start_at": start_dt.isoformat(),
                "due_at": end_dt.isoformat(),
                "estimated_minutes": max(int((end_dt - start_dt).total_seconds() // 60), 1),
                "window_label": f"{start_label}-{end_label}",
            }
        )
    return entries


def _clean_plan_title(raw_title: str) -> str:
    title = raw_title.strip().strip("*").strip()
    title = re.sub(r"^[✅☑✔•\-]+\s*", "", title)
    return title.replace("**", "").strip()


def _extract_rename_directive(raw_text: str) -> tuple[str, str] | None:
    for pattern in _RENAME_PATTERNS:
        match = pattern.search(raw_text)
        if not match:
            continue
        old_value = match.group("old").strip(" ：:，,。")
        new_value = match.group("new").strip(" ：:，,。")
        if old_value and new_value:
            return old_value, new_value
    return None


def _apply_rename_to_entries(entries: list[dict], old_keyword: str, new_title: str) -> bool:
    for entry in entries:
        if old_keyword.lower() in entry["title"].lower():
            entry["title"] = new_title
            return True
    return False


def _looks_like_plan_sync_request(raw_text: str) -> bool:
    return any(keyword in raw_text for keyword in _SYNC_KEYWORDS)


def _looks_like_direct_update_request(raw_text: str) -> bool:
    return any(token in raw_text for token in ("改成", "改为", "换成"))


def _resolve_target_date(target_date: str | None) -> date:
    if not target_date:
        return datetime.now().date()
    try:
        return datetime.fromisoformat(target_date).date()
    except ValueError:
        return datetime.now().date()


def _resolve_target_date_from_text(text: str) -> date | None:
    today = datetime.now().date()
    if "明天" in text:
        return today + timedelta(days=1)
    if "后天" in text:
        return today + timedelta(days=2)
    if "今天" in text or "今晚" in text:
        return today
    return None


def _looks_like_schedule_planning_request(text: str) -> bool:
    schedule_tokens = ("课表", "课程", "日程", "安排")
    planning_tokens = ("规划", "安排一下", "建议", "怎么安排", "帮我排", "然后再")
    return any(token in text for token in schedule_tokens) and any(token in text for token in planning_tokens)


def _class_in_period(start_time: str, period: str) -> bool:
    if not period:
        return True
    try:
        start_hour = int(start_time.split(":")[0])
    except (IndexError, ValueError):
        return True
    if period == "morning":
        return start_hour < 12
    if period == "afternoon":
        return 12 <= start_hour < 18
    if period == "evening":
        return start_hour >= 18
    return True


def _event_in_period(start_at: str, end_at: str, period: str) -> bool:
    if not period:
        return True
    start_dt = datetime.fromisoformat(start_at)
    end_dt = datetime.fromisoformat(end_at)
    boundaries = {
        "morning": (time(0, 0), time(12, 0)),
        "afternoon": (time(12, 0), time(18, 0)),
        "evening": (time(18, 0), time(23, 59, 59)),
    }
    start_bound, end_bound = boundaries.get(period, (time(0, 0), time(23, 59, 59)))
    period_start = datetime.combine(start_dt.date(), start_bound)
    period_end = datetime.combine(start_dt.date(), end_bound)
    return start_dt < period_end and end_dt > period_start


def _period_label(period: str) -> str:
    return {"morning": "上午", "afternoon": "下午", "evening": "晚上"}.get(period, "")


def _infer_event_type(title: str) -> CalendarEventType:
    if any(token in title for token in ("吃饭", "午饭", "晚饭", "早餐", "聚餐")):
        return CalendarEventType.MEAL
    if any(token in title for token in ("开会", "会议", "meeting")):
        return CalendarEventType.MEETING
    if any(token in title for token in ("上课", "课程", "课", "class")):
        return CalendarEventType.CLASS
    if any(token in title for token in ("考试", "测验", "exam")):
        return CalendarEventType.EXAM
    if any(token in title for token in ("跑步", "健身", "运动")):
        return CalendarEventType.EXERCISE
    if any(token in title for token in ("通勤", "坐车", "地铁", "公交")):
        return CalendarEventType.COMMUTE
    return CalendarEventType.OTHER


def _default_event_end(start_at: str) -> str:
    return (datetime.fromisoformat(start_at) + timedelta(hours=1)).isoformat()


def _duration_minutes(start_at: str, end_at: str) -> int:
    start_dt = datetime.fromisoformat(start_at)
    end_dt = datetime.fromisoformat(end_at)
    return max(int((end_dt - start_dt).total_seconds() // 60), 1)


def _normalize_clock(label: str) -> str:
    return _parse_clock(label).strftime("%H:%M")


def _parse_clock(label: str) -> time:
    hour_text, minute_text = label.split(":", 1)
    return time(hour=int(hour_text), minute=int(minute_text))


def _extract_due_date(due_at: str | None):
    if not due_at:
        return None
    try:
        return datetime.fromisoformat(due_at).date()
    except ValueError:
        try:
            return datetime.strptime(due_at[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def _sort_due_key(due_at: str | None) -> tuple[int, str]:
    if not due_at:
        return (1, "9999-99-99T99:99:99")
    return (0, due_at)


def _format_due_label(due_at: str | None) -> str:
    if not due_at:
        return ""
    try:
        return datetime.fromisoformat(due_at).strftime("%m-%d %H:%M")
    except ValueError:
        return due_at[:16]


def get_recent_events(limit: int = 20) -> list[dict]:
    with Session(get_engine()) as session:
        statement = select(InboxEvent).order_by(InboxEvent.created_at.desc()).limit(limit)  # type: ignore[arg-type]
        events = session.exec(statement).all()
    return [
        {
            "id": item.id,
            "source": item.source,
            "sender_id": item.sender_id[:8] + "..." if len(item.sender_id) > 8 else item.sender_id,
            "message_type": item.message_type,
            "raw_text": item.raw_text,
            "intent_type": item.intent_type,
            "confidence": item.confidence,
            "status": item.status,
            "reply_text": item.reply_text,
            "created_at": item.created_at,
        }
        for item in events
    ]


def _save_event(event: InboxEvent) -> None:
    with Session(get_engine()) as session:
        session.merge(event)
        session.commit()
