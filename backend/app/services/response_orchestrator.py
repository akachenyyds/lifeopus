"""Response Orchestrator — second-level routing that decides HOW to handle an intent.

Sits between IntentParser and the execution layer in inbox_service.
Decides whether to execute immediately, advise first, or ask for confirmation.
"""

from __future__ import annotations

import logging
import re
from enum import Enum

from backend.app.schemas.intent_schema import IntentType, ParsedIntent

logger = logging.getLogger(__name__)


class ResponseMode(str, Enum):
    """How the system should respond to a parsed intent."""

    EXECUTE = "execute"     # Direct write operation (create task, complete, cancel, sync)
    ADVISE = "advise"       # Give advice/analysis, do NOT mutate state
    CONFIRM = "confirm"     # Present a plan and wait for user confirmation
    ANALYZE = "analyze"     # Pull stats and do retrospective analysis
    CHAT = "chat"           # Pure conversation, no structured action


# ── Intent → default mode mapping ────────────────────────────

_EXECUTE_INTENTS = {
    IntentType.CREATE_TASK,
    IntentType.UPDATE_TASK,
    IntentType.COMPLETE_TASK,
    IntentType.CANCEL_TASK,
    IntentType.CREATE_CALENDAR_EVENT,
    IntentType.LOG_MOOD,
    IntentType.CREATE_GOAL,
}

_QUERY_INTENTS = {
    IntentType.QUERY_TODAY_TASKS,
    IntentType.QUERY_WEEK_TASKS,
    IntentType.QUERY_SCHEDULE,
    IntentType.QUERY_GOALS,
}

_CHAT_INTENTS = {
    IntentType.GENERAL_CHAT,
    IntentType.UNKNOWN,
    IntentType.LOG_NOTE,
}

# ── Keyword patterns ─────────────────────────────────────────

# User explicitly wants execution
_EXECUTE_KEYWORDS = (
    "创建", "同步", "加到滴答", "推到滴答", "写入系统",
    "帮我记", "帮我加", "帮我建", "标记完成", "取消",
    "删掉", "删除", "确认", "执行", "导入",
)

# User is asking for advice, not execution
_ADVISE_KEYWORDS = (
    "怎么安排", "你觉得", "建议", "应该", "要不要",
    "帮我看看", "怎么办", "合理吗", "你说呢",
    "帮我想想", "怎么规划", "怎么调整",
)

# User is asking for retrospective analysis
_ANALYZE_KEYWORDS = (
    "为什么总", "完成率", "最近", "什么原因", "分析一下",
    "复盘", "回顾", "总结", "趋势", "改进",
    "什么时候状态", "精力", "哪类任务",
)

# Confirmation keywords (user confirming a previous suggestion)
_CONFIRM_ACCEPT_KEYWORDS = (
    "确认", "可以", "就这样", "好的", "行", "执行吧",
    "没问题", "同意", "就按这个", "确定",
)


class ResponseOrchestrator:
    """Decides how to handle a parsed intent: execute, advise, or confirm."""

    def decide_mode(
        self,
        intent: ParsedIntent,
        raw_text: str,
        has_pending_confirmation: bool = False,
    ) -> ResponseMode:
        """Determine the response mode based on intent type and user phrasing.

        Args:
            intent: The parsed intent from IntentParserService.
            raw_text: The original user message text.
            has_pending_confirmation: Whether there's a pending plan awaiting confirmation.

        Returns:
            The appropriate ResponseMode.
        """
        text = raw_text.strip()

        # ── Priority 1: User confirming a previous suggestion ──
        if has_pending_confirmation and self._is_confirmation(text):
            return ResponseMode.EXECUTE

        # ── Priority 2: Explicit execution keywords override intent ──
        if self._has_execute_signal(text):
            return ResponseMode.EXECUTE

        # ── Priority 3: Analyze keywords → retrospective mode ──
        if self._has_analyze_signal(text):
            return ResponseMode.ANALYZE

        # ── Priority 4: Advise keywords → advice mode ──
        if self._has_advise_signal(text):
            return ResponseMode.ADVISE

        # ── Priority 5: Intent-based default mapping ──
        if intent.intent in _EXECUTE_INTENTS:
            # Even for "execute" intents, check if the phrasing is tentative
            if self._is_tentative(text):
                return ResponseMode.ADVISE
            return ResponseMode.EXECUTE

        if intent.intent == IntentType.ADJUST_SCHEDULE:
            # Schedule adjustments should be confirmed before execution
            return ResponseMode.CONFIRM

        if intent.intent in _QUERY_INTENTS:
            return ResponseMode.EXECUTE

        if intent.intent == IntentType.BATCH:
            # Batch with explicit action verbs → execute; otherwise confirm
            if self._has_execute_signal(text):
                return ResponseMode.EXECUTE
            return ResponseMode.CONFIRM

        # ── Default: chat ──
        return ResponseMode.CHAT

    def format_advice_wrapper(self, advice_text: str, intent: ParsedIntent) -> str:
        """Wrap an advice response with a confirmation prompt if actionable."""
        if intent.intent in _EXECUTE_INTENTS or intent.intent == IntentType.ADJUST_SCHEDULE:
            disclaimer = "\n\n\U0001f4a1 "
            disclaimer += "这是建议草案，不代表已执行。如果确认要写入系统或同步滴答，回复「确认」。"
            return advice_text + disclaimer
        return advice_text

    def format_confirm_wrapper(self, plan_text: str) -> str:
        """Wrap a confirmation-pending response."""
        suffix = "\n\n\u23f3 "
        suffix += "以上方案待确认。回复「确认」我就执行，或者告诉我要修改哪里。"
        return plan_text + suffix

    # ── Private helpers ──────────────────────────────────────

    def _is_confirmation(self, text: str) -> bool:
        """Check if user is confirming a previous suggestion."""
        cleaned = text.strip().rstrip("。！!.~")
        if len(cleaned) <= 6 and any(kw in cleaned for kw in _CONFIRM_ACCEPT_KEYWORDS):
            return True
        return False

    def _has_execute_signal(self, text: str) -> bool:
        """Check if text contains explicit execution keywords."""
        return any(kw in text for kw in _EXECUTE_KEYWORDS)

    def _has_advise_signal(self, text: str) -> bool:
        """Check if text contains advice-seeking keywords."""
        return any(kw in text for kw in _ADVISE_KEYWORDS)

    def _has_analyze_signal(self, text: str) -> bool:
        """Check if text contains retrospective analysis keywords."""
        return any(kw in text for kw in _ANALYZE_KEYWORDS)

    def _is_tentative(self, text: str) -> bool:
        """Check if the phrasing is tentative despite being an execute intent.

        Example: "我想明天下午复习概率论" — intent is CREATE_TASK
        but phrasing is more of a thought than a command.
        """
        tentative_patterns = (
            "我想", "我在想", "打算", "计划",
            "要不", "考虑", "可能",
        )
        # Only tentative if these appear at the start of the message
        for pattern in tentative_patterns:
            if text.startswith(pattern):
                # But not if followed by explicit execution words
                if not self._has_execute_signal(text):
                    return True
        return False


# ── Singleton ────────────────────────────────────────────────

_orchestrator: ResponseOrchestrator | None = None


def get_orchestrator() -> ResponseOrchestrator:
    """Get or create the ResponseOrchestrator singleton."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = ResponseOrchestrator()
    return _orchestrator
