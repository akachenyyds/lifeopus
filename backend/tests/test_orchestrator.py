"""Tests for ResponseOrchestrator — second-level routing decisions."""

from backend.app.schemas.intent_schema import IntentType, ParsedIntent, TaskIntentPayload
from backend.app.services.response_orchestrator import ResponseMode, ResponseOrchestrator


def _make_intent(intent_type: IntentType, confidence: float = 0.9, **kwargs) -> ParsedIntent:
    """Helper to build a ParsedIntent for testing."""
    return ParsedIntent(
        intent=intent_type,
        confidence=confidence,
        reply="test reply",
        **kwargs,
    )


class TestOrchestratorExecuteMode:
    """Explicit execution keywords should always produce EXECUTE."""

    def test_explicit_create_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        mode = orch.decide_mode(intent, "帮我创建一个概率论作业任务")
        assert mode == ResponseMode.EXECUTE

    def test_explicit_sync_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        mode = orch.decide_mode(intent, "把概率论作业同步到滴答")
        assert mode == ResponseMode.EXECUTE

    def test_complete_task_direct(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.COMPLETE_TASK)
        mode = orch.decide_mode(intent, "标记完成概率论作业")
        assert mode == ResponseMode.EXECUTE

    def test_cancel_task_direct(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CANCEL_TASK)
        mode = orch.decide_mode(intent, "取消概率论复习")
        assert mode == ResponseMode.EXECUTE


class TestOrchestratorAdviseMode:
    """Advice-seeking phrases should produce ADVISE."""

    def test_how_to_arrange(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.QUERY_SCHEDULE)
        mode = orch.decide_mode(intent, "明天下午怎么安排比较好")
        assert mode == ResponseMode.ADVISE

    def test_what_do_you_think(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        mode = orch.decide_mode(intent, "你觉得我应该先复习概率论还是离散")
        assert mode == ResponseMode.ADVISE

    def test_suggestion_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.ADJUST_SCHEDULE)
        mode = orch.decide_mode(intent, "帮我看看明天的安排合理吗")
        assert mode == ResponseMode.ADVISE

    def test_query_intents_default_to_execute(self):
        orch = ResponseOrchestrator()
        for intent_type in [IntentType.QUERY_TODAY_TASKS, IntentType.QUERY_WEEK_TASKS, IntentType.QUERY_GOALS]:
            intent = _make_intent(intent_type)
            mode = orch.decide_mode(intent, "我今天有什么任务")
            assert mode == ResponseMode.EXECUTE, f"Expected EXECUTE for {intent_type}"


class TestOrchestratorAnalyzeMode:
    """Retrospective analysis keywords should produce ANALYZE."""

    def test_why_always_fail(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.GENERAL_CHAT)
        # GENERAL_CHAT gets early-returned before orchestrator in inbox_service,
        # but the orchestrator itself should return ANALYZE for these keywords
        mode = orch.decide_mode(intent, "为什么总完不成计划")
        assert mode == ResponseMode.ANALYZE

    def test_review_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.QUERY_TODAY_TASKS)
        mode = orch.decide_mode(intent, "帮我复盘一下这周的完成率")
        assert mode == ResponseMode.ANALYZE

    def test_trend_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.QUERY_WEEK_TASKS)
        mode = orch.decide_mode(intent, "分析一下最近的任务趋势")
        assert mode == ResponseMode.ANALYZE


class TestOrchestratorConfirmMode:
    """Schedule adjustments and batch operations should produce CONFIRM."""

    def test_adjust_schedule_without_execute_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.ADJUST_SCHEDULE)
        mode = orch.decide_mode(intent, "帮我把下午的安排调一下")
        assert mode == ResponseMode.CONFIRM

    def test_batch_without_execute_keyword(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.BATCH)
        mode = orch.decide_mode(intent, "我想安排一下明天的复习")
        assert mode == ResponseMode.CONFIRM

    def test_confirmation_resolves_to_execute(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.ADJUST_SCHEDULE)
        mode = orch.decide_mode(intent, "确认", has_pending_confirmation=True)
        assert mode == ResponseMode.EXECUTE


class TestOrchestratorTentative:
    """Tentative phrasing on execute intents should produce ADVISE."""

    def test_tentative_create_task(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        mode = orch.decide_mode(intent, "我想明天下午复习概率论")
        assert mode == ResponseMode.ADVISE

    def test_tentative_overridden_by_explicit(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        # "我想" is tentative but "创建" is explicit → EXECUTE wins
        mode = orch.decide_mode(intent, "我想创建一个概率论复习任务")
        assert mode == ResponseMode.EXECUTE


class TestOrchestratorFormatting:
    """Test wrapper formatting methods."""

    def test_advice_wrapper_adds_disclaimer(self):
        orch = ResponseOrchestrator()
        intent = _make_intent(IntentType.CREATE_TASK, task=TaskIntentPayload(title="Test"))
        result = orch.format_advice_wrapper("建议你下午复习", intent)
        assert "建议草案" in result
        assert "确认" in result

    def test_confirm_wrapper_adds_pending(self):
        orch = ResponseOrchestrator()
        result = orch.format_confirm_wrapper("方案如下：...")
        assert "待确认" in result
        assert "确认" in result
