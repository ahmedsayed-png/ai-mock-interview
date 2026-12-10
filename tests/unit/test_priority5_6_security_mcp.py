from unittest.mock import MagicMock, patch
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.orchestrator import InterviewOrchestrator
from app.agents.tool_executor import AgentToolRegistry, ToolCallRequest
from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import (
    AdaptiveAction,
    AdaptiveDecision,
    CommunicationEvaluation,
    DifficultyDirection,
    FinalReportStructured,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.core.config import settings
from app.core.security import ActorContext, Role
from app.database.connection import Base
from app.database.models.governance import AuditLog
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.services.candidate_memory_service import (
    CandidateMemoryService,
    build_candidate_key,
    resolve_trusted_candidate_identity,
)


def _make_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


# =============================================================================
# PART A — Priority 5: Candidate Identity & Memory Security Tests
# =============================================================================

def test_same_name_candidates_with_different_authenticated_ids_remain_isolated():
    db = _make_db()
    s1 = InterviewSession(
        id="same-name-1",
        candidate_name="Alex Smith",
        candidate_email="alex@example.com",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="completed",
        interview_plan={"_identity": {"actor_id": "uid-alex-1", "authenticated": True}},
    )
    s2 = InterviewSession(
        id="same-name-2",
        candidate_name="Alex Smith",
        candidate_email="alex@example.com",  # Even if email matches, uid differs!
        job_role="Data Engineer",
        experience_level="senior",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="completed",
        interview_plan={"_identity": {"actor_id": "uid-alex-2", "authenticated": True}},
    )
    db.add_all([s1, s2])
    db.add_all([
        InterviewQuestion(
            id="q-a1", session_id="same-name-1", question_index=0,
            question_text="Alex1 Python question", skill="Python",
            difficulty="medium", question_type="technical",
            expected_answer_elements=["GIL"], evaluation_criteria=["Accuracy"],
        ),
        InterviewQuestion(
            id="q-a2", session_id="same-name-2", question_index=0,
            question_text="Alex2 Spark question", skill="Spark",
            difficulty="hard", question_type="technical",
            expected_answer_elements=["DAG"], evaluation_criteria=["Accuracy"],
        ),
    ])
    db.add_all([
        InterviewAnswer(session_id="same-name-1", question_id="q-a1", candidate_answer="...", technical_score=9.0, communication_score=8.0, average_score=8.5),
        InterviewAnswer(session_id="same-name-2", question_id="q-a2", candidate_answer="...", technical_score=4.0, communication_score=6.0, average_score=5.0),
    ])
    db.commit()

    svc = CandidateMemoryService(db)
    svc.update_memory_after_session(s1, [{"skill": "Python", "technical_score": 9.0}])
    svc.update_memory_after_session(s2, [{"skill": "Spark", "technical_score": 4.0}])

    mem1 = svc.retrieve_memory(verified_user_id="uid-alex-1")
    mem2 = svc.retrieve_memory(verified_user_id="uid-alex-2")

    assert mem1.cross_session_enabled is True
    assert mem1.demonstrated_competencies == ["Python"]
    assert "Spark" not in mem1.repeated_weaknesses
    assert "Alex2 Spark question" not in mem1.previously_asked_questions

    assert mem2.cross_session_enabled is True
    assert mem2.repeated_weaknesses == ["Spark"]
    assert "Python" not in mem2.demonstrated_competencies
    assert "Alex1 Python question" not in mem2.previously_asked_questions


def test_unauthenticated_and_unverified_email_disable_cross_session_memory():
    db = _make_db()
    # Authenticated session for Alice
    s_auth = InterviewSession(
        id="auth-alice",
        candidate_name="Alice",
        candidate_email="alice@example.com",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="completed",
        interview_plan={"_identity": {"actor_id": "uid-alice", "authenticated": True}},
    )
    # Unauthenticated session attempting to spoof Alice's name & email
    s_spoof = InterviewSession(
        id="spoof-alice",
        candidate_name="Alice",
        candidate_email="alice@example.com",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="in_progress",
        interview_plan={},
    )
    db.add_all([s_auth, s_spoof])
    db.commit()

    svc = CandidateMemoryService(db)
    svc.update_memory_after_session(s_auth, [{"skill": "Python", "technical_score": 9.0}])

    # Unauthenticated actor / spoofed session cannot read or write cross-session memory
    anon_actor = ActorContext(actor="anonymous", role=Role.CANDIDATE, authenticated=False)
    mem_anon = svc.retrieve_memory(candidate_name="Alice", candidate_email="alice@example.com", actor=anon_actor, session=s_spoof)
    assert mem_anon.cross_session_enabled is False
    assert mem_anon.prior_sessions_count == 0
    assert mem_anon.inferred_conclusions == []

    written = svc.update_memory_after_session(s_spoof, [{"skill": "Go", "technical_score": 3.0}], actor=anon_actor)
    assert written == []
    assert build_candidate_key(None) is None
    assert build_candidate_key("anonymous") is None


def test_authenticated_identity_precedence_and_legacy_record_isolation():
    db = _make_db()
    # Legacy ambiguous AuditLog entries keyed by name: or email: must NEVER be exposed
    db.add_all([
        AuditLog(
            id="leg-1", event_type="cognitive_memory", actor="legacy",
            resource_type="candidate", resource_id="name:alice",
            action="update_memory", status="success",
            details={"inferred_conclusions": [{"statement": "Legacy name conclusion", "evidence_type": "legacy", "evidence_count": 1, "confidence": 0.5}]},
        ),
        AuditLog(
            id="leg-2", event_type="cognitive_memory", actor="legacy",
            resource_type="candidate", resource_id="email:alice@example.com",
            action="update_memory", status="success",
            details={"inferred_conclusions": [{"statement": "Legacy email conclusion", "evidence_type": "legacy", "evidence_count": 1, "confidence": 0.5}]},
        ),
    ])
    db.commit()

    auth_actor = ActorContext(actor="uid-alice-verified", role=Role.CANDIDATE, authenticated=True)
    ident = resolve_trusted_candidate_identity(actor=auth_actor)
    assert ident.canonical_key == "uid:uid-alice-verified"
    assert ident.cross_session_enabled is True

    # Explicit verified_user_id takes precedence over actor
    ident_prec = resolve_trusted_candidate_identity(actor=auth_actor, verified_user_id="uid-override")
    assert ident_prec.canonical_key == "uid:uid-override"

    mem = CandidateMemoryService(db).retrieve_memory(candidate_name="Alice", candidate_email="alice@example.com", actor=auth_actor)
    assert mem.inferred_conclusions == []


# =============================================================================
# PART B — Priority 6: MCP Tool Validation, Security & Failure Recovery
# =============================================================================

def test_mcp_backed_tools_validate_identifiers_and_recover_from_mcp_failure():
    registry = AgentToolRegistry()

    # Invalid/injection job_opening_id is rejected safely
    bad_res = registry.execute(
        ToolCallRequest(
            tool_name="lookup_job_opening_requirements",
            arguments={"job_opening_id": "JOB-1; DROP TABLE users;"},
        )
    )
    assert bad_res.success is False

    # Valid job_opening_id recovers gracefully when MCPClient fails
    with (
        patch.object(settings, "MCP_ENABLED", True),
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.mcp.client.MCPClient.call_tool", side_effect=RuntimeError("MCP unreachable")),
    ):
        res = registry.execute(
            ToolCallRequest(
                tool_name="lookup_job_opening_requirements",
                arguments={"job_opening_id": "JOB-OPEN-001", "fallback_skills": ["Python", "SQL"]},
            )
        )
        assert res.success is True
        assert res.output["source"] == "interview_plan"
        assert res.output["skills"] == ["Python", "SQL"]


# =============================================================================
# PART C — Cross-Priority Integration (Memory + LangGraph + MCP Tool + Isolation)
# =============================================================================

def test_cross_priority_memory_and_mcp_tool_integration():
    db = _make_db()
    checkpointer = MemorySaver()
    repo = InterviewRepository(db)
    orch = InterviewOrchestrator(repository=repo, checkpointer=checkpointer)

    plan_template = {
        "competencies": [{"name": "Backend", "description": "Python & SQL", "target_skills": ["Python", "SQL"]}],
        "target_skills": ["Python", "SQL"],
        "questions": [
            {
                "question_id": "cp-q0", "question_index": 0,
                "question_text": "Explain Python generators.", "skill": "Python",
                "difficulty": "medium", "question_type": "technical",
                "expected_answer_elements": ["yield"], "evaluation_criteria": ["Accuracy"],
            },
            {
                "question_id": "cp-q1", "question_index": 1,
                "question_text": "Explain SQL indexing.", "skill": "SQL",
                "difficulty": "medium", "question_type": "technical",
                "expected_answer_elements": ["B-tree"], "evaluation_criteria": ["Accuracy"],
            },
        ],
        "summary": "Cross-priority plan",
        "_identity": {"actor_id": "uid-trusted-1", "authenticated": True},
    }

    # 1. Start Session 1 with trusted candidate identity
    s1 = InterviewSession(
        id="cp-sess-1", candidate_name="Trusted User", candidate_email="t@example.com",
        job_role="Backend Engineer", experience_level="mid", interview_type="technical",
        language="English", number_of_questions=2, interview_status="planned",
        interview_plan=dict(plan_template),
    )
    db.add(s1)
    for q in plan_template["questions"]:
        db.add(InterviewQuestion(
            id=f"s1-{q['question_id']}", session_id="cp-sess-1", question_index=q["question_index"],
            question_text=q["question_text"], skill=q["skill"], difficulty=q["difficulty"],
            question_type=q["question_type"], expected_answer_elements=q["expected_answer_elements"],
            evaluation_criteria=q["evaluation_criteria"],
        ))
    db.commit()

    start1 = orch.start_interview("cp-sess-1")
    assert start1["current_question_index"] == 0

    # 2-5. Answer Q0 -> Adaptive agent invokes MCP-backed lookup_role_competency_skills -> advances to Q1
    dec_with_mcp = AdaptiveDecision(
        action=AdaptiveAction.NEXT_EXISTING_QUESTION,
        difficulty_direction=DifficultyDirection.MAINTAIN,
        target_difficulty="medium",
        target_competency="SQL",
        target_question_index=1,
        reasoning="Check role skills via MCP tool before selecting SQL.",
        requested_tool="lookup_role_competency_skills",
        requested_tool_args={"job_role": "Backend Engineer", "plan_skills": ["Python", "SQL"]},
    )
    dec_complete = AdaptiveDecision(
        action=AdaptiveAction.COMPLETE_INTERVIEW,
        difficulty_direction=DifficultyDirection.MAINTAIN,
        target_difficulty="medium",
        reasoning="All questions done.",
    )
    final_rep = FinalReportStructured(
        summary="Done", overall_score=8.5, technical_score=8.5, communication_score=8.5,
        problem_solving_assessment="Strong", strengths=["Python"], weaknesses=[],
        recommendations=[], learning_plan={}, suggested_revision_topics=[], final_feedback="Great!",
    )

    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value.invoke.side_effect = [dec_with_mcp, dec_with_mcp, dec_complete]

    with (
        patch.object(settings, "MCP_ENABLED", True),
        patch.object(settings, "ERPNEXT_ENABLED", True),
        patch("app.mcp.client.MCPClient.call_tool", return_value={"designation": "Backend Engineer", "skills": ["Python", "SQL", "Docker"]}),
        patch("app.graph.nodes.execution.IntentClassifier.classify_intent", return_value=IntentClassificationResult(intent=CandidateIntent.ANSWER, confidence=0.99, reasoning="Answer")),
        patch("app.graph.nodes.evaluation.TechnicalEvaluator.evaluate", return_value=TechnicalEvaluation(score=8.5, strengths=["Good"], weaknesses=[], missing_concepts=[], technical_feedback="Good")),
        patch("app.graph.nodes.evaluation.CommunicationEvaluator.evaluate", return_value=CommunicationEvaluation(score=8.5, clarity_notes="Clear", strengths=["Clear"], weaknesses=[], problem_solving_observations="Ok")),
        patch("app.agents.evaluators.adaptive.AdaptiveInterviewer._get_llm", return_value=mock_llm),
        patch("app.graph.nodes.execution.ReportGenerator.generate_report", return_value=final_rep),
    ):
        r1 = orch.process_message("cp-sess-1", "Generators yield lazily.")
        assert r1.current_question_index == 1

        # 6-7. Complete Session 1 & persist updated cognitive memory
        r2 = orch.process_message("cp-sess-1", "B-tree indexes speed up lookups.")
        assert r2.is_completed is True

    # Verify tool result was captured in checkpoint
    snap = orch.graph.get_state({"configurable": {"thread_id": "cp-sess-1"}})
    mcp_tool_res = [t for t in snap.values.get("tool_results", []) if t.get("tool_name") == "lookup_role_competency_skills"]
    assert len(mcp_tool_res) == 1
    assert "Docker" in mcp_tool_res[0]["output"]["skills"]

    # 8. Start Session 2 for the same authenticated candidate -> retrieves Session 1's memory
    s2 = InterviewSession(
        id="cp-sess-2", candidate_name="Trusted User", candidate_email="t@example.com",
        job_role="Backend Engineer", experience_level="mid", interview_type="technical",
        language="English", number_of_questions=2, interview_status="planned",
        interview_plan=dict(plan_template),
    )
    db.add(s2)
    db.commit()
    orch.start_interview("cp-sess-2")
    snap2 = orch.graph.get_state({"configurable": {"thread_id": "cp-sess-2"}})
    mem2 = snap2.values.get("candidate_memory") or {}
    assert mem2.get("cross_session_enabled") is True
    assert mem2.get("prior_sessions_count") == 1
    assert "Python" in mem2.get("demonstrated_competencies", [])

    # 9. Start Session 3 for a different authenticated candidate -> strict isolation
    plan_other = dict(plan_template)
    plan_other["_identity"] = {"actor_id": "uid-other-2", "authenticated": True}
    s3 = InterviewSession(
        id="cp-sess-3", candidate_name="Trusted User", candidate_email="t@example.com",
        job_role="Backend Engineer", experience_level="mid", interview_type="technical",
        language="English", number_of_questions=2, interview_status="planned",
        interview_plan=plan_other,
    )
    db.add(s3)
    db.commit()
    orch.start_interview("cp-sess-3")
    snap3 = orch.graph.get_state({"configurable": {"thread_id": "cp-sess-3"}})
    mem3 = snap3.values.get("candidate_memory") or {}
    assert mem3.get("prior_sessions_count") == 0
    assert mem3.get("demonstrated_competencies") == []
