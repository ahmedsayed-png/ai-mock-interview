from typing import Optional
from app.core.logging import get_logger
from app.database.models.evaluation_report import EvaluationReport
from app.database.repositories.interview_repository import InterviewRepository

logger = get_logger(__name__)


class ReportService:
    """Service managing retrieval and persistence of evaluation reports."""

    def __init__(self, repository: InterviewRepository):
        self.repository = repository

    def get_report(self, session_id: str) -> Optional[EvaluationReport]:
        """Fetch evaluation report for a given session."""
        return self.repository.get_report_by_session_id(session_id)
