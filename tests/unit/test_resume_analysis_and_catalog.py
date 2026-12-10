"""Regression & security tests for Resume Upload, Ownership, Deletion, Manual & ERPNext Job Analysis."""

import json
import os
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes.job_openings import clear_job_openings_cache
from app.api.schemas.resume import JobDescriptionExtracted, ResumeMatchLLMResult, ResumeProfileExtracted
from app.core.config import settings
from app.services.job_profile_service import format_job_description_html
from app.services.tech_job_catalog import TECH_JOB_CATALOG


def _mock_analyzer():
    analyzer = MagicMock()
    analyzer.extract_resume_profile.return_value = ResumeProfileExtracted(
        candidate_summary="Experienced Data Engineer with Python and SQL.",
        years_of_experience_estimate=4.0,
        technical_skills=["Python", "SQL", "Apache Airflow"],
        soft_skills=["Communication"],
        tools_and_technologies=["PostgreSQL", "Docker"],
    )
    analyzer.extract_job_description.return_value = JobDescriptionExtracted(
        job_title="Data Engineer",
        required_skills=["Python", "SQL", "Apache Airflow"],
        preferred_skills=["dbt"],
        experience_requirements=["3+ years"],
    )
    analyzer.analyze_match.return_value = (
        ResumeMatchLLMResult(
            match_summary="Strong match on Python, SQL, and Airflow.",
            matching_skills=[],
            strengths=["Strong SQL and Python background"],
            missing_requirements=[],
            resume_suggestions=[],
            role_prep_recommendations=["Prepare dbt examples"],
        ),
        {
            "overall_match_score": 88.0,
            "required_skills_match_score": 90.0,
            "preferred_skills_match_score": 70.0,
            "experience_match_score": 90.0,
            "education_match_score": 85.0,
            "project_match_score": 82.0,
            "scoring_rubric": {"weights": {"required_skills": 0.5}},
        },
    )
    return analyzer


def test_resume_upload_persist_retrieve_multiple_and_delete(client: TestClient, db_session: Session):
    mock_analyzer = _mock_analyzer()
    with patch("app.services.resume_service.ResumeAnalyzer", return_value=mock_analyzer):
        # 1-2. Upload two distinct resumes and verify canonical IDs
        r1 = client.post(
            "/api/v1/resumes/upload",
            files={"file": ("cv_one.txt", b"Python SQL Airflow Data Engineer 4 years experience", "text/plain")},
        )
        assert r1.status_code == 201
        id1 = r1.json()["id"]
        assert id1

        r2 = client.post(
            "/api/v1/resumes/upload",
            files={"file": ("cv_two.txt", b"Backend Developer FastAPI PostgreSQL Docker 5 years", "text/plain")},
        )
        assert r2.status_code == 201
        id2 = r2.json()["id"]
        assert id2 != id1

        # 3 & 14. Both resumes listed and independently retrievable
        listed = client.get("/api/v1/resumes")
        assert listed.status_code == 200
        listed_ids = {item["id"] for item in listed.json()["items"]}
        assert {id1, id2}.issubset(listed_ids)

        g1 = client.get(f"/api/v1/resumes/{id1}")
        g2 = client.get(f"/api/v1/resumes/{id2}")
        assert g1.status_code == 200 and g1.json()["original_filename"] == "cv_one.txt"
        assert g2.status_code == 200 and g2.json()["original_filename"] == "cv_two.txt"

        # 4 & 8. Manual job description analysis succeeds with valid resume ID
        a1 = client.post(
            f"/api/v1/resumes/{id1}/analyze",
            json={
                "job_title": "Data Engineer",
                "job_description": "Looking for a Data Engineer skilled in Python, SQL, and Apache Airflow.",
            },
        )
        assert a1.status_code == 201
        assert a1.json()["resume_id"] == id1
        assert a1.json()["overall_match_score"] == 88.0

        # 5 & 7. Missing / invalid resume IDs return 404
        assert client.post(
            "/api/v1/resumes/nonexistent-uuid-999/analyze",
            json={"job_title": "DE", "job_description": "SQL Python"},
        ).status_code == 404
        assert client.get("/api/v1/resumes/   ").status_code == 404

        # 13. Delete resume removes DB row & stored file and prevents further analysis
        from app.database.models.resume import Resume

        row1 = db_session.query(Resume).filter(Resume.id == id1).first()
        storage_path = row1.storage_path
        assert os.path.exists(storage_path)

        del_res = client.delete(f"/api/v1/resumes/{id1}")
        assert del_res.status_code == 204
        assert not os.path.exists(storage_path)

        assert client.get(f"/api/v1/resumes/{id1}").status_code == 404
        assert client.post(
            f"/api/v1/resumes/{id1}/analyze",
            json={"job_title": "DE", "job_description": "SQL Python"},
        ).status_code == 404

        # Clean up second resume file
        client.delete(f"/api/v1/resumes/{id2}")


def test_resume_ownership_and_rbac_erpnext_catalog(client: TestClient):
    api_keys = json.dumps({
        "key-cand-a": {"actor": "cand-a", "role": "candidate"},
        "key-cand-b": {"actor": "cand-b", "role": "candidate"},
        "key-hr": {"actor": "hr-1", "role": "hr_admin"},
    })
    de_spec = next(x for x in TECH_JOB_CATALOG if x["job_title"] == "Data Engineer")
    de_opening = {
        "name": "HR-OPN-2026-0033",
        "job_title": "Data Engineer",
        "designation": "Data Engineer",
        "status": "Open",
        "description": format_job_description_html(de_spec),
    }

    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.list_job_openings.return_value = [de_opening]
    mock_erp.get_job_opening.side_effect = lambda oid: (
        de_opening
        if oid == "HR-OPN-2026-0033"
        else {"name": "HR-OPN-CLOSED", "job_title": "Old Role", "status": "Closed"}
    )
    mock_erp.get_designation_skills.return_value = ["Python", "SQL"]

    clear_job_openings_cache()
    mock_analyzer = _mock_analyzer()

    with (
        patch.object(settings, "AUTH_REQUIRED", True),
        patch.object(settings, "API_KEYS_JSON", api_keys),
        patch("app.services.resume_service.ResumeAnalyzer", return_value=mock_analyzer),
        patch("app.api.routes.job_openings.ERPNextClient", return_value=mock_erp),
        patch("app.services.resume_service.ERPNextClient", return_value=mock_erp),
        patch("app.api.routes.erpnext.ERPNextClient", return_value=mock_erp),
    ):
        # 6. Candidate A uploads a resume; Candidate B cannot read, analyze, or delete it
        up_a = client.post(
            "/api/v1/resumes/upload",
            headers={"X-API-Key": "key-cand-a"},
            files={"file": ("cand_a.txt", b"Candidate A Python SQL Data Engineer resume", "text/plain")},
        )
        assert up_a.status_code == 201
        rid_a = up_a.json()["id"]

        assert client.get(f"/api/v1/resumes/{rid_a}", headers={"X-API-Key": "key-cand-b"}).status_code == 403
        assert client.post(
            f"/api/v1/resumes/{rid_a}/analyze",
            headers={"X-API-Key": "key-cand-b"},
            json={"job_title": "DE", "job_description": "SQL Python"},
        ).status_code == 403
        assert client.delete(f"/api/v1/resumes/{rid_a}", headers={"X-API-Key": "key-cand-b"}).status_code == 403

        # 9-11. Candidate cannot access protected /api/v1/erpnext/* HR endpoints (403),
        #       but CAN access the safe public/candidate catalog /api/v1/job-openings (200)
        assert client.get("/api/v1/erpnext/job-openings", headers={"X-API-Key": "key-cand-a"}).status_code == 403
        assert client.get("/api/v1/erpnext/job-openings", headers={"X-API-Key": "key-hr"}).status_code == 200

        cat_res = client.get("/api/v1/job-openings", headers={"X-API-Key": "key-cand-a"})
        assert cat_res.status_code == 200
        item = cat_res.json()["items"][0]
        assert item["job_opening_id"] == "HR-OPN-2026-0033"
        assert "applicant" not in json.dumps(item).lower()

        # Candidate A analyzes their resume against the approved ERPNext Job Opening
        an_erp = client.post(
            f"/api/v1/resumes/{rid_a}/analyze",
            headers={"X-API-Key": "key-cand-a"},
            json={"erpnext_job_opening": "HR-OPN-2026-0033"},
        )
        assert an_erp.status_code == 201
        assert an_erp.json()["erpnext_job_opening"] == "HR-OPN-2026-0033"
        assert an_erp.json()["job_source"] == "erpnext"

        # 12. Closed Job Opening rejected with 422
        an_closed = client.post(
            f"/api/v1/resumes/{rid_a}/analyze",
            headers={"X-API-Key": "key-cand-a"},
            json={"erpnext_job_opening": "HR-OPN-CLOSED"},
        )
        assert an_closed.status_code == 422

        # ERPNext unavailable -> 503
        mock_erp.get_job_opening.side_effect = RuntimeError("ERPNext unreachable")
        an_503 = client.post(
            f"/api/v1/resumes/{rid_a}/analyze",
            headers={"X-API-Key": "key-cand-a"},
            json={"erpnext_job_opening": "HR-OPN-2026-0033"},
        )
        assert an_503.status_code == 503

        client.delete(f"/api/v1/resumes/{rid_a}", headers={"X-API-Key": "key-cand-a"})
