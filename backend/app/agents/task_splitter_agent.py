"""Task Splitter Agent — breaks large tasks into executable subtasks.

Uses rule-based heuristics to determine if a task needs splitting,
then generates subtasks either deterministically or via LLM.
"""

import uuid
from typing import Any

from backend.app.agents.base_agent import BaseAgent
from backend.app.llm.base_provider import BaseLLMProvider
from backend.app.llm.mock_provider import MockLLMProvider


class TaskSplitterAgent(BaseAgent):
    """Splits large or vague tasks into 30-120 minute subtasks."""

    agent_name = "TaskSplitterAgent"

    def __init__(self, llm_provider: BaseLLMProvider | None = None):
        self.llm = llm_provider or MockLLMProvider()

    def run(self, input_data: dict) -> dict[str, Any]:
        """Analyze a task and split if needed.

        Args:
            input_data: Must contain 'task' dict with at least 'title'.

        Returns:
            {
                "needs_split": bool,
                "reason": str,
                "subtasks": [...]  # if split
            }
        """
        task = input_data.get("task", {})
        title = task.get("title", "")
        est = task.get("estimated_minutes")
        difficulty = task.get("difficulty", 3)
        energy_type = task.get("energy_type", "normal")
        description = task.get("description", "")

        # --- Rule 1: Too long ---
        if est and est > 120:
            subtasks = self._split_by_time(task)
            return {
                "needs_split": True,
                "reason": f"任务预估 {est} 分钟，超过单次执行上限 120 分钟。",
                "subtasks": subtasks,
            }

        # --- Rule 2: Too vague (no estimate, no description, high difficulty) ---
        if not est and difficulty >= 3 and not description:
            return {
                "needs_split": True,
                "reason": "任务没有时间估计且难度较高，定义不够清晰。",
                "clarification_needed": True,
                "subtasks": self._generate_clarification_subtasks(task),
            }

        # --- Rule 3: Keyword patterns suggesting compound task ---
        compound_keywords = ["论文", "项目", "报告", "系统", "应用", "paper", "project", "report"]
        if any(k in title.lower() for k in compound_keywords) and (not est or est > 90):
            subtasks = self._split_by_type(task)
            return {
                "needs_split": True,
                "reason": f"「{title}」看起来是一个复合任务，需要拆分。",
                "subtasks": subtasks,
            }

        # --- No split needed ---
        return {
            "needs_split": False,
            "reason": f"任务「{title}」规模合适（{est or '未知'}分钟），无需拆分。",
            "subtasks": [],
        }

    def _split_by_time(self, task: dict) -> list[dict]:
        """Split a long task into time-based chunks."""
        title = task["title"]
        est = task.get("estimated_minutes", 180)
        energy = task.get("energy_type", "normal")
        chunk_size = 90 if energy == "deep_work" else 60

        subtasks = []
        remaining = est
        part = 1
        while remaining > 0:
            duration = min(chunk_size, remaining)
            subtasks.append({
                "title": f"{title} — Part {part}",
                "estimated_minutes": duration,
                "energy_type": energy,
                "difficulty": task.get("difficulty", 3),
                "completion_criteria": f"完成第 {part} 部分（约 {duration} 分钟）",
            })
            remaining -= duration
            part += 1

        return subtasks

    def _split_by_type(self, task: dict) -> list[dict]:
        """Split a compound task by typical workflow phases."""
        title = task["title"]
        energy = task.get("energy_type", "deep_work")
        tl = title.lower()

        # Detect task category and generate appropriate subtasks
        if any(k in tl for k in ["论文", "paper"]):
            return self._split_writing_task(title, energy)
        elif any(k in tl for k in ["项目", "project", "系统", "应用"]):
            return self._split_coding_task(title, energy)
        elif any(k in tl for k in ["报告", "report"]):
            return self._split_report_task(title, energy)
        else:
            return self._split_generic_task(title, energy)

    def _split_writing_task(self, title: str, energy: str) -> list[dict]:
        """Split writing/paper tasks."""
        phases = [
            ("确定大纲和结构", 30, "normal"),
            ("收集素材和参考文献", 45, "normal"),
            ("撰写初稿", 90, "deep_work"),
            ("修改和润色", 45, "deep_work"),
            ("格式检查和提交准备", 20, "light"),
        ]
        return [
            {
                "title": f"{title} — {phase}",
                "estimated_minutes": est,
                "energy_type": e,
                "completion_criteria": f"完成：{phase}",
            }
            for phase, est, e in phases
        ]

    def _split_coding_task(self, title: str, energy: str) -> list[dict]:
        """Split coding/project tasks."""
        phases = [
            ("需求分析和接口设计", 30, "deep_work"),
            ("核心实现", 90, "deep_work"),
            ("测试和调试", 45, "deep_work"),
            ("文档和注释", 20, "normal"),
            ("代码审查和提交", 15, "light"),
        ]
        return [
            {
                "title": f"{title} — {phase}",
                "estimated_minutes": est,
                "energy_type": e,
                "completion_criteria": f"完成：{phase}",
            }
            for phase, est, e in phases
        ]

    def _split_report_task(self, title: str, energy: str) -> list[dict]:
        """Split report tasks."""
        phases = [
            ("整理数据和要点", 30, "normal"),
            ("撰写主体内容", 60, "deep_work"),
            ("制作图表", 30, "normal"),
            ("排版和检查", 20, "light"),
        ]
        return [
            {
                "title": f"{title} — {phase}",
                "estimated_minutes": est,
                "energy_type": e,
                "completion_criteria": f"完成：{phase}",
            }
            for phase, est, e in phases
        ]

    def _split_generic_task(self, title: str, energy: str) -> list[dict]:
        """Generic split for unrecognized compound tasks."""
        return [
            {"title": f"{title} — 理解和规划", "estimated_minutes": 30, "energy_type": "normal",
             "completion_criteria": "明确任务范围和步骤"},
            {"title": f"{title} — 核心执行", "estimated_minutes": 90, "energy_type": energy,
             "completion_criteria": "完成核心工作"},
            {"title": f"{title} — 收尾和检查", "estimated_minutes": 20, "energy_type": "light",
             "completion_criteria": "检查质量并提交"},
        ]

    def _generate_clarification_subtasks(self, task: dict) -> list[dict]:
        """When a task is too vague, suggest clarification steps."""
        title = task["title"]
        return [
            {
                "title": f"明确「{title}」的具体目标",
                "estimated_minutes": 15,
                "energy_type": "normal",
                "completion_criteria": "写出 1-3 个具体的完成标准",
            },
            {
                "title": f"估算「{title}」的实际时间",
                "estimated_minutes": 10,
                "energy_type": "light",
                "completion_criteria": "给出合理的时间估计",
            },
        ]
