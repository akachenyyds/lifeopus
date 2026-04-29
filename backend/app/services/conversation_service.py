"""Personalized conversational fallback for chat-like requests."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.data.timetable import WEEKDAY_NAMES, format_today_schedule, get_classes_for_weekday
from backend.app.data.user_profile import USER_PROFILE, get_operating_system_prompt, get_profile_summary
from backend.app.database import get_engine
from backend.app.llm.provider_factory import get_llm_provider
from backend.app.models.inbox_event import InboxEvent
from backend.app.services.calendar_service import CalendarService
from backend.app.services.goal_service import get_goal_service
from backend.app.services.memory_service import get_memory_service
from backend.app.services.task_service import TaskService
from backend.app.services.telegram_followup_service import list_recent_answered_reflections


class ConversationService:
    """Build a rich personal context and ask the LLM for a direct reply."""

    def __init__(self, provider=None):
        self.provider = provider or get_llm_provider()

    def reply(self, user_message: str) -> str:
        """Return a personalized conversational reply."""
        prompt = self._build_prompt(user_message)
        try:
            result = (self.provider.generate_text(prompt) or "").strip()
        except Exception:
            result = ""

        if not result or result.startswith("[LLM Error"):
            return self._fallback_reply(user_message)
        return result

    def _build_prompt(self, user_message: str) -> str:
        today = date.today()
        today_label = f"{today.isoformat()} {WEEKDAY_NAMES[today.weekday()]}"
        focus_date = self._resolve_focus_date(user_message, today)
        focus_period = self._resolve_focus_period(user_message)
        focus_label = f"{focus_date.isoformat()} {WEEKDAY_NAMES[focus_date.weekday()]}"
        mode = self._infer_response_mode(user_message)
        goals = get_goal_service().get_goals_summary()

        return f"""你是 {USER_PROFILE["name"]} 的 LifeOps 私人助理。你当前的职责是“给建议、概括、解释、聊天”，并像真正懂用户节奏的执行教练那样做判断。你不是纯陪聊，也不是只会复述上下文的问答机器人。除非系统明确告诉你已经执行成功，否则你不能擅自声称自己已经创建、同步或修改了任何数据。
## 用户档案
{get_profile_summary()}

{get_operating_system_prompt()}

## 当前上下文
- 今天: {today_label}
- 时区: {settings.timezone}
- 今日课表:
{format_today_schedule(today.weekday())}
- 用户当前关注日期: {focus_label}
- 用户当前关注时间段: {self._format_period_label(focus_period)}

## 相关日期的课表与固定事件
{self._build_schedule_context(focus_date, focus_period)}

## 最近执行画像
{self._build_behavioral_memory()}

## 今日固定事件
{self._build_today_events_summary(today)}

## 当前活跃任务
{self._build_active_tasks_summary(today)}

## 当前目标
{goals}

## 最近对话
{self._build_recent_dialogue()}

## 最近自动追问反馈
{self._build_reflection_context()}

## 最近 Markdown 记录
{self._build_markdown_context()}

## 用户最新消息
{user_message}

## 当前回答模式
- 模式: {mode}
- 用户当前关注日期: {focus_label}
- 用户当前关注时间段: {self._format_period_label(focus_period)}

## 当前回答协议
{self._build_mode_protocol(mode, focus_date, focus_period)}

## 回答要求
1. 直接回答，不要说“我没听懂”或“信息不足无法判断”这种推脱话。
2. 先给结论，再给理由，再给具体动作；不要把结论藏在后面。
3. 如果用户在问建议、安排、聊天、总结、概括、优化 markdown，都结合上下文给出实用回答，不要泛泛而谈。
4. 如果用户提到“今天下午 / 今晚 / 明天”等时间段，要优先使用那一天的课程、固定事件、活跃任务、最近执行画像和自动追问反馈来回答。
5. 如果日程已经过载，要明确说“该砍什么、该延后什么”，不要继续往里堆任务。
6. 如果用户目标很多，你要主动压缩成最有价值的 1 到 3 个重点，而不是把所有想法平均展开。
7. 除非系统已经明确告诉你某个任务真的写入成功，否则不要说“我已经创建 / 同步 / 修改好了”。
8. 如果用户想要真正落到系统或滴答，但当前这条消息本身只是聊天建议，你可以明确说“这是建议草案，不代表已执行”。
9. 不要输出 JSON，不要写官话，不要套模板式安慰。
10. 不要给模棱两可的建议；如果需要取舍，就直接给出取舍。"""

    def _build_today_events_summary(self, today: date) -> str:
        events = CalendarService().list_for_date(today.isoformat())
        if not events:
            return "- 暂无额外固定事件"

        lines = []
        for event in sorted(events, key=lambda item: item.start_at)[:6]:
            lines.append(f"- {event.start_at[11:16]}-{event.end_at[11:16]} {event.title}")
        return "\n".join(lines)

    def _build_active_tasks_summary(self, today: date) -> str:
        tasks = TaskService().list_all(active_only=True)
        if not tasks:
            return "- 当前没有未完成任务"

        def sort_key(task):
            if not task.due_at:
                return (3, "9999-99-99T99:99:99", -(task.importance + task.urgency), task.title)

            due_date = task.due_at[:10]
            if due_date == today.isoformat():
                bucket = 0
            elif due_date < today.isoformat():
                bucket = 1
            else:
                bucket = 2
            return (bucket, task.due_at, -(task.importance + task.urgency), task.title)

        lines = []
        for task in sorted(tasks, key=sort_key)[:8]:
            if task.due_at:
                if task.due_at[:10] == today.isoformat():
                    due_label = f"今天 {task.due_at[11:16]}"
                elif task.due_at[:10] < today.isoformat():
                    due_label = f"已过期 {task.due_at[:16]}"
                else:
                    due_label = task.due_at[:16]
            else:
                due_label = "未设截止"

            lines.append(
                f"- {task.title} | {due_label} | 重要度 {task.importance} | 紧急度 {task.urgency}"
            )
        return "\n".join(lines)

    def _build_recent_dialogue(self) -> str:
        with Session(get_engine()) as session:
            statement = (
                select(InboxEvent)
                .where(InboxEvent.source.in_(["web", "telegram"]))  # type: ignore[attr-defined]
                .order_by(InboxEvent.created_at.desc())  # type: ignore[arg-type]
                .limit(4)
            )
            events = list(session.exec(statement).all())

        if not events:
            return "- 暂无最近对话"

        lines = []
        for event in reversed(events):
            if event.raw_text:
                lines.append(f"- 用户: {self._truncate(event.raw_text.strip(), 80)}")
            if event.reply_text:
                lines.append(f"- 助手: {self._truncate(event.reply_text.strip(), 80)}")
        return "\n".join(lines)

    def _load_recent_markdown_entries(self) -> list[tuple[Path, str]]:
        save_dir = Path(settings.markdown_logs_dir)
        if not save_dir.exists():
            return []

        long_term_memory_path = save_dir / "long_term_memory.md"
        files = sorted(
            [
                path
                for path in save_dir.glob("*.md")
                if path.is_file() and path != long_term_memory_path
            ],
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )[:2]
        entries: list[tuple[Path, str]] = []
        if long_term_memory_path.exists():
            entries.append(
                (
                    long_term_memory_path,
                    long_term_memory_path.read_text(encoding="utf-8", errors="ignore"),
                )
            )
        for path in files:
            entries.append((path, path.read_text(encoding="utf-8", errors="ignore")))
        return entries

    def _build_markdown_context(self) -> str:
        markdown_entries = self._load_recent_markdown_entries()
        if not markdown_entries:
            return "- 暂无 markdown 记录"

        snippets: list[str] = []
        for path, text in markdown_entries:
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            preview = " | ".join(lines[:6])
            snippets.append(f"- {path.name}: {self._truncate(preview, 180)}")
        return "\n".join(snippets)

    def _build_reflection_context(self) -> str:
        reflections = list_recent_answered_reflections(limit=3)
        if not reflections:
            return "- 暂无自动追问反馈"

        lines = []
        for item in reflections:
            answered_at = item.answered_at[:16] if item.answered_at else "未知时间"
            response = self._truncate((item.response_text or "").strip(), 120)
            lines.append(f"- {answered_at} | {item.source_title}: {response}")
        return "\n".join(lines)

    def _build_behavioral_memory(self) -> str:
        """Build a statistics-driven behavioral profile from MemoryService."""
        try:
            model = get_memory_service().get_user_model(window_days=7)
            return model.to_prompt_block()
        except Exception:
            return "- 行为数据不足，按默认画像判断。"
    def _fallback_reply(self, user_message: str) -> str:
        text = user_message.strip()
        lowered = text.lower()
        focus_date = self._resolve_focus_date(text, date.today())
        focus_period = self._resolve_focus_period(text)
        mode = self._infer_response_mode(text)

        if "markdown" in lowered or "总结" in text or "概括" in text:
            return (
                "结论：先别继续堆内容，先把 Markdown 收成固定骨架。"
                "最适合你的结构是“今天目标 / 当前进展 / 卡点 / 下一步 / 明天第一优先级”这五段，"
                "这样后续总结和个性化建议都会更准。"
            )

        if any(token in text for token in ("课表", "课程", "日程")):
            summary = self._build_schedule_context(focus_date, focus_period)
            return (
                f"我先按系统里的固定安排看了一下：\n{summary}\n"
                "如果你要，我可以继续基于这份安排，把真正该做的 2 到 4 件事直接排出来。"
            )

        if mode == "planning":
            return (
                "结论：先把最关键、最耗脑的那一件顶上去，其他事情往后排。"
                "对你来说，上午留给专业课和高价值输出，下午只放轻任务或备课，晚上再做复习和整理。"
                "这条回复是建议草案，不代表我已经替你创建或同步任务。"
            )

        return (
            "我会先按你现在的任务、课程、目标和最近反馈来理解这句话。"
            "如果你要我真的把安排写入系统或同步滴答，可以直接说“帮我创建并同步”。"
        )

    def _truncate(self, text: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        return text[: limit - 1] + "…"

    def _build_schedule_context(self, target: date, period: str | None) -> str:
        classes = [
            item
            for item in get_classes_for_weekday(target.weekday())
            if self._class_in_period(item["start"], period)
        ]
        events = [
            item
            for item in CalendarService().list_for_date(target.isoformat())
            if self._event_in_period(item.start_at, item.end_at, period)
        ]

        if not classes and not events:
            return f"{target.isoformat()} {WEEKDAY_NAMES[target.weekday()]} 暂时没有固定安排。"

        lines = [f"{target.isoformat()} {WEEKDAY_NAMES[target.weekday()]} 的固定安排："]
        seen: set[tuple[str, str, str]] = set()

        for course in classes:
            key = (course["start"], course["end"], course["name"])
            if key in seen:
                continue
            seen.add(key)
            location = f" @ {course['location']}" if course.get("location") else ""
            lines.append(f"- 课程 {course['start']}-{course['end']} {course['name']}{location}")

        for item in sorted(events, key=lambda current: current.start_at):
            key = (item.start_at[11:16], item.end_at[11:16], item.title)
            if key in seen:
                continue
            seen.add(key)
            location = f" @ {item.location}" if item.location else ""
            lines.append(f"- 事件 {item.start_at[11:16]}-{item.end_at[11:16]} {item.title}{location}")

        return "\n".join(lines)

    def _resolve_focus_date(self, text: str, today: date) -> date:
        if "明天" in text:
            return today + timedelta(days=1)
        if "后天" in text:
            return today + timedelta(days=2)
        if "昨天" in text:
            return today - timedelta(days=1)
        return today

    def _resolve_focus_period(self, text: str) -> str | None:
        if "下午" in text:
            return "afternoon"
        if "上午" in text or "早上" in text:
            return "morning"
        if "晚上" in text or "今晚" in text:
            return "evening"
        return None

    def _class_in_period(self, start_time: str, period: str | None) -> bool:
        if not period:
            return True
        try:
            start_hour = int(start_time.split(":", 1)[0])
        except (IndexError, ValueError):
            return True
        if period == "morning":
            return start_hour < 12
        if period == "afternoon":
            return 12 <= start_hour < 18
        if period == "evening":
            return start_hour >= 18
        return True

    def _event_in_period(self, start_at: str, end_at: str, period: str | None) -> bool:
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

    def _format_period_label(self, period: str | None) -> str:
        return {
            "morning": "上午",
            "afternoon": "下午",
            "evening": "晚上",
        }.get(period or "", "全天")

    def _infer_response_mode(self, text: str) -> str:
        lowered = text.lower()
        if "markdown" in lowered or any(token in text for token in ("优化", "重写", "整理成", "格式")):
            return "markdown"
        if any(token in text for token in ("总结", "概括", "复盘", "提炼")):
            return "summary"
        if any(token in text for token in ("课表", "课程", "日程")) and any(
            token in text for token in ("规划", "安排", "建议", "怎么")
        ):
            return "schedule_planning"
        if any(token in text for token in ("建议", "怎么安排", "规划", "计划", "下午", "今晚", "明天")):
            return "planning"
        return "general"

    def _build_mode_protocol(self, mode: str, focus_date: date, focus_period: str | None) -> str:
        label = f"{focus_date.isoformat()} {WEEKDAY_NAMES[focus_date.weekday()]}"
        period_label = self._format_period_label(focus_period)
        protocols = {
            "schedule_planning": (
                f"1. 先用一句话判断 {label}{period_label} 的关键约束是什么。\n"
                "2. 明确指出哪些时间已经被课程或固定事件占掉。\n"
                "3. 再给 2 到 4 个最值得做的安排，优先专业课、DDL、家教准备。\n"
                "4. 如果时间不够，要明确砍掉什么，不要平均分配注意力。"
            ),
            "planning": (
                "1. 先给一句明确结论：现在最该做什么。\n"
                "2. 再给 2 到 4 个动作或时间块，每个都说明目的。\n"
                "3. 优先级顺序必须体现：专业课和截止日期 > 固定承诺 > 探索类事项。\n"
                "4. 如果已经过载，直接建议删减，不要继续扩充计划。"
            ),
            "markdown": (
                "1. 先指出这份内容现在最大的问题是什么。\n"
                "2. 直接给更适合用户的结构，而不是只讲原则。\n"
                "3. 如果合适，可以产出可直接使用的小模板或标题骨架。\n"
                "4. 输出风格要简洁、可执行，方便后续继续喂给模型。"
            ),
            "summary": (
                "1. 先给一句诊断或总判断。\n"
                "2. 再提炼 2 到 4 个最关键结论。\n"
                "3. 最后指出下一步最值得做的一个动作。\n"
                "4. 不要把所有细节都展开，重点是帮用户看清主线。"
            ),
            "general": (
                "1. 先回应真正问题，不要兜圈子。\n"
                "2. 尽量结合用户近期任务、课程、目标和反馈给出有方向的建议。\n"
                "3. 用朋友口吻，但判断要明确，不要空泛安慰。"
            ),
        }
        return protocols.get(mode, protocols["general"])
