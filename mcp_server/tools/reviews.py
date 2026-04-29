"""MCP tools for LifeOps reviews and reflections."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP
from sqlmodel import Session, select

from backend.app.database import get_engine
from backend.app.models.review import DailyReview


def register(mcp: FastMCP) -> None:
    """Register review tools."""

    @mcp.tool()
    def reviews_submit(
        date: str,
        energy_level: Optional[int] = None,
        main_failure_reason: Optional[str] = None,
        review_text: Optional[str] = None,
    ) -> str:
        """提交日复盘。

        Args:
            date: 复盘日期 (YYYY-MM-DD)
            energy_level: 今日精力水平 (1-5)
            main_failure_reason: 主要失败原因
            review_text: 复盘正文
        """
        from backend.app.services.review_service import ReviewService

        review = ReviewService().submit_review(
            date=date,
            energy_level=energy_level,
            main_failure_reason=main_failure_reason,
            review_text=review_text,
        )
        return f"已提交 {date} 的日复盘。"

    @mcp.tool()
    def reviews_list(limit: int = 7) -> str:
        """查询最近的日复盘记录。

        Args:
            limit: 返回数量，默认 7 天
        """
        limit = min(limit, 30)
        with Session(get_engine()) as session:
            stmt = (
                select(DailyReview)
                .order_by(DailyReview.review_date.desc())
                .limit(limit)
            )
            reviews = session.exec(stmt).all()

        if not reviews:
            return "还没有复盘记录。"

        lines = []
        for r in reviews:
            parts = [f"• {r.review_date}"]
            if r.energy_level:
                parts.append(f"精力:{r.energy_level}/5")
            if r.main_failure_reason:
                parts.append(f"失败原因:{r.main_failure_reason}")
            if r.completed_count is not None and r.total_count:
                rate = round(r.completed_count / r.total_count * 100)
                parts.append(f"完成率:{rate}%")
            lines.append(" ".join(parts))
        return f"最近 {len(reviews)} 天复盘:\n" + "\n".join(lines)
