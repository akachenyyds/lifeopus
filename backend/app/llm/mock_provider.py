"""Mock LLM provider for development and testing.

Generates deterministic plan outputs using rule-based logic instead of actual LLM calls.
This ensures the planning pipeline can be tested without API keys or costs.

CRITICAL: This provider MUST respect the free_slots and user_preferences passed
in the prompt. It must NOT use hardcoded time windows.
"""

import json
import re
from datetime import datetime, timedelta
from typing import Any

from backend.app.llm.base_provider import BaseLLMProvider


class MockLLMProvider(BaseLLMProvider):
    """Generates deterministic structured outputs based on input analysis.

    This provider implements the core planning logic using rules,
    simulating what an LLM would produce but in a predictable, testable way.
    """

    def generate_structured(self, prompt: str, schema_description: str) -> dict[str, Any]:
        """Parse the prompt context and generate a rule-based plan.

        The prompt is expected to contain a JSON block with planning input data.
        """
        if schema_description == "ParsedIntent":
            return self._generate_mock_intent(prompt)

        # Try to extract the input data from the prompt
        try:
            # Find JSON block in the prompt
            json_start = prompt.find("```json")
            json_end = prompt.find("```", json_start + 7)
            if json_start >= 0 and json_end >= 0:
                json_str = prompt[json_start + 7 : json_end].strip()
                input_data = json.loads(json_str)
            else:
                input_data = {}
        except (json.JSONDecodeError, ValueError):
            input_data = {}

        tasks = input_data.get("tasks", [])
        events = input_data.get("events", [])
        date = input_data.get("date", datetime.now().strftime("%Y-%m-%d"))
        free_slots = input_data.get("free_slots", [])
        user_prefs = input_data.get("user_preferences", {})

        return self._generate_plan(date, tasks, events, free_slots, user_prefs)

    def _generate_plan(
        self,
        date: str,
        tasks: list[dict],
        events: list[dict],
        free_slots: list[dict],
        user_prefs: dict,
    ) -> dict[str, Any]:
        """Core deterministic planning logic.

        MUST respect free_slots and user_prefs — never use hardcoded time windows.
        """
        # Read constraints from user preferences
        max_deep_work = int(user_prefs.get("max_deep_work_blocks", 3))
        buffer_minutes = int(user_prefs.get("buffer_minutes", 15))

        # --- Step 1: Assess pressure ---
        total_estimated = sum((t.get("estimated_minutes") or 60) for t in tasks)
        urgent_count = sum(1 for t in tasks if t.get("urgency", 3) >= 4)
        deadline_today = sum(
            1 for t in tasks
            if t.get("due_at") and t["due_at"][:10] <= date
        )

        if deadline_today >= 2 or (urgent_count >= 3 and total_estimated > 300):
            pressure = "extreme"
        elif urgent_count >= 2 or total_estimated > 240:
            pressure = "high"
        elif urgent_count >= 1 or total_estimated > 120:
            pressure = "medium"
        else:
            pressure = "low"

        # --- Step 2: Score and rank tasks ---
        scored_tasks = []
        for t in tasks:
            score = self._score_task(t, date)
            scored_tasks.append((score, t))
        scored_tasks.sort(key=lambda x: x[0], reverse=True)

        # --- Step 3: Select top 3 (respecting deep work limit) ---
        top_3 = []
        deep_work_selected = 0
        for score, t in scored_tasks:
            if len(top_3) >= 3:
                break
            if t.get("energy_type") == "deep_work":
                if deep_work_selected >= max_deep_work:
                    continue
                deep_work_selected += 1
            top_3.append({
                "task_id": t.get("id", "unknown"),
                "title": t["title"],
                "reason": self._generate_reason(t, score),
                "minimum_success_criteria": self._generate_min_criteria(t),
                "estimated_minutes": t.get("estimated_minutes") or 60,
            })

        # --- Step 4: Generate time blocks from REAL free_slots ---
        time_blocks = self._generate_time_blocks(
            scored_tasks, events, free_slots, max_deep_work, buffer_minutes
        )

        # --- Step 5: Identify deferred tasks ---
        selected_ids = {b.get("task_id") for b in time_blocks if b.get("task_id")}
        top_3_ids = {t["task_id"] for t in top_3}
        deferred = []
        for score, t in scored_tasks:
            tid = t.get("id", "unknown")
            if tid not in selected_ids and tid not in top_3_ids:
                deferred.append({
                    "task_id": tid,
                    "title": t["title"],
                    "reason": f"今天优先级更高的任务已排满，该任务评分 {score:.1f}，建议推迟。",
                })

        # --- Step 6: Identify risks ---
        risks = []
        if total_estimated > 300:
            risks.append({
                "risk_type": "overplanning",
                "description": f"今天待办总估时 {total_estimated} 分钟，超过可用时间。存在执行崩溃风险。",
                "severity": 4,
            })
        if deadline_today >= 1:
            risks.append({
                "risk_type": "deadline_miss",
                "description": f"今天有 {deadline_today} 个任务即将到期。",
                "severity": 5,
            })
        # Compute risks from ACTUAL time_blocks, not from input tasks
        actual_deep_work = sum(
            1 for b in time_blocks if b.get("block_type") == "deep_work"
        )
        if actual_deep_work > max_deep_work:
            risks.append({
                "risk_type": "energy_drain",
                "description": f"深度工作块数 ({actual_deep_work}) 超过推荐上限 ({max_deep_work})。",
                "severity": 3,
            })

        # --- Step 7: Generate strategy ---
        if pressure in ("high", "extreme"):
            strategy = "先保 DDL，再保课程复习，推迟低价值探索任务。集中精力完成 Top 3。"
        elif pressure == "medium":
            strategy = "按优先级执行，确保完成 Top 3 中至少 2 个。留出休息缓冲。"
        else:
            strategy = "今日压力较低，可以兼顾主线任务和探索性学习。"

        main_risk = risks[0]["description"] if risks else "无明显风险。"

        return {
            "date": date,
            "pressure_level": pressure,
            "summary": f"今日共 {len(tasks)} 个待办任务，总估时 {total_estimated} 分钟。{len(events)} 个固定事件。",
            "main_risk": main_risk,
            "strategy": strategy,
            "top_3": top_3,
            "time_blocks": time_blocks,
            "deferred_tasks": deferred,
            "risks": risks,
            "proposed_actions": [],
            "review_questions": [
                "今天哪个任务最容易失败？",
                "如果只完成一个任务，应该是哪一个？",
                "今天的精力状态如何？是否适合深度工作？",
            ],
        }

    def _score_task(self, task: dict, date: str) -> float:
        """Deterministic task scoring based on SPEC formula."""
        importance = task.get("importance", 3)
        urgency = task.get("urgency", 3)
        difficulty = task.get("difficulty", 3)
        defer_count = task.get("defer_count", 0)

        # Deadline pressure
        due_at = task.get("due_at")
        if due_at:
            try:
                due_date = datetime.fromisoformat(due_at)
                today = datetime.fromisoformat(date + "T00:00:00")
                days_until = (due_date - today).days
                if days_until <= 0:
                    deadline_pressure = 5
                elif days_until <= 2:
                    deadline_pressure = 4
                elif days_until <= 5:
                    deadline_pressure = 3
                elif days_until <= 7:
                    deadline_pressure = 2
                else:
                    deadline_pressure = 1
            except ValueError:
                deadline_pressure = 1
        else:
            deadline_pressure = 1

        # Optionality: lower importance tasks are more optional
        optionality = max(0, 3 - importance)

        # Historical delay penalty
        delay_penalty = min(defer_count, 3)  # Cap at 3

        score = (
            2.0 * importance
            + 2.0 * urgency
            + 1.5 * deadline_pressure
            + 1.0 * difficulty
            + 1.0 * delay_penalty
            - 1.0 * optionality
        )
        return score

    def _generate_reason(self, task: dict, score: float) -> str:
        """Generate a human-readable reason for why this task is prioritized."""
        reasons = []
        if task.get("urgency", 3) >= 4:
            reasons.append("紧急度高")
        if task.get("importance", 3) >= 4:
            reasons.append("重要度高")
        if task.get("due_at"):
            reasons.append("有截止日期")
        if task.get("defer_count", 0) > 0:
            reasons.append(f"已被推迟 {task['defer_count']} 次")
        return "，".join(reasons) if reasons else f"综合评分 {score:.1f}"

    def _generate_min_criteria(self, task: dict) -> str:
        """Generate minimum success criteria for a task."""
        est = task.get("estimated_minutes") or 60
        if est > 90:
            return f"至少完成 50% 的核心内容（约 {est // 2} 分钟的工作量）"
        elif est > 45:
            return "完成核心部分，可以跳过细节打磨"
        else:
            return "完成全部内容"

    def _generate_time_blocks(
        self,
        scored_tasks: list[tuple[float, dict]],
        events: list[dict],
        free_slots: list[dict],
        max_deep_work: int,
        buffer_minutes: int,
    ) -> list[dict]:
        """Generate time blocks using REAL free_slots from PlanningService.

        This method MUST only place tasks within the provided free_slots.
        It must NOT use hardcoded time windows.
        """
        blocks: list[dict] = []

        # Add fixed event blocks
        for e in events:
            blocks.append({
                "start": self._extract_time(e.get("start_at", "")),
                "end": self._extract_time(e.get("end_at", "")),
                "title": e["title"],
                "block_type": "fixed_event",
                "task_id": None,
                "goal": None,
                "fallback": None,
            })

        # Convert free_slots from [{"start": "HH:MM", "end": "HH:MM"}, ...] to work windows
        available_windows = []
        for slot in free_slots:
            s = slot.get("start", "")
            e = slot.get("end", "")
            if s and e:
                duration = self._slot_duration(s, e)
                if duration >= 30:  # Minimum 30-minute work block
                    available_windows.append((s, e, duration))

        # Greedily assign tasks to available windows
        deep_work_assigned = 0
        window_idx = 0

        for score, task in scored_tasks:
            if window_idx >= len(available_windows):
                break  # No more time slots available

            est = task.get("estimated_minutes") or 60
            energy = task.get("energy_type", "normal")
            is_deep = energy == "deep_work"

            # Enforce deep work limit
            if is_deep and deep_work_assigned >= max_deep_work:
                continue

            slot_start, slot_end, slot_duration = available_windows[window_idx]

            # Calculate actual block end time (min of task estimate and slot end)
            block_minutes = min(est, slot_duration)
            block_end = self._add_minutes(slot_start, block_minutes)

            block_type = "deep_work" if is_deep else "light_task"

            blocks.append({
                "start": slot_start,
                "end": block_end,
                "title": task["title"],
                "block_type": block_type,
                "task_id": task.get("id"),
                "goal": f"完成：{task['title']}",
                "fallback": self._generate_min_criteria(task),
            })

            if is_deep:
                deep_work_assigned += 1

            # Consume the window: remaining time after task + buffer
            used_minutes = block_minutes + buffer_minutes
            remaining = slot_duration - used_minutes
            if remaining >= 30:
                # Split the window: advance start to after task+buffer
                new_start = self._add_minutes(slot_start, used_minutes)
                available_windows[window_idx] = (new_start, slot_end, remaining)
                # Don't advance window_idx — reuse remaining time
            else:
                # Window exhausted, move to next
                window_idx += 1

        # Sort blocks by start time
        blocks.sort(key=lambda b: b["start"])
        return blocks

    def _slot_duration(self, start: str, end: str) -> int:
        """Calculate duration in minutes between two HH:MM strings."""
        s = self._time_to_minutes(start)
        e = self._time_to_minutes(end)
        if e <= s:
            e += 24 * 60
        return e - s

    def _time_to_minutes(self, time_str: str) -> int:
        """Convert HH:MM to minutes since midnight."""
        try:
            parts = time_str.split(":")
            return int(parts[0]) * 60 + int(parts[1])
        except (ValueError, IndexError):
            return 0

    def _add_minutes(self, time_str: str, minutes: int) -> str:
        """Add minutes to an HH:MM time string."""
        total = self._time_to_minutes(time_str) + minutes
        h = (total // 60) % 24
        m = total % 60
        return f"{h:02d}:{m:02d}"

    def _extract_time(self, iso_string: str) -> str:
        """Extract HH:MM from an ISO 8601 datetime string."""
        if not iso_string:
            return "00:00"
        try:
            dt = datetime.fromisoformat(iso_string)
            return dt.strftime("%H:%M")
        except ValueError:
            # Maybe it's already HH:MM
            return iso_string[:5] if len(iso_string) >= 5 else "00:00"

    def generate_text(self, prompt: str) -> str:
        """Generate a simple text response."""
        return (
            "Mock LLM 响应：计划已基于规则引擎生成。"
            "如需接入真实 LLM，请在 .env 中配置 LLM_PROVIDER 和对应的 API key。"
        )
