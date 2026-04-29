"""Intent parser service for structured actions and chat fallback."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from backend.app.config import settings
from backend.app.data.timetable import format_today_schedule
from backend.app.data.user_profile import USER_PROFILE
from backend.app.llm.provider_factory import get_llm_provider
from backend.app.schemas.intent_schema import (
    CompleteTaskPayload,
    EventIntentPayload,
    IntentType,
    ParsedIntent,
    QueryIntentPayload,
    TaskIntentPayload,
)

if TYPE_CHECKING:
    from backend.app.llm.base_provider import BaseLLMProvider

logger = logging.getLogger(__name__)

_TIME_RANGE_RE = re.compile(
    r"(?P<start_hour>\d{1,2})(?:[:点](?P<start_min>\d{1,2}))?"
    r"\s*(?:到|至|-|~)\s*"
    r"(?P<end_hour>\d{1,2})(?:[:点](?P<end_min>\d{1,2}))?"
)


_EVENT_KEYWORDS = (
    "\u5403\u996d",
    "\u805a\u9910",
    "\u89c1\u9762",
    "\u5f00\u4f1a",
    "\u4f1a\u8bae",
    "\u4e0a\u8bfe",
    "\u7ea6",
    "\u65e5\u7a0b",
    "\u4e0a\u5bb6\u6559",
    "\u5bb6\u6559",
)
_SCHEDULED_BLOCK_KEYWORDS = (
    "\u590d\u4e60",
    "\u5b66\u4e60",
    "\u6574\u7406",
    "\u5199",
    "\u505a",
    "\u51c6\u5907",
    "\u5904\u7406",
    "\u8fd0\u52a8",
    "\u5065\u8eab",
    "\u9605\u8bfb",
    "\u7ec3\u4e60",
)
_WEEKDAY_TOKEN_MAP = {
    "\u5468\u4e00": "MO",
    "\u5468\u4e8c": "TU",
    "\u5468\u4e09": "WE",
    "\u5468\u56db": "TH",
    "\u5468\u4e94": "FR",
    "\u5468\u516d": "SA",
    "\u5468\u65e5": "SU",
    "\u5468\u5929": "SU",
    "\u661f\u671f\u4e00": "MO",
    "\u661f\u671f\u4e8c": "TU",
    "\u661f\u671f\u4e09": "WE",
    "\u661f\u671f\u56db": "TH",
    "\u661f\u671f\u4e94": "FR",
    "\u661f\u671f\u516d": "SA",
    "\u661f\u671f\u65e5": "SU",
    "\u661f\u671f\u5929": "SU",
}


class IntentParserService:
    """Parse natural language into structured intents using LLM and heuristics."""

    def __init__(self):
        self._provider = None

    @property
    def provider(self) -> "BaseLLMProvider":
        if self._provider is None:
            self._provider = get_llm_provider()
        return self._provider

    def parse(self, text: str) -> ParsedIntent:
        """Parse a natural-language message into a structured intent."""
        normalized = (text or "").strip()
        if not normalized:
            return ParsedIntent(
                intent=IntentType.UNKNOWN,
                confidence=0.0,
                reply="\u6d88\u606f\u662f\u7a7a\u7684\uff0c\u6362\u53e5\u8bdd\u8bd5\u8bd5\u3002",
            )

        heuristic_guess = self._heuristic_parse(normalized)

        try:
            prompt = self._build_prompt(normalized)
            result = self.provider.generate_structured(prompt, "ParsedIntent")
            result = self._normalize_result(normalized, result)

            if result:
                intent = ParsedIntent(**result)
                logger.info(
                    "Parsed intent: %s (confidence=%.2f) from: %s",
                    intent.intent.value,
                    intent.confidence,
                    normalized[:80],
                )
                if heuristic_guess and heuristic_guess.intent != IntentType.UNKNOWN:
                    return self._prefer_safer_intent(heuristic_guess, intent)
                return intent
        except Exception as exc:
            logger.error("Intent parsing failed: %s", exc, exc_info=True)

        return heuristic_guess or self._default_unknown_reply()

    def _build_prompt(self, text: str) -> str:
        from backend.app.prompts.intent_prompt import build_intent_prompt

        now = datetime.now()
        weekday_names = ["\u5468\u4e00", "\u5468\u4e8c", "\u5468\u4e09", "\u5468\u56db", "\u5468\u4e94", "\u5468\u516d", "\u5468\u65e5"]

        return build_intent_prompt(
            user_name=USER_PROFILE["name"],
            identity=USER_PROFILE["identity"],
            semester=USER_PROFILE["semester"],
            courses_text=", ".join(USER_PROFILE["courses"]),
            energy_pattern=USER_PROFILE["energy_pattern"],
            peak_hours=USER_PROFILE["peak_hours"],
            low_hours=USER_PROFILE["low_hours"],
            academic_goal=USER_PROFILE["academic_goal"],
            strengths=", ".join(USER_PROFILE["strengths"]),
            weaknesses=", ".join(USER_PROFILE["weaknesses"]),
            comm_style=USER_PROFILE["communication_style"],
            goals_text="\n".join(
                f"  - [{g['priority']}] {g['title']} ({g['category']})"
                for g in USER_PROFILE["semester_goals"]
            ),
            today=now.strftime("%Y-%m-%d"),
            tomorrow=(now + timedelta(days=1)).strftime("%Y-%m-%d"),
            day_after=(now + timedelta(days=2)).strftime("%Y-%m-%d"),
            current_time=now.strftime("%H:%M"),
            weekday=weekday_names[now.weekday()],
            tomorrow_weekday=weekday_names[(now.weekday() + 1) % 7],
            day_after_weekday=weekday_names[(now.weekday() + 2) % 7],
            timezone=settings.timezone,
            today_schedule=format_today_schedule(now.weekday()),
            user_message=text,
        )

    def _normalize_result(self, text: str, result: dict[str, Any] | None) -> dict[str, Any]:
        if not result:
            return {}

        for key in ("task", "event", "mood", "query", "complete"):
            if key in result and isinstance(result[key], dict):
                values = [value for value in result[key].values() if value is not None]
                if not values:
                    result[key] = None

        # Normalize sub_intents for batch responses
        if result.get("intent") == "batch" and isinstance(result.get("sub_intents"), list):
            cleaned = []
            for sub in result["sub_intents"]:
                if not isinstance(sub, dict):
                    continue
                for key in ("task", "event", "mood", "query", "complete"):
                    if key in sub and isinstance(sub[key], dict):
                        vals = [v for v in sub[key].values() if v is not None]
                        if not vals:
                            sub[key] = None
                sub.setdefault("reply", "")
                sub.setdefault("sub_intents", None)
                cleaned.append(sub)
            result["sub_intents"] = cleaned or None

        if result.get("intent") == IntentType.UNKNOWN.value and self._looks_like_general_chat(text):
            result["intent"] = IntentType.GENERAL_CHAT.value
            result["confidence"] = max(float(result.get("confidence", 0.0)), 0.72)
            result["reply"] = result.get("reply") or "\u6211\u6309\u4f60\u7684\u4e0a\u4e0b\u6587\u6765\u60f3\u60f3\u3002"

        if result.get("intent") == IntentType.UNKNOWN.value and self._looks_like_update_request(text):
            result["intent"] = IntentType.UPDATE_TASK.value
            result["confidence"] = max(float(result.get("confidence", 0.0)), 0.76)
            result["reply"] = result.get("reply") or "\u6211\u5148\u6309\u4f60\u7684\u4fee\u6539\u8981\u6c42\u5904\u7406\u3002"

        if result.get("intent") == IntentType.QUERY_SCHEDULE.value:
            query = result.get("query") or {}
            result["query"] = self._merge_schedule_query_hints(text, query)
            result["confidence"] = max(float(result.get("confidence", 0.0)), 0.75)

        return result

    def _prefer_safer_intent(self, heuristic: ParsedIntent, llm_intent: ParsedIntent) -> ParsedIntent:
        if llm_intent.intent == IntentType.UNKNOWN and heuristic.confidence >= 0.7:
            return heuristic

        if heuristic.intent == IntentType.QUERY_SCHEDULE and llm_intent.intent != IntentType.BATCH:
            return heuristic

        if heuristic.intent == IntentType.GENERAL_CHAT and llm_intent.confidence < 0.7:
            return heuristic

        if heuristic.intent == IntentType.UPDATE_TASK and llm_intent.intent == IntentType.UNKNOWN:
            return heuristic

        if heuristic.intent == IntentType.CREATE_CALENDAR_EVENT and llm_intent.intent == IntentType.UNKNOWN:
            return heuristic

        return llm_intent

    def _heuristic_parse(self, text: str) -> ParsedIntent:
        if self._looks_like_update_request(text):
            return ParsedIntent(
                intent=IntentType.UPDATE_TASK,
                confidence=0.82,
                reply="\u6211\u5148\u6309\u4f60\u7684\u4fee\u6539\u8981\u6c42\u5904\u7406\u3002",
            )

        if self._looks_like_schedule_query(text):
            query = self._merge_schedule_query_hints(text, {})
            return ParsedIntent(
                intent=IntentType.QUERY_SCHEDULE,
                confidence=0.78,
                query=QueryIntentPayload(**query),
                reply="\u6211\u6765\u770b\u770b\u4f60\u7684\u65e5\u7a0b\u3002",
            )

        if self._looks_like_general_chat(text):
            return ParsedIntent(
                intent=IntentType.GENERAL_CHAT,
                confidence=0.8,
                reply="\u6211\u6309\u4f60\u7684\u4e0a\u4e0b\u6587\u6765\u60f3\u60f3\u3002",
            )

        if "\u4eca\u5929" in text and "\u4efb\u52a1" in text:
            return ParsedIntent(
                intent=IntentType.QUERY_TODAY_TASKS,
                confidence=0.76,
                query=QueryIntentPayload(scope="today"),
                reply="\u6211\u6765\u6574\u7406\u4e00\u4e0b\u4eca\u5929\u7684\u4efb\u52a1\u3002",
            )

        if any(token in text for token in ("\u8fd9\u5468\u4efb\u52a1", "\u672c\u5468\u4efb\u52a1", "\u8fd9\u5468\u5f85\u529e", "\u672c\u5468\u5f85\u529e")):
            return ParsedIntent(
                intent=IntentType.QUERY_WEEK_TASKS,
                confidence=0.76,
                query=QueryIntentPayload(scope="week"),
                reply="\u6211\u6765\u6574\u7406\u4e00\u4e0b\u8fd9\u5468\u7684\u4efb\u52a1\u3002",
            )

        if any(token in text for token in ("\u5b8c\u6210", "\u505a\u5b8c", "\u6807\u8bb0\u5b8c\u6210")):
            keyword = (
                text.replace("\u6807\u8bb0\u5b8c\u6210", "")
                .replace("\u5b8c\u6210", "")
                .replace("\u505a\u5b8c", "")
                .replace("\u4efb\u52a1", "")
                .strip(" \uff1a:\uff0c,\u3002")
            )
            if keyword:
                return ParsedIntent(
                    intent=IntentType.COMPLETE_TASK,
                    confidence=0.74,
                    complete=CompleteTaskPayload(task_keyword=keyword),
                    reply="\u6211\u6765\u5e2e\u4f60\u6807\u8bb0\u5b8c\u6210\u3002",
                )

        event = self._extract_event_payload(text)
        if event is not None:
            return ParsedIntent(
                intent=IntentType.CREATE_CALENDAR_EVENT,
                confidence=0.84,
                event=event,
                reply="\u6211\u5148\u5e2e\u4f60\u8bb0\u6210\u4e00\u4e2a\u65e5\u7a0b\u3002",
            )

        if self._looks_like_create_task(text):
            title = self._extract_task_title(text)
            if title:
                return ParsedIntent(
                    intent=IntentType.CREATE_TASK,
                    confidence=0.72,
                    task=TaskIntentPayload(title=title, priority="medium"),
                    reply="\u6211\u5148\u5e2e\u4f60\u8bb0\u4e00\u4e0b\u3002",
                )

        return self._default_unknown_reply()

    def _merge_schedule_query_hints(self, text: str, query: dict[str, Any]) -> dict[str, Any]:
        merged = dict(query)
        if "\u8fd9\u5468" in text or "\u672c\u5468" in text:
            merged["scope"] = "week"
        else:
            merged.setdefault("scope", "today")

        target_date = self._resolve_relative_date(text)
        if target_date is not None:
            merged["target_date"] = target_date.isoformat()

        if "\u4e0b\u5348" in text:
            merged["time_period"] = "afternoon"
        elif "\u4e0a\u5348" in text or "\u65e9\u4e0a" in text:
            merged["time_period"] = "morning"
        elif "\u665a\u4e0a" in text or "\u4eca\u665a" in text:
            merged["time_period"] = "evening"

        return merged

    def _extract_event_payload(self, text: str) -> EventIntentPayload | None:
        match = _TIME_RANGE_RE.search(text)
        if match is None:
            return None

        if not self._looks_like_timed_block(text):
            return None

        repeat_flag = self._extract_repeat_flag(text)
        target_date = self._resolve_event_date(text, repeat_flag, match)
        start_hint = self._find_last_period_hint(text, match.start())
        end_hint = self._find_last_period_hint(text, match.end())
        if start_hint is None:
            start_hint = end_hint
        if end_hint is None:
            end_hint = start_hint
        start_dt = self._build_datetime(
            target_date,
            self._apply_period_hint(int(match.group("start_hour")), start_hint),
            int(match.group("start_min") or 0),
        )
        end_dt = self._build_datetime(
            target_date,
            self._apply_period_hint(int(match.group("end_hour")), end_hint),
            int(match.group("end_min") or 0),
        )
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)

        title = _TIME_RANGE_RE.sub("", text)
        for token in (
            "\u5e2e\u6211",
            "\u6211\u60f3",
            "\u60f3\u8981",
            "\u5b89\u6392",
            "\u5728",
            "\u4eca\u5929",
            "\u660e\u5929",
            "\u540e\u5929",
            "\u4e0a\u5348",
            "\u4e0b\u5348",
            "\u665a\u4e0a",
            "\u4eca\u665a",
            "\u6bcf\u5929",
            "\u6bcf\u5468",
            "\u6bcf\u6708",
            "\u5de5\u4f5c\u65e5",
            "\u5468\u672b",
            "\u6bcf\u5468\u672b",
        ):
            title = title.replace(token, "")
        for token in _WEEKDAY_TOKEN_MAP:
            title = title.replace(token, "")
        title = re.sub(r"^(?:[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u65e5\u59291234567]+)", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \uff0c,\u3002\uff1b;")
        title = title or "\u65b0\u7684\u65e5\u7a0b"

        return EventIntentPayload(
            title=title,
            start_at=start_dt.isoformat(),
            end_at=end_dt.isoformat(),
            time_zone=settings.timezone,
            repeat_flag=repeat_flag,
            location=None,
        )

    def _looks_like_schedule_query(self, text: str) -> bool:
        schedule_tokens = ("\u8bfe\u8868", "\u8bfe\u7a0b", "\u65e5\u7a0b", "\u5b89\u6392")
        time_tokens = (
            "\u4eca\u5929",
            "\u660e\u5929",
            "\u540e\u5929",
            "\u8fd9\u5468",
            "\u672c\u5468",
            "\u4e0b\u5348",
            "\u4e0a\u5348",
            "\u665a\u4e0a",
            "\u4eca\u665a",
            "\u6709\u4ec0\u4e48",
            "\u600e\u4e48",
            "\u8bfb\u53d6",
            "\u5148\u770b",
            "\u770b\u770b",
        )
        return any(token in text for token in schedule_tokens) and any(token in text for token in time_tokens)

    def _looks_like_general_chat(self, text: str) -> bool:
        return any(
            token in text
            for token in (
                "\u5efa\u8bae",
                "\u600e\u4e48\u5b89\u6392",
                "\u89c4\u5212",
                "\u8ba1\u5212",
                "\u600e\u4e48\u770b",
                "\u804a\u804a",
                "\u804a\u5929",
                "\u6982\u62ec",
                "\u603b\u7ed3",
                "markdown",
                "\u4f18\u5316",
                "\u590d\u76d8",
                "\u68b3\u7406",
            )
        )

    def _looks_like_update_request(self, text: str) -> bool:
        return any(
            token in text
            for token in (
                "\u6539\u6210",
                "\u6539\u4e3a",
                "\u6362\u6210",
                "\u540c\u6b65\u5230\u6ef4\u7b54",
                "\u540c\u6b65\u5230\u6ef4\u7b54\u6e05\u5355",
                "\u5bfc\u5165\u5230\u6ef4\u7b54",
                "\u5199\u5165\u7cfb\u7edf",
                "\u5bfc\u5165\u7cfb\u7edf",
                "\u521b\u5efa\u8fd9\u51e0\u4e2a\u4efb\u52a1",
                "\u521b\u5efa\u8fd9\u4e9b\u4efb\u52a1",
                "\u628a\u8fd9\u51e0\u4e2a\u65e5\u7a0b",
                "\u628a\u8fd9\u51e0\u4e2a\u4efb\u52a1",
            )
        )

    def _looks_like_create_task(self, text: str) -> bool:
        return any(token in text for token in ("\u5e2e\u6211\u8bb0", "\u5f85\u529e", "\u4efb\u52a1", "\u63d0\u9192\u6211", "\u8bb0\u4e00\u4e0b"))

    def _looks_like_timed_block(self, text: str) -> bool:
        if any(token in text for token in _EVENT_KEYWORDS):
            return True
        if any(token in text for token in _SCHEDULED_BLOCK_KEYWORDS):
            return True
        if any(token in text for token in ("\u6bcf\u5929", "\u6bcf\u5468", "\u6bcf\u6708", "\u5de5\u4f5c\u65e5", "\u5468\u672b")):
            return True
        return "\u5b89\u6392" in text and _TIME_RANGE_RE.search(text) is not None

    def _resolve_event_date(self, text: str, repeat_flag: str | None, match: re.Match[str]) -> date:
        resolved = self._resolve_relative_date(text)
        if resolved is not None:
            return resolved

        if repeat_flag and "BYDAY=" in repeat_flag:
            byday_text = repeat_flag.split("BYDAY=", 1)[1].split(";", 1)[0]
            weekdays = [item for item in byday_text.split(",") if item]
            if weekdays:
                hour = int(match.group("start_hour"))
                minute = int(match.group("start_min") or 0)
                return self._next_matching_date(weekdays, hour, minute)

        return datetime.now().date()

    def _next_matching_date(self, weekdays: list[str], hour: int, minute: int) -> date:
        today = datetime.now()
        weekday_indexes = [_weekday_index(code) for code in weekdays]
        for offset in range(8):
            candidate = today.date() + timedelta(days=offset)
            if candidate.weekday() not in weekday_indexes:
                continue
            if offset == 0 and time(hour=hour, minute=minute) < today.time():
                continue
            return candidate
        return today.date()

    def _extract_repeat_flag(self, text: str) -> str | None:
        if "\u5de5\u4f5c\u65e5" in text:
            return "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,TU,WE,TH,FR"
        if "\u6bcf\u5468\u672b" in text or "\u5468\u672b" in text:
            return "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=SA,SU"
        if "\u6bcf\u5929" in text:
            return "RRULE:FREQ=DAILY;INTERVAL=1"
        if "\u6bcf\u6708" in text:
            return "RRULE:FREQ=MONTHLY;INTERVAL=1"

        weekdays = self._extract_repeat_weekdays(text)
        if weekdays:
            return "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=" + ",".join(weekdays)
        return None

    def _extract_repeat_weekdays(self, text: str) -> list[str]:
        if "\u6bcf\u5468" not in text and "\u6bcf\u661f\u671f" not in text:
            return []
        if any(token in text for token in ("\u4e00\u5230\u4e94", "\u4e00-\u4e94", "\u4e00~\u4e94")):
            return ["MO", "TU", "WE", "TH", "FR"]
        if any(token in text for token in ("\u516d\u5230\u65e5", "\u516d-\u65e5", "\u516d~\u65e5")):
            return ["SA", "SU"]

        ordered: list[str] = []
        seen: set[str] = set()
        for token, code in _WEEKDAY_TOKEN_MAP.items():
            if token in text and code not in seen:
                ordered.append(code)
                seen.add(code)
        compressed = re.search(r"\u6bcf(?:\u5468|\u661f\u671f)([一二三四五六日天1234567]+)", text)
        if compressed:
            digit_map = {
                "\u4e00": "MO",
                "\u4e8c": "TU",
                "\u4e09": "WE",
                "\u56db": "TH",
                "\u4e94": "FR",
                "\u516d": "SA",
                "\u65e5": "SU",
                "\u5929": "SU",
                "1": "MO",
                "2": "TU",
                "3": "WE",
                "4": "TH",
                "5": "FR",
                "6": "SA",
                "7": "SU",
            }
            for char in compressed.group(1):
                code = digit_map.get(char)
                if code and code not in seen:
                    ordered.append(code)
                    seen.add(code)
        return ordered

    def _extract_task_title(self, text: str) -> str:
        title = text
        for prefix in ("\u5e2e\u6211\u521b\u5efa\u4efb\u52a1", "\u5e2e\u6211\u8bb0\u4e00\u4e2a\u4efb\u52a1", "\u5e2e\u6211\u8bb0", "\u521b\u5efa\u4efb\u52a1", "\u52a0\u4e2a\u4efb\u52a1", "\u8bb0\u4e00\u4e0b", "\u63d0\u9192\u6211"):
            title = title.replace(prefix, "")
        return title.strip(" \uff1a:\uff0c,\u3002")

    def _resolve_relative_date(self, text: str) -> date | None:
        today = datetime.now().date()
        if "\u660e\u5929" in text:
            return today + timedelta(days=1)
        if "\u540e\u5929" in text:
            return today + timedelta(days=2)
        if "\u4eca\u5929" in text or "\u4eca\u665a" in text:
            return today
        return None

    def _build_datetime(self, target_date: date, hour: int, minute: int) -> datetime:
        return datetime.combine(target_date, time(hour=hour, minute=minute))

    def _find_last_period_hint(self, text: str, position: int) -> str | None:
        segment = text[:position]
        matches = re.findall(r"\u51cc\u6668|\u65e9\u4e0a|\u4e0a\u5348|\u4e2d\u5348|\u4e0b\u5348|\u665a\u4e0a|\u4eca\u665a", segment)
        return matches[-1] if matches else None

    def _apply_period_hint(self, hour: int, hint: str | None) -> int:
        if hint in ("\u4e0b\u5348", "\u665a\u4e0a", "\u4eca\u665a"):
            if 1 <= hour < 12:
                return hour + 12
            return hour
        if hint == "\u4e2d\u5348":
            if 1 <= hour < 11:
                return hour + 12
            return hour
        if hint in ("\u51cc\u6668", "\u65e9\u4e0a", "\u4e0a\u5348") and hour == 12:
            return 0
        return hour

    def _default_unknown_reply(self) -> ParsedIntent:
        return ParsedIntent(
            intent=IntentType.UNKNOWN,
            confidence=0.2,
            reply="\u6211\u5148\u6309\u804a\u5929\u6765\u7406\u89e3\u8fd9\u53e5\u8bdd\u3002",
        )


def _weekday_index(code: str) -> int:
    return {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}[code]
