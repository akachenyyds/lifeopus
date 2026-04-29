"""Markdown export for daily plans.

Generates human-readable Markdown files from structured plan data.
"""

from pathlib import Path

from backend.app.config import settings


def export_daily_plan_markdown(plan: dict, output_dir: Path | None = None) -> str:
    """Export a daily plan to Markdown format.

    Args:
        plan: DailyPlanOutput as a dictionary.
        output_dir: Directory to save the file. If None, uses settings.markdown_logs_dir.

    Returns:
        The full Markdown content as a string.
    """
    date = plan.get("date", "unknown")
    pressure = plan.get("pressure_level", "unknown")
    summary = plan.get("summary", "")
    strategy = plan.get("strategy", "")
    main_risk = plan.get("main_risk", "")

    lines = [
        f"# 📅 Daily Plan — {date}",
        "",
        f"**Generated at:** {_now_str()}",
        "",
        "---",
        "",
        "## 🎯 Pressure Level",
        "",
        f"**{_pressure_emoji(pressure)} {pressure.upper()}**",
        "",
        "## 📝 Summary",
        "",
        summary,
        "",
        "## 🧠 Strategy",
        "",
        strategy,
        "",
        "## ⚠️ Main Risk",
        "",
        main_risk,
        "",
    ]

    # Top 3
    top_3 = plan.get("top_3", [])
    if top_3:
        lines.append("## 🏆 Top 3 Tasks")
        lines.append("")
        for i, t in enumerate(top_3, 1):
            lines.append(f"### {i}. {t.get('title', 'Unknown')}")
            lines.append(f"- **Reason:** {t.get('reason', '')}")
            lines.append(f"- **Estimated:** {t.get('estimated_minutes', '?')} min")
            lines.append(f"- **Minimum success:** {t.get('minimum_success_criteria', '')}")
            lines.append("")

    # Time Blocks
    time_blocks = plan.get("time_blocks", [])
    if time_blocks:
        lines.append("## ⏰ Time Blocks")
        lines.append("")
        lines.append("| Time | Task | Type | Goal |")
        lines.append("|------|------|------|------|")
        for b in time_blocks:
            start = b.get("start", "?")
            end = b.get("end", "?")
            title = b.get("title", "")
            btype = b.get("block_type", "")
            goal = b.get("goal", "") or ""
            lines.append(f"| {start}–{end} | {title} | {_block_emoji(btype)} {btype} | {goal} |")
        lines.append("")

    # Deferred Tasks
    deferred = plan.get("deferred_tasks", [])
    if deferred:
        lines.append("## ⏸️ Deferred Tasks")
        lines.append("")
        for d in deferred:
            lines.append(f"- **{d.get('title', '')}**: {d.get('reason', '')}")
        lines.append("")

    # Risks
    risks = plan.get("risks", [])
    if risks:
        lines.append("## 🚨 Risks")
        lines.append("")
        for r in risks:
            severity = "🔴" if r.get("severity", 3) >= 4 else "🟡"
            lines.append(f"- {severity} **{r.get('risk_type', '')}**: {r.get('description', '')}")
        lines.append("")

    # Proposed Actions
    actions = plan.get("proposed_actions", [])
    if actions:
        lines.append("## 🔧 Proposed Actions")
        lines.append("")
        for a in actions:
            confirm = "🔒 需确认" if a.get("requires_confirmation") else "✅ 自动"
            lines.append(f"- [{confirm}] {a.get('action_type', '')}: {a.get('title', '')}")
        lines.append("")

    # Review Questions
    questions = plan.get("review_questions", [])
    if questions:
        lines.append("## 🤔 Review Questions (for tonight)")
        lines.append("")
        for q in questions:
            lines.append(f"- {q}")
        lines.append("")

    content = "\n".join(lines)

    # Save to file
    save_dir = output_dir or settings.markdown_logs_dir
    save_dir.mkdir(parents=True, exist_ok=True)
    filepath = save_dir / f"{date}_daily_plan.md"
    filepath.write_text(content, encoding="utf-8")

    return content


def _now_str() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _pressure_emoji(level: str) -> str:
    return {"low": "🟢", "medium": "🟡", "high": "🟠", "extreme": "🔴"}.get(level, "⚪")


def _block_emoji(block_type: str) -> str:
    return {
        "deep_work": "🧠",
        "light_task": "📋",
        "break": "☕",
        "review": "📝",
        "buffer": "⏳",
        "fixed_event": "📌",
    }.get(block_type, "📦")
