from fastapi import APIRouter, HTTPException, status

from app.models.database import get_connection
from app.models.schemas import (
    BenchmarkResponse,
    EducatorReviewRequest,
    EducatorReviewResponse,
    ReportResponse,
)
from app.services.report_service import (
    generate_assessment_report,
    run_method_comparison_benchmark,
)

router = APIRouter(tags=["reports"])


@router.get("/reports/{assessment_id}", response_model=ReportResponse)
def get_report(assessment_id: int) -> ReportResponse:
    try:
        report = generate_assessment_report(assessment_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return ReportResponse(**report)


@router.patch("/events/{event_id}/review", response_model=EducatorReviewResponse)
def update_event_review(
    event_id: int,
    payload: EducatorReviewRequest,
) -> EducatorReviewResponse:
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM assessment_events WHERE id = ?",
            (event_id,),
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event {event_id} not found.",
            )

        conn.execute(
            "UPDATE assessment_events SET educator_review_status = ? WHERE id = ?",
            (payload.educator_review_status, event_id),
        )

    return EducatorReviewResponse(
        event_id=event_id,
        educator_review_status=payload.educator_review_status,
    )


@router.get("/benchmark", response_model=BenchmarkResponse)
def get_benchmark() -> BenchmarkResponse:
    return BenchmarkResponse(**run_method_comparison_benchmark())
