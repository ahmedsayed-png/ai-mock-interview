from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.planner import InterviewPlanner
from app.api.routes.interviews import get_interview_service
from app.api.schemas.interview import InterviewPlan
from app.database.repositories.interview_repository import InterviewRepository
from app.services.interview_service import InterviewService


def test_create_interview_endpoint(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    # Mock the planner inside the service dependency
    mock_planner = MagicMock(spec=InterviewPlanner)
    mock_planner.plan_interview.return_value = sample_interview_plan

    repository = InterviewRepository(db_session)
    mock_service = InterviewService(repository=repository, planner=mock_planner)

    client.app.dependency_overrides[get_interview_service] = lambda: mock_service

    payload = {
        "candidate_name": "Sarah Connor",
        "job_role": "Cybersecurity Specialist",
        "experience_level": "senior",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 3,
        "interview_duration": 45,
    }

    response = client.post("/api/v1/interviews", json=payload)
    assert response.status_code == 201

    data = response.json()
    assert "session_id" in data
    assert data["candidate_name"] == "Sarah Connor"
    assert data["job_role"] == "Cybersecurity Specialist"
    assert data["number_of_questions"] == 3
    assert data["plan_summary"] is not None
    assert data["plan_summary"]["total_questions"] == 3

    # Clean up dependency override
    client.app.dependency_overrides.pop(get_interview_service, None)


def test_create_interview_validation_error(client: TestClient):
    # Missing required candidate_name
    invalid_payload = {
        "candidate_name": "",
        "job_role": "Backend Engineer",
        "number_of_questions": 5,
    }

    response = client.post("/api/v1/interviews", json=invalid_payload)
    assert response.status_code == 422


def test_get_interview_not_found(client: TestClient):
    response = client.get("/api/v1/interviews/non-existent-uuid-12345")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_get_interview_success(
    client: TestClient,
    db_session: Session,
    sample_interview_plan: InterviewPlan,
):
    mock_planner = MagicMock(spec=InterviewPlanner)
    mock_planner.plan_interview.return_value = sample_interview_plan

    repository = InterviewRepository(db_session)
    mock_service = InterviewService(repository=repository, planner=mock_planner)
    client.app.dependency_overrides[get_interview_service] = lambda: mock_service

    payload = {
        "candidate_name": "Neo",
        "job_role": "Matrix Architect",
        "experience_level": "lead",
        "interview_type": "mixed",
        "language": "English",
        "number_of_questions": 3,
    }

    create_res = client.post("/api/v1/interviews", json=payload)
    assert create_res.status_code == 201
    session_id = create_res.json()["session_id"]

    # Now fetch details
    get_res = client.get(f"/api/v1/interviews/{session_id}")
    assert get_res.status_code == 200

    detail = get_res.json()
    assert detail["session_id"] == session_id
    assert detail["candidate_name"] == "Neo"
    assert len(detail["questions"]) == 3
    assert detail["interview_plan"] is not None

    client.app.dependency_overrides.pop(get_interview_service, None)


def test_get_report_not_found(client: TestClient):
    response = client.get("/api/v1/reports/non-existent-session-123")
    assert response.status_code == 404
