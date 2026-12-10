from unittest.mock import MagicMock, patch
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.evaluators.adaptive import AdaptiveInterviewer
from app.agents.tool_executor import AgentToolRegistry, ToolCallRequest
from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import (
    AdaptiveAction,
    AdaptiveDecision,
    CommunicationEvaluation,
    DifficultyDirection,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.core.resilience import (
    CircuitBreaker,
    QuotaExhaustedError,
    RetryPolicy,
    resilient_llm_invoke,
)
from app.database.connection import Base
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.graph.builder import build_interview_graph
from app.graph.nodes.execution import execute_tool_node
from app.graph.state import InterviewState
from app.services.candidate_memory_service import CandidateMemoryService


def _make_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def test_tool_registry_validates_args_and_handles_failures_safely():
    registry = AgentToolRegistry()

    # Invalid arguments -> structured failure, no crash
    bad_req = ToolCallRequest(
        tool_name="calculate_interview_statistics",
        arguments={"technical_scores": [8.0], "total_planned_questions": 0},  # total_planned_questions must be >= 1
    )
    bad_res = registry.execute(bad_req)
    assert bad_res.success is False
    assert "Invalid tool arguments" in (bad_res.error or "")

    # Unknown tool -> structured failure
    unknown_res = registry.execute(ToolCallRequest(tool_name="nonexistent_tool", arguments={}))
    assert unknown_res.success is False
    assert "Unknown tool" in (unknown_res.error or "")

    # Valid tool -> succeeds and deduplicates on identical call
    good_req = ToolCallRequest(
        tool_name="calculate_interview_statistics",
        arguments={
            "technical_scores": [8.0, 9.0],
            "communication_scores": [7.5, 8.5],
            "total_planned_questions": 4,
            "skipped_count": 0,
        },
    )
    res1 = registry.execute(good_req)
    assert res1.success is True
    assert res1.output["average_technical_score"] == 8.5

    res2 = registry.execute(good_req, prior_results=[res1.model_dump()])
    assert res2.success is True
    assert res2.cached is True


def test_execute_tool_node_handles_malformed_pending_call_and_records_trace():
    state: InterviewState = {
        "pending_tool_call": {"arguments": {}},  # missing required tool_name
        "tool_results": [],
        "tool_calls_this_turn": 0,
        "execution_trace": [],
    }
    out = execute_tool_node(state)
    assert out["pending_tool_call"] is None
    assert out["tool_calls_this_turn"] == 1
    assert out["tool_results"][0]["success"] is False
    assert out["execution_trace"][0]["event_type"] == "tool_call"
    assert out["execution_trace"][0]["status"] == "error"


def test_langgraph_tool_calling_loop_and_checkpoint_preservation():
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "p3-tool-loop"}}

    plan = {
        "competencies": [{"name": "Backend", "description": "Python", "target_skills": ["Python", "SQL"]}],
        "target_skills": ["Python", "SQL"],
        "questions": [
            {
                "question_id": "q0",
                "question_index": 0,
                "question_text": "Explain Python decorators.",
                "skill": "Python",
                "difficulty": "medium",
                "question_type": "technical",
                "expected_answer_elements": ["closures"],
                "evaluation_criteria": ["Accuracy"],
            },
            {
                "question_id": "q1",
                "question_index": 1,
                "question_text": "Explain SQL joins.",
                "skill": "SQL",
                "difficulty": "medium",
                "question_type": "technical",
                "expected_answer_elements": ["inner", "left"],
                "evaluation_criteria": ["Accuracy"],
            },
        ],
        "summary": "Plan",
    }

    graph.invoke(
        {
            "session_id": "p3-tool-loop",
            "candidate_name": "Eve",
            "job_role": "Backend Engineer",
            "experience_level": "mid",
            "interview_type": "technical",
            "language": "English",
            "number_of_questions": 2,
            "interview_plan": plan,
            "question_results": [
                {"question_index": 99, "skill": "Basics", "technical_score": 8.0, "average_score": 8.0}
            ],
        },
        config=config,
    )

    decision_with_tool = AdaptiveDecision(
        action=AdaptiveAction.NEXT_EXISTING_QUESTION,
        difficulty_direction=DifficultyDirection.MAINTAIN,
        target_difficulty="medium",
        target_competency="SQL",
        target_question_index=1,
        reasoning="Select SQL question after verifying statistics.",
        requested_tool="calculate_interview_statistics",
        requested_tool_args={
            "technical_scores": [8.0, 8.5],
            "communication_scores": [8.0, 8.0],
            "total_planned_questions": 2,
            "skipped_count": 0,
        },
    )

    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = decision_with_tool
    mock_llm.with_structured_output.return_value = mock_structured

    with (
        patch("app.graph.nodes.execution.IntentClassifier") as mock_intent,
        patch("app.graph.nodes.evaluation.TechnicalEvaluator") as mock_tech,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator") as mock_comm,
        patch("app.agents.evaluators.adaptive.AdaptiveInterviewer._get_llm", return_value=mock_llm),
    ):
        mock_intent.return_value.classify_intent.return_value = IntentClassificationResult(
            intent=CandidateIntent.ANSWER, confidence=0.99, reasoning="Answer"
        )
        mock_tech.return_value.evaluate.return_value = TechnicalEvaluation(
            score=8.5, strengths=["Good"], weaknesses=[], missing_concepts=[], technical_feedback="Good"
        )
        mock_comm.return_value.evaluate.return_value = CommunicationEvaluation(
            score=8.0, clarity_notes="Clear", strengths=["Clear"], weaknesses=[], problem_solving_observations="Ok"
        )

        out = graph.invoke({"candidate_answer": "Decorators wrap functions using closures."}, config=config)

    assert out["current_question_index"] == 1
    assert out["pending_tool_call"] is None
    assert len(out["tool_results"]) >= 1
    assert out["tool_results"][0]["tool_name"] == "calculate_interview_statistics"
    assert out["tool_results"][0]["success"] is True
    assert any(ev["event_type"] == "tool_call" for ev in out["execution_trace"])
    assert any(ev["event_type"] == "adaptive_decision" for ev in out["execution_trace"])

    # Verify checkpoint preserves tool_results and execution_trace
    snap = graph.get_state(config)
    assert len(snap.values.get("tool_results", [])) >= 1
    assert len(snap.values.get("execution_trace", [])) >= 2


def test_cognitive_memory_retrieval_update_and_candidate_isolation():
    db = _make_db()

    # Candidate A session + report + questions + answers
    sess_a = InterviewSession(
        id="sess-a1",
        candidate_name="Alice",
        candidate_email="alice@example.com",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=2,
        interview_status="completed",
        interview_plan={"_identity": {"actor_id": "alice-uid", "authenticated": True}},
    )
    sess_b = InterviewSession(
        id="sess-b1",
        candidate_name="Bob",
        candidate_email="bob@example.com",
        job_role="Frontend Engineer",
        experience_level="junior",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="completed",
        interview_plan={"_identity": {"actor_id": "bob-uid", "authenticated": True}},
    )
    db.add_all([sess_a, sess_b])
    db.add_all([
        InterviewQuestion(
            id="qa0", session_id="sess-a1", question_index=0,
            question_text="Explain Python async/await.", skill="Python",
            difficulty="medium", question_type="technical",
            expected_answer_elements=["event loop"], evaluation_criteria=["Accuracy"],
        ),
        InterviewQuestion(
            id="qa1", session_id="sess-a1", question_index=1,
            question_text="Explain PostgreSQL MVCC.", skill="PostgreSQL",
            difficulty="medium", question_type="technical",
            expected_answer_elements=["snapshots"], evaluation_criteria=["Accuracy"],
        ),
        InterviewQuestion(
            id="qb0", session_id="sess-b1", question_index=0,
            question_text="Explain React hooks.", skill="React",
            difficulty="easy", question_type="technical",
            expected_answer_elements=["useState"], evaluation_criteria=["Accuracy"],
        ),
    ])
    db.add_all([
        InterviewAnswer(session_id="sess-a1", question_id="qa0", candidate_answer="...", technical_score=8.5, communication_score=8.0, average_score=8.25),
        InterviewAnswer(session_id="sess-a1", question_id="qa1", candidate_answer="...", technical_score=4.0, communication_score=6.0, average_score=5.0),
        InterviewAnswer(session_id="sess-b1", question_id="qb0", candidate_answer="...", technical_score=9.0, communication_score=9.0, average_score=9.0),
    ])
    db.add(EvaluationReport(session_id="sess-a1", overall_score=6.6, technical_score=6.25, communication_score=7.0, strengths=["Python"], weaknesses=["PostgreSQL"], recommendations=[], full_report="..."))
    db.commit()

    svc = CandidateMemoryService(db)
    conclusions = svc.update_memory_after_session(
        sess_a,
        [
            {"skill": "Python", "technical_score": 8.5},
            {"skill": "PostgreSQL", "technical_score": 4.0},
        ],
    )
    assert len(conclusions) == 2

    # Deduplication: calling update again with same conclusions stores nothing redundant
    dup_conclusions = svc.update_memory_after_session(
        sess_a,
        [
            {"skill": "Python", "technical_score": 8.5},
            {"skill": "PostgreSQL", "technical_score": 4.0},
        ],
    )
    assert dup_conclusions == []

    mem_a = svc.retrieve_memory("Alice", "alice@example.com", verified_user_id="alice-uid")
    assert mem_a.prior_sessions_count == 1
    assert "Python" in mem_a.demonstrated_competencies
    assert "PostgreSQL" in mem_a.repeated_weaknesses
    assert "Explain Python async/await." in mem_a.previously_asked_questions
    assert len(mem_a.inferred_conclusions) == 2

    # Candidate B is strictly isolated from Alice's memory
    mem_b = svc.retrieve_memory("Bob", "bob@example.com", verified_user_id="bob-uid")
    assert "React" in mem_b.demonstrated_competencies
    assert "PostgreSQL" not in mem_b.repeated_weaknesses
    assert "Explain Python async/await." not in mem_b.previously_asked_questions
    assert mem_b.inferred_conclusions == []

    # Missing DB handled gracefully
    empty_mem = CandidateMemoryService(None).retrieve_memory("Ghost", "ghost@example.com", verified_user_id="ghost-uid")
    assert empty_mem.prior_sessions_count == 0


def test_memory_aware_adaptive_question_selection():
    state: InterviewState = {
        "job_role": "Backend Engineer",
        "experience_level": "mid",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 3,
        "interview_plan": {
            "competencies": [],
            "target_skills": ["Python", "PostgreSQL"],
            "questions": [
                {"question_id": "q0", "question_index": 0, "question_text": "Current Q0", "skill": "Python", "difficulty": "medium"},
                {"question_id": "q1", "question_index": 1, "question_text": "Explain Python async/await.", "skill": "Python", "difficulty": "medium"},
                {"question_id": "q2", "question_index": 2, "question_text": "Explain B-Tree indexes.", "skill": "PostgreSQL", "difficulty": "medium"},
            ],
        },
        "current_question_index": 0,
        "current_question": {"question_id": "q0", "question_index": 0, "question_text": "Current Q0", "skill": "Python", "difficulty": "medium"},
        "average_score": 7.0,
        "technical_evaluation": {"score": 7.0},
        "communication_evaluation": {"score": 7.0},
        "completed_questions": [],
        "skipped_questions": [],
        "candidate_memory": {
            "prior_sessions_count": 1,
            "demonstrated_competencies": ["Python"],
            "repeated_weaknesses": ["PostgreSQL"],
            "previously_asked_questions": ["Explain Python async/await."],
        },
    }

    interviewer = AdaptiveInterviewer(llm=None)
    trajectory = interviewer.analyze_trajectory(state)

    # Prior session's question is excluded from unused_planned_questions
    unused_texts = [q["question_text"] for q in trajectory["unused_planned_questions"]]
    assert "Explain Python async/await." not in unused_texts
    assert "Explain B-Tree indexes." in unused_texts
    assert "PostgreSQL" in trajectory["repeated_weaknesses"]


def test_resilience_fail_fast_on_quota_and_retry_on_transient_errors():
    calls = {"quota": 0, "transient": 0}

    def quota_fn():
        calls["quota"] += 1
        raise RuntimeError("429 ResourceExhausted: Individual quota reached")

    breaker = CircuitBreaker("test_quota", failure_threshold=5, recovery_timeout=10.0)
    try:
        resilient_llm_invoke(
            quota_fn,
            agent_name="test_quota",
            timeout_seconds=5.0,
            retry_policy=RetryPolicy(max_attempts=3, base_delay=0.01),
            circuit_breaker=breaker,
        )
        assert False, "Expected QuotaExhaustedError"
    except QuotaExhaustedError:
        pass
    # Crucial: quota errors MUST NOT be retried
    assert calls["quota"] == 1

    # Transient errors ARE retried with backoff
    def transient_fn():
        calls["transient"] += 1
        if calls["transient"] < 2:
            raise ConnectionError("Temporary 503")
        return "ok"

    breaker2 = CircuitBreaker("test_transient", failure_threshold=5, recovery_timeout=10.0)
    res, meta = resilient_llm_invoke(
        transient_fn,
        agent_name="test_transient",
        timeout_seconds=5.0,
        retry_policy=RetryPolicy(max_attempts=3, base_delay=0.01),
        circuit_breaker=breaker2,
    )
    assert res == "ok"
    assert meta["attempts"] == 2
    assert meta["status"] == "success"
