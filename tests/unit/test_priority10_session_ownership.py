import json
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    FinalReportStructured,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.api.schemas.interview import Competency, InterviewPlan, PlannedQuestion
from app.core.config import settings
from app.database.connection import Base, get_db
from app.main import app


def _setup_test_app():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), SessionLocal


def _sample_plan():
    return InterviewPlan(
        competencies=[Competency(name="Backend", description="Python", target_skills=["Python"])],
        target_skills=["Python"],
        questions=[
            PlannedQuestion(
                question_id="own-q0",
                question_index=0,
                question_text="Explain Python GIL.",
                skill="Python",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["mutex"],
                evaluation_criteria=["Accuracy"],
            )
        ],
        summary="Ownership test plan",
    )


def test_session_ownership_enforced_across_all_endpoints():
    client, _ = _setup_test_app()
    api_keys = json.dumps({
        "key-alice": {"actor": "uid-alice", "role": "candidate"},
        "key-bob": {"actor": "uid-bob", "role": "candidate"},
        "key-hr": {"actor": "uid-hr", "role": "hr_admin"},
    })

    final_rep = FinalReportStructured(
        summary="Done",
        overall_score=8.0,
        technical_score=8.0,
        communication_score=8.0,
        problem_solving_assessment="Good",
        strengths=["Python"],
        weaknesses=[],
        recommendations=[],
        learning_plan={},
        suggested_revision_topics=[],
        final_feedback="Great!",
    )

    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.get_job_opening.return_value = {
        "name": "HR-OPN-BE-001",
        "job_title": "Backend Engineer",
        "designation": "Backend Developer",
        "status": "Open",
    }
    mock_erp.get_designation.return_value = {"skills": []}
    mock_erp.find_or_create_job_applicant.return_value = {"name": "APP-OWN-001"}

    try:
        with (
            patch.object(settings, "AUTH_REQUIRED", True),
            patch.object(settings, "ERPNEXT_ENABLED", True),
            patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
            patch.object(settings, "API_KEYS_JSON", api_keys),
            patch("app.agents.planner.InterviewPlanner.plan_interview", return_value=_sample_plan()),
            patch("app.graph.nodes.execution.IntentClassifier.classify_intent", return_value=IntentClassificationResult(intent=CandidateIntent.ANSWER, confidence=0.99, reasoning="Answer")),
            patch("app.graph.nodes.evaluation.TechnicalEvaluator.evaluate", return_value=TechnicalEvaluation(score=8.0, strengths=["Good"], weaknesses=[], missing_concepts=[], technical_feedback="Good")),
            patch("app.graph.nodes.evaluation.CommunicationEvaluator.evaluate", return_value=CommunicationEvaluation(score=8.0, clarity_notes="Clear", strengths=["Clear"], weaknesses=[], problem_solving_observations="Ok")),
            patch("app.graph.nodes.execution.ReportGenerator.generate_report", return_value=final_rep),
        ):
            # 1. Unauthenticated request rejected with 401 when AUTH_REQUIRED=true
            r_unauth = client.post("/api/v1/interviews", json={
                "candidate_name": "Alice", "job_role": "Backend Engineer",
                "erpnext_job_opening": "HR-OPN-BE-001",
                "experience_level": "mid", "interview_type": "technical",
                "language": "English", "number_of_questions": 1,
            })
            assert r_unauth.status_code == 401

            # 2. Alice creates & owns her session
            r_create = client.post(
                "/api/v1/interviews",
                headers={"X-API-Key": "key-alice"},
                json={
                    "candidate_name": "Alice", "job_role": "Backend Engineer",
                    "erpnext_job_opening": "HR-OPN-BE-001",
                    "experience_level": "mid", "interview_type": "technical",
                    "language": "English", "number_of_questions": 1,
                },
            )
            assert r_create.status_code == 201
            sid = r_create.json()["session_id"]

            # 3. Owner Alice can read, start, message, list, history
            assert client.get(f"/api/v1/interviews/{sid}", headers={"X-API-Key": "key-alice"}).status_code == 200
            assert client.post(f"/api/v1/interviews/{sid}/start", headers={"X-API-Key": "key-alice"}).status_code == 200
            list_alice = client.get("/api/v1/interviews", headers={"X-API-Key": "key-alice"})
            assert list_alice.status_code == 200
            assert any(item["session_id"] == sid for item in list_alice.json()["items"])

            # 4. Bob CANNOT read, list, start, message, history, end, or read report of Alice's session
            assert client.get(f"/api/v1/interviews/{sid}", headers={"X-API-Key": "key-bob"}).status_code == 403
            list_bob = client.get("/api/v1/interviews", headers={"X-API-Key": "key-bob"})
            assert list_bob.status_code == 200
            assert all(item["session_id"] != sid for item in list_bob.json()["items"])

            assert client.post(f"/api/v1/interviews/{sid}/start", headers={"X-API-Key": "key-bob"}).status_code == 403
            assert client.post(
                f"/api/v1/interviews/{sid}/messages",
                headers={"X-API-Key": "key-bob"},
                json={"message": "Attempt hijack"},
            ).status_code == 403
            assert client.get(f"/api/v1/interviews/{sid}/history", headers={"X-API-Key": "key-bob"}).status_code == 403
            assert client.post(f"/api/v1/interviews/{sid}/end", headers={"X-API-Key": "key-bob"}).status_code == 403
            assert client.get(f"/api/v1/interviews/{sid}/report", headers={"X-API-Key": "key-bob"}).status_code == 403
            assert client.get(f"/api/v1/reports/{sid}", headers={"X-API-Key": "key-bob"}).status_code == 403

            # 5. Unauthenticated access to any session endpoint is 401
            assert client.get(f"/api/v1/interviews/{sid}").status_code == 401
            assert client.post(f"/api/v1/interviews/{sid}/messages", json={"message": "No auth"}).status_code == 401
            assert client.get(f"/api/v1/reports/{sid}").status_code == 401

            # 6. Alice completes her interview and reads both report endpoints
            r_msg = client.post(
                f"/api/v1/interviews/{sid}/messages",
                headers={"X-API-Key": "key-alice"},
                json={"message": "GIL serializes bytecode execution in CPython."},
            )
            assert r_msg.status_code == 200
            assert r_msg.json()["is_completed"] is True
            assert client.get(f"/api/v1/interviews/{sid}/history", headers={"X-API-Key": "key-alice"}).status_code == 200
            assert client.get(f"/api/v1/interviews/{sid}/report", headers={"X-API-Key": "key-alice"}).status_code == 200
            assert client.get(f"/api/v1/reports/{sid}", headers={"X-API-Key": "key-alice"}).status_code == 200

            # Bob still cannot read Alice's completed report
            assert client.get(f"/api/v1/interviews/{sid}/report", headers={"X-API-Key": "key-bob"}).status_code == 403
            assert client.get(f"/api/v1/reports/{sid}", headers={"X-API-Key": "key-bob"}).status_code == 403

            # 7. HR_ADMIN retains oversight access per RBAC policy
            assert client.get(f"/api/v1/interviews/{sid}", headers={"X-API-Key": "key-hr"}).status_code == 200
            assert client.get(f"/api/v1/interviews/{sid}/report", headers={"X-API-Key": "key-hr"}).status_code == 200
            assert client.get(f"/api/v1/reports/{sid}", headers={"X-API-Key": "key-hr"}).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_dev_mode_allows_unauthenticated_dev_sessions_but_protects_authenticated_ones():
    client, _ = _setup_test_app()
    api_keys = json.dumps({"key-alice": {"actor": "uid-alice", "role": "candidate"}})

    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.get_job_opening.return_value = {
        "name": "HR-OPN-BE-001",
        "job_title": "Backend Engineer",
        "designation": "Backend Developer",
        "status": "Open",
    }
    mock_erp.get_designation.return_value = {"skills": []}
    mock_erp.find_or_create_job_applicant.return_value = {"name": "APP-OWN-002"}

    try:
        with (
            patch.object(settings, "AUTH_REQUIRED", False),
            patch.object(settings, "APP_ENV", "development"),
            patch.object(settings, "ERPNEXT_ENABLED", True),
            patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
            patch.object(settings, "API_KEYS_JSON", api_keys),
            patch("app.agents.planner.InterviewPlanner.plan_interview", return_value=_sample_plan()),
        ):
            # Unauthenticated dev session works in dev mode
            r_dev = client.post("/api/v1/interviews", json={
                "candidate_name": "Dev User", "job_role": "Backend Engineer",
                "erpnext_job_opening": "HR-OPN-BE-001",
                "experience_level": "mid", "interview_type": "technical",
                "language": "English", "number_of_questions": 1,
            })
            assert r_dev.status_code == 201
            dev_sid = r_dev.json()["session_id"]
            assert client.get(f"/api/v1/interviews/{dev_sid}").status_code == 200

            # Authenticated user's session created in dev mode CANNOT be accessed by unauthenticated caller
            r_auth = client.post(
                "/api/v1/interviews",
                headers={"X-API-Key": "key-alice"},
                json={
                    "candidate_name": "Alice", "job_role": "Backend Engineer",
                    "erpnext_job_opening": "HR-OPN-BE-001",
                    "experience_level": "mid", "interview_type": "technical",
                    "language": "English", "number_of_questions": 1,
                },
            )
            assert r_auth.status_code == 201
            auth_sid = r_auth.json()["session_id"]
            assert client.get(f"/api/v1/interviews/{auth_sid}").status_code == 403
    finally:
        app.dependency_overrides.clear()
