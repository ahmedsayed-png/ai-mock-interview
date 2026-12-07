from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.performance import (
    PerformanceCompareRequest,
    PerformanceCompareResponse,
    PerformanceHistoryResponse,
    PerformanceTrendsResponse,
)
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.services.performance_comparison_service import PerformanceComparisonService

router = APIRouter(prefix="/performance", tags=["Interview Performance Comparison"])


def get_performance_service(db: Session = Depends(get_db)) -> PerformanceComparisonService:
    return PerformanceComparisonService(db=db)


@router.get(
    "/history",
    response_model=PerformanceHistoryResponse,
    summary="Retrieve completed interview history with scores and evaluated skills",
)
def get_performance_history(
    candidate_id: Optional[str] = Query(default=None),
    job_role: Optional[str] = Query(default=None),
    interview_type: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("performance:read_own")),
    service: PerformanceComparisonService = Depends(get_performance_service),
) -> PerformanceHistoryResponse:
    res = service.get_history(
        actor=actor,
        candidate_id=candidate_id,
        job_role=job_role,
        interview_type=interview_type,
    )
    return PerformanceHistoryResponse(**res)


@router.get(
    "/trends",
    response_model=PerformanceTrendsResponse,
    summary="Retrieve overall, technical, communication, and skill-level trends",
)
def get_performance_trends(
    candidate_id: Optional[str] = Query(default=None),
    job_role: Optional[str] = Query(default=None),
    interview_type: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("performance:read_own")),
    service: PerformanceComparisonService = Depends(get_performance_service),
) -> PerformanceTrendsResponse:
    res = service.get_trends(
        actor=actor,
        candidate_id=candidate_id,
        job_role=job_role,
        interview_type=interview_type,
    )
    return PerformanceTrendsResponse(**res)


@router.post(
    "/compare",
    response_model=PerformanceCompareResponse,
    summary="Compare two or more completed interviews side by side",
)
def compare_interviews(
    body: PerformanceCompareRequest,
    actor: ActorContext = Depends(require_permission("performance:read_own")),
    service: PerformanceComparisonService = Depends(get_performance_service),
) -> PerformanceCompareResponse:
    try:
        res = service.compare_interviews(
            session_ids=body.session_ids,
            actor=actor,
            candidate_id=body.candidate_id,
        )
        return PerformanceCompareResponse(**res)
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)
