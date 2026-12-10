from unittest.mock import MagicMock, patch
from app.graph.builder import build_interview_graph
from app.graph.nodes.evaluation import (
    evaluate_communication_node,
    evaluate_technical_node,
    merge_evaluations_node,
    score_optimizer_node,
)
from app.graph.nodes.execution import (
    classify_intent_node,
    handle_hint_node,
    handle_skip_node,
    proceed_next_question_node,
)
from app.graph.state import InterviewState


def test_merge_evaluations_node():
    state: InterviewState = {
        "technical_evaluation": {
            "score": 8.0,
            "strengths": ["Correct indexing"],
            "weaknesses": [],
        },
        "communication_evaluation": {
            "score": 6.0,
            "strengths": ["Structured"],
            "weaknesses": ["A bit fast"],
        },
    }
    merged = merge_evaluations_node(state)

    assert merged["average_score"] == 7.0
    assert merged["evaluation_summary"]["technical_score"] == 8.0
    assert merged["evaluation_summary"]["communication_score"] == 6.0
    assert len(merged["evaluation_summary"]["strengths"]) == 2


def test_score_optimizer_node_routing():
    # Below threshold -> follow up
    low_state: InterviewState = {
        "average_score": 4.5,
        "follow_up_count": 0,
        "technical_evaluation": {"score": 4.0, "missing_concepts": ["ACID properties"]},
        "communication_evaluation": {"score": 5.0},
        "current_question": {"question_text": "Explain transactions"},
    }
    low_res = score_optimizer_node(low_state)
    assert low_res["optimizer_decision"] == "ASK_TARGETED_FOLLOW_UP"
    assert low_res["follow_up_target"] == "ACID properties"

    # Above threshold -> proceed
    high_state: InterviewState = {
        "average_score": 7.5,
        "follow_up_count": 0,
        "technical_evaluation": {"score": 8.0},
        "communication_evaluation": {"score": 7.0},
        "current_question": {"question_text": "Explain transactions"},
    }
    high_res = score_optimizer_node(high_state)
    assert high_res["optimizer_decision"] == "PROCEED_NEXT_QUESTION"


def test_handle_skip_node():
    state: InterviewState = {
        "current_question_index": 0,
        "current_question": {"question_id": "q1", "question_text": "First Q", "skill": "Python"},
        "interview_plan": {
            "questions": [
                {"question_id": "q1", "question_text": "First Q"},
                {"question_id": "q2", "question_text": "Second Q"},
            ]
        },
        "number_of_questions": 2,
        "skipped_questions": [],
    }

    res = handle_skip_node(state)
    assert 0 in res["skipped_questions"]
    assert res["current_question_index"] == 1
    assert res["current_question"]["question_text"] == "Second Q"
    assert "skipping this question" in res["response_message"]


def test_proceed_next_question_reaches_completion():
    state: InterviewState = {
        "current_question_index": 1,
        "current_question": {"question_id": "q2", "question_text": "Second Q", "skill": "DB"},
        "candidate_answer": "My final answer",
        "technical_evaluation": {"score": 8.0, "strengths": [], "weaknesses": []},
        "communication_evaluation": {"score": 8.0},
        "average_score": 8.0,
        "interview_plan": {
            "questions": [
                {"question_id": "q1", "question_text": "First Q"},
                {"question_id": "q2", "question_text": "Second Q"},
            ]
        },
        "number_of_questions": 2,
    }

    res = proceed_next_question_node(state)
    assert res["interview_status"] == "completed"
    assert 1 in res["completed_questions"]


def test_build_evaluation_context_and_resume_preserves_follow_up():
    from langgraph.checkpoint.memory import MemorySaver
    from app.api.schemas.evaluation import CommunicationEvaluation, IntentClassificationResult, TechnicalEvaluation
    from app.api.schemas.common import CandidateIntent
    from app.graph.nodes.evaluation import build_evaluation_context

    # 1. Verify build_evaluation_context excludes trailing duplicate & bounds to 6 turns
    state: InterviewState = {
        "current_question_index": 0,
        "follow_up_count": 1,
        "candidate_answer": "Tuples are hashable.",
        "conversation_history": [
            {"role": "interviewer", "content": "Q0", "question_index": 0},
            {"role": "candidate", "content": "Lists are mutable.", "intent": "ANSWER", "question_index": 0},
            {"role": "interviewer", "content": "Follow-up: Why does that matter for dict keys?", "is_follow_up": True, "question_index": 0},
            {"role": "candidate", "content": "Tuples are hashable.", "intent": "ANSWER", "question_index": 0},
        ],
    }
    ctx = build_evaluation_context(state)
    assert ctx["active_follow_up_question"] == "Follow-up: Why does that matter for dict keys?"
    assert ctx["previous_answers"] == ["Lists are mutable."]
    assert len(ctx["recent_history"]) == 3

    # 2. Verify resuming a checkpointed graph preserves active follow-up context for evaluators
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)
    cfg = {"configurable": {"thread_id": "resume-ctx-test"}}

    graph.invoke({
        "session_id": "resume-ctx-test",
        "candidate_name": "Test",
        "job_role": "Backend",
        "number_of_questions": 2,
        "interview_plan": {
            "questions": [
                {"question_id": "q1", "question_index": 0, "question_text": "Explain GIL", "skill": "Python", "difficulty": "mid", "expected_answer_elements": ["Mutex"], "evaluation_criteria": ["Accuracy"]},
                {"question_id": "q2", "question_index": 1, "question_text": "Explain SQL", "skill": "SQL", "difficulty": "mid", "expected_answer_elements": ["ACID"], "evaluation_criteria": ["Accuracy"]},
            ]
        },
    }, config=cfg)

    with (
        patch("app.graph.nodes.execution.IntentClassifier.classify_intent", return_value=IntentClassificationResult(intent=CandidateIntent.ANSWER, confidence=0.9, reasoning="ok")),
        patch("app.graph.nodes.evaluation.TechnicalEvaluator.evaluate", return_value=TechnicalEvaluation(score=4.0, strengths=[], weaknesses=["Missed GIL"], missing_concepts=["GIL"], technical_feedback="Elaborate")) as mock_tech,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator.evaluate", return_value=CommunicationEvaluation(score=5.0, clarity_notes="Short", strengths=[], weaknesses=[], problem_solving_observations="Brief")) as mock_comm,
        patch("app.graph.nodes.execution.FollowUpGenerator.generate_follow_up", return_value="How does GIL affect CPU-bound threads?"),
    ):
        # Turn 1: weak answer -> triggers follow-up
        out1 = graph.invoke({"candidate_answer": "Python has threads."}, config=cfg)
        assert out1["follow_up_count"] == 1
        assert mock_tech.call_args.kwargs["active_follow_up_question"] is None

    # Turn 2 (resumed from checkpoint): answer follow-up -> evaluators must receive active follow-up & previous answer
    with (
        patch("app.graph.nodes.execution.IntentClassifier.classify_intent", return_value=IntentClassificationResult(intent=CandidateIntent.ANSWER, confidence=0.95, reasoning="ok")),
        patch("app.graph.nodes.evaluation.TechnicalEvaluator.evaluate", return_value=TechnicalEvaluation(score=8.5, strengths=["GIL explained"], weaknesses=[], missing_concepts=[], technical_feedback="Good")) as mock_tech2,
        patch("app.graph.nodes.evaluation.CommunicationEvaluator.evaluate", return_value=CommunicationEvaluation(score=8.0, clarity_notes="Clear", strengths=["Concise"], weaknesses=[], problem_solving_observations="Direct")) as mock_comm2,
    ):
        out2 = graph.invoke({"candidate_answer": "GIL serializes bytecode execution so CPU threads don't scale."}, config=cfg)
        assert out2["current_question_index"] == 1
        assert mock_tech2.call_args.kwargs["active_follow_up_question"] == "How does GIL affect CPU-bound threads?"
        assert mock_tech2.call_args.kwargs["previous_answers"] == ["Python has threads."]
        assert mock_comm2.call_args.kwargs["active_follow_up_question"] == "How does GIL affect CPU-bound threads?"
