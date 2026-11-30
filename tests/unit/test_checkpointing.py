from langgraph.checkpoint.memory import MemorySaver
from app.graph.builder import build_interview_graph
from app.graph.state import InterviewState


def test_checkpointing_session_isolation_and_resumption():
    checkpointer = MemorySaver()
    graph = build_interview_graph(checkpointer=checkpointer)

    plan = {
        "questions": [
            {"question_id": "q1", "question_index": 0, "question_text": "Question One"},
            {"question_id": "q2", "question_index": 1, "question_text": "Question Two"},
        ]
    }

    # Session 1 initialization
    config_1 = {"configurable": {"thread_id": "session-1"}}
    state_1: InterviewState = {
        "session_id": "session-1",
        "candidate_name": "Alice",
        "job_role": "Backend Engineer",
        "number_of_questions": 2,
        "interview_plan": plan,
    }
    out_1 = graph.invoke(state_1, config=config_1)
    assert out_1["current_question_index"] == 0

    # Session 2 initialization
    config_2 = {"configurable": {"thread_id": "session-2"}}
    state_2: InterviewState = {
        "session_id": "session-2",
        "candidate_name": "Bob",
        "job_role": "Frontend Engineer",
        "number_of_questions": 2,
        "interview_plan": plan,
    }
    out_2 = graph.invoke(state_2, config=config_2)
    assert out_2["current_question_index"] == 0

    # Execute Skip on Session 1
    skip_input: InterviewState = {
        "session_id": "session-1",
        "candidate_answer": "skip",
    }
    skip_out = graph.invoke(skip_input, config=config_1)
    assert skip_out["current_question_index"] == 1
    assert 0 in skip_out["skipped_questions"]

    # Verify Session 2 is isolated and remained at index 0
    state_2_resumed = graph.get_state(config_2)
    assert state_2_resumed.values["current_question_index"] == 0
    assert "skipped_questions" not in state_2_resumed.values or 0 not in state_2_resumed.values.get("skipped_questions", [])
