"""Regression tests for personalized conversation prompting."""

from datetime import datetime

from sqlmodel import Session

from backend.app.database import get_engine
from backend.app.models.auto_reflection import AutoReflection
from backend.app.services.conversation_service import ConversationService


class _NoopProvider:
    def generate_text(self, prompt: str) -> str:  # noqa: ARG002
        return ""


def test_prompt_includes_personal_operating_system_and_behavioral_memory():
    """The conversation prompt should carry explicit personal decision rules, not just raw profile facts."""
    service = ConversationService(provider=_NoopProvider())

    prompt = service._build_prompt("今天下午我该先做什么？")

    assert "## 个人操作系统" in prompt
    assert "先保专业课和明确截止日期" in prompt
    assert "不要给模棱两可的建议" in prompt
    assert "## 最近执行画像" in prompt
    assert "## 当前回答协议" in prompt


def test_prompt_switches_to_markdown_mode_protocol():
    """Markdown requests should trigger a different response protocol than generic planning chat."""
    service = ConversationService(provider=_NoopProvider())

    prompt = service._build_prompt("你帮我把这段 markdown 优化一下")

    assert "- 模式: markdown" in prompt
    assert "直接给更适合用户的结构" in prompt


def test_prompt_switches_to_schedule_planning_mode_protocol():
    """Schedule-aware planning should mention the requested day and schedule-planning instructions."""
    service = ConversationService(provider=_NoopProvider())

    prompt = service._build_prompt("你先读取一下我明天的课表，然后再规划")

    assert "- 模式: schedule_planning" in prompt
    assert "明天" not in prompt or "用户当前关注日期" in prompt
    assert "明确指出哪些时间已经被课程或固定事件占掉" in prompt


def test_prompt_includes_recent_auto_reflection_feedback():
    """Recent autonomous follow-up replies should be available to the chat prompt."""
    service = ConversationService(provider=_NoopProvider())
    now = datetime(2026, 4, 28, 20, 30, 0)

    with Session(get_engine()) as session:
        session.add(
            AutoReflection(
                id="reflect_prompt_ctx",
                source_type="task",
                source_id="task_ctx",
                source_title="家教备课",
                telegram_user_id="12345",
                scheduled_for=now.isoformat(),
                prompt_text="test",
                sent_at=now.isoformat(),
                answered_at=now.isoformat(),
                response_text="有点累，而且后半段开始卡住了。",
            )
        )
        session.commit()

    prompt = service._build_prompt("今天晚上我该怎么安排？")

    assert "## 最近自动追问反馈" in prompt
    assert "家教备课" in prompt
    assert "有点累" in prompt
