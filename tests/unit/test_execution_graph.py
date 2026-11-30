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
