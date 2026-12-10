"""Comprehensive tests for ERPNext Tech Job Catalog, Rich Profiles, Strict Selection, and Zero-Repetition Engine."""

from unittest.mock import MagicMock, patch
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.evaluators.adaptive import AdaptiveInterviewer
from app.agents.evaluators.follow_up_generator import FollowUpGenerator
from app.agents.planner import InterviewPlanner, PlannerError
from app.api.routes.job_openings import clear_job_openings_cache
from app.api.schemas.common import ExperienceLevel, InterviewType
from app.api.schemas.evaluation import AdaptiveAction, AdaptiveDecision, AdaptiveQuestionPayload, DifficultyDirection
from app.api.schemas.interview import Competency, InterviewCreateRequest, InterviewPlan, PlannedQuestion
from app.core.config import settings
from app.services.erpnext_seed_service import ERPNextSeedService
from app.services.job_profile_service import build_rich_job_profile, format_job_description_html
from app.services.question_history_service import QuestionHistoryService, semantic_similarity
from app.services.tech_job_catalog import TECH_JOB_CATALOG


def test_tech_job_catalog_size_and_rich_profiles():
    assert len(TECH_JOB_CATALOG) >= 60
    seed_ids = {item["seed_id"] for item in TECH_JOB_CATALOG}
    titles = {item["job_title"] for item in TECH_JOB_CATALOG}
    assert len(seed_ids) == len(TECH_JOB_CATALOG)
    assert len(titles) == len(TECH_JOB_CATALOG)

    for item in TECH_JOB_CATALOG:
        assert len(item["technical_skills"]) >= 12, f"{item['job_title']} has < 12 technical skills"
        assert len(item["soft_skills"]) >= 5, f"{item['job_title']} has < 5 soft skills"
        assert len(item["tools"]) >= 3, f"{item['job_title']} has < 3 tools"
        assert len(item["responsibilities"]) >= 3
        assert len(item["competencies"]) >= 3

        html = format_job_description_html(item)
        profile = build_rich_job_profile(
            {
                "name": f"HR-OPN-{item['seed_id']}",
                "job_title": item["job_title"],
                "designation": item["designation"],
                "status": "Open",
                "description": html,
            }
        )
        assert profile.job_opening_id == f"HR-OPN-{item['seed_id']}"
        assert profile.location == item["location"]
        assert len(profile.technical_skills) >= 12
        assert len(profile.soft_skills) >= 5
        assert len(profile.tools) >= 3


def test_erpnext_seed_service_idempotent_and_preserves_unrelated():
    sample_specs = TECH_JOB_CATALOG[:2]
    mock_client = MagicMock()
    mock_client.is_configured = True

    existing_rows = [
        {
            "name": "HR-OPN-2026-0001",
            "job_title": "Financial Analyst",
            "designation": "Analyst",
            "status": "Open",
            "description": "<p>Unrelated finance role</p>",
        },
        {
            "name": "HR-OPN-2026-TECH01",
            "job_title": sample_specs[0]["job_title"],
            "designation": "Old Designation",
            "status": "Open",
            "description": format_job_description_html(sample_specs[0]),
        },
    ]

    put_paths = []

    def fake_request(method, path, params=None, json_body=None):
        if method == "GET" and path == "/api/resource/Company":
            return {"data": [{"name": "TechCo"}]}
        if method == "GET" and path == "/api/resource/Job Opening":
            return {"data": existing_rows}
        if method == "GET" and path.startswith("/api/resource/Skill/"):
            return {"data": {"name": "Skill"}}
        if method == "GET" and path.startswith("/api/resource/Designation/"):
            return {"data": {"name": "Desig", "skills": []}}
        if method == "PUT":
            put_paths.append(path)
            return {"data": {"name": "updated"}}
        if method == "POST":
            return {"data": {"name": "created"}}
        return {"data": {}}

    mock_client._request.side_effect = fake_request
    mock_client.list_job_openings.return_value = existing_rows + [
        {
            "name": "HR-OPN-2026-TECH02",
            "job_title": sample_specs[1]["job_title"],
            "designation": sample_specs[1]["designation"],
            "status": "Open",
            "description": format_job_description_html(sample_specs[1]),
        }
    ]

    svc = ERPNextSeedService(client=mock_client)
    summary = svc.seed_tech_jobs(catalog=sample_specs)
    assert summary.catalog_size == 2
    assert summary.created == 1
    assert summary.updated == 1
    assert summary.skipped_unrelated == 1
    assert summary.failed == 0
    assert summary.total_active_tech_openings == 2
    # Unrelated opening HR-OPN-2026-0001 was never updated
    assert all("HR-OPN-2026-0001" not in p for p in put_paths)


def test_job_openings_api_search_filter_and_errors(client: TestClient):
    clear_job_openings_cache()
    openings = [
        {
            "name": "HR-OPN-DE-001",
            "job_title": "Data Engineer",
            "designation": "Data Engineer",
            "status": "Open",
            "description": format_job_description_html(
                next(x for x in TECH_JOB_CATALOG if x["job_title"] == "Data Engineer")
            ),
        },
        {
            "name": "HR-OPN-PY-001",
            "job_title": "Senior Python Developer",
            "designation": "Python Developer",
            "status": "Open",
            "description": format_job_description_html(
                next(x for x in TECH_JOB_CATALOG if x["job_title"] == "Senior Python Developer")
            ),
        },
    ]
    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.list_job_openings.return_value = openings
    mock_erp.get_designation_skills.return_value = []
    mock_erp.get_job_opening.side_effect = lambda oid: (
        openings[0]
        if oid == "HR-OPN-DE-001"
        else {"name": oid, "job_title": "Closed Role", "status": "Closed"}
        if oid == "HR-OPN-CLOSED"
        else (_ for _ in ()).throw(
            httpx.HTTPStatusError(
                "Not Found",
                request=httpx.Request("GET", "http://erpnext/api"),
                response=httpx.Response(404),
            )
        )
    )

    with patch("app.api.routes.job_openings.ERPNextClient", return_value=mock_erp):
        res_all = client.get("/api/v1/job-openings")
        assert res_all.status_code == 200
        assert res_all.json()["total"] == 2

        res_search = client.get("/api/v1/job-openings?q=Data%20Engineer")
        assert res_search.status_code == 200
        assert res_search.json()["total"] == 1
        assert res_search.json()["items"][0]["job_opening_id"] == "HR-OPN-DE-001"

        res_cat = client.get("/api/v1/job-openings?category=Data%20Engineering")
        assert res_cat.status_code == 200
        assert res_cat.json()["total"] == 1

        res_detail = client.get("/api/v1/job-openings/HR-OPN-DE-001")
        assert res_detail.status_code == 200
        assert len(res_detail.json()["technical_skills"]) >= 12

        res_closed = client.get("/api/v1/job-openings/HR-OPN-CLOSED")
        assert res_closed.status_code == 422

        res_404 = client.get("/api/v1/job-openings/HR-OPN-UNKNOWN")
        assert res_404.status_code == 404

    clear_job_openings_cache()
    mock_erp.list_job_openings.side_effect = RuntimeError("ERPNext down")
    with patch("app.api.routes.job_openings.ERPNextClient", return_value=mock_erp):
        res_503 = client.get("/api/v1/job-openings")
        assert res_503.status_code == 503


def test_create_interview_rejects_arbitrary_and_closed_openings(client: TestClient):
    # 1. Arbitrary job_role without erpnext_job_opening -> 422
    res_arb = client.post(
        "/api/v1/interviews",
        json={
            "candidate_name": "Test Candidate",
            "job_role": "Arbitrary Invented Role",
            "experience_level": "mid",
            "interview_type": "technical",
            "number_of_questions": 2,
        },
    )
    assert res_arb.status_code == 422

    # 2. Closed Job Opening -> 422
    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.get_job_opening.return_value = {
        "name": "HR-OPN-CLOSED",
        "job_title": "Data Engineer",
        "status": "Closed",
    }
    with (
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
    ):
        res_closed = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Test Candidate",
                "erpnext_job_opening": "HR-OPN-CLOSED",
                "experience_level": "mid",
                "interview_type": "technical",
                "number_of_questions": 2,
            },
        )
        assert res_closed.status_code == 422

    # 3. ERPNext unavailable -> 503
    mock_erp.get_job_opening.side_effect = RuntimeError("Connection refused")
    with (
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
    ):
        res_503 = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Test Candidate",
                "erpnext_job_opening": "HR-OPN-DE-001",
                "experience_level": "mid",
                "interview_type": "technical",
                "number_of_questions": 2,
            },
        )
        assert res_503.status_code == 503


def test_question_history_semantic_dedup_and_isolation(db_session: Session):
    svc = QuestionHistoryService(db_session)

    q1 = "How do you design an idempotent ETL pipeline in Apache Airflow with Spark?"
    svc.record_delivered_question(
        candidate_id="cand-alice",
        job_opening_id="HR-OPN-DE-001",
        session_id="sess-1",
        question={"question_text": q1, "skill": "Apache Airflow", "difficulty": "medium", "question_type": "technical"},
        is_follow_up=False,
    )

    alice_de = svc.load_history("cand-alice", "HR-OPN-DE-001")
    assert len(alice_de) == 1

    # Exact duplicate detected for Alice on HR-OPN-DE-001
    is_dup_exact, _, sim_exact = svc.check_duplicate(q1, [r.question_text for r in alice_de])
    assert is_dup_exact is True
    assert sim_exact == 1.0

    # Semantic paraphrase detected
    paraphrase = "Explain how to build an idempotent ETL pipeline using Apache Airflow and Spark."
    sim_val = semantic_similarity(q1, paraphrase)
    assert sim_val >= 0.45
    is_dup_sem, _, _ = svc.check_duplicate(paraphrase, [r.question_text for r in alice_de])
    assert is_dup_sem is True

    # Different candidate (Bob) on same opening has empty history -> independent!
    assert svc.load_history("cand-bob", "HR-OPN-DE-001") == []

    # Same candidate (Alice) on different opening has empty history -> independent!
    assert svc.load_history("cand-alice", "HR-OPN-PY-001") == []

    # Competency coverage tracks covered vs uncovered skills
    cov = svc.compute_competency_coverage(alice_de, ["Apache Airflow", "SQL", "dbt"])
    assert "Apache Airflow" in cov["covered_skills"]
    assert "SQL" in cov["uncovered_skills"]
    assert "dbt" in cov["uncovered_skills"]


def test_planner_rejects_repeated_questions_and_retries():
    prior_q = "How do you optimize slow SQL window functions in PostgreSQL?"
    dup_plan = InterviewPlan(
        competencies=[Competency(name="SQL", description="SQL tuning", target_skills=["SQL"])],
        target_skills=["SQL"],
        questions=[
            PlannedQuestion(
                question_id="q1",
                question_index=0,
                question_text="Explain how to optimize slow SQL window functions in PostgreSQL.",
                skill="SQL",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Indexing"],
                evaluation_criteria=["Clarity"],
            )
        ],
        summary="Duplicate plan summary for SQL",
    )
    fresh_plan = InterviewPlan(
        competencies=[Competency(name="Streaming", description="Kafka", target_skills=["Kafka"])],
        target_skills=["Kafka"],
        questions=[
            PlannedQuestion(
                question_id="q2",
                question_index=0,
                question_text="How does Kafka partitioning guarantee per-key ordering under consumer group rebalancing?",
                skill="Kafka",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Partition key hashing"],
                evaluation_criteria=["Accuracy"],
            )
        ],
        summary="Fresh plan summary for Kafka",
    )

    planner = InterviewPlanner(llm=MagicMock(), max_retries=2)
    req = InterviewCreateRequest(
        candidate_name="Alice",
        erpnext_job_opening="HR-OPN-DE-001",
        experience_level=ExperienceLevel.MID,
        interview_type=InterviewType.TECHNICAL,
        number_of_questions=1,
    )

    with patch(
        "app.agents.planner.invoke_structured_llm",
        side_effect=[(dup_plan, {}), (fresh_plan, {})],
    ) as mock_llm:
        plan = planner.plan_interview(req, excluded_questions=[prior_q])
        assert mock_llm.call_count == 2
        assert "Kafka partitioning" in plan.questions[0].question_text

    # If all retries duplicate, PlannerError is raised
    with patch(
        "app.agents.planner.invoke_structured_llm",
        side_effect=[(dup_plan, {}), (dup_plan, {})],
    ):
        with pytest.raises(PlannerError):
            planner.plan_interview(req, excluded_questions=[prior_q])


def test_adaptive_and_followup_no_repeat_enforcement():
    prior_q = "How do you design an idempotent ETL pipeline in Apache Airflow?"
    dup_payload = AdaptiveQuestionPayload(
        question_text="Explain how to design an idempotent ETL pipeline using Apache Airflow.",
        skill="Airflow",
        difficulty="medium",
        question_type="technical",
        expected_answer_elements=["Idempotency"],
        evaluation_criteria=["Depth"],
    )
    fresh_payload = AdaptiveQuestionPayload(
        question_text="How do you handle late-arriving data watermarks in Apache Flink?",
        skill="Stream Processing",
        difficulty="hard",
        question_type="technical",
        expected_answer_elements=["Watermarks"],
        evaluation_criteria=["Accuracy"],
    )

    interviewer = AdaptiveInterviewer(llm=MagicMock())
    decision = AdaptiveDecision(
        action=AdaptiveAction.GENERATE_ADAPTIVE_QUESTION,
        difficulty_direction=DifficultyDirection.MAINTAIN,
        target_difficulty="hard",
        target_competency="Stream Processing",
        reasoning="Test",
    )
    with patch(
        "app.agents.evaluators.adaptive.invoke_structured_llm",
        side_effect=[(dup_payload, {}), (fresh_payload, {})],
    ):
        q = interviewer.generate_adaptive_question(
            state={"job_role": "Data Engineer", "experience_level": "mid"},
            decision=decision,
            slot_index=1,
            asked_texts=[prior_q],
        )
        assert "watermarks" in q["question_text"].lower()

    fu_gen = FollowUpGenerator(llm=MagicMock())
    with patch.object(
        fu_gen,
        "_invoke_text_llm",
        side_effect=[
            "Explain how to design an idempotent ETL pipeline using Apache Airflow.",
            "How would you implement dead-letter queues for malformed Kafka records?",
        ],
    ):
        fu = fu_gen.generate_follow_up(
            question={"question_text": prior_q},
            candidate_answer="I use Airflow tasks.",
            target_concept="Kafka DLQ",
            feedback_summary="Explain failure handling",
            job_role="Data Engineer",
            experience_level="mid",
            excluded_questions=[prior_q],
        )
        assert "dead-letter" in fu.lower()


def test_e2e_data_engineer_zero_repetition_journey(
    client: TestClient,
    db_session: Session,
):
    """End-to-end 11-step Data Engineer verification across sessions, candidates, and openings."""
    from app.api.schemas.common import CandidateIntent
    from app.api.schemas.evaluation import (
        CommunicationEvaluation,
        FinalReportStructured,
        IntentClassificationResult,
        TechnicalEvaluation,
    )

    de_spec = next(x for x in TECH_JOB_CATALOG if x["job_title"] == "Data Engineer")
    py_spec = next(x for x in TECH_JOB_CATALOG if x["job_title"] == "Senior Python Developer")

    de_opening = {
        "name": "HR-OPN-2026-0033",
        "job_title": "Data Engineer",
        "designation": "Data Engineer",
        "status": "Open",
        "description": format_job_description_html(de_spec),
    }
    py_opening = {
        "name": "HR-OPN-2026-0003",
        "job_title": "Senior Python Developer",
        "designation": "Python Developer",
        "status": "Open",
        "description": format_job_description_html(py_spec),
    }

    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.list_job_openings.return_value = [de_opening, py_opening]
    mock_erp.get_job_opening.side_effect = lambda oid: (
        de_opening if oid == "HR-OPN-2026-0033" else py_opening
    )
    mock_erp.get_designation.return_value = {"skills": []}
    mock_erp.get_designation_skills.return_value = []
    mock_erp.find_or_create_job_applicant.return_value = {"name": "APP-AHMED"}

    q1_sql = "How do you optimize slow SQL window functions and partition pruning in a cloud data warehouse?"
    fu_sql = "How does clustering by event_date affect micro-partition pruning for range predicates?"
    q_dup_attempt = "Explain how to optimize slow SQL window functions and partition pruning in a cloud data warehouse."
    q2_airflow = "How do you design idempotent DAG backfills and SLA alerting in Apache Airflow?"

    plan_attempt_1 = InterviewPlan(
        competencies=[Competency(name="SQL & Data Warehousing", description="Query tuning", target_skills=["SQL", "Data Warehousing"])],
        target_skills=["SQL", "Data Warehousing"],
        questions=[
            PlannedQuestion(
                question_id="de-q1",
                question_index=0,
                question_text=q1_sql,
                skill="SQL",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Partition pruning", "Window framing"],
                evaluation_criteria=["Accuracy", "Depth"],
            )
        ],
        summary="Data Engineer Attempt 1 Plan",
    )
    plan_attempt_2_dup = InterviewPlan(
        competencies=[Competency(name="SQL & Data Warehousing", description="Query tuning", target_skills=["SQL"])],
        target_skills=["SQL"],
        questions=[
            PlannedQuestion(
                question_id="de-q1-dup",
                question_index=0,
                question_text=q_dup_attempt,
                skill="SQL",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Partition pruning"],
                evaluation_criteria=["Accuracy"],
            )
        ],
        summary="Duplicate attempt that must be rejected",
    )
    plan_attempt_2_fresh = InterviewPlan(
        competencies=[Competency(name="ETL & Orchestration", description="Airflow pipelines", target_skills=["Apache Airflow", "ETL"])],
        target_skills=["Apache Airflow", "ETL"],
        questions=[
            PlannedQuestion(
                question_id="de-q2",
                question_index=0,
                question_text=q2_airflow,
                skill="Apache Airflow",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Idempotency", "SLA callbacks"],
                evaluation_criteria=["Architecture"],
            )
        ],
        summary="Data Engineer Attempt 2 Fresh Plan",
    )
    final_rep = FinalReportStructured(
        summary="Completed Data Engineer assessment.",
        overall_score=7.5,
        technical_score=7.5,
        communication_score=7.5,
        problem_solving_assessment="Solid",
        strengths=["SQL"],
        weaknesses=[],
        recommendations=[],
        learning_plan={},
        suggested_revision_topics=[],
        final_feedback="Good job.",
    )

    clear_job_openings_cache()
    with (
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.api.routes.job_openings.ERPNextClient", return_value=mock_erp),
        patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
        patch("app.services.erpnext_sync_service.ERPNextSyncService.sync_completed_session", return_value=None),
        patch(
            "app.agents.planner.invoke_structured_llm",
            side_effect=[
                (plan_attempt_1, {}),
                (plan_attempt_2_dup, {}),
                (plan_attempt_2_fresh, {}),
                (plan_attempt_1, {}),  # Bob can still receive q1_sql!
                (plan_attempt_1, {}),  # Ahmed on different opening has independent history!
            ],
        ),
        patch(
            "app.graph.nodes.execution.IntentClassifier.classify_intent",
            return_value=IntentClassificationResult(
                intent=CandidateIntent.ANSWER, confidence=0.98, reasoning="Candidate answered"
            ),
        ),
        patch(
            "app.graph.nodes.evaluation.TechnicalEvaluator.evaluate",
            return_value=TechnicalEvaluation(
                score=3.5,
                strengths=["Mentioned indexes"],
                weaknesses=["Missed partition pruning"],
                missing_concepts=["partition pruning"],
                technical_feedback="Needs deeper explanation of partition pruning.",
            ),
        ),
        patch(
            "app.graph.nodes.evaluation.CommunicationEvaluator.evaluate",
            return_value=CommunicationEvaluation(
                score=4.5,
                clarity_notes="Brief",
                strengths=["Direct"],
                weaknesses=["Lacks detail"],
                problem_solving_observations="Incomplete",
            ),
        ),
        patch("app.graph.nodes.execution.FollowUpGenerator._invoke_text_llm", return_value=fu_sql),
        patch("app.graph.nodes.execution.ReportGenerator.generate_report", return_value=final_rep),
    ):
        # 1. Select Data Engineer from ERPNext
        openings_res = client.get("/api/v1/job-openings?q=Data%20Engineer")
        assert openings_res.status_code == 200
        de_id = openings_res.json()["items"][0]["job_opening_id"]
        assert de_id == "HR-OPN-2026-0033"

        # 2. Create interview for Ahmed
        c1 = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Ahmed",
                "erpnext_job_opening": de_id,
                "experience_level": "mid",
                "interview_type": "technical",
                "number_of_questions": 1,
            },
        )
        assert c1.status_code == 201
        s1_id = c1.json()["session_id"]

        # 3. Start interview -> receive initial SQL question
        st1 = client.post(f"/api/v1/interviews/{s1_id}/start")
        assert st1.status_code == 200
        assert st1.json()["current_question"]["question_text"] == q1_sql

        # 4. Submit weak answer -> receive adaptive follow-up
        msg1 = client.post(
            f"/api/v1/interviews/{s1_id}/messages",
            json={"message": "I usually add an index to speed up queries."},
        )
        assert msg1.status_code == 200
        assert fu_sql in msg1.json()["response_message"]

        # 5. Verify both initial question and follow-up are stored in persistent question history
        from app.services.question_history_service import resolve_question_history_candidate_id

        hist_svc = QuestionHistoryService(db_session)
        ahmed_de_hist = hist_svc.load_history(
            resolve_question_history_candidate_id(candidate_name="Ahmed"), de_id
        )
        stored_texts = [h.question_text for h in ahmed_de_hist]
        assert q1_sql in stored_texts
        assert fu_sql in stored_texts
        assert any(h.is_follow_up for h in ahmed_de_hist)

        # 6. End the session
        end1 = client.post(f"/api/v1/interviews/{s1_id}/end")
        assert end1.status_code == 200

        # 7-9. Second Data Engineer interview for Ahmed: duplicate rejected, fresh Data Engineering question selected
        c2 = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Ahmed",
                "erpnext_job_opening": de_id,
                "experience_level": "mid",
                "interview_type": "technical",
                "number_of_questions": 1,
            },
        )
        assert c2.status_code == 201
        s2_id = c2.json()["session_id"]
        st2 = client.post(f"/api/v1/interviews/{s2_id}/start")
        assert st2.status_code == 200
        assert st2.json()["current_question"]["question_text"] == q2_airflow
        assert st2.json()["current_question"]["skill"] == "Apache Airflow"

        # 10. Different candidate (Bob) on Data Engineer -> isolated, can receive q1_sql
        c_bob = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Bob",
                "erpnext_job_opening": de_id,
                "experience_level": "mid",
                "interview_type": "technical",
                "number_of_questions": 1,
            },
        )
        assert c_bob.status_code == 201
        st_bob = client.post(f"/api/v1/interviews/{c_bob.json()['session_id']}/start")
        assert st_bob.status_code == 200
        assert st_bob.json()["current_question"]["question_text"] == q1_sql

        # 11. Same candidate (Ahmed) on another Job Opening -> independent history
        c_other = client.post(
            "/api/v1/interviews",
            json={
                "candidate_name": "Ahmed",
                "erpnext_job_opening": "HR-OPN-2026-0003",
                "experience_level": "senior",
                "interview_type": "technical",
                "number_of_questions": 1,
            },
        )
        assert c_other.status_code == 201
        st_other = client.post(f"/api/v1/interviews/{c_other.json()['session_id']}/start")
        assert st_other.status_code == 200
        assert st_other.json()["current_question"]["question_text"] == q1_sql

