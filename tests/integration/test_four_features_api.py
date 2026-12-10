import json
import uuid
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from app.core.config import settings
from app.database.connection import get_db
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.main import create_application


def _build_test_client(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "RESUME_UPLOAD_DIR", str(tmp_path / "resumes"))
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(
        settings,
        "API_KEYS_JSON",
        json.dumps({
            "cand-alice-key": {"actor": "alice@example.com", "role": "candidate"},
            "cand-bob-key": {"actor": "bob@example.com", "role": "candidate"},
        }),
    )
    app = create_application()
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def test_full_integrated_journey_and_candidate_isolation(db_session, tmp_path, monkeypatch):
    client = _build_test_client(db_session, tmp_path, monkeypatch)
    alice_headers = {"X-API-Key": "cand-alice-key"}
    bob_headers = {"X-API-Key": "cand-bob-key"}

    # 1. Alice uploads resume
    resume_content = (
        b"Alice Engineer\n"
        b"Skills: Python, FastAPI, PostgreSQL, Docker\n"
        b"Experience: 4 years building backend microservices and REST APIs."
    )
    up_resp = client.post(
        "/api/v1/resumes/upload",
        headers=alice_headers,
        files={"file": ("alice_resume.txt", resume_content, "text/plain")},
    )
    assert up_resp.status_code == 201
    resume_id = up_resp.json()["id"]

    # 2. Candidate data isolation: Bob cannot read or delete Alice's resume
    bob_get = client.get(f"/api/v1/resumes/{resume_id}", headers=bob_headers)
    assert bob_get.status_code == 403
    bob_del = client.delete(f"/api/v1/resumes/{resume_id}", headers=bob_headers)
    assert bob_del.status_code == 403

    # 3. Alice analyzes resume against manual JD (and verifies idempotency on repeat)
    jd_payload = {
        "job_title": "Senior Python Engineer",
        "job_description": "Looking for Python, FastAPI, PostgreSQL, and Kubernetes expertise.",
    }
    an_resp_1 = client.post(f"/api/v1/resumes/{resume_id}/analyze", headers=alice_headers, json=jd_payload)
    assert an_resp_1.status_code == 201
    analysis_id = an_resp_1.json()["id"]

    an_resp_2 = client.post(f"/api/v1/resumes/{resume_id}/analyze", headers=alice_headers, json=jd_payload)
    assert an_resp_2.status_code == 201
    assert an_resp_2.json()["id"] == analysis_id  # Idempotent reuse

    # 4. Seed two completed interviews for Alice
    def _seed_interview(score: float, skill_score: float) -> str:
        sid = str(uuid.uuid4())
        sess = InterviewSession(
            id=sid,
            candidate_name="Alice",
            candidate_email="alice@example.com",
            job_role="Senior Python Engineer",
            experience_level="senior",
            interview_type="technical",
            number_of_questions=1,
            interview_status="completed",
            completed_at=datetime.now(timezone.utc),
        )
        db_session.add(sess)
        db_session.flush()
        qid = str(uuid.uuid4())
        db_session.add(
            InterviewQuestion(
                id=qid,
                session_id=sid,
                question_index=0,
                question_text="Explain FastAPI async lifecycle.",
                skill="FastAPI",
                difficulty="medium",
                question_type="technical",
                question_status="answered",
            )
        )
        db_session.flush()
        db_session.add(
            InterviewAnswer(
                id=str(uuid.uuid4()),
                session_id=sid,
                question_id=qid,
                candidate_answer="FastAPI uses ASGI and lifespan context managers.",
                technical_score=skill_score,
                communication_score=score,
                average_score=skill_score,
                evaluation_data={"technical_evaluation": {"weaknesses": ["Need deeper middleware knowledge"]}, "communication_evaluation": {}},
                answer_status="evaluated",
            )
        )
        db_session.add(
            EvaluationReport(
                id=str(uuid.uuid4()),
                session_id=sid,
                overall_score=score,
                technical_score=skill_score,
                communication_score=score,
                strengths=["Clear structure"],
                weaknesses=["Need deeper middleware knowledge"],
                recommendations=["Practice ASGI middleware"],
            )
        )
        db_session.commit()
        return sid

    s1 = _seed_interview(6.0, 5.5)
    s2 = _seed_interview(8.5, 8.5)

    # 5. Skill Gap Analysis linked to resume analysis
    sg_resp = client.post(
        "/api/v1/skill-gaps/generate",
        headers=alice_headers,
        json={"session_id": s1, "resume_analysis_id": analysis_id},
    )
    assert sg_resp.status_code == 201
    sg_id = sg_resp.json()["id"]
    assert sg_resp.json()["resume_analysis_id"] == analysis_id

    # 6. Generate Learning Roadmap & complete a task
    rm_resp = client.post(
        "/api/v1/roadmap/generate",
        headers=alice_headers,
        json={
            "skill_gap_analysis_id": sg_id,
            "resume_analysis_id": analysis_id,
            "session_id": s1,
            "confirmed_track_selection": True,
        },
    )
    assert rm_resp.status_code == 201
    tasks = rm_resp.json()["tasks"]
    assert len(tasks) >= 1

    patch_resp = client.patch(
        f"/api/v1/roadmap/tasks/{tasks[0]['id']}",
        headers=alice_headers,
        json={"status": "completed", "progress_notes": "Completed FastAPI lab"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "completed"

    # 7. Performance Comparison across s1 and s2
    perf_resp = client.post(
        "/api/v1/performance/compare",
        headers=alice_headers,
        json={"session_ids": [s1, s2]},
    )
    assert perf_resp.status_code == 200
    assert perf_resp.json()["is_directly_comparable"] is True
    assert perf_resp.json()["score_deltas"]["overall_delta"] == 2.5

    # 8. Unauthenticated request blocked when AUTH_REQUIRED=true
    unauth = client.get("/api/v1/roadmap")
    assert unauth.status_code == 401
