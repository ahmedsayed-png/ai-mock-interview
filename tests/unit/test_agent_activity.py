"""Comprehensive tests for Agent Activity & Execution Trace system."""

import json
import threading
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.schemas.common import CandidateIntent, ExperienceLevel, InterviewType
from app.api.schemas.evaluation import (
    AdaptiveAction,
    AdaptiveDecision,
    CommunicationEvaluation,
    DifficultyDirection,
    FinalReportStructured,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.api.schemas.interview import Competency, InterviewPlan, PlannedQuestion
from app.agents.tool_executor import AgentToolRegistry, ToolCallRequest
from app.core.config import settings
from app.database.models.interview_session import InterviewSession
from app.services.agent_activity_service import (
    AgentActivityEventType,
    AgentActivityService,
    activity_trace_scope,
    sanitize_summary,
)


def test_sanitize_summary_redacts_secrets_and_emails():
    raw = "Bearer eyJhbGciOiJIUzI1NiJ9 AIzaSyDummyKeyValue1234567890abc token abc:xyz user@example.com"
    cleaned = sanitize_summary(raw)
    assert cleaned is not None
    assert "AIza" not in cleaned
    assert "eyJhbGci" not in cleaned
    assert "abc:xyz" not in cleaned
    assert "user@example.com" not in cleaned
    assert "[REDACTED]" in cleaned


def test_agent_activity_full_graph_events_persistence_and_metrics(
    client: TestClient,
    db_session: Session,
):
    """Verify real LangGraph execution emits GRAPH_STARTED, NODE_STARTED/COMPLETED, ROUTE_SELECTED, TOOL_CALL, DECISION_MADE, and INTERVIEW_COMPLETED."""
    plan = InterviewPlan(
        competencies=[Competency(name="Data Engineering", description="SQL & ETL", target_skills=["SQL"])],
        target_skills=["SQL"],
        questions=[
            PlannedQuestion(
                question_id="act-q1",
                question_index=0,
                question_text="How do you optimize SQL window functions?",
                skill="SQL",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Partitioning", "Indexing"],
                evaluation_criteria=["Accuracy"],
            ),
            PlannedQuestion(
                question_id="act-q2",
                question_index=1,
                question_text="How do you handle backfills in Airflow?",
                skill="Airflow",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=["Idempotency"],
                evaluation_criteria=["Depth"],
            ),
        ],
        summary="Agent Activity Test Plan",
    )
    mock_erp = MagicMock()
    mock_erp.is_configured = True
    mock_erp.get_job_opening.return_value = {
        "name": "HR-OPN-2026-0033",
        "job_title": "Data Engineer",
        "designation": "Data Engineer",
        "status": "Open",
    }
    mock_erp.get_designation.return_value = {"skills": []}
    mock_erp.find_or_create_job_applicant.return_value = {"name": "APP-ACT"}

    final_rep = FinalReportStructured(
        summary="Completed interview.",
        overall_score=8.0,
        technical_score=8.0,
        communication_score=8.0,
        problem_solving_assessment="Strong",
        strengths=["SQL"],
        weaknesses=[],
        recommendations=[],
        learning_plan={},
        suggested_revision_topics=[],
        final_feedback="Well done.",
    )

    db_session.expire_on_commit = False
    emit_lock = threading.Lock()
    orig_emit = AgentActivityService.emit

    def locked_emit(**kwargs):
        with emit_lock:
            return orig_emit(**kwargs)

    with (
        patch.object(AgentActivityService, "emit", staticmethod(locked_emit)),
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.services.interview_service.ERPNextClient", return_value=mock_erp),
        patch("app.services.erpnext_sync_service.ERPNextSyncService.sync_completed_session", return_value=None),
        patch("app.agents.planner.InterviewPlanner.plan_interview", return_value=plan),
        patch(
            "app.graph.nodes.execution.IntentClassifier.classify_intent",
            return_value=IntentClassificationResult(
                intent=CandidateIntent.ANSWER, confidence=0.95, reasoning="Answer"
            ),
        ),
        patch(
            "app.graph.nodes.evaluation.TechnicalEvaluator.evaluate",
            return_value=TechnicalEvaluation(
                score=8.0, strengths=["Clear"], weaknesses=[], missing_concepts=[], technical_feedback="Good"
            ),
        ),
        patch(
            "app.graph.nodes.evaluation.CommunicationEvaluator.evaluate",
            return_value=CommunicationEvaluation(
                score=8.0, clarity_notes="Clear", strengths=["Concise"], weaknesses=[], problem_solving_observations="Ok"
            ),
        ),
        patch(
            "app.agents.evaluators.adaptive.AdaptiveInterviewer.decide_next_step",
            return_value=(
                AdaptiveDecision(
                    action=AdaptiveAction.COMPLETE_INTERVIEW,
                    difficulty_direction=DifficultyDirection.MAINTAIN,
                    target_difficulty="medium",
                    target_competency="SQL",
                    reasoning="All competencies covered sufficiently.",
                ),
                {"trace_meta": {"status": "success", "latency_ms": 12.0, "attempts": 1}},
            ),
        ),
        patch("app.graph.nodes.execution.ReportGenerator.generate_report", return_value=final_rep),
        patch("app.services.agent_activity_service.SessionLocal", return_value=db_session),
    ):
        # Prevent SessionLocal().close() from closing test db_session
        with patch.object(db_session, "close", return_value=None):
            create_res = client.post(
                "/api/v1/interviews",
                json={
                    "candidate_name": "Activity Tester",
                    "erpnext_job_opening": "HR-OPN-2026-0033",
                    "experience_level": "mid",
                    "interview_type": "technical",
                    "number_of_questions": 2,
                },
            )
            assert create_res.status_code == 201
            sid = create_res.json()["session_id"]

            assert client.post(f"/api/v1/interviews/{sid}/start").status_code == 200
            assert (
                client.post(
                    f"/api/v1/interviews/{sid}/messages",
                    json={"message": "I partition tables and index filter columns."},
                ).status_code
                == 200
            )

            ev_res = client.get(f"/api/v1/agent-activity/sessions/{sid}/events")
            assert ev_res.status_code == 200
            items = ev_res.json()["items"]
            ev_types = {e["event_type"] for e in items}
            nodes = {e["node_name"] for e in items}

            assert "GRAPH_STARTED" in ev_types
            assert "NODE_STARTED" in ev_types
            assert "NODE_COMPLETED" in ev_types
            assert "ROUTE_SELECTED" in ev_types
            assert "DECISION_MADE" in ev_types
            assert "ANSWER_EVALUATED" in ev_types
            assert "MEMORY_CHECKED" in ev_types
            assert "TOOL_CALL_COMPLETED" in ev_types
            assert "INTERVIEW_COMPLETED" in ev_types

            # Parallel evaluation nodes share the same trace_id
            eval_events = [e for e in items if e["node_name"] in ("evaluate_technical", "evaluate_communication")]
            assert len({e["trace_id"] for e in eval_events}) == 1
            assert "score_optimizer" in nodes

            # Trace lookup endpoint works
            sample_trace_id = items[-1]["trace_id"]
            tr_res = client.get(f"/api/v1/agent-activity/sessions/{sid}/traces/{sample_trace_id}")
            assert tr_res.status_code == 200
            assert tr_res.json()["total"] >= 1

            # Metrics endpoint works
            m_res = client.get(f"/api/v1/agent-activity/sessions/{sid}/metrics")
            assert m_res.status_code == 200
            m = m_res.json()
            assert m["executed_nodes"] >= 5
            assert m["overall_status"] == "completed"


def test_tool_call_success_and_failure_events(db_session: Session):
    sess = InterviewSession(
        candidate_name="Tool Tester",
        job_role="Data Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="in_progress",
    )
    db_session.add(sess)
    db_session.commit()

    registry = AgentToolRegistry()
    with patch("app.services.agent_activity_service.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", return_value=None):
            with activity_trace_scope(session_id=sess.id) as ctx:
                ok_res = registry.execute(
                    ToolCallRequest(
                        tool_name="calculate_interview_statistics",
                        arguments={
                            "technical_scores": [8.0, 8.5],
                            "communication_scores": [7.5, 8.0],
                            "total_planned_questions": 2,
                            "skipped_count": 0,
                        },
                        reason="Compute turn stats",
                    )
                )
                assert ok_res.success is True

                bad_res = registry.execute(
                    ToolCallRequest(tool_name="nonexistent_tool", arguments={}, reason="Test failure")
                )
                assert bad_res.success is False

            events = AgentActivityService(db_session).get_trace_events(sess.id, ctx["trace_id"])
            types = [e.event_type for e in events]
            assert "TOOL_CALL_STARTED" in types
            assert "TOOL_CALL_COMPLETED" in types
            assert "TOOL_CALL_FAILED" in types


def test_activity_ownership_and_resilience_on_emit_failure(client: TestClient, db_session: Session):
    api_keys = json.dumps({
        "key-alice": {"actor": "uid-alice", "role": "candidate"},
        "key-bob": {"actor": "uid-bob", "role": "candidate"},
    })
    sess = InterviewSession(
        candidate_name="Alice",
        job_role="Data Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="in_progress",
        interview_plan={"_identity": {"actor_id": "uid-alice", "authenticated": True}},
    )
    db_session.add(sess)
    db_session.commit()

    with patch.object(settings, "AUTH_REQUIRED", True), patch.object(settings, "API_KEYS_JSON", api_keys):
        assert client.get(
            f"/api/v1/agent-activity/sessions/{sess.id}/events",
            headers={"X-API-Key": "key-alice"},
        ).status_code == 200
        assert client.get(
            f"/api/v1/agent-activity/sessions/{sess.id}/events",
            headers={"X-API-Key": "key-bob"},
        ).status_code == 403
        assert client.get(
            f"/api/v1/agent-activity/sessions/{sess.id}/metrics",
            headers={"X-API-Key": "key-bob"},
        ).status_code == 403
        assert client.get(
            f"/api/v1/agent-activity/sessions/{sess.id}/stream",
            headers={"X-API-Key": "key-bob"},
        ).status_code == 403

    # Tracing DB failure never raises
    with patch("app.services.agent_activity_service.SessionLocal", side_effect=RuntimeError("DB down")):
        res = AgentActivityService.emit(
            session_id=sess.id,
            agent_name="TestAgent",
            node_name="test_node",
            event_type=AgentActivityEventType.NODE_COMPLETED,
            action_name="Safe emit under DB failure",
        )
        assert res is not None
