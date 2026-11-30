from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.schemas.report import EvaluationReportResponse
from app.core.logging import get_logger
from app.database.connection import get_db
from app.database.repositories.interview_repository import InterviewRepository
from app.services.report_service import ReportService

logger = get_logger(__name__)

router = APIRouter(prefix="/reports", tags=["Reports"])


def get_report_service(db: Session = Depends(get_db)) -> ReportService:
    """Dependency injection helper for ReportService."""
    repository = InterviewRepository(db)
    return ReportService(repository=repository)


@router.get(
    "/{session_id}",
    response_model=EvaluationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get interview evaluation report",
    description="Retrieve the finalized evaluation report for an interview session.",
)
def get_report(
    session_id: str,
    service: ReportService = Depends(get_report_service),
) -> EvaluationReportResponse:
    report = service.get_report(session_id)
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evaluation report for interview session '{session_id}' not found.",
        )

    return EvaluationReportResponse(
        id=report.id,
        session_id=report.session_id,
        overall_score=report.overall_score,
        technical_score=report.technical_score,
        communication_score=report.communication_score,
        strengths=report.strengths or [],
        weaknesses=report.weaknesses or [],
        recommendations=report.recommendations or [],
        learning_plan=report.learning_plan,
        full_report=report.full_report,
        created_at=report.created_at,
    )
