from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.orchestrator import InterviewOrchestrator
from app.agents.planner import InterviewPlanner
from app.api.routes.interviews import get_interview_service, get_session_service
from app.api.schemas.interview import InterviewPlan
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.services.interview_service import InterviewService
from app.services.session_service import SessionService


def setup_test_interview(db_session: Session, sample_interview_plan: InterviewPlan) -> str:
    mock_planner = MagicMock(spec=InterviewPlanner)
    mock_planner.plan_interview.return_value = sample_interview_plan

    repository = InterviewRepository(db_session)
    service = InterviewService(repository=repository, planner=mock_planner)

    from app.api.schemas.common import ExperienceLevel, InterviewType
    from app.api.schemas.interview import InterviewCreateRequest

    req = InterviewCreateRequest(
        candidate_name="Integration Tester",
        job_role="Fullstack Lead",
        experience_level=ExperienceLevel.LEAD,
        interview_type=InterviewType.TECHNICAL,
        language="English",
        number_of_questions=3,
    )
    session = service.create_and_plan_interview(req)
    return session.id


def test_start_interview_endpoint(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    session_id = setup_test_interview(db_session, sample_interview_plan)

    res = client.post(f"/api/v1/interviews/{session_id}/start")
    assert res.status_code == 200
    data = res.json()

    assert data["session_id"] == session_id
    assert data["interview_status"] == "in_progress"
    assert data["current_question_index"] == 0
    assert "opening_message" in data


def test_send_candidate_skip_message(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    session_id = setup_test_interview(db_session, sample_interview_plan)
    client.post(f"/api/v1/interviews/{session_id}/start")

    # Send skip command
    res = client.post(
        f"/api/v1/interviews/{session_id}/messages",
        json={"message": "skip"},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["intent"] == "SKIP"
    assert data["current_question_index"] == 1
    assert "skipping this question" in data["response_message"]


def test_send_candidate_hint_message(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    session_id = setup_test_interview(db_session, sample_interview_plan)
    client.post(f"/api/v1/interviews/{session_id}/start")

    res = client.post(
        f"/api/v1/interviews/{session_id}/messages",
        json={"message": "Can I get a hint please?"},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["intent"] == "HINT"
    # Current question index stays at 0
    assert data["current_question_index"] == 0
    assert data["response_message"] is not None


def test_get_interview_history_endpoint(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    session_id = setup_test_interview(db_session, sample_interview_plan)
    client.post(f"/api/v1/interviews/{session_id}/start")

    res = client.get(f"/api/v1/interviews/{session_id}/history")
    assert res.status_code == 200
    data = res.json()

    assert data["session_id"] == session_id
    assert "conversation_history" in data
    assert len(data["conversation_history"]) >= 1


def test_end_interview_endpoint(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    session_id = setup_test_interview(db_session, sample_interview_plan)
    client.post(f"/api/v1/interviews/{session_id}/start")

    res = client.post(f"/api/v1/interviews/{session_id}/end")
    assert res.status_code == 200
    report = res.json()

    assert report["session_id"] == session_id
    assert "overall_score" in report
    assert "recommendations" in report


def test_list_interviews_endpoint(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    setup_test_interview(db_session, sample_interview_plan)

    res = client.get("/api/v1/interviews?limit=10&offset=0")
    assert res.status_code == 200
    data = res.json()

    assert "items" in data
    assert data["total"] >= 1
    assert len(data["items"]) >= 1
