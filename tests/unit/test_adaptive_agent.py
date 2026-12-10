from unittest.mock import MagicMock, patch
from langgraph.checkpoint.memory import MemorySaver

from app.agents.evaluators.adaptive import AdaptiveInterviewer, step_difficulty
from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import (
    AdaptiveAction,
    AdaptiveDecision,
    AdaptiveQuestionPayload,
    CommunicationEvaluation,
    DifficultyDirection,
    FinalReportStructured,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.core.config import settings
from app.graph.builder import build_interview_graph
from app.graph.nodes.execution import decide_next_step_node, proceed_next_question_node
from app.graph.routing.routing import route_by_adaptive_decision, route_by_optimizer_decision
from app.graph.state import InterviewState


def _sample_plan(num_questions: int = 4):
    questions = [
        {
            "question_id": f"q{i+1}",
            "question_index": i,
            "question_text": f"Planned question {i+1} about {skill}",
            "skill": skill,
            "difficulty": diff,
            "question_type": "technical",
            "expected_answer_elements": [f"{skill} fundamentals"],
            "evaluation_criteria": ["Accuracy", "Depth"],
        }
        for i, (skill, diff) in enumerate(
            [
                ("Python", "medium"),
                ("Databases", "medium"),
                ("System Design", "medium"),
                ("Testing", "hard"),
            ][:num_questions]
        )
    ]
    return {
        "competencies": [
            {"name": "Backend Engineering", "description": "Core backend skills", "target_skills": ["Python", "Databases"]},
            {"name": "Architecture", "description": "Scalable design", "target_skills": ["System Design"]},
        ],
        "target_skills": [q["skill"] for q in questions],
        "questions": questions,
        "summary": "Balanced backend interview plan.",
    }


def _make_mock_llm(return_value):
    mock_llm = MagicMock()
    structured = MagicMock()
    structured.invoke.return_value = return_value
    mock_llm.with_structured_output.return_value = structured
    return mock_llm


def test_consistently_strong_performance_increases_difficulty():
    state: InterviewState = {
        "job_role": "Python Backend Engineer",
        "experience_level": "mid",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 1,
        "current_question": _sample_plan(4)["questions"][1],
        "current_difficulty": "medium",
        "technical_evaluation": {"score": 8.8, "strengths": ["Indexes"], "weaknesses": [], "missing_concepts": []},
        "communication_evaluation": {"score": 8.5, "strengths": ["Clear"], "weaknesses": []},
        "average_score": 8.65,
        "completed_questions": [0],
        "skipped_questions": [],
        "question_results": [
            {"question_index": 0, "skill": "Python", "difficulty": "medium", "technical_score": 8.5, "average_score": 8.3}
        ],
        "asked_question_texts": ["Planned question 1 about Python"],
        "agent_iterations": 1,
    }

    interviewer = AdaptiveInterviewer(llm=None)
    # Force deterministic fallback by removing API key in test context
    with patch.object(settings, "GEMINI_API_KEY", None):
        decision, _ = interviewer.decide_next_step(state)

    assert decision.action == AdaptiveAction.INCREASE_DIFFICULTY
    assert decision.difficulty_direction == DifficultyDirection.INCREASE
    assert decision.target_difficulty == "hard"


def test_consistently_weak_performance_decreases_difficulty():
    state: InterviewState = {
        "job_role": "Python Backend Engineer",
        "experience_level": "mid",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 1,
        "current_question": _sample_plan(4)["questions"][1],
        "current_difficulty": "medium",
        "technical_evaluation": {"score": 4.0, "strengths": [], "weaknesses": ["No transaction handling"], "missing_concepts": ["ACID"]},
        "communication_evaluation": {"score": 5.0, "strengths": [], "weaknesses": []},
        "average_score": 4.5,
        "completed_questions": [0],
        "skipped_questions": [],
        "question_results": [
            {"question_index": 0, "skill": "Python", "difficulty": "medium", "technical_score": 4.2, "average_score": 4.5}
        ],
        "asked_question_texts": ["Planned question 1 about Python"],
        "agent_iterations": 1,
    }

    interviewer = AdaptiveInterviewer(llm=None)
    with patch.object(settings, "GEMINI_API_KEY", None):
        decision, _ = interviewer.decide_next_step(state)

    assert decision.action == AdaptiveAction.DECREASE_DIFFICULTY
    assert decision.difficulty_direction == DifficultyDirection.DECREASE
    assert decision.target_difficulty == "easy"


def test_mixed_performance_does_not_overreact_to_single_high_score():
    # Previous turn was weak (4.0), current turn is high (8.0) -> mean=6.0, improving, stays medium
    state: InterviewState = {
        "job_role": "Python Backend Engineer",
        "experience_level": "mid",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 1,
        "current_question": _sample_plan(4)["questions"][1],
        "current_difficulty": "medium",
        "technical_evaluation": {"score": 8.0, "strengths": ["Good"], "weaknesses": [], "missing_concepts": []},
        "communication_evaluation": {"score": 7.5, "strengths": ["Clear"], "weaknesses": []},
        "average_score": 7.75,
        "completed_questions": [0],
        "skipped_questions": [],
        "question_results": [
            {"question_index": 0, "skill": "Python", "difficulty": "medium", "technical_score": 4.0, "average_score": 4.5}
        ],
        "asked_question_texts": ["Planned question 1 about Python"],
        "agent_iterations": 1,
    }

    interviewer = AdaptiveInterviewer(llm=None)
    with patch.object(settings, "GEMINI_API_KEY", None):
        decision, _ = interviewer.decide_next_step(state)

    assert decision.action == AdaptiveAction.NEXT_EXISTING_QUESTION
    assert decision.difficulty_direction == DifficultyDirection.MAINTAIN
    assert decision.target_difficulty == "medium"


def test_repeated_competency_weakness_triggers_revisit_weak_topic():
    state: InterviewState = {
        "job_role": "Python Backend Engineer",
        "experience_level": "mid",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 2,
        "current_question": {"question_id": "q3", "question_index": 2, "question_text": "Q3", "skill": "Databases", "difficulty": "medium"},
        "current_difficulty": "medium",
        "technical_evaluation": {"score": 5.8, "strengths": [], "weaknesses": ["Normalization"], "missing_concepts": []},
        "communication_evaluation": {"score": 7.0, "strengths": [], "weaknesses": []},
        "average_score": 6.4,
        "completed_questions": [0, 1],
        "skipped_questions": [],
        "question_results": [
            {"question_index": 0, "skill": "Databases", "difficulty": "medium", "technical_score": 5.5, "average_score": 6.0},
            {"question_index": 1, "skill": "Python", "difficulty": "medium", "technical_score": 7.8, "average_score": 7.9},
        ],
        "asked_question_texts": ["Planned question 1 about Python", "Q3"],
        "agent_iterations": 2,
    }

    interviewer = AdaptiveInterviewer(llm=None)
    with patch.object(settings, "GEMINI_API_KEY", None):
        decision, _ = interviewer.decide_next_step(state)

    assert decision.action == AdaptiveAction.REVISIT_WEAK_TOPIC
    assert decision.target_competency == "Databases"


def test_duplicate_question_prevention_rejects_repeated_llm_question():
    already_asked = "Explain how database indexing improves query performance."
    duplicate_llm = _make_mock_llm(
        AdaptiveQuestionPayload(
            question_text=already_asked,
            skill="Databases",
            difficulty="medium",
            question_type="technical",
            expected_answer_elements=["B-tree"],
            evaluation_criteria=["Accuracy"],
        )
    )
    interviewer = AdaptiveInterviewer(llm=duplicate_llm)
    decision = AdaptiveDecision(
        action=AdaptiveAction.GENERATE_ADAPTIVE_QUESTION,
        difficulty_direction=DifficultyDirection.MAINTAIN,
        target_difficulty="medium",
        target_competency="Databases",
        reasoning="Probe indexing",
    )
    generated = interviewer.generate_adaptive_question(
        state={"job_role": "Backend Engineer", "experience_level": "mid", "interview_type": "technical", "language": "English"},
        decision=decision,
        slot_index=2,
        existing_question_id="q3",
        asked_texts=[already_asked],
    )

    assert generated["question_text"] != already_asked
    assert generated["question_id"] == "q3"
    assert generated["question_index"] == 2
    assert len(generated["evaluation_criteria"]) >= 1


def test_max_question_limit_overrides_llm_to_complete_interview():
    # LLM recommends GENERATE_ADAPTIVE_QUESTION, but all 2 questions are already completed
    llm = _make_mock_llm(
        AdaptiveDecision(
            action=AdaptiveAction.GENERATE_ADAPTIVE_QUESTION,
            difficulty_direction=DifficultyDirection.INCREASE,
            target_difficulty="hard",
            target_competency="Python",
            reasoning="Ask another",
        )
    )
    state: InterviewState = {
        "number_of_questions": 2,
        "interview_plan": _sample_plan(2),
        "current_question_index": 1,
        "current_question": _sample_plan(2)["questions"][1],
        "average_score": 8.0,
        "completed_questions": [0],
        "skipped_questions": [],
        "agent_iterations": 1,
    }
    decision, _ = AdaptiveInterviewer(llm=llm).decide_next_step(state)
    assert decision.action == AdaptiveAction.COMPLETE_INTERVIEW


def test_max_graph_iteration_limit_forces_completion():
    llm = _make_mock_llm(
        AdaptiveDecision(
            action=AdaptiveAction.NEXT_EXISTING_QUESTION,
            target_difficulty="medium",
            target_question_index=1,
            reasoning="Continue",
        )
    )
    state: InterviewState = {
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 0,
        "current_question": _sample_plan(4)["questions"][0],
        "average_score": 7.5,
        "completed_questions": [],
        "skipped_questions": [],
        "agent_iterations": settings.MAX_AGENT_ITERATIONS - 1,
    }
    decision, _ = AdaptiveInterviewer(llm=llm).decide_next_step(state)
    assert decision.action == AdaptiveAction.COMPLETE_INTERVIEW


def test_difficulty_clamping_never_jumps_more_than_one_level():
    assert step_difficulty("easy", +1) == "medium"
    assert step_difficulty("easy", +3) == "medium"
    assert step_difficulty("advanced", -3) == "hard"

    llm = _make_mock_llm(
        AdaptiveDecision(
            action=AdaptiveAction.INCREASE_DIFFICULTY,
            difficulty_direction=DifficultyDirection.INCREASE,
            target_difficulty="advanced",
            target_competency="Python",
            reasoning="Jump straight to advanced",
        )
    )
    state: InterviewState = {
        "number_of_questions": 4,
        "interview_plan": _sample_plan(4),
        "current_question_index": 0,
        "current_question": _sample_plan(4)["questions"][0],
        "current_difficulty": "easy",
        "average_score": 9.0,
        "completed_questions": [],
        "skipped_questions": [],
        "agent_iterations": 0,
    }
    decision, _ = AdaptiveInterviewer(llm=llm).decide_next_step(state)
    assert decision.target_difficulty == "medium"


def test_full_graph_adaptive_completion_and_checkpoint_resume():
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "adaptive-thread-1"}}
    plan = _sample_plan(2)

    # 1. Initialize interview via graph
    init_out = graph.invoke(
        {
            "session_id": "adaptive-thread-1",
            "candidate_name": "Alice",
            "job_role": "Python Backend Engineer",
            "experience_level": "mid",
            "interview_type": "technical",
            "language": "English",
            "number_of_questions": 2,
            "interview_plan": plan,
        },
        config=config,
    )
    assert init_out["current_question_index"] == 0

    adaptive_decision = AdaptiveDecision(
        action=AdaptiveAction.INCREASE_DIFFICULTY,
        difficulty_direction=DifficultyDirection.INCREASE,
        target_difficulty="hard",
        target_competency="Async Python",
        reasoning="Strong answer; escalate difficulty.",
    )
    adaptive_q = AdaptiveQuestionPayload(
        question_text="How does Python's asyncio event loop handle CPU-bound vs I/O-bound tasks?",
        skill="Async Python",
        difficulty="hard",
        question_type="technical",
        expected_answer_elements=["GIL", "run_in_executor", "non-blocking I/O"],
        evaluation_criteria=["Concurrency accuracy", "Trade-offs"],
    )
    final_report = FinalReportStructured(
        summary="Strong candidate",
        overall_score=8.5,
        technical_score=8.5,
        communication_score=8.5,
        problem_solving_assessment="Methodical",
        strengths=["Python depth"],
        weaknesses=[],
        recommendations=["Keep practicing distributed systems"],
        learning_plan={"week_1": "Review asyncio internals"},
        suggested_revision_topics=["Distributed caching"],
        final_feedback="Great job!",
    )

    with (
        patch("app.graph.nodes.execution.IntentClassifier") as mock_intent_cls,
        patch("app.graph.nodes.evaluation.TechnicalEvaluator") as mock_tech_cls,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator") as mock_comm_cls,
        patch("app.agents.evaluators.adaptive.AdaptiveInterviewer.decide_next_step", return_value=(adaptive_decision, {})),
        patch(
            "app.agents.evaluators.adaptive.AdaptiveInterviewer.generate_adaptive_question",
            return_value={
                "question_id": "q2",
                "question_index": 1,
                "question_text": adaptive_q.question_text,
                "skill": adaptive_q.skill,
                "difficulty": adaptive_q.difficulty,
                "question_type": adaptive_q.question_type,
                "expected_answer_elements": adaptive_q.expected_answer_elements,
                "evaluation_criteria": adaptive_q.evaluation_criteria,
            },
        ),
        patch("app.graph.nodes.execution.ReportGenerator") as mock_report_cls,
    ):
        mock_intent_cls.return_value.classify_intent.return_value = IntentClassificationResult(
            intent=CandidateIntent.ANSWER, confidence=0.98, reasoning="Direct answer"
        )
        mock_tech_cls.return_value.evaluate.return_value = TechnicalEvaluation(
            score=8.5,
            strengths=["Solid"],
            weaknesses=[],
            missing_concepts=[],
            technical_feedback="Good",
        )
        mock_comm_cls.return_value.evaluate.return_value = CommunicationEvaluation(
            score=8.5,
            clarity_notes="Very clear",
            strengths=["Clear"],
            weaknesses=[],
            problem_solving_observations="Structured",
        )
        mock_report_cls.return_value.generate_report.return_value = final_report

        # 2. Answer Q0 -> triggers decide_next_step -> generates adaptive hard Q1
        turn1 = graph.invoke({"candidate_answer": "Lists are mutable, tuples are immutable."}, config=config)
        assert turn1["current_question_index"] == 1
        assert turn1["current_difficulty"] == "hard"
        assert turn1["current_question"]["skill"] == "Async Python"
        assert turn1["agent_iterations"] == 1
        assert adaptive_q.question_text in turn1["asked_question_texts"]

        # 3. Resume from checkpoint and answer Q1 -> budget exhausted -> completes + generates report
        turn2 = graph.invoke(
            {"candidate_answer": "asyncio uses a single-threaded event loop; CPU-bound tasks use ProcessPoolExecutor."},
            config=config,
        )
        assert turn2["interview_status"] == "completed"
        assert turn2["final_report"]["overall_score"] == 8.5


def test_priority_1_follow_up_flow_preserved_before_adaptive_decision():
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "p1-preserved-thread"}}
    plan = _sample_plan(2)

    graph.invoke(
        {
            "session_id": "p1-preserved-thread",
            "candidate_name": "Bob",
            "job_role": "Backend Engineer",
            "experience_level": "mid",
            "interview_type": "technical",
            "language": "English",
            "number_of_questions": 2,
            "interview_plan": plan,
        },
        config=config,
    )

    with (
        patch("app.graph.nodes.execution.IntentClassifier") as mock_intent_cls,
        patch("app.graph.nodes.evaluation.TechnicalEvaluator") as mock_tech_cls,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator") as mock_comm_cls,
        patch("app.graph.nodes.execution.FollowUpGenerator") as mock_fu_cls,
    ):
        mock_intent_cls.return_value.classify_intent.return_value = IntentClassificationResult(
            intent=CandidateIntent.ANSWER, confidence=0.95, reasoning="Answer"
        )
        mock_tech_cls.return_value.evaluate.return_value = TechnicalEvaluation(
            score=4.0, strengths=[], weaknesses=["Shallow"], missing_concepts=["GIL"], technical_feedback="Needs GIL"
        )
        mock_comm_cls.return_value.evaluate.return_value = CommunicationEvaluation(
            score=5.0,
            clarity_notes="Brief",
            strengths=[],
            weaknesses=[],
            problem_solving_observations="Needs detail",
        )
        mock_fu_cls.return_value.generate_follow_up.return_value = "Can you explain how the GIL impacts threads?"

        out = graph.invoke({"candidate_answer": "Python has threads."}, config=config)
        assert out["follow_up_count"] == 1
        assert out["current_question_index"] == 0
        assert "GIL" in out["response_message"]


def test_routing_helpers_reflect_adaptive_decisions():
    assert route_by_optimizer_decision({"optimizer_decision": "ASK_TARGETED_FOLLOW_UP"}) == "generate_follow_up"
    assert route_by_optimizer_decision({"optimizer_decision": "PROCEED_NEXT_QUESTION"}) == "decide_next_step"
    assert route_by_adaptive_decision({"adaptive_decision": {"action": "COMPLETE_INTERVIEW"}}) == "complete_interview"
    assert route_by_adaptive_decision({"adaptive_decision": {"action": "INCREASE_DIFFICULTY"}}) == "adaptive_question"
    assert route_by_adaptive_decision({"adaptive_decision": {"action": "NEXT_EXISTING_QUESTION"}}) == "next_existing_question"


def test_skip_after_non_sequential_selection_selects_remaining_unused_question():
    from app.graph.nodes.execution import handle_skip_node

    plan = _sample_plan(3)
    state: InterviewState = {
        "current_question_index": 2,
        "current_question": plan["questions"][2],
        "interview_plan": plan,
        "number_of_questions": 3,
        "completed_questions": [0],
        "skipped_questions": [],
        "asked_question_texts": [plan["questions"][0]["question_text"], plan["questions"][2]["question_text"]],
        "experience_level": "mid",
    }

    res = handle_skip_node(state)
    assert res["interview_status"] == "in_progress"
    assert res["current_question_index"] == 1
    assert 2 in res["skipped_questions"]
    assert plan["questions"][1]["question_text"] in res["asked_question_texts"]


def test_explicit_end_command_preserved_with_adaptive_graph():
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "end-preserved-thread"}}
    plan = _sample_plan(3)

    graph.invoke(
        {
            "session_id": "end-preserved-thread",
            "candidate_name": "Carol",
            "job_role": "Backend Engineer",
            "experience_level": "mid",
            "interview_type": "technical",
            "language": "English",
            "number_of_questions": 3,
            "interview_plan": plan,
        },
        config=config,
    )

    final_report = FinalReportStructured(
        summary="Ended early",
        overall_score=0.0,
        technical_score=0.0,
        communication_score=0.0,
        problem_solving_assessment="N/A",
        strengths=[],
        weaknesses=[],
        recommendations=["Complete full session next time"],
        learning_plan={"week_1": "Practice fundamentals"},
        suggested_revision_topics=[],
        final_feedback="Session ended early.",
    )

    with (
        patch("app.graph.nodes.execution.IntentClassifier") as mock_intent_cls,
        patch("app.graph.nodes.execution.ReportGenerator") as mock_report_cls,
    ):
        mock_intent_cls.return_value.classify_intent.return_value = IntentClassificationResult(
            intent=CandidateIntent.END, confidence=0.99, reasoning="Explicit end"
        )
        mock_report_cls.return_value.generate_report.return_value = final_report

        out = graph.invoke({"candidate_answer": "end interview"}, config=config)
        assert out["interview_status"] == "completed"
        assert out["intent"] == "END"
        assert out["final_report"]["summary"] == "Ended early"


def test_revisit_weak_topic_and_orchestrator_db_sync():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database.connection import Base
    from app.database.models.interview_answer import InterviewAnswer
    from app.database.models.interview_question import InterviewQuestion
    from app.database.models.interview_session import InterviewSession
    from app.database.repositories.interview_repository import InterviewRepository
    from app.agents.orchestrator import InterviewOrchestrator

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    plan = _sample_plan(2)
    session_row = InterviewSession(
        id="sess-sync-1",
        candidate_name="Dana",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=2,
        interview_status="in_progress",
        current_question_index=0,
        interview_plan=plan,
    )
    db.add(session_row)
    for q in plan["questions"]:
        db.add(
            InterviewQuestion(
                id=q["question_id"],
                session_id="sess-sync-1",
                question_index=q["question_index"],
                question_text=q["question_text"],
                skill=q["skill"],
                difficulty=q["difficulty"],
                question_type=q["question_type"],
                expected_answer_elements=q["expected_answer_elements"],
                evaluation_criteria=q["evaluation_criteria"],
                question_status="pending",
            )
        )
    db.commit()

    repo = InterviewRepository(db)
    checkpointer = MemorySaver()
    orchestrator = InterviewOrchestrator(repository=repo, checkpointer=checkpointer)

    revisit_decision = AdaptiveDecision(
        action=AdaptiveAction.REVISIT_WEAK_TOPIC,
        difficulty_direction=DifficultyDirection.DECREASE,
        target_difficulty="easy",
        target_competency="Python",
        reasoning="Weakness in Python fundamentals; revisit at easy difficulty.",
    )
    adapted_q = {
        "question_id": "q2",
        "question_index": 1,
        "question_text": "Explain Python list mutability vs tuple immutability with an example.",
        "skill": "Python",
        "difficulty": "easy",
        "question_type": "technical",
        "expected_answer_elements": ["Mutable vs immutable"],
        "evaluation_criteria": ["Accuracy"],
    }

    with (
        patch("app.graph.nodes.execution.IntentClassifier") as mock_intent_cls,
        patch("app.graph.nodes.evaluation.TechnicalEvaluator") as mock_tech_cls,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator") as mock_comm_cls,
        patch("app.agents.evaluators.adaptive.AdaptiveInterviewer.decide_next_step", return_value=(revisit_decision, {})),
        patch("app.agents.evaluators.adaptive.AdaptiveInterviewer.generate_adaptive_question", return_value=adapted_q),
    ):
        mock_intent_cls.return_value.classify_intent.return_value = IntentClassificationResult(
            intent=CandidateIntent.ANSWER, confidence=0.95, reasoning="Answer"
        )
        mock_tech_cls.return_value.evaluate.return_value = TechnicalEvaluation(
            score=7.0, strengths=["Decent"], weaknesses=["Shallow Python"], missing_concepts=[], technical_feedback="Okay"
        )
        mock_comm_cls.return_value.evaluate.return_value = CommunicationEvaluation(
            score=7.0, clarity_notes="Clear", strengths=[], weaknesses=[], problem_solving_observations="Structured"
        )

        resp = orchestrator.process_message("sess-sync-1", "Lists and tuples store items in Python.")
        assert resp.current_question_index == 1
        assert resp.current_question is not None
        assert resp.current_question.difficulty == "easy"
        assert resp.current_question.skill == "Python"
        assert resp.current_question.question_text == adapted_q["question_text"]

    # Verify DB InterviewQuestion row and InterviewAnswer FK remain consistent
    db.expire_all()
    updated_session = repo.get_session_by_id("sess-sync-1")
    db_q1 = next(q for q in repo.get_questions_by_session_id("sess-sync-1") if q.question_index == 1)
    answers = db.query(InterviewAnswer).filter(InterviewAnswer.session_id == "sess-sync-1").all()

    assert updated_session.interview_plan["questions"][1]["question_text"] == adapted_q["question_text"]
    assert db_q1.question_text == adapted_q["question_text"]
    assert db_q1.difficulty == "easy"
    assert len(answers) == 1
    assert answers[0].question_id == "q1"

