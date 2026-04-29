"""API routes for daily reviews."""

from fastapi import APIRouter

from backend.app.schemas.review_schema import DailyReviewInput, DailyReviewOutput
from backend.app.services.review_service import ReviewService

router = APIRouter()
review_service = ReviewService()


@router.post("/reviews/daily", response_model=DailyReviewOutput)
async def submit_daily_review(review_input: DailyReviewInput):
    """Submit a nightly review.

    Processes task completions, analyzes failure patterns,
    calculates estimation errors, and generates lessons for future planning.
    """
    return review_service.submit_review(review_input)


@router.get("/reviews")
async def list_reviews(limit: int = 7):
    """List recent daily reviews."""
    return review_service.list_reviews(limit=limit)


@router.get("/reviews/yesterday")
async def get_yesterday_review(date: str):
    """Get the most recent review before the given date.

    Used by the planning service to adjust next day's plan.
    Query param: date (YYYY-MM-DD) — the target planning date.
    """
    review = review_service.get_yesterday_review(date)
    if review is None:
        return {"message": "No previous review found.", "review": None}
    return {"review": review}
