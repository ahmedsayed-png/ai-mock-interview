from unittest.mock import MagicMock, patch
from sqlalchemy.orm import Session

from app.agents.planner import InterviewPlanner
from app.api.schemas.interview import InterviewCreateRequest, InterviewPlan
from app.core.config import settings
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.services.interview_service import InterviewService
from app.services.report_service import ReportService
from app.services.session_service import SessionService


def test_interview_service_create_and_plan(
    db_session: Session,
    sample_create_request: InterviewCreateRequest,
    sample_interview_plan: InterviewPlan,
):
    repository = InterviewRepository(db_session)
    mock_planner = MagicMock(spec=InterviewPlanner)
    mock_planner.plan_interview.return_value = sample_interview_plan

    service = InterviewService(repository=repository, planner=mock_planner)
    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.get_job_opening.return_value = {
        "name": "HR-OPN-PY-001",
        "job_title": "Senior Python Engineer",
        "designation": "Python Developer",
        "status": "Open",
    }
    mock_erp.get_designation.return_value = {"skills": []}
    mock_erp.find_or_create_job_applicant.return_value = {"name": "APP-001"}
    with (
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
    ):
        created_session = service.create_and_plan_interview(sample_create_request)

    assert created_session.id is not None
    assert created_session.candidate_name == sample_create_request.candidate_name
    assert created_session.number_of_questions == 3
    assert created_session.interview_status in ["ready", "planned"]
    assert len(created_session.questions) == 3

    # Check question persistence in db
    persisted_q = repository.get_questions_by_session_id(created_session.id)
    assert len(persisted_q) == 3
    assert persisted_q[0].question_index == 0


def test_session_service_operations(db_session: Session):
    repository = InterviewRepository(db_session)
    session = InterviewSession(
        candidate_name="Frank",
        job_role="Site Reliability Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=3,
        interview_status="planned",
    )
    db_session.add(session)
    db_session.commit()

    service = SessionService(repository)
    retrieved = service.get_session(session.id)
    assert retrieved is not None
    assert retrieved.candidate_name == "Frank"

    updated = service.update_session_status(session.id, "in_progress")
    assert updated.interview_status == "in_progress"


def test_report_service_retrieval(db_session: Session):
    repository = InterviewRepository(db_session)
    session = InterviewSession(
        candidate_name="Grace",
        job_role="Security Engineer",
        experience_level="senior",
        interview_type="technical",
        language="English",
        number_of_questions=2,
    )
    db_session.add(session)
    db_session.commit()

    report = EvaluationReport(
        session_id=session.id,
        overall_score=9.2,
        technical_score=9.5,
        communication_score=8.9,
        strengths=["Deep cryptographic knowledge"],
        weaknesses=[],
        recommendations=["Keep up the good work"],
    )
    db_session.add(report)
    db_session.commit()

    service = ReportService(repository)
    fetched_report = service.get_report(session.id)
    assert fetched_report is not None
    assert fetched_report.overall_score == 9.2
