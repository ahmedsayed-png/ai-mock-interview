from app.api.schemas.interview import InterviewPlan
from app.graph.builder import build_interview_graph
from app.graph.nodes.initialize import (
    initialize_session_node,
    load_interview_plan_node,
    select_first_question_node,
)
from app.graph.state import InterviewState


def test_initialize_session_node():
    state: InterviewState = {
        "session_id": "test-session-123",
        "candidate_name": "Dave",
        "job_role": "Backend Engineer",
    }
    output = initialize_session_node(state)

    assert output["current_question_index"] == 0
    assert output["follow_up_count"] == 0
    assert output["interview_status"] == "in_progress"
    assert output["conversation_history"] == []


def test_select_first_question_node(sample_interview_plan: InterviewPlan):
    state: InterviewState = {
        "session_id": "test-session-123",
        "candidate_name": "Dave",
        "job_role": "Backend Engineer",
        "experience_level": "senior",
        "interview_plan": sample_interview_plan.model_dump(),
        "conversation_history": [],
    }
    output = select_first_question_node(state)

    assert output["current_question_index"] == 0
    assert output["current_question"] is not None
    assert output["current_question"]["question_index"] == 0
    assert len(output["conversation_history"]) == 1
    assert "Dave" in output["conversation_history"][0]["content"]


def test_compiled_graph_execution(sample_interview_plan: InterviewPlan):
    graph = build_interview_graph()

    initial_state: InterviewState = {
        "session_id": "sess-abc-456",
        "candidate_name": "Eve",
        "job_role": "Platform Engineer",
        "experience_level": "senior",
        "interview_type": "technical",
        "language": "English",
        "number_of_questions": 3,
        "interview_plan": sample_interview_plan.model_dump(),
    }

    result = graph.invoke(initial_state)

    assert result["interview_status"] == "in_progress"
    assert result["current_question_index"] == 0
    assert result["current_question"] is not None
    assert len(result["conversation_history"]) >= 1
